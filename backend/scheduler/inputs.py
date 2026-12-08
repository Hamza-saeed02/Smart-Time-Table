"""Read-only scheduling inputs assembled from a canonical profile dataset.

The engine consumes canonical profile records only.  The legacy Bahria JSON
files are converted by ``backend.adapters.bahria`` before they reach this
module, so this file does not need to know an institution's naming scheme.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
import json
from pathlib import Path
from types import MappingProxyType

from .schema import offering_members, session_length

VERIFIED = "VERIFIED"
UNVERIFIED = "UNVERIFIED"
UNKNOWN = "UNKNOWN"
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass(frozen=True)
class TimeWindow:
    """A half-open interval in minutes since midnight on a weekday."""

    weekday: str
    start: int
    end: int

    def __post_init__(self):
        if self.weekday not in WEEKDAYS:
            raise ValueError(f"Invalid weekday: {self.weekday!r}")
        if not 0 <= self.start < self.end <= 24 * 60:
            raise ValueError(f"Invalid interval: {self.weekday} {self.start}–{self.end}")

    def overlaps(self, other: "TimeWindow") -> bool:
        return self.weekday == other.weekday and self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class CalendarSlot:
    id: str
    time: TimeWindow
    allowed_group_tags: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Calendar:
    slots: Mapping[str, CalendarSlot]
    slots_by_start: Mapping[tuple[str, int], CalendarSlot]
    teaching_slot_ids: frozenset[str]
    spacing: int | None
    closures: tuple[TimeWindow, ...]
    verification: str = UNKNOWN
    slots_by_day: Mapping[str, tuple[CalendarSlot, ...]] = field(default_factory=dict)
    next_slots: Mapping[str, CalendarSlot] = field(default_factory=dict)
    week_of: date | None = None
    dated_closures_exist: bool = False

    @property
    def provisional(self) -> bool:
        return self.verification != VERIFIED

    def span(self, start: CalendarSlot, periods: int) -> tuple[CalendarSlot, ...]:
        """Return the consecutive span, or an empty tuple if a grid period is missing."""
        if periods < 1:
            return ()
        slots = [start]
        for _ in range(1, periods):
            slot = self.next_period(slots[-1])
            if slot is None:
                return ()
            slots.append(slot)
        return tuple(slots)

    def next_period(self, slot: CalendarSlot) -> CalendarSlot | None:
        if self.spacing is not None:
            return self.slots_by_start.get((slot.time.weekday, slot.time.start + self.spacing))
        return self.next_slots.get(slot.id)

    def block_span(self, start: CalendarSlot, block: "MeetingBlock") -> tuple[CalendarSlot, ...]:
        if block.duration_minutes is None:
            return self.span(start, block.periods)
        end = start.time.start + block.duration_minutes
        slots = [start]
        while slots[-1].time.end < end:
            following = self.next_period(slots[-1])
            if following is None or following.time.start >= end:
                return ()
            slots.append(following)
        return tuple(slots) if slots[-1].time.end == end else ()

    def covered_slots(self, window: TimeWindow) -> tuple[CalendarSlot, ...]:
        slots = self.slots_by_day.get(window.weekday)
        if slots is None:
            slots = self.slots.values()
        return tuple(slot for slot in slots if window.overlaps(slot.time))


@dataclass(frozen=True)
class Availability:
    unavailable_slot_ids: frozenset[str] = frozenset()
    unavailable_windows: tuple[TimeWindow, ...] = ()
    provenance: str | None = None
    verification: str | None = None

    @property
    def is_verified(self) -> bool:
        return self.verification == VERIFIED


@dataclass(frozen=True)
class Room:
    kind: str
    kind_confirmed: bool
    capacity: int | None
    capacity_provenance: str | None
    availability: Availability
    kinds: frozenset[str] = frozenset()
    kind_verification: str | None = None
    capacity_verification: str | None = None

    def __post_init__(self):
        if not self.kinds:
            object.__setattr__(self, "kinds", frozenset({self.kind}))


@dataclass(frozen=True)
class AttendanceGroup:
    enrollment: int | None
    provenance: str | None
    tags: frozenset[str] = frozenset()
    verification: str | None = None

    @property
    def is_verified(self) -> bool:
        return self.verification == VERIFIED


@dataclass(frozen=True)
class Offering:
    id: str
    course_code: str
    kind: str
    group_id: str
    teacher_label_id: str
    contact_provenance: str | None
    contact_verification: str | None = None
    group_ids: tuple[str, ...] = ()
    teacher_ids: tuple[str, ...] = ()
    resource_ids: tuple[str, ...] = ()

    def __post_init__(self):
        if not self.group_ids:
            object.__setattr__(self, "group_ids", (self.group_id,))
        if not self.teacher_ids:
            object.__setattr__(self, "teacher_ids", (self.teacher_label_id,))


@dataclass(frozen=True)
class MeetingBlock:
    offering: Offering
    index: int
    periods: int
    source_cell: str | None = None
    duration_minutes: int | None = None

    @property
    def id(self) -> str:
        return f"{self.offering.id}/{self.index}"


@dataclass(frozen=True)
class Meeting:
    """One candidate placement; optional fields are claims checked on import.

    ``end_minute`` is minutes since midnight, in the same local clock as the grid.
    With just a start slot and room, timing and teacher come from the fixed inputs.
    """

    offering_id: str
    block_index: int
    start_slot_id: str
    room_code: str
    teacher_label_id: str | None = None
    end_minute: int | None = None
    occupied_slot_ids: tuple[str, ...] | None = None
    teacher_label_ids: tuple[str, ...] | None = None

    @property
    def block_id(self) -> str:
        return f"{self.offering_id}/{self.block_index}"


@dataclass(frozen=True)
class Assignment:
    """The resolved time, teacher and room of a meeting, also used for a full lock."""

    time: TimeWindow
    teacher_label_id: str
    room_code: str
    teacher_label_ids: tuple[str, ...] = ()

    def __post_init__(self):
        if not self.teacher_label_ids:
            object.__setattr__(self, "teacher_label_ids", (self.teacher_label_id,))


@dataclass(frozen=True)
class SchedulingInputs:
    calendar: Calendar
    rooms: Mapping[str, Room]
    attendance_groups: Mapping[str, AttendanceGroup]
    teachers: Mapping[str, Availability]
    blocks: Mapping[str, MeetingBlock]
    unresolved_projects: Mapping[str, Offering]
    allowed_room_types_by_kind: Mapping[str, frozenset[str]]
    alias_groups: Mapping[str, tuple[str, ...]]
    unresolved_labels: frozenset[str]
    approved_substitutions: Mapping[str, str | Mapping[str, str]]
    locks: Mapping[str, Assignment]
    published: tuple[Meeting, ...]
    experimental: bool
    preferred_rooms: tuple[str, ...] = ()
    resources: Mapping[str, str] = field(default_factory=dict)
    teacher_preferences: Mapping[str, frozenset[str] | None] = field(default_factory=dict)
    soft_weights: Mapping[str, float] = field(default_factory=dict)

    @property
    def room_type_by_kind(self) -> Mapping[str, str]:
        """Compatibility view: the first allowed room type for each component."""
        return {
            kind: sorted(types)[0] if types else ""
            for kind, types in self.allowed_room_types_by_kind.items()
        }

    def teacher_for(self, offering: Offering) -> str:
        return self.teachers_for(offering)[0]

    def teachers_for(self, offering: Offering) -> tuple[str, ...]:
        replacement = self.approved_substitutions.get(offering.id)
        if isinstance(replacement, str):
            return (replacement,)
        if replacement is not None:
            return tuple(replacement.get(teacher, teacher) for teacher in offering.teacher_ids)
        return offering.teacher_ids


def _index(records, field):
    indexed = {record[field]: record for record in records}
    if len(indexed) != len(records):
        raise ValueError(f"Duplicate {field} in scheduling inputs")
    return indexed


def _minute(clock):
    try:
        hour, minute = map(int, clock.split(":"))
    except (AttributeError, ValueError) as error:
        raise ValueError(f"Invalid calendar time: {clock!r}") from error
    if not (0 <= hour <= 24 and 0 <= minute < 60 and (hour < 24 or minute == 0)):
        raise ValueError(f"Invalid calendar time: {clock!r}")
    return hour * 60 + minute


def _window(record):
    return TimeWindow(record["weekday"], _minute(record["start"]), _minute(record["end"]))


def _canonical_verification(record, default=UNKNOWN):
    """Read an explicit canonical verification state; source tags never imply it."""
    if record is None:
        return default
    value = record.get("verification")
    if value in (VERIFIED, UNVERIFIED, UNKNOWN):
        return value
    return default


def _slot_tags(row):
    tags = row.get("allowed_group_tags", [])
    if not isinstance(tags, list) or any(not isinstance(tag, str) or not tag for tag in tags):
        raise ValueError(f"Invalid allowed_group_tags for calendar slot {row.get('id')!r}")
    return frozenset(tags)


def _calendar(record, week_of):
    spacing = record.get("period_start_spacing_minutes")
    slot_minutes = record.get("single_period_elapsed_minutes")
    if (spacing is None) != (slot_minutes is None) or (spacing is not None and not 0 < slot_minutes <= spacing):
        raise ValueError("Uniform calendars require a positive period length and start spacing")
    slots = {}
    by_start = {}
    for slot_id, row in _index(record["periods"], "id").items():
        time = _window(row)
        if slot_minutes is not None and time.end - time.start != slot_minutes:
            raise ValueError(f"Calendar slot {slot_id} does not match the configured period length")
        slot = CalendarSlot(slot_id, time, _slot_tags(row))
        key = (time.weekday, time.start)
        if key in by_start:
            raise ValueError(f"Duplicate calendar start: {key}")
        slots[slot_id] = by_start[key] = slot
    by_day = {day: [] for day in WEEKDAYS}
    for slot in sorted(slots.values(), key=lambda item: item.time.start):
        by_day[slot.time.weekday].append(slot)
    next_slots = {}
    links = {row["id"]: row["next_period_id"] for row in record["periods"] if "next_period_id" in row}
    if spacing is not None and links:
        raise ValueError("next_period_id is only used on mixed calendars")
    for day_slots in by_day.values():
        for current, following in zip(day_slots, day_slots[1:]):
            if current.time.overlaps(following.time):
                raise ValueError("Calendar slots must not overlap")
            explicit = links.pop(current.id, None)
            if explicit is not None and explicit != following.id:
                raise ValueError(f"{current.id}: next_period_id must name the next period on the same day")
            if explicit is not None or current.time.end == following.time.start:
                next_slots[current.id] = following
    if links:
        raise ValueError("next_period_id must name the next period on the same day")

    approved = record.get("teaching_period_ids")
    teaching_slots = frozenset(slots if approved is None else approved)
    if teaching_slots - slots.keys():
        raise ValueError("Approved teaching slots reference an unknown calendar slot")

    closures, room_closures, dated = _closures(record.get("closures", ()), week_of)
    calendar = Calendar(
        MappingProxyType(slots), MappingProxyType(by_start), teaching_slots, spacing,
        tuple(closures), _canonical_verification(record),
        MappingProxyType({day: tuple(entries) for day, entries in by_day.items()}),
        MappingProxyType(next_slots), week_of, dated,
    )
    return calendar, room_closures


def _closures(records, week_of):
    closures = []
    room_closures = {}
    dated = False
    for row in records:
        room = row.get("room_code")
        if room is not None:
            room_closures.setdefault(room, [])
        if "date" in row:
            day = date.fromisoformat(row["date"])
            weekday = WEEKDAYS[day.weekday()]
            window = TimeWindow(weekday, _minute(row.get("start", "00:00")), _minute(row.get("end", "24:00")))
            dated |= row.get("hard", True)
            if week_of is None or not 0 <= (day - week_of).days < 7:
                continue
        else:
            window = _window(row)
        if row.get("hard", True):
            (closures if room is None else room_closures[room]).append(window)
    return closures, room_closures, dated


def _availability(record):
    if record is None:
        return Availability()
    default = record.get("default")
    if default not in {None, "ALL_PERMITTED_SLOTS"}:
        raise ValueError(f"Unknown availability default: {default!r}")
    return Availability(
        frozenset(record.get("unavailable_period_ids") or ()),
        tuple(_window(row) for row in record.get("unavailable_windows") or ()),
        record.get("provenance"),
        _canonical_verification(record),
    )


def _teachers(records):
    teachers = {}
    alias_groups = {}
    unresolved_labels = set()
    for record in records:
        label = record["id"]
        identity = record.get("identity") or {}
        status = identity.get("status")
        if status == "PROVISIONAL_ALIAS":
            group_id = identity.get("group_id") or label
            alias_groups.setdefault(group_id, []).append(label)
            # A group setting is not evidence about an individual alias.
            teachers[label] = Availability(verification=UNVERIFIED)
            continue
        if status == "UNRESOLVED":
            unresolved_labels.add(label)
        teachers[label] = _availability(record.get("availability"))
    return teachers, {group: tuple(members) for group, members in alias_groups.items()}, frozenset(unresolved_labels)


def _counts(value, label):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError(f"Invalid capacity or enrollment for {label}: {value!r}")
    return value


def _groups(records):
    groups = {}
    for record in records:
        group_id = record["id"]
        tags = record.get("tags") or []
        groups[group_id] = AttendanceGroup(
            _counts(record.get("size"), group_id),
            record.get("provenance"),
            frozenset(tags),
            _canonical_verification(record),
        )
    return groups


def _rooms(records):
    rooms = {}
    for record in records:
        code = record["code"]
        room_types = record.get("room_types") or [record.get("kind")]
        room_types = [kind for kind in room_types if kind]
        if not room_types:
            raise ValueError(f"Room {code} has no room type")
        kind_verification = record.get("kind_verification")
        if kind_verification is None:
            kind_confirmed = record.get("kind_confirmed") is True
        else:
            kind_confirmed = kind_verification == VERIFIED
        capacity_verification = record.get("capacity_verification")
        rooms[code] = Room(
            room_types[0], kind_confirmed,
            _counts(record.get("capacity"), code),
            record.get("capacity_provenance"),
            _availability(record.get("availability")),
            frozenset(room_types), kind_verification, capacity_verification,
        )
    return rooms


def _published(baseline, offerings, calendar):
    source_cells = {}
    meetings = []
    for row in baseline:
        offering = offerings[row["offering_id"]]
        index = row["session_index"]
        start = _minute(row["start"])
        slot = calendar.slots_by_start.get((row["weekday"], start))
        if slot is None or row.get("period_id") not in (None, slot.id):
            raise ValueError(f"Baseline session {offering.id}/{index} does not name a calendar start")
        end = _minute(row["end"]) if row.get("end") is not None else None
        if end is not None and end <= start:
            raise ValueError(f"Baseline session {offering.id}/{index} must end after it starts")
        meeting = Meeting(
            offering.id, index, slot.id, row["room_code"], offering.teacher_label_id, end,
            teacher_label_ids=offering.teacher_ids if len(offering.teacher_ids) > 1 else None,
        )
        meetings.append(meeting)
        source_cells[meeting.block_id] = row.get("source_cell")
    return tuple(meetings), source_cells


def build_inputs_from_profile(
    dataset: Mapping,
    policies: Mapping,
    *,
    approved_substitutions: Mapping[str, str | Mapping[str, str]] | None = None,
    teacher_availability_overrides: Mapping[str, Availability] | None = None,
    locks: Mapping[str, Assignment] | None = None,
    week_of: str | date | None = None,
) -> SchedulingInputs:
    """Build scheduling inputs from a canonical profile dataset and policy."""
    if isinstance(week_of, str):
        week_of = date.fromisoformat(week_of)
    if week_of is not None and (
        type(week_of) is not date or week_of.weekday() != 0 or week_of > date.max - timedelta(days=6)
    ):
        raise ValueError("week_of must be the ISO date of a Monday")
    calendar, room_closures = _calendar(dataset["calendar"], week_of)
    teachers, alias_groups, unresolved_labels = _teachers(dataset["teachers"])
    overrides = teacher_availability_overrides or {}
    if overrides.keys() - teachers.keys():
        raise ValueError("Teacher availability overrides reference an unknown label ID")
    teachers.update(overrides)

    groups = _groups(dataset["groups"])
    rooms = _rooms(dataset["rooms"])
    for code, windows in room_closures.items():
        if code not in rooms:
            raise ValueError(f"Calendar closure references unknown room {code!r}")
        availability = rooms[code].availability
        rooms[code] = replace(rooms[code], availability=replace(
            availability, unavailable_windows=(*availability.unavailable_windows, *windows),
        ))
    resources = {row["id"]: row["kind"] for row in dataset.get("resources", ())}
    preferences = {}
    for row in dataset["teachers"]:
        preference = row.get("preferences")
        # Old canonical profiles stored the original avoid_slot_ids key.
        avoided = None if preference is None else frozenset(preference.get("avoid_period_ids", preference.get("avoid_slot_ids", ())))
        if avoided is not None and avoided - calendar.slots.keys():
            raise ValueError(f"Preferences for {row['id']} reference an unknown calendar period")
        preferences[row["id"]] = avoided

    availability_by_resource = list(teachers.items()) + [(code, room.availability) for code, room in rooms.items()]
    for resource, availability in availability_by_resource:
        if availability.unavailable_slot_ids - calendar.slots.keys():
            raise ValueError(f"Availability for {resource} references an unknown calendar slot")

    raw_policy = policies.get("room_type_by_component", {})
    allowed_by_kind = {}
    for kind, value in raw_policy.items():
        types = [value] if isinstance(value, str) else list(value)
        if not types:
            raise ValueError(f"No allowed room type configured for component {kind!r}")
        allowed_by_kind[kind] = frozenset(types)
    # Room types that no component allows simply remain ineligible; they do not
    # invalidate the profile.

    offerings = {}
    unresolved_projects = {}
    for record in dataset["offerings"]:
        group_ids = offering_members(record, "group")
        teacher_ids = offering_members(record, "teacher")
        resource_ids = tuple(record.get("resource_ids", ()))
        offering = Offering(
            record["id"], record.get("course_code", record.get("course_id", "")),
            record["component_type"], group_ids[0], teacher_ids[0],
            record.get("contact_provenance"), record.get("contact_verification"),
            group_ids, teacher_ids, resource_ids,
        )
        if set(teacher_ids) - teachers.keys() or set(group_ids) - groups.keys() or set(resource_ids) - resources.keys():
            raise ValueError(f"Unknown teacher, attendance group or resource for {offering.id}")
        offerings[offering.id] = offering
        sessions = record.get("sessions")
        if record.get("unresolved_reason") or (not sessions and offering.kind not in allowed_by_kind):
            unresolved_projects[offering.id] = offering
        elif not sessions:
            raise ValueError(f"No valid contact plan for {offering.id}")
        elif offering.kind not in allowed_by_kind:
            raise ValueError(f"No room policy for {offering.kind} on {offering.id}")

    published, source_cells = _published(dataset.get("baseline", ()), offerings, calendar)

    blocks = {}
    for record in dataset["offerings"]:
        offering = offerings[record["id"]]
        if offering.id in unresolved_projects:
            continue
        sessions = record.get("sessions")
        for index, session in enumerate(sessions, 1):
            periods, duration = session_length(session, f"{offering.id} session {index}")
            block_id = f"{offering.id}/{index}"
            blocks[block_id] = MeetingBlock(offering, index, periods, source_cells.get(block_id), duration)

    for meeting in published:
        block = blocks.get(meeting.block_id)
        if block is None:
            raise ValueError(f"Baseline session {meeting.block_id} is not in the contact plan")
        if meeting.end_minute is None and not calendar.block_span(calendar.slots[meeting.start_slot_id], block):
            raise ValueError(f"Cannot determine the baseline end of {meeting.block_id}")

    substitutions = {}
    for offering_id, replacement in (approved_substitutions or {}).items():
        if offering_id not in offerings:
            raise ValueError(f"Approved substitution references unknown offering {offering_id!r}")
        assigned = offerings[offering_id].teacher_ids
        if isinstance(replacement, str) and len(assigned) == 1 and replacement in teachers:
            substitutions[offering_id] = replacement
        elif isinstance(replacement, Mapping):
            updated = {replacement.get(teacher, teacher) for teacher in assigned}
            if replacement.keys() - set(assigned) or updated - teachers.keys() or len(updated) != len(assigned):
                raise ValueError(f"Invalid approved teacher substitution for {offering_id!r}")
            substitutions[offering_id] = MappingProxyType(dict(replacement))
        else:
            raise ValueError(f"Approved substitution for {offering_id!r} must identify the assigned teacher")
    pinned = dict(locks or {})
    if pinned.keys() - blocks.keys():
        raise ValueError("Locks must reference required meeting blocks")
    quality = dataset.get("quality") or {}
    return SchedulingInputs(
        calendar, MappingProxyType(rooms), MappingProxyType(groups), MappingProxyType(teachers),
        MappingProxyType(blocks), MappingProxyType(unresolved_projects), MappingProxyType(allowed_by_kind),
        MappingProxyType(alias_groups), unresolved_labels, MappingProxyType(substitutions),
        MappingProxyType(pinned), published,
        bool(quality.get("experimental", dataset.get("experimental", False))),
        tuple(policies.get("preferred_rooms", ())),
        MappingProxyType(resources), MappingProxyType(preferences),
        MappingProxyType(dict(policies.get("soft_weights", {}))),
    )


def build_inputs(
    dataset: dict,
    settings: dict,
    *,
    approved_substitutions: Mapping[str, str | Mapping[str, str]] | None = None,
    teacher_availability_overrides: Mapping[str, Availability] | None = None,
    locks: Mapping[str, Assignment] | None = None,
    week_of: str | date | None = None,
) -> SchedulingInputs:
    """Build inputs from legacy Bahria JSON through the institution adapter.

    This compatibility entry point keeps the existing data files and tests
    working.  New code should load a saved profile instead.
    """
    from backend.adapters.bahria import legacy_to_canonical

    document = legacy_to_canonical(dataset, settings)
    return build_inputs_from_profile(
        document["dataset"], document["policies"],
        approved_substitutions=approved_substitutions,
        teacher_availability_overrides=teacher_availability_overrides,
        locks=locks,
        week_of=week_of,
    )


def load_inputs(dataset_path: str | Path, settings_path: str | Path, **overrides) -> SchedulingInputs:
    """Load the existing legacy JSON files, with the optional overrides accepted by build_inputs."""
    dataset = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    settings = json.loads(Path(settings_path).read_text(encoding="utf-8"))
    return build_inputs(dataset, settings, **overrides)
