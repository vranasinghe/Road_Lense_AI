# Requirement traceability

State after Phase 12. Phases 11 and 12 did not change the application. **Met** means the full SRS criterion has evidence. **Partial** names what is missing.

Browser evidence uses real inference with a **synthetic camera** in desktop Chrome, except where a real camera is named.

| ID | State | Code | Evidence | Missing |
|---|---|---|---|---|
| FR-CAM-01 | Partial | `lib/camera.ts`, `hooks/use-live-session.ts` | `live.spec`; the laptop's real camera: first result within 2 s of pressing Start | Android Chrome, iOS Safari |
| FR-CAM-02 | Partial | `live-monitor.tsx` | `switching.spec`, two fake cameras, within 3 s | A real phone's front and rear cameras |
| FR-CAM-03 | Met | `lib/problems.ts`, `lib/camera.ts` | `problems.spec` (blocked); `lib.test` (missing, in use, insecure) | |
| FR-CAM-04 | Partial | `use-live-session.ts` | `live.spec`: track ended after Stop; session closed within 1 s of leaving the page; `sync.spec`: permission withdrawn; the real camera ended after Stop | Closing the tab is not tested separately |
| FR-VID-01 | Met in desktop Chrome | `api/videos.py`, `services/videos.py`, `vision/video_decoder.py` | `test_videos.py`, `video.spec`; four real clips | Playing H.265 and AV1 depends on the visitor's browser |
| FR-VID-02 | Met | `use-video-analysis.ts`, `video-analysis.tsx` | Progress every second; `test_videos.py`, `video.spec` cancel | |
| FR-VID-03 | Met | `services/videos.py` | One clip three times: same counts; four clips equal to the evaluation's | |
| FR-DET-01 | Met | `api/stream.py`, `api/detections.py`, `vision/` | `test_real_model_through_the_live_stream`, `test_real_images.py` | Accuracy is measured only on Indian cameras; see the model card |
| FR-DET-02 | Met | `vision/types.py`, `vision/models.py`, `analytics/counting/counter.py` | `test_models.py`, `test_real_images.py`; `test_type_is_the_confidence_weighted_majority` | |
| FR-DET-03 | Met | `live-monitor.tsx`, `lib/protocol.ts` | `live.spec`, `lib.test`. The setting is never sent to the server, which counts | |
| FR-TRK-01 | Met | `tracking/tracker.py` | `test_tracker.py` | |
| FR-TRK-02 | Met | `services/registry.py`, `processor.py` | `test_two_sessions_have_separate_ids`, `test_sessions_have_separate_lines_and_totals`, `live.spec` two visitors | |
| FR-TRK-03 | Met | `tracking/tracker.py`, `repositories/history.py` | `test_new_tracker_starts_again_at_one`, `test_history_store.py`, `test_history_api.py`, `test_export.py` | |
| FR-CNT-01 | Met in desktop Chrome | `line-overlay.tsx`, `line-controls.tsx` | `counting.spec`: mouse, touch emulation, keyboard; `counting.test` | A real touch screen |
| FR-CNT-02 | Met | `analytics/counting/`, `api/stream.py` | `test_counting.py`, `test_live_counting.py`, `counting.spec` | |
| FR-CNT-03 | Met | `analytics/counting/counter.py` | `test_one_track_counts_once_per_line_even_if_it_returns`, `test_jitter_on_the_line_counts_once` | A vehicle that gets a new ID can count again or be missed, as seen in a real clip; see [COUNTING.md](COUNTING.md) |
| FR-CNT-04 | Met | `analytics/counting/geometry.py` | `test_path_meets_only_the_drawn_segment`, `test_passing_beyond_the_end_is_not_a_crossing` | |
| FR-ROI-01 | Met in desktop Chrome | `analytics/counting/geometry.py`, `region-overlay.tsx`, `region-controls.tsx` | `test_geometry.py`, `test_counting.py`, `test_live_counting.py`, `region.spec`, `counting.test` | A real touch screen |
| FR-MET-01 | Met | `live-monitor.tsx`, `traffic-counts.tsx` | `live.spec`, `counting.spec`; the screen updates twice a second and on every crossing | |
| FR-MET-02 | Met | `analytics/traffic.py`, `live-monitor.tsx` | `test_flow_needs_a_minute_and_states_its_window` | |
| FR-MET-03 | Met | `live-monitor.tsx`, `lib/stats.ts` | `frame-source.test`, `lib.test`, `live.spec` and `counting.spec` slow warnings | |
| FR-CON-01 | Partial | `analytics/congestion.py`, `conditions.tsx` | `test_congestion.py`, `test_live_traffic.py`, `conditions.spec` | Validation. A first check agreed with 2 of 6 labels ([ANALYTICS.md](ANALYTICS.md#evaluation)) |
| FR-CON-02 | Met | `analytics/congestion.py`, `conditions.tsx` | `test_congestion.py`, `conditions.spec` | |
| FR-CON-03 | Met | `analytics/features.py`, `conditions.tsx` | `test_features.py`; labels in the page | |
| FR-SPD-01 | Met on synthetic input | `analytics/speed.py`, `speed-controls.tsx` | `test_speed.py`; `conditions.spec`: a synthetic video of known speed | Reference speeds on a real road |
| FR-SPD-02 | Met | `analytics/speed.py`, `lib/conditions.ts` | `test_speed.py`, `conditions.test` | |
| FR-QUA-01 | Met | `analytics/quality.py`, `vision/stability.py`, `conditions.tsx` | `test_quality.py`, `test_live_traffic.py`, `conditions.spec` (old figures) | |
| FR-ALR-01 | Met | `analytics/alerts.py`, `conditions.tsx` | `test_alerts.py`, `conditions.spec` | |
| FR-SES-01 | Met | `api/http.py`, `api/history.py`, `components/history/` | `test_http_api.py`, `test_history_api.py`, `live.spec`, `history.spec` | |
| FR-SES-02 | Met | `registry.py`, `lib/live-client.ts` | `test_registry.py`, `test_stream.py`, `live.spec` | |
| FR-SES-03 | Met | `api/http.py` | `test_another_workspace_gets_404`, `test_sessions_have_separate_lines_and_totals` (metrics), `test_history_api.py` (each history path) | Repeat for each new endpoint |
| FR-EVL-01 | Met for detection | `ml/evaluation/evaluate_detector.py`, `detection_metrics.py` | `test_detection_metrics.py`; `phase-08-test.json` has the dataset digest, model hashes and sample sizes | Counting and congestion labels are unchecked |
| FR-EVL-02 | Met | `api/http.py`, `live-monitor.tsx` | `test_model_reports_no_evaluation`, `test_the_chosen_version_runs_and_its_measured_result_is_public`; header text | |
| FR-MDL-01 | Met | `core/config.py`, `api/app.py`, `vision/models.json` | `test_model_selection.py`; tried with a real server | |
| FR-MDL-02 | Met | `ml/evaluation/promote.py`, `promotion.json` | `test_only_every_rule_and_the_owner_together_approve`, `test_detection_metrics.py`, `test_model_selection.py`; both trained models were refused | |
| FR-DEM-01 | Partial | `infrastructure/`, `video-analysis.tsx` | HTTPS and a live session on `https://localhost`, `phase-09-deploy.json`; sample video in three browsers, `about.spec` | A public address; hosting is deferred |
| FR-DEM-02 | Met | `registry.py`, `api/guard.py` | `test_server_full`, `test_guard.py`, `live.spec` third visitor | |
| FR-DEM-03 | Partial | `app-footer.tsx`, `core/production.py` | `about.spec` on every page; production refuses to start without a commit | The link opened from a deployed version |
| NFR-PER-01 | Met | | 20.5 FPS over 10 minutes with a simulated visitor; 15.8 in Chrome over 12 s | In poor light the camera itself can fall below 10 |
| NFR-PER-02 | Met | | 103 ms at the 95th percentile, CPU, 640, measured again in Phase 05 from the camera's own time | A phone over a real network |
| NFR-PER-03 | Met | `api/stream.py`, `lib/live-client.ts` | Median round trip 48.3 ms in the first minute and 48.0 in the tenth; `test_stream.py` | |
| NFR-REL-01 | Met | `registry.py` | 20 dropped connections: no trackers left, memory grew 1.6% | |
| FR-HIS-01 | Met | `repositories/reads.py`, `components/history/` | `test_history_store.py`, `test_history_api.py`, `history.spec` | |
| FR-HIS-02 | Met | `repositories/reads.py`, `series-charts.tsx` | `test_history_store.py`, `history.spec` | |
| FR-EXP-01 | Met | `services/export.py` | `test_export.py`, `history.spec` | Not opened in Excel itself |
| FR-LBL-01 | Met | `services/sample.py`, `components/history/` | `test_history_api.py`, `test_export.py`, `history.spec` | |
| NFR-PER-05 | Met on the development computer | `repositories/reads.py` | Slowest 95th percentile 42.1 ms, `phase-07-history-cpu.json` | Repeat on the host |
| NFR-REL-02 | Met | `services/recorder.py` | Killed container: 8 of 373 frames lost, `phase-09-stack.json`; `test_history_store.py` | |
| NFR-PRI-02 | Met | `services/recorder.py`, `infrastructure/postgres/backup.sh` | `test_history_store.py`; `phase-10-stack.json`: no vehicle numbers in backups, and deleted sessions stay deleted after a restore | |
| NFR-SEC-01 | Met | `services/frames.py`, `services/videos.py` | `test_frames.py`, `test_stream.py`, `test_server.py`, `test_videos.py` | |
| NFR-SEC-02 | Met, with dated exceptions | `.github/workflows/ci.yml`, `.trivyignore.yaml` | pip-audit, npm audit and Trivy; [VULNERABILITIES.md](security/VULNERABILITIES.md) | Four flaws without a fix |
| NFR-PRI-01 | Met | `services/videos.py` | `test_frames_and_tokens_are_never_logged_or_written`, `test_server.py`, `test_videos.py`; no file left after each measured run | |
| NFR-ACC-01 | Partial | `live-monitor.tsx` | axe finds nothing in light and dark | Manual keyboard and screen-reader pass |
| NFR-RSP-01 | Met for all three screens | `live-monitor.tsx` | `alignment.spec` from 360 px, no sideways scrolling | |
| NFR-CMP-01 | Met, except on phones | `backend/Dockerfile`, `.github/workflows/ci.yml` | Linux containers: `phase-09-stack.json`; Chromium, Firefox and WebKit | Real phones and Safari |
| NFR-MNT-01 | Met | `analytics/counting/`, `analytics/` | Strict mypy, TypeScript, lint; `test_layers.py` | |
| NFR-OBS-01 | Met | `core/metrics.py`, `core/logging.py`, `infrastructure/monitor.py` | `test_guard.py`, `test_operations.py`, `check_stack.py` | |

**Blocked:** NFR-PER-04, speed on the chosen host, because no host was rented. In a container with 2 processors of the development computer it was 25 frames a second ([BENCHMARKS.md](BENCHMARKS.md)).

## Evaluation methodology (section 6 of the SRS)

| Rule | State | Where | Checked by |
|---|---|---|---|
| Source, licence, permission recorded | Ready, no data | `ml/datasets/recordings.py` | `test_recordings.py` |
| Split by site, before tuning | Ready, no data | `recordings.py assign`, `freeze` | `test_whole_places_are_assigned_once_and_the_test_set_comes_first`, `test_one_road_under_two_test_codes_stops_the_freezing` |
| Files from CVAT are read correctly | Met for the formats | `ml/datasets/annotations.py`, `scripts/check_cvat.py` | `phase-12-cvat.json` |
| Labels checked by a second person | Ready, no labels | `ml/evaluation/agreement.py` | `test_two_people_and_their_boxes`, `..._crossings` |
| Detection for each class | India only | `ml/evaluation/evaluate_recordings.py` | `phase-11-rehearsal.json` |
| HOTA, IDF1, identity switches | Ready, no labelled tracks | `ml/evaluation/tracking_metrics.py` | `phase-11-trackeval.json` |
| Counting: 0.90, 0.90, 10%, type 0.75 | **Unvalidated** | `evaluate_recordings.py counting` | `test_the_counting_requirement_is_the_one_of_the_specification` |
| Congestion, speed | **Unvalidated** | [Plan](EVALUATION_PLAN.md#what-to-measure) | No labels, no reference |
