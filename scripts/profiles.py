"""Manage saved profiles, generate or repair timetables, and export CSV."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.profiles import ProfileError, ProfileStore  # noqa: E402
from backend.application import TimetableApplication, timetable_csv  # noqa: E402
from backend.profiles.store import _atomic_write  # noqa: E402
from backend.scheduler.optimizer import ALGORITHMS, SearchConfig  # noqa: E402


def _document(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ProfileError(f"Cannot read {path}: {error}") from error


def _print_profiles(store):
    profiles = store.list_profiles()
    if not profiles:
        print("No saved profiles.")
        return
    active = store.active_profile_id()
    for profile in profiles:
        marker = "*" if profile.profile_id == active else " "
        default = " [default]" if profile.is_default else ""
        print(
            f"{marker} {profile.profile_id}{default}  "
            f"{profile.institution_name} - {profile.term_label}  "
            f"rev {profile.revision}  programmes={','.join(profile.programmes) or '-'}"
        )


def _run(store, args):
    app = TimetableApplication(store)
    body = {
        "programme": args.programme, "semester": args.semester, "section": args.section,
        "algorithm": args.algorithm, "baseline_id": args.baseline,
        "exceptions": [{"kind": kind, "id": resource, "period_id": slot} for kind, resource, slot in args.block],
        "config": {
            "repair": args.repair, "seed": args.seed, "iterations": args.iterations,
            "population_size": args.population_size, "mutation_rate": args.mutation_rate,
            "temperature": args.temperature, "cooling_rate": args.cooling_rate,
            "weights": _document(args.weights) if args.weights else {},
        },
    }
    if args.week_of is not None:
        body["week_of"] = args.week_of
    result = app.generate(body)
    print(f"Profile: {result['profile_id']} ({result['institution']['name']} - {result['term']['label']})")
    print(f"Selection: {args.programme} semester {args.semester}, {args.section}")
    print(f"Algorithm: {args.algorithm} (seed {args.seed})")
    print(f"Status: {result['status']}")
    print(f"Meetings: {len(result['meetings'])}/{result['required_meetings']} "
          f"(unresolved projects excluded: {result['unresolved_offerings']})")
    print(f"Validation: {result['validation']['status']}")
    print(f"Hard violations: {result['validation']['hard_violation_count']}")
    if result["changes"]:
        print(f"Mandatory corrections: {len(result['changes']['mandatory_corrections'])}")
        print(f"Optional changed meetings: {result['changes']['optional_changed_meetings']}")
    if result["score"] is not None:
        initial = result["initial_score"]
        print(f"Soft penalty: {result['score']['soft']:.4f}; objective: {result['score']['objective']:.4f}")
        if initial is not None:
            print(f"Initial scheduler soft penalty: {initial['soft']:.4f}")
    for failure in result["failures"]:
        print(failure["message"])
    if result.get("curriculum"):
        comparison = result["curriculum"]
        print(
            f"Curriculum: matched={len(comparison['matched'])} missing={len(comparison['missing'])} "
            f"additional={len(comparison['additional'])} electives_resolved={len(comparison['elective_resolved'])} "
            f"electives_unresolved={len(comparison['elective_unresolved'])}"
        )
    if args.save:
        snapshot = app.revisions.save(result, args.save)
        print(f"Saved timetable revision {snapshot['revision']}: {snapshot['id']}")
    if args.export:
        _atomic_write(Path(args.export), timetable_csv(result).encode("utf-8-sig"))
        print(f"Exported {args.export}")
    return 0 if result["status"] == "COMPLETE" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None, help="Profile store root (default: profiles/)")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("list", help="List saved profiles")
    subparsers.add_parser("seed-default", help="Materialize the shipped default if missing")

    show = subparsers.add_parser("show", help="Show one saved profile")
    show.add_argument("profile")

    validate = subparsers.add_parser("validate", help="Validate one saved profile")
    validate.add_argument("profile")

    for name, help_text in (
        ("activate", "Set the active profile"),
        ("set-default", "Mark a profile as the protected default"),
        ("delete", "Delete a non-default profile"),
        ("recover", "Restore the last valid saved revision of a damaged profile"),
    ):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument("profile")

    import_command = subparsers.add_parser("import", help="Import canonical profile JSON files")
    import_command.add_argument("profile")
    import_command.add_argument("--dataset", required=True)
    import_command.add_argument("--policies", required=True)
    import_command.add_argument("--curriculum")
    import_command.add_argument("--default", action="store_true")
    import_command.add_argument("--replace", action="store_true")

    correct = subparsers.add_parser("correct", help="Save a correction with an audit note")
    correct.add_argument("profile")
    correct.add_argument("--note", required=True)
    correct.add_argument("--dataset")
    correct.add_argument("--policies")
    correct.add_argument("--curriculum")

    run = subparsers.add_parser("run", help="Normal run: programme, semester, section")
    run.add_argument("--programme", required=True)
    run.add_argument("--semester", required=True, type=int)
    run.add_argument("--section", required=True)
    defaults = SearchConfig()
    run.add_argument("--algorithm", choices=ALGORITHMS, default="initial")
    run.add_argument("--seed", type=int, default=defaults.seed)
    run.add_argument("--iterations", type=int, default=defaults.iterations, help="GA generations or SA steps")
    run.add_argument("--population-size", type=int, default=defaults.population_size)
    run.add_argument("--mutation-rate", type=float, default=defaults.mutation_rate)
    run.add_argument("--temperature", type=float, default=defaults.temperature)
    run.add_argument("--cooling-rate", type=float, default=defaults.cooling_rate)
    run.add_argument("--week-of", help="ISO Monday date for one-off calendar closures")
    run.add_argument("--weights", help="Path to a JSON object overriding soft penalty weights")
    run.add_argument("--repair", action="store_true")
    run.add_argument("--baseline", help="Saved timetable ID for repair; defaults to the published baseline")
    run.add_argument("--block", action="append", nargs=3, default=[], metavar=("KIND", "ID", "PERIOD"),
                     help="Repair: block an assigned teacher or room (kind: teacher or room)")
    run.add_argument("--save", metavar="NAME", help="Save the feasible result as an immutable revision")
    run.add_argument("--export", metavar="CSV", help="Export the complete timetable to CSV")
    subparsers.add_parser("timetables", help="List the active profile's timetable revisions")

    args = parser.parse_args(argv)
    store = ProfileStore(Path(args.root) if args.root else ROOT / "profiles")

    try:
        if args.command != "recover":
            # An explicit import can bootstrap a new store without seed data.
            store.initialize(seed_default=args.command != "import")
        if args.command == "list":
            _print_profiles(store)
        elif args.command == "seed-default":
            _print_profiles(store)
        elif args.command == "show":
            loaded = store.load(args.profile)
            print(json.dumps(loaded.profile, indent=2, ensure_ascii=False))
        elif args.command == "validate":
            loaded = store.load(args.profile)
            loaded.scheduling_inputs()
            print(
                f"Profile {loaded.profile_id} is valid: revision {loaded.revision}, "
                f"groups={len(loaded.dataset['groups'])}, "
                f"offerings={len(loaded.dataset['offerings'])}, "
                f"rooms={len(loaded.dataset['rooms'])}, "
                f"teachers={len(loaded.dataset['teachers'])}"
            )
        elif args.command == "activate":
            store.activate(args.profile)
            print(f"Active profile: {args.profile}")
        elif args.command == "set-default":
            store.set_default(args.profile)
            print(f"Default profile: {args.profile}")
        elif args.command == "delete":
            store.delete(args.profile)
            print(f"Deleted profile: {args.profile}")
        elif args.command == "recover":
            summary = store.recover(args.profile)
            print(f"Valid revision for {summary.profile_id}: {summary.revision}")
        elif args.command == "import":
            summary = store.import_profile(
                args.profile,
                dataset=_document(args.dataset),
                policies=_document(args.policies),
                curriculum=_document(args.curriculum) if args.curriculum else None,
                import_record={"adapter": "canonical-json"},
                is_default=args.default,
                replace=args.replace,
            )
            print(f"Imported {summary.profile_id} (revision {summary.revision})")
        elif args.command == "correct":
            summary = store.save_correction(
                args.profile,
                note=args.note,
                dataset=_document(args.dataset) if args.dataset else None,
                policies=_document(args.policies) if args.policies else None,
                curriculum=_document(args.curriculum) if args.curriculum else None,
            )
            print(f"Saved {summary.profile_id} revision {summary.revision}")
        elif args.command == "run":
            return _run(store, args)
        elif args.command == "timetables":
            app = TimetableApplication(store)
            revisions = app.state()["timetables"]
            print(json.dumps(revisions, indent=2, ensure_ascii=False))
    except (ProfileError, ValueError, TypeError, OSError) as error:
        print(f"Profile error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
