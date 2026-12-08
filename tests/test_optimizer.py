"""Feasibility, repeatability and objective checks for both metaheuristics."""

from dataclasses import replace
import unittest

from backend.scheduler.constraints import validate_timetable
from backend.scheduler.initial_timetable import construct_initial_timetable
from backend.scheduler.inputs import Assignment, Meeting, TimeWindow, build_inputs, build_inputs_from_profile
from backend.scheduler.objective import Objective
from backend.scheduler.optimizer import PreparedSolver, SearchConfig
from backend.scheduler.schema import DEFAULT_SOFT_WEIGHTS
from backend.scheduler.search import PlacementSpace
from tests.test_constraints import OfferingSpec, sample_records
from tests.test_phase4 import mixed_profile
from tests.test_profiles import fixture_document


class OptimizationTests(unittest.TestCase):
    def test_scores_match_known_penalties(self):
        dataset, settings = sample_records(
            OfferingSpec("A", lengths=(1, 1)), OfferingSpec("B"), OfferingSpec("C"), OfferingSpec("D"),
            extra_starts=(("Tue", 8, 30),),
        )
        settings["teacher_profiles"][0]["preferences"] = {"avoid_slot_ids": ["Mon-09:30"]}
        inputs = build_inputs(dataset, settings)
        space = PlacementSpace(inputs)
        meetings = tuple(
            Meeting(block.offering.id, block.index, f"Mon-{hour:02d}:30", ("R1", "R2")[hour % 2])
            for block, hour in zip(space.blocks, range(8, 13))
        )
        self.assertFalse(validate_timetable(inputs, meetings).hard_violations)
        score = Objective(space, {}).assess(space.encode(meetings))
        self.assertEqual({name: value.raw for name, value in score.penalties.items()}, {
            "gaps": 0, "consecutive_lectures": 4, "teacher_preferences": 1,
            "spread": 1, "teacher_workload": 2.5, "late_lectures": 1, "room_changes": 4,
        })
        self.assertEqual((score.preference_teachers_known, score.teaching_teachers), (1, 1))
        self.assertAlmostEqual(score.soft, sum(value.weighted for value in score.penalties.values()))

    def test_seeded_algorithms_improve_a_known_preference_and_reproduce(self):
        dataset = fixture_document("dataset.json")
        dataset["teachers"][0]["preferences"] = {"avoid_period_ids": ["Mon-09:00", "Mon-10:40", "Mon-13:00"]}
        solver = PreparedSolver(build_inputs_from_profile(dataset, fixture_document("policies.json")))
        weights = {name: 100 if name == "teacher_preferences" else 0 for name in DEFAULT_SOFT_WEIGHTS}
        config = SearchConfig(seed=17, iterations=65, population_size=8, temperature=0.12, weights=weights)
        for algorithm in ("ga", "sa"):
            with self.subTest(algorithm=algorithm):
                first, second = (solver.solve(algorithm, config) for _ in range(2))
                self.assertEqual(first.status, "COMPLETE")
                self.assertFalse(first.validation.hard_violations)
                self.assertEqual(len({meeting.block_id for meeting in first.meetings}), 3)
                self.assertEqual(first.meetings, second.meetings)
                self.assertEqual(first.score, second.score)
                self.assertEqual(first.progress, second.progress)
                self.assertEqual(first.score.soft, 0)
                self.assertLess(first.score.soft, first.initial_score.soft)
                self.assertTrue(all(left.objective >= right.objective for left, right in zip(first.progress, first.progress[1:])))

    def test_mixed_multi_resource_blocks_are_never_moved_through_a_lock(self):
        dataset = mixed_profile()
        lock = Assignment(TimeWindow("Tue", 540, 680), "LECT-A", "HALL-1", ("LECT-A", "LECT-B"))
        inputs = build_inputs_from_profile(dataset, fixture_document("policies.json"), locks={"O-LEC-A/1": lock})
        solver = PreparedSolver(inputs)
        for algorithm in ("ga", "sa"):
            with self.subTest(algorithm=algorithm):
                result = solver.solve(algorithm, SearchConfig(iterations=12, population_size=5))
                self.assertFalse(result.validation.hard_violations)
                meeting = next(meeting for meeting in result.meetings if meeting.block_id == "O-LEC-A/1")
                self.assertEqual((meeting.start_slot_id, meeting.room_code), ("Tue-09:00", "HALL-1"))
                self.assertEqual(meeting.teacher_label_ids, lock.teacher_label_ids)

    def test_repair_keeps_times_when_a_room_change_suffices(self):
        dataset = fixture_document("dataset.json")
        policies = fixture_document("policies.json")
        original = construct_initial_timetable(build_inputs_from_profile(dataset, policies)).meetings
        dataset["rooms"].append({**dataset["rooms"][0], "code": "HALL-2"})
        inputs = build_inputs_from_profile(dataset, policies)
        hall = inputs.rooms["HALL-1"]
        closure = replace(hall.availability, unavailable_slot_ids=frozenset({"Mon-09:00"}))
        rerun = replace(inputs, published=original, rooms={**inputs.rooms, "HALL-1": replace(hall, availability=closure)})
        prepared = PreparedSolver(rerun)
        for algorithm in ("ga", "sa"):
            with self.subTest(algorithm=algorithm):
                result = prepared.solve(algorithm, SearchConfig(iterations=20, repair=True))
                self.assertEqual(result.status, "COMPLETE")
                self.assertEqual(result.changes.optional_time_changes, 0)
                self.assertEqual(result.changes.optional_room_changes, 1)
                self.assertEqual(result.score.optional_room_changes, result.changes.optional_room_changes)
                self.assertLessEqual(result.score.objective, result.initial_score.objective)

    def test_empty_domain_and_empty_timetable_have_distinct_results(self):
        dataset = fixture_document("dataset.json")
        dataset["rooms"][0]["capacity"] = 0
        inputs = build_inputs_from_profile(dataset, fixture_document("policies.json"))
        impossible = PreparedSolver(inputs)
        empty = PreparedSolver(replace(inputs, blocks={}, published=()))
        for algorithm in ("ga", "sa"):
            with self.subTest(algorithm=algorithm):
                failure = impossible.solve(algorithm)
                self.assertEqual(failure.status, "FAILED")
                self.assertFalse(failure.meetings)
                self.assertIsNone(failure.score)
                self.assertIn("ROOM_OVER_CAPACITY", failure.failures[0].reason_codes)
                result = empty.solve(algorithm)
                self.assertEqual(result.status, "COMPLETE")
                self.assertEqual(result.score.soft, 0)

    def test_bounded_construction_finds_a_seed_when_greedy_order_fails(self):
        dataset, settings = sample_records(OfferingSpec("A"), OfferingSpec("B", teacher="T2"))
        availability = settings["teacher_profiles"][1]["availability"]
        availability["unavailable_slot_ids"] = [f"Mon-{hour:02d}:30" for hour in range(9, 13)]
        solver = PreparedSolver(build_inputs(dataset, settings))
        self.assertEqual(solver.initial.status, "FAILED")
        for algorithm in ("ga", "sa"):
            with self.subTest(algorithm=algorithm):
                result = solver.solve(algorithm, SearchConfig(iterations=5, seed=42))
                self.assertEqual(result.status, "COMPLETE")
                self.assertIsNone(result.initial_score)
                self.assertFalse(result.validation.hard_violations)
                start = next(meeting.start_slot_id for meeting in result.meetings if meeting.offering_id == "B")
                self.assertEqual(start, "Mon-08:30")

    def test_invalid_search_parameters_are_rejected(self):
        for settings in ({"population_size": 1}, {"cooling_rate": 1}, {"seed": -1}, {"weights": {"gaps": -2}}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                SearchConfig(**settings)
