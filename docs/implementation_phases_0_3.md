# Implementation report: Phases 0–3

**Historical report for the first delivery.** See the [current roadmap](roadmap.md)
for the later Phase 4 and Phase 5 implementation.

This report records the first approved implementation slice: the canonical input
boundary, removal of Bahria-specific engine policy, explicit semester/elective
metadata, and persistent local university profiles.

## 1. Baseline

The frozen regression baseline was re-run before any implementation:

```text
python -B -m unittest discover -q
Ran 71 tests
OK
```

The workbook, both normalized datasets, the assumptions file, and the roadmap
were hash-checked before and after the slice. None changed:

| File | SHA-256 |
| --- | --- |
| `BS(CS) Timetable Fall 2026.xlsx` | `E83860E8A4CB1347672AFB8EEF4A4103E2681CFB7F3B58137DFA1288F1C54E19` |
| `data/fall-2026.real.json` | `A889C15BA23736C3FC7C33C0641260E7A142797977DABA5BCE8074D935C4950A` |
| `data/fall-2026.experimental.json` | `71F903B6CA2442A18F9D226F1D62860D006317853E72576DF024C2B43425C2FB` |
| `data/scheduling-assumptions.json` | `90B1184CDA486D5D3CF13E8D95AEFCB8BAAA5F38B6639DF3D428CE65E21F9D8A` |
| `data/curriculum/bscs-roadmap.official-2026.json` | `2B062A4014FBDECEA5EED0F744241C2DE410ECF209A609A3A407576A71364C26` |

`python scripts/build_datasets.py --check` and
`python scripts/build_curriculum_roadmap.py --check` both pass.

## 2. Canonical boundary

```text
legacy Bahria JSON ──> backend/adapters/bahria.py ──> canonical dataset + policies
                                                       │
                                                       ├─> backend/scheduler/schema.py
                                                       ├─> backend/scheduler/inputs.py
                                                       └─> backend/profiles/store.py
```

`backend/adapters/bahria.py` is now the only code that knows the workbook-derived
layout, Bahria section labels, the Allied convention, or the legacy calendar
keys (`friday_prayer_window`, `csp_event_windows`, `approved_teaching_slots`).

`backend/scheduler/inputs.py` consumes canonical records only:

- groups carry `tags`, `semester`, `programme_id`, `curriculum_version_id`;
- calendar periods carry `allowed_group_tags`;
- closures are generic `{weekday, start, end, kind, hard}` records and only hard
  closures become no-teaching windows;
- room fit comes from `policies.room_type_by_component` and may list several
  acceptable room types per component;
- `Availability`, `AttendanceGroup`, and `Room` use explicit
  `VERIFIED`/`UNVERIFIED`/`UNKNOWN` states. `REAL`/`ASSUMED`/`SYNTHETIC` remain
  provenance/source tags. The adapter carries explicit verification evidence
  forward; a legacy origin tag alone leaves verification `UNKNOWN`.

`backend/scheduler/schema.py` validates the canonical dataset and policy
contract. It checks required fields, verification vocabularies, duplicate IDs,
offerings-to-course/group/teacher/component references, baseline room
references, nullable-session unresolved reasons, and complete component room
policy coverage.

## 3. Explicit curriculum metadata

- `ActualSection` now carries `programme_id` and `curriculum_version_id` beside
  the explicit `semester_number`.
- `load_canonical_dataset` never parses a label or title. Semester and elective
  identity come from stored fields.
- `load_actual_dataset` remains a compatibility loader for legacy files; it
  delegates label and elective interpretation to `backend/adapters/bahria.py`.
- Elective matching uses `elective_placeholder_id`; title text is no longer
  inspected for the word "elective".
- Curriculum comparisons require the same component type and compatible credits,
  including for `CONTACT`. Known legacy Bahria contact codes are normalized in
  the adapter. Academic groups must provide an explicit semester.

## 4. Persistent profiles

```text
profiles/
  app-state.json                       active profile + last selections
  bahria-university/
    terms/
      fall-2026/
        profile.json                   identity, revision, default flag, checksums
        dataset.json                   canonical calendar/rooms/groups/teachers/courses/offerings/baseline
        curriculum.json                saved BSCS roadmap
        policies.json                  room/soft/quality policy
        import.json                    adapter, source hashes, revisions and audit notes
        revisions/                     later payload bundles and earlier manifests
```

### Lifecycle

| Action | API | Behaviour |
| --- | --- | --- |
| First launch | `ProfileStore.initialize()` | Materializes the Bahria Fall 2026 profile once, then selects it. No university prompt. |
| Normal run | `select_active(programme, semester, section)` | Uses the active profile; only three selectors are required. |
| Switch institution | `activate(profile_id)` | Persists `active_profile_id`; the run surface has no university field. |
| Import | `import_profile(...)` | Validates canonical JSON, writes the profile once, records source hashes. |
| Correct | `save_correction(...)` | Writes a new revision and a required audit note. |
| Recover | `recover(profile_id)` | Restores the latest valid saved snapshot as a new audited revision if the active one is damaged. |
| Set default | `set_default(profile_id)` | Exactly one profile is the protected, active default. |
| Delete | `delete(profile_id)` | Refuses to delete the default; moves the active selection to the remaining default. |

### Persistence rules

- Every JSON write uses a temporary file, `fsync`, and `os.replace`.
- `profile.json` is the active manifest. It lists the payload paths and their
  SHA-256 checksums. The first profile uses the flat layout shown above. Later
  writes stage and validate an independent bundle, archive the previous valid
  manifest, and atomically replace the active manifest. Recovery checks archived
  manifests newest first; unpublished bundles are never candidates.
- Loading validates the manifest, checksums, canonical scheduling inputs, and
  roadmap before use. `curriculum.json` for a new save includes a `term_id`
  matching the manifest and dataset. Older v1.0 profiles can still be opened;
  the next revision persists that term binding in the v1.1 profile format.
- `app-state.json` stores only convenience state: `active_profile_id`,
  `last_selection`, and per-profile selections. It is not a source of truth for
  timetable data.
- The original workbook and `data/` files are never written. The seed is a
  one-time materialization of the adapter output.

### Command-line surface

`scripts/profiles.py` exposes the backend operations without adding a frontend:

```text
python scripts/profiles.py list
python scripts/profiles.py validate bahria-university/fall-2026
python scripts/profiles.py run --programme BSCS --semester 5 --section SEC-059
python scripts/profiles.py import university-b/spring-2027 \
  --dataset tests/fixtures/university-b/dataset.json \
  --policies tests/fixtures/university-b/policies.json \
  --curriculum tests/fixtures/university-b/curriculum.json
python scripts/profiles.py activate university-b/spring-2027
python scripts/profiles.py set-default university-b/spring-2027
python scripts/profiles.py correct bahria-university/fall-2026 \
  --dataset corrected-dataset.json --note "Verified room capacity"
python scripts/profiles.py recover bahria-university/fall-2026
python scripts/profiles.py delete university-b/spring-2027
```

## 5. Second institution fixture

`tests/fixtures/university-b/` is a complete canonical profile with:

- only four teaching days;
- 90-minute periods on a 100-minute start spacing;
- `LECTURE`, `TUTORIAL`, and `LAB` room types;
- `REGULAR` and `EVENING` group tags, including an evening-only period;
- a two-period lecture block and no Allied group;
- no Bahria course codes, rooms, section labels, prayer window, or Quran
  contact course.

This fixture is imported, activated, run, compared with its own roadmap, and
checked for Bahria tokens by `tests/test_profiles.py`. It proves the engine can
schedule a second institution without reading Bahria data.

## 6. Tests and acceptance

```text
python -B -m unittest discover -q
Ran 95 tests
OK
```

New coverage:

- `tests/test_schema.py` — canonical schema acceptance, provenance/verification
  separation, malformed references, malformed verification, closure flags,
  policy coverage, and explicit-semester loading.
- `tests/test_profiles.py` — first-launch seed, 132-meeting round trip, normal
  three-selector run, persisted app state, revision/audit notes, protected
  default, second-institution switch with leakage scan, deletion rules,
  checksum and JSON corruption refusal, and idempotent seeding.

Bahria acceptance remains unchanged:

```text
Status: COMPLETE
Meetings: 132/132
Validation: FEASIBLE_PROVISIONAL
Hard violations: 0
Mandatory corrections: 2   (G54 PL1 -> F2, G80 NW-L -> F2)
Optional changed meetings: 0
```

`SEC-059` still matches 8 roadmap courses and is missing `ISL 111`, as before.

## 7. Migration strategy

1. Read the immutable legacy files exactly as they are.
2. Convert them through the Bahria adapter into canonical records.
3. Validate the canonical records against `schema.py`.
4. Materialize `profiles/bahria-university/terms/fall-2026/` once.
5. Serve every later run from the saved profile. Edits go through
   `save_correction` and produce a new revision with an audit note.
6. Keep the legacy loader (`load_inputs`, `load_actual_dataset`) as a
   compatibility path for existing tests and scripts.

No data file needs to be rewritten, and no parallel migration script is
required.

## 8. Work deferred from this initial delivery

Phase 4 (mixed period lengths, multiple teachers/groups per offering, date-aware
closures, extensible clash resources) and Phase 5 (GA, SA, objective functions,
and the UI) were deferred in this delivery and are now implemented. The roadmap
ambiguities in [the curriculum notes](curriculum_roadmap.md) remain open for
advisor review.
