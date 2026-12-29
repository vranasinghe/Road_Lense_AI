# 0008. Repository layout chosen by the owner

Status: accepted, 2026-12-29

**Decision.** The owner set the layout. The server is the `app` package in `backend/app/`, with `api`,
`core`, `services`, `vision`, `tracking`, `analytics`, `models` and `repositories`. Evaluation is in `ml/`,
tools are in `scripts/`, and one `.env.example` in the top folder covers both halves.

**Choices the layout left open.** Counting is `analytics/counting/`, and a test keeps it free of web,
model and database code. `app/models/` means database tables; AI model weights stay in `backend/models/`,
outside Git. `ROADLENS_` stays the prefix of settings. A folder is created when it has content:

| Folder | Added with |
|---|---|
| `app/models/`, `app/repositories/`, `backend/migrations/` | The database, Phase 07 (**added**) |
| `ml/datasets/`, `ml/training/`, `ml/experiments/`, `data/` | The training data, Phase 08 (**added**). `data/` stays out of Git |
| `infrastructure/`, `docker-compose.yml` | Deployment, Phase 09. Phase 07 did not need a container: tests start a temporary PostgreSQL |

**Consequences.** `app` is a common package name, so this server cannot share a Python environment with
another project that uses it. Reports for phases 00 to 02 name files by their earlier paths,
`backend/src/roadlens/` and `backend/scripts/`.
