# University Timetable Studio

Build, optimize, and repair university timetables from local term profiles. The
first launch opens **Bahria University — Fall 2026**. Its original workbook, real
and experimental datasets, scheduling assumptions, and official BSCS roadmap
are read-only inputs. The synthetic **University B** fixture tests independence
from Bahria's calendar, rooms, policy, and codes.

## Run the web app

Requires **Python 3.11+**, a current browser, and **Node.js 22+** for the frontend
build and optional browser tests. The application has no runtime packages to
install. From the project root:

```powershell
npm.cmd --prefix frontend run build
python -B scripts/serve.py
```

On macOS/Linux use `npm` in place of `npm.cmd`. Open
[http://127.0.0.1:8000/](http://127.0.0.1:8000/). The Python server runs the
backend API and serves `frontend/dist/`. `--port` and `--root` let you select a
different port or profile directory; `--no-seed` opens an empty workspace for a
standalone institution. The app binds to loopback and stores data on this machine.

[Watch the recorded University B walkthrough](docs/media/demo.webm) or open the
[application screenshots](docs/project_report.html) in the report.

### Generate, save, and repair

1. In **Run**, choose programme, semester, section, and **Initial scheduler**,
   **Genetic Algorithm (GA)**, or **Simulated Annealing (SA)**. The scheduler
   always schedules the active term so clashes across sections are checked.
2. Use **Calendar and optimization settings** for an optional Monday date,
   seed, iteration budget, GA population/mutation, SA temperature/cooling,
   and soft weights. Generate and inspect the hard conflicts, warnings,
   initial-versus-final soft penalty, and best-score trace. Lower is better.
3. Filter results by section or teacher. **Export CSV** follows the displayed
   filters. **Save revision** keeps a named snapshot of the result and settings.
4. To repair, expand **Repair an existing timetable**, choose the published
   timetable or a saved revision, and optionally block a teacher or room for a
   period. Click **Repair timetable**. The objective prioritizes the fewest
   optional changes, then preserving times and rooms, then the soft score.
   Save the result to keep it as a child revision of the selected baseline.

In **Profiles** you can select the institution and term, import canonical JSON,
activate or set a default, edit the configuration with an audit note, recover
its last valid revision, or delete a non-default profile. Import once; normal
runs reuse the saved rooms, teachers, calendars, and policies. See
[the profile format](docs/profile_format.md) for example fields and a standalone
University B import.

## Run the backend from the command line

These commands use the active profile. On a fresh store it is Bahria Fall 2026.

```powershell
python -B scripts/profiles.py run --programme BSCS --semester 5 --section SEC-059 --algorithm initial
python -B scripts/profiles.py run --programme BSCS --semester 5 --section SEC-059 --algorithm ga --seed 3 --iterations 18 --population-size 9
python -B scripts/profiles.py run --programme BSCS --semester 5 --section SEC-059 --algorithm sa --seed 3 --iterations 152 --temperature 0.22 --cooling-rate 0.97
```

Add `--save "Baseline"` to persist a valid run, `--export timetable.csv` to
export the full term, or `--week-of 2026-10-05` to apply one-off closures for
that week. See `scripts/profiles.py run --help` for all parameters. Example
repair from the published timetable:

```powershell
python -B scripts/profiles.py run --programme BSCS --semester 5 --section SEC-059 --algorithm sa --repair --block room F2 Mon-08:30 --save "Room closure repair"
python -B scripts/profiles.py timetables
```

Use `--repair --baseline <id>` to repair a saved revision of the current
profile configuration. To recover damaged **profile configuration**, run
`python -B scripts/profiles.py recover bahria-university/fall-2026`.

## Tests and experiment

```powershell
python -B -m unittest discover -q
python -B -m unittest tests.test_optimizer tests.test_phase4 -q
python -B -m unittest tests.test_profiles tests.test_application -q
python -B -X utf8 scripts/build_datasets.py --check
python -B -X utf8 scripts/build_curriculum_roadmap.py --check
node scripts/smoke_frontend.mjs
python -B -X utf8 scripts/benchmark.py --output benchmark.json --plot convergence.svg
```

The browser smoke test uses installed Chrome/Chromium (`CHROME` can specify the
executable); build the frontend first. It exercises import, activation, both
optimizers, filters, saved revisions, repair, and export through the built UI.
The benchmark tests seeds 0–9, three sizes, GA mutation ablation, and SA cooling
sensitivity. It outputs raw runs and a convergence plot. See the
[project report (PDF)](docs/project_report.pdf) for the comparison and
deployment recommendation, and the [roadmap](docs/roadmap.md) for status and
limitations.

### Share a submission copy

The [submission dataset archive](docs/submission-data.zip) contains importable
`real/` and `extended/` profile documents. To regenerate them:

```powershell
python -B scripts/export_submission_data.py submission-data
python -B scripts/export_submission_data.py submission-extended --extended
```

This exports importable copies with instructor pseudonyms and without source
cell references. The copies retain scheduling patterns, so they should still be
treated as pseudonymized data. The original source files remain unchanged. See
[the data dictionary](docs/data_dictionary.md) for provenance and data design.
