"""The seven shared soft penalties and the optional-disruption objective."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from .constraints import slot_allowed_for_group
from .schema import DEFAULT_SOFT_WEIGHTS, validate_soft_weights
from .search import PlacementSpace, Schedule


@dataclass(frozen=True)
class Penalty:
    raw: float
    bound: float
    weight: float
    weighted: float


@dataclass(frozen=True)
class Score:
    soft: float
    objective: float
    penalties: dict[str, Penalty]
    preference_teachers_known: int
    teaching_teachers: int
    optional_changed_meetings: int
    optional_time_changes: int
    optional_room_changes: int


class Objective:
    def __init__(self, space: PlacementSpace, weights, *, repair=False):
        inputs = space.inputs
        self.calendar = inputs.calendar
        self.repair = repair
        self.weights = {**DEFAULT_SOFT_WEIGHTS, **inputs.soft_weights, **weights}
        validate_soft_weights(self.weights)
        self.minutes = self.calendar.spacing is None or any(block.duration_minutes for block in space.blocks)
        self.preferences = inputs.teacher_preferences
        self.teacher_days = space.teacher_days
        self.teachers = {
            teacher for block in space.blocks for teacher in inputs.teachers_for(block.offering)
        }
        self.known_preferences = sum(self.preferences.get(teacher) is not None for teacher in self.teachers)
        self.eligible = {
            (group_id, day): tuple(
                slot.id for slot in slots if slot_allowed_for_group(self.calendar, slot, group)
                and not any(window.overlaps(slot.time) for window in self.calendar.closures)
            )
            for group_id, group in inputs.attendance_groups.items()
            for day, slots in self.calendar.slots_by_day.items()
        }

        lectures = [block for block in space.blocks if block.offering.kind == "LECTURE"]
        offerings = Counter(block.offering.id for block in space.blocks)
        max_preference = max_workload = 0
        for block, options in zip(space.blocks, space.domains):
            teachers = inputs.teachers_for(block.offering)
            periods = max((len(p.checked.occupied_slot_ids) for p in options), default=0)
            max_preference += periods * sum(bool(self.preferences.get(teacher)) for teacher in teachers)
            max_workload += len(teachers) * max((self._work(p) for p in options), default=0)
        self.bounds = dict(
            gaps=sum(map(len, self.eligible.values())),
            consecutive_lectures=sum(
                len(block.offering.group_ids) + len(inputs.teachers_for(block.offering)) for block in lectures
            ),
            teacher_preferences=max_preference,
            spread=sum(count - 1 for count in offerings.values()),
            teacher_workload=max_workload,
            late_lectures=sum(len(block.offering.group_ids) for block in lectures),
            room_changes=sum(len(block.offering.group_ids) for block in space.blocks),
        )

        # An attribute only adds disruption if some individually legal placement
        # could have retained it, as in the rescheduling report.
        original = {meeting.block_id: meeting for meeting in inputs.published}
        self.before = {}
        for block, options in zip(space.blocks, space.domains):
            if block.id in original:
                meeting = original[block.id]
                self.before[block.id] = (
                    meeting.start_slot_id if any(p.meeting.start_slot_id == meeting.start_slot_id for p in options) else None,
                    meeting.room_code if any(p.meeting.room_code == meeting.room_code for p in options) else None,
                )

    def _work(self, option):
        if not self.minutes:
            return option.checked.block.periods
        time = option.checked.assignment.time
        return time.end - time.start

    def _consecutive(self, buckets):
        penalty = 0
        for placements in buckets.values():
            previous = None
            run = 0
            for option in sorted(placements, key=lambda p: p.checked.assignment.time.start):
                if option.checked.block.offering.kind != "LECTURE":
                    previous, run = None, 0
                    continue
                following = self.calendar.next_period(previous) if previous is not None else None
                run = run + 1 if following is not None and following.id == option.meeting.start_slot_id else 1
                penalty += run > 3
                previous = self.calendar.slots[option.checked.occupied_slot_ids[-1]]
        return penalty

    def assess(self, schedule: Schedule):
        group_days, teacher_days, room_days = defaultdict(list), defaultdict(list), defaultdict(list)
        offering_days, workload = Counter(), Counter()
        preference = late = changed = changed_time = changed_room = 0
        for option in schedule:
            meeting, checked = option.meeting, option.checked
            offering = checked.block.offering
            day = checked.assignment.time.weekday
            slots = checked.occupied_slot_ids
            offering_days[offering.id, day] += 1
            for group in offering.group_ids:
                group_days[group, day].append(option)
                room_days[group, day, offering.kind].append(option)
                eligible = self.eligible[group, day]
                if offering.kind == "LECTURE" and eligible and eligible[-1] in slots:
                    late += 1
            for teacher in checked.assignment.teacher_label_ids:
                teacher_days[teacher, day].append(option)
                workload[teacher, day] += self._work(option)
                avoid = self.preferences.get(teacher)
                if avoid:
                    preference += sum(slot in avoid for slot in slots)
            previous = self.before.get(checked.block.id)
            if previous is not None:
                start, room = previous
                moved = start is not None and start != meeting.start_slot_id
                changed_rooms = room is not None and room != meeting.room_code
                changed += moved or changed_rooms
                changed_time += moved
                changed_room += changed_rooms

        gaps = 0
        for key, entries in group_days.items():
            occupied = {slot for option in entries for slot in option.checked.occupied_slot_ids}
            eligible = self.eligible[key]
            positions = [i for i, slot in enumerate(eligible) if slot in occupied]
            if positions:
                gaps += positions[-1] - positions[0] + 1 - len(positions)
        unbalanced = 0.0
        for teacher in sorted(self.teachers):
            loads = [workload[teacher, day] for day in sorted(self.teacher_days[teacher])]
            if loads:
                target = sum(loads) / len(loads)
                unbalanced += sum(abs(load - target) for load in loads) / 2
        room_changes = 0
        for entries in room_days.values():
            rooms = [option.meeting.room_code for option in sorted(entries, key=lambda p: p.checked.assignment.time.start)]
            room_changes += sum(first != second for first, second in zip(rooms, rooms[1:]))

        raw = dict(
            gaps=gaps, consecutive_lectures=self._consecutive(group_days) + self._consecutive(teacher_days),
            teacher_preferences=preference, spread=sum(count - 1 for count in offering_days.values()),
            teacher_workload=unbalanced, late_lectures=late, room_changes=room_changes,
        )
        penalties = {}
        for name, penalty in raw.items():
            bound, weight = self.bounds[name], self.weights[name]
            penalties[name] = Penalty(penalty, bound, weight, weight * penalty / bound if bound else 0.0)
        soft = sum(penalty.weighted for penalty in penalties.values())
        objective = soft
        if self.repair:
            base = len(self.before) + 1
            objective = ((changed * base + changed_time) * base + changed_room) + soft / (1 + sum(self.weights.values()))
        return Score(
            soft, objective, penalties, self.known_preferences, len(self.teachers),
            changed, changed_time, changed_room,
        )
