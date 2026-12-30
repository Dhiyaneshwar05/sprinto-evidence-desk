"""Run the local Evidence Desk demo with Python's standard library."""
import argparse
import base64
from functools import partial
from hmac import compare_digest
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
from urllib.parse import quote, unquote, urlsplit

from seed import seed_workspace
from workflow import EvidenceDesk, MAX_UPLOAD_BYTES, USERS, WorkflowError

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
SAMPLE_FILES = {
    f"/samples/{name}": ROOT / "fixtures" / name
    for name in ("orchid-december-renewal.txt", "willow-december-renewal.txt")
}
MAX_BODY_BYTES = ((MAX_UPLOAD_BYTES + 2) // 3) * 4 + 65536
ACTOR_COOKIE = "evidence_desk_actor"
IDENTIFIER = r"([a-zA-Z0-9_-]+)"
CHECK_ROUTE = re.compile(rf"/api/checks/{IDENTIFIER}")
ISSUE_ROUTE = re.compile(rf"/api/checks/{IDENTIFIER}/requests")
REQUEST_ROUTE = re.compile(rf"/api/requests/{IDENTIFIER}/(evidence|decisions)")
ARTIFACT_ROUTE = re.compile(rf"/api/requests/{IDENTIFIER}/evidence/{IDENTIFIER}")


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, desk, reviewer_credentials, secure_session, **kwargs):
        self.desk = desk
        self.reviewer_credentials = reviewer_credentials
        self.secure_session = secure_session
        super().__init__(*args, **kwargs)

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("PUT")

    def dispatch(self, method):
        try:
            route = urlsplit(self.path)
            if method == "GET" and route.path == "/healthz":
                self.json_response({"status": "ok"})
                return
            if self.reviewer_credentials and not self.authorized():
                self.respond(
                    b"Use the Evidence Desk reviewer credentials.",
                    "text/plain; charset=utf-8",
                    401,
                    {"WWW-Authenticate": 'Basic realm="Evidence Desk", charset="UTF-8"'},
                )
                return
            if method == "GET":
                self.get(route.path, route.query)
            else:
                self.mutate(method, route.path)
        except WorkflowError as error:
            self.json_response({"error": str(error)}, error.status)
        except (BrokenPipeError, ConnectionResetError):
            return

    def authorized(self):
        scheme, _, credentials = self.headers.get("Authorization", "").partition(" ")
        return scheme.lower() == "basic" and compare_digest(
            credentials.encode("utf-8"), self.reviewer_credentials
        )

    @property
    def actor(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            return "alex"
        candidate = cookies.get(ACTOR_COOKIE)
        if candidate and candidate.value in USERS:
            return candidate.value
        return "alex"

    def get(self, path, query):
        if path == "/api/workspace":
            self.json_response(self.desk.workspace(self.actor))
            return
        if path in SAMPLE_FILES:
            self.respond(SAMPLE_FILES[path].read_bytes(), "text/plain; charset=utf-8")
            return
        if match := ARTIFACT_ROUTE.fullmatch(path):
            filename, mime_type, payload = self.desk.artifact(self.actor, *match.groups())
            disposition = "attachment" if query == "download=1" else "inline"
            disposition = f"{disposition}; filename*=UTF-8''{quote(filename, safe='')}"
            if mime_type.startswith("text/"):
                mime_type = f"{mime_type}; charset=utf-8"
            self.respond(payload, mime_type, headers={"Content-Disposition": disposition})
            return
        if path.startswith("/api/"):
            raise WorkflowError("Endpoint not found.", 404)
        requested = "index.html" if path == "/" else unquote(path.lstrip("/"))
        if requested.startswith("static/"):
            requested = requested[len("static/"):]
        file_path = (STATIC / requested).resolve()
        if not file_path.is_relative_to(STATIC) or not file_path.is_file():
            raise WorkflowError("Page not found.", 404)
        mime_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        if mime_type.startswith("text/") or mime_type == "application/javascript":
            mime_type = f"{mime_type}; charset=utf-8"
        self.respond(file_path.read_bytes(), mime_type)

    def mutate(self, method, path):
        if method == "POST" and path == "/api/session":
            user_id = self.json_body().get("userId")
            if not isinstance(user_id, str) or user_id not in USERS:
                raise WorkflowError("Choose an available demo persona.")
            cookie = f"{ACTOR_COOKIE}={user_id}; Path=/; HttpOnly; SameSite=Strict"
            if self.secure_session:
                cookie += "; Secure"
            self.json_response({"actor": USERS[user_id]}, headers={"Set-Cookie": cookie})
            return
        if method == "POST" and path == "/api/checks":
            self.json_response(self.desk.save_check(self.actor, self.json_body()), 201)
            return
        if method == "PUT" and (match := CHECK_ROUTE.fullmatch(path)):
            self.json_response(self.desk.save_check(self.actor, self.json_body(), match[1]))
            return
        if method == "POST" and (match := ISSUE_ROUTE.fullmatch(path)):
            self.json_response(self.desk.create_request(self.actor, match[1], self.json_body()), 201)
            return
        if method == "POST" and (match := REQUEST_ROUTE.fullmatch(path)):
            request_id, action = match.groups()
            if action == "evidence":
                self.json_response(self.desk.submit(self.actor, request_id, self.json_body()), 201)
            else:
                self.json_response(self.desk.decide(self.actor, request_id, self.json_body()))
            return
        raise WorkflowError("Endpoint not found.", 404)

    def json_body(self):
        if self.headers.get_content_type() != "application/json":
            raise WorkflowError("Send the request as JSON.", 415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise WorkflowError("Invalid request length.") from None
        if size <= 0:
            raise WorkflowError("The request body is empty.")
        if size > MAX_BODY_BYTES:
            raise WorkflowError("Evidence files must be 5 MiB or smaller.", 413)
        try:
            body = json.loads(self.rfile.read(size))
        except (UnicodeError, ValueError, RecursionError):
            raise WorkflowError("Invalid JSON request.") from None
        if not isinstance(body, dict):
            raise WorkflowError("Send a JSON object.")
        return body

    def json_response(self, value, status=200, headers=None):
        payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.respond(payload, "application/json; charset=utf-8", status, headers)

    def respond(self, payload, content_type, status=200, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="listen address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="HTTP port (default: 8000)")
    parser.add_argument("--data-dir", type=Path, default=ROOT / ".data", help="local demo data directory")
    args = parser.parse_args()
    password = os.environ.get("EVIDENCE_DEMO_PASSWORD")
    hosted = args.host not in {"127.0.0.1", "localhost"}
    if hosted and not password:
        parser.error("Set EVIDENCE_DEMO_PASSWORD before listening outside loopback.")
    args.data_dir.mkdir(parents=True, exist_ok=True)

    desk = EvidenceDesk(args.data_dir / "evidence-desk.sqlite3")
    desk.initialize(seed_workspace)
    credentials = base64.b64encode(f"reviewer:{password}".encode("utf-8")) if password else None
    handler = partial(Handler, desk=desk, reviewer_credentials=credentials, secure_session=hosted)
    try:
        server = ThreadingHTTPServer((args.host, args.port), handler)
    except OSError as error:
        parser.exit(1, f"Could not start Evidence Desk on port {args.port}: {error}\n")
    with server:
        print(f"Evidence Desk is ready at http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
