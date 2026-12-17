# ARESemcommBot — Phased roadmap

The separate 0.1.0 prototype demonstrates Phase 0 fixture replay and provides a small timeline and source health view. This repository starts with the Phase 0 design baseline. Manual reports and operator review remain part of Phase 1. Phases 2–5 remain planned.

| Phase | Milestone | Deliverables | Exit gate |
|---|---|---|---|
| 0 | Contract and exercise replay | Fixture importer/validator, SQLite inbox, quarantine | Import all common examples twice; counts stable; malformed events rejected; exercise separated. |
| 1 | Private incident dashboard | Timeline, source health, manual reports, review queue | Operator can mark a simulated report verified/rejected with timestamp and evidence; no false location attribution. |
| 2 | Traffic & activation workflow | Incident assignment, traffic disposition, role-based transitions | Unprivileged user cannot activate; operator-approved changes survive restart with audit trail. |
| 3 | SITREP and exports | Deterministic draft templates, optional local AI, approval/redaction | Every substantive claim cites source; missing info labeled; draft cannot be publicly released; simulated injection cannot trigger action. |
| 4 | Live integration and recovery | MQTT subscriber, backfill, multi-county scopes, offline import/export | Disconnect broker, replay duplicates/out-of-order, recover without event loss after backfill; source silence flagged. |
| 5 | Exercise/operational readiness | Access control, backups, retention, tabletop and after-action report | Complete documented mock activation and restoration; EC sign-off on SOP and no automatic transmission/dispatch. |

## First working session
Implement an offline fixture importer, SQLite inbox and private event timeline with exercise isolation, duplicate handling and source health. Use synthetic WxBot/RadioBot events before connecting either live service.

## Definition of done
- Demonstrate milestone tests; record platform, versions, fixture data and actual outcomes.
- Feature flags default safe/off; tests and documentation updated; version tagged and rollback documented.
- No production deployment until outage exercises, backup restore, access controls and operational owner approval.
- Integration readiness: schema checksum matches sibling repos, producer/consumer fixture exchange passes and offline backfill is verified.
