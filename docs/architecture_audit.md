# Architecture audit: general-purpose timetable system

**Historical audit.** Phases 0–5 have since been implemented. See the current
[roadmap](roadmap.md), [profile format](profile_format.md), and
[project report](project_report.pdf) for the finished application and evaluation.

## 1. Purpose and scope

The project must stop being a Bahria-only application while keeping Bahria Fall 2026 as the first complete dataset and regression fixture. This audit answers five questions:

1. Where is Bahria-specific knowledge currently embedded?
2. Which parts are already institution-neutral?
3. What is the smallest refactor that separates data/configuration from the engine?
4. What standard internal schema should every importer produce?
5. How is an imported university saved once and reused without asking users to re-enter rooms, teachers, calendar, or rules?

The persistent-profile requirement is part of this audit. A university is imported and configured **once**, saved as a local profile, and then reused. The normal run flow only selects programme, semester, and section. University selection appears only when switching or adding an institution.

The existing initial constructor, validator, rescheduling comparison, and curriculum roadmap feature are retained. GA, SA, and the frontend are explicitly out of scope until this audit is reviewed.

**Test baseline:** the repository currently has **71 passing tests**, not 42. The 42 count is stale. No test, workbook, dataset, or settings file was changed by this audit.

## 2. Current architecture

```text
scripts/build_datasets.py          Bahria workbook -> fall-2026.real.json + experimental + settings
scripts/build_curriculum_roadmap.py Bahria web page -> BSCS roadmap JSON
scripts/report_curriculum.py       CLI report

data/fall-2026.real.json           normalized Bahria offerings
data/fall-2026.experimental.json   Bahria + synthetic records
data/scheduling-assumptions.json   shared Bahria calendar/rooms/teachers
data/curriculum/...                versioned BSCS roadmap

backend/scheduler/inputs.py        joins dataset + settings -> SchedulingInputs
backend/scheduler/constraints.py   hard-constraint validator
backend/scheduler/initial_timetable.py  baseline repair constructor
backend/scheduler/rescheduling.py  changed-field comparison
backend/scheduler/curriculum.py    roadmap loading + offering comparison
```

### 2.1 What is already institution-neutral

The scheduling engine is closer to reusable than the data layer suggests.

| Area | Evidence | Assessment |
| --- | --- | --- |
| Hard-constraint logic | `constraints.py` contains no Bahria course code, room code, section ID, or teacher name. | Mostly reusable. |
| Offerings and blocks | The engine works on `Offering`, `MeetingBlock`, `Meeting`, and `Assignment` abstractions. | Reusable. |
| Room fit | Room type and capacity are read from settings, not hardcoded per room. | Reusable, but the *policy* is hardcoded. |
| Teacher availability | Availability records are generic slot/window exclusions. | Reusable. |
| Clash detection | Teacher/group/room occupancy is computed from data. | Reusable, but resource dimensions are fixed. |
| Rescheduling | Compares field values before/after using block IDs. | Reusable. |
| Initial constructor | Keep-legal/replace-illegal algorithm is generic. | Reusable except one default. |
| Curriculum roadmap | Already nested as `programme -> version -> semester -> course`. | Structurally reusable; the loader has two Bahria assumptions. |

The main problem is therefore **not** the constraint algorithm. It is the input contract: one flat Bahria-shaped JSON pair, one implicit institution, and several policy values baked into the loader.

## 3. Bahria-specific hardcoding inventory

Severity:

- **P0** — blocks a second university or silently applies Bahria policy.
- **P1** — works for Bahria but is too narrow for a standard schema.
- **P2** — documentation/naming cleanup, no functional effect.

### 3.1 Input and policy layer (`backend/scheduler/inputs.py`)

| Severity | Location | Current behaviour | Why it is institution-specific | Proposed change |
| --- | --- | --- | --- | --- |
| P0 | `initial_timetable.py:190` | `preferred_rooms=("F2",)` default | A Bahria room code is used as an engine default. Another university would silently prefer a nonexistent/nonequivalent room. | Default to empty; supply room preferences in the institution/term config. |
| P0 | `inputs.py:200-204` | `friday_prayer_window` is forced to `weekday: "Fri"`; `csp_event_windows` are a named Bahria concept | Calendar exceptions are tied to one religious/campus policy. | Generic `closures`/`events` records with explicit weekday, dates, and `hard` flag. Keep the legacy key only in the Bahria adapter. |
| P0 | `inputs.py:181-183` | Eligibility domain is exactly `ALL_GROUPS` / `ALLIED_ONLY`; `allied_only` is a boolean on every slot | "Allied Courses" is a Bahria programme concept. | `allowed_group_tags` on slots; `tags` on attendance groups. `ALLIED_ONLY` becomes a data tag, not an engine enum. |
| P0 | `inputs.py:310-317` | Groups are built from `sections` + `allied_groups`, and `allied` is a boolean | The engine knows Bahria's section/allied split. | One `attendance_groups` collection with explicit tags and programme/semester metadata. |
| P0 | `inputs.py:337-342` | The loader *requires* `LECTURE -> LECTURE` and `LAB -> LAB` mappings | This is a Bahria/project policy. Some universities allow seminars, tutorials, or labs in shared rooms. | Policy map `component_type -> allowed room types`. Default may preserve Bahria behaviour, but it must be configuration. |
| P0 | `inputs.py:205-212` | Provisional-calendar detection requires the exact keys `approved_teaching_slots`, `friday_prayer_window`, `csp_event_windows` | A second university without those key names is permanently `PROVISIONAL`. | Replace key-presence checks with an explicit `calendar.quality`/`verification` block. |
| P0 | `inputs.py:240-245` | Identity statuses `PROVISIONAL_ALIAS_GROUP` and `UNRESOLVED_COMPOSITE_LABEL` are literal engine values | Bahria audit vocabulary. | Generic `identity_group` + `identity_status` enum owned by the canonical schema; legacy values mapped by the adapter. |
| P0 | `constraints.py:238-243` | Provenance source set is literally `{"REAL"}` plus `"SYNTHETIC"` | A new university using `CONFIRMED`, `IMPORTED`, or `VERIFIED` would receive false warnings. | Canonical `verification` state (`VERIFIED`, `PROVISIONAL`, `UNKNOWN`) and policy-configurable warnings. |
| P1 | `inputs.py:295-297` | Dataset/settings checksum key is named `workbook_sha256` | Assumes a single Excel workbook is the only source. | Generic `source_manifest` with one or more source hashes. |
| P1 | `inputs.py:171-190` | Every calendar period has the same elapsed length and the same start spacing | Many universities use mixed 50/80/120-minute periods or irregular grids. | Canonical requirement by `duration_minutes`; derive legal spans from actual slot boundaries. Keep uniform-grid fast path for Bahria. |
| P1 | `inputs.py:80-88` | One offering has exactly one teacher and one attendance group | Co-teaching, cross-listed electives, and shared cohorts need lists. | `teacher_ids: []` and `group_ids: []` in the canonical schema; engine initially supports length 1. |
| P1 | `inputs.py:361` | The string `"PROJECT"` triggers the unresolved-project path | Component types are open, but one literal controls a special case. | Generic `requires_contact_plan: false` / unresolved reason on the offering or policy. |
| P1 | `inputs.py:380` | `experimental` is inferred from the presence of `synthetic_scheduling` | Experiment plumbing leaks into the engine model. | Move to a run/experiment manifest, not a scheduling input semantic. |
| P2 | `inputs.py:20` and `initial_timetable.py:27` | Weekday vocabulary is duplicated as `Mon..Sun` | Locale/dataset naming must match exactly. | One calendar `days` collection; validate against it. Keeps compatibility with the current names. |
| P2 | `initial_timetable.py:272` | Wrapper named `construct_real_timetable` | "real" means the Bahria workbook here. | Rename to a neutral term-run wrapper when the canonical loader lands. |

### 3.2 Constraint validator (`backend/scheduler/constraints.py`)

| Severity | Location | Current behaviour | Proposed change |
| --- | --- | --- | --- |
| P1 | `constraints.py:194-205` | Clash resources are fixed to `TEACHER_CLASH`, `SECTION_CLASH`, `ROOM_CLASH` | Register resource dimensions (`teacher`, `group`, `room`; later equipment). Keep the same finding codes for compatibility. |
| P1 | `constraints.py:160-166` | Room type must equal one required type exactly | Allow a set of acceptable room types per component. |
| P1 | `constraints.py:85` | Non-consecutive block code contains `_LAB` regardless of component | Use a neutral `NON_CONSECUTIVE_BLOCK` for new data; keep the legacy code mapping for existing tests. |
| P1 | `constraints.py:244-295` | Warning catalogue is a Bahria audit checklist (`ENROLLMENT_UNVERIFIED`, `CAPACITY_ASSUMED`, etc.) | Move quality warnings to a configurable validation profile. Engine-level hard checks stay. |
| P2 | `constraints.py:219-234` | Alias warnings assume only teacher aliases | Generalize to ambiguous resource identity. |

The hard constraints themselves are sound and should not be rewritten. They need **policy inputs**, not new logic.

### 3.3 Curriculum layer (`backend/scheduler/curriculum.py`)

| Severity | Location | Current behaviour | Why it breaks generality | Proposed change |
| --- | --- | --- | --- | --- |
| P0 | `curriculum.py:20, 214-218` | Semester is parsed from a section label with `Semester N` regex | Another university may use `Year 2 Term 1`, `S5`, or no semester in the label. | Store `semester_number` (and `programme_id`, `curriculum_version_id`) explicitly on each attendance group/section. Adapter fills it for Bahria. |
| P0 | `curriculum.py:274-288` | Electives are detected by the word "elective" in the offering title, and base titles by stripping a trailing "Lab" | Course naming is institution-specific. | Explicit `is_elective`, `elective_placeholder_id`, and `elective_pool` on roadmap entries; explicit `elective_role`/`placeholder_id` on actual offerings in the canonical dataset. |
| P1 | `curriculum.py:254-257` | `CONTACT` is a special component; CONTACT matches either lecture or contact | Contact-hour courses are a Bahria Quran-course pattern. | Generic component policy: `CONTACT` may map to a `contact` component type with its own room/time rules. Keep the compatibility mapping. |
| P1 | `curriculum.py:209-226` | Loader assumes legacy arrays: `course_variants`, `sections`, `allied_groups`, `teacher_label_id` | This is the v1 Bahria shape. | Canonical loader reads `courses/components/groups/offerings`; legacy Bahria shape is handled by an adapter. |
| P2 | `curriculum.py:269-271` | Lab base title is derived by stripping `Lab` suffix | Fragile for titles such as "Laboratory" or "Practical". | Drive from placeholder metadata, not title text. |

### 3.4 Importers and fixtures

| File | Assessment | Proposed move |
| --- | --- | --- |
| `scripts/build_datasets.py` | Completely Bahria-specific: workbook name, sheet, columns A–K, `CSC`/`CSL` conventions, room lists, Allied heading, synthetic experiment. This is legitimate fixture code, but it is the only importer. | Move under an adapter namespace (for example `backend/adapters/bahria/` or `scripts/adapters/bahria/`). Keep it runnable and hash-checked. |
| `scripts/build_curriculum_roadmap.py` | Bahria-specific extraction, credit validation, programme/version constants. | Same: an adapter/provider, not core logic. |
| `scripts/report_curriculum.py` | Defaults to `BSCS` / `BSCS-OFFICIAL-2026`. | Accept institution/term/version from a manifest; keep defaults only as Bahria presets. |
| `data/*.json` | One flat dataset pair, one settings file, `workbook_sha256`, `allied_groups`, `friday_prayer_window`, `csp_event_windows`. | Keep byte-for-byte; wrap with institution/term manifest and map through the legacy adapter. |

### 3.5 Tests

Current tests split into two useful groups:

- **Engine tests** (`test_constraints.py`, parts of `test_initial_timetable.py`) build inputs from synthetic dictionaries. These are the seed of the institution-neutral test suite.
- **Bahria acceptance tests** (`test_published_timetable.py`, `test_meeting_coverage.py`, parts of `test_initial_timetable.py`, `test_curriculum.py`) assert Bahria counts, IDs, `F2`, `SEC-059`, `O-054`, etc. They should stay as fixture regressions.

Missing: a **second institution fixture** that uses different day names, different period lengths, different room types, different group tags, and no Bahria files. This is the strongest guard against future leakage.

## 4. Target architecture

Do this in place. There is no need to rename or rewrite the working scheduler package.

```text
backend/
  scheduler/                 universal engine
    model.py                 canonical dataclasses (new)
    inputs.py                canonical loader + validation (refactored)
    policy.py                hard/soft/quality policy objects (new)
    constraints.py           unchanged algorithm; policy-driven room/tags
    initial_timetable.py     unchanged algorithm; no F2 default
    rescheduling.py          unchanged
    curriculum.py            generic roadmap + comparison
  adapters/
    base.py                  DatasetAdapter protocol (new)
    bahria/
      legacy_v1.py           reads existing data/*.json unchanged
      workbook.py            current build_datasets logic
      roadmap.py             current roadmap extraction
      term.py                Fall 2026 manifest
    university_b/            second fixture adapter (new, test only)

institutions/                shipped profile templates / importers
  bahria/
    institution.json         name, timezone, programme catalogue
    terms/fall-2026.json     seed manifest for the default profile
  university-b/              synthetic acceptance fixture

profiles/                    saved local profiles (created once, reused)
  bahria-university/
    institution.json
    terms/
      fall-2026/
        profile.json         active profile metadata
        dataset.json         canonical rooms, teachers, groups, offerings, calendar
        curriculum.json      saved programme/version/semester roadmap
        policies.json        saved room, calendar, validation, and soft rules
        import.json          source adapter, hashes, import time, review notes
  university-b/              test profile only
  app-state.json             last active profile and last selectors

scripts/
  validate.py                CLI: validate/construct from a saved profile
  import_profile.py          CLI: adapter -> saved canonical profile (run once)
  report_curriculum.py       CLI: generic selection inside a profile
```

### 4.1 Layer rules

1. `backend/scheduler/**` may not contain an institution name, campus room code, course code, programme code, or term name.
2. Institution names, codes, room lists, calendars, policies, and curricula live in saved profiles, not in the engine.
3. Importers are the only code that understands a source Excel/CSV layout.
4. Every importer emits the same canonical schema and must pass schema validation before a profile is saved.
5. Existing Bahria v1 JSON remains immutable. The Bahria adapter reads it and produces canonical profile data once; the original files are never edited.
6. Runtime selection is by `profile_id` plus `programme_id`, `curriculum_version_id`, `semester`, and `section/group`. `profile_id` is persisted and is not requested on every run.
7. A missing capacity, teacher, or calendar value is stored as unknown and surfaced as a warning. It is not converted into a repeated user prompt.

### 4.2 Proposed canonical schema

This is the standard contract between importers and the engine.

```json
{
  "schema_version": "2.0",
  "institution": {
    "id": "bahria-university",
    "name": "Bahria University",
    "timezone": "Asia/Karachi"
  },
  "term": {
    "id": "fall-2026",
    "label": "Fall 2026",
    "starts_on": null,
    "ends_on": null
  },
  "calendar": {
    "days": [
      {"id": "Mon", "label": "Monday", "order": 1}
    ],
    "periods": [
      {"id": "Mon-08:30", "day": "Mon", "start": "08:30", "end": "09:25",
       "allowed_group_tags": ["REGULAR", "ALLIED"]}
    ],
    "closures": [
      {"id": "fri-prayer", "kind": "PRAYER", "hard": true,
       "recurring": {"day": "Fri", "start": "12:30", "end": "14:00"}}
    ],
    "quality": {"status": "PROVISIONAL", "note": "Observed grid"}
  },
  "rooms": [
    {"id": "R-F2", "code": "F2", "room_types": ["LECTURE"],
     "capacity": 45, "capacity_status": "ASSUMED",
     "location": {"building": null}, "availability": {"unavailable_period_ids": []}}
  ],
  "groups": [
    {"id": "SEC-059", "label": "Semester 5 A",
     "programme_id": "BSCS", "curriculum_version_id": "BSCS-OFFICIAL-2026",
     "semester": 5, "size": 45, "tags": ["REGULAR"]}
  ],
  "teachers": [
    {"id": "T030", "label": "Workbook label",
     "identity": {"group_id": "T030", "status": "CONFIRMED"},
     "availability": {"unavailable_period_ids": []},
     "preferences": {"avoid_period_ids": []}}
  ],
  "courses": [
    {"id": "CSC320", "code": "CSC 320", "title": "Operating Systems",
     "components": [
       {"id": "CSC320-L", "type": "LECTURE", "credits": 3},
       {"id": "CSC320-P", "type": "LAB", "credits": 1}
     ]}
  ],
  "offerings": [
    {"id": "O-066", "course_id": "CSC320", "component_id": "CSC320-L",
     "group_ids": ["SEC-059"], "teacher_ids": ["T030"],
     "sessions": [
       {"periods": 1, "allowed_room_types": ["LECTURE"]},
       {"periods": 2, "allowed_room_types": ["LECTURE"]}
     ],
     "elective": null,
     "unresolved_reason": null}
  ],
  "baseline": [
    {"offering_id": "O-066", "session_index": 1,
     "period_id": "Mon-10:30", "room_id": "R-F5"}
  ],
  "policies": {
    "hard": {
      "require_contiguous_sessions": true,
      "session_must_stay_on_one_day": true,
      "enforce_capacity": true,
      "room_type_by_component": {"LECTURE": ["LECTURE"], "LAB": ["LAB"]}
    },
    "soft": {"weights": {}},
    "quality": {"warn_on_unverified_capacity": true}
  },
  "provenance": {"sources": [{"id": "workbook", "sha256": "..."}]}
}
```

Key changes from v1:

| v1 concept | Canonical concept |
| --- | --- |
| `sections` + `allied_groups` | One `groups` collection with `tags` |
| `allied_only` boolean | `allowed_group_tags` on each period |
| `friday_prayer_window`, `csp_event_windows` | Generic `closures` with `kind`, dates, `hard` |
| `course_codes` + `course_variants` | `courses` with explicit `components` |
| `contact_requirements` + `offering_id` | `offerings[].sessions` |
| `observed_sessions` + `observed_timing` | `baseline` placements |
| `room_compatibility.room_type_by_session_type` | `policies.hard.room_type_by_component` |
| `source_classification: REAL/ASSUMED/SYNTHETIC` | `status: VERIFIED/PROVISIONAL/UNKNOWN` plus optional `source_tag` |
| Label-derived semester | Explicit `groups[].semester` |

### 4.3 Adapter contract

```python
class DatasetAdapter(Protocol):
    def read(self, manifest: TermManifest) -> CanonicalDataset: ...
```

- `bahria/legacy_v1.py` reads the existing `fall-2026.real.json` and `scheduling-assumptions.json` without modifying them and populates canonical objects.
- `bahria/workbook.py` retains the current workbook extraction and `--check` hashes.
- A future CSV/Excel adapter only needs to produce canonical records and pass the same schema validator.
- Adapters own all column letters, sheet names, course-code conventions, term labels, and campus room mappings.

### 4.4 Persistent university profiles

A **profile** is the saved, reusable unit of configuration. It binds one institution and one academic-term snapshot and contains everything a run needs:

- rooms, room types, capacities, locations, and availability;
- teachers, identity groups, availability, and preferences;
- sections/attendance groups, sizes, and tags;
- courses, components, offerings, contact requirements, and baseline meetings;
- calendar periods and closures;
- curriculum programme/version/semester roadmap;
- hard, soft, and quality policies.

A profile is **not** a tenant or an account. It is a local JSON snapshot with no authentication, roles, or enterprise infrastructure. The academic project uses the filesystem, not a multi-tenant database.

#### Profile layout

```text
profiles/
  bahria-university/
    institution.json
    terms/
      fall-2026/
        profile.json       profile identity, links, revision, default flag
        dataset.json       canonical rooms/teachers/groups/offerings/calendar
        curriculum.json    saved roadmap and source metadata
        policies.json      hard/soft/quality rules
        import.json        adapter id, source hashes, import timestamp, review notes
  app-state.json           active_profile_id and last UI selections
```

`profile.json` is deliberately small:

```json
{
  "schema_version": "1.0",
  "profile_id": "bahria-university/fall-2026",
  "institution": {"id": "bahria-university", "name": "Bahria University"},
  "term": {"id": "fall-2026", "label": "Fall 2026"},
  "programmes": ["BSCS"],
  "curriculum_versions": ["BSCS-OFFICIAL-2026"],
  "files": {
    "dataset": "dataset.json",
    "curriculum": "curriculum.json",
    "policies": "policies.json",
    "import": "import.json"
  },
  "revision": 1,
  "is_default": true,
  "saved_at": "2026-12-09T00:00:00Z"
}
```

#### Profile lifecycle

| Stage | User action | System behaviour |
| --- | --- | --- |
| First launch | None | Load the shipped default Bahria Fall 2026 profile. No university prompt. |
| Normal run | Choose programme, semester, section | Load the active saved profile and run the validator/constructor. No data entry. |
| Reschedule | Choose a saved run/baseline | Reuse the same profile and saved baseline. No re-import. |
| Switch institution | Open the profile switcher only | List saved profiles; load the selected one. |
| Add institution | Import once from Excel/CSV | Run the adapter, validate, show a review summary, save the canonical profile. |
| Correct data | Edit the saved profile once | Persist the correction and an audit note; later runs reuse it. |
| Next term | Add a term snapshot to the institution | Import once; previous terms remain available. |

#### Default and first launch

Bahria Fall 2026 is the initial default. It is seeded from the existing immutable `data/` files during first-run initialization, then materialized as a canonical profile. The original dataset, settings, workbook, and roadmap files remain byte-for-byte unchanged.

At startup:

1. Read `profiles/app-state.json`.
2. If it names an existing profile, open it.
3. Otherwise open the profile marked `is_default`.
4. Otherwise, only if no profile exists, show the profile chooser/import screen.

The application must never ask for institution details when a valid saved profile exists.

#### What is saved once

| Saved in the profile | Never asked again per run |
| --- | --- |
| Room codes, types, capacities, availability | Room capacity/type entry |
| Teacher labels, identity groups, availability, preferences | Teacher roster entry |
| Sections/groups, sizes, programme, semester | Section size/ownership entry |
| Calendar periods and closures | Slot entry |
| Courses, components, offerings, contact plans | Offering/contact-plan entry |
| Curriculum roadmap and elective placeholders | Curriculum upload |
| Hard/soft/quality policies | Rule re-entry |

Unknown or unverified values remain stored as unknown and are reported as warnings. They are not converted into blocking prompts on every run.

#### UI contract

The normal application surface stays aligned with the assignment:

```text
Run screen
  Profile:  Bahria University — Fall 2026        [read-only context]
  Programme:  BSCS
  Semester:   5
  Section:    SEC-059
  [Load data] [Run solver]
  [View timetable] [Export] [Reschedule]

Profiles screen (only when switching/adding)
  Saved profiles list
  [Import new university]
  [Set default] [Edit configuration] [Delete]
```

- The run screen does not contain a university field.
- The profiles screen is the only place to switch institution.
- Import is an explicit one-time setup action.
- There is no login, role management, tenant isolation, or remote account service.
- Saved profiles are local to the application directory.

#### Persistence rules

1. Writes are atomic (temporary file then replace) so a crash cannot leave a half-saved profile.
2. Every saved profile records its schema version, revision, adapter, source hashes, and save time.
3. Profiles are independent: editing or deleting one cannot change another.
4. A profile load validates the canonical schema and fails with a clear repair message, not a silent partial schedule.
5. The shipped default profile is read-only seed data; first-run materialization creates the editable copy.
6. `app-state.json` stores only convenience state: last profile and last programme/semester/section. It is not a source of truth for scheduling data.
7. No scheduling algorithm reads `institutions/` or `scripts/` directly. It reads a loaded profile only.

## 5. Proposed staged changes

### Phase 0 — Freeze and measure (no behaviour change)

1. Record the current 71-test baseline and the existing file hashes.
2. Add this audit to the docs.
3. Add a canonical-schema contract test using the current Bahria data, proving the adapter reproduces the same `SchedulingInputs`.
4. Add a profile round-trip test: save, reload, and run from the saved profile with identical results.
5. Add a second synthetic institution profile that touches no Bahria file. Start with a small but different setup: different day set, 90-minute periods, `TUTORIAL` rooms, two group tags, no Allied concept, no Quran contact course.

### Phase 1 — Remove silent institution policy (small, targeted)

1. Delete the `("F2",)` default; make room preference explicit configuration.
2. Replace `allied_only`/`ALLIED_ONLY` with `tags`/`allowed_group_tags` in the canonical model. Keep a Bahria adapter mapping.
3. Replace `friday_prayer_window` and `csp_event_windows` with generic `closures`.
4. Replace the strict `LECTURE == LECTURE` and `LAB == LAB` loader assertion with `policies.hard.room_type_by_component`.
5. Replace `REAL`/`SYNTHETIC` checks with canonical verification states.
6. Replace the `PROJECT` literal special case with an explicit unresolved/unplanned flag.
7. Keep `constraints.py` algorithm and finding codes unchanged.

### Phase 2 — Canonical curriculum and group metadata

1. Add explicit `semester`, `programme_id`, and `curriculum_version_id` to groups; stop parsing section labels.
2. Replace elective-title heuristics with explicit placeholder/role metadata.
3. Make `load_actual_dataset` a legacy adapter; add a canonical loader.
4. Move Bahria roadmap extraction under the Bahria adapter.
5. Keep the existing roadmap JSON and report output unchanged.

### Phase 3 — Persistent profiles and first-class selection

1. Add `profiles/<institution>/<term>/` with the saved dataset, curriculum, policies, and import metadata.
2. Seed and materialize Bahria Fall 2026 as the default profile from the existing `data/` files; leave the originals untouched.
3. Add `profiles/app-state.json` for `active_profile_id` and last programme/semester/section.
4. Add CLI commands to list, import, validate, activate, and run a saved profile.
5. Add selection by profile, programme, version, semester, and section.
6. Validate every profile at load time and refuse a corrupt profile with a repair message.
7. Add tests proving the default profile opens without prompts and that a second profile switches without Bahria leakage.

### Phase 4 — Generalize the input model only where needed

1. Mixed period lengths (`duration_minutes`-driven spans) if the second university requires them.
2. Multiple teachers per offering.
3. Multiple groups per offering / cross-listed electives.
4. Date-aware one-off holidays and room closures.
5. Extensible resource dimensions for clashes.

These are schema-ready from the start but can remain single-value in the engine until a real dataset needs them.

### Phase 5 — Solvers and UI

Only after Phases 1–3 are reviewed and the second fixture passes: GA, SA, objective functions, and the assignment-aligned UI.

The UI implements exactly the saved-profile contract in §4.4:

1. **Run screen** — profile shown as read-only context; select programme, semester, and section; run the solver.
2. **Results** — view and export the timetable.
3. **Reschedule** — reuse the saved profile and baseline.
4. **Profiles screen** — switch, import once, set default, edit, or delete a saved university profile.

No login, roles, tenant administration, or per-run university/data forms.

## 6. What must not change

- The original workbook `BS(CS) Timetable Fall 2026.xlsx`.
- `data/fall-2026.real.json`, `data/fall-2026.experimental.json`, `data/scheduling-assumptions.json`, and their recorded SHA-256 values.
- The existing Bahria roadmap JSON and its reviewed extraction.
- The hard-constraint semantics: complete placement, fixed teacher, availability, room fit, no clashes, contact lengths, unresolved projects.
- The initial constructor's conservative behaviour and the 132/132 real result.
- The default Bahria Fall 2026 profile must open without any data-entry prompt.
- Normal runs must not require re-entering rooms, capacities, teachers, sections, calendar, curriculum, or rules.
- All 71 currently passing tests.
- No GA, SA, or frontend work in this phase.

## 7. Risks and open decisions

1. **How generic should the model be before the second university exists?** Recommendation: freeze the canonical schema now, but implement only the fields Bahria needs. Do not build speculative features the engine cannot test.
2. **Canonical `groups` vs Bahria `sections`/`allied_groups`.** Recommendation: one `groups` collection with tags. Keep legacy arrays only in the adapter.
3. **Room policy.** Recommendation: `component_type -> allowed room types` in policy. Default Bahria profile preserves today's behaviour.
4. **Calendar granularity.** Recommendation: keep the uniform fast path now, but define sessions by duration and flag uniform-grid assumptions explicitly.
5. **Provenance vocabulary.** Recommendation: canonical `verification` states; keep `REAL`/`ASSUMED`/`SYNTHETIC` as adapter/source tags for audit output.
6. **Profile storage.** Recommendation: plain JSON under `profiles/` with atomic writes. No SQLite, server, or account system unless concurrent multi-user editing is later required.
7. **Profile granularity.** Recommendation: one saved snapshot per institution and term, grouped under the institution. Bahria Fall 2026 is the shipped default; future Bahria terms are added alongside it.
8. **Default profile materialization.** Recommendation: first run creates an editable canonical copy from the existing `data/` files. The originals remain untouched and hash-verified.
9. **Profile edits.** Recommendation: save corrections to the profile with an audit note and revision number. Do not ask again on later runs.
10. **Test count.** The 42 figure in the request is stale; the current suite is 71 tests. Freeze 71 as the regression baseline.

## 8. Verification of this audit

This audit changed no Python, JSON, workbook, or test file. It only adds this document. The previously verified state remains:

- `python -B -m unittest discover -q` — 71 passed.
- `python scripts/build_datasets.py --check` — passed.
- `python scripts/build_curriculum_roadmap.py --check` — passed.
- Workbook and dataset SHA-256 hashes unchanged.

## 9. Recommendation

Approve Phases 0–3 as the foundation:

1. **Phase 0** freezes the 71-test baseline and adds the canonical-schema and profile round-trip tests.
2. **Phases 1–2** remove the hidden Bahria policy and establish the canonical input/curriculum contract.
3. **Phase 3** ships the persistent profile store, the default Bahria Fall 2026 profile, and profile-based selection.

This preserves the validator, the constructor, the existing Bahria data, and the current 132/132 result. The UI then only needs the assignment flow: load, solve, view/export, reschedule, with university switching confined to a profiles screen. Phase 4 can wait for a second real university's data; Phase 5 remains blocked until this audit is reviewed.
