# ARESemcommBot — Acceptance test plan

The checks below record current fixture coverage and proposed operational release gates. Track ID, setup, steps, observed results, pass/fail, evidence, operator and date. Never exercise live emergency notifications without coordination.

## Verified for Phase 1 exercise use (0.2.0)

Linux x86-64, Python 3.12.16, jsonschema 4.26.0. The checks used the six shared synthetic examples and temporary private databases.

| Check | Result |
|---|---|
| Shared fixture contract | Unchanged shared checksums, six valid examples, and seven negative mutations passed. |
| Repeat replay | Three CLI imports of the six examples yielded six, zero, and zero insertions. Concurrent fixture replay held one copy. |
| Dashboard review | Manual reports passed both terminal decisions. The audit retained reviewer, UTC time, reason, and evidence. A duplicate decision, missing evidence, and using the target radio transmission as its own evidence were rejected. |
| Privacy and location | Loopback session, host validation, CSRF, cross-origin request rejection, literal rendering of report text, and same-area evidence were verified. Missing report location displayed as unknown while receiver provenance stayed on the source event. |
| Migration and restart | The dashboard upgraded a test version 1 database and retained its events. A decision survived restart and still required a new session to view. |
| Browser check | The HTTP suite exercised the browser routes and forms. An interactive browser check remains open because Chromium was unavailable in the test environment. |

The exercise dashboard meets the Phase 1 synthetic review gate. Reference Raspberry Pi testing, operational access controls, field deployment, and the common gates below remain separate milestones.

## Previously verified for 0.1.0

In the separate 0.1.0 prototype archive, run `python tests/validate_events.py` and `python -m unittest discover -s tests -v`. The checks passed on Linux with Python 3.12.16 and jsonschema 4.26.0. See the [Phase 0 review](PHASE_0_REVIEW.md) for the remaining gates.

| Coverage | Observed outcome |
|---|---|
| Shared contract | Six valid examples, seven negative cases and shared checksums passed. |
| Replay and privacy | Six events retained after repeat replay. Original radio bytes and provenance preserved. Owner-only access and area filtering verified. |
| Quarantine | Malformed JSON, unknown version, conflicting ID, live event and actual-status alert rejected. Retry kept one digest per rejection and no rejected payload. |
| Health and late evidence | Missing evidence linked after import. Silence displayed unknown freshness, the simulated outage aged to stale, and a later-arriving older report did not replace it. |
| Concurrent replay | Two processes importing overlapping fixtures retained one accepted event and recovered after an oversized JSONL line. |

Operational deployment, Raspberry Pi testing and operator review gates remain open.

## Project-specific gates
- End-to-end fixture replay: synthetic warning, unverified road report, incident and SITREP; do not turn radio report into confirmed incident.
- Duplicate event IDs idempotent; unknown major schema quarantined; late references reconcile; source outage shown without false all-clear.
- Review/approval audit is attributable; only approved redacted reports leave private dashboard; exercise data never enters live metrics or external notifications.
- Local LLM disabled/offline: deterministic templates still work; adversarial text cannot alter system state or make external requests.
- Proposed performance target: 1,000 fixture events imported and deduplicated without loss; dashboard updates within 5 seconds of committed event on reference host. Measure and tune, not claim field readiness.
- Tabletop validates human decision-making, fallback communications and source outage; deploy only after responsible ARES leadership review.

## Common gates

| ID | Test | Required outcome |
|---|---|---|
| C01 | Validate six example events; mutate required field, event type and version | Good fixtures pass, invalid inputs rejected with reason |
| C02 | Import or publish identical event ID three times | One event in persistent store; no repeated side effect |
| C03 | Shut down external source and restart service while offline | Local data retained, stale/degraded state visible, bounded retries |
| C04 | Reconnect and reconcile from backed-up outbox | All committed events available, deduplicated, missing references resolved |
| C05 | Kill process mid-write and reopen storage | No corrupt committed events; partial artifacts quarantined; recovery logged |
| C06 | Load different area ID, county list and time zone | No code changes required; UTC timestamps preserved; config validated |
| C07 | Attempt unauthorized access to restricted data and actions | Access denied and audited; no leakage to public view |
| C08 | Import synthetic exercise and real-like fixtures together | Exercise clearly labeled and excluded from live actions |
| C09 | Fill storage to configured threshold | Degraded health, controlled retention/ingest behavior, no silent loss |
| C10 | Restore a backup to separate clean test environment | Event counts, IDs, evidence links and configuration checked |
| C11 | Run after dependencies/models have been cached with internet blocked | Local functionality continues; network dependencies explicitly stale/offline |
| C12 | Run continuously 24 hours in test mode | Record CPU/RAM, disk growth, backlog, restart count, errors; no unexplained loss |

## Test record template

| Case | Date UTC | Build / host | Fixture or test setup | Observed result | Pass/fail | Evidence / follow-up |
|---|---|---|---|---|---|---|
| C01 | | | | | | |
