"""Loopback browser dashboard for one private exercise and one local operator."""
import json
import secrets
import sqlite3
from datetime import datetime, timezone
from html import escape
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from .inbox import database, source_health, timeline, timestamp
from .reports import FormError, required_text, review_queue, review_report, submit_report

MAX_FORM_BYTES = 32 * 1024
PAGE_SIZE = 25

STYLE = """
:root { color-scheme: light dark; font: 1rem/1.55 system-ui, sans-serif }
body { max-width: 68rem; margin: 2rem auto; padding: 0 1rem }
header { border-bottom: thin solid; padding-bottom: 1rem }
section { margin: 2rem 0 }
article { padding: 1rem; margin: 1rem 0; border: thin solid GrayText; border-radius: .4rem }
h1, h2, h3, p { margin: .35rem 0 .75rem }
label { display: block; margin: .75rem 0 }
input, textarea, select, button { font: inherit }
textarea, input { display: block; width: min(100%, 42rem); box-sizing: border-box }
button { padding: .35rem .75rem; cursor: pointer }
pre, .report { white-space: pre-wrap; overflow-wrap: anywhere }
code { overflow-wrap: anywhere }
nav a { margin-right: 1rem }
dt { font-weight: 600 }
dd { margin: 0 0 .5rem }
"""


def page(title, content):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} · ARESemcommBot Exercise</title><style>{STYLE}</style></head>
<body><header><strong>ARESemcommBot · EXERCISE</strong></header>
<main><h1>{escape(title)}</h1>{content}</main></body></html>"""


def event_link(event_id):
    value = escape(event_id)
    return f'<a href="/event/{value}"><code>{value}</code></a>'


def health_view(health):
    rows = []
    for source in health["sources"]:
        label = source["bot"]
        if source["instance_id"]:
            label += f" / {source['instance_id']}"
        components = []
        for component in source["components"]:
            components.append(f"<li>{escape(component['component'])} reported "
                              f"<strong>{escape(component['state'])}</strong> at "
                              f"{escape(component['reported_at'])} ({component['freshness']})</li>")
        detail = f"<ul>{''.join(components)}</ul>" if components else ""
        last = escape(source["last_event_at"] or "No exercise event received")
        rows.append(f"<li>{escape(label)} · <strong>{source['freshness']}</strong> · {last}{detail}</li>")
    return f"""<section id="health"><h2>Source health</h2>
<p>As of {escape(health['as_of'])}. Stale after {health['stale_after_seconds']} seconds.
Source freshness describes the exercise feed.</p><ul>{''.join(rows)}</ul></section>"""


def timeline_view(events):
    rows = []
    for item in events:
        event = item["event"]
        pending = ", ".join(item["pending_references"])
        pending_note = f"<br>Pending references <code>{escape(pending)}</code>" if pending else ""
        rows.append(f"""<li><strong>{escape(event['event_type'])}</strong> ·
{escape(item['occurred_local'])} · {escape(event['source']['bot'])} ·
{escape(event['verification'])} · location basis {escape(event['area']['location_basis'])}
<br>{event_link(event['event_id'])}{pending_note}</li>""")
    content = f"<ol>{''.join(rows)}</ol>" if rows else "<p>No events in this exercise area.</p>"
    return f'<section id="timeline"><h2>Latest events</h2>{content}</section>'


def report_form(csrf):
    return f"""<section id="report"><h2>Manual report</h2>
<form action="/report" method="post">
<input type="hidden" name="csrf" value="{csrf}">
<label>Report<textarea name="description" rows="4" maxlength="2000" required></textarea></label>
<label>Reported location (optional)<input name="location" maxlength="250"></label>
<button type="submit">Add to review queue</button>
</form></section>"""


def review_card(row, csrf):
    location = escape(row["reported_location"] or "Unknown")
    if row["kind"] == "manual":
        header = f"Manual report · {escape(row['reporter'])}"
        description = escape(row["description"])
        reference = f"<code>{row['id']}</code>"
    else:
        event = json.loads(row["raw"])
        header = f"Radio report · {escape(event['source']['instance_id'])}"
        text = event["payload"].get("raw_text") or "No radio text supplied."
        description = escape(text[:2000] + ("…" if len(text) > 2000 else ""))
        reference = event_link(row["id"])
    if row["decision"]:
        links = ", ".join(map(event_link, json.loads(row["evidence_ids"])))
        review = f"""<dl><dt>Decision</dt><dd>{row['decision'].capitalize()} by
{escape(row['reviewer'])} at {escape(row['reviewed_at'])}</dd>
<dt>Reason</dt><dd class="report">{escape(row['reason'])}</dd>
<dt>Evidence</dt><dd>{links}</dd></dl>"""
    else:
        review = f"""<details><summary>Review pending</summary>
<form action="/review" method="post">
<input type="hidden" name="csrf" value="{csrf}">
<input type="hidden" name="kind" value="{row['kind']}">
<input type="hidden" name="target" value="{row['id']}">
<label>Decision <select name="decision" required>
<option value="">Choose a decision</option><option value="verified">Verified</option>
<option value="rejected">Rejected</option></select></label>
<label>Reason<textarea name="reason" rows="2" maxlength="1000" required></textarea></label>
<label>Evidence event UUIDs (separated by spaces or line breaks)
<textarea name="evidence" rows="2" maxlength="400" required></textarea></label>
<button type="submit">Record decision</button></form></details>"""
    return f"""<article><h3>{header}</h3>
<p>{escape(row['observed'])} · {reference}</p>
<p class="report">{description}</p><p>Reported location · {location}</p>{review}</article>"""


class ExerciseServer(ThreadingHTTPServer):
    def __init__(self, args, zone, area, operator):
        self.db = args.db
        self.area = area
        self.zone = zone
        self.operator = operator
        self.stale_after = args.stale_after
        self.access_code = secrets.token_urlsafe(24)
        self.session = secrets.token_urlsafe(32)
        self.csrf = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", args.port), ExerciseHandler)
        self.authority = f"127.0.0.1:{self.server_port}"


class ExerciseHandler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, format, *args):
        # Request targets can contain exercise data pasted into the address bar.
        pass

    def send_page(self, status, title, body):
        payload = page(title, body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; "
                         "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        super().end_headers()

    def redirect(self, target, *, login=False):
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", target)
        if login:
            self.send_header("Set-Cookie", f"exercise_session={self.server.session}; "
                             "Path=/; HttpOnly; SameSite=Strict")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def valid_host(self):
        if self.headers.get_all("Host") == [self.server.authority]:
            return True
        self.send_page(HTTPStatus.BAD_REQUEST, "Invalid host", "<p>Use the URL printed in the terminal.</p>")
        return False

    def signed_in(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            return False
        session = cookies.get("exercise_session")
        return session is not None and secrets.compare_digest(
            session.value.encode(), self.server.session.encode()
        )

    def login_page(self, status=HTTPStatus.OK, message=""):
        self.send_page(status, "Open exercise dashboard", f"""<p>{escape(message)}</p>
<form action="/login" method="post">
<label>Access code from the terminal<input type="password" name="code" required
autocomplete="off" maxlength="100"></label><button type="submit">Open dashboard</button>
</form>""")

    def do_GET(self):
        if not self.valid_host():
            return
        if not self.signed_in():
            self.login_page()
            return
        try:
            location = urlsplit(self.path)
            if location.path == "/":
                params = parse_qs(location.query, max_num_fields=2)
                offset = int(params.get("page", ["0"])[0]) * PAGE_SIZE
                if not 0 <= offset <= 2_147_483_647:
                    raise ValueError("Invalid page.")
                self.dashboard(offset)
            elif location.path.startswith("/event/"):
                self.event_detail(str(UUID(location.path.removeprefix("/event/"))))
            else:
                self.send_page(HTTPStatus.NOT_FOUND, "Page unavailable", '<a href="/">Dashboard</a>')
        except ValueError:
            self.send_page(HTTPStatus.BAD_REQUEST, "Invalid request", '<a href="/">Dashboard</a>')
        except (OSError, sqlite3.Error):
            self.storage_error()

    def dashboard(self, offset):
        server = self.server
        with database(server.db) as db:
            events = list(timeline(db, server.area, 50, server.zone))
            health = source_health(db, server.area, datetime.now(timezone.utc), server.stale_after)
            rows = list(review_queue(db, server.area, PAGE_SIZE + 1, offset))
        cards = "".join(review_card(row, server.csrf) for row in rows[:PAGE_SIZE])
        current = offset // PAGE_SIZE
        previous = f'<a href="/?page={current - 1}#review">Previous reports</a>' if current else ""
        following = (f'<a href="/?page={current + 1}#review">More reports</a>'
                     if len(rows) > PAGE_SIZE else "")
        self.send_page(HTTPStatus.OK, "Exercise dashboard", f"""
<p>Area <strong>{escape(server.area)}</strong> · Operator <strong>{escape(server.operator)}</strong>
· Timeline zone {escape(server.zone.key)}</p>
<nav><a href="#report">Manual report</a><a href="#review">Review queue</a>
<a href="#timeline">Latest events</a><a href="#health">Source health</a></nav>
{health_view(health)}{report_form(server.csrf)}
<section id="review"><h2>Review queue</h2>
<p>Use event UUIDs from the timeline as evidence. Location is recorded only when supplied with a
manual report. A review decision applies to the report.</p>
{cards or '<p>No reports on this page.</p>'}<nav>{previous}{following}</nav></section>
{timeline_view(events)}""")

    def event_detail(self, event_id):
        with database(self.server.db) as db:
            row = db.execute("SELECT raw FROM inbox WHERE event_id = ? AND area_id = ?",
                             (event_id, self.server.area)).fetchone()
        back = '<p><a href="/">Dashboard</a></p>'
        if row is None:
            self.send_page(HTTPStatus.NOT_FOUND, "Event unavailable", back)
            return
        event = escape(json.dumps(json.loads(row["raw"]), ensure_ascii=False, indent=2))
        self.send_page(HTTPStatus.OK, "Original event", f"{back}<pre>{event}</pre>")

    def form(self):
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            raise ValueError("Expected a URL-encoded form.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= MAX_FORM_BYTES:
            raise ValueError("Form size is invalid.")
        body = self.rfile.read(length).decode("utf-8")
        fields = parse_qs(body, keep_blank_values=True, errors="strict", max_num_fields=8)
        if any(len(values) != 1 for values in fields.values()):
            raise ValueError("Each form field must appear once.")
        return {name: values[0] for name, values in fields.items()}

    def do_POST(self):
        if not self.valid_host():
            return
        server = self.server
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{server.authority}":
            self.send_page(HTTPStatus.FORBIDDEN, "Request blocked", '<a href="/">Dashboard</a>')
            return
        try:
            fields = self.form()
            if self.path == "/login":
                if secrets.compare_digest(fields.get("code", "").encode(), server.access_code.encode()):
                    self.redirect("/", login=True)
                else:
                    self.login_page(HTTPStatus.FORBIDDEN, "Access code is incorrect.")
                return
            if not self.signed_in() or not secrets.compare_digest(
                fields.get("csrf", "").encode(), server.csrf.encode()
            ):
                self.send_page(HTTPStatus.FORBIDDEN, "Request blocked", '<a href="/">Dashboard</a>')
                return
            if self.path not in ("/report", "/review"):
                self.send_page(HTTPStatus.NOT_FOUND, "Page unavailable", '<a href="/">Dashboard</a>')
                return
            with database(server.db, write=True) as db:
                now = timestamp(datetime.now(timezone.utc))
                if self.path == "/report":
                    submit_report(db, server.area, server.operator, now,
                                  fields.get("description", ""), fields.get("location", ""))
                else:
                    review_report(db, server.area, server.operator, now, fields.get("kind", ""),
                                  fields.get("target", ""), fields.get("decision", ""),
                                  fields.get("reason", ""), fields.get("evidence", ""))
            self.redirect("/#review")
        except ValueError as error:
            # Generic built-in parsing errors can contain unsanitized request fields.
            message = str(error) if isinstance(error, FormError) else "Check the form fields and try again."
            self.send_page(HTTPStatus.BAD_REQUEST, "Form could not be saved",
                           f'<p>{escape(message)}</p><a href="/">Dashboard</a>')
        except (OSError, sqlite3.Error):
            self.storage_error()

    def storage_error(self):
        self.send_page(HTTPStatus.SERVICE_UNAVAILABLE, "Exercise database unavailable",
                       '<p>Check the database path, access permissions and disk space.</p>')


def serve(args, zone):
    area = required_text(args.area, "Exercise area", 200)
    operator = required_text(args.operator, "Operator", 100)
    with ExerciseServer(args, zone, area, operator) as server:
        with database(args.db, write=True):
            pass
        print(f"Exercise dashboard URL http://{server.authority}/", flush=True)
        print(f"Access code {server.access_code}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
