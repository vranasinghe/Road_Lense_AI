# Phase 07 report: saved history

Date: 2026-12-29

> This phase proves that numbers are **stored, added up and shown correctly**. It says nothing new about whether vehicles are
> counted correctly on real roads, or whether congestion levels are right. Both remain **UNVALIDATED**.

## Phase objective

Save traffic observations reliably and build history from real monitoring sessions.

## Repository state before changes

Phases 00 to 06 committed locally, clean working tree, 615 backend, 97 frontend unit and 52 browser tests. Everything was kept in
memory and lost when the server stopped.

## Architecture decisions

Reasons are in [decision 0013](../adr/0013-saved-history.md); tables and rules are in [DATA_MODEL.md](../DATA_MODEL.md).

- **Events are now stored.** This replaces the earlier decision to store minute totals only.
- **Temporary track IDs are erased when a session ends.** This phase asks to store them within their session; Phase 04 said
  never to store them permanently. Erasing them meets both.
- **An eighth table, `workspaces`**, was added to the seven requested. Access control needs an owner for each session.
- **Only minutes are stored.** Five minutes and one hour are added up when read, so they cannot disagree.
- **Counting never waits for the database**, and the database is optional.

New dependencies: SQLAlchemy, Alembic, Mako (MIT), psycopg (LGPL-3.0-only) and tzdata (Apache-2.0). All are compatible with AGPL-3.0.

## Implemented functionality

| Task | Result |
|---|---|
| 1. Schema | Eight tables with foreign keys, checks, indexes and unique constraints; one Alembic migration that can be undone |
| 2. Events | Fixed IDs, repeatable saves, one transaction each, retries after an outage |
| 3. Time series | 1 minute, 5 minutes and 1 hour; directions, types, congestion, quality flags; UTC in storage, any time zone when read; missing kept apart from zero |
| 4. API | Session list, details, summary, volume, vehicles, directions, congestion, CSV; date ranges, paging, workspace checks |
| 5. Dashboard | A **History** page with filters, charts, tables, CSV and deletion; empty states; a clearly marked sample session |
| 6. Integrity | Every listed case is tested against a real, temporary PostgreSQL 18 |

Sessions are deleted 30 days after they ended.

## Files created or modified

**Created:** `backend/alembic.ini`, `backend/app/analytics/minutes.py`, `backend/app/api/history.py`, `backend/app/models/__init__.py`, `backend/app/models/tables.py`, `backend/app/repositories/__init__.py`, `backend/app/repositories/database.py`, `backend/app/repositories/history.py`, `backend/app/repositories/reads.py`, `backend/app/repositories/records.py`, `backend/app/services/export.py`, `backend/app/services/journal.py`, `backend/app/services/recorder.py`, `backend/app/services/sample.py`, `backend/migrations/env.py`, `backend/migrations/script.py.mako`, `backend/migrations/versions/0001_history_tables.py`, `backend/tests/app_helpers.py`, `backend/tests/test_export.py`, `backend/tests/test_history_api.py`, `backend/tests/test_history_store.py`, `backend/tests/test_minutes.py`, `docs/adr/0013-saved-history.md`, `docs/evidence/phase-07-history-cpu.json`, `docs/phases/PHASE-07-REPORT.md`, `frontend/e2e/history.spec.ts`, `frontend/src/app/history/page.tsx`, `frontend/src/components/history/history-view.tsx`, `frontend/src/components/history/series-charts.tsx`, `frontend/src/components/history/session-details.tsx`, `frontend/src/lib/history.ts`, `frontend/tests/history.test.ts`, `scripts/benchmark_history.py`, `scripts/private_postgres.py`

**Changed:** `.env.example`, `.github/workflows/backend.yml`, `README.md`, `backend/app/analytics/alerts.py`, `backend/app/analytics/traffic.py`, `backend/app/api/app.py`, `backend/app/api/errors.py`, `backend/app/api/http.py`, `backend/app/api/schemas.py`, `backend/app/api/stream.py`, `backend/app/core/config.py`, `backend/app/services/registry.py`, `backend/app/services/videos.py`, `backend/pyproject.toml`, `backend/tests/conftest.py`, `backend/tests/test_api.py`, `backend/tests/test_videos.py`, `backend/uv.lock`, `docs/API_CONTRACT.md`, `docs/ARCHITECTURE.md`, `docs/DATA_MODEL.md`, `docs/DEVELOPMENT.md`, `docs/LICENSING.md`, `docs/PRIVACY.md`, `docs/ROADMAP.md`, `docs/SRS.md`, `docs/THREAT_MODEL.md`, `docs/TRACEABILITY.md`, `docs/adr/0005-aggregates-and-anonymous-workspaces.md`, `docs/adr/0008-repository-layout.md`, `frontend/playwright.config.ts`, `frontend/src/components/app-header.tsx`, `frontend/src/components/live/traffic-counts.tsx`, `frontend/src/lib/api.ts`, `scripts/benchmark_live.py`

## Commands executed

`alembic upgrade head` and `downgrade`, `pytest`, `mypy`, `ruff`, `pip-audit`, `vitest`, `tsc`, `eslint`, `prettier`, `npm audit`,
`next build`, `npm run e2e`, `benchmark_history.py`. New packages came from PyPI. Nothing was pushed. The PostgreSQL server already
running on this computer was not used or changed.

## Tests and actual results

| Check | Result |
|---|---|
| Backend tests | 710 passed, 0 failed (615 before) |
| Frontend unit tests | 104 passed (97 before) |
| Browser tests with the real server, model and PostgreSQL | 58 passed, 0 failed, in one full run (52 before) |
| mypy strict, ruff, TypeScript, ESLint, Prettier | Clean |
| pip-audit, npm audit | Pass, with the Pillow advisory accepted in Phase 00. `torch` and `torchvision` cannot be audited, because of their CPU build names |
| CI | **Not run**: there is no remote repository |

**Deliberate faults.** Twelve faults were put into copies of the code, such as saving twice or ignoring the workspace. The tests caught 11. The
twelfth, storing the track ID in the last save, does no harm, because a second step in the same transaction erases it.

**End to end, SYNTHETIC camera.** A bus crossed a line in the browser's camera. The live page, the History page and the database
gave the same totals, directions and types, also after a reload.

## Performance measurements

i9-13900HX, Windows 11, localhost. INVENTED history: 101 sessions, 141,300 events, 16,501 minutes, 62.9 MB. Durable writes were off, so a normal
server saves more slowly. Source: [phase-07-history-cpu.json](../evidence/phase-07-history-cpu.json).

| Measurement | Result | Target |
|---|---|---|
| Slowest history request, 95th percentile (CSV by minute) | 42.1 ms | Under 300 ms |
| List of 100 sessions, 95th percentile | 33.3 ms | Under 300 ms |
| Saving a whole three-hour session at once | 116 ms median, 200.8 ms at the 95th percentile | |
| Live speed without and with the database, one visitor at 640 | 21.8 and 21.7 FPS; round trip 53.6 and 53.1 ms at the 95th percentile | No loss |
| Counting time lost when the server was killed | 4.5 s, and 1 of 7 crossings | 10 s at most |

Each request was made 40 times, one at a time. Many visitors reading at once were not measured. The live comparison is 6 s each.

## Acceptance criteria results

The instructions listed tasks, not separate criteria. Each is judged here.

| Criterion | Status | Evidence |
|---|---|---|
| Seven tables, relationships, indexes, uniqueness; Alembic migration | PASS | `test_history_store.py`: applied, undone, and compared with the models |
| Stable event IDs; repeated saves add nothing | PASS | `test_history_store.py` |
| Type, direction, times, session and model version stored | PASS | `test_history_store.py`, `test_history_api.py` |
| Track IDs only within their session; no pictures | PASS | `test_history_store.py`, `test_history_api.py`; none left after a killed server |
| Three intervals with all listed values | PASS | `test_history_store.py`, `test_minutes.py` |
| UTC storage, chosen time zone | PASS | Half-hour zones and both changes of summer time are tested |
| Missing kept apart from zero | PASS | `test_history_store.py`, `history.spec` |
| All listed endpoints, date ranges, paging, access control | PASS | `test_history_api.py` |
| Charts use real backend data; empty states; samples marked | PASS | `history.spec` |
| Duplicates, concurrent writes, rollback, session end | PASS | `test_history_store.py`, with up to 8 threads |
| CSV formula protection | PASS | `test_export.py`. **Not opened in Excel itself** |
| Migration and data flow end to end | PASS | `history.spec`, `test_history_api.py` |
| **Works on a hosted PostgreSQL, or a version other than 18** | **UNVALIDATED** | None tried |
| **Saved counts are right on real traffic** | **UNVALIDATED** | Unchanged since Phase 04: five short clips |
| CI | UNVALIDATED | Never run; there is no remote repository |

## Security and privacy findings

- Each history query is limited to the visitor's workspace. Another visitor's session looks exactly like a missing one.
- Only the hash of a token is stored. The database address stays out of logs, errors and settings printouts.
- Names cannot contain control characters, SQL in a name is only text, and formulas in the CSV are neutralised.
- Deleting removes a session from memory and the database, and a late save cannot bring it back.
- **A saved event has an exact time.** Someone who already knows when a vehicle passed could recognise its row. Events are never
  exported; the CSV holds totals only.
- **Open:** no limit per visitor on requests or stored sessions, and a host's backups may outlive the 30 days. Both must be solved before
  public release.

## Remaining limitations and technical debt

- Only one server process may use a database. A second one would mark the first one's sessions as interrupted.
- Uploads have no date, only positions in the video, because files do not reliably say when they were filmed.
- Very long outages can lose records. The number lost is shown.
- A session's name can only be set when it is created.
- `docker-compose.yml`, planned for this phase, moved to deployment. Docker was not running, so it could not have been tested.
- Still open from before: labels unchecked by a person, congestion and speed unvalidated, no phone tried, CI never run, the
  decoder's memory limit.

## Phase completion status

**Complete. Approved by the owner on 2026-12-29**, with the unvalidated items above.

## Recommended next phase

Phase 08, evaluation on labelled footage. It needs what software cannot supply: **permitted road footage, including congested traffic, and labels
from two people**.
