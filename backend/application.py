"""The profile-based generation, repair, revision and export workflow."""

from collections.abc import Mapping
import csv
from dataclasses import asdict, replace
from datetime import timedelta
from io import StringIO
from types import MappingProxyType

from backend.profiles import ProfileError
from backend.profiles.timetables import TimetableStore
from backend.scheduler.constraints import check_placement
from backend.scheduler.curriculum import compare_semester, load_canonical_dataset
from backend.scheduler.inputs import WEEKDAYS, Meeting
from backend.scheduler.optimizer import PreparedSolver, SearchConfig
from backend.scheduler.schema import DEFAULT_SOFT_WEIGHTS


def _summary(summary):
    record = asdict(summary)
    del record["directory"]
    return record


def _active_details(loaded):
    return {
        "profile": _summary(loaded.summary()),
        "groups": loaded.dataset["groups"],
        "teachers": [{key: row[key] for key in ("id", "label")} for row in loaded.dataset["teachers"]],
        "rooms": [row["code"] for row in loaded.dataset["rooms"]],
        "periods": loaded.dataset["calendar"]["periods"],
        "weights": {**DEFAULT_SOFT_WEIGHTS, **loaded.policies.get("soft_weights", {})},
    }


def _clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _schedule_rows(profile, inputs, meetings):
    groups = {row["id"]: row["label"] for row in profile.dataset["groups"]}
    labels = {row["id"]: row["label"] for row in profile.dataset["teachers"]}
    titles = {row["id"]: row["title"] for row in profile.dataset["offerings"]}
    rows = []
    for meeting in meetings:
        block = inputs.blocks[meeting.block_id]
        checked, issues = check_placement(inputs, block, meeting)
        if issues:
            raise RuntimeError(f"Invalid placement for {meeting.block_id} after final validation")
        interval = checked.assignment.time
        day = WEEKDAYS.index(interval.weekday)
        calendar_date = inputs.calendar.week_of + timedelta(days=day) if inputs.calendar.week_of else None
        rows.append({
            "block_id": block.id, "course_code": block.offering.course_code, "title": titles[block.offering.id],
            "component": block.offering.kind, "weekday": interval.weekday,
            "date": calendar_date.isoformat() if calendar_date else None,
            "start": _clock(interval.start), "end": _clock(interval.end), "room": meeting.room_code,
            "group_ids": block.offering.group_ids, "groups": [groups[group] for group in block.offering.group_ids],
            "teacher_ids": checked.assignment.teacher_label_ids,
            "teachers": [labels[teacher] for teacher in checked.assignment.teacher_label_ids],
            "resource_ids": block.offering.resource_ids,
        })
    return sorted(rows, key=lambda row: (WEEKDAYS.index(row["weekday"]), row["start"], row["room"], row["block_id"]))


def _apply_exceptions(inputs, exceptions):
    teachers, rooms = dict(inputs.teachers), dict(inputs.rooms)
    if not isinstance(exceptions, list):
        raise ProfileError("exceptions must be a list")
    for entry in exceptions:
        if not isinstance(entry, Mapping):
            raise ProfileError("Each exception must identify a teacher or room and a period")
        kind, resource, period = (entry.get(key) for key in ("kind", "id", "period_id"))
        by_id = teachers if kind == "teacher" else rooms if kind == "room" else {}
        if not isinstance(resource, str) or resource not in by_id:
            raise ProfileError("Choose a known teacher or room for the exception.")
        if not isinstance(period, str) or period not in inputs.calendar.slots:
            raise ProfileError("Choose a known period for the exception.")
        if kind == "teacher":
            availability = teachers[resource]
            teachers[resource] = replace(availability, unavailable_slot_ids=availability.unavailable_slot_ids | {period})
        else:
            room = rooms[resource]
            availability = replace(room.availability, unavailable_slot_ids=room.availability.unavailable_slot_ids | {period})
            rooms[resource] = replace(room, availability=availability)
    return replace(inputs, teachers=MappingProxyType(teachers), rooms=MappingProxyType(rooms))


class TimetableApplication:
    def __init__(self, profiles):
        self.profiles = profiles
        self.revisions = TimetableStore(profiles)

    def state(self):
        profiles = [_summary(summary) for summary in self.profiles.list_profiles()]
        active = self.profiles.active_profile_id()
        return {
            "profiles": profiles,
            "active": _active_details(self.profiles.load(active)) if active else None,
            "selection": self.profiles.last_selection(active),
            "timetables": self.revisions.list(active) if active else [],
        }

    def profile_documents(self, profile_id):
        loaded = self.profiles.load(profile_id)
        return {key: getattr(loaded, key) for key in ("dataset", "policies", "curriculum")}

    def manage_profile(self, body):
        action, profile_id = body.get("action"), body.get("profile_id")
        operations = {
            "activate": self.profiles.activate, "default": self.profiles.set_default,
            "delete": self.profiles.delete, "recover": self.profiles.recover,
        }
        if action in operations:
            operations[action](profile_id)
        elif action in ("import", "edit"):
            documents = {key: body[key] for key in ("dataset", "policies", "curriculum") if key in body}
            if action == "import":
                if "dataset" not in documents or "policies" not in documents:
                    raise ProfileError("Import a dataset and a room policy document.")
                self.profiles.import_profile(profile_id, **documents)
            else:
                self.profiles.save_correction(profile_id, note=body.get("note"), **documents)
        else:
            raise ProfileError("Unknown profile operation")
        return self.state()

    def active_revision(self, timetable_id):
        active = self.profiles.active_profile_id()
        if active is None:
            raise ProfileError("No active profile is selected.")
        return self.revisions.load(active, timetable_id)

    def generate(self, body):
        programme, semester, section = (body.get(key) for key in ("programme", "semester", "section"))
        if not isinstance(programme, str) or type(semester) is not int or not isinstance(section, str):
            raise ProfileError("Choose a programme, semester and section.")
        config = SearchConfig(**body.get("config", {}))
        profile, group = self.profiles.select_active(programme, semester, section)
        # Reject a stale browser selection before running another institution's data.
        if body.get("expected_profile_id", profile.profile_id) != profile.profile_id:
            raise ProfileError("The active profile changed. Reload the profile before generating.")
        parent_id = body.get("baseline_id")
        exceptions = body.get("exceptions", [])
        if not config.repair and (exceptions or parent_id is not None):
            raise ProfileError("Choose the repair workflow for closures or a saved baseline.")
        week_of = body.get("week_of")
        parent = self.revisions.load(profile.profile_id, parent_id) if parent_id is not None else None
        if parent is not None:
            if profile.revision != parent["profile_revision"]:
                raise ProfileError("The baseline was saved with another profile revision. Load it for viewing or repair the current published baseline.")
            if "week_of" not in body:
                week_of = parent["week_of"]
            if week_of == parent["week_of"] and isinstance(exceptions, list):
                exceptions = [*parent["exceptions"], *exceptions]
        inputs = profile.scheduling_inputs(week_of=week_of)
        if config.repair and parent is None and not inputs.published:
            raise ProfileError("This profile has no published timetable. Generate and save a baseline first.")
        inputs = _apply_exceptions(inputs, exceptions)
        if parent is not None:
            published = tuple(Meeting(**row) for row in parent["meetings"])
            inputs = replace(inputs, published=published)

        result = PreparedSolver(inputs).solve(body.get("algorithm", "initial"), config)
        document = asdict(result)
        document.update(
            profile_id=profile.profile_id, profile_revision=profile.revision,
            institution=profile.institution, term=profile.term, parent_id=parent_id,
            selection={"programme": programme, "semester": semester, "section": section},
            week_of=inputs.calendar.week_of.isoformat() if inputs.calendar.week_of else None,
            exceptions=exceptions, rows=_schedule_rows(profile, inputs, result.meetings),
        )
        version = group.get("curriculum_version_id")
        if version and profile.curriculum_versions:
            document["curriculum"] = asdict(compare_semester(
                profile.roadmap(), programme, version, semester, load_canonical_dataset(profile.dataset), section,
            ))
        return document


def timetable_csv(result, *, group_id=None, teacher_id=None):
    if result["status"] != "COMPLETE":
        raise ProfileError("Generate a feasible timetable before exporting.")
    output = StringIO(newline="")
    writer = csv.writer(output)
    keys = ("date", "weekday", "start", "end", "course_code", "title", "component", "room", "groups", "teachers", "block_id")
    writer.writerow(keys)
    for row in result["rows"]:
        if group_id and group_id not in row["group_ids"]:
            continue
        if teacher_id and teacher_id not in row["teacher_ids"]:
            continue
        values = []
        for key in keys:
            value = "; ".join(row[key]) if key in ("groups", "teachers") else row[key]
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                value = "'" + value
            values.append(value)
        writer.writerow(values)
    return output.getvalue()
