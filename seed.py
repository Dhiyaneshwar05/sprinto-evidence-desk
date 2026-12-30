"""Synthetic examples that are safe to share with prototype reviewers."""
from datetime import date, datetime, timedelta, timezone

from workflow import active_step, add_evidence, apply_decision, get_request, issue_request

VENDOR_CHECK = (
    "vendor-renewal",
    "Vendor renewal evidence",
    "Confirm that each vendor has an up-to-date renewal record.",
    "Verify the vendor name, coverage period, and confirmation reference. "
    "For December renewals, the record must cover Dec 1–31, 2026.",
    "dana", "alex", "priya", "sam", "flagged",
)
ACCESS_CHECK = (
    "monthly-access",
    "Monthly access review",
    "Verify that system access matches the team's current roster.",
    "Check that each listed account has an owner and that departing employees have been removed. "
    "A roster export or access log is acceptable evidence.",
    "dana", "priya", "alex", None, "none",
)
WILLOW_NOVEMBER = """WILLOW LABS / VENDOR SERVICE RENEWAL
Record: WL-NOV-2026-12
Coverage: 01 Nov 2026 to 30 Nov 2026
Service: Lab scheduling and inventory support
Renewal owner: Willow Labs vendor operations
Status: Renewal confirmed
Confirmation: WL-71002

Synthetic evidence for the Evidence Desk demo.
"""
HARBOR_DECEMBER = """HARBOR MEDICAL / VENDOR SERVICE RENEWAL
Record: HM-DEC-2026-22
Coverage: 01 Dec 2026 to 31 Dec 2026
Service: Laboratory pickup scheduling
Renewal owner: Harbor Medical vendor operations
Status: Pending confirmation
Confirmation: [pending]

Synthetic evidence for the Evidence Desk demo.
"""
DATA_PLATFORM_ROSTER = """Account,Owner,Access,Status
dp-workbench,Riley Morgan,Editor,Active
dp-metrics,Jamie Iyer,Viewer,Active
dp-ingestion,Ren Lee,Editor,Active
dp-analyst-archive,Casey Patel,Viewer,Removed
"""
SUPPORT_ROSTER = """Account,Owner,Access,Status
support-inbox,Charlie Ray,Editor,Active
support-qa,Taylor Wu,Viewer,Active
support-legacy,Jordan Cruz,Editor,Removed
"""


def seed_workspace(db):
    # Relative dates keep the queue useful whenever a new demo workspace is started.
    today = date.today()
    clock = datetime.now(timezone.utc)

    def due(days):
        return (today + timedelta(days=days)).isoformat()

    def at(hours):
        return (clock + timedelta(hours=hours)).isoformat(timespec="milliseconds")

    db.executemany(
        """
        INSERT INTO checks (
            id, name, description, instructions, owner_id, submitter_id,
            primary_reviewer_id, exception_reviewer_id, routing, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [(*VENDOR_CHECK, at(-120)), (*ACCESS_CHECK, at(-96))],
    )
    vendor, access = (
        db.execute("SELECT * FROM checks WHERE id = ?", (name,)).fetchone()
        for name in ("vendor-renewal", "monthly-access")
    )
    for check, request_id, subject, days_due, impact, hours_old in [
        (vendor, "orchid-renewal", "Orchid Health · December renewal", 3, "standard", -12),
        (vendor, "willow-renewal", "Willow Labs · December renewal", 1, "standard", -24),
        (vendor, "harbor-renewal", "Harbor Medical · December renewal", 2, "high", -36),
        (vendor, "northstar-renewal", "Northstar Systems · December renewal", -2, "standard", -96),
        (access, "platform-roster", "Data Platform · Monthly roster", 2, "standard", -14),
        (access, "support-roster", "Support Operations · Monthly roster", -1, "standard", -80),
    ]:
        issue_request(db, check, request_id, subject, due(days_due), impact, at(hours_old))
    for request_id, uploader, filename, content, note, hours_old in [
        (
            "willow-renewal", "alex", "willow-renewal-record.txt", WILLOW_NOVEMBER,
            "This is the latest renewal confirmation I received from the vendor.", -9,
        ),
        (
            "harbor-renewal", "alex", "harbor-renewal-record.txt", HARBOR_DECEMBER,
            "Uploaded the preliminary renewal record while the reference is pending.", -30,
        ),
        (
            "platform-roster", "priya", "data-platform-roster.csv", DATA_PLATFORM_ROSTER,
            "All active accounts have an owner. The departing contractor's access was removed.", -4,
        ),
        (
            "support-roster", "priya", "support-operations-roster.csv", SUPPORT_ROSTER,
            "The export includes current team members and the deactivated legacy account.", -72,
        ),
    ]:
        mime_type = "text/csv" if filename.endswith(".csv") else "text/plain"
        add_evidence(
            db, get_request(db, request_id), uploader, filename, mime_type,
            content.encode("utf-8"), note, at(hours_old),
        )
    apply_decision(
        db, get_request(db, "harbor-renewal"), active_step(db, "harbor-renewal"), "priya",
        "flag", "The renewal is still pending and the confirmation reference is missing.", None, at(-18),
    )
    apply_decision(
        db, get_request(db, "support-roster"), active_step(db, "support-roster"), "alex",
        "approve", "Confirmed removal of the legacy account.", None, at(-60),
    )
