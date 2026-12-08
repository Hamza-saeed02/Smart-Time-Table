# Data audit: Fall 2026 real and experimental datasets

This audit supersedes the earlier interim review extract. The original `BS(CS) Timetable Fall 2026.xlsx` remains unchanged.

## Source and extraction

| Check | Result |
| --- | --- |
| Workbook | `BS(CS) Timetable Fall 2026.xlsx`, sheet `BSCS`, populated range `A1:K115` |
| SHA-256 | `e83860e8a4cb1347672afb8eef4a4103e2681cfb7f3b58137dfa1288f1c54e19` |
| Non-empty source rows preserved | **115** |
| Stored source cell values preserved | **872** |
| Whitespace-only cells | **7** (`A13`, `J33`, `A41`, `J45`, `J46`, `J47`, `J65`), retained in `source_rows` and parsed as blanks |
| Unrecognized bookings | **0** |

The build reads the workbook and checks its checksum before using row-based IDs. The [real dataset](../data/fall-2026.real.json) contains only workbook-derived records. The [experimental dataset](../data/fall-2026.experimental.json) contains those records plus synthetic additions. Scheduling inputs that are not in the workbook live in [scheduling-assumptions.json](../data/scheduling-assumptions.json).

Regenerate all three files with `python scripts/build_datasets.py`. Verify without writing with `python scripts/build_datasets.py --check`.

## Updated counts

### Real dataset

| Record | Count |
| --- | ---: |
| Distinct course codes | **66** |
| Course definitions | **69** |
| Course offerings | **100** |
| — lecture offerings | 66 |
| — lab offerings | 31 |
| — project offerings | 3 |
| Observed teaching sessions | **132** |
| Distinct codes with meetings | 64 |
| Semester sections | **12** |
| Allied Courses groups | **1** |
| Teacher labels after whitespace normalization | **46** (from 47 raw strings) |
| Distinct teacher scheduling profiles | **38** (provisional) |
| Rooms | **16** (10 lecture, 6 lab) |
| Required meeting blocks from observed data | 132 |
| Required teaching periods from observed data | 262 |
| Attendance groups with a size setting | 13 |

### Experimental dataset

| Record | Count |
| --- | ---: |
| Distinct course codes | **101** |
| Course definitions | **104** |
| Course offerings | **135** |
| — lecture offerings | 90 |
| — lab offerings | 42 |
| — project offerings | 3 |
| Observed real teaching sessions | **132** |
| Distinct codes with a contact pattern | 99 |
| Semester sections | **16** |
| Allied Courses groups | **1** |
| Teacher labels | **54** (46 real + 8 synthetic) |
| Distinct teacher scheduling profiles | **46** (38 provisional real + 8 synthetic) |
| Rooms | **16** |
| Required meeting blocks | 178 |
| Required teaching periods | 354 |
| Attendance groups | 17 (16 sections + 1 Allied group) |

**Unique courses are counted from `course_codes`, not offerings.** A course can have one source definition, a second conflicting source definition, and many offerings to different sections. The extended catalogue has 101 codes but 104 definitions and 135 offerings. Each of the 35 synthetic courses has one definition and one offering.

**Section count rule:** semester sections are in `sections`; the Allied group is in `allied_groups` and is **not** a semester section. The experimental data reaches 16 semester sections by adding four synthetic ones. The Allied group remains separate and still counts only as an attendance group.

## Course components

Course type comes from the workbook's type column, not from credit hours. A code receives a component only when a matching source variant exists. `course_codes[].component_types` is a derived summary of those variants.

| Classification | Real codes | Real offerings | Experimental codes | Experimental offerings |
| --- | ---: | ---: | ---: | ---: |
| Lecture only | **43** | 65 lecture | **67** | 89 lecture |
| Lab only | **20** | 30 lab | **31** | 41 lab |
| Lecture and lab | **1** (`SEN 320`) | 1 lecture + 1 lab | **1** | 1 lecture + 1 lab |
| Project only | **2** | 3 project | **2** | 3 project |
| No component | **0** | 0 | **0** | 0 |
| **Total** | **66** | **100** | **101** | **135** |

The 66 real lecture offerings belong to **44 codes**, and the 31 real lab offerings belong to **21 codes** (20 lab-only codes plus `SEN 320`). They are not 97 unique courses. The 31 lab offerings do **not** add 31 new codes to the catalogue.

The 35 synthetic codes are deliberately separate experimental codes: 24 are lecture-only and 11 are lab-only. None is an automatically generated lab for a synthetic lecture.

### Room rules

- A lecture variant may use only a lecture room.
- A lab variant may use any of the six general-purpose labs.
- A code with both components needs a separate lecture offering and lab offering, each with its own contact plan.
- A lecture-only code must not receive a lab, and a lab-only code must not receive a lecture.
- A project has no confirmed contact length and no room-type mapping. It stays unresolved until its requirements are confirmed.
- Lab offerings are counted as offerings, not as additional unique codes.

`SEN 320` is the only code with both types, and it is a preserved source conflict: one row is a 1-credit HCI lab and another is a 2-credit HCI lecture. It is not evidence that other courses should receive labs.

## Credits and scheduled duration

The real dataset contains these exact observed patterns:

| Type | Credits | Offerings | Weekly meeting pattern | Periods |
| --- | ---: | ---: | --- | ---: |
| Lecture | 2 | 29 | one 115-minute meeting | 2 |
| Lecture | 3 | 35 | one 55-minute + one 115-minute meeting | 3 |
| Allied lecture | 3 | 2 | one 175-minute meeting | 3 |
| Lab | 1 | 31 | one 175-minute lab block | 3, consecutive |
| Project | 3 | 3 | no meeting recorded | unknown |

These are offering counts, not unique codes. The 66 lecture offerings belong to 44 codes, and the 31 lab offerings belong to 21 codes. No lab was inferred from a lecture row, and no 3-credit rule creates a lab.

The experimental additions reuse the lecture and lab patterns: 13 two-credit lectures use one two-period meeting, 11 three-credit lectures use one one-period and one two-period meeting, and 11 one-credit labs use one three-period block. That produces 24 synthetic lecture offerings, 11 synthetic lab offerings, 46 planning blocks and 92 required periods.

Credits and duration remain separate. Every one of the 100 real offerings has an assumed contact plan derived from observed meetings; the three projects have no observed duration. All official university contact requirements are still unconfirmed.

## Data quality results

| Check | Result |
| --- | --- |
| Overlapping bookings among the 132 real sessions by room | 0 |
| Overlapping bookings by attendance group | 0 |
| Overlapping bookings by provisional teacher profile | 0 |
| Duplicate `(attendance group, course code)` offerings | 0 |
| Lectures booked in a lab | **2**: `G54` (`CEN 323` in `PL1`), `G80` (`SEN 321` in `NW-L`) |
| Offerings without any meeting | **3**: `FYP 400` rows 88 and 97, `ESC 499` row 106 |
| Codes with multiple definitions | **3**: `SEN 320`, `AIC 301`, `AIL 301` |
| Offerings matching a source component type | 100 out of 100 |
| Labs inferred for lecture-only codes | **0** |
| Project contact plans still unresolved | **3** |
| Missing core offering fields | 0 out of 100 |
| Missing official contact profiles | 100 out of 100 |

Preserved inconsistencies:

- `SEN 320` is both a 1-credit HCI lab (row 81) and a 2-credit HCI lecture (row 109).
- `AIC 301` and `AIL 301` use different elective numbers across sections.
- `CSC 452` and `CSC 464` both carry “Elective 7” in Semester 8 A; their attendance relationship is unconfirmed.
- Original spellings such as `Compiler Contruction` and codes such as `CEN-122` remain unchanged in the source rows.
- Status values `R`, `V` and `VFM` are preserved but undefined.
- The three project rows retain resource assignments but have no times.
- Teacher labels include two trailing-space variants of `Ms. Somia Saif` and `Mr. M. Sauood`; trimming gives 46 labels from 47 raw strings.
- Eight possible name pairs are provisionally grouped into one scheduling profile each. `ODL/ Mr. Humaid Atif` remains one unresolved composite label. This is **not** a verified identity resolution.

## Availability representation

| Resource | Current representation |
| --- | --- |
| Calendar | 47 provisional observed periods: 43 `ALL_GROUPS`, 4 `ALLIED_ONLY` at 17:30 and 18:30 on Monday and Wednesday. `approved_teaching_slots`, Friday prayer and CSP/event windows are `null`. |
| Real teacher profiles | 38 profiles. Every one defaults to `ALL_PERMITTED_SLOTS` with `source_classification: ASSUMED` and an empty `unavailable_slot_ids` list. All preferences are `null`. |
| Synthetic teacher profiles | 8 profiles, each with two hard unavailable slots and one soft `avoid_slot_ids` slot. All are labelled `SYNTHETIC`. |
| Rooms | Each of 16 room settings has `ALL_PERMITTED_SLOTS`, an empty unavailable list, and `ASSUMED` classification. No closure records have been supplied. |
| Capacity | 45 for every room, `ASSUMED`. Group sizes are 45 for all real groups, `ASSUMED`; synthetic groups use 36, 38, 40 and 42. |

Individual real availability and preferences are **unknown**, not established. The empty lists mean no exception was supplied.

## Provenance

| Classification | Meaning in these files |
| --- | --- |
| `REAL` | A workbook value, a normalized representation of it, or a **confirmed** project specification such as room types. |
| `ASSUMED` | A provisional planning input or interpretation for real records. |
| `SYNTHETIC` | An invented record used only in the experimental dataset. |

- The real dataset has **558 classified records**, all `REAL`.
- The experimental dataset has **739 classified records**: 558 `REAL`, 180 `SYNTHETIC` and 1 `ASSUMED` experiment manifest. The synthetic count includes 16 nested synthetic availability/preference records.
- The settings file has **402 classified records**: 1 `REAL` room-compatibility policy and 401 `ASSUMED` scheduling records, including nested availability objects.
- Nested cell maps and scalar maps are data, not separate records.

## Synthetic additions

All additions are confined to [the experimental dataset](../data/fall-2026.experimental.json) and its `synthetic_scheduling` object. The real dataset has **zero** synthetic records. There are no synthetic rooms, calendar periods, source rows, observed sessions, or Allied groups. Synthetic labels are visibly prefixed, and every record has `source_classification: SYNTHETIC`.

### Why each type was added

1. **Four sections:** 12 real semester sections leave a gap of four against the 16-section target. Allied Courses stays a separate attendance group, so it is not converted into a section.
2. **Eight instructor profiles:** two per synthetic section. One covers lectures and one covers lectures plus labs, producing multi-course loads. Their hard gaps and soft preferences give the algorithms both kinds of constraint to handle.
3. **Thirty-five courses:** 66 real codes leave a gap of 35 against the 101-code target. Each added code is a distinct one-offering synthetic course: 24 are lecture-only and 11 are lab-only. No lab is generated for a synthetic lecture, and none has both components.

### Synthetic sections

| ID | Size | Label | Offerings | Periods |
| --- | ---: | --- | ---: | ---: |
| `SYN-SEC-01` | 40 | Synthetic: Computing foundations | 9 | 23 |
| `SYN-SEC-02` | 42 | Synthetic: Applied software development | 9 | 24 |
| `SYN-SEC-03` | 38 | Synthetic: Systems and infrastructure | 9 | 25 |
| `SYN-SEC-04` | 36 | Synthetic: Applied AI and data electives | 8 | 20 |

### Synthetic instructor profiles

The role text is the visible teacher label. No synthetic profile uses a real teacher name.

| ID | Role label | Group | Offerings | Periods | Hard unavailable | Soft avoid |
| --- | --- | --- | ---: | ---: | --- | --- |
| `SYN-T001` | Synthetic instructor: Foundations lectures | `SYN-SEC-01` | 4 | 10 | Mon-08:30, Fri-16:30 | Tue-16:30 |
| `SYN-T002` | Synthetic instructor: Foundations lectures and labs | `SYN-SEC-01` | 5 | 13 | Tue-08:30, Thu-16:30 | Wed-08:30 |
| `SYN-T003` | Synthetic instructor: Software lectures | `SYN-SEC-02` | 4 | 10 | Mon-16:30, Wed-08:30 | Fri-08:30 |
| `SYN-T004` | Synthetic instructor: Software lectures and labs | `SYN-SEC-02` | 5 | 14 | Wed-15:30, Fri-08:30 | Thu-08:30 |
| `SYN-T005` | Synthetic instructor: Systems lectures | `SYN-SEC-03` | 4 | 11 | Tue-08:30, Thu-15:30 | Mon-08:30 |
| `SYN-T006` | Synthetic instructor: Infrastructure lectures and labs | `SYN-SEC-03` | 5 | 14 | Mon-10:30, Wed-16:30 | Fri-16:30 |
| `SYN-T007` | Synthetic instructor: AI and data lectures | `SYN-SEC-04` | 4 | 10 | Thu-08:30, Fri-15:30 | Tue-08:30 |
| `SYN-T008` | Synthetic instructor: Data electives and labs | `SYN-SEC-04` | 4 | 10 | Tue-14:30, Wed-08:30 | Mon-16:30 |

The exact listings were checked to have at least one eligible start for every required block under the current calendar and hard unavailable lists. Conflicts between synthetic offerings are intentionally possible; they are inputs to scheduling, not pre-solved schedules.

### Synthetic courses and offerings

Each row is one new code, one definition and one offering. The meeting column shows the synthetic contact requirement. The titles are generic descriptions, not copies of real course titles.

| Code | Title | Type / credits | Planning blocks | Instructor | Group |
| --- | --- | --- | --- | --- | --- |
| `SYN-C001` | Introductory Computational Thinking | LECTURE / 3 | 1 + 2 | `SYN-T001` | `SYN-SEC-01` |
| `SYN-C002` | Computer Literacy and Tools | LECTURE / 2 | 2 | `SYN-T001` | `SYN-SEC-01` |
| `SYN-C003` | Discrete Reasoning for Computing | LECTURE / 3 | 1 + 2 | `SYN-T001` | `SYN-SEC-01` |
| `SYN-C004` | Applied Technical Communication | LECTURE / 2 | 2 | `SYN-T001` | `SYN-SEC-01` |
| `SYN-C005` | Data and Information Basics | LECTURE / 2 | 2 | `SYN-T002` | `SYN-SEC-01` |
| `SYN-C006` | Web Fundamentals | LECTURE / 2 | 2 | `SYN-T002` | `SYN-SEC-01` |
| `SYN-C007` | Computational Thinking Lab | LAB / 1 | 3 | `SYN-T002` | `SYN-SEC-01` |
| `SYN-C008` | Computer Tools Lab | LAB / 1 | 3 | `SYN-T002` | `SYN-SEC-01` |
| `SYN-C009` | Web Fundamentals Lab | LAB / 1 | 3 | `SYN-T002` | `SYN-SEC-01` |
| `SYN-C010` | Applied Object-Oriented Design | LECTURE / 3 | 1 + 2 | `SYN-T003` | `SYN-SEC-02` |
| `SYN-C011` | Practical Relational Data Management | LECTURE / 3 | 1 + 2 | `SYN-T003` | `SYN-SEC-02` |
| `SYN-C012` | Software Verification Methods | LECTURE / 2 | 2 | `SYN-T003` | `SYN-SEC-02` |
| `SYN-C013` | Human-Centered Interface Design | LECTURE / 2 | 2 | `SYN-T003` | `SYN-SEC-02` |
| `SYN-C014` | Backend Service Development | LECTURE / 3 | 1 + 2 | `SYN-T004` | `SYN-SEC-02` |
| `SYN-C015` | Software Project Planning | LECTURE / 2 | 2 | `SYN-T004` | `SYN-SEC-02` |
| `SYN-C016` | Object-Oriented Design Lab | LAB / 1 | 3 | `SYN-T004` | `SYN-SEC-02` |
| `SYN-C017` | Relational Data Management Lab | LAB / 1 | 3 | `SYN-T004` | `SYN-SEC-02` |
| `SYN-C018` | Backend Services Lab | LAB / 1 | 3 | `SYN-T004` | `SYN-SEC-02` |
| `SYN-C019` | Systems Architecture and Performance | LECTURE / 3 | 1 + 2 | `SYN-T005` | `SYN-SEC-03` |
| `SYN-C020` | Network Protocol Analysis | LECTURE / 3 | 1 + 2 | `SYN-T005` | `SYN-SEC-03` |
| `SYN-C021` | Secure Systems Engineering | LECTURE / 3 | 1 + 2 | `SYN-T005` | `SYN-SEC-03` |
| `SYN-C022` | Cloud Infrastructure Fundamentals | LECTURE / 2 | 2 | `SYN-T005` | `SYN-SEC-03` |
| `SYN-C023` | Parallel and Concurrent Programming | LECTURE / 3 | 1 + 2 | `SYN-T006` | `SYN-SEC-03` |
| `SYN-C024` | Systems Reliability and Monitoring | LECTURE / 2 | 2 | `SYN-T006` | `SYN-SEC-03` |
| `SYN-C025` | Network Protocol Analysis Lab | LAB / 1 | 3 | `SYN-T006` | `SYN-SEC-03` |
| `SYN-C026` | Secure Systems Engineering Lab | LAB / 1 | 3 | `SYN-T006` | `SYN-SEC-03` |
| `SYN-C027` | Cloud Infrastructure Lab | LAB / 1 | 3 | `SYN-T006` | `SYN-SEC-03` |
| `SYN-C028` | Applied Machine Learning | LECTURE / 2 | 2 | `SYN-T007` | `SYN-SEC-04` |
| `SYN-C029` | Statistical Modeling for Computing | LECTURE / 3 | 1 + 2 | `SYN-T007` | `SYN-SEC-04` |
| `SYN-C030` | Visual Computing Fundamentals | LECTURE / 2 | 2 | `SYN-T007` | `SYN-SEC-04` |
| `SYN-C031` | Data Pipeline Engineering | LECTURE / 3 | 1 + 2 | `SYN-T007` | `SYN-SEC-04` |
| `SYN-C032` | Responsible AI Practice | LECTURE / 2 | 2 | `SYN-T008` | `SYN-SEC-04` |
| `SYN-C033` | Elective Seminar in Data Products | LECTURE / 2 | 2 | `SYN-T008` | `SYN-SEC-04` |
| `SYN-C034` | Applied Machine Learning Lab | LAB / 1 | 3 | `SYN-T008` | `SYN-SEC-04` |
| `SYN-C035` | Data Pipeline Engineering Lab | LAB / 1 | 3 | `SYN-T008` | `SYN-SEC-04` |

**Synthetic planning totals:** 4 sections, 8 instructor profiles, 35 unique course codes, 35 course definitions, 35 offerings, 35 contact requirements and 4 enrollment settings. That is 117 top-level synthetic dataset records, 47 top-level synthetic planning records and 16 nested availability/preference records.

## Assignment discrepancies

| Requirement | Audit result |
| --- | --- |
| 101 courses | The experimental catalogue reaches 101 only by including the two project codes. It has **99 timed codes**. If the advisor counts only lecture/lab codes, it is 2 short. Status is `PENDING_ADVISOR_CONFIRMATION`. |
| 16 sections/batches | The experimental dataset has **16 semester sections**; Allied Courses is separate. This interpretation needs advisor confirmation. |
| 35 teachers | There are 38 provisional real scheduling profiles but 46 normalized labels and no verified roster. The count cannot be certified as 35 distinct people. Eight synthetic profiles are additional experimental records. |
| 8 lecture rooms, 5 labs | Met with 10 lecture rooms and 6 general-purpose labs. Capacities and most locations remain assumed/unknown. |
| Approved calendar, contact rules, enrollment | Not supplied. The 47 observed periods and inferred contact patterns are provisional. |
| Anonymized submission dataset | Not yet produced. The internal review files retain original labels for reconciliation. |

See [unresolved questions](unresolved_questions.md) for the decisions needed before the solver comparison. See the [data dictionary](data_dictionary.md) and [assumptions](data_assumptions.md) for field-level and policy detail.
