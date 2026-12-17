# Phase 0 design review

Reviewed the [project instructions](../CHATGPT_PROJECT_INSTRUCTIONS.md), [technical architecture](ARCHITECTURE.md), [roadmap](ROADMAP.md), [acceptance criteria](ACCEPTANCE_CRITERIA.md), [shared contract](../shared/CONTRACT.md) and [schema](../shared/event.schema.json) against the saved 0.1.0 exercise prototype.

## Phase 0 boundary

Use Python 3.11+ on Linux and start with local fixture replay. The checkpoint is an exercise-only SQLite inbox, with validation, durable duplicate handling and private diagnostics. A minimal timeline and source health view let an operator inspect the replay. The dashboard, operator review, live adapters, MQTT, remote access and operational reports remain later milestones.

Keep the shared 1.0.0 files byte-for-byte identical. The schema checks wire shape. Application checks enforce exercise routing, chronology, location semantics and source authority. Use Warren County (`us-ky-warren`, FIPS `21227`, `America/Chicago`) as a configurable example. Store and compare timestamps in UTC.

## Decisions to carry forward

| Topic | Phase 0 direction | Still open |
|---|---|---|
| Exercise isolation | Use a separate private SQLite database per exercise. Accept only exercise envelopes. Weather alerts must also carry provider status `exercise` or `test`. | The wire contract has a boolean and lacks a session identifier. Decide whether a coordinated revision is needed before exercises share a transport. |
| Duplicate and late events | Deduplicate by event UUID. Preserve the first accepted envelope and quarantine a conflicting body. Resolve evidence and supersession references within the current exercise when their targets arrive. | Specify canonical equivalence for UUID spelling and JSON number representations, and test it consistently across producers. Set the policy for missing, cyclic or cross-scope references before active incident and alert projections. |
| Validation and quarantine | Preserve accepted bytes. The prototype records a digest and reason for rejected records, plus file and line in its import response. Keep fixture payloads out of routine logs. | Confirm application-level timestamp and GeoJSON rules, digest and diagnostic retention, and whether restricted quarantine needs payload capture. |
| Freshness and provenance | Keep reported adapter state separate from age. Use source event time for fixture replay and expose unknown or stale evidence. Preserve verification and visibility labels as supplied. | Choose per-source heartbeat intervals and stale thresholds, and define clock skew and future timestamp handling. Before live intake, bind claimed source authority to authenticated producer identities and approved operator audit records. |
| Storage and recovery | Begin with private, local SQLite and serialized writers. The prototype commits per input file and uses database version 1. Verify restart and restore with synthetic data. | Select database defaults, bounded transaction size, busy timeout, disk and queue budgets, retention and backup ownership. Choose WAL when service concurrency or host measurements justify it. |
| Geography and host support | Keep area IDs and display zone configurable. Area scope and receiver location provide provenance. | Confirm Linux Mint and Raspberry Pi reference versions, resource budgets, and geographic and time-zone boundary cases before field use. |
| Operator reports and authorization | Treat human entry, audit, and release approval as later work. The current contract carries incident and SITREP envelopes. | Decide where standalone operator reports, reviewer identity, role permissions and audit retention live. Review license and distribution scope before wider release. |

## Acceptance status

| Gate | Evidence at this checkpoint |
|---|---|
| C01 contract | The prototype validator passed six positive and seven negative cases. The Git baseline's schema, contract and fixture hashes match the supplied manifest. |
| C02 deduplication | The prototype retained six events after replay and retained one accepted envelope during concurrent re-import. The release gate's exact three-import sequence should be recorded on the implementation branch. |
| C06 portable configuration | Area filtering and Central time display passed. Alternate authoritative area configuration and very-long-term service configuration remain to be exercised. |
| C08 exercise isolation | The mixed fixture test rejected a live record and an actual-status weather alert from the exercise inbox. Future live metrics and routing require their own end-to-end test. |
| C05, C09, C10, C11 runtime behavior | Crash interruption, disk exhaustion and explicitly disconnected host tests remain open as applicable. A previous synthetic backup/restore check passed. Repeat against the selected reference host and record the environment. |
| Dashboard and operational gates | Dashboard latency, role enforcement, live outages, recovery and tabletop procedures are later milestones. |

At this design checkpoint, the 0.1.0 archive was re-tested in a Linux Python 3.12.16 workspace. All four exercise CLI tests passed. The initial Git commit contains the design and contract baseline and has no runtime implementation changes.

## First implementation review

Compare the existing prototype with the decisions above before adding a new importer. Record baseline fixture outcomes, settle duplicate equivalence and exercise database ownership, then reuse the implementation that meets those decisions. Keep the timeline and health view suitable for synthetic replay while deferring operational projections.
