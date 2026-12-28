# Phase 04 report: tracking, directional counting and regions

Date: 2026-12-29

> **Counting accuracy on real traffic is UNVALIDATED.** Counts were compared with labels on five real clips.
> The result is encouraging, but the sample is too small, and no person has checked the labels.

## Phase objective

Reliable tracking of several vehicles, directional counting across a line, and measurement inside regions.

## Repository state before changes

Four local commits, clean working tree, 299 backend, 46 frontend and 27 browser tests passing. Phases 01 and
02 had already built ByteTrack per session, ground points, finite lines, the dead band, one count per ID
and line, and directional totals. Those were kept. Regions, event IDs, a 60-second rate and
any comparison with real video were missing.

The roadmap had planned the database for Phase 04. The owner's instructions replaced it, so the database is
now Phase 05 and later phases moved by one.

## Architecture decisions

- **Regions apply after tracking**, so an ID survives a short trip outside.
- **The place of crossing must be inside a region**, not the vehicle's position before or after it.
- **Crossings are numbered** within a counting period. Totals accept only a higher number, so a repeated
  event changes nothing and no list of events is kept. Event IDs hold no vehicle ID.
- **Lines and regions are saved together**, and any change starts the counts again.

Details: [decision 0009](../adr/0009-regions-and-numbered-crossings.md). No dependency was added.

## Implemented functionality

| Task | Result |
|---|---|
| 1. Tracking | As before, plus: a change of picture size drops old tracks without reusing IDs |
| 2. Counting engine | Regions, numbered crossings with event time, and a written [policy for turning back](../COUNTING.md#turning-back) |
| 3. Regions | Up to 4 polygons of 3 to 12 points, by mouse, keyboard or (untested) touch; crossing edges, tiny areas and lines outside are refused in the browser and on the server |
| 4. Metrics | In view, inside the region, total, directions, types, last 60 s, five-minute flow and session time, each separate, in the interface and in `GET /sessions/{id}/metrics` |
| 5. Robustness | See the tests below |
| Clips | Labels, and a command that compares them with counts and lists every error |

## Files created or modified

**Created:** `docs/adr/0009-regions-and-numbered-crossings.md`, `docs/evidence/phase-04-clips-cpu.json`, `docs/evidence/phase-04-clips-gpu.json`, `docs/evidence/phase-04-live-cpu.json`, `docs/phases/PHASE-04-REPORT.md`, `frontend/e2e/region.spec.ts`, `frontend/src/components/live/region-controls.tsx`, `frontend/src/components/live/region-overlay.tsx`, `ml/evaluation/clips.json`, `ml/evaluation/evaluate_clips.py`, `ml/evaluation/labels.json`

**Changed:**

- Server: in `backend/app/`, `analytics/counting/counter.py`, `analytics/counting/geometry.py`, `analytics/traffic.py`, `api/http.py`, `api/schemas.py`, `api/stream.py`, `services/registry.py`, `tracking/tracker.py`
- Server tests: in `backend/tests/`, `test_analytics.py`, `test_counting.py`, `test_evaluation.py`, `test_geometry.py`, `test_live_counting.py`, `test_stream.py`, `test_tracker.py`
- Interface: in `frontend/`, `src/app/globals.css`, `src/hooks/use-live-session.ts`, `src/lib/` (`api.ts`, `counting.ts`, `live-client.ts`, `protocol.ts`), `src/components/live/` (`line-controls.tsx`, `line-overlay.tsx`, `live-monitor.tsx`, `traffic-counts.tsx`, `vehicle-overlay.tsx`), `tests/counting.test.ts`, `tests/live-client.test.ts`
- Tools: `.gitignore`, `ml/evaluation/matching.py`, `scripts/fetch_samples.py`
- Documents: `README.md`, and in `docs/`, `API_CONTRACT.md`, `ARCHITECTURE.md`, `COUNTING.md`, `DATA_MODEL.md`, `DEVELOPMENT.md`, `LICENSING.md`, `PRIVACY.md`, `ROADMAP.md`, `SRS.md`, `THREAT_MODEL.md`, `TRACEABILITY.md`, `adr/0008-repository-layout.md`

The Git-ignored `data/` folder has the five clips, and picture sheets for checking the labels.

## Commands executed

`pytest`, `mypy`, `ruff`, `pip-audit`, `npm test`, `npm run typecheck`, `npm run lint`, `prettier`, `npm audit`,
`npm run e2e`, `evaluate_clips.py` (CPU and GPU), `simulate_counting.py`, `benchmark_live.py`. Five clips were
downloaded from Wikimedia Commons with the owner's approval.

## Tests and actual results

| Check | Result |
|---|---|
| Backend tests | 367 passed, 0 failed (299 before) |
| Frontend unit tests | 49 passed (46 before) |
| Browser tests with the real server and model | 33 passed (27 before) |
| mypy strict, ruff, TypeScript, ESLint, Prettier | Clean |
| pip-audit, npm audit | Pass, with the Pillow advisory accepted in Phase 00. `torch` and `torchvision` cannot be audited, because of their CPU build names |
| Simulated faults from Phase 02 | Counts identical, so nothing got worse |
| CI | **Not run**: there is no remote repository |

| Requested test | Evidence |
|---|---|
| One vehicle once | `test_one_vehicle_in_each_direction`, `test_jitter_on_the_line_counts_once` |
| Stationary vehicle over many frames | `test_a_stationary_vehicle_never_counts_however_long_it_stays` |
| Opposite directions | `test_one_vehicle_in_each_direction`; `counting.spec` in the browser |
| Several vehicles at once | `test_many_vehicles_at_the_same_time` |
| Jitter around the line | `test_jitter_on_the_line_counts_once`, and the simulation |
| Crossing beyond the line's end | `test_passing_beyond_the_end_is_not_a_crossing` |
| Events delivered more than once | `test_a_crossing_delivered_again_changes_nothing`, `test_repeated_and_older_frames_change_nothing` |
| Session isolation | `test_sessions_have_separate_lines_and_totals`, `test_interleaved_sessions_do_not_share_state` |
| Region edges | `test_what_is_inside_an_l_shape`, `test_only_crossings_inside_the_region_count`, `region.spec` |
| U-turns | `test_a_u_turn_counts_the_first_crossing_only`, `test_a_u_turn_before_the_line_counts_nothing` |
| Missing IDs, track loss, frame gaps | `test_a_single_flicker_is_never_confirmed`, `test_short_occlusion_while_crossing_still_counts`, `test_a_long_gap_gives_no_unsupported_crossing` |
| Reconnection and restart | `test_counts_continue_after_a_reconnect`, `test_event_ids_are_unique_across_resets_and_reconnects`; `region.spec`, `counting.spec` |
| Invalid lines and regions | `test_invalid_lines_are_refused_and_counting_goes_on`, `test_invalid_regions_are_refused_and_counting_goes_on` |

One new test failed at first because its script was wrong: the car really did cross in the taller picture. The
corrected test was shown to fail when the protection it checks is removed.

## Comparison with labelled clips

140 crossings in 169 s of video from four places. GPU, input 640:

| Frame rate | Counted | Matched | Missed | False | Precision | Recall |
|---|---|---|---|---|---|---|
| As filmed (25 to 30) | 140 | 138 | 2 | 2 | 0.986 | 0.986 |
| **15, closest to live use on a CPU** | 134 | 132 | 8 | 2 | 0.985 | 0.943 |
| 10 | 123 | 122 | 18 | 1 | 0.992 | 0.871 |
| 5 | 61 | 59 | 81 | 2 | 0.967 | 0.421 |

- The CPU gave the same, with one more match at 15.
- **The count alone would mislead:** 140 counted against 140 labelled hides two misses and two false counts.
- **Frame rate matters most.** Below about 10 a second, the count is far too low.
- Causes of the errors: an ID change behind a lamp post, a motorcycle the model did not see at 640, a trailer
  counted as a vehicle, and a bus on a side road. A region removes the last one.
- Vans are nearly always called cars, and two of six trucks were called buses.

**Limits of this comparison.** The AI assistant that wrote this code made the labels, from still images and
before the counter had seen any clip. The SRS asks for 6 clips, 300 crossings and a second check. All clips are in
daylight, mostly on motorways seen from a bridge. The lines were placed where vehicles are clear.

All sizes and clips: [COUNTING.md](../COUNTING.md#real-clips).

## Performance measurements

i9-13900HX, Windows 11, CPU, simulated visitor, 6 s a row, 4 lines. **Speed only.**

| Input | Sessions | Phase 03 FPS each | Phase 04 FPS each | Phase 03 round trip p95 | Phase 04 round trip p95 |
|---|---|---|---|---|---|
| 320 | 1 | 30.0 | 30.0 | 23.8 ms | 28.5 ms |
| 480 | 1 | 30.0 | 30.0 | 28.0 ms | 37.6 ms |
| 640 | 1 | 27.2 | 27.3 | 49.6 ms | 45.3 ms |
| 640 | 2 | 17.2 | 16.4 | 71.7 ms | 73.1 ms |
| 640 | 4 | 8.5 | 8.4 | 136.6 ms | 148.6 ms |

There is no clear change; the differences are within this laptop's usual variation. Checking 50 vehicles against
the largest allowed setup, four regions of 12 points, took 1.2 ms a frame.

## Acceptance criteria results

| Criterion | Status | Evidence |
|---|---|---|
| Tracking per session, stable temporary IDs, expiry, reset | PASS | `test_tracker.py`, `test_registry.py` |
| No shared tracker state between clients | PASS | Isolation tests, two visitors in `live.spec` |
| Finite line, direction, dead band, turning-back policy | PASS | `test_counting.py`, [COUNTING.md](../COUNTING.md) |
| Unique crossing events that cannot count twice | PASS | Event tests |
| Regions: validation, 0 to 1 coordinates, any display size | PASS | `test_geometry.py`, `region.spec` at four sizes |
| Separate metrics with event time and rolling windows | PASS | `test_analytics.py`, `test_live_counting.py` |
| Robustness cases | PASS | Table above |
| Automated counts compared with **manually** labelled clips | **PARTIAL** | Compared, but no person has checked the labels |
| ID-switch and hidden-vehicle limits documented | PASS | [COUNTING.md](../COUNTING.md#id-changes-and-hidden-vehicles) |
| Counting accuracy | **UNVALIDATED** | Too few clips and crossings |
| Drawing a region by touch; a real touch screen; a physical camera | UNVALIDATED | Lines were tested with emulated touch, regions only with mouse and keyboard |
| CI | UNVALIDATED | Never run |

## Security and privacy findings

- Polygons are checked before use: number of points, range, crossing edges and size. Unknown fields and
  values that are not numbers are refused, and the old setup goes on counting.
- The limit for text messages rose from 4 KB to 8 KB so the largest setup fits. The message rate limit is
  unchanged.
- Memory stays bounded: 4 regions, 300 one-second buckets, and only the last event number.
- Events hold no vehicle ID. Region names and positions are not logged.
- The clips show number plates. They are Git-ignored, and `.webm` and `.ogv` files are now ignored everywhere.

## Remaining limitations and technical debt

- **Low frame rates lose vehicles**, most of all those close to the camera. The tracker still has its default settings;
  tuning needs clips other than these five.
- IDs change when a vehicle is hidden for about a second. A vehicle with a new ID can be missed, or counted
  again if it returns.
- Trailers can be counted as vehicles. Vans have no class of their own.
- A moving camera shifts the road under the lines. This is not detected. The five clips are handheld and drift
  slightly.
- Counts still live in memory only and are lost when the server restarts.

## Phase completion status

**Complete. Approved by the owner on 2026-12-29, with the limitations above.** One criterion stays PARTIAL until a
person checks the labels, and accuracy remains a separate, open gate.

## Recommended next phase

Phase 05, PostgreSQL with history and CSV, unless the owner has another plan. Before that, a check of the label
sheets in `data/label-check/` takes a few minutes and would settle the open criterion.
