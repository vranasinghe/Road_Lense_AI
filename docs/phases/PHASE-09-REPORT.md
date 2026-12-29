# Phase 09 report: security, containers, checks and readiness for a public demo

Date: 2026-12-29

*Commit numbers and links to runs in this report are from the earlier copy of the repository: see [COMMITS.md](../COMMITS.md).*

> RoadLens now runs as a complete set of containers that refuses unsafe settings, survives crashes, and can be updated and rolled back. **It is not deployed.** No host was
> rented, no release was made, and accuracy in Sri Lanka is as unvalidated as before.

## Phase objective

Prepare RoadLens for secure, reproducible and maintainable public deployment, without breaking what works and without overstating the model's accuracy.

## Repository state before changes

Phases 00 to 08 committed locally at `64618b3`, clean working tree, no remote. 773 backend tests, 108 frontend unit tests and 58 browser tests passed, run again before the first change. No containers. Two CI workflows that had never run.

## Architecture decisions

[0015](../adr/0015-containers-and-static-frontend.md) and [0016](../adr/0016-fair-use-without-accounts.md) give the reasons.

- Static pages served by Caddy, which is also the only entrance. No Node.js in production.
- Three modes. `production` refuses unsafe settings and unapproved models; approval is recorded with the model, not in a variable.
- Limits for each visitor by network address, kept only in memory as a code.
- Images are built from a commit on the server; the approved weights are inside.
- **The pretrained model stays the default**, and neither custom model was promoted.

New runtime dependency: `prometheus-client` (Apache-2.0). `opencv-python-headless` replaces `opencv-python`, same version. New programs: Caddy, Docker base images. None conflicts with AGPL-3.0.

## Implemented functionality

- **Containers:** website, server, database, one-time setup, backup, restore. One command starts them.
- **Protection:** limits on requests, connections, sessions, uploads, body size and memory; a time limit for sessions; a memory limit for the video decoder; strict page policy; HTTPS headers.
- **Operation:** metrics behind a token, readiness and liveness, JSON logs without addresses, quick clean shutdown, `deploy.sh` with a backup first and an automatic return, release manifest.
- **CI:** nine kinds of checks, fixed versions, no secrets. A separate `deploy` workflow that needs approval.
- **Demo:** About page with the model's limits, source and licence links on every page, a sample video for visitors without a camera, messages for time limits and one session per visitor.

## Files created and modified

**Created (57):** `.dockerignore`, `.github/workflows/ci.yml`, `.github/workflows/deploy.yml`, `.trivyignore.yaml`, `CHANGELOG.md`, `backend/Dockerfile`, `backend/app/api/guard.py`, `backend/app/api/problem.py`, `backend/app/core/metrics.py`, `backend/app/core/production.py`, `backend/app/core/resources.py`, `backend/tests/test_guard.py`, `backend/tests/test_production.py`, `docker-compose.production.yml`, `docker-compose.yml`, `docs/BENCHMARKS.md`, `docs/CONFIGURATION.md`, `docs/DEPLOYMENT.md`, `docs/HOSTING.md`, `docs/RELEASE_CHECKLIST.md`, `docs/adr/0015-containers-and-static-frontend.md`, `docs/adr/0016-fair-use-without-accounts.md`, `docs/evidence/phase-09-container-cpu.json`, `docs/evidence/phase-09-deploy.json`, `docs/evidence/phase-09-images.json`, `docs/evidence/phase-09-leaving.json`, `docs/evidence/phase-09-soak-cpu.json`, `docs/evidence/phase-09-stack.json`, `docs/phases/PHASE-09-REPORT.md`, `docs/security/AUDIT.md`, `docs/security/VULNERABILITIES.md`, `frontend/Dockerfile`, `frontend/e2e/about.spec.ts`, `frontend/e2e/browsers.spec.ts`, `frontend/public/demo/road.webm`, `frontend/scripts/csp.mjs`, `frontend/scripts/notices.mjs`, `frontend/src/app/about/page.tsx`, `frontend/src/components/about.tsx`, `frontend/src/components/app-footer.tsx`, `frontend/tests/about.test.tsx`, `frontend/tests/end-session.test.ts`, `infrastructure/Caddyfile`, `infrastructure/caddy/go.mod`, `infrastructure/caddy/go.sum`, `infrastructure/caddy/main.go`, `infrastructure/deploy.sh`, `infrastructure/postgres/10-roadlens.sh`, `infrastructure/postgres/backup.sh`, `infrastructure/postgres/restore.sh`, `infrastructure/postgres/secrets.sh`, `infrastructure/production.env.example`, `scripts/benchmark_container.py`, `scripts/check_docs.py`, `scripts/check_licences.py`, `scripts/check_stack.py`, `scripts/release_manifest.py`

**Changed (57):** `.env.example`, `.gitattributes`, `.gitignore`, `README.md`, `backend/app/__init__.py`, `backend/app/__main__.py`, `backend/app/api/app.py`, `backend/app/api/errors.py`, `backend/app/api/http.py`, `backend/app/api/stream.py`, `backend/app/api/videos.py`, `backend/app/core/config.py`, `backend/app/core/logging.py`, `backend/app/services/processor.py`, `backend/app/services/registry.py`, `backend/app/services/videos.py`, `backend/app/vision/detector.py`, `backend/app/vision/video_decoder.py`, `backend/migrations/env.py`, `backend/pyproject.toml`, `backend/tests/conftest.py`, `backend/tests/test_history_api.py`, `backend/tests/test_server.py`, `backend/tests/test_stream.py`, `backend/uv.lock`, `docs/API_CONTRACT.md`, `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT.md`, `docs/LICENSING.md`, `docs/PRIVACY.md`, `docs/ROADMAP.md`, `docs/SRS.md`, `docs/THREAT_MODEL.md`, `docs/TRACEABILITY.md`, `frontend/e2e/global-setup.ts`, `frontend/next.config.ts`, `frontend/package-lock.json`, `frontend/package.json`, `frontend/playwright.config.ts`, `frontend/src/app/layout.tsx`, `frontend/src/components/app-header.tsx`, `frontend/src/components/video/video-analysis.tsx`, `frontend/src/hooks/use-live-session.ts`, `frontend/src/hooks/use-video-analysis.ts`, `frontend/src/lib/api.ts`, `frontend/src/lib/live-client.ts`, `frontend/src/lib/problems.ts`, `frontend/tests/live-client.test.ts`, `ml/datasets/prepare.py`, `ml/datasets/scenes.py`, `ml/evaluation/evaluate_congestion.py`, `ml/evaluation/simulate_counting.py`, `ml/training/train.py`, `scripts/benchmark.py`, `scripts/benchmark_images.py`, `scripts/benchmark_live.py`, `scripts/make_e2e_camera.py`

**Removed (2, replaced by `ci.yml`):** `.github/workflows/backend.yml`, `.github/workflows/frontend.yml`

## Commands executed

`docker compose build`, `up`, `run backup`, `run restore`; `scripts/check_stack.py`; `scripts/benchmark_container.py`; `infrastructure/deploy.sh`; `pytest`, `ruff`, `mypy`, `npm test`, `npm run e2e`, `tsc`, `eslint`; `pip-audit`, `npm audit`,
`trivy`, `gitleaks`, `actionlint`; `scripts/check_licences.py`, `check_docs.py`, `release_manifest.py`; `git push` to the public repository, after the secret scan and with the owner's permission.

Downloaded: base images for Python, Node.js, Go, Caddy, Alpine and PostgreSQL; the images of Trivy, gitleaks, actionlint and Playwright (removed again); Trivy's database; Playwright's Firefox and WebKit.

## Tests and actual results

| Check | Result |
|---|---|
| Backend tests, lint, types | **819 passed**, 0 failed; ruff and mypy clean |
| Frontend unit tests, lint, types, format | **117 passed**; clean |
| Browser tests, Chromium on Windows | **66 passed** |
| Browser tests, Firefox and WebKit on Linux, against the containers | **16 passed** (8 each), simulated camera |
| Running containers from outside | **17 of 17 passed** |
| Update, broken update, rollback over HTTPS | Passed; saved history kept each time |
| pip-audit | 1 finding: Pillow, no fix |
| npm audit | 0 findings |
| Images, Trivy | No critical finding, none with a fix, no secrets. 235 in Debian packages, 3 in Caddy, 1 in Pillow |
| Licences | No conflict |

Failures on the way, all looked into:

- **One full backend run had 3 failures** while the containers and all other checks ran at once. Windows had run out of memory: one test said so, the other two passed when repeated alone. The next full run, with the containers stopped, passed completely.
- Firefox and WebKit failed on Windows (12 of 16). Windows refused to start Playwright's Firefox, and its WebKit for Windows has no camera support. On Linux all 16 pass.
- The first container checks found that backups could not be written. Fixed.
- **Four of the first six runs on GitHub failed** and found seven things that this computer had hidden:

| Failed job | Cause | Kind |
|---|---|---|
| Backend tests | Preparing a dataset hung on Linux, because its worker processes were copies of a process with threads. Shown on Linux: old code hangs, new code takes 8 s | **Real defect**, in a tool, not in the website |
| Types | A new clone lacks the types that Next.js generates | **Real defect** for anyone who clones the project |
| Containers | The check sent more than 30 frames a second, and the server rightly refused one | Check |
| Chromium, 2 of 66 | Playwright's reduced "headless shell" does not show the camera problems. CI now uses full Chromium | Check |
| Backend, 1 of 818 | The server refused a too large message before the test had finished sending it | Check |
| Backend, 1 of 818, now and then | pytest loses output that is written while the test reads it, and the test waited for a line that is written once. Loss shown on its own; the new test passed 60 times in a row | Check |
| Chromium, 1 of 66, now and then | After a visitor closed the page, their place stayed taken for 30 s in 1 of 40 and 1 of 65 tries: a result that arrives while the browser closes makes the network drop the goodbye. The page now also sends a separate request. Then **0 of 508** were held ([phase-09-leaving.json](../evidence/phase-09-leaving.json)), though the first goodbye was lost 8 times | **Real defect** in the website |

## Performance measurements

In a container on this laptop (i9-13900HX), limited to 2 processors and 2 GB. **A rented server will be slower.** Everything is in [BENCHMARKS.md](../BENCHMARKS.md).

| | |
|---|---|
| Live, 1, 2, 3 and 4 sessions | 25.5, 15.1, 10.2 and 7.6 frames a second each |
| Frame sent until result, 95th percentile | 47 ms with 1 session, 85 ms with 2 |
| Memory: idle, highest | 308 MB, 387 MB |
| Ten minutes, 14,307 frames, 143 dropped connections | Memory level at 367 to 378 MB |
| Start until ready | 2.4 s; the whole set 15 s |
| Images | Server 1.95 GB, website 99 MB |

Compared with Phase 01, which had the whole laptop and got 12.5 frames each for two sessions, two processors are now enough. Threads are limited to the processors that the container really has.

## Acceptance criteria results

### Engineering readiness

| Criterion | Status | Evidence |
|---|---|---|
| Existing and new tests pass | PASS | Tests above |
| Images build, containers start and work together | PASS | [phase-09-stack.json](../evidence/phase-09-stack.json) |
| CI is validated | PASS | All 11 jobs passed on GitHub for commit `a1557cc`: [run 52488798622](https://github.com/vranasinghe/Road-Lense-AI/actions/runs/52488798622) |
| Migrations run in containers | PASS | `migrate` finishes before the server starts, on an empty and on an existing database |
| Backup and restore | PASS | Identical checksums for all tables; no temporary vehicle numbers |
| Rollback of a release | PASS | [phase-09-deploy.json](../evidence/phase-09-deploy.json): update, broken update with automatic return, rollback; history kept |
| Unapproved models cannot run in production | PASS | `test_production.py`, `check_stack.py` |
| Resources measured | PASS on this computer | [phase-09-container-cpu.json](../evidence/phase-09-container-cpu.json) |
| Crash, lost database, full server, damaged files | PASS | `check_stack.py`, `test_videos.py` |
| Findings documented | PASS | [AUDIT.md](../security/AUDIT.md), [VULNERABILITIES.md](../security/VULNERABILITIES.md) |
| Privacy unchanged | PASS | No file left after uploads, no address or token in logs |
| Chromium, Firefox, WebKit | PASS | On Linux with a **simulated** camera |

### Public release readiness

| Criterion | Status | Evidence |
|---|---|---|
| Host chosen and approved | BLOCKED | [HOSTING.md](../HOSTING.md) recommends one; the owner decides |
| HTTPS | PARTIAL | Works on `https://localhost` with a private certificate |
| Camera and WebSocket on the public address | BLOCKED | No address |
| Limits, health checks, notices | PASS | `check_stack.py`, `about.spec` |
| Source of the running version is offered | PARTIAL | Links tested on every page, and the repository is public. Not yet opened from a deployed copy |
| No known critical flaw | PASS | None critical. Four reachable by nobody have dated exceptions; Debian's have no fix |
| Deployment and rollback on the server | BLOCKED | Tried only locally |
| Real phones | UNVALIDATED | None was used |
| 5 frames a second on the host (NFR-PER-04) | BLOCKED | No host |
| Release authorised by the owner | BLOCKED | Not asked for in this phase |

### Real-world model validation

| Criterion | Status | Evidence |
|---|---|---|
| Detection accuracy in Sri Lanka | UNVALIDATED | No data |
| Promotion of a custom model | DEFERRED | Forbidden until the written rules pass |
| Vans outside India | FAIL | 0 of 14 vans in European clips were called vans (Phase 08) |
| Night, rain, other weather | UNVALIDATED | |
| Independence of the data split | PARTIAL | Places were inferred, not confirmed |
| Counting, congestion, speed | UNVALIDATED | No labels checked by a second person |

## Security and privacy findings

Fourteen findings are listed in [AUDIT.md](../security/AUDIT.md). Two that only real runs could show: backups could not be written at all, and a backup made during a session would have held temporary vehicle numbers. Both are fixed and tested.

**Pillow:** CVE-2026-137940 has no released fix. RoadLens never uses the affected feature, and the affected file is deleted from the image. The exception ends on 2027-03-31.

## Remaining limitations

- Not deployed, no real network, no real phone, no Safari.
- No independent security review. No fuzzing. No attack from many addresses.
- Ten minutes is the longest run with containers.
- Docker Desktop hides visitors' addresses, so limits for *different* visitors were tested in unit tests, not in containers.
- WebKit was not tried with an encrypted WebSocket.
- Backups stay on the same server until someone copies them away.
- Sri Lankan accuracy is unknown. The two trained model files exist only on this computer and need the owner's own copy.

## Completion status

**Engineering: ready. Public release: not ready**, because no host is chosen and no real phone was used. **Real-world accuracy: not validated.**

## Recommended next phase

**Phase 10: public deployment.** Needs the owner to choose a host and pay for it. Measure that host for an hour first, then deploy, and go through the [release checklist](../RELEASE_CHECKLIST.md) with a real Android phone and iPhone.
In parallel, collect and label Sri Lankan footage with permission: nothing else can show whether RoadLens is accurate there.
