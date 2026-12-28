# Phase 02 report: vehicle counting and real-time analytics

Date: 2026-12-28

> **Counting accuracy on real traffic is UNVALIDATED.** No authorized, labelled footage exists. All tests
> and measurements used scripted paths, simulated detections, or one real photo of a bus moved across a
> plain picture.

## Phase objective

Count each tracked vehicle once when it crosses a user-drawn line, by direction and type, and show live
totals per session, using the existing detection and tracking.

## Repository state before changes

| Audit item | Finding |
|---|---|
| Phase 01 approval | Recorded in the Phase 01 report |
| Location | `C:\dev\roadlens`, outside OneDrive |
| Tests | 97 backend, 31 frontend and 14 browser tests passed, matching the reported numbers |
| Git | No commits, no remote. The approved Phase 01 files (116) were **staged but not committed**, because a commit was not clearly authorized. `git diff` therefore shows Phase 02 changes to those files |
| Files that must stay out of Git | Weights, video, `.env` and keys are ignored |
| Critical failures | None |

## Architecture decisions

- [Decision 0007](../adr/0007-count-once-per-line.md): one count per track and line, with a dead band.
- **Up to four lines**, as the requirements specify (FR-CNT-01).
- **The server counts, on the event loop after inference.** Changes of lines and counting never overlap.
- **Changing a line or resetting starts from zero**, so each total describes one setup. A draft line is
  never sent to the server.
- **Totals are absolute, and carry a revision number**, so a repeated or lost message cannot change them.
- **Charts are plain HTML and CSS.** No dependency was added, in either half of the project.

The method, mathematics and limits are in [COUNTING.md](../COUNTING.md).

## Implemented functionality

- **Lines:** draw by dragging, two presses, touch or keyboard; move ends, name directions, swap, remove,
  reset. Arrows show A and B on the video. Lines are kept for the next session with the same camera.
- **Counting:** finite-segment crossing of the bottom centre of the box, dead band, one count per track
  and line, handling of gaps, repeats, turned phones and late frames. Memory is bounded.
- **Type:** confidence-weighted vote over the track. Unclear types are reported separately.
- **Analytics:** totals by direction, type and line, minutes, flow after 60 s, session and counted time.
- **Protocol:** `configure` and `reset`, confirmations, structured refusals, counting state in `ready`,
  `result` and `ended`, and `GET /sessions/{id}/metrics`. Phase 01 messages only gained fields.
- **Dashboard:** crossings kept apart from vehicles in view, type and direction bars, volume per minute
  with a table, and distinct empty, waiting, interrupted and ended states.
- **Evaluation:** the event matcher and scores, ready for labelled footage.

Congestion, speed and forecasts are not shown. The metrics endpoint gives them as `null` with a reason.

## Files created or modified

**Created (31):**

- **Backend:** `scripts/simulate_counting.py`, `src/roadlens/analytics/__init__.py`, `src/roadlens/analytics/traffic.py`, `src/roadlens/counting/__init__.py`, `src/roadlens/counting/counter.py`, `src/roadlens/counting/geometry.py`, `src/roadlens/evaluation/__init__.py`, `src/roadlens/evaluation/matching.py`, `tests/test_analytics.py`, `tests/test_counting.py`, `tests/test_evaluation.py`, `tests/test_geometry.py`, `tests/test_layers.py`, `tests/test_live_counting.py`
- **Frontend:** `e2e/counting.spec.ts`, `src/components/live/line-controls.tsx`, `src/components/live/line-overlay.tsx`, `src/components/live/traffic-counts.tsx`, `src/lib/counting.ts`, `tests/counting.test.ts`
- **Documents and evidence:** `COUNTING.md`, `adr/0007-count-once-per-line.md`, `evidence/phase-02-browser-cpu-comparison.json`, `evidence/phase-02-browser-cpu.json`, `evidence/phase-02-browser-gpu.json`, `evidence/phase-02-counting-simulation.json`, `evidence/phase-02-live-cpu.json`, `evidence/phase-02-live-gpu.json`, `evidence/phase-02-reconnect-memory.json`, `evidence/phase-02-soak-cpu.json`, `phases/PHASE-02-REPORT.md`

**Changed (37):**

- **Backend:** `.env.example`, `pyproject.toml`, `scripts/benchmark.py`, `scripts/benchmark_live.py`, `scripts/make_e2e_camera.py`, `src/roadlens/api/app.py`, `src/roadlens/api/http.py`, `src/roadlens/api/schemas.py`, `src/roadlens/api/stream.py`, `src/roadlens/config.py`, `src/roadlens/sessions/frames.py`, `src/roadlens/sessions/registry.py`, `src/roadlens/vision/tracker.py`, `src/roadlens/vision/types.py`, `tests/test_http_api.py`, `tests/test_model_inference.py`, `tests/test_stream.py`
- **Frontend:** `e2e/camera.ts`, `e2e/global-setup.ts`, `e2e/live.spec.ts`, `e2e/measure.mjs`, `src/app/globals.css`, `src/components/live/live-monitor.tsx`, `src/hooks/use-live-session.ts`, `src/lib/api.ts`, `src/lib/live-client.ts`, `src/lib/protocol.ts`, `tests/live-client.test.ts`
- **Documents and evidence:** `API_CONTRACT.md`, `ARCHITECTURE.md`, `DEVELOPMENT.md`, `PRIVACY.md`, `ROADMAP.md`, `SRS.md`, `THREAT_MODEL.md`, `TRACEABILITY.md`
- **Other:** `README.md`

Nothing was removed.

## Commands executed

`pytest`, `mypy`, `ruff`, `pip-audit`, `npm test`, `npm run typecheck`, `npm run lint`, `prettier`,
`next build`, `playwright test`, `npm audit`, `simulate_counting.py`, `benchmark_live.py` (CPU, GPU,
`--soak 600`, `--cycles 20`), `node e2e/measure.mjs` (CPU, GPU, and with and without a line), a palette
check for the chart colours, and the document link check. `git add` was used once, for the baseline.
Nothing was committed or pushed.

## Tests and actual results

| Check | Result |
|---|---|
| Backend tests | 206 passed, 0 failed (97 before this phase) |
| Frontend unit tests | 46 passed (31 before) |
| Browser tests in Chrome, with the real server and model | 27 passed (14 before), and again in three repeats (81 of 81) |
| mypy strict, ruff, TypeScript, ESLint, Prettier | Clean |
| pip-audit, npm audit | Pass, with the Pillow advisory accepted in Phase 00 |
| Document links | No broken links |
| CI workflows | **Not run** |

| Kind of evidence | What it shows | What it does not show |
|---|---|---|
| Scripted paths (`test_geometry`, `test_counting`, `test_analytics`) | The rules give exact counts | Anything about detection |
| Mocked detections through the server (`test_live_counting`) | Protocol, isolation, reconnecting, totals | Detection |
| Real model on a synthetic moving picture (`test_model_inference`, `counting.spec`) | The whole path works, with the right direction | Accuracy on a road |
| Real traffic | **Nothing yet** | |

Problems these tests found, now fixed:

- **Dragging a line end could stop halfway.** Two quick presses selected page text, and the browser then
  started its own drag. Selection is now off in the drawing area.
- A long direction name was cut off at the left edge on a phone.
- Vehicle-type bars had almost the same blue as Direction A.
- On a phone, the video could be out of sight after pressing "Draw counting line". The page now brings it
  into view. The first version of that fix crashed the page on saving; the browser tests caught it.
- A browser test failed now and then because an earlier test had left its session open. Only the test
  tool closes connections that way, so the tests were fixed, not the server.
- The first soak expected one crossing too many; the script's formula was wrong. It was fixed and the soak
  was run again.

## Counting under simulated faults

**SYNTHETIC**: 400 scripted vehicles through the real tracker and counter. The full table is in
[COUNTING.md](../COUNTING.md).

| Condition | Precision | Recall |
|---|---|---|
| 15 FPS, 1% box shake | 1.000 | 0.993 |
| 20 FPS or more | 1.000 | 1.000 |
| 12 FPS | 1.000 | 0.950 |
| 10 FPS | 1.000 | 0.880 |
| 5 FPS | 1.000 | 0.310 |
| 20% of detections missed | 1.000 | 0.978 |
| 40% of detections missed | 1.000 | 0.887 |
| Half the vehicles hidden for 0.3 to 1.5 s at the line | 0.997 | 0.785 |

Lost tracks and changed IDs are **not solved**. They mostly cause missed vehicles, seldom double counts.

## Performance measurements

i9-13900HX, RTX 4060 Laptop, Windows 11, everything on one machine. Synthetic input. Speed only.

**Counting itself** takes 0.11 ms per frame (p50; 0.18 ms p95) for 20 vehicles and four lines.

**In Chrome, with and without one line, CPU.** Six alternating runs of the same build, 12 s per size;
each cell lists all three runs:

| Input | FPS without | FPS with | Delay p95 without | Delay p95 with |
|---|---|---|---|---|
| 320 | 28.1, 28.8, 28.8 | 28.9, 28.8, 28.8 | 72, 66, 66 ms | 66, 66, 66 ms |
| 480 | 26.1, 24.3, 24.8 | 24.3, 24.5, 22.8 | 73, 79, 79 ms | 79, 79, 85 ms |
| 640 | 21.5, 23.1, 22.6 | 22.7, 22.4, 22.4 | 91, 79, 79 ms | 85, 78, 85 ms |

At 320 and 640 there is no measurable cost. At 480 the runs with a line were about 5% slower on average,
which is similar to the spread between runs.

**In Chrome, compared with Phase 01** (one run each, 12 s, one line now, none then):

| Device | Input | Phase 01 FPS | Phase 02 FPS | Phase 01 p95 | Phase 02 p95 |
|---|---|---|---|---|---|
| CPU | 320 | 21.3 | 20.7 | 80 ms | 87 ms |
| CPU | 480 | 17.5 | 18 | 95 ms | 95 ms |
| CPU | 640 | 15.3 | 14.4 | 103 ms | 111 ms |
| GPU | 320 | 24.1 | 23.3 | 79 ms | 80 ms |
| GPU | 480 | 23.4 | 22.8 | 80 ms | 79 ms |
| GPU | 640 | 23.3 | 29.8 | 80 ms | 60 ms |

**A possible regression, investigated.** The CPU run at 640 was slower than Phase 01: 14.4 against 15.3 FPS,
and 111 against 103 ms. Inference was also slower in that run (42 against 39 ms), and the counting code is
not part of inference. The alternating runs above, about ten minutes later, gave about 22 FPS both with
and without a line. So the machine's own speed varied far more than counting costs. Why was not identified;
other programs were running. **Single runs on this laptop can differ by half**, so compare only runs made
together.

**Server with simulated visitors**, four lines per session (8 s per row; 30 FPS is the ceiling):

| Device | Input | Sessions | Phase 01 FPS each | Phase 02 FPS each | Phase 01 round trip p95 | Phase 02 round trip p95 | CPU use | GPU use |
|---|---|---|---|---|---|---|---|---|
| CPU | 320 | 1 | 29.9 | 30.0 | 36 ms | 33 ms | 24% | - |
| CPU | 480 | 1 | 25.6 | 26.9 | 44 ms | 43 ms | 25% | - |
| CPU | 640 | 1 | 20.5 | 21.6 | 54 ms | 51 ms | 25% | - |
| CPU | 640 | 2 | 12.5 to 12.6 | 12.6 | 85 ms | 85 ms | 26% | - |
| CPU | 640 | 4 | 6.2 to 6.4 | 6.2 | 165 ms | 171 ms | 25% | - |
| GPU | 320 | 1 | 29.9 | 30.0 | 28 ms | 33 ms | 2% | 17% |
| GPU | 480 | 1 | 30.0 | 29.9 | 28 ms | 32 ms | 3% | 38% |
| GPU | 640 | 1 | 30.0 | 30.0 | 28 ms | 27 ms | 2% | 39% |
| GPU | 640 | 2 | 25.8 to 26.2 | 25.0 to 25.1 | 42 ms | 48 ms | 4% | 38% |
| GPU | 640 | 4 | 12.5 to 12.6 | 12.9 to 13.0 | 94 ms | 86 ms | 4% | 39% |

Peak server memory: 413 MB on the CPU (417 in Phase 01) and 1187 MB on the GPU (1187).

**Stability and exactness:** one session at 640 on the CPU ran for 10 minutes on a synthetic scene in which a
bus crosses 100 times. The server counted **100 of 100**, 50 in each direction, all as buses. It ran at 29.9
FPS. The median round trip was 25.4 ms in the first minute and 25.5 ms in the last, and memory stayed
between 387 and 391 MB. Phase 01's soak (20.5 FPS) used a different scene and a slower state of the machine,
so the two are not comparable. This shows that counting is stable, not that it is accurate on a road.

Over 20 abruptly dropped connections, memory grew 1.6%, as in Phase 01.

Evidence: [`docs/evidence/`](../evidence/), files starting `phase-02-`.

## Acceptance criteria results

| Criterion | Status | Evidence |
|---|---|---|
| Counting lines can be created, edited, reset and removed | PASS | `counting.spec`, `test_live_counting.py` |
| Lines stay aligned at every size | PASS | `counting.spec`: within 0.6% at 4 screen sizes |
| Invalid lines are refused | PASS | `test_geometry.py`, `test_live_counting.py`, `counting.spec` |
| Directional crossing detection | PASS | `test_counting.py`; `counting.spec` compares it with the movement on screen |
| Duplicate prevention | PASS for one tracking ID | `test_counting.py` |
| Effect of ID switches and lost tracks measured | PASS (simulated) | `phase-02-counting-simulation.json` |
| Totals by vehicle type | PASS | `test_live_counting.py`, `counting.spec` |
| Dashboard updates correctly | PASS | `counting.spec` |
| Total = directions = types = minutes | PASS | 40,000 random frames in `test_analytics.py`; soak; `counting.spec` |
| Session isolation | PASS | `test_sessions_have_separate_lines_and_totals` |
| Reconnecting keeps counts without repeats | PASS | `test_counts_continue_after_a_reconnect`, `counting.spec` |
| Bounded memory and cleanup | PASS | `test_counting.py`, `test_analytics.py`, memory cycles |
| Phase 01 clients and tests still work | PASS | `test_phase_01_clients_still_work`; two older tests changed, below |
| Performance documented on CPU and GPU | PASS | Section above |
| Privacy requirements | PASS | Section below |
| Documentation and traceability updated | PASS | Link check |
| Works with a physical camera, phone or other browser | UNVALIDATED | Synthetic camera in desktop Chrome only |
| Real-world counting accuracy: precision, recall, F1, count error, type and direction accuracy | **UNVALIDATED** | No footage. Method and matcher are ready |
| Region of interest (FR-ROI-01) | DEFERRED | In the roadmap for this phase, but not in the Phase 02 instructions |
| Statistics survive a server restart | DEFERRED | Phase 03, as instructed. The interface says so |
| CI | UNVALIDATED | No remote repository, so it has never run |

**Older tests that changed.** One asserted that `lines` is refused, which is no longer right; it now checks
`region`. One compared the whole `ended` message, which has new fields. The browser client's fake server
messages gained the counting state. No other check was loosened.

Requirement by requirement: [traceability matrix](../TRACEABILITY.md).

## Security and privacy findings

- Frames are still held in memory only. Totals and crossing events contain no tracking ID, and the counter
  that holds IDs is dropped when the session ends.
- Coordinates, names, number of lines and message size are checked by the server. A bad line is refused
  without ending the session; any other malformed message still closes the connection.
- Another workspace gets 404 for the metrics endpoint, and no token gets 401.
- Line and direction names are not logged. The log adds only the number of crossings.
- Capture times above 10¹² ms are refused, so time arithmetic stays exact.
- Existing frame limits, message rate and backpressure are unchanged and still tested.
- No new dependency, so licensing is unchanged.

## Remaining limitations and technical debt

- **Accuracy is unvalidated**, and the dead band (0.01) is not tuned on footage.
- **The demo target of 5 FPS (NFR-PER-04) is too low for counting.** Simulated recall there is 0.31. The
  target should be raised to at least 12, or the demo limited to one session, before a host is chosen.
- Two CPU sessions at once get about 12.5 FPS each, where fast vehicles begin to be missed. The
  interface warns below 10 FPS while counting.
- Tracker settings are ByteTrack defaults. Tuning them for low frame rates might recover many of the
  misses, but needs footage to judge.
- At analysis size 320, the model called the test bus a truck in one direction. Counting was correct.
- With several lines on a phone, labels on the video crowd each other and long names are shortened.
- Counts live in memory and end with the server.
- A steady camera is assumed and not checked.
- No physical camera, phone, Safari, Firefox or screen reader was tested. Touch was emulated.

## Phase completion status

**Complete. Approved by the owner on 2026-12-29, with the open items above.** Real-world accuracy is a separate gate and
remains open.

## Phase 03 readiness and recommended next phase

Phase 03 (PostgreSQL, history and CSV) can start on this base: minute totals already have the shape of the
[data model](../DATA_MODEL.md), contain no IDs, and past minutes never change. Before or alongside it:

1. Commit Phase 01 and Phase 02 as separate commits. The index is prepared for the first.
2. Record or obtain authorized footage. It is the only way to close the accuracy gate.
3. Try a real camera for a few minutes.
4. Decide whether the region of interest is still wanted, and when.
