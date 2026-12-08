# Project roadmap and status

| Phase | Status | Deliverables |
| --- | --- | --- |
| 0–3 | Complete | Immutable source inputs, canonical validation, explicit curriculum and verification metadata, independent saved profiles, CLI, and profile revision recovery. See [implementation notes](implementation_phases_0_3.md). |
| 4 | Complete | Mixed-period and elapsed-duration spans; co-teachers and shared groups; date-aware holidays and room closures; generic exclusive resources using the same clash logic as teachers, groups, and rooms. See [profile format](profile_format.md). |
| 5 | Complete | Shared seven-part objective; seeded GA and SA using the existing hard validator; comparison against the initial constructor; local web UI for profile management, generation, repair, viewing, revision storage, and CSV export. See [the project report](project_report.pdf). |

## Verified current behaviour

- All 132 Bahria required sessions have unique placements on each scheduler
  path. The conservative constructor retains the two `F2` repairs and no
  optional changes. Each algorithm schedules University B independently (3/3).
- An empty default store auto-loads Fall 2026; a clean store can import University
  B without seed files. The Run screen never asks for an institution.
- A saved run records both its solver parameters and the profile configuration
  revision it used. Repairs against a saved run retain the original snapshot
  and produce a new child when saved.
- The [convergence plot](convergence.svg) and the report cover 10 seeds at each
  problem size, hard and soft scores, runtime, and parameter sensitivity.

## Remaining limits and open data decisions

- Bahria teacher availability, aliases, enrolment, capacities, and some calendar
  rules remain provisional. Three projects have no confirmed contact plan.
  See [unresolved data questions](unresolved_questions.md) and
  [curriculum decisions](curriculum_roadmap.md).
- A run is a recurring weekly template or one concrete week. The app does not
  generate an individually optimized calendar for every week of a term.
- Cross-listing reserves each named group as a whole. The app has no student
  roster from which to infer overlaps between groups. Room changes are measured
  by room code; building-to-building travel time is unavailable.
- GA and SA are budgeted heuristics. When the search runs out of moves or
  budget, its result is not a proof that a better schedule is impossible.
- New institutions import canonical JSON; the Bahria workbook has its own
  adapter. A general raw workbook importer, authenticated hosted service, and
  student-level enrolment are outside this local project.
