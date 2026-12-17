"""Private exercise reports and one attributable decision per report."""
import json
from uuid import UUID, uuid4

REPORTS_SQL = """
CREATE TABLE manual_reports (
    report_id TEXT PRIMARY KEY,
    area_id TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    operator TEXT NOT NULL,
    description TEXT NOT NULL,
    reported_location TEXT
)
"""

REVIEWS_SQL = """
CREATE TABLE reviews (
    review_id TEXT PRIMARY KEY,
    report_id TEXT UNIQUE REFERENCES manual_reports(report_id),
    radio_event_id TEXT UNIQUE REFERENCES inbox(event_id),
    decision TEXT NOT NULL CHECK (decision IN ('verified', 'rejected')),
    reviewer TEXT NOT NULL,
    reviewed_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    evidence_ids TEXT NOT NULL,
    CHECK ((report_id IS NULL) <> (radio_event_id IS NULL))
)
"""


class FormError(ValueError):
    """A validation message safe to show in the dashboard."""


def required_text(value, label, maximum):
    value = value.strip()
    if not value or len(value) > maximum or "\x00" in value:
        raise FormError(f"{label} must contain 1–{maximum} characters.")
    return value


def submit_report(db, area, operator, submitted_at, description, location):
    description = required_text(description, "Report", 2000)
    location = required_text(location, "Reported location", 250) if location.strip() else None
    db.execute(
        "INSERT INTO manual_reports VALUES (?, ?, ?, ?, ?, ?)",
        (str(uuid4()), area, submitted_at, operator, description, location),
    )


def review_report(db, area, reviewer, reviewed_at, kind, target, decision, reason, evidence):
    if decision not in ("verified", "rejected"):
        raise FormError("Choose verified or rejected.")
    reason = required_text(reason, "Review reason", 1000)
    try:
        target = str(UUID(target))
        evidence_ids = list(dict.fromkeys(str(UUID(item)) for item in evidence.split()))
    except ValueError:
        raise FormError("Use complete event UUIDs for evidence.") from None
    if not 1 <= len(evidence_ids) <= 10:
        raise FormError("Supply 1–10 evidence event UUIDs.")
    if kind == "manual":
        exists = db.execute(
            "SELECT 1 FROM manual_reports WHERE report_id = ? AND area_id = ?", (target, area)
        ).fetchone()
        report_id, radio_id = target, None
    elif kind == "radio":
        exists = db.execute(
            "SELECT 1 FROM inbox WHERE event_id = ? AND area_id = ? AND event_type = 'radio.transmission'",
            (target, area),
        ).fetchone()
        report_id, radio_id = None, target
    else:
        raise FormError("Choose a report from the review queue.")
    if exists is None:
        raise FormError("Report is unavailable in this exercise area.")
    for event_id in evidence_ids:
        if event_id == radio_id or db.execute(
            "SELECT 1 FROM inbox WHERE event_id = ? AND area_id = ?", (event_id, area)
        ).fetchone() is None:
            raise FormError("Each evidence UUID must identify a separate event in this exercise area.")
    result = db.execute(
        "INSERT INTO reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
        (str(uuid4()), report_id, radio_id, decision, reviewer, reviewed_at, reason,
         json.dumps(evidence_ids)),
    )
    if result.rowcount == 0:
        raise FormError("This report already has a recorded decision.")


def review_queue(db, area, limit, offset):
    return db.execute(
        """WITH targets AS (
               SELECT report_id AS id, 'manual' AS kind, submitted_at AS observed,
                      operator AS reporter, description, reported_location, NULL AS raw
               FROM manual_reports WHERE area_id = ?
               UNION ALL
               SELECT event_id, 'radio', occurred_at, NULL, NULL, NULL, raw
               FROM inbox WHERE area_id = ? AND event_type = 'radio.transmission'
           )
           SELECT targets.*, reviews.decision, reviews.reviewer, reviews.reviewed_at,
                  reviews.reason, reviews.evidence_ids
           FROM targets LEFT JOIN reviews ON
               (kind = 'manual' AND report_id = id) OR (kind = 'radio' AND radio_event_id = id)
           ORDER BY decision IS NOT NULL, observed DESC, id LIMIT ? OFFSET ?""",
        (area, area, limit, offset),
    )
