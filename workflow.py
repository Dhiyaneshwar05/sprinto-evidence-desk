"""Persist check configuration, evidence, and review transitions."""
import base64
import binascii
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import PurePath
import re
import sqlite3
import uuid

USERS = {
    "alex": {"id": "alex", "name": "Alex Chen", "title": "Submitter & reviewer", "canManageChecks": False},
    "dana": {"id": "dana", "name": "Dana Brooks", "title": "Check owner", "canManageChecks": True},
    "priya": {"id": "priya", "name": "Priya Shah", "title": "Primary reviewer", "canManageChecks": False},
    "sam": {"id": "sam", "name": "Sam Rivera", "title": "Second reviewer", "canManageChecks": False},
}
ROUTING = {"none", "flagged", "high_impact", "always"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".txt": "text/plain",
    ".log": "text/plain",
    ".csv": "text/csv",
}
SIGNATURES = {
    "application/pdf": b"%PDF-",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
}
REVIEW_STATES = {"primary_review", "exception_review"}
SUBMISSION_STATES = {"awaiting_submission", "changes_requested"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS checks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    instructions TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    submitter_id TEXT NOT NULL,
    primary_reviewer_id TEXT NOT NULL,
    exception_reviewer_id TEXT,
    routing TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
    id TEXT PRIMARY KEY,
    check_id TEXT NOT NULL REFERENCES checks(id),
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    instructions TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    submitter_id TEXT NOT NULL,
    primary_reviewer_id TEXT NOT NULL,
    exception_reviewer_id TEXT,
    routing TEXT NOT NULL,
    subject TEXT NOT NULL,
    impact TEXT NOT NULL,
    due_date TEXT NOT NULL,
    correction_due_date TEXT,
    state TEXT NOT NULL CHECK (state IN (
        'awaiting_submission', 'primary_review', 'exception_review', 'changes_requested', 'approved'
    )),
    at_risk INTEGER NOT NULL DEFAULT 0 CHECK (at_risk IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES requests(id),
    version INTEGER NOT NULL,
    uploader_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size INTEGER NOT NULL,
    payload BLOB NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (request_id, version)
);
CREATE TABLE IF NOT EXISTS review_steps (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES requests(id),
    evidence_id TEXT NOT NULL REFERENCES evidence(id),
    stage TEXT NOT NULL CHECK (stage IN ('primary', 'exception')),
    reviewer_id TEXT NOT NULL,
    action TEXT,
    note TEXT,
    correction_due_date TEXT,
    decided_at TEXT,
    UNIQUE (evidence_id, stage)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_review
    ON review_steps (request_id) WHERE action IS NULL;
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES requests(id),
    kind TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_by_request ON events (request_id, id);
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class WorkflowError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_id():
    return uuid.uuid4().hex


def clean_text(body, key, maximum, required=False):
    value = body.get(key, "")
    if not isinstance(value, str):
        raise WorkflowError(f"{key} must be text.")
    value = value.strip()
    if len(value) > maximum or (required and not value):
        requirement = f"1 to {maximum}" if required else f"up to {maximum}"
        raise WorkflowError(f"{key} must be {requirement} characters.")
    return value


def clean_date(body, key, future=False):
    value = clean_text(body, key, 10, required=True)
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
    except ValueError:
        raise WorkflowError(f"{key} must be a valid date in YYYY-MM-DD format.") from None
    if future and parsed <= date.today():
        raise WorkflowError("The correction must be due on a future date.")
    return value


def check_fields(body):
    name = clean_text(body, "name", 120, required=True)
    description = clean_text(body, "description", 600)
    instructions = clean_text(body, "instructions", 2000, required=True)
    submitter = clean_text(body, "submitterId", 32, required=True)
    primary = clean_text(body, "primaryReviewerId", 32, required=True)
    routing = clean_text(body, "routing", 32, required=True)
    exception = body.get("exceptionReviewerId")
    if exception is not None:
        exception = clean_text(body, "exceptionReviewerId", 32) or None
    if routing not in ROUTING:
        raise WorkflowError("Choose an available routing policy.")
    if submitter not in USERS or primary not in USERS:
        raise WorkflowError("Choose a valid submitter and primary reviewer.")
    if submitter == primary:
        raise WorkflowError("The submitter and primary reviewer must be different people.")
    if routing == "none":
        exception = None
    elif exception not in USERS or exception in {submitter, primary}:
        raise WorkflowError("Choose a second approver who is distinct from the other assignments.")
    return name, description, instructions, submitter, primary, exception, routing


def evidence_fields(body):
    filename = clean_text(body, "filename", 140, required=True)
    if filename in {".", ".."} or any(
        character in "/\\" or not character.isprintable() for character in filename
    ):
        raise WorkflowError("Use a regular filename without path separators.")
    mime_type = MEDIA_TYPES.get(PurePath(filename).suffix.lower())
    if not mime_type:
        raise WorkflowError("Choose a PDF, PNG, JPEG, TXT, LOG, or CSV file.", 415)
    encoded = body.get("data")
    if not isinstance(encoded, str) or not encoded:
        raise WorkflowError("No file content was supplied.")
    if len(encoded) > ((MAX_UPLOAD_BYTES + 2) // 3) * 4:
        raise WorkflowError("Evidence files must be 5 MiB or smaller.", 413)
    try:
        payload = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise WorkflowError("Invalid file content.") from None
    if len(payload) > MAX_UPLOAD_BYTES:
        raise WorkflowError("Evidence files must be 5 MiB or smaller.", 413)
    if not payload:
        raise WorkflowError("The evidence file is empty.")
    signature = SIGNATURES.get(mime_type)
    if signature and not payload.startswith(signature):
        raise WorkflowError("The file does not match its extension.", 415)
    if not signature:
        try:
            payload.decode("utf-8")
        except UnicodeDecodeError:
            raise WorkflowError("Text evidence must use UTF-8 encoding.", 415) from None
        if b"\x00" in payload:
            raise WorkflowError("Text evidence cannot contain binary content.", 415)
    return filename, mime_type, payload, clean_text(body, "note", 2000)


def check_view(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "instructions": row["instructions"],
        "ownerId": row["owner_id"],
        "submitterId": row["submitter_id"],
        "primaryReviewerId": row["primary_reviewer_id"],
        "exceptionReviewerId": row["exception_reviewer_id"],
        "routing": row["routing"],
        "createdAt": row["created_at"],
    }


def event(db, request_id, kind, actor_id, message, created_at):
    db.execute(
        "INSERT INTO events (request_id, kind, actor_id, message, created_at) VALUES (?, ?, ?, ?, ?)",
        (request_id, kind, actor_id, message, created_at),
    )


def event_display_message(item, request):
    # Refresh app-generated assignee names while preserving reviewer notes.
    message = item["message"]
    kind = item["kind"]
    if kind == "issued":
        return f"Issued evidence request to {USERS[request['submitter_id']]['name']}."
    if kind in {"submitted", "resubmitted"}:
        reviewer = USERS[request["primary_reviewer_id"]]["name"]
        return re.sub(
            r"^((?:Submitted|Resubmitted) evidence v\d+\. Primary review assigned to ).+\.$",
            lambda match: f"{match[1]}{reviewer}.", message,
        )
    if kind in {"flag", "changes_requested"}:
        submitter = USERS[request["submitter_id"]]["name"]
        message = re.sub(
            r"^((?:Returned|Flagged) evidence v\d+\. Correction assigned to ).+?(, due )",
            lambda match: f"{match[1]}{submitter}{match[2]}", message,
        )
    if kind in {"flag", "routed"} and request["exception_reviewer_id"]:
        reviewer = USERS[request["exception_reviewer_id"]]["name"]
        message = re.sub(
            r"^(Routed evidence v\d+ to ).+?( because )",
            lambda match: f"{match[1]}{reviewer}{match[2]}", message,
        )
    return message


def issue_request(db, check, request_id, subject, due_date, impact, created_at):
    db.execute(
        """
        INSERT INTO requests (
            id, check_id, name, description, instructions, owner_id, submitter_id, primary_reviewer_id,
            exception_reviewer_id, routing, subject, impact, due_date, state, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'awaiting_submission', ?, ?)
        """,
        (
            request_id, check["id"], check["name"], check["description"], check["instructions"],
            check["owner_id"], check["submitter_id"], check["primary_reviewer_id"],
            check["exception_reviewer_id"], check["routing"], subject, impact, due_date,
            created_at, created_at,
        ),
    )
    name = USERS[check["submitter_id"]]["name"]
    event(db, request_id, "issued", check["owner_id"], f"Issued evidence request to {name}.", created_at)


def get_request(db, request_id):
    row = db.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
    if not row:
        raise WorkflowError("Evidence request not found.", 404)
    return row


def active_step(db, request_id):
    return db.execute(
        "SELECT * FROM review_steps WHERE request_id = ? AND action IS NULL", (request_id,)
    ).fetchone()


def may_read(db, request, actor):
    if actor in (request["owner_id"], request["submitter_id"], request["primary_reviewer_id"]):
        return True
    if actor == request["exception_reviewer_id"]:
        return db.execute(
            "SELECT 1 FROM review_steps WHERE request_id = ? AND reviewer_id = ? LIMIT 1",
            (request["id"], actor),
        ).fetchone() is not None
    return False


def open_step(db, request_id, evidence_id, stage, reviewer_id):
    db.execute(
        """
        INSERT INTO review_steps (id, request_id, evidence_id, stage, reviewer_id)
        VALUES (?, ?, ?, ?, ?)
        """,
        (new_id(), request_id, evidence_id, stage, reviewer_id),
    )


def add_evidence(db, request, uploader, filename, mime_type, payload, note, created_at):
    request_id = request["id"]
    version = db.execute(
        "SELECT COALESCE(MAX(version), 0) + 1 FROM evidence WHERE request_id = ?", (request_id,)
    ).fetchone()[0]
    evidence_id = new_id()
    db.execute(
        """
        INSERT INTO evidence (
            id, request_id, version, uploader_id, filename, mime_type, size, payload, note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            evidence_id, request_id, version, uploader, filename, mime_type, len(payload),
            payload, note, created_at,
        ),
    )
    reviewer = request["primary_reviewer_id"]
    open_step(db, request_id, evidence_id, "primary", reviewer)
    db.execute(
        """
        UPDATE requests SET state = 'primary_review', correction_due_date = NULL, updated_at = ?
        WHERE id = ?
        """,
        (created_at, request_id),
    )
    action = "Submitted" if version == 1 else "Resubmitted"
    message = f"{action} evidence v{version}. Primary review assigned to {USERS[reviewer]['name']}."
    event(db, request_id, "submitted" if version == 1 else "resubmitted", uploader, message, created_at)


def exception_reason(request, step, action):
    if step["stage"] != "primary" or not request["exception_reviewer_id"]:
        return None
    if action == "flag":
        return "the primary reviewer flagged the evidence"
    if request["at_risk"]:
        return "the earlier exception still needs sign-off"
    if request["routing"] == "always":
        return "this check requires a second approval"
    if request["routing"] == "high_impact" and request["impact"] == "high":
        return "this request was marked high impact"
    return None


def apply_decision(db, request, step, actor, action, note, correction_due, decided_at):
    request_id = request["id"]
    evidence_id = step["evidence_id"]
    version = db.execute("SELECT version FROM evidence WHERE id = ?", (evidence_id,)).fetchone()[0]
    db.execute(
        """
        UPDATE review_steps SET action = ?, note = ?, correction_due_date = ?, decided_at = ?
        WHERE id = ?
        """,
        (action, note, correction_due, decided_at, step["id"]),
    )
    at_risk = bool(request["at_risk"]) or action == "flag"
    reason = exception_reason(request, step, action)
    if correction_due:
        state = "changes_requested"
        kind = action if action == "flag" else "changes_requested"
        verb = "Flagged" if action == "flag" else "Returned"
        submitter = USERS[request["submitter_id"]]["name"]
        message = f"{verb} evidence v{version}. Correction assigned to {submitter}, due {correction_due}. {note}"
    elif reason:
        state = "exception_review"
        kind = action if action == "flag" else "routed"
        reviewer = request["exception_reviewer_id"]
        open_step(db, request_id, evidence_id, "exception", reviewer)
        message = f"Routed evidence v{version} to {USERS[reviewer]['name']} because {reason}."
        if note:
            message = f"{message} {note}"
    else:
        state = "approved"
        kind = "approved"
        message = f"Approved evidence v{version} and closed the request."
        if at_risk:
            message = f"{message} Resolved the open risk."
        if note:
            message = f"{message} {note}"
        at_risk = False
    db.execute(
        "UPDATE requests SET state = ?, at_risk = ?, correction_due_date = ?, updated_at = ? WHERE id = ?",
        (state, at_risk, correction_due, decided_at, request_id),
    )
    event(db, request_id, kind, actor, message, decided_at)


def request_view(db, request, actor, today):
    request_id = request["id"]
    versions = db.execute(
        """
        SELECT id, version, filename, mime_type, size, note, created_at FROM evidence
        WHERE request_id = ? ORDER BY version DESC
        """,
        (request_id,),
    ).fetchall()
    events = db.execute(
        "SELECT id, kind, actor_id, message, created_at FROM events WHERE request_id = ? ORDER BY id",
        (request_id,),
    ).fetchall()
    step = active_step(db, request_id)
    state = request["state"]
    submitter = request["submitter_id"]
    next_actor = None
    next_action = "Complete"
    allowed_actions = []
    is_overdue = False
    if state in SUBMISSION_STATES:
        is_correction = state == "changes_requested"
        deadline = request["correction_due_date"] if is_correction else request["due_date"]
        is_overdue = deadline < today
        next_actor = submitter
        next_action = "Submit corrected evidence" if is_correction else "Submit evidence"
        if actor == submitter:
            allowed_actions = ["submit"]
    elif step is not None:
        next_actor = step["reviewer_id"]
        next_action = "Review exception" if step["stage"] == "exception" else "Review evidence"
        if actor == next_actor:
            allowed_actions = ["approve", "flag", "request_changes"]
    return {
        **check_view(request),
        "checkId": request["check_id"],
        "subject": request["subject"],
        "impact": request["impact"],
        "dueDate": request["due_date"],
        "correctionDueDate": request["correction_due_date"],
        "state": state,
        "atRisk": bool(request["at_risk"]),
        "overdue": is_overdue,
        "updatedAt": request["updated_at"],
        "activeReviewerId": step["reviewer_id"] if step else None,
        "activeEvidenceId": versions[0]["id"] if versions else None,
        "currentStepId": step["id"] if step else None,
        "nextActorId": next_actor,
        "nextAction": next_action,
        "evidence": [
            {
                "id": item["id"], "version": item["version"], "filename": item["filename"],
                "mimeType": item["mime_type"], "size": item["size"], "note": item["note"],
                "createdAt": item["created_at"],
                "url": f"/api/requests/{request_id}/evidence/{item['id']}",
            }
            for item in versions
        ],
        "history": [
            {
                "id": str(item["id"]), "kind": item["kind"], "actorId": item["actor_id"],
                "message": event_display_message(item, request), "createdAt": item["created_at"],
            }
            for item in events
        ],
        "allowedActions": allowed_actions,
    }


class EvidenceDesk:
    def __init__(self, db_path):
        self.db_path = db_path

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.db_path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self, seed_workspace):
        with self.connect(write=True) as db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            seeded = db.execute("SELECT 1 FROM metadata WHERE key = 'seeded'").fetchone()
            if not seeded:
                seed_workspace(db)
                db.execute("INSERT INTO metadata (key, value) VALUES ('seeded', '1')")

    def workspace(self, actor):
        with self.connect() as db:
            checks = []
            if USERS[actor]["canManageChecks"]:
                checks = db.execute(
                    "SELECT * FROM checks WHERE owner_id = ? ORDER BY created_at DESC, name", (actor,)
                ).fetchall()
            requests = db.execute(
                """
                SELECT * FROM requests
                WHERE owner_id = ? OR submitter_id = ? OR primary_reviewer_id = ? OR exception_reviewer_id = ?
                ORDER BY updated_at DESC, subject
                """,
                (actor, actor, actor, actor),
            )
            today = date.today().isoformat()
            return {
                "actor": USERS[actor],
                "users": list(USERS.values()),
                "checks": [check_view(check) for check in checks],
                "requests": [
                    request_view(db, row, actor, today) for row in requests if may_read(db, row, actor)
                ],
            }

    def save_check(self, actor, body, check_id=None):
        self.require_check_owner(actor)
        fields = check_fields(body)
        with self.connect(write=True) as db:
            if check_id is None:
                check_id = new_id()
                db.execute(
                    """
                    INSERT INTO checks (
                        name, description, instructions, submitter_id, primary_reviewer_id,
                        exception_reviewer_id, routing, id, owner_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*fields, check_id, actor, now()),
                )
            else:
                self.owned_check(db, actor, check_id)
                db.execute(
                    """
                    UPDATE checks SET name = ?, description = ?, instructions = ?, submitter_id = ?,
                        primary_reviewer_id = ?, exception_reviewer_id = ?, routing = ? WHERE id = ?
                    """,
                    (*fields, check_id),
                )
        return {"id": check_id}

    @staticmethod
    def require_check_owner(actor):
        if not USERS[actor]["canManageChecks"]:
            raise WorkflowError("Only check owners can manage checks.", 403)

    @staticmethod
    def owned_check(db, actor, check_id):
        check = db.execute(
            "SELECT * FROM checks WHERE id = ? AND owner_id = ?", (check_id, actor)
        ).fetchone()
        if not check:
            raise WorkflowError("Check not found for this owner.", 404)
        return check

    def create_request(self, actor, check_id, body):
        self.require_check_owner(actor)
        subject = clean_text(body, "subject", 160, required=True)
        due_date = clean_date(body, "dueDate")
        impact = clean_text(body, "impact", 16, required=True)
        if impact not in {"high", "standard"}:
            raise WorkflowError("Choose standard or high impact.")
        request_id = new_id()
        with self.connect(write=True) as db:
            check = self.owned_check(db, actor, check_id)
            issue_request(db, check, request_id, subject, due_date, impact, now())
        return {"id": request_id}

    def submit(self, actor, request_id, body):
        with self.connect(write=True) as db:
            request = get_request(db, request_id)
            if request["submitter_id"] != actor:
                raise WorkflowError("Only the assigned submitter can provide evidence.", 403)
            if request["state"] not in SUBMISSION_STATES:
                raise WorkflowError("This request is no longer awaiting evidence.", 409)
            fields = evidence_fields(body)
            add_evidence(db, request, actor, *fields, now())
        return {"id": request_id}

    def artifact(self, actor, request_id, evidence_id):
        with self.connect() as db:
            request = get_request(db, request_id)
            if not may_read(db, request, actor):
                raise WorkflowError("Evidence not found.", 404)
            item = db.execute(
                "SELECT filename, mime_type, payload FROM evidence WHERE id = ? AND request_id = ?",
                (evidence_id, request_id),
            ).fetchone()
            if not item:
                raise WorkflowError("Evidence not found.", 404)
            return item["filename"], item["mime_type"], item["payload"]

    def decide(self, actor, request_id, body):
        action = clean_text(body, "action", 32, required=True)
        if action not in {"approve", "flag", "request_changes"}:
            raise WorkflowError("Choose a supported review action.")
        note = clean_text(body, "note", 2000, required=action != "approve")
        step_id = clean_text(body, "stepId", 64, required=True)
        evidence_id = clean_text(body, "evidenceId", 64, required=True)
        with self.connect(write=True) as db:
            request = get_request(db, request_id)
            if actor not in {request["primary_reviewer_id"], request["exception_reviewer_id"]}:
                raise WorkflowError("Only an assigned reviewer can decide.", 403)
            step = active_step(db, request_id)
            if (
                request["state"] not in REVIEW_STATES
                or step is None
                or step["id"] != step_id
                or step["evidence_id"] != evidence_id
            ):
                raise WorkflowError("This review has moved on. Reload to see its current state.", 409)
            if step["reviewer_id"] != actor:
                raise WorkflowError("This step is assigned to another reviewer.", 403)
            correction_due = None
            if action == "request_changes" or (action == "flag" and not exception_reason(request, step, action)):
                correction_due = clean_date(body, "dueDate", future=True)
            apply_decision(db, request, step, actor, action, note, correction_due, now())
        return {"id": request_id}
