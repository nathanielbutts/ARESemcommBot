"""Exercise the public CLI using only fictional events and temporary databases."""
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "shared/examples"


def sample(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text())


class ExerciseCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.db = self.directory / "private" / "events.sqlite3"
        self.command = [sys.executable, "-m", "ares_emcommbot", "--db", str(self.db)]
        self.options = dict(cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
                            text=True, capture_output=True)

    def cli(self, *args, status=0):
        result = subprocess.run([*self.command, *map(str, args)], **self.options, check=False)
        self.assertEqual(result.returncode, status, result.stderr or result.stdout)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_replay_permissions_and_provenance(self):
        paths = sorted(EXAMPLES.glob("*.json"))
        self.assertEqual(self.cli("import", *paths)[0]["inserted"], 6)
        replay = self.cli("import", *paths)[0]
        self.assertEqual((replay["inserted"], replay["duplicates"]), (0, 6))
        self.assertEqual(stat.S_IMODE(self.db.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.db.parent.stat().st_mode), 0o700)
        rows = self.cli("timeline", "--area", "us-ky-warren")
        self.assertEqual(len(rows), 6)
        radio = next(row for row in rows if row["event"]["event_type"] == "radio.transmission")
        self.assertEqual(radio["event"], sample("radio.transmission"))
        self.assertEqual(radio["occurred_local"], "2026-12-16T13:00:00-06:00")
        self.assertEqual(self.cli("timeline", "--area", "another-area"), [])
        with sqlite3.connect(self.db) as db:
            raw = db.execute("SELECT raw FROM inbox WHERE event_type='radio.transmission'").fetchone()
        self.assertEqual(raw[0], (EXAMPLES / "radio.transmission.json").read_bytes())
        self.db.chmod(0o644)
        self.cli("timeline", status=1)

    def test_quarantine_keeps_no_rejected_payload(self):
        radio = sample("radio.transmission")
        conflict = {**radio, "verification": "operator_verified"}
        live = {**radio, "is_exercise": False}
        unknown = {**radio, "schema_version": "2.0.0"}
        alert = sample("weather.alert")
        alert["payload"]["status"] = "actual"
        bad_clock = {**radio, "occurred_at": "2026-12-16T19:00Z"}
        bad_url = sample("weather.alert")
        bad_url["payload"]["official_url"] = "relative path"
        paths = self.directory / "mix.jsonl"
        encoded = [json.dumps(event) for event in (radio, conflict, live, unknown, alert, bad_clock, bad_url)]
        paths.write_text("\n".join([*encoded, '{"bad":', ""]))
        result = self.cli("import", paths, status=2)[0]
        self.assertEqual((result["inserted"], result["rejected"]), (1, 7))
        self.assertEqual([issue["line"] for issue in result["issues"]], [2, 3, 4, 5, 6, 7, 8])
        self.cli("import", paths, status=2)
        self.assertEqual(self.cli("timeline")[0]["event"], radio)
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0], 7)
            self.assertEqual([column[1] for column in db.execute("PRAGMA table_info(quarantine)")],
                             ["digest", "reason", "first_seen_at"])

    def test_late_evidence_resolves_and_health_stales_by_event_time(self):
        self.cli("import", EXAMPLES / "ops.incident.json", EXAMPLES / "system.health.json")
        incident = next(row for row in self.cli("timeline")
                        if row["event"]["event_type"] == "ops.incident")
        self.assertEqual(len(incident["pending_references"]), 2)
        health = self.cli("health", "--as-of", "2026-12-16T19:03:00Z")[0]
        sources = {source["bot"]: source for source in health["sources"]}
        self.assertEqual(sources["ARESRadioBot"]["freshness"], "unknown")
        component = sources["ARESWxBot"]["components"][0]
        self.assertEqual((component["state"], component["freshness"]), ("offline", "stale"))
        self.cli("import", EXAMPLES / "radio.transmission.json", EXAMPLES / "weather.alert.json")
        incident = next(row for row in self.cli("timeline")
                        if row["event"]["event_type"] == "ops.incident")
        self.assertEqual(incident["pending_references"], [])
        older = sample("system.health")
        older.update(event_id="00000000-0000-0000-0000-000000000010",
                     occurred_at="2026-12-16T18:59:20Z", recorded_at="2026-12-16T19:05:00Z")
        older["payload"]["state"] = "ok"
        fixture = self.directory / "older.json"
        fixture.write_text(json.dumps(older))
        self.cli("import", fixture)
        health = self.cli("health", "--as-of", "2026-12-16T19:01:00Z")[0]
        wx = next(source for source in health["sources"] if source["bot"] == "ARESWxBot")
        self.assertEqual((wx["components"][0]["state"], wx["freshness"]), ("offline", "fresh"))

    def test_oversized_line_recovers_and_concurrent_retry_is_idempotent(self):
        fixture = self.directory / "large.jsonl"
        radio = json.dumps(sample("radio.transmission")).encode()
        fixture.write_bytes(b"x" * (2 * 1024 * 1024) + b"\n" + radio + b"\n")
        commands = [*self.command, "import", str(fixture)]
        with subprocess.Popen(commands, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              cwd=ROOT, env=self.options["env"], text=True) as first:
            second_output = self.cli("import", fixture, status=2)[0]
            output, error = first.communicate(timeout=10)
        self.assertEqual(first.returncode, 2, error)
        self.assertEqual(json.loads(output)["inserted"] + second_output["inserted"], 1)
        self.assertEqual(len(self.cli("timeline")), 1)


if __name__ == "__main__":
    unittest.main()
