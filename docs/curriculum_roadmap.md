# Curriculum roadmap dataset

## Existing-data audit

Before this addition, the project had no curriculum roadmap records. The normalized workbook datasets contained actual sections, offerings, teacher labels, rooms, and observed sessions only. There was no programme, curriculum-version, semester-plan, prerequisite, or elective-requirement array.

The roadmap is therefore a new, separate dataset. It does not replace or duplicate the workbook-derived `course_variants`, `offerings`, or `observed_sessions` records. The original workbook remains unchanged.

## Stored source and version

| Field | Value |
| --- | --- |
| Institution | Bahria University |
| Programme | BS Computer Science (`BSCS`) |
| Curriculum version | `BSCS-OFFICIAL-2026` |
| Source page | <https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=4688&WebsiteID=2> |
| Retrieved | `2026-12-08` |
| Extraction | Manual extraction from the rendered official page |
| Stored total | 133 credit hours, 8 semesters |
| Dataset file | [`data/curriculum/bscs-roadmap.official-2026.json`](../data/curriculum/bscs-roadmap.official-2026.json) |
| Builder / checker | [`scripts/build_curriculum_roadmap.py`](../scripts/build_curriculum_roadmap.py) |

Run `python scripts/build_curriculum_roadmap.py --check` to verify the stored file against the reviewed extraction.

## Data model

The JSON is organized as:

```text
programmes[]
  -> versions[]
       -> semesters[]
            -> courses[]
       -> elective_pools
       -> unresolved_differences
```

Each roadmap course records:

- `course_code`, `title`, and stable `id`;
- `component_type` (`LECTURE`, `LAB`, `PROJECT`, or `CONTACT`);
- `theory_credit_hours`, `lab_credit_hours`, `contact_hours`, and `credit_hours`;
- `prerequisites` where the source supplies them;
- `is_elective`, `elective_placeholder_id`, `elective_pool`, and `alternative_components`;
- `source_order` and source notes.

Theory and lab rows are separate records. For example, `CSC 320` and `CSL 320` are not merged.

## Runtime selection

The read-only module [`backend/scheduler/curriculum.py`](../backend/scheduler/curriculum.py) provides:

- `load_roadmap(path)`;
- `get_version(roadmap, programme_id, version_id)`;
- `get_semester(roadmap, programme_id, version_id, semester_number)`;
- `load_actual_dataset(path)`;
- `compare_semester(...)` for one selected section;
- `compare_section(...)` as the convenience runtime entry point.

No roadmap upload is required. Programme, version, semester, and section are selection keys over stored data.

The comparison deliberately reports rather than invents:

| Situation | Result |
| --- | --- |
| Roadmap fixed course with no actual offering | `MISSING` |
| Actual offering not matched to the roadmap | `ADDITIONAL_OFFERING` for review |
| Actual offering with the right code but wrong component | `COMPONENT_MISMATCH` review |
| Actual offering with the right code but different credits | `CREDIT_MISMATCH` review |
| Actual elective offering matching one placeholder | `ELECTIVE_RESOLVED` |
| Elective placeholder with no actual match | `ELECTIVE_UNRESOLVED` |
| Elective placeholder with multiple actual matches | `ELECTIVE_AMBIGUOUS`; no guess is made |
| Code match with different title wording | `TITLE_VARIANT`; not treated as missing |

Actual offerings, teachers, sections, and sessions always come from the workbook-derived dataset. The roadmap creates no offering or teacher.

## Fifth semester extraction

Official semester 5, total **17 credit hours** plus the contact-hour Quran course:

| Code | Title | Component | Theory | Lab | Contact | Credits | Prerequisite |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `CSC 320` | Operating Systems | LECTURE | 3 | 0 | — | 3 | `CSC 221` |
| `CSL 320` | Operating Systems Lab | LAB | 0 | 1 | — | 1 | `CSC 221` |
| `CSC 315` | Theory of Automata | LECTURE | 3 | 0 | — | 3 | — |
| `CSC 321` | Design and Analysis of Algorithms | LECTURE | 3 | 0 | — | 3 | `CSC 221` |
| `CSC 327` | Computer Architecture | LECTURE | 2 | 0 | — | 2 | `CEN 323` |
| `CSL 327` | Computer Architecture Lab | LAB | 0 | 1 | — | 1 | `CEN 323` |
| `CSC 412` | Artificial Intelligence | LECTURE | 3 | 0 | — | 3 | — |
| `CSL 411` | Artificial Intelligence Lab | LAB | 0 | 1 | — | 1 | — |
| `ISL 111` | Understanding Quran – IV | CONTACT | — | 0 | 1 | 0 | `ISL 110` |

## Fifth semester comparison with Fall 2026

Both fifth-semester workbook sections have the same eight credit-bearing courses. Teacher labels differ for some offerings.

### Semester 5 A — `SEC-059`

| Offering | Code | Title | Component | Credits | Teacher |
| --- | --- | --- | --- | ---: | --- |
| `O-060` | `CSC 315` | Theory of Automata | LECTURE | 3 | `T025` |
| `O-061` | `CSC 321` | Design and Analysis of Algorithms | LECTURE | 3 | `T026` |
| `O-062` | `CSC 412` | Artificial Intelligence | LECTURE | 3 | `T027` |
| `O-063` | `CSL 411` | Artificial Intelligence Lab | LAB | 1 | `T028` |
| `O-064` | `CSC 327` | Computer Architecture | LECTURE | 2 | `T029` |
| `O-065` | `CSL 327` | Computer Architecture Lab | LAB | 1 | `T013` |
| `O-066` | `CSC 320` | Operating System | LECTURE | 3 | `T030` |
| `O-067` | `CSL 320` | Operating System Lab | LAB | 1 | `T030` |

### Semester 5 B — `SEC-068`

| Offering | Code | Title | Component | Credits | Teacher |
| --- | --- | --- | --- | ---: | --- |
| `O-069` | `CSC 315` | Theory of Automata | LECTURE | 3 | `T031` |
| `O-070` | `CSC 321` | Design and Analysis of Algorithms | LECTURE | 3 | `T026` |
| `O-071` | `CSC 412` | Artificial Intelligence | LECTURE | 3 | `T027` |
| `O-072` | `CSL 411` | Artificial Intelligence Lab | LAB | 1 | `T028` |
| `O-073` | `CSC 327` | Computer Architecture | LECTURE | 2 | `T029` |
| `O-074` | `CSL 327` | Computer Architecture Lab | LAB | 1 | `T013` |
| `O-075` | `CSC 320` | Operating System | LECTURE | 3 | `T032` |
| `O-076` | `CSL 320` | Operating System Lab | LAB | 1 | `T032` |

### Result per section

| Result | `SEC-059` | `SEC-068` |
| --- | ---: | ---: |
| Matched fixed courses | 8 | 8 |
| Missing roadmap courses | 1 | 1 |
| Additional actual offerings | 0 | 0 |
| Elective placeholders resolved | 0 | 0 |
| Elective placeholders unresolved | 0 | 0 |
| Component mismatches | 0 | 0 |
| Credit mismatches | 0 | 0 |

Missing in both sections:

- `ISL 111` — Understanding Quran – IV, `CONTACT`, 1 contact hour, prerequisite `ISL 110`.

Title variants that are not treated as missing:

- `CSC 320`: roadmap “Operating Systems” vs workbook “Operating System”.
- `CSL 320`: roadmap “Operating Systems Lab” vs workbook “Operating System Lab”.

No actual Fall 2026 section had an offering outside the semester-5 roadmap, so the additional-offering review list is empty for these two sections.

## Unresolved curriculum differences

The version records these explicitly:

1. **FYP 400 representation** — the roadmap table shows 3 theory credits in both Semesters 7 and 8, while the course list shows 0+6. Fall 2026 uses `FYP 400` in Semester 7 and `ESC 499` in Semester 8.
2. **Artificial Intelligence code** — the semester table uses `CSC 412` / `CSL 411`; the Computing Core list uses `CSC 325`. Fall 2026 uses `CSC 412` / `CSL 411`.
3. **Advanced Databases code** — the semester table uses `CSC 470` / `CSL 470`; the CS Core list uses `CSC 468`. Fall 2026 uses `CSC 470` / `CSL 470`.
4. **HCI code roles** — the semester table uses `SEN 321` for theory and `SEN 320` for the lab; the CS Core list labels `SEN 320` as the 2+1 course. Fall 2026 also uses `SEN 320` as a Semester 8 elective lecture.
5. **Pakistan Studies code** — the semester table uses `PAK 103`; the General Education list uses `PAK 101`. Fall 2026 uses `PAK 103`.
6. **Mathematics/supporting mapping** — the category list and semester placement of `GSC 221`, `GSC 110`, `GSC 211`, `GSC 121`, `GSC 122`, and `ENG 320` are not fully explicit.
7. **Elective alternatives** — Electives 3 and 7 permit 3+0 or 2+1. The actual component pattern must be taken from the offering, not guessed.
8. **Quran/Tajweed contact hours** — these rows are stored as `contact_hours: 1`, `credit_hours: 0`, not as invented credit hours.

## Scope note

No scheduling algorithm, GA, SA, validator, or initial-timetable logic was changed for this roadmap step. The comparison API is read-only. Cross-section scheduling must still include all sections that share teachers or rooms, while the final display can be filtered to the selected section.
