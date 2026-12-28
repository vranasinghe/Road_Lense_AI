# Requirement traceability

State after Phase 04. **Met** means the full SRS criterion has evidence. **Partial** names what is missing.
Requirements for later phases are listed at the end.

All browser evidence uses real inference with a **synthetic camera** in desktop Chrome.

| ID | State | Code | Evidence | Missing |
|---|---|---|---|---|
| FR-CAM-01 | Partial | `lib/camera.ts`, `hooks/use-live-session.ts` | `live.spec` | Android Chrome, iOS Safari, a physical camera |
| FR-CAM-02 | Partial | `live-monitor.tsx` | `switching.spec`, two fake cameras, within 3 s | A real phone's front and rear cameras |
| FR-CAM-03 | Met | `lib/problems.ts`, `lib/camera.ts` | `problems.spec` (blocked); `lib.test` (missing, in use, insecure) | |
| FR-CAM-04 | Partial | `use-live-session.ts` | `live.spec`: track ended after Stop; session closed within 1 s of leaving the page | Closing the tab is not tested separately |
| FR-DET-01 | Met | `api/stream.py`, `api/detections.py`, `vision/` | `test_real_model_through_the_live_stream`, `test_real_images.py` | Accuracy is unvalidated |
| FR-DET-02 | Met | `vision/types.py`, `vision/models.py`, `analytics/counting/counter.py` | `test_models.py`, `test_real_images.py`; `test_type_is_the_confidence_weighted_majority` | |
| FR-DET-03 | Met | `live-monitor.tsx`, `lib/protocol.ts` | `live.spec`, `lib.test`. The setting is never sent to the server, which counts | |
| FR-TRK-01 | Met | `tracking/tracker.py` | `test_tracker.py` | |
| FR-TRK-02 | Met | `services/registry.py`, `processor.py` | `test_two_sessions_have_separate_ids`, `test_sessions_have_separate_lines_and_totals`, `live.spec` two visitors | |
| FR-TRK-03 | Partial | `tracking/tracker.py` | `test_new_tracker_starts_again_at_one`; nothing is stored | Recheck with the database and CSV (Phase 05) |
| FR-CNT-01 | Met in desktop Chrome | `line-overlay.tsx`, `line-controls.tsx` | `counting.spec`: mouse, touch emulation, keyboard; `counting.test` | A real touch screen |
| FR-CNT-02 | Met | `analytics/counting/`, `api/stream.py` | `test_counting.py`, `test_live_counting.py`, `counting.spec` | |
| FR-CNT-03 | Met | `analytics/counting/counter.py` | `test_one_track_counts_once_per_line_even_if_it_returns`, `test_jitter_on_the_line_counts_once` | A vehicle that gets a new ID can count again or be missed, as seen in a real clip; see [COUNTING.md](COUNTING.md) |
| FR-CNT-04 | Met | `analytics/counting/geometry.py` | `test_path_meets_only_the_drawn_segment`, `test_passing_beyond_the_end_is_not_a_crossing` | |
| FR-ROI-01 | Met in desktop Chrome | `analytics/counting/geometry.py`, `region-overlay.tsx`, `region-controls.tsx` | `test_geometry.py`, `test_counting.py`, `test_live_counting.py`, `region.spec`, `counting.test` | A real touch screen |
| FR-MET-01 | Met | `live-monitor.tsx`, `traffic-counts.tsx` | `live.spec`, `counting.spec`; the screen updates twice a second and on every crossing | |
| FR-MET-02 | Met | `analytics/traffic.py`, `live-monitor.tsx` | `test_flow_needs_a_minute_and_states_its_window` | |
| FR-MET-03 | Met | `live-monitor.tsx`, `lib/stats.ts` | `frame-source.test`, `lib.test`, `live.spec` and `counting.spec` slow warnings | |
| FR-SES-01 | Partial | `api/http.py` | `test_http_api.py`, `live.spec` | No screen to view or delete sessions |
| FR-SES-02 | Met | `registry.py`, `lib/live-client.ts` | `test_registry.py`, `test_stream.py`, `live.spec` | |
| FR-SES-03 | Met | `api/http.py` | `test_another_workspace_gets_404`, `test_sessions_have_separate_lines_and_totals` (metrics) | Repeat for each new endpoint |
| FR-EVL-02 | Met | `api/http.py`, `live-monitor.tsx` | `test_model_reports_no_evaluation`; header text | |
| FR-DEM-02 | Met | `registry.py` | `test_server_full`, `live.spec` third visitor | |
| NFR-PER-01 | Met | | 20.5 FPS over 10 minutes with a simulated visitor; 15.3 in Chrome over 12 s | |
| NFR-PER-02 | Met | | 103 ms at the 95th percentile, CPU, 640 | |
| NFR-PER-03 | Met | `api/stream.py`, `lib/live-client.ts` | Median round trip 48.3 ms in the first minute and 48.0 in the tenth; `test_stream.py` | |
| NFR-REL-01 | Met | `registry.py` | 20 dropped connections: no trackers left, memory grew 1.6% | |
| NFR-SEC-01 | Met for live frames | `services/frames.py` | `test_frames.py`, `test_stream.py`, `test_server.py` | Video upload limits (Phase 06) |
| NFR-SEC-02 | Partial | `.github/workflows/` | Audits pass locally | CI has never run |
| NFR-PRI-01 | Met for live frames | | `test_frames_and_tokens_are_never_logged_or_written`, `test_server.py` | Uploads (Phase 06) |
| NFR-ACC-01 | Partial | `live-monitor.tsx` | axe finds nothing in light and dark | Manual keyboard and screen-reader pass |
| NFR-RSP-01 | Met for this screen | `live-monitor.tsx` | `alignment.spec` from 360 px, no sideways scrolling | |
| NFR-CMP-01 | Partial | | Runs on CPU | Linux and CI |
| NFR-MNT-01 | Met | `analytics/counting/`, `analytics/` | Strict mypy, TypeScript, lint; `test_layers.py` | |
| NFR-OBS-01 | Partial | `api/stream.py` | JSON events with session ID, frames and drops | A metrics endpoint |

**Not started:** FR-VID-01 to 03, FR-HIS-01 and 02, FR-EXP-01,
FR-LBL-01, FR-EVL-01, FR-DEM-01, FR-DEM-03, FR-CON-01, NFR-PER-04, NFR-PER-05, NFR-REL-02, NFR-PRI-02.
