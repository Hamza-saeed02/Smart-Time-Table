"""Exercise the real HTTP workflow, persistence and profile isolation."""

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.application import TimetableApplication
from backend.profiles import ProfileCorruptError, ProfileStore
from backend.web import create_server
from tests.test_profiles import UNIVERSITY_B, fixture_document


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(TemporaryDirectory())
        self.root = Path(temporary) / "profiles"
        self.store = ProfileStore(self.root)
        self.store.initialize(seed_default=False)
        self.app = TimetableApplication(self.store)
        assets = Path(__file__).resolve().parents[1] / "frontend" / "src"
        self.enterContext(patch("http.server.BaseHTTPRequestHandler.log_message"))
        self.server = self.enterContext(create_server(("127.0.0.1", 0), self.app, assets))
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def get(self, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = Request(self.url + path, data=data, headers={"Content-Type": "application/json"} if data else {})
        with urlopen(request, timeout=10) as response:
            if response.headers.get_content_type() == "application/json":
                return json.load(response)
            return response.read().decode("utf-8-sig")

    def import_companion(self, institution="university-b"):
        docs = {key: fixture_document(f"{key}.json") for key in ("dataset", "policies", "curriculum")}
        docs["dataset"]["institution"]["id"] = institution
        docs["curriculum"]["institution_id"] = institution
        return self.get("/api/profiles", {"action": "import", "profile_id": f"{institution}/spring-2027", **docs})

    def generate(self, **options):
        return self.get("/api/generate", {"programme": "BSIT", "semester": 3, "section": "GROUP-A", **options})

    def test_http_import_optimize_save_reload_repair_and_export(self):
        self.assertIn("Timetable Studio", self.get("/"))
        state = self.import_companion()
        self.assertEqual(state["active"]["profile"]["profile_id"], UNIVERSITY_B)
        generated = self.generate(algorithm="ga", config={"iterations": 7, "seed": 3})
        self.assertEqual((generated["status"], len(generated["rows"])), ("COMPLETE", 3))
        self.assertEqual(generated["validation"]["hard_violation_count"], 0)
        first = self.get("/api/timetable", {"label": "Baseline", "token": generated["token"]})
        loaded = TimetableApplication(ProfileStore(self.root)).revisions.load(UNIVERSITY_B, first["id"])
        self.assertEqual(loaded["rows"], generated["rows"])
        affected = next(row for row in generated["meetings"] if row["offering_id"] == "O-LEC-A")
        repair = self.generate(
            algorithm="sa", baseline_id=first["id"], config={"repair": True, "iterations": 10},
            exceptions=[{"kind": "room", "id": affected["room_code"], "period_id": affected["start_slot_id"]}],
        )
        self.assertEqual(repair["validation"]["hard_violation_count"], 0)
        moved = next(row for row in repair["meetings"] if row["offering_id"] == "O-LEC-A")
        self.assertNotEqual((moved["room_code"], moved["start_slot_id"]), (affected["room_code"], affected["start_slot_id"]))
        second = self.get("/api/timetable", {"label": "Room closed", "token": repair["token"]})
        self.assertEqual((second["revision"], second["parent_id"]), (2, first["id"]))
        exported = list(csv.DictReader(self.get(f"/api/export?id={second['id']}&group=GROUP-A").splitlines()))
        self.assertEqual({row["block_id"] for row in exported}, {"O-LEC-A/1", "O-LAB-A/1"})
        self.assertEqual(self.get(f"/api/timetable?id={first['id']}")["rows"], generated["rows"])

    def test_revision_isolation_and_checksum_failure_are_reported(self):
        self.import_companion()
        generated = self.generate()
        first = self.get("/api/timetable", {"label": "Saved", "token": generated["token"]})
        self.import_companion("university-c")
        self.get("/api/profiles", {"action": "activate", "profile_id": "university-c/spring-2027"})
        with self.assertRaises(HTTPError) as missing:
            self.get(f"/api/timetable?id={first['id']}")
        self.assertEqual(missing.exception.code, 404)
        self.assertFalse(self.get("/api/state")["timetables"])
        path = self.store.load(UNIVERSITY_B).directory / "timetables" / f"{first['id']}.json"
        envelope = json.loads(path.read_text(encoding="utf-8"))
        envelope["document"]["label"] = "Changed"
        path.write_text(json.dumps(envelope), encoding="utf-8")
        with self.assertRaisesRegex(ProfileCorruptError, "checksum"):
            self.app.revisions.load(UNIVERSITY_B, first["id"])

    def test_http_returns_clear_errors_and_protects_the_default_profile(self):
        self.import_companion()
        requests = (
            ("/api/profiles", {"action": "delete", "profile_id": UNIVERSITY_B}, "cannot be deleted"),
            ("/api/generate", {"programme": "BSIT", "semester": 9, "section": "GROUP-A"}, "semester"),
            ("/api/generate", {"programme": "BSIT", "semester": 3, "section": "GROUP-A", "week_of": "2027-02-02"}, "Monday"),
        )
        for route, body, message in requests:
            with self.subTest(route=route, message=message):
                with self.assertRaises(HTTPError) as rejected:
                    self.get(route, body)
                self.assertEqual(rejected.exception.code, 400)
                self.assertIn(message, json.load(rejected.exception)["error"])
