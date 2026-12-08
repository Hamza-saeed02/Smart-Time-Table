# Fall 2026 data dictionary

| File | Contents |
| --- | --- |
| [`data/fall-2026.real.json`](../data/fall-2026.real.json) | Workbook-only extract. Original cell values and normalized records derived from those values. |
| [`data/fall-2026.experimental.json`](../data/fall-2026.experimental.json) | The same real records plus synthetic courses, semester sections, instructor labels and offerings. `synthetic_scheduling` holds their planning inputs. |
| [`data/scheduling-assumptions.json`](../data/scheduling-assumptions.json) | Shared settings for both datasets; join using the IDs below. The workbook SHA-256 matches the datasets' `source.sha256`. |
| [`data/curriculum/bscs-roadmap.official-2026.json`](../data/curriculum/bscs-roadmap.official-2026.json) | Permanent official BSCS curriculum roadmap, versioned by programme and semester. It stores expected courses, theory/lab components, prerequisites, and elective placeholders; it is not a source of actual offerings. |

[`scripts/build_datasets.py`](../scripts/build_datasets.py) uses the Python standard library. From the project directory, `python scripts/build_datasets.py` regenerates the three files; `python scripts/build_datasets.py --check` verifies them without writing. The build checks the audited workbook's checksum before using row-based IDs or the alias mapping.

## Provenance

Every row and individual availability record has `source_classification`:

| Value | Meaning |
| --- | --- |
| `REAL` | A workbook value, a normalized representation of it, or a confirmed project specification. Raw values and cell references remain available. |
| `SYNTHETIC` | An invented entity or planning input for the extended experiment. |
| `ASSUMED` | A provisional scheduling setting or interpretation for workbook-derived data. |

The `room_compatibility` policy is `REAL` with status `CONFIRMED_PROJECT_REQUIREMENT`. It records the project specification separately from temporary room settings. Per-room settings are `ASSUMED` because they include provisional capacity and availability, even when their room type is confirmed. `null` means unavailable or not supplied. IDs are strings, counts and row numbers are integers, and arrays are JSON lists.

## Dataset records

Both datasets have `schema_version` (integer), `dataset` (`FALL_2026_REAL` or `FALL_2026_EXPERIMENTAL`), and `source` (`file`, `sheet`, `populated_range`, `sha256`, `source_classification`). The latter always refers to the original workbook. All record arrays below also carry `source_classification` on each row.

| Array | Fields and links |
| --- | --- |
| `course_codes` | `code` is unique across the catalogue. `component_types` lists the source types that actually exist for that code, in `LECTURE`, `LAB`, `PROJECT` order. Count this array for unique courses, never the offerings. |
| `course_variants` | `id` is unique; `code` links to the catalogue; `title`, `credit_hours`, `type` (`LECTURE`, `LAB`, `PROJECT`). Multiple source definitions can share one code. |
| `offerings` | `id`, `course_variant_id`, `attendance_group_id`, `teacher_label_id`, `status_raw`, `source_row`. One row represents one execution of a course for a group. The source type comes from the linked variant. `source_row` and `status_raw` are `null` for synthetic offerings. |
| `observed_sessions` | `id`, `offering_id`, `source_cell`, `weekday`, `start_raw`, `end_raw`, `room_code`. Clock fields retain the workbook's AM/PM-free text. Only workbook bookings appear here. |

| Array | Fields and links |
| --- | --- |
| `sections` | `id`, `label`, `source_cell`. Semester sections only; a synthetic section's `source_cell` is `null`. |
| `allied_groups` | `id`, `label`, `source_cell`. The single workbook heading at `B113` is `ALLIED-113`. Both arrays supply IDs for `offerings[].attendance_group_id`. |
| `teacher_labels` | `id`, normalized `label`, `source_cells`. Original names, including spacing and prefixes, are preserved in the `E` cells of `source_rows`. Synthetic labels have an empty `source_cells` array. |
| `rooms` | `code` from the workbook. Type, capacity, and calendars are joined from room settings. |
| `source_rows` | `row`, `cells` keyed by original column letter `A`–`K`. Values are original strings or integers. A cell reference such as `G54` means row 54, column `G`. |

### Course components and room use

`course_codes[].component_types` is derived from the source variants that share a code. It is a summary, not an extra course or a generated meeting.

- A `LECTURE` variant uses a lecture room and its own contact requirement.
- A `LAB` variant uses any general-purpose computer lab and its own contact requirement.
- A code with both types has separate lecture and lab variants and offerings, each with its own requirement. Do not merge them or create one from the other.
- A lecture-only code never receives a lab. A lab-only code never receives a lecture. A code with no variant would remain unscheduled, although the current source has none.
- A project variant has no confirmed contact length and no room-type mapping. It remains unresolved until the university confirms its requirements.
- A lab offering is not automatically a new unique course code. Unique courses are counted from `course_codes`, and an offering's type comes from its linked variant.

The experimental dataset adds an `experiment` manifest (`source_classification: ASSUMED`, `course_code_target`, `course_target_status`, `course_target_counts_project_codes`, `semester_section_target`) and `synthetic_scheduling`. The latter adds only `teacher_profiles`, `group_sizes`, and `contact_requirements`, using the shared settings record shapes below. Append these arrays to their shared counterparts for the experimental run. There are no synthetic observed bookings, rooms, or Allied Courses groups.

## Curriculum roadmap

The curriculum roadmap is a separate permanent dataset. It is organized as `programmes[].versions[].semesters[].courses[]`, with source URL and retrieval date on the version. Each course records its code, title, `component_type`, theory/lab/contact hours, prerequisites, elective status, and optional alternative component patterns. Theory and lab rows remain separate. The roadmap never creates actual offerings, sections, teachers, rooms, or meetings; those continue to come from the workbook datasets. See [curriculum roadmap](curriculum_roadmap.md) for the extraction and comparison rules.

## Scheduling settings

| Field | Contents |
| --- | --- |
| `schema_version`, `workbook_sha256` | Integer schema version and checksum of the workbook covered by these settings. |
| `room_compatibility` | `source_classification: REAL`, `status`, `classification_basis`, `room_type_by_session_type` (`LECTURE` → `LECTURE`, `LAB` → `LAB`). `PROJECT` is intentionally absent until its requirements are confirmed. |
| `calendar` | `approved_teaching_slots`, `friday_prayer_window`, `csp_event_windows` (all `null`), `period_start_spacing_minutes: 60`, `single_period_elapsed_minutes: 55`, and `slots`. Each slot has `id`, `weekday`, `start`, `end`, `eligibility` (`ALL_GROUPS` or `ALLIED_ONLY`) and classification. Interpreted times use `HH:MM`. |
| `room_settings` | `room_code` → `rooms.code`; `room_type`, `classification_basis`, `lab_label`, `lab_function`, `location`, `building`, `capacity`, `capacity_provenance`, `availability`. Labels describe rooms. Matching uses type, capacity and availability. |
| `group_sizes` | `attendance_group_id` → `sections.id` or `allied_groups.id`; `student_count`. |

| Field | Contents |
| --- | --- |
| `teacher_profiles` | Stable `id`, `primary_label_id`, `label_ids`, `identity_status`, `identity_note`, `availability`, `preferences`. Each label maps to exactly one profile. Use the profile ID for clash checks and preserve `teacher_label_id` for source traceability. |
| `observed_timing` | `session_id` → `observed_sessions.id`; interpreted `start`, `end`, `elapsed_minutes`, `period_count`. Raw booking times remain in the datasets. |
| `contact_requirements` | `offering_id`, `basis`, `session_lengths_periods` (`int[]` or `null`), `observed_elapsed_minutes` (integer or `null`). Each length is one required contiguous meeting. Project lengths and synthetic observed minutes are `null`. |

`availability` is `{source_classification, default, unavailable_slot_ids}`. Values in an exception list reference `calendar.slots[].id`. `preferences` is `null` for all workbook-derived instructors; each synthetic profile has `{source_classification, avoid_slot_ids}`. The slot IDs in `avoid_slot_ids` represent a soft preference, unlike unavailable slots.

Counts, quality findings and the complete synthetic manifest are in the [data audit](data_audit.md). Pending decisions are tracked in [unresolved questions](unresolved_questions.md).
