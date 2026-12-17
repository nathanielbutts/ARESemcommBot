"""Validation and persistent exercise inbox."""
import hashlib
import json
import math
import os
import re
import sqlite3
import stat
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from jsonschema import Draft202012Validator, FormatChecker

from .reports import REPORTS_SQL, REVIEWS_SQL

SCHEMA = Path(__file__).resolve().parents[2] / "shared/event.schema.json"
SOURCE_BOTS = ("ARESWxBot", "ARESRadioBot")
DB_VERSION = 2
DB_APPLICATION_ID = 1095910725
MAX_RECORD_BYTES = 1024 * 1024

INBOX_SQL = """
CREATE TABLE inbox (
    event_id TEXT PRIMARY KEY,
    occurred_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    area_id TEXT NOT NULL,
    source_bot TEXT NOT NULL,
    source_instance TEXT NOT NULL,
    event_type TEXT NOT NULL,
    exercise INTEGER NOT NULL CHECK (exercise = 1),
    raw BLOB NOT NULL,
    canonical TEXT NOT NULL,
    imported_at TEXT NOT NULL
)
"""
QUARANTINE_SQL = """
CREATE TABLE quarantine (
    digest TEXT NOT NULL,
    reason TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    PRIMARY KEY (digest, reason)
)
"""


FORMATS = FormatChecker()
UTC_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z")
URI_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:(?:[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=-]|%[0-9A-Fa-f]{2})*")


@FORMATS.checks("date-time", raises=ValueError)
def utc_format(value):
    # Every date-time in the shared contract is UTC with a trailing Z.
    if not isinstance(value, str):
        return True
    if UTC_PATTERN.fullmatch(value) is None:
        return False
    datetime.fromisoformat(value)
    return True


@FORMATS.checks("uri", raises=ValueError)
def uri_format(value):
    if not isinstance(value, str):
        return True
    if URI_PATTERN.fullmatch(value) is None or value.count("#") > 1:
        return False
    parts = urlsplit(value)
    # Brackets are reserved for the IP literal in the authority.
    return all("[" not in part and "]" not in part
               for part in (parts.path, parts.query, parts.fragment))


def utc(value):
    """Convert an ISO timestamp to a stable, sortable UTC representation."""
    return datetime.fromisoformat(value)


def timestamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def canonical_json(event):
    return json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON property")
        obj[key] = value
    return obj


def finite_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite JSON number")
    return number


class EventRejected(ValueError):
    """A safe validation message that contains no fixture content."""


def decode_event(raw, validator):
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                     parse_float=finite_number, parse_constant=finite_number)
    error = next(validator.iter_errors(obj), None)
    if error is not None:
        if isinstance(obj, dict) and obj.get("schema_version") not in (None, "1.0.0"):
            raise EventRejected("unsupported schema version")
        raise EventRejected(f"schema validation failed ({error.validator})")
    if obj["is_exercise"] is not True:
        raise EventRejected("exercise input required")
    payload = obj["payload"]
    kind = obj["event_type"]
    if kind == "weather.alert" and payload["status"] not in ("exercise", "test"):
        raise EventRejected("weather alert status must be exercise or test")
    if utc(obj["recorded_at"]) < utc(obj["occurred_at"]):
        raise EventRejected("recorded_at precedes occurred_at")
    intervals = {
        "weather.alert": ("effective_at", "expires_at"),
        "radio.transmission": ("started_at", "ended_at"),
        "ops.sitrep": ("period_start", "period_end"),
    }
    if kind in intervals:
        start, end = intervals[kind]
        if start in payload and end in payload and utc(payload[end]) < utc(payload[start]):
            raise EventRejected(f"{end} precedes {start}")
    canonical = canonical_json(obj)
    canonical.encode("utf-8")
    return obj, canonical


def require_private(path):
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise OSError(f"{path} must be owned by this user with no group or other access")
    if path.is_symlink():
        raise OSError(f"{path} must be a direct path")


@contextmanager
def database(path, *, write=False):
    """Open only the current exercise database format."""
    if write:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    require_private(path.parent)
    if write and not path.exists():
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
    require_private(path)
    if not stat.S_ISREG(path.stat().st_mode):
        raise OSError("database path must be a regular file")
    mode = "rw" if write else "ro"
    with closing(sqlite3.connect(f"{path.absolute().as_uri()}?mode={mode}", uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        application = db.execute("PRAGMA application_id").fetchone()[0]
        if write and (application, version) == (0, 0):
            if db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                raise ValueError("database already belongs to another application")
            db.execute(INBOX_SQL)
            db.execute(QUARANTINE_SQL)
            db.execute("CREATE INDEX timeline ON inbox (occurred_at, recorded_at, event_id)")
            db.execute(f"PRAGMA application_id = {DB_APPLICATION_ID}")
            application, version = DB_APPLICATION_ID, 1
        if application != DB_APPLICATION_ID or version not in (1, DB_VERSION):
            raise ValueError("unsupported exercise database format")
        if write and version == 1:
            db.execute(REPORTS_SQL)
            db.execute(REVIEWS_SQL)
            db.execute(f"PRAGMA user_version = {DB_VERSION}")
        yield db


def fixture_records(path):
    """Read a JSON object or bounded JSONL records with stable line numbers."""
    with path.open("rb") as handle:
        if path.suffix == ".json":
            raw = handle.read(MAX_RECORD_BYTES + 1)
            if len(raw) <= MAX_RECORD_BYTES:
                yield 1, raw
                return
            digest = hashlib.sha256(raw)
            for chunk in iter(lambda: handle.read(MAX_RECORD_BYTES), b""):
                digest.update(chunk)
            yield 1, digest.hexdigest()
            return
        if path.suffix != ".jsonl":
            raise ValueError(f"{path.name}: expected a .json or .jsonl file")
        for number in count(1):
            raw = handle.readline(MAX_RECORD_BYTES + 1)
            if not raw:
                return
            if len(raw) > MAX_RECORD_BYTES:
                # Streaming discard keeps a long line from being read as multiple events.
                digest = hashlib.sha256(raw)
                while raw and not raw.endswith(b"\n"):
                    raw = handle.readline(MAX_RECORD_BYTES + 1)
                    digest.update(raw)
                yield number, digest.hexdigest()
            elif raw.strip():
                yield number, raw


def reject(db, digest, reason, imported_at):
    db.execute(
        """INSERT INTO quarantine VALUES (?, ?, ?)
           ON CONFLICT(digest, reason) DO NOTHING""",
        (digest, reason, imported_at),
    )


def import_fixtures(db_path, paths, imported_at):
    validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")),
                                    format_checker=FORMATS)
    counts = Counter(inserted=0, duplicates=0, rejected=0)
    issues = []
    for path in paths:
        with database(db_path, write=True) as db:
            for line, raw in fixture_records(path):
                reason = None
                if isinstance(raw, str):
                    digest = raw
                    reason = "record exceeds 1 MiB"
                else:
                    digest = hashlib.sha256(raw).hexdigest()
                    try:
                        event, canonical = decode_event(raw, validator)
                    except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError):
                        reason = "malformed JSON or UTF-8"
                    except EventRejected as error:
                        reason = str(error)
                    except ValueError:
                        reason = "invalid JSON or timestamp"
                if reason is None:
                    event_id = str(UUID(event["event_id"]))
                    existing = db.execute("SELECT canonical FROM inbox WHERE event_id = ?",
                                          (event_id,)).fetchone()
                    if existing is None:
                        db.execute(
                            "INSERT INTO inbox VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                            (event_id, timestamp(utc(event["occurred_at"])),
                             timestamp(utc(event["recorded_at"])), event["area"]["area_id"],
                             event["source"]["bot"], event["source"]["instance_id"],
                             event["event_type"], raw, canonical, imported_at),
                        )
                        counts["inserted"] += 1
                        continue
                    if existing["canonical"] == canonical:
                        counts["duplicates"] += 1
                        continue
                    reason = "event ID conflicts with the stored envelope"
                reject(db, digest, reason, imported_at)
                counts["rejected"] += 1
                issues.append({"fixture": path.name, "line": line, "reason": reason})
    return {"exercise": True, **counts, "issues": issues}


def timeline(db, area, limit, zone):
    records = db.execute(
        """SELECT raw, imported_at FROM inbox WHERE (? IS NULL OR area_id = ?)
           ORDER BY occurred_at DESC, recorded_at DESC, event_id DESC LIMIT ?""",
        (area, area, limit),
    )
    for row in records:
        event = json.loads(row["raw"])
        references = event["payload"].get("evidence_ids", [])
        if "supersedes" in event:
            references = [event["supersedes"], *references]
        pending = [ref for ref in dict.fromkeys(references)
                   if db.execute("SELECT 1 FROM inbox WHERE event_id = ?",
                                 (str(UUID(ref)),)).fetchone() is None]
        yield {"occurred_local": utc(event["occurred_at"]).astimezone(zone).isoformat(),
               "timezone": zone.key, "imported_at": row["imported_at"],
               "pending_references": pending, "event": event}


def freshness(seen, as_of, stale_after):
    if seen is None:
        return {"age_seconds": None, "freshness": "unknown"}
    age = (as_of - utc(seen)).total_seconds()
    return {"age_seconds": age, "freshness": "stale" if age >= stale_after else "fresh"}


def source_health(db, area, as_of, stale_after):
    params = (area, area, timestamp(as_of))
    activity = db.execute(
        """SELECT area_id, source_bot, source_instance, MAX(occurred_at) AS seen
           FROM inbox WHERE (? IS NULL OR area_id = ?) AND occurred_at <= ?
           GROUP BY area_id, source_bot, source_instance""", params
    )
    sources = {(row["area_id"], row["source_bot"], row["source_instance"]): {
        "area_id": row["area_id"], "bot": row["source_bot"],
        "instance_id": row["source_instance"], "last_event_at": row["seen"],
        **freshness(row["seen"], as_of, stale_after), "components": [],
    } for row in activity}
    health_events = db.execute(
        """SELECT raw, area_id, source_bot, source_instance, occurred_at
           FROM inbox WHERE event_type = 'system.health'
             AND (? IS NULL OR area_id = ?) AND occurred_at <= ?
           ORDER BY occurred_at DESC, recorded_at DESC, event_id DESC""", params
    )
    seen = set()
    for row in health_events:
        event = json.loads(row["raw"])
        payload = event["payload"]
        key = (row["area_id"], row["source_bot"], row["source_instance"])
        component = (*key, payload["component"])
        if component in seen:
            continue
        seen.add(component)
        sources[key]["components"].append({
            **payload, "event_id": event["event_id"], "reported_at": event["occurred_at"],
            "verification": event["verification"],
            **freshness(row["occurred_at"], as_of, stale_after),
        })
    for bot in SOURCE_BOTS:
        if not any(source["bot"] == bot for source in sources.values()):
            sources[(area, bot, None)] = {
                "area_id": area, "bot": bot, "instance_id": None,
                "last_event_at": None, **freshness(None, as_of, stale_after), "components": [],
            }
    return {"exercise": True, "as_of": timestamp(as_of), "stale_after_seconds": stale_after,
            "sources": list(sources.values())}
