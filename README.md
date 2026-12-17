# ARESemcommBot

Private, offline-first situational awareness for Warren County Kentucky ARES, with portable geographic configuration. Phase 0 starts with synthetic weather and radio event replay on Linux.

This commit establishes the design and shared contract. The independently saved 0.1.0 fixture prototype remains the reference for the implementation review. The project and repository use the ARESemcommBot name. Events retain the existing shared wire identifier `ARESSemcommBot`.

## Repository layout

| Path | Contents |
|---|---|
| `CHATGPT_PROJECT_INSTRUCTIONS.md` | Project scope and engineering rules |
| `docs/ARCHITECTURE.md` | Proposed system and existing prototype behavior |
| `docs/ROADMAP.md` | Milestones and exit gates |
| `docs/ACCEPTANCE_CRITERIA.md` | Acceptance plan and prior fixture results |
| `docs/PHASE_0_REVIEW.md` | Design decisions, open items and Phase 0 acceptance status |
| `config.example.yaml` | Deployment design template with a Warren County example |
| `shared/` | Unchanged event schema, contract, checksums and six synthetic examples |
| `.github/pull_request_template.md` | Review prompts for event handling changes |

Add the local importer under `src/ares_emcommbot/` and fixture checks under `tests/` when the baseline advances to implementation. Add operational service files only when the deployment work begins.

## Verify the shared files

```bash
(cd shared && sha256sum -c SHA256SUMS)
```

Use the [Phase 0 review](docs/PHASE_0_REVIEW.md) for the implementation boundary and the decisions to carry forward.
