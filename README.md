# ARESemcommBot

Private, offline-first situational awareness for Warren County Kentucky ARES. The Phase 1 dashboard runs locally on Linux and accepts synthetic exercise events. An operator can review manual reports and simulated radio reports beside the event timeline and source health.

## Run an exercise

From the repository root, use Python 3.11 or newer. Python 3.12 is the reference.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export PYTHONPATH=src

python -m ares_emcommbot --db data/phase1/events.sqlite3 import shared/examples/*.json
python -m ares_emcommbot --db data/phase1/events.sqlite3 dashboard --operator KQ4TIV
```

Open the printed URL, usually `http://127.0.0.1:8103/`, on the same computer. Enter the access code from the terminal. Each launch issues a new code and uses the specified operator identity for report and review records. The default identity is your Linux account. Stop the dashboard with Ctrl+C.

1. In **Manual report**, enter a fictional report and optionally its explicitly reported location.
2. In **Review queue**, open **Review pending** under the report. The queue also includes simulated radio transmissions from the selected area.
3. Open an event UUID under **Latest events** to inspect the original evidence. Use one or more event UUIDs from the same exercise area. For a radio report, cite at least one event besides the transmission under review. Separate UUIDs with spaces or line breaks.
4. Choose **Verified** or **Rejected**, enter the reason, and record the decision. The queue displays the reviewer, UTC decision time, reason and evidence links. Decisions are final in Phase 1.

The default area is `us-ky-warren` and the timeline displays `America/Chicago` time. Use `dashboard --area AREA_ID --timezone ZONE` for another fixture area, `--stale-after SECONDS` to set source freshness, or `--port 0` for an available loopback port. The dashboard refreshes when the page is loaded. The YAML file is a deployment design template. This release uses command-line settings.

Manual location starts as unknown. The dashboard displays receiver or other area metadata on the original event as provenance. It does not assign that location to the report. Review decisions neither overwrite original events nor run incident, activation, transmission, or publication workflows.

## Work from the terminal

```bash
python -m ares_emcommbot --db data/phase1/events.sqlite3 timeline --area us-ky-warren
python -m ares_emcommbot --db data/phase1/events.sqlite3 health --as-of 2026-12-16T19:03:00Z
```

Import accepts a single event per `.json` file or newline-delimited event objects in `.jsonl` files. Import exit status 2 means at least one record was rejected. Its JSON response includes counts and safe diagnostics. Exit status 1 indicates an operational error.

## Verify, back up and roll back

```bash
(cd shared && sha256sum -c SHA256SUMS)
python tests/validate_events.py
python -m unittest discover -s tests -v
```

The dashboard and CLI run offline once dependencies are installed. For an offline install, prepare a wheelhouse on a connected machine with the same platform and Python version, then install with `python -m pip install --no-index --find-links wheelhouse -r requirements.txt`.

Every database belongs in an owner-only directory. Use a separate directory and database per exercise. The browser session is local to one operator and binds only to IPv4 loopback. Keep its access code private.

If you have a 0.1.0 prototype database, stop all processes using it and save a private copy before opening it with Phase 1. The first write or dashboard start adds the manual report and review tables in a SQLite transaction. To roll back, stop the dashboard and importer, preserve the Phase 1 database for its review records, and use the original code with the pre-upgrade copy in a private directory.

See the [roadmap](docs/ROADMAP.md), [architecture](docs/ARCHITECTURE.md), and [acceptance criteria](docs/ACCEPTANCE_CRITERIA.md) for scope and test results.
