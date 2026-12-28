# Phase 00 report: requirements, design and verified foundation

Date: 2026-12-28

This replaces an earlier version of the report. The phase instructions arrived after the backend
foundation had been built, so the work was done in two steps: foundation, then requirements and design.

## Phase objective

Establish the technical foundation and a realistic scope for a portfolio-ready traffic intelligence MVP.

## Repository state before changes

**Step 1:** an empty folder with no Git repository. `RoadLens-Starter` was not found in the project
folder, or three levels deep in Desktop, Documents and Downloads. There was no starter to reuse.

**Step 2:** the backend from step 1, uncommitted, with 16 passing tests.

| Audit item | Finding |
|---|---|
| Reusable | Detector, per-session tracker, weight checks, health endpoints, settings, benchmark |
| Missing | Frontend, live streaming, counting, analytics, database, video upload, evaluation, containers |
| Technical debt | Tracker memory is a fixed 30 frames, not a time; access log records IP addresses; CI has never run; CI's audit skips PyTorch |
| Machine | i9-13900HX, 31.7 GB RAM, RTX 4060 Laptop 8 GB with driver 560.94 |
| Tools | uv 0.10.8, Python 3.12.13, Node 24.16, npm 11.13, Git 2.54, FFmpeg 9.1, PostgreSQL 18, Docker 29.8 (engine not running) |
| Main locked versions | PyTorch 2.16.0 (CPU), Ultralytics 8.4.264, OpenCV 5.1.0.95, NumPy 2.5.5, FastAPI 0.169.1, Pydantic 2.14.4, Uvicorn 0.58.0; all in `backend/uv.lock` |

## Architecture decisions

Six records in [docs/adr](../adr/): modular monolith; YOLO26n; one tracker per session; WebSocket
frames with one in flight; minute totals in anonymous workspaces; CPU first.

## Implemented functionality

- **Working code (step 1):** vehicle detection in five classes, session-isolated tracking, verified
  weights, health endpoints, JSON logs, benchmarks, CI workflow file.
- **Design (step 2):** 34 functional and 16 non-functional requirements, three-tier scope, evaluation
  method, architecture, data model, API contract, privacy design, 15 threats and a roadmap.

## Files created or modified

- **Created in step 2:** `docs/SRS.md`, `DATA_MODEL.md`, `API_CONTRACT.md`, `PRIVACY.md`,
  `THREAT_MODEL.md`, `ROADMAP.md`, and `docs/adr/0001` to `0006`
- **Rewritten in step 2:** `docs/ARCHITECTURE.md` (its decisions moved to `docs/adr/`), this report
- **Edited in step 2:** `README.md`
- **Created in step 1, unchanged in step 2:** `backend/`, `.github/`, `.gitignore`, `.gitattributes`,
  `docs/DEVELOPMENT.md`, `docs/LICENSING.md`, `docs/evidence/`

## Commands executed

- Step 1: `git init`, `uv sync`, `fetch_weights.py`, `ruff`, `mypy`, `pytest`, `pip-audit`, `uvicorn`
  with `curl`, `benchmark.py`, `thread_sweep.py`
- Step 2: `git status`, `pytest`, `mypy`, `ruff check`, a server memory measurement, `npm view` and
  PyPI version lookups, a Mermaid syntax check, a document link and ID check, SHA-256 comparison of
  backend files

## Tests and actual results

| Check | Result |
|---|---|
| pytest | 16 passed, 0 skipped; 6 use the real model |
| mypy strict, ruff | Clean |
| Live server (step 1) | Both health endpoints returned 200 |
| pip-audit (step 1) | 1 advisory, in Pillow; accepted with reasons in the [threat model](../THREAT_MODEL.md) |
| Backend files before and after step 2 | Identical by SHA-256 |
| Mermaid | All 5 diagrams parse; their visual layout was not reviewed |
| Documents | No broken local links; JSON examples parse; requirement IDs are unique and all referenced IDs exist |

## Performance measurements

CPU, 1280x720 JPEG input, 300 frames per size, 8 PyTorch threads. The input is **synthetic motion**
over one real photo containing one bus. It measures speed, not accuracy.

| Model input | Median total | 95th percentile | Mean FPS | Range of round medians |
|---|---|---|---|---|
| 320 | 27.5 ms | 31.3 ms | 38.3 | 16.8 to 29.2 ms |
| 480 | 33.7 ms | 38.8 ms | 32.7 | 22.0 to 36.7 ms |
| 640 | 43.8 ms | 51.2 ms | 25.1 | 27.8 to 47.9 ms |

- Total covers JPEG decode, detection and tracking. It excludes camera, network and drawing.
- Tracking costs about 0.7 ms. The bus kept one ID in every round.
- Speed varied by about 1.7x between rounds. The cause was not identified.
- Eight threads was fastest or tied in every block of the saved thread sweep. Ultralytics already
  selects 8.
- An early "2 threads" benchmark was discarded: Ultralytics had reset it to 8, so its label was wrong.

Evidence: [CPU benchmark](../evidence/phase-00-cpu.json),
[thread sweep](../evidence/phase-00-thread-sweep.json).

Server memory with the model loaded, after 100 detections: 373 MB resident and 1.2 GB committed, on
Windows. This is why the SRS asks for a host with at least 2 GB.

## Acceptance criteria results

| Criterion | Result | Evidence |
|---|---|---|
| Clear boundaries and measurable requirements | Pass | SRS sections 1, 3 and 4 |
| Frontend, backend and inference contracts | Pass | [API_CONTRACT.md](../API_CONTRACT.md) |
| Clearly defined MVP | Pass | SRS section 2 |
| Evaluation methodology | Pass | SRS section 6 |
| Data, deployment and licensing dependencies | Pass | SRS section 7 |
| Existing working files preserved | Pass | Backend unchanged by SHA-256, tests pass |

These are design criteria. They do not mean the planned features work or that targets will be met.

## Security and privacy findings

- Built: weight verification, telemetry off, no runtime installs, no frame storage or logging.
- Open: Uvicorn logs client IP addresses; this must change before public release.
- Pillow 13.0.0 advisory GHSA-rr9w-vmjp-9cg9 has no fix; the affected feature is not used.
- Most controls in the threat model are planned, each with a named check.

## Remaining limitations

- **Accuracy on real traffic is unknown**, and there is no labelled footage.
- GPU speed, a public host's speed, Linux and the CI workflow are untested.
- Numeric targets in the SRS are starting judgements and need the owner's review.
- The frontend versions listed in the roadmap have not been tested together.
- Nothing is committed to Git.

## Update after completion

The owner chose AGPL-3.0 on 2026-12-28. This added `LICENSE`, requirement FR-DEM-03 and a licence field
in `backend/pyproject.toml`; the last is the only backend change since step 1.

## Phase completion status

**Complete.** All six acceptance criteria pass. The unverified items above belong to later phases.

## Recommended next phase

Phase 01, live camera with tracked boxes, as described in the [roadmap](../ROADMAP.md). Before it: move
the project out of OneDrive. During it: start collecting permitted footage.
