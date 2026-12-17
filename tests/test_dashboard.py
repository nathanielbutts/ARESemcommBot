"""Exercise the dashboard through its HTTP interface and the CLI entry point."""
import http.client
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "shared/examples"
RADIO_ID = "00000000-0000-0000-0000-000000000002"
WEATHER_ID = "00000000-0000-0000-0000-000000000001"


class DashboardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.db = self.directory / "private" / "inbox.sqlite3"
        self.command = [sys.executable, "-m", "ares_emcommbot", "--db", str(self.db)]
        self.options = {"cwd": ROOT, "env": {**os.environ, "PYTHONPATH": str(ROOT / "src")}}
        self.cookie = None

    def cli(self, *args):
        return subprocess.check_output([*self.command, *map(str, args)], **self.options, text=True)

    def start_dashboard(self):
        process = subprocess.Popen(
            [*self.command, "dashboard", "--port", "0", "--operator", "EXERCISE Operator"],
            **self.options, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(self.stop_dashboard, process)
        url = process.stdout.readline().strip().split()[-1]
        self.port = int(url.rsplit(":", 1)[-1].rstrip("/"))
        self.code = process.stdout.readline().strip().split()[-1]
        return process

    def stop_dashboard(self, process):
        if process.poll() is None:
            process.terminate()
        process.communicate(timeout=5)

    def request(self, method="GET", path="/", fields=None, **headers):
        if self.cookie:
            headers["Cookie"] = self.cookie
        if fields is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path, urlencode(fields) if fields is not None else None, headers)
            response = connection.getresponse()
            return response.status, response.read().decode(), dict(response.getheaders())
        finally:
            connection.close()

    def login(self):
        status, _, headers = self.request("POST", "/login", {"code": self.code})
        self.assertEqual(status, 303)
        self.cookie = headers["Set-Cookie"].split(";", 1)[0]
        status, body, _ = self.request()
        self.assertEqual(status, 200)
        return re.search(r'name="csrf" value="([^"]+)"', body)[1]

    def test_private_reports_and_terminal_audit(self):
        paths = sorted(EXAMPLES.glob("*.json"))
        for expected in (6, 0, 0):
            self.assertEqual(json.loads(self.cli("import", *paths))["inserted"], expected)
        self.start_dashboard()
        status, body, headers = self.request()
        self.assertEqual(status, 200)
        self.assertIn("Access code", body)
        self.assertNotIn("simulated report of water", body)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(self.request(Host="example.test")[0], 400)
        self.assertEqual(self.request("POST", "/report", {"description": "Unauthorized"})[0], 403)

        csrf = self.login()
        self.assertEqual(self.request("POST", "/report", {"description": "No CSRF"})[0], 403)
        self.assertEqual(self.request("POST", "/report", {"csrf": csrf, "description": "Cross origin"},
                                      Origin="http://example.test")[0], 403)
        self.assertEqual(self.request("POST", "/report", {
            "csrf": csrf, "description": "Exercise <script>alert(1)</script>",
        })[0], 303)
        self.assertEqual(self.request("POST", "/report", {
            "csrf": csrf, "description": "Exercise second report", "location": "Test location B",
        })[0], 303)
        _, body, _ = self.request()
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", body)
        self.assertNotIn("<script>", body)
        self.assertIn("Reported location · Unknown", body)
        self.assertIn("Test location B", body)
        self.assertIn("location basis receiver", body)
        self.assertIn("Source health", body)
        self.assertIn("ops.incident", body)

        with sqlite3.connect(self.db) as db:
            first, second = [
                row[0] for row in db.execute("SELECT report_id FROM manual_reports ORDER BY rowid")
            ]
        review = {"csrf": csrf, "kind": "manual", "target": first, "decision": "verified",
                  "reason": "Compared with the synthetic weather exercise event",
                  "evidence": WEATHER_ID}
        self.assertEqual(self.request("POST", "/review", {**review, "evidence": ""})[0], 400)
        self.assertEqual(self.request("POST", "/review", review)[0], 303)
        self.assertEqual(self.request("POST", "/review", {**review, "decision": "rejected"})[0], 400)
        self.assertEqual(self.request("POST", "/review", {
            **review, "target": second, "decision": "rejected", "reason": "Exercise discrepancy",
        })[0], 303)
        radio_review = {**review, "kind": "radio", "target": RADIO_ID}
        self.assertEqual(self.request("POST", "/review", {**radio_review, "evidence": RADIO_ID})[0], 400)
        self.assertEqual(self.request("POST", "/review", radio_review)[0], 303)
        self.assertEqual(self.request(path=f"/event/{WEATHER_ID}")[0], 200)
        with sqlite3.connect(self.db) as db:
            audits = list(db.execute(
                "SELECT decision, reviewer, reviewed_at, reason, evidence_ids FROM reviews ORDER BY rowid"
            ))
            self.assertEqual([row[0] for row in audits], ["verified", "rejected", "verified"])
            for _, reviewer, reviewed_at, reason, evidence in audits:
                self.assertEqual(reviewer, "EXERCISE Operator")
                self.assertRegex(reviewed_at, r"^\d{4}-\d{2}-\d{2}T.+Z$")
                self.assertTrue(reason)
                self.assertEqual(json.loads(evidence), [WEATHER_ID])
            self.assertEqual(db.execute("SELECT raw FROM inbox WHERE event_id = ?", (RADIO_ID,)).fetchone()[0],
                             (EXAMPLES / "radio.transmission.json").read_bytes())

    def test_upgrade_restart_and_area_isolation(self):
        self.cli("import", EXAMPLES / "radio.transmission.json", EXAMPLES / "weather.alert.json")
        event = json.loads((EXAMPLES / "weather.alert.json").read_text())
        other_id = "00000000-0000-0000-0000-000000000023"
        event.update(event_id=other_id)
        event["area"]["area_id"] = "alternate"
        fixture = self.directory / "other.json"
        fixture.write_text(json.dumps(event))
        self.cli("import", fixture)
        with sqlite3.connect(self.db) as db:
            db.executescript("DROP TABLE reviews; DROP TABLE manual_reports; PRAGMA user_version = 1;")
        self.assertEqual(len(self.cli("timeline").splitlines()), 3)
        process = self.start_dashboard()
        csrf = self.login()
        self.assertEqual(self.request(path=f"/event/{other_id}")[0], 404)
        review = {"csrf": csrf, "kind": "radio", "target": RADIO_ID, "decision": "rejected",
                  "reason": "Synthetic exercise evidence", "evidence": other_id}
        self.assertEqual(self.request("POST", "/review", review)[0], 400)
        self.assertEqual(self.request("POST", "/review", {**review, "evidence": WEATHER_ID})[0], 303)

        self.stop_dashboard(process)
        self.start_dashboard()
        self.assertNotIn("Synthetic exercise evidence", self.request()[1])
        self.login()
        self.assertIn("Rejected by", self.request()[1])
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM inbox").fetchone()[0], 3)


if __name__ == "__main__":
    unittest.main()
