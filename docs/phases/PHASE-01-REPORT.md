# Phase 01 report: real-time vehicle detection and tracking

Date: 2026-12-28

> **Detection and tracking accuracy on real traffic is unvalidated.** All tests and measurements used a
> synthetic camera: one real photo, containing one bus, moved across the frame.

## Phase objective

Stream a browser camera to the server, detect and track vehicles with the real model, and draw aligned
boxes with type, confidence and temporary ID, with isolated sessions and measured performance.

## Repository state before changes

| Audit item | Finding |
|---|---|
| Location | **The project was still in OneDrive.** It was copied to `C:\dev\roadlens`, and all 44 files matched by SHA-256. The original was not changed and is now out of date |
| Git | No commits and no remote; every file untracked. A SHA-256 list was taken as the baseline |
| Tests | 16 of 16 passed |
| Kept | Detector, tracker, weight checks, health endpoints, settings, logging, benchmarks |
| Gaps found | No frontend, streaming or sessions; tracker memory counted frames, not time; client addresses were logged |

## Architecture decisions

The six Phase 00 decisions stand, and the model is unchanged. Choices made in this phase:

- **One inference thread** serves sessions in arrival order. Each session has at most one frame waiting.
- **Tracker memory follows real time**, about 1 second at the measured rate. A gap over 2 s drops old
  tracks without reusing their IDs.
- **A new connection takes over a session** from the old one, because after a network change the server
  may not yet know that the old one is dead.
- **Sessions and workspaces are in memory** until the database arrives in Phase 03. A restart ends them.
- **Boxes are drawn over the live preview**, so they trail a moving vehicle by the measured delay.
- The frontend uses port 3100, because another program on this machine was using 3000.

Changes to the contract are in [API_CONTRACT.md](../API_CONTRACT.md).

## Implemented functionality

- **Camera:** start and stop, camera choice, 480p to 1080p, recovery from a dropped camera, and
  specific messages for blocked, missing, busy and unsupported cameras. Video only, never audio.
- **Detection:** one shared model, five vehicle classes, 320, 480 or 640 input, GPU with CPU fallback.
- **Tracking:** one tracker per session, temporary IDs starting at 1, 30 s to reconnect.
- **Protocol:** numbered and timed frames, session IDs, structured errors, newest frame wins.
- **Interface:** aligned boxes, vehicles in view now (labelled as not a traffic count), inference time,
  processed FPS, camera-to-screen delay, skipped frames, connection status, light and dark themes.
- **Limits:** frame size and dimensions checked before decoding, message rate, live sessions, workspace
  creation, browser origin, and access tokens.

Congestion, speed, forecasts and traffic counts are not shown, because they do not exist yet.

## Files created or modified

**Backend created:** `src/roadlens/__main__.py`; `src/roadlens/api/` (`__init__`, `app`, `errors`, `http`,
`schemas`, `stream`); `src/roadlens/sessions/` (`__init__`, `frames`, `processor`, `registry`);
`scripts/benchmark_live.py`, `scripts/make_e2e_camera.py`; `tests/conftest.py`, `test_frames.py`,
`test_http_api.py`, `test_registry.py`, `test_server.py`, `test_stream.py`

**Backend changed:** `config.py`, `vision/detector.py`, `vision/tracker.py`, `test_model_inference.py`,
`test_tracker.py`, `pyproject.toml`, `uv.lock`, `.env.example`. **Removed:** `api.py`, replaced by `api/`

**Frontend, all new:** `src/lib/`, `src/hooks/`, `src/components/`, `src/app/`, `tests/`, `e2e/` and
configuration files

**Other:** new `.github/workflows/frontend.yml`, `docs/TRACEABILITY.md`, this report and
`docs/evidence/phase-01-*.json`. Updated `README.md`, `docs/API_CONTRACT.md`, `ARCHITECTURE.md`,
`DEVELOPMENT.md`, `LICENSING.md`, `PRIVACY.md`, `ROADMAP.md`, `SRS.md`, `THREAT_MODEL.md`, and
decisions 0003, 0004 and 0006

## Commands executed

`uv sync`, `uv add pillow`, `pytest`, `mypy`, `ruff`, `pip-audit`, `npm install`, `npm test`,
`npm run typecheck`, `npm run lint`, `npm run e2e`, `npm audit`, `python -m roadlens`,
`benchmark_live.py` (CPU, GPU, `--soak 600`, `--cycles 20`), `node e2e/measure.mjs`, SHA-256 comparison
with the baseline, and the document link check. A separate GPU environment was installed outside the
project. Nothing was committed or pushed.

## Tests and actual results

| Check | Result |
|---|---|
| Backend tests | 97 passed, 0 failed, including all 16 from Phase 00; some use the real model |
| Frontend unit tests | 31 passed |
| Browser tests in Chrome, with the real server and model | 14 passed, and again in five repeats (70 of 70) |
| mypy strict, ruff, TypeScript, ESLint, Prettier | Clean |
| pip-audit, npm audit | Pass, with one accepted Pillow advisory |
| Document links and requirement IDs | No broken links |
| CI workflows | **Not run** |

Problems these tests found, now fixed:

- A dropped connection never started its 30 s timer, so it held a live slot forever.
- Closing a tab sometimes held its slot for 30 s, so other visitors were told the server was full. It
  showed up as an intermittent test failure. In the repeats after the fix, the same condition occurred
  6 times and the slot was freed at once each time.
- Uvicorn logged client addresses for WebSockets even with its access log off.
- The Stop button had too little contrast in the dark theme.
- The browser waited for an extra camera frame between results. Fixing this raised the measured rate at
  640 from 12.2 to about 15 FPS.

## Performance measurements

i9-13900HX, RTX 4060 Laptop, Windows 11, everything on one machine. Speed only, not accuracy.

**In Chrome, from camera frame to drawn boxes** (12 s per row, CPU PyTorch 2.16.0, GPU PyTorch 2.14.1):

| Device | Input | FPS | Delay p50 | Delay p95 | Inference p50 | Inference p95 |
|---|---|---|---|---|---|---|
| CPU | 320 | 21.3 | 64 ms | 80 ms | 21 ms | 23 ms |
| CPU | 480 | 17.5 | 78 ms | 95 ms | 30 ms | 36 ms |
| CPU | 640 | 15.3 | 80 ms | 103 ms | 39 ms | 46 ms |
| GPU | 320 | 24.1 | 56 ms | 79 ms | 18 ms | 21 ms |
| GPU | 480 | 23.4 | 58 ms | 80 ms | 19 ms | 21 ms |
| GPU | 640 | 23.3 | 56 ms | 80 ms | 19 ms | 20 ms |

**Server with simulated visitors** (8 s per row, 30 FPS source, so 30 is the ceiling per session):

| Device | Input | Sessions | FPS each | FPS total | Round trip p50 | Round trip p95 | CPU use | GPU use |
|---|---|---|---|---|---|---|---|---|
| CPU | 320 | 1 | 29.9 | 29.9 | 30 ms | 36 ms | 24% | - |
| CPU | 480 | 1 | 25.6 | 25.6 | 38 ms | 44 ms | 25% | - |
| CPU | 640 | 1 | 20.5 | 20.5 | 49 ms | 54 ms | 25% | - |
| CPU | 640 | 2 | 12.5 to 12.6 | 25.1 | 80 ms | 85 ms | 25% | - |
| CPU | 640 | 4 | 6.2 to 6.4 | 25.4 | 158 ms | 165 ms | 25% | - |
| GPU | 320 | 1 | 29.9 | 29.9 | 25 ms | 28 ms | 2% | 8% |
| GPU | 480 | 1 | 30.0 | 30.0 | 26 ms | 28 ms | 2% | 35% |
| GPU | 640 | 1 | 30.0 | 30.0 | 26 ms | 28 ms | 2% | 38% |
| GPU | 640 | 2 | 25.8 to 26.2 | 52.0 | 38 ms | 42 ms | 4% | 39% |
| GPU | 640 | 4 | 12.5 to 12.6 | 50.2 | 78 ms | 94 ms | 4% | 38% |

| Device | Model load and warm-up | Process start to ready | Peak server memory | GPU memory in use |
|---|---|---|---|---|
| CPU | 5.2 s | 7.4 s | 417 MB | - |
| GPU | 7.2 s | 10.6 s | 1187 MB | 243 MB |

**Stability:** one session at 640 on the CPU ran for 10 minutes at 20.5 FPS (12,288 frames). The median
round trip was 48.3 ms in the first minute and 48.0 ms in the last, and the bus kept one ID. One minute
dropped to 17.5 FPS for a reason not identified. Memory rose from 385 to 392 MB in the first three
minutes, then stayed level. Over 20 abruptly dropped connections it grew 1.6%.

**Choosing an input size.** On the CPU, 320 is about 40% faster than 640 in the browser, but smaller input
usually misses small or distant vehicles. How much is unknown until there is labelled footage, so 640
stays the default. On the GPU, input size made almost no difference; why was not investigated.

**Limits of these numbers:** the simulated camera produced large JPEGs (about 138 KB), the frames had
only one vehicle, and test clients shared the machine with the server. No phone or real network was
involved. GPU memory was read for the whole GPU, not the server alone.

Evidence: [`docs/evidence/`](../evidence/), files starting `phase-01-`.

## Acceptance criteria results

| Criterion | Result | Evidence |
|---|---|---|
| Live camera streaming works from the browser | **Pass with a synthetic camera; a physical camera is untested** | `live.spec`, `switching.spec` |
| Vehicles are displayed with aligned boxes | Pass on synthetic input: within 1.5% of the model's position at 5 screen sizes | `alignment.spec` |
| Temporary tracking IDs are displayed | Pass | `live.spec` |
| Session isolation is verified | Pass | `test_two_sessions_have_separate_ids`, `live.spec` two visitors |
| Disconnecting releases resources | Pass | `test_registry.py`, `test_stream.py`, memory cycles above |
| Performance measurements are recorded | Pass | Section above |
| Existing and new tests pass | Pass locally; CI has never run | Section above |
| Documentation is updated | Pass | Link check |
| No raw traffic footage is stored | Pass | `test_frames_and_tokens_are_never_logged_or_written` |
| Accuracy on real traffic | **Unvalidated** | Needs labelled footage |

Requirement by requirement: [traceability matrix](../TRACEABILITY.md).

## Security and privacy findings

- Frames are held in memory only. Tests check that frames, tokens and client addresses are not logged.
- Access checks, wrong origins, oversized frames, decompression bombs and message floods are tested.
- Dependency audits: no known vulnerabilities in the frontend. The one Pillow advisory accepted in Phase
  00 still has no fix. PyTorch CPU builds cannot be audited by the tool.
- New dependency licences are compatible with AGPL-3.0; see [LICENSING.md](../LICENSING.md).
- The content security policy still allows inline scripts, which Next.js needs without extra work.
- Behind a proxy, the per-address limit would see only the proxy. Fix this before public release.

## Remaining limitations

- **Accuracy is unvalidated**, and tracking was only tested with one vehicle, with no real occlusion.
- No physical camera, phone, Safari, Firefox, Linux or remote network was tested.
- A phone cannot use the development address, because browsers require HTTPS for cameras.
- CI workflows have never run, because there is no remote repository.
- No manual screen-reader or full keyboard test was done; the automated accessibility scan passes.
- The GPU environment is not locked, and uses a different PyTorch version from the CPU one.
- There is no screen for viewing or deleting past sessions, although the API supports it.

## Phase completion status

**Complete. Approved by the owner on 2026-12-28, with the open items above.** The live camera criterion is
proven with a synthetic camera only.

## Phase 02 readiness and recommended next phase

Phase 02, counting lines and directions, can start on this base: tracked positions arrive per session
with capture times, and tracks and IDs survive short disconnections. Before it starts:

1. Try a real camera for a few minutes. This takes the owner, not code.
2. Get permission for, and record, some traffic footage. Counting can be built without it but not
   validated.
3. Commit this state, so that Phase 02 changes can be reviewed.
