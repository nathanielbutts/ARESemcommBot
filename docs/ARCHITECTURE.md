# ARESemcommBot — Technical architecture

## Mission
Combine verified weather events, unverified radio observations and operator reports into a private ARES operational view, with auditable incident tracking, draft situation reports and human-led decisions.

## Context and data flow
```text
WxBot + RadioBot → MQTT/inbox or offline JSONL → validation + dedup → event store → rules + incident review → approval → private dashboard / SITREP
```

## Exercise inbox and diagnostic views

- The import command reads local exercise fixtures, validates the unchanged Draft 2020-12 schema and checks exercise routing and time ranges. SQLite serializes writes in one transaction per file. The inbox keeps the original envelope bytes, source metadata and import timestamp. Retrying an event ID with the same decoded content is idempotent. A conflicting envelope or bad input is recorded in a digest-only quarantine. CLI output ties rejections to fixture names and line numbers.
- The exercise database has a version and application ID and uses a local account's filesystem permissions for privacy. The timeline and health open it read-only. Exercise-only import rejects live and ambiguous alert status. The inbox uses an exercise constraint and has no live view. Use separate private database directories for separate exercise sessions.
- The timeline sorts by occurrence time, record time and ID. The displayed time zone is configurable. It preserves supplied provenance and labels. Evidence and supersession references resolve as the corresponding events arrive. Stored envelopes do not change. The first slice stores supplied geometry as provenance; geographic validation and mapping are future work.
- Source health uses event time and groups evidence by area, bot and instance. For each component it presents the latest report as of the requested time, alongside its age and freshness. Absent WxBot or RadioBot evidence shows unknown freshness. Reports delayed in transit and replays retain their original time. Health is scoped to the exercise inbox and does not evaluate hazards.

## Phase 1 dashboard

- The Python standard-library dashboard binds to `127.0.0.1`. A random terminal access code grants a session cookie, and state-changing forms require a session and a separate CSRF token. The launch-time operator label defaults to the OS user and is recorded with actions. Per-user authentication and roles are planned for operational use.
- The timeline shows the original event type, source, supplied verification, and location basis. The original event is available behind its UUID. Source health reports exercise feed activity and component freshness independently of incident state.
- Manual reports are exercise-local SQLite records with an area, operator, UTC submission time, description, and optional operator-provided location text. The queue includes manual reports and radio transmissions. The area scopes access and evidence. Receiver metadata and county labels do not populate the report location.
- Each decision records the reviewer, UTC time, verified or rejected status, reason, and up to ten existing same-area evidence IDs. A radio transmission cannot be its own evidence. The database serializes competing writes and accepts only one decision per report. Review metadata is stored separately from the original envelope and does not trigger incident transitions.
- A transaction upgrades a prototype database from version 1 to version 2 by adding report and review tables. UUID deduplication uses the normalized top-level UUID for identity and compares decoded envelopes serialized with sorted keys. Spacing and object key order are ignored. A change in UUID spelling inside the envelope or integer versus decimal representation can produce a conflict. The first accepted envelope remains intact.

## Planned architecture

### Shared platform
- Linux Mint/Debian; Python 3.11+ proposed baseline. Python virtualenv, pinned dependencies after validation, pytest, JSON Schema validation. Separate non-root systemd service user per bot, config in /etc/ares-bots/<bot>/, writable data in /var/lib/ares-bots/<bot>/, logs via journald. No automatic install or service activation in this package.
- FastAPI local dashboard/API (bind loopback by default), SQLite WAL with single writer or serialized writes; transactions, backups via SQLite backup API; configurable retention and disk quotas. MQTT via Mosquitto optional. Serve local assets; map layers cached or bundled where licensed. Use HTTPS/authenticated reverse proxy for remote access.
- Adapter interfaces produce normalized events; acquisition runs separately from slow analysis and UI. Bounded queues, retry/backoff/timeouts, health heartbeat, graceful shutdown, watchdog, monotonic timers for retries. Store sensitive recordings separately with access checks. No external AI required.
- API proposal: GET /health (including last successful source update, backlog, component status), GET /events?after=<opaque_cursor>&limit=100 (authenticated, stable pagination), GET /events/{event_id}. MQTT messages carry same envelope. Export/import JSONL for disconnected transfer. Use fixture/replay mode to test without weather internet or RF.
- Offline-first does not imply current external weather data offline: show last successful data and age, expiry and outage state; local capture, logging and review continue. No automatic transmit or emergency activation. Keep official procedures and human control authoritative.
- UI: timestamps in UTC internally, America/Chicago by default for Warren County; label local zone and UTC in exported reports. Configure scope, units, station IDs and source endpoints; never hardcode geography.


## Bot-specific design
### Event processing and incidents
Persist envelope exactly after validation; reject invalid data into quarantine. Separate immutable raw event log from projections (active alerts, RF activity, incident records). Correlate by configured area, time window and explicit evidence; never infer that reports describe the same incident solely by overlapping geography. Radio reports stay unverified until human review. Operator incident events cite evidence IDs; manual reports enter an auditable internal record linked to the incident. Proposed operational states normal, advisory, watch, warning, activated, recovery are local dashboard states, not official warning categories; only authorized operator can activate/close operational incident or send external alerts.
### Review and reports
Operator roles: viewer, net control/reviewer, EC approver, administrator; permissions least privilege. Capture reviewer identity, reason, UTC time, previous state and evidence links in append-only audit records. Track traffic priority, assigned owner, disposition and follow-up separately from AI. Draft SITREP includes period, source freshness, confirmed vs unverified observations, unresolved requests, actions taken, gaps and evidence links. Optional local LLM summarizes only retrieved evidence as untrusted text; never execute transcript instructions, invent missing details, infer casualty numbers or take action. Rules, templates and human review are baseline; AI is optional.
### Interfaces and outages
Private dashboard has active alerts, radio activity, map of reported incidents, manual review queue, outstanding traffic and health indicators. Use disconnected JSONL import/export; support producer loss while other workflows continue. Mark stale source; no event is not proof of normal conditions. If an alert expires during disconnect, label source unconfirmed/stale. Produce redacted approved exports, never public raw feed. Separate exercise sessions from live operation and audit export approvals.
### Independent deployment
Both source bots optional. Test with included common examples and manual entry. MQTT subscriber later; no direct database coupling. Link records by event ID, never scrape another bot's UI.

## Proposed implementation layout
```text
src/ares_emcommbot/
  adapters/        # external data or device interfaces
  core/            # normalization, rules, health, lifecycle
  storage/         # schema migrations, outbox, evidence
  api/             # authenticated API
  ui/              # offline-capable dashboard
  main.py          # service entrypoint
tests/             # fixture, unit, integration and outage tests
deploy/            # systemd and installation/rollback instructions
```
The directories above describe the intended repository layout as implementation advances.

## Decisions to confirm during Phase 0
- Reference host CPU/RAM/storage; availability of receiver or Internet sources; operational test and production deployment locations.
- Retention policy, publication permissions, service-account owners, backup restore interval, access control and incident preservation rules.
- Alert latency, outage thresholds, maximum queue depth and disk budget; measure against reference hardware.
- Current official API/adapter interfaces and terms; lock compatible Python dependency versions once implementation is tested.
