# Phase 06 report: traffic conditions

Date: 2026-12-29

> **Congestion levels and speeds are UNVALIDATED.** The formulas are tested. In a first check on real clips, the
> congestion estimate agreed with only **2 of 6** labels, and its wrong levels were all too low. No reference speed on a real
> road exists.

## Phase objective

Turn the results of computer vision into meaningful, explainable traffic intelligence.

## Repository state before changes

Phases 00 to 05 committed locally, clean working tree, 413 backend, 83 frontend unit and 47 browser tests passing.
Congestion and speed were placeholders that always said "not available".

This phase replaces the planned database phase, so later numbers move: **07** is now the database, history and CSV,
**08** evaluation, and **09** security, deployment and the public demo. The requirements had said that
congestion and speed stay hidden until validated. The owner's instructions ask for them now, so they are shown, always
labelled as untested estimates.

## Architecture decisions

All are in [decision 0012](../adr/0012-explainable-traffic-conditions.md); formulas and biases are in [ANALYTICS.md](../ANALYTICS.md).

- Congestion is a sum of three visible factors, not a trained model.
- Movement is compared with each vehicle's own size on screen, so near and far vehicles can be judged together.
- Speed uses two counting lines and one measured distance, not a homography.
- Every level and speed can be withheld, with a reason.
- One implementation serves live video, uploads and evaluation.

No dependency was added.

## Implemented functionality

| Task | Result |
|---|---|
| 1. Measurements | Flow by direction, type distribution, crossings in 60 s, vehicles in the region, share covered (overlaps count once), relative motion, standing share, time in the region, queue. Labelled "Measured in the picture" |
| 2. Congestion | Five levels or "Insufficient data" with a reason. Adjustable thresholds, weights and timing; 30 s smoothing; at least 15 s of observation; each factor's points shown. The vehicle count alone cannot raise it |
| 3. Speed | Average only. Frame times, interpolated; bad calibrations refused; implausible or badly timed vehicles left out; no unit of any kind without a calibration |
| 4. Data quality | Too few frames, low rate, camera moving, moved or drifted, failed and unstable detection, missing calibration or region, old figures |
| 5. Alerts | In the page. Level and duration adjustable; one per episode |
| 6. Evaluation | Six labelled windows, a scoring script, and a check that refuses to compare trained models without enough labels |

## Problems found and fixed on the way

- The camera check reported a lost view when two lorries hid the background. It now compares the visible background
  before deciding.
- Three of the five clips are filmed by hand and drift by 3 to 10% of the picture. Blocking congestion for that would
  have left almost no results, so drift now blocks only speed.
- Leaving out the fastest vehicles for poor timing would have lowered the average speed. When more than 30% are left
  out, no average is shown.

## Files created or modified

**Created:** `backend/app/analytics/alerts.py`, `backend/app/analytics/congestion.py`, `backend/app/analytics/features.py`, `backend/app/analytics/intelligence.py`, `backend/app/analytics/quality.py`, `backend/app/analytics/speed.py`, `backend/app/vision/stability.py`, `backend/tests/test_alerts.py`, `backend/tests/test_congestion.py`, `backend/tests/test_congestion_evaluation.py`, `backend/tests/test_features.py`, `backend/tests/test_live_traffic.py`, `backend/tests/test_quality.py`, `backend/tests/test_speed.py`, `docs/ANALYTICS.md`, `docs/adr/0012-explainable-traffic-conditions.md`, `docs/evidence/phase-06-browser-cpu.json`, `docs/evidence/phase-06-congestion-gpu.json`, `docs/evidence/phase-06-live-cpu.json`, `docs/evidence/phase-06-reconnect-memory.json`, `docs/phases/PHASE-06-REPORT.md`, `frontend/e2e/conditions.spec.ts`, `frontend/src/components/live/conditions.tsx`, `frontend/src/components/live/speed-controls.tsx`, `frontend/src/lib/conditions.ts`, `frontend/tests/conditions.test.ts`, `ml/evaluation/congestion_labels.json`, `ml/evaluation/evaluate_congestion.py`

**Changed:** `.env.example`, `README.md`, `backend/app/analytics/counting/counter.py`, `backend/app/analytics/traffic.py`, `backend/app/api/app.py`, `backend/app/api/http.py`, `backend/app/api/schemas.py`, `backend/app/api/stream.py`, `backend/app/core/config.py`, `backend/app/services/processor.py`, `backend/app/services/registry.py`, `backend/app/services/videos.py`, `backend/app/vision/types.py`, `backend/tests/test_analytics.py`, `backend/tests/test_counting.py`, `backend/tests/test_live_counting.py`, `docs/API_CONTRACT.md`, `docs/ARCHITECTURE.md`, `docs/DATA_MODEL.md`, `docs/DEVELOPMENT.md`, `docs/PRIVACY.md`, `docs/ROADMAP.md`, `docs/SRS.md`, `docs/THREAT_MODEL.md`, `docs/TRACEABILITY.md`, `docs/adr/0008-repository-layout.md`, `frontend/e2e/camera.ts`, `frontend/e2e/global-setup.ts`, `frontend/e2e/live.spec.ts`, `frontend/src/components/live/live-monitor.tsx`, `frontend/src/components/live/traffic-counts.tsx`, `frontend/src/components/video/video-analysis.tsx`, `frontend/src/hooks/use-live-session.ts`, `frontend/src/hooks/use-video-analysis.ts`, `frontend/src/lib/api.ts`, `frontend/src/lib/counting.ts`, `frontend/src/lib/live-client.ts`, `frontend/src/lib/protocol.ts`, `frontend/tests/counting.test.ts`, `frontend/tests/live-client.test.ts`, `scripts/benchmark_live.py`, `scripts/make_e2e_camera.py`

## Commands executed

`pytest`, `mypy`, `ruff`, `pip-audit`, `vitest`, `tsc`, `eslint`, `prettier`, `npm audit`, `npm run e2e`, `next build`,
`evaluate_congestion.py` and `evaluate_clips.py` (GPU), `benchmark_live.py`, `measure.mjs`. Nothing was downloaded or pushed.

## Tests and actual results

| Check | Result |
|---|---|
| Backend tests | 615 passed, 0 failed (413 before) |
| Frontend unit tests | 97 passed (83 before) |
| Browser tests with the real server and model | 52 in all (47 before). The full run had 51 passed and 1 failed; see below. After the fix, all 9 tests in that file passed |
| mypy strict, ruff, TypeScript, ESLint, Prettier | Clean |
| pip-audit, npm audit | Pass, with the Pillow advisory accepted in Phase 00. `torch` and `torchvision` cannot be audited, because of their CPU build names |
| Counting on the five labelled clips | Unchanged: 138 of 140 crossings matched |
| CI | **Not run**: there is no remote repository |

**The failed browser test** still required that the page never mentions congestion, which this phase changes on purpose.
It now checks that no level, speed or rate is claimed without the data for it. Only that test file was run again.

**Speed, SYNTHETIC video.** A bus moves at exactly 90 km/h for the distance entered. Through the real model, tracker
and upload page, the average was between 85 and 95 km/h, which the test requires; a direct run gave 90.5. This proves the
timing and arithmetic, not accuracy on a road.

**Queue, SYNTHETIC camera.** Six standing buses gave a heavy or severe level, one alert, and no second one.

**Congestion on real clips.** Six windows, four places. Labelled by the AI assistant that wrote the estimator, from still
pictures, before it ran on them; not checked by a person.

| Result | Windows |
|---|---|
| Same level | 2 of 6 |
| One level too low | 2 |
| Two levels too low | 1 |
| No level given | 1 |

Dense traffic that keeps moving scores as free flow. No window was labelled heavy or severe, so those levels were never
tested on real video. The settings were not changed after seeing this.

**Trained models: none.** Logistic Regression, Random Forest and XGBoost were **not trained or compared**. There are 6 of
100 needed windows, 4 of 5 places, 1 of 2 labellers, and too few windows of every level.

## Performance measurements

i9-13900HX, Windows 11, CPU, localhost, with a region, four lines and a speed calibration. **Speed only.**

| Simulated visitors at 640 | FPS each | Round trip p95 | Phase 05 |
|---|---|---|---|
| 1 | 21.8 | 51.3 ms | 22.5, 53.1 ms |
| 2 | 12.3 | 94.9 ms | 12.8 to 13.0, 89.2 ms |
| 4 | 6.5 | 168.5 ms | 6.5 to 6.7, 161.1 ms |

| Chrome, SYNTHETIC camera, 12 s each | FPS | Camera to screen, median | 95th percentile |
|---|---|---|---|
| 320 | 22.8 | 60.1 ms | 86.1 ms |
| 480 | 17.7 | 78.4 ms | 92.1 ms |
| 640 | 14.4 | 90.5 ms | 108.9 ms |

The new calculations take 0.03 to 0.1 ms per frame (median by clip), and the camera check about 6 to 11 ms once a second.

**Leaks.** Twelve dropped and resumed connections: memory grew 1.4% (383 to 389 MB).

## Acceptance criteria results

The instructions listed tasks, not separate criteria. Each is judged here.

| Criterion | Status | Evidence |
|---|---|---|
| All listed measurements | PASS | `test_features.py`, `test_analytics.py`, `conditions.spec` |
| Picture and road measurements kept apart | PASS | Page labels, API descriptions, ANALYTICS.md |
| Overlapping boxes not counted twice | PASS | `test_features.py` |
| Perspective and occlusion bias documented | PASS | [ANALYTICS.md](../ANALYTICS.md#known-biases) |
| Six congestion states, thresholds, smoothing, minimum observation, factors | PASS | `test_congestion.py`, `conditions.spec` |
| Not decided from vehicle count alone | PASS | `test_congestion.py` |
| **Congestion levels are right on real traffic** | **UNVALIDATED** | 2 of 6 on a set far too small to judge |
| Speed: calibration, frame timing, rejections, never from pixels alone | PASS | `test_speed.py`, `conditions.spec` |
| **Speed is right on a real road** | **UNVALIDATED** | No reference speeds |
| Homography | DEFERRED | The instructions allowed either method |
| Data-quality problems detected and shown | PASS | `test_quality.py`, `test_live_traffic.py`, `conditions.spec` |
| Alerts: adjustable, confirmed over time, not repeated | PASS | `test_alerts.py`, `conditions.spec` |
| Rule-based estimator evaluated on manually annotated clips | PARTIAL | Done, but with 6 windows and one AI labeller |
| Trained models compared without leakage | DEFERRED | Not enough labels; the script refuses |
| Formulas, edge cases and state changes tested | PASS | 202 new backend tests |
| CI | UNVALIDATED | Never run |

## Security and privacy findings

- The camera check keeps a small grey copy of a frame in memory, replaced about once a minute and dropped with the
  session. It is never written or sent.
- Conditions and alerts contain no vehicle ID, and no single vehicle's speed is shown or sent.
- New settings are strictly checked, unknown fields are refused, and records, alerts and waiting vehicles are bounded.
- **The main new risk is that an estimate is taken for a fact.** The page and API label it, and enforcement stays out of scope.
- Limits are still for the whole server, not per address. This must be solved before public release.

## Remaining limitations and technical debt

- **Congestion probably reads too low for dense moving traffic.** Only more labels can show how to correct it.
- Hidden vehicles lower the estimate exactly when congestion is worst.
- Nobody can check in software whether the entered distance is true.
- The camera check can say "cannot tell" on views with little still background.
- Congestion needs a region; results depend on how it is drawn.
- Everything is in memory until the database phase.
- Still open from before: labels unchecked by a person, no phone tried, CI never run, the decoder's memory limit.

## Phase completion status

**Complete. Approved by the owner on 2026-12-29**, with the unvalidated and deferred items above.

## Recommended next phase

Phase 07, the database with history and CSV. In parallel, the most useful thing is **footage of congested traffic and
labels from two people**: without it, neither the rules nor a trained model can be judged.
