"""Loopback HTTP API and production frontend assets, using the Python standard library."""

from collections import OrderedDict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Lock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from backend.application import timetable_csv
from backend.profiles import ProfileError, ProfileNotFoundError


ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
MAX_BODY = 16 * 1024 * 1024


def create_server(address, app, assets):
    static = {url: ((assets / name).read_bytes(), mime) for url, (name, mime) in ASSETS.items()}
    recent = OrderedDict()
    recent_lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        def _response(self, status, data, content_type, *, filename=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; object-src 'none'")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(data)

        def _json(self, status, value):
            self._response(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _request(self):
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Send a JSON request.")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                raise ValueError("Provide a nonempty JSON request of at most 16 MiB.")
            value = json.loads(self.rfile.read(length))
            if not isinstance(value, dict):
                raise ValueError("The request must be a JSON object.")
            return value

        def _generated(self, token):
            with recent_lock:
                result = recent.get(token) if isinstance(token, str) else None
            if result is None:
                raise ProfileNotFoundError("This unsaved result expired; generate it again or open a saved revision.")
            if app.profiles.active_profile_id() != result["profile_id"]:
                raise ProfileError("Open the profile this timetable belongs to.")
            return result

        def do_GET(self):
            route = urlsplit(self.path)
            query = {key: values[0] for key, values in parse_qs(route.query).items()}
            try:
                if route.path in static:
                    return self._response(HTTPStatus.OK, *static[route.path])
                if route.path == "/api/state":
                    return self._json(HTTPStatus.OK, app.state())
                if route.path == "/api/profile":
                    return self._json(HTTPStatus.OK, app.profile_documents(query.get("id")))
                if route.path == "/api/timetable":
                    return self._json(HTTPStatus.OK, app.active_revision(query.get("id")))
                if route.path == "/api/export":
                    result = app.active_revision(query["id"]) if "id" in query else self._generated(query.get("token"))
                    data = timetable_csv(result, group_id=query.get("group"), teacher_id=query.get("teacher"))
                    return self._response(HTTPStatus.OK, data.encode("utf-8-sig"), "text/csv; charset=utf-8",
                                          filename="timetable.csv")
                self._json(HTTPStatus.NOT_FOUND, {"error": "Page not found"})
            except ProfileNotFoundError as error:
                self._json(HTTPStatus.NOT_FOUND, {"error": str(error)})
            except (ProfileError, ValueError) as error:
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})

        def do_POST(self):
            route = urlsplit(self.path).path
            try:
                body = self._request()
                if route == "/api/profiles":
                    return self._json(HTTPStatus.OK, app.manage_profile(body))
                if route == "/api/generate":
                    result = app.generate(body)
                    token = uuid4().hex
                    with recent_lock:
                        recent[token] = result
                        while len(recent) > 12:
                            recent.popitem(last=False)
                    return self._json(HTTPStatus.OK, {**result, "token": token})
                if route == "/api/timetable":
                    result = self._generated(body.get("token"))
                    document = app.revisions.save(result, body.get("label"))
                    return self._json(HTTPStatus.CREATED, app.revisions.summary(document))
                self._json(HTTPStatus.NOT_FOUND, {"error": "Operation not found"})
            except ProfileNotFoundError as error:
                self._json(HTTPStatus.NOT_FOUND, {"error": str(error)})
            except (ProfileError, TypeError, ValueError, OSError) as error:
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})

    return ThreadingHTTPServer(address, Handler)
