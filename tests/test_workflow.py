"""Run the prototype's end-to-end API checks with python3 -m unittest discover -s tests -v."""

import base64
from contextlib import ExitStack
from datetime import date, timedelta
from http.cookiejar import CookieJar
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener


PROTOTYPE = Path(__file__).resolve().parents[1]
DAY = timedelta(days=1)


class DemoSession:
    """Independent cookie jar for each reviewer, submitter, or owner in a test."""

    def __init__(self, origin, user_id=None):
        self.origin = origin
        self.opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
        if user_id:
            self.json("/api/session", "POST", {"userId": user_id})

    def raw(self, path, method="GET", body=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        request = Request(self.origin + path, data=data, headers=headers, method=method)
        with self.opener.open(request, timeout=3) as response:
            return response.read()

    def json(self, path, method="GET", body=None):
        data = self.raw(path, method, body)
        return json.loads(data) if data else None

    def workspace(self):
        return self.json("/api/workspace")

    def requests(self):
        return {item["id"]: item for item in self.workspace()["requests"]}

    def evidence(self, request_id, contents, filename="evidence.txt"):
        return self.json(
            f"/api/requests/{request_id}/evidence",
            "POST",
            {
                "filename": filename,
                "mimeType": "text/plain",
                "data": base64.b64encode(contents).decode("ascii"),
                "note": "Synthetic evidence for the acceptance walkthrough.",
            },
        )

    def decide(self, item, action, note="", due_date=None):
        return self.json(
            f"/api/requests/{item['id']}/decisions",
            "POST",
            {
                "action": action,
                "note": note,
                "dueDate": due_date,
                "stepId": item["currentStepId"],
                "evidenceId": item["activeEvidenceId"],
            },
        )


class EvidenceDeskAcceptanceTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        resources = ExitStack()
        cls.addClassCleanup(resources.close)
        data_dir = resources.enter_context(tempfile.TemporaryDirectory())
        log_path = Path(data_dir) / "server.log"
        logs = resources.enter_context(log_path.open("wb"))
        server = subprocess.Popen(
            [sys.executable, "server.py", "--port", "0", "--data-dir", data_dir],
            cwd=PROTOTYPE,
            stdout=logs,
            stderr=subprocess.STDOUT,
        )
        cls.addClassCleanup(cls.stop_server, server)

        deadline = time.monotonic() + 6
        while time.monotonic() < deadline and server.poll() is None:
            match = re.search(r"http://127\.0\.0\.1:[1-9]\d*", log_path.read_text())
            if match:
                cls.origin = match.group()
                try:
                    DemoSession(cls.origin).workspace()
                    return
                except URLError:
                    pass
            time.sleep(0.05)
        raise RuntimeError("Evidence Desk did not start.\n" + log_path.read_text())

    @staticmethod
    def stop_server(server):
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=3)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=3)

    def setUp(self):
        self.owner = DemoSession(self.origin, "dana")
        self.alex = DemoSession(self.origin)
        self.priya = DemoSession(self.origin, "priya")
        self.sam = DemoSession(self.origin, "sam")

    def check_form(self, **overrides):
        return {
            "name": "Vendor renewal documents",
            "description": "Collect the current vendor renewal record.",
            "instructions": "The file must cover the requested renewal period.",
            "submitterId": "alex",
            "primaryReviewerId": "priya",
            "exceptionReviewerId": "sam",
            "routing": "flagged",
            **overrides,
        }

    def create_check(self, **overrides):
        return self.owner.json("/api/checks", "POST", self.check_form(**overrides))["id"]

    def issue(self, check_id, subject, impact="standard", due_date=None):
        return self.owner.json(
            f"/api/checks/{check_id}/requests",
            "POST",
            {
                "subject": subject,
                "impact": impact,
                "dueDate": due_date or (date.today() + 7 * DAY).isoformat(),
            },
        )["id"]

    def assert_client_error(self, operation, *args, codes=None):
        with self.assertRaises(HTTPError) as result:
            operation(*args)
        status = result.exception.code
        with result.exception as error:
            error.read()
        self.assertIn(status, codes or range(400, 500))

    def test_only_check_owner_can_manage_checks(self):
        owner_workspace = self.owner.workspace()
        self.assertTrue(owner_workspace["actor"]["canManageChecks"])
        check_id = self.create_check()
        request_form = {"subject": "New renewal", "dueDate": (date.today() + DAY).isoformat(), "impact": "standard"}
        for session in (self.alex, self.priya, self.sam):
            with self.subTest(actor=session.workspace()["actor"]["id"]):
                workspace = session.workspace()
                self.assertFalse(workspace["actor"]["canManageChecks"])
                self.assertEqual(workspace["checks"], [])
                self.assert_client_error(session.json, "/api/checks", "POST", self.check_form(), codes={403})
                self.assert_client_error(session.json, f"/api/checks/{check_id}", "PUT", self.check_form(), codes={403})
                self.assert_client_error(session.json, f"/api/checks/{check_id}/requests", "POST", request_form, codes={403})

    def test_one_identity_submits_and_reviews_with_scoped_access(self):
        owned_by_alex = self.issue(self.create_check(), "Mint Paper renewal")
        reviewed_by_alex = self.issue(
            self.create_check(submitterId="priya", primaryReviewerId="alex"),
            "Cedar Logistics renewal",
        )
        contents = b"Vendor renewal record: current period\n"
        self.priya.evidence(reviewed_by_alex, contents)

        dashboard = self.alex.workspace()
        items = {item["id"]: item for item in dashboard["requests"]}
        self.assertEqual(dashboard["actor"]["id"], "alex")
        self.assertEqual(items[owned_by_alex]["allowedActions"], ["submit"])
        self.assertIn("approve", items[reviewed_by_alex]["allowedActions"])
        self.assertEqual(items[reviewed_by_alex]["activeReviewerId"], "alex")
        self.assertEqual(self.alex.raw(items[reviewed_by_alex]["evidence"][0]["url"]), contents)

        self.alex.evidence(owned_by_alex, contents)
        pending = self.alex.requests()[owned_by_alex]
        self.assertEqual(pending["state"], "primary_review")
        self.assertNotIn("approve", pending["allowedActions"])
        self.assert_client_error(self.alex.decide, pending, "approve", codes={403, 404})
        self.assertNotIn(owned_by_alex, self.sam.requests())
        self.assert_client_error(self.sam.raw, pending["evidence"][0]["url"], codes={403, 404})

        self.alex.decide(items[reviewed_by_alex], "approve")
        self.assertEqual(self.alex.requests()[reviewed_by_alex]["state"], "approved")
        self.assertNotIn(reviewed_by_alex, self.sam.requests())

    def test_flagged_exception_returns_for_versioned_correction_then_closes(self):
        item_id = self.issue(self.create_check(), "Birchline renewal")
        wrong = b"Vendor renewal record: previous period\n"
        corrected = b"Vendor renewal record: current period\n"
        self.alex.evidence(item_id, wrong, "previous-period.txt")
        initial = self.priya.requests()[item_id]
        self.assertEqual(initial["state"], "primary_review")
        flag_note = "The file covers the previous period."
        self.priya.decide(initial, "flag", flag_note)

        escalation = self.sam.requests()[item_id]
        self.assertEqual(escalation["state"], "exception_review")
        self.assertTrue(escalation["atRisk"])
        self.assertEqual(escalation["nextActorId"], "sam")
        self.assertEqual(self.sam.raw(escalation["evidence"][0]["url"]), wrong)
        self.assert_client_error(self.priya.decide, initial, "flag", flag_note)
        self.assertEqual(self.sam.requests()[item_id]["currentStepId"], escalation["currentStepId"])

        return_note = "Upload the record for this renewal period."
        correction_due = (date.today() + 2 * DAY).isoformat()
        self.sam.decide(escalation, "request_changes", return_note, correction_due)
        follow_up = self.alex.requests()[item_id]
        self.assertEqual(follow_up["state"], "changes_requested")
        self.assertEqual(follow_up["nextActorId"], "alex")
        self.assertEqual(follow_up["correctionDueDate"], correction_due)
        self.assertTrue(follow_up["atRisk"])
        self.assertEqual(follow_up["allowedActions"], ["submit"])

        self.alex.evidence(item_id, corrected, "current-period.txt")
        revised = self.priya.requests()[item_id]
        self.assertEqual(revised["state"], "primary_review")
        self.assertNotEqual(revised["currentStepId"], initial["currentStepId"])
        self.assertNotEqual(revised["activeEvidenceId"], initial["activeEvidenceId"])
        self.assert_client_error(self.priya.decide, initial, "approve")
        self.assertEqual(self.priya.requests()[item_id]["activeEvidenceId"], revised["activeEvidenceId"])

        self.priya.decide(revised, "approve")
        final_review = self.sam.requests()[item_id]
        self.assertEqual(final_review["state"], "exception_review")
        self.assertEqual(final_review["activeEvidenceId"], revised["activeEvidenceId"])
        self.sam.decide(final_review, "approve")

        closed = self.owner.requests()[item_id]
        self.assertEqual(closed["state"], "approved")
        self.assertFalse(closed["atRisk"])
        self.assertEqual(closed["allowedActions"], [])
        versions = {entry["version"]: entry for entry in closed["evidence"]}
        self.assertEqual(set(versions), {1, 2})
        self.assertEqual(self.alex.raw(versions[1]["url"]), wrong)
        self.assertEqual(self.alex.raw(versions[2]["url"]), corrected)
        history = closed["history"]
        self.assert_event(history, "priya", flag_note)
        self.assert_event(history, "sam", return_note)
        self.assert_event(history, "sam", "approv")
        self.assert_client_error(self.sam.decide, final_review, "approve")
        self.assertEqual(self.owner.requests()[item_id]["history"], history)

    def assert_event(self, history, actor, text):
        actor_messages = [event["message"] for event in history if event["actorId"] == actor]
        self.assertTrue(any(text.casefold() in message.casefold() for message in actor_messages), actor_messages)

    def test_template_change_applies_to_new_requests_and_routes_by_impact(self):
        check_id = self.create_check()
        old_request = self.issue(check_id, "Marigold renewal", impact="high")
        new_instructions = "Attach the renewal record and confirm the coverage dates."
        self.owner.json(
            f"/api/checks/{check_id}",
            "PUT",
            self.check_form(routing="high_impact", instructions=new_instructions),
        )
        new_standard_request = self.issue(check_id, "Pinebank renewal")
        new_high_request = self.issue(check_id, "Linden Paper renewal", impact="high")

        routes = (
            (old_request, "flagged", self.check_form()["instructions"], "approved"),
            (new_standard_request, "high_impact", new_instructions, "approved"),
            (new_high_request, "high_impact", new_instructions, "exception_review"),
        )
        for item_id, policy, instructions, expected_state in routes:
            with self.subTest(item=item_id):
                self.alex.evidence(item_id, b"Vendor renewal record: current period\n")
                primary = self.priya.requests()[item_id]
                self.assertEqual(primary["routing"], policy)
                self.assertEqual(primary["instructions"], instructions)
                self.priya.decide(primary, "approve")
                updated = self.owner.requests()[item_id]
                self.assertEqual(updated["state"], expected_state)

        escalated = self.sam.requests()[new_high_request]
        self.assertEqual(escalated["nextActorId"], "sam")
        self.sam.decide(escalated, "approve")
        self.assertEqual(self.owner.requests()[new_high_request]["state"], "approved")

    def test_overdue_request_remains_actionable_after_rejected_upload(self):
        overdue_date = (date.today() - 2 * DAY).isoformat()
        item_id = self.issue(self.create_check(), "Ashgrove renewal", due_date=overdue_date)
        before = self.alex.requests()[item_id]
        self.assertTrue(before["overdue"])
        self.assertEqual(before["nextActorId"], "alex")

        self.assert_client_error(
            self.alex.json,
            f"/api/requests/{item_id}/evidence",
            "POST",
            {"filename": "empty.txt", "mimeType": "text/plain", "data": "", "note": "Empty file"},
        )
        remaining = self.alex.requests()[item_id]
        self.assertEqual(remaining["state"], "awaiting_submission")
        self.assertEqual(remaining["allowedActions"], ["submit"])
        self.assertEqual(remaining["evidence"], [])
        self.assertEqual(remaining["history"], before["history"])

        self.alex.evidence(item_id, b"Vendor renewal record: current period\n")
        self.assertFalse(self.owner.requests()[item_id]["overdue"])


if __name__ == "__main__":
    unittest.main()
