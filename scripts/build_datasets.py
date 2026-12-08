"""Build the real and experimental datasets from the reviewed Fall 2026 workbook."""

import argparse
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import NamedTuple
from xml.etree import ElementTree as ET
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
WORKBOOK = "BS(CS) Timetable Fall 2026.xlsx"
WORKBOOK_SHA256 = "e83860e8a4cb1347672afb8eef4a4103e2681cfb7f3b58137dfa1288f1c54e19"
SETTINGS_FILE = "scheduling-assumptions.json"
XML = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
DAYS = dict(zip("FGHIJ", ("Mon", "Tue", "Wed", "Thu", "Fri")))
COURSE_TYPES = {"course": "LECTURE", "lab": "LAB", "project": "PROJECT"}
COMPONENT_ORDER = ("LECTURE", "LAB", "PROJECT")
ROOM_TYPES = {"LECTURE": "LECTURE", "LAB": "LAB"}
LECTURE_ROOMS = "B1 B2 F2 F3 F4 F5 FT4 FT5 FT7 T6".split()
LABS = {
    "E-L": None,
    "NW-L": "Networking Lab",
    "PL1": "Programming Lab",
    "PL2": "Programming Lab",
    "SL1": "Systems Lab",
    "SL2": "Systems Lab",
}

# The first label anchors the stable scheduling ID. These links are provisional.
TEACHER_ALIASES = {
    "Mr. Rizwan Khalid": ("Mr. Rizwan Kahlid", "Letter-order variant"),
    "Mr. M. Sauood": ("Mr. Sauood", "Omitted initial"),
    "Ms. Sundas Asghar": ("Ms. Sundas", "Shortened label"),
    "Mr. Zahid Bashir": ("Mr. Zahid", "Shortened label"),
    "Ms. Aqsa Javed": ("Ms. Aqsa", "Shortened label"),
    "Ms. Mehreen Tariq": ("Ms. Mehreen", "Shortened label"),
    "Mr. Dawood Akram": ("Dawood", "First-name-only label"),
    "Ms. Zoobia Fatima": ("Zoobia", "First-name-only label"),
}

SYNTHETIC_GROUPS = (
    ("SYN-SEC-01", "Computing foundations", 40),
    ("SYN-SEC-02", "Applied software development", 42),
    ("SYN-SEC-03", "Systems and infrastructure", 38),
    ("SYN-SEC-04", "Applied AI and data electives", 36),
)


class SyntheticTeacher(NamedTuple):
    id: str
    section_id: str
    role: str
    unavailable: tuple[str, str]
    avoid: str


SYNTHETIC_TEACHERS = (
    SyntheticTeacher("SYN-T001", "SYN-SEC-01", "Foundations lectures", ("Mon-08:30", "Fri-16:30"), "Tue-16:30"),
    SyntheticTeacher("SYN-T002", "SYN-SEC-01", "Foundations lectures and labs", ("Tue-08:30", "Thu-16:30"), "Wed-08:30"),
    SyntheticTeacher("SYN-T003", "SYN-SEC-02", "Software lectures", ("Mon-16:30", "Wed-08:30"), "Fri-08:30"),
    SyntheticTeacher("SYN-T004", "SYN-SEC-02", "Software lectures and labs", ("Wed-15:30", "Fri-08:30"), "Thu-08:30"),
    SyntheticTeacher("SYN-T005", "SYN-SEC-03", "Systems lectures", ("Tue-08:30", "Thu-15:30"), "Mon-08:30"),
    SyntheticTeacher("SYN-T006", "SYN-SEC-03", "Infrastructure lectures and labs", ("Mon-10:30", "Wed-16:30"), "Fri-16:30"),
    SyntheticTeacher("SYN-T007", "SYN-SEC-04", "AI and data lectures", ("Thu-08:30", "Fri-15:30"), "Tue-08:30"),
    SyntheticTeacher("SYN-T008", "SYN-SEC-04", "Data electives and labs", ("Tue-14:30", "Wed-08:30"), "Mon-16:30"),
)


class SyntheticCourse(NamedTuple):
    number: int
    title: str
    type: str
    credits: int
    teacher_id: str


SYNTHETIC_COURSES = (
    SyntheticCourse(1, "Introductory Computational Thinking", "LECTURE", 3, "SYN-T001"),
    SyntheticCourse(2, "Computer Literacy and Tools", "LECTURE", 2, "SYN-T001"),
    SyntheticCourse(3, "Discrete Reasoning for Computing", "LECTURE", 3, "SYN-T001"),
    SyntheticCourse(4, "Applied Technical Communication", "LECTURE", 2, "SYN-T001"),
    SyntheticCourse(5, "Data and Information Basics", "LECTURE", 2, "SYN-T002"),
    SyntheticCourse(6, "Web Fundamentals", "LECTURE", 2, "SYN-T002"),
    SyntheticCourse(7, "Computational Thinking Lab", "LAB", 1, "SYN-T002"),
    SyntheticCourse(8, "Computer Tools Lab", "LAB", 1, "SYN-T002"),
    SyntheticCourse(9, "Web Fundamentals Lab", "LAB", 1, "SYN-T002"),
    SyntheticCourse(10, "Applied Object-Oriented Design", "LECTURE", 3, "SYN-T003"),
    SyntheticCourse(11, "Practical Relational Data Management", "LECTURE", 3, "SYN-T003"),
    SyntheticCourse(12, "Software Verification Methods", "LECTURE", 2, "SYN-T003"),
    SyntheticCourse(13, "Human-Centered Interface Design", "LECTURE", 2, "SYN-T003"),
    SyntheticCourse(14, "Backend Service Development", "LECTURE", 3, "SYN-T004"),
    SyntheticCourse(15, "Software Project Planning", "LECTURE", 2, "SYN-T004"),
    SyntheticCourse(16, "Object-Oriented Design Lab", "LAB", 1, "SYN-T004"),
    SyntheticCourse(17, "Relational Data Management Lab", "LAB", 1, "SYN-T004"),
    SyntheticCourse(18, "Backend Services Lab", "LAB", 1, "SYN-T004"),
    SyntheticCourse(19, "Systems Architecture and Performance", "LECTURE", 3, "SYN-T005"),
    SyntheticCourse(20, "Network Protocol Analysis", "LECTURE", 3, "SYN-T005"),
    SyntheticCourse(21, "Secure Systems Engineering", "LECTURE", 3, "SYN-T005"),
    SyntheticCourse(22, "Cloud Infrastructure Fundamentals", "LECTURE", 2, "SYN-T005"),
    SyntheticCourse(23, "Parallel and Concurrent Programming", "LECTURE", 3, "SYN-T006"),
    SyntheticCourse(24, "Systems Reliability and Monitoring", "LECTURE", 2, "SYN-T006"),
    SyntheticCourse(25, "Network Protocol Analysis Lab", "LAB", 1, "SYN-T006"),
    SyntheticCourse(26, "Secure Systems Engineering Lab", "LAB", 1, "SYN-T006"),
    SyntheticCourse(27, "Cloud Infrastructure Lab", "LAB", 1, "SYN-T006"),
    SyntheticCourse(28, "Applied Machine Learning", "LECTURE", 2, "SYN-T007"),
    SyntheticCourse(29, "Statistical Modeling for Computing", "LECTURE", 3, "SYN-T007"),
    SyntheticCourse(30, "Visual Computing Fundamentals", "LECTURE", 2, "SYN-T007"),
    SyntheticCourse(31, "Data Pipeline Engineering", "LECTURE", 3, "SYN-T007"),
    SyntheticCourse(32, "Responsible AI Practice", "LECTURE", 2, "SYN-T008"),
    SyntheticCourse(33, "Elective Seminar in Data Products", "LECTURE", 2, "SYN-T008"),
    SyntheticCourse(34, "Applied Machine Learning Lab", "LAB", 1, "SYN-T008"),
    SyntheticCourse(35, "Data Pipeline Engineering Lab", "LAB", 1, "SYN-T008"),
)


def record(classification, **fields):
    return {"source_classification": classification, **fields}


def annotate_component_types(course_codes, course_variants):
    """Record which source component types actually exist for each code.

    A code is not given a lab (or a lecture) unless a matching source variant
    exists. The field is derived from the source row's type column.
    """
    types_by_code = defaultdict(set)
    for variant in course_variants:
        types_by_code[variant["code"]].add(variant["type"])
    for course in course_codes:
        course["component_types"] = [
            kind for kind in COMPONENT_ORDER if kind in types_by_code[course["code"]]
        ]


def read_source_rows(path):
    workbook = path.read_bytes()
    if sha256(workbook).hexdigest() != WORKBOOK_SHA256:
        raise ValueError("Workbook differs from the reviewed Fall 2026 file. Audit the new source before building.")

    with ZipFile(BytesIO(workbook)) as archive:
        shared = ET.fromstring(archive.read("xl/sharedStrings.xml"))
        strings = ["".join(text.text or "" for text in item.findall(".//x:t", XML)) for item in shared]
        sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))

    rows = []
    for row in sheet.findall(".//x:row", XML):
        cells = {}
        for cell in row.findall("x:c", XML):
            value = cell.findtext("x:v", namespaces=XML)
            if value is not None:
                column = cell.attrib["r"].rstrip("0123456789")
                cells[column] = strings[int(value)] if cell.get("t") == "s" else int(value)
        if cells:
            rows.append(record("REAL", row=int(row.attrib["r"]), cells=cells))
    return rows


def build_real(source_rows):
    data = {
        "schema_version": 1,
        "dataset": "FALL_2026_REAL",
        "source": record("REAL", file=WORKBOOK, sheet="BSCS", populated_range="A1:K115", sha256=WORKBOOK_SHA256),
        "source_rows": source_rows,
        "course_codes": [],
        "course_variants": [],
        "sections": [],
        "allied_groups": [],
        "teacher_labels": [],
        "rooms": [],
        "offerings": [],
        "observed_sessions": [],
    }
    codes = set()
    room_codes = set()
    variants = {}
    teachers = {}
    meeting_pattern = re.compile(r"(\d{1,2}:\d{2})-(\d{1,2}:\d{2})\(([^()]+)\)")

    for source_row in source_rows[2:]:
        row = source_row["row"]
        cells = {
            column: value for column, value in source_row["cells"].items()
            if not isinstance(value, str) or value.strip()
        }
        if "A" not in cells:
            allied = cells["B"].startswith("Semester-0A (Allied Courses)")
            group_id = f"{'ALLIED' if allied else 'SEC'}-{row:03}"
            table = "allied_groups" if allied else "sections"
            data[table].append(record("REAL", id=group_id, label=cells["B"], source_cell=f"B{row}"))
            continue

        code = cells["A"].strip()
        title = cells["B"].strip()
        credits = cells["D"]
        kind = COURSE_TYPES[cells["K"].strip().lower()]
        label = cells["E"].strip()
        if code not in codes:
            data["course_codes"].append(record("REAL", code=code))
            codes.add(code)
        definition = (code, title, credits, kind)
        if definition not in variants:
            variant_id = f"C{len(variants) + 1:03}"
            variants[definition] = variant_id
            data["course_variants"].append(record(
                "REAL", id=variant_id, code=code, title=title, credit_hours=credits, type=kind,
            ))
        if label not in teachers:
            teachers[label] = record("REAL", id=f"T{len(teachers) + 1:03}", label=label, source_cells=[])
        teacher = teachers[label]
        teacher["source_cells"].append(f"E{row}")
        offering_id = f"O-{row:03}"
        data["offerings"].append(record(
            "REAL", id=offering_id, course_variant_id=variants[definition], attendance_group_id=group_id,
            teacher_label_id=teacher["id"], status_raw=cells["C"], source_row=row,
        ))

        for column, weekday in DAYS.items():
            if column not in cells:
                continue
            source_cell = f"{column}{row}"
            match = meeting_pattern.fullmatch(cells[column])
            if match is None:
                raise ValueError(f"Unrecognized booking in BSCS!{source_cell}: {cells[column]!r}")
            start, end, room = match.groups()
            room_codes.add(room)
            data["observed_sessions"].append(record(
                "REAL", id=f"M-{source_cell}", offering_id=offering_id, source_cell=source_cell,
                weekday=weekday, start_raw=start, end_raw=end, room_code=room,
            ))

    data["teacher_labels"] = list(teachers.values())
    data["rooms"] = [record("REAL", code=code) for code in sorted(room_codes)]
    annotate_component_types(data["course_codes"], data["course_variants"])
    return data


def availability(classification, unavailable=()):
    return record(classification, default="ALL_PERMITTED_SLOTS", unavailable_slot_ids=list(unavailable))


def real_teacher_profiles(teacher_labels):
    label_ids = {row["label"]: row["id"] for row in teacher_labels}
    profiles = []
    alternate_labels = {alternate for alternate, _ in TEACHER_ALIASES.values()}
    for label, label_id in label_ids.items():
        if label in alternate_labels:
            continue
        member_ids = [label_id]
        status = "WORKBOOK_LABEL"
        note = None
        if label in TEACHER_ALIASES:
            alternate, note = TEACHER_ALIASES[label]
            member_ids.append(label_ids[alternate])
            status = "PROVISIONAL_ALIAS_GROUP"
        elif label.startswith("ODL/"):
            status = "UNRESOLVED_COMPOSITE_LABEL"
            note = "Workbook does not identify what ODL/ denotes."
        profiles.append(record(
            "ASSUMED", id=f"REAL-{label_id}", primary_label_id=label_id, label_ids=member_ids,
            identity_status=status, identity_note=note, availability=availability("ASSUMED"), preferences=None,
        ))
    return profiles


def daytime_minutes(text):
    hour, minute = map(int, text.split(":"))
    # Reviewed daytime interpretation of the workbook's AM/PM-free text.
    return (hour + 12 if hour < 8 else hour) * 60 + minute


def clock(minutes):
    hour, minute = divmod(minutes, 60)
    return f"{hour:02}:{minute:02}"


def build_settings(real):
    observed_timing = []
    timing_by_offering = defaultdict(list)
    starts_by_day = defaultdict(set)
    for session in real["observed_sessions"]:
        start = daytime_minutes(session["start_raw"])
        end = daytime_minutes(session["end_raw"])
        starts = range(start, end, 60)
        if not starts or end - start != 60 * len(starts) - 5:
            raise ValueError(f"Unexpected period pattern in BSCS!{session['source_cell']}")
        timing = record(
            "ASSUMED", session_id=session["id"], start=clock(start), end=clock(end),
            elapsed_minutes=end - start, period_count=len(starts),
        )
        observed_timing.append(timing)
        timing_by_offering[session["offering_id"]].append(timing)
        starts_by_day[session["weekday"]].update(starts)

    room_settings = []
    for room in real["rooms"]:
        code = room["code"]
        in_basement = code in ("B1", "B2")
        room_settings.append(record(
            "ASSUMED", room_code=code, room_type="LAB" if code in LABS else "LECTURE",
            classification_basis="CONFIRMED_PROJECT_SPECIFICATION",
            lab_label=LABS.get(code), lab_function="GENERAL_PURPOSE_COMPUTER_LAB" if code in LABS else None,
            location="Basement" if in_basement else None, building=None, capacity=45,
            capacity_provenance="ASSUMED", availability=availability("ASSUMED"),
        ))

    contact_requirements = []
    for offering in real["offerings"]:
        meetings = timing_by_offering[offering["id"]]
        contact_requirements.append(record(
            "ASSUMED", offering_id=offering["id"],
            basis="OBSERVED_SESSION_LENGTHS" if meetings else "AWAITING_PROJECT_CONTACT_RULE",
            session_lengths_periods=[m["period_count"] for m in meetings] if meetings else None,
            observed_elapsed_minutes=sum(m["elapsed_minutes"] for m in meetings) if meetings else None,
        ))

    return {
        "schema_version": 1,
        "workbook_sha256": WORKBOOK_SHA256,
        "room_compatibility": record(
            "REAL", status="CONFIRMED_PROJECT_REQUIREMENT",
            classification_basis="CONFIRMED_PROJECT_SPECIFICATION",
            room_type_by_session_type=ROOM_TYPES,
        ),
        "calendar": record(
            "ASSUMED", approved_teaching_slots=None, friday_prayer_window=None, csp_event_windows=None,
            period_start_spacing_minutes=60, single_period_elapsed_minutes=55,
            slots=[
                record(
                    "ASSUMED", id=f"{day}-{clock(start)}", weekday=day, start=clock(start), end=clock(start + 55),
                    eligibility="ALLIED_ONLY" if start >= 17 * 60 + 30 else "ALL_GROUPS",
                )
                for day in DAYS.values() for start in sorted(starts_by_day[day])
            ],
        ),
        "room_settings": room_settings,
        "group_sizes": [
            record("ASSUMED", attendance_group_id=group["id"], student_count=45)
            for group in real["sections"] + real["allied_groups"]
        ],
        "teacher_profiles": real_teacher_profiles(real["teacher_labels"]),
        "observed_timing": observed_timing,
        "contact_requirements": contact_requirements,
    }


def build_experimental(real):
    data = {**real, "dataset": "FALL_2026_EXPERIMENTAL"}
    synthetic_sections = [
        record("SYNTHETIC", id=group_id, label=f"Synthetic: {label}", source_cell=None)
        for group_id, label, _ in SYNTHETIC_GROUPS
    ]
    synthetic_labels = [
        record("SYNTHETIC", id=teacher.id, label=f"Synthetic instructor: {teacher.role}", source_cells=[])
        for teacher in SYNTHETIC_TEACHERS
    ]
    synthetic_profiles = [
        record(
            "SYNTHETIC", id=teacher.id, primary_label_id=teacher.id, label_ids=[teacher.id],
            identity_status="SYNTHETIC", identity_note=None,
            availability=availability("SYNTHETIC", teacher.unavailable),
            preferences=record("SYNTHETIC", avoid_slot_ids=[teacher.avoid]),
        )
        for teacher in SYNTHETIC_TEACHERS
    ]
    group_by_teacher = {teacher.id: teacher.section_id for teacher in SYNTHETIC_TEACHERS}
    codes, variants, offerings, contact_requirements = [], [], [], []
    contact_lengths = {("LECTURE", 2): [2], ("LECTURE", 3): [1, 2], ("LAB", 1): [3]}
    for course in SYNTHETIC_COURSES:
        code = f"SYN-C{course.number:03}"
        variant_id = f"{code}-V1"
        offering_id = f"SYN-O{course.number:03}"
        codes.append(record("SYNTHETIC", code=code))
        variants.append(record(
            "SYNTHETIC", id=variant_id, code=code, title=course.title, credit_hours=course.credits, type=course.type,
        ))
        offerings.append(record(
            "SYNTHETIC", id=offering_id, course_variant_id=variant_id,
            attendance_group_id=group_by_teacher[course.teacher_id],
            teacher_label_id=course.teacher_id, status_raw=None, source_row=None,
        ))
        contact_requirements.append(record(
            "SYNTHETIC", offering_id=offering_id, basis="SYNTHETIC_EXPERIMENT",
            session_lengths_periods=contact_lengths[(course.type, course.credits)], observed_elapsed_minutes=None,
        ))

    data.update(
        course_codes=real["course_codes"] + codes,
        course_variants=real["course_variants"] + variants,
        sections=real["sections"] + synthetic_sections,
        teacher_labels=real["teacher_labels"] + synthetic_labels,
        offerings=real["offerings"] + offerings,
        experiment=record(
            "ASSUMED", course_code_target=101,
            course_target_status="PENDING_ADVISOR_CONFIRMATION",
            course_target_counts_project_codes=True,
            semester_section_target=16,
        ),
        synthetic_scheduling={
            "teacher_profiles": synthetic_profiles,
            "group_sizes": [
                record("SYNTHETIC", attendance_group_id=group_id, student_count=count)
                for group_id, _, count in SYNTHETIC_GROUPS
            ],
            "contact_requirements": contact_requirements,
        },
    )
    annotate_component_types(data["course_codes"], data["course_variants"])
    return data


def unique_by(rows, field):
    indexed = {row[field]: row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError(f"Duplicate {field} in dataset records")
    return indexed


def validate_course_components(dataset, label, expected_offering_types):
    codes = unique_by(dataset["course_codes"], "code")
    variants = unique_by(dataset["course_variants"], "id")
    component_types = defaultdict(set)
    offering_types = defaultdict(int)

    for variant in variants.values():
        if variant["type"] not in COMPONENT_ORDER:
            raise ValueError(f"{label} variant {variant['id']} has an unknown course type.")
        if variant["code"] not in codes:
            raise ValueError(f"{label} variant {variant['id']} has no catalogue code.")
        component_types[variant["code"]].add(variant["type"])

    for code, course in codes.items():
        expected = [kind for kind in COMPONENT_ORDER if kind in component_types[code]]
        if not expected:
            raise ValueError(f"{label} code {code} has no lecture, lab or project component.")
        if course.get("component_types") != expected:
            raise ValueError(f"{label} code {code} has an incorrect component summary.")

    for offering in dataset["offerings"]:
        variant = variants.get(offering["course_variant_id"])
        if variant is None:
            raise ValueError(f"{label} offering {offering['id']} has no course variant.")
        if variant["type"] not in codes[variant["code"]]["component_types"]:
            raise ValueError(f"{label} offering {offering['id']} is not backed by its source type.")
        offering_types[variant["type"]] += 1

    if dict(offering_types) != expected_offering_types:
        raise ValueError(f"{label} offering types differ from the reviewed course-type counts.")


def validate_contact_requirements(dataset, requirements, label):
    variants = unique_by(dataset["course_variants"], "id")
    offerings = unique_by(dataset["offerings"], "id")
    required = unique_by(requirements, "offering_id")
    observed_offerings = {session["offering_id"] for session in dataset["observed_sessions"]}

    if required.keys() != offerings.keys():
        raise ValueError(f"{label} contact requirements do not match its offerings.")
    for offering_id, offering in offerings.items():
        kind = variants[offering["course_variant_id"]]["type"]
        plan = required[offering_id]
        if kind == "PROJECT":
            if plan["session_lengths_periods"] is not None:
                raise ValueError(f"{label} project {offering_id} must remain unresolved.")
            if offering_id in observed_offerings:
                raise ValueError(f"{label} project {offering_id} unexpectedly has an observed meeting.")
        elif not plan["session_lengths_periods"]:
            raise ValueError(f"{label} {kind.lower()} {offering_id} has no observed contact plan.")


def validate(real, extended, settings):
    expected_rooms = set(LECTURE_ROOMS) | LABS.keys()
    if set(unique_by(real["rooms"], "code")) != expected_rooms:
        raise ValueError("Room types in the project specification do not cover the source inventory.")
    if (len(real["course_codes"]), len(real["sections"]), len(real["allied_groups"])) != (66, 12, 1):
        raise ValueError("The source inventory differs from the reviewed Fall 2026 counts.")
    if (len(extended["course_codes"]), len(extended["sections"])) != (101, 16):
        raise ValueError("The experimental targets are 101 codes and 16 semester sections.")
    validate_course_components(real, "Real", {"LECTURE": 66, "LAB": 31, "PROJECT": 3})
    validate_course_components(extended, "Experimental", {"LECTURE": 90, "LAB": 42, "PROJECT": 3})
    if real["source"]["source_classification"] != "REAL":
        raise ValueError("The source reference must retain its provenance.")
    for table in ("source_rows", "course_codes", "course_variants", "sections", "allied_groups",
                  "teacher_labels", "rooms", "offerings", "observed_sessions"):
        if any(row["source_classification"] != "REAL" for row in real[table]):
            raise ValueError(f"Real dataset table {table} contains a non-real record.")
    for table in ("sections", "teacher_labels", "course_codes", "course_variants", "offerings"):
        if any(row["source_classification"] not in {"REAL", "SYNTHETIC"} for row in extended[table]):
            raise ValueError(f"Experimental table {table} has an invalid classification.")
    synthetic_tables = (
        extended["synthetic_scheduling"]["teacher_profiles"],
        extended["synthetic_scheduling"]["group_sizes"],
        extended["synthetic_scheduling"]["contact_requirements"],
    )
    if any(row["source_classification"] != "SYNTHETIC" for table in synthetic_tables for row in table):
        raise ValueError("Synthetic planning inputs must stay SYNTHETIC.")
    if extended["experiment"]["source_classification"] != "ASSUMED":
        raise ValueError("The experimental target metadata must stay ASSUMED.")
    if settings["room_compatibility"]["source_classification"] != "REAL":
        raise ValueError("Confirmed room compatibility should be recorded as real project input.")
    if settings["room_compatibility"]["room_type_by_session_type"] != ROOM_TYPES:
        raise ValueError("Room compatibility must keep lectures in lecture rooms and labs in labs.")
    if settings["calendar"]["source_classification"] != "ASSUMED":
        raise ValueError("The provisional calendar must stay ASSUMED.")
    for table in ("room_settings", "group_sizes", "teacher_profiles", "observed_timing", "contact_requirements"):
        if any(row["source_classification"] != "ASSUMED" for row in settings[table]):
            raise ValueError(f"Scheduling settings table {table} must stay ASSUMED.")
    if any(slot["source_classification"] != "ASSUMED" for slot in settings["calendar"]["slots"]):
        raise ValueError("Provisional calendar slots must stay ASSUMED.")

    synthetic = extended["synthetic_scheduling"]
    validate_contact_requirements(real, settings["contact_requirements"], "Real")
    validate_contact_requirements(
        extended,
        settings["contact_requirements"] + synthetic["contact_requirements"],
        "Experimental",
    )
    labelled_profiles = [
        {"label_id": label_id} for profile in settings["teacher_profiles"] + synthetic["teacher_profiles"]
        for label_id in profile["label_ids"]
    ]
    teacher_label_ids = unique_by(extended["teacher_labels"], "id").keys()
    if unique_by(labelled_profiles, "label_id").keys() != teacher_label_ids:
        raise ValueError("Each teacher label must resolve to exactly one scheduling profile.")
    groups = unique_by(extended["sections"] + extended["allied_groups"], "id")
    sizes = unique_by(settings["group_sizes"] + synthetic["group_sizes"], "attendance_group_id")
    offerings = unique_by(extended["offerings"], "id")
    requirements = unique_by(settings["contact_requirements"] + synthetic["contact_requirements"], "offering_id")
    codes = unique_by(extended["course_codes"], "code")
    variants = unique_by(extended["course_variants"], "id")
    if sizes.keys() != groups.keys() or requirements.keys() != offerings.keys():
        raise ValueError("Every attendance group and offering needs a matching settings record.")
    for offering in offerings.values():
        variant = variants[offering["course_variant_id"]]
        if variant["code"] not in codes or offering["teacher_label_id"] not in teacher_label_ids:
            raise ValueError(f"Invalid course or instructor reference: {offering['id']}")
        if offering["attendance_group_id"] not in groups:
            raise ValueError(f"Invalid attendance group reference: {offering['id']}")
    slots = {slot["id"] for slot in settings["calendar"]["slots"] if slot["eligibility"] == "ALL_GROUPS"}
    for profile in synthetic["teacher_profiles"]:
        blocked = set(profile["availability"]["unavailable_slot_ids"])
        avoided = set(profile["preferences"]["avoid_slot_ids"])
        if not (blocked | avoided) <= slots or blocked & avoided:
            raise ValueError(f"Invalid synthetic availability/preferences for {profile['id']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare generated files without writing them.")
    args = parser.parse_args()
    real = build_real(read_source_rows(ROOT / WORKBOOK))
    settings = build_settings(real)
    experimental = build_experimental(real)
    validate(real, experimental, settings)

    output = ROOT / "data"
    datasets = {
        "fall-2026.real.json": real,
        "fall-2026.experimental.json": experimental,
        SETTINGS_FILE: settings,
    }
    serialized = {name: json.dumps(data, ensure_ascii=False, indent=2) + "\n" for name, data in datasets.items()}
    if args.check:
        stale = [
            name for name, content in serialized.items()
            if not (output / name).is_file() or (output / name).read_text(encoding="utf-8") != content
        ]
        if stale:
            parser.exit(1, "Generated files need rebuilding: " + ", ".join(stale) + "\n")
        print("Both datasets and the scheduling assumptions match the reviewed workbook and experiment definitions.")
        return

    output.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output) as staging_path:
        staging = Path(staging_path)
        for name, content in serialized.items():
            (staging / name).write_text(content, encoding="utf-8", newline="\n")
        for name in serialized:
            (staging / name).replace(output / name)
    for name in datasets:
        print(f"Wrote data/{name}")


if __name__ == "__main__":
    main()
