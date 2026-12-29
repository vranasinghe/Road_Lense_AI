# Phase 05 report: real-time web monitoring and video analysis

Date: 2026-12-29

> **Accuracy on real traffic is still UNVALIDATED.** This phase connects and synchronises; it does not measure
> accuracy. No phone has been tried, and the real camera test did not look at a road.

## Phase objective

Connect the real vision pipeline to the live page with a camera and WebSockets, with results that always match
their picture, and add a separate workflow for uploaded video.

## Repository state before changes

Five local commits, clean working tree, 367 backend, 49 frontend unit and 33 browser tests passing. Camera use, a
WebSocket path, backpressure, reconnection and counting already existed. Missing were a matched picture under
the boxes, a heartbeat, the requested address and message set, rate controls, a cap on open connections, and all of
the video upload.

The roadmap had planned the database for Phase 05 and uploads for Phase 06. The owner's instructions replaced that:
uploads are now part of this phase, and the database is Phase 06. Later numbers did not change.

## Architecture decisions

- **Results are drawn on the frame they came from**, not over newer video ([0010](../adr/0010-protocol-v2-matched-frames.md)).
- **Protocol version 2** at `/api/v1/ws/live/{session_id}`. Detections, tracks and totals stay in one message, not
  three, so they cannot disagree.
- **Uploads use every frame** up to 30 per second of video, not the planned 10, because Phase 04 showed that 10
  misses 13% of crossings ([0011](../adr/0011-uploaded-video.md)).
- **The video decoder is a separate process**, and uploads give way to live sessions.

No dependency was added.

## Implemented functionality

| Task | Result |
|---|---|
| 1. Camera | Start, stop, front, rear or a named camera, resolution, a message for each failure, and release of every track. Video permission only. A withdrawn permission stops the session at once |
| 2. Communication | All requested messages; the mapping is in the [API contract](../API_CONTRACT.md#live-websocket-built). Frame IDs in every frame, result and error |
| 3. Performance | One frame in flight, newest-frame-only waiting, one inference thread, 5 to 30 FPS limit, delay measured from the camera's own time, 10 s timeouts and 30 s of reconnection |
| 4. Rendering | The analysed picture and its boxes, IDs, confidence, lines and regions appear together. They disappear after 2 s without a result |
| 5. Security | Origin and token checks, size, rate and connection limits, separate sessions, no recording |
| 6. Uploaded video | Checked before it is queued, progress each second, cancel, the file's own frame times, frames in order, skipped frames reported |

## Problems found and fixed on the way

- **Boxes were too narrow while a vehicle entered the picture.** Since Phase 01 the page had shown the tracker's
  smoothed estimate, not the model's box. On the real clips 10% of boxes overlapped the model's by less than 80%.
  The page now shows the model's box. Counting keeps the smoothed one, so counts on the clips are unchanged.
  I first widened a test's tolerance to let this pass; a screenshot showed that this was wrong.
- **An uploaded video more than halved live speed.** It now pauses for live sessions: see the measurements.
- **Cancelling on Windows left the decoder running** with the file open. Found by a test and fixed.
- **The real camera gave only 7 FPS in a dark room**, and the page blamed the analysis detail. It now measures the
  camera's own rate and says when light is the problem.

## Files created or modified

**Created:** `backend/app/api/videos.py`, `backend/app/services/videos.py`, `backend/app/vision/video_decoder.py`, `backend/tests/fixtures/README.md`, `backend/tests/fixtures/hevc.mp4`, `backend/tests/fixtures/mpeg4.mp4`, `backend/tests/fixtures/rotated.mov`, `backend/tests/fixtures/sixty.mp4`, `backend/tests/fixtures/variable-rate.mp4`, `backend/tests/test_videos.py`, `docs/adr/0010-protocol-v2-matched-frames.md`, `docs/adr/0011-uploaded-video.md`, `docs/evidence/phase-05-browser-cpu.json`, `docs/evidence/phase-05-live-cpu.json`, `docs/evidence/phase-05-real-camera.json`, `docs/evidence/phase-05-reconnect-memory.json`, `docs/evidence/phase-05-uploads-cpu.json`, `docs/evidence/phase-05-uploads-gpu.json`, `docs/phases/PHASE-05-REPORT.md`, `frontend/e2e/real-camera.mjs`, `frontend/e2e/sync.spec.ts`, `frontend/e2e/video.spec.ts`, `frontend/src/app/video/page.tsx`, `frontend/src/components/app-header.tsx`, `frontend/src/components/live/readings.tsx`, `frontend/src/components/video/video-analysis.tsx`, `frontend/src/hooks/use-video-analysis.ts`, `frontend/src/lib/video.ts`, `frontend/tests/video.test.ts`, `scripts/check_uploads.py`

**Changed:**

- Server: in `backend/app/`, `analytics/counting/counter.py`, `api/app.py`, `api/errors.py`, `api/http.py`, `api/schemas.py`, `api/stream.py`, `core/config.py`, `services/frames.py`, `services/processor.py`, `services/registry.py`, `tracking/tracker.py`, `vision/types.py`
- Server tests: in `backend/tests/`, `conftest.py`, `test_counting.py`, `test_frames.py`, `test_live_counting.py`, `test_model_inference.py`, `test_server.py`, `test_stream.py`, `test_tracker.py`
- Interface: in `frontend/`, `e2e/counting.spec.ts`, `e2e/global-setup.ts`, `e2e/live.spec.ts`, `e2e/measure.mjs`, `e2e/switching.spec.ts`, `src/components/live/line-controls.tsx`, `src/components/live/live-monitor.tsx`, `src/components/live/traffic-counts.tsx`, `src/hooks/use-live-session.ts`, `src/lib/api.ts`, `src/lib/camera.ts`, `src/lib/frame-source.ts`, `src/lib/geometry.ts`, `src/lib/live-client.ts`, `src/lib/problems.ts`, `src/lib/protocol.ts`, `src/lib/stats.ts`, `tests/frame-source.test.ts`, `tests/lib.test.ts`, `tests/live-client.test.ts`
- Documents: in `docs/`, `API_CONTRACT.md`, `ARCHITECTURE.md`, `COUNTING.md`, `DEVELOPMENT.md`, `PRIVACY.md`, `ROADMAP.md`, `SRS.md`, `THREAT_MODEL.md`, `TRACEABILITY.md`, `adr/0001-modular-monolith.md`, `adr/0008-repository-layout.md`
- Other: `.env.example`, `.gitignore`, `README.md`, `ml/evaluation/simulate_counting.py`, `scripts/benchmark_live.py`, `scripts/make_e2e_camera.py`

## Commands executed

`pytest`, `mypy`, `ruff`, `pip-audit`, `npm test`, `npm run typecheck`, `npm run lint`, `prettier`, `npm audit`,
`npm run e2e`, `next build`, `check_uploads.py` (CPU and GPU), `benchmark_live.py`, `measure.mjs`, `real-camera.mjs`.
Nothing was downloaded or pushed.

## Tests and actual results

| Check | Result |
|---|---|
| Backend tests | 413 passed, 0 failed (367 before) |
| Frontend unit tests | 83 passed (49 before) |
| Browser tests with the real server and model | 47 passed, 0 failed (33 before) |
| mypy strict, ruff, TypeScript, ESLint, Prettier | Clean |
| pip-audit, npm audit | Pass, with the Pillow advisory accepted in Phase 00. `torch` and `torchvision` cannot be audited, because of their CPU build names |
| CI | **Not run**: there is no remote repository |

**Overlay check** (`sync.spec`, SYNTHETIC camera). Answers were held back 350 ms while a bus drove past. Twenty-five
times, the picture on screen was compared with the JPEG sent under the frame ID it claimed, and the boxes with that
result. All matched, while the camera had visibly moved on. The same page was turned between portrait and
landscape at 1, 2 and 3 device pixels per CSS pixel.

**Real clips.** Uploading the four clips in accepted formats gave exactly the evaluation's counts: 28, 15, 16
and 36. The fifth is Ogg, which is not accepted.

**Real camera.** The laptop's camera at 480p and 720p: live results at the size chosen, no microphone request, and
every track ended after Stop. No picture was saved or viewed.

## Performance measurements

i9-13900HX, Windows 11, CPU, localhost, input 640 unless stated. **Speed only.**

| Chrome, SYNTHETIC camera, 12 s each | FPS | Camera to screen, median | 95th percentile |
|---|---|---|---|
| 320 | 21.6 | 61.9 ms | 84.5 ms |
| 480 | 18.3 | 78.4 ms | 96.6 ms |
| 640 | 15.8 | 84.4 ms | 102.9 ms |

| Simulated visitors at 640 | FPS each | Round trip p95 |
|---|---|---|
| 1 | 22.5 (27.3 in Phase 04) | 53.1 ms |
| 2 | 12.8 to 13.0 (16.4) | 89.2 ms |
| 4 | 6.5 to 6.7 (8.4) | 161.1 ms |

This run was about 20% slower than Phase 04's. Most of that is inference itself, which this phase does not change, so
the laptop's state is the likely cause. I did not prove it by running the old version again.

| Uploaded real clip, 11.6 s at 25 FPS | Analysis time | Live session beside it |
|---|---|---|
| Alone, CPU | 15.1 and 15.3 s | |
| Beside a live session, no priority | 29.5 s | 8.1 FPS, p95 133 ms |
| **Beside a live session, now** | 23.9 s | 16.0 FPS, p95 90 ms (alone: 22.5 FPS, 51 ms) |

**Leaks.** Twelve dropped and resumed connections: memory grew 2.8% (383 to 394 MB). After three videos: no file and no
decoder left.

## Acceptance criteria results

| Criterion | Status | Evidence |
|---|---|---|
| Actual AI results appear in the live interface | PASS | `live.spec`, `alignment.spec` with the real model; the real camera ran live, but with no vehicle in view |
| Counts change with processed crossings | PASS | `counting.spec`, `video.spec` |
| The camera stops correctly | PASS | `live.spec`, `sync.spec`, and the real camera |
| Disconnected sessions do not leak resources | PASS | Reconnect run, `test_stream.py`, `test_registry.py`, `test_videos.py` |
| Frame IDs and overlays stay synchronised | PASS | `sync.spec`, `live-client.test` |
| Processing stays bounded during overload | PASS | `sync.spec` (never more than one frame in flight), `test_stream.py`, four sessions, upload beside live |
| Uploads: bounded, checked, progress, cancel, source time, in order | PASS | `test_videos.py`, `video.spec`, real clips |
| A real desktop camera | PASS | `phase-05-real-camera.json` |
| **A phone's rear camera; Android Chrome; iOS Safari** | **UNVALIDATED** | Needs a phone and an HTTPS address. Turning was only simulated |
| A real network, with its delay and loss | UNVALIDATED | Everything ran on one computer |
| Counting accuracy | UNVALIDATED | As in Phase 04 |
| CI | UNVALIDATED | Never run |

## Security and privacy findings

- Unknown web origins, wrong tokens and other visitors' sessions are refused on both paths.
- An uploaded file gets a random name in a private folder. Its own name is never sent. It is deleted when the work
  ends for any reason, at startup and shutdown, and after an hour at most.
- The decoder accepts only listed formats and local files. **It has no memory limit** until it runs in a container.
- **Limits are for the whole server, not per address**, so one abuser could use up all connections or video places.
  This must be solved before public release.
- Live frames are never written. The matched picture stays in the page and is cleared on Stop.

## Remaining limitations and technical debt

- **Poor light lowers the camera's own rate**, here to 7 FPS, where Phase 04 showed that many vehicles are missed.
  Counting at night needs a better camera or more light.
- The live picture is as old as the shown delay, and moves at the analysed rate.
- H.265 and AV1 files can be analysed only if the visitor's browser can play them, because the line is drawn on it.
- A 5-minute video takes roughly 6 to 8 minutes on this CPU, and longer beside live sessions.
- The upload page must stay open: leaving it cancels the analysis.
- Counts still live in memory only.

## Phase completion status

**Complete. Approved by the owner on 2026-12-29**, with the unvalidated criteria above.

## Recommended next phase

Phase 06, PostgreSQL with history and CSV. Before that, trying a phone would settle the largest open question; it needs
an HTTPS address for both halves. The label sheets in `data/label-check/` are also still waiting for a person.
