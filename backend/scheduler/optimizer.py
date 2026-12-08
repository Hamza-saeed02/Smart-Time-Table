"""Seeded genetic and simulated annealing searches over shared legal placements."""

from collections import Counter
from dataclasses import dataclass, field
from math import exp
from random import Random
from time import perf_counter

from .constraints import ValidationResult, ValidationStatus, validate_timetable
from .initial_timetable import ConstructionStatus, PlacementFailure, construct_initial_timetable
from .inputs import Meeting, SchedulingInputs
from .objective import Objective, Score
from .rescheduling import ReschedulingChanges, compare_rescheduling
from .schema import validate_soft_weights
from .search import PlacementSpace, Schedule


ALGORITHMS = ("initial", "ga", "sa")


@dataclass(frozen=True)
class SearchConfig:
    seed: int = 42
    iterations: int = 40
    population_size: int = 10
    mutation_rate: float = 0.45
    temperature: float = 1.0
    cooling_rate: float = 0.96
    repair: bool = False
    weights: dict[str, float] = field(default_factory=dict)

    def __post_init__(self):
        for name, minimum, maximum in (
            ("seed", 0, 2**32 - 1), ("iterations", 0, 5000), ("population_size", 2, 60),
        ):
            value = getattr(self, name)
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError(f"{name} must be an integer between {minimum} and {maximum}")
        for name, minimum, maximum in (
            ("mutation_rate", 0, 1), ("temperature", 0.000001, 1000000000),
        ):
            value = getattr(self, name)
            if type(value) not in (float, int) or not minimum <= value <= maximum:
                raise ValueError(f"{name} must be between {minimum} and {maximum}")
        if type(self.cooling_rate) not in (float, int) or not 0 < self.cooling_rate < 1:
            raise ValueError("cooling_rate must be strictly between 0 and 1")
        if type(self.repair) is not bool:
            raise ValueError("repair must be a boolean")
        validate_soft_weights(self.weights)


@dataclass(frozen=True)
class Progress:
    step: int
    soft: float
    objective: float


@dataclass(frozen=True)
class ScheduleResult:
    algorithm: str
    config: SearchConfig
    status: ConstructionStatus
    meetings: tuple[Meeting, ...]
    validation: ValidationResult
    score: Score | None
    initial_score: Score | None
    initial_hard_violations: int
    initial_runtime_seconds: float
    preparation_seconds: float
    search_seconds: float
    evaluations: int
    rejected: dict[str, int]
    progress: tuple[Progress, ...]
    changes: ReschedulingChanges | None
    failures: tuple[PlacementFailure, ...]
    required_meetings: int
    unresolved_offerings: int


@dataclass(frozen=True)
class _Candidate:
    schedule: Schedule
    score: Score


class _Search:
    def __init__(self, space, config):
        self.space = space
        self.config = config
        self.rng = Random(config.seed)
        self.objective = Objective(space, config.weights, repair=config.repair)
        self.evaluations = 0
        self.rejected = Counter()
        self.progress = []

    def assess(self, schedule):
        if schedule is None:
            self.rejected["NO_FEASIBLE_PROPOSAL"] += 1
            return None
        self.evaluations += 1
        validation = validate_timetable(self.space.inputs, (option.meeting for option in schedule))
        if validation.hard_violation_count:
            self.rejected.update(issue.code for issue in validation.hard_violations)
            return None
        return _Candidate(schedule, self.objective.assess(schedule))

    def record(self, step, candidate):
        self.progress.append(Progress(step, candidate.score.soft, candidate.score.objective))

    def seed(self, initial):
        if initial is not None:
            return initial
        if self.space.failures:
            return None
        for _ in range(3):
            candidate = self.assess(self.space.repair((None,) * len(self.space.blocks), self.rng))
            if candidate is not None:
                return candidate
        return None

    def genetic(self, seed):
        config, rng = self.config, self.rng
        best = seed
        self.record(0, best)
        if not config.iterations or not self.space.movable:
            return best
        population = [seed]
        for _ in range(config.population_size - 1):
            if config.repair:
                schedule = self.space.neighbour(seed.schedule, rng)
            else:
                schedule = self.space.variant(seed.schedule, rng)
            population.append(self.assess(schedule) or seed)
        offering_ids = tuple(block.offering.id for block in self.space.blocks)
        unique_offerings = tuple(dict.fromkeys(offering_ids))
        best = min(population, key=_cost)

        for generation in range(1, config.iterations + 1):
            offspring = [best]
            for _ in range(config.population_size - 1):
                left, right = (min(rng.choices(population, k=3), key=_cost) for _ in range(2))
                source = {offering: rng.randrange(2) for offering in unique_offerings}
                inherited = tuple(
                    (left.schedule, right.schedule)[source[offering]][index]
                    for index, offering in enumerate(offering_ids)
                )
                child = self.space.repair(inherited, rng) if inherited not in (left.schedule, right.schedule) else inherited
                if child is not None and rng.random() < config.mutation_rate:
                    child = self.space.neighbour(child, rng) or child
                if child == left.schedule:
                    offspring.append(left)
                elif child == right.schedule:
                    offspring.append(right)
                else:
                    candidate = self.assess(child)
                    if candidate is not None:
                        offspring.append(candidate)
            population = offspring
            best = min(population, key=_cost)
            self.record(generation, best)
        return best

    def anneal(self, seed):
        config = self.config
        current = best = seed
        temperature = config.temperature
        self.record(0, best)
        if not self.space.movable:
            return best
        for step in range(1, config.iterations + 1):
            candidate = self.assess(self.space.neighbour(current.schedule, self.rng))
            if candidate is not None:
                increase = _cost(candidate) - _cost(current)
                if increase <= 0 or self.rng.random() < exp(-increase / temperature):
                    current = candidate
                    if _cost(current) < _cost(best):
                        best = current
            temperature = max(temperature * config.cooling_rate, 1e-12)
            self.record(step, best)
        return best


def _cost(candidate):
    return candidate.score.objective


class PreparedSolver:
    """Prepare once for comparable runs on the same inputs and hard constraints."""

    def __init__(self, inputs: SchedulingInputs):
        started = perf_counter()
        self.inputs = inputs
        self.initial = construct_initial_timetable(inputs)
        self.space = PlacementSpace(inputs)
        self.preparation_seconds = perf_counter() - started

    def solve(self, algorithm="initial", config=None):
        if algorithm not in ALGORITHMS:
            raise ValueError(f"Unknown scheduling algorithm {algorithm!r}")
        config = SearchConfig() if config is None else config
        started = perf_counter()
        search = _Search(self.space, config)
        initial = None
        if self.initial.status is ConstructionStatus.COMPLETE:
            initial = search.assess(self.space.encode(self.initial.meetings))
        best = initial
        if algorithm != "initial":
            seed = search.seed(initial)
            if seed is not None:
                best = search.genetic(seed) if algorithm == "ga" else search.anneal(seed)
        elif best is not None:
            search.record(0, best)

        if best is None:
            # Report the failed construction's diagnostics; expose no partial
            # candidate as a final timetable.
            meetings = ()
            validation = self.initial.validation
            changes = None
            failures = tuple(self.space.failures) or self.initial.failures
        else:
            meetings = tuple(option.meeting for option in best.schedule)
            validation = validate_timetable(self.inputs, meetings)
            if validation.status is ValidationStatus.INVALID:
                raise RuntimeError("The selected candidate failed final validation")
            changes = compare_rescheduling(self.inputs, meetings)
            failures = ()
        return ScheduleResult(
            algorithm, config, ConstructionStatus.COMPLETE if best is not None else ConstructionStatus.FAILED,
            meetings, validation, best.score if best is not None else None, initial.score if initial is not None else None,
            self.initial.validation.hard_violation_count, self.initial.runtime_seconds, self.preparation_seconds,
            perf_counter() - started, search.evaluations, dict(sorted(search.rejected.items())), tuple(search.progress),
            changes, failures, len(self.inputs.blocks), len(self.inputs.unresolved_projects),
        )
