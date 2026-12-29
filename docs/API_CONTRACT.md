# API contract

Status: the rows marked **built** and the live WebSocket exist. The rest is planned. For built
HTTP endpoints, the generated OpenAPI file (`/openapi.json`, in development only) is the source of truth.

## Conventions

- JSON in `snake_case`; times in ISO 8601 UTC; coordinates from 0 to 1 from the top left.
- Send `Authorization: Bearer <workspace token>` except where marked public. Never put it in a URL.
- Errors use `application/problem+json`: `type`, `title`, `status`, `detail`, `code`.
- Another workspace's resource returns 404, not 403.

## HTTP

| Method and path | Purpose | Success | Main errors |
|---|---|---|---|
| `GET /health/live` | Process is up (public, **built**) | 200 | |
| `GET /health/ready` | Model is loaded, with its version; if not, a `reason`. `unavailable_model` names a chosen version that could not be loaded, when the baseline runs instead. `history` is `available`, `unavailable` or `off` (public, **built**) | 200 | 503 |
| `GET /metrics` | Prometheus format. Exists only with `ROADLENS_METRICS_TOKEN`, which must be the bearer token (**built**) | 200 | 401, 404 |
| `GET /api/v1/about` | `version`, `commit`, `source_url`, `host_notice` (who hosts the server; empty on your own computer), `max_live_sessions`, `live_time_limit_s` (0 is none) (public, **built**) | 200 | |
| `GET /api/v1/model` | Name, version, checksum, source, training dataset, licence, device, class map, and evaluation or `null` (public, **built**) | 200 | 503 |
| `POST /api/v1/workspaces` | Create an anonymous workspace; token shown once (public, **built**) | 201 | 429 |
| `DELETE /api/v1/workspaces/current` | Delete everything in it, including saved history (**built**) | 204 | 503 |
| `POST /api/v1/detections` | Detect vehicles in one image; for development and tests (**built**) | 200 | 401, 408, 413, 415, 422, 429, 500, 503 |
| `POST /api/v1/sessions` | Create a session (**built**) | 201 | 401, 422 |
| `GET /api/v1/sessions` | Sessions in memory, newest first, 100 at most (**built**). For saved ones, see [History](#history-built) | 200 | |
| `GET /api/v1/sessions/{id}` | Details and status (**built**) | 200 | 404 |
| `DELETE /api/v1/sessions/{id}` | Delete it, including saved history (**built**) | 204 | 404, 409 if running, 503 |
| `POST /api/v1/sessions/{id}/end` | End a camera session, sent when its page closes. Repeating it is harmless (**built**) | 204 | 404 |
| `POST /api/v1/sessions/{id}/video` | Send a video file and queue it (**built**) | 202 | 404, 408, 409, 413, 415, 422, 429, 503 |
| `GET /api/v1/sessions/{id}/video` | Its progress and counts so far (**built**) | 200 | 404, 409 |
| `POST /api/v1/sessions/{id}/cancel` | Stop a queued or running video and delete the file (**built**) | 202 | 404, 409 |
| `GET /api/v1/sessions/{id}/metrics` | Totals and minutes (**built**) | 200 | 404 |

**Detect vehicles in one image.** The body is the image file itself (JPEG, PNG or WebP), with its
`Content-Type`. Nothing is stored. Optional query parameters:

| Parameter | Meaning |
|---|---|
| `frame_id` | 1 to 64 letters, digits, `.`, `_` or `-`. A random one is made if absent |
| `captured_at` | When the image was taken, ISO 8601 with a time zone. `null` in the result if absent |
| `confidence` | 0.05 to 0.95; default 0.25 (`ROADLENS_IMAGE_CONFIDENCE`) |
| `classes` | Return only these; repeat it for several |
| `image_size` | 320, 480, 640, 960 or 1280; default 640 |

```json
{
  "frame_id": "cam-1.42", "captured_at": "2026-12-29T08:00:00Z",
  "model_version": "yolo26n-v8.4.0", "device": "cpu",
  "width": 1565, "height": 895, "image_size": 640, "confidence_threshold": 0.25,
  "times_ms": {"decode": 8.4, "preprocess": 0.9, "inference": 30.8, "postprocess": 0.9, "total": 41.0},
  "detections": [{
    "frame_id": "cam-1.42", "class_id": 3, "class_name": "motorcycle", "confidence": 0.4061,
    "box": [0.729, 0.79459, 0.76664, 0.90018],
    "captured_at": "2026-12-29T08:00:00Z", "model_version": "yolo26n-v8.4.0"
  }]
}
```

`box` is left, top, right, bottom of the **upright** image, as image viewers show it; `width` and `height`
are of that image too. `class_id` is the model's own number. `confidence` is a score, not accuracy: see
[DETECTION.md](DETECTION.md). An image without vehicles gives 200 and an empty list.

| Status and `code` | Meaning |
|---|---|
| 413 `image_too_large` | Over 8 MB |
| 415 `unsupported_image` | Not JPEG, PNG or WebP, or it is animated or has more than 8 bits per channel |
| 422 `bad_image` | Damaged or incomplete |
| 422 `bad_dimensions` | A side is under 32 or over 4096 px |
| 429 | Another image is being processed; there is one place, shared by everyone |
| 500 `inference_failed` | The model failed on this image; the next one can work |

`ROADLENS_IMAGE_ENDPOINT=false` removes the endpoint. Do that on a public server.

**Create a session.** Accepts `name`, `source` (`camera`), `image_size` (320, 480 or 640, default 640)
`lines` (0 to 4) and `regions` (0 to 4). Both default to none. Without lines nothing is counted; without
regions the whole picture is used. Unknown fields are rejected.

```json
{
  "name": "Morning survey",
  "source": "camera",
  "image_size": 640,
  "lines": [{
    "name": "Main road",
    "a": {"x": 0.1, "y": 0.6}, "b": {"x": 0.9, "y": 0.6},
    "forward_name": "Toward town", "reverse_name": "Away from town"
  }],
  "regions": [{
    "name": "Main road",
    "points": [{"x": 0, "y": 0.3}, {"x": 1, "y": 0.3}, {"x": 1, "y": 1}, {"x": 0, "y": 1}]
  }]
}
```

Clients may send `source` as `camera` (the default) or `upload`; only the server creates `synthetic`.
`max_fps`, 1 to 30 and 30 by default, is the most frames analysed per second: of real time for a camera, of
video time for a file. A camera session cannot take a file, and an upload session cannot go live.

**Forward** means crossing from the left of the line to its right, when looking from `a` to `b` on
screen. In the example, forward is toward the bottom of the picture. The default names are Direction A
(forward) and Direction B (reverse). A line is refused if a coordinate is outside 0 to 1, it is shorter
than 0.05, or both directions have the same name. A region is refused if its edges cross or touch, it is
smaller than 0.002 of the picture, or a line lies outside every region. The rules are in [COUNTING.md](COUNTING.md).

**Speed and alerts** are optional. `speed` names two of the `lines` by position, from 0, and the distance between them on the
road. `alerts` sets the lowest level that raises one (`light`, `moderate`, `heavy`, `severe`, or `null` for none)
and for how long it must last, 5 to 600 s.

```json
{"speed": {"first": 0, "second": 1, "distance_m": 24.5}, "alerts": {"level": "heavy", "confirm_s": 30}}
```

**Traffic conditions** (`traffic`) appear in the metrics, in every full counting state, and in a `result` about twice a
second; there, `null` means no change. Meanings, limits and codes are in [ANALYTICS.md](ANALYTICS.md).

```json
{
  "captured_ms": 61000,
  "now": {"vehicles": 6, "measured": 5, "stopped": 4, "occupancy": 0.31, "relative_motion": 0.22},
  "dwell": {"current_median_ms": 21500, "current_longest_ms": 40200, "completed_median_ms": 18900, "completed": 9},
  "queue": {"vehicles": 4, "extent": 0.42},
  "congestion": {
    "level": "heavy", "reason": null, "score": 72.3, "support": 1.0,
    "factors": [
      {"name": "occupancy", "value": 0.31, "scaled": 0.578, "weight": 0.3, "points": 17.3},
      {"name": "stopped_ratio", "value": 0.62, "scaled": 0.775, "weight": 0.4, "points": 31.0},
      {"name": "relative_motion", "value": 0.28, "scaled": 0.8, "weight": 0.3, "points": 24.0}
    ],
    "observed_ms": 30000, "since_ms": 42500, "validated": false
  },
  "speed": {
    "average_kmh": null, "reason": "not_enough_vehicles", "vehicles": 3, "rejected_timing": 0,
    "rejected_implausible": 0, "calibration": {"first": 0, "second": 1, "distance_m": 24.5}, "validated": false
  },
  "quality": {"issues": [], "fps": 15.2, "failed_share": 0.0, "missed_share": 0.04, "camera_shift": 0.001},
  "alerts": {
    "settings": {"level": "heavy", "confirm_s": 30}, "confirming_since_ms": 42500, "items": []
  }
}
```

An item in `alerts.items` has `alert_id`, `raised_ms`, `began_ms`, `peak`, `ended_ms` and `end_reason`
(`recovered`, `data_lost` or `settings_changed`; `null` while it lasts).

**Metrics**

```json
{
  "source": "camera", "revision": 1, "lines": [], "regions": [],
  "duration_ms": 61200, "observed_ms": 61200, "age_ms": 120, "stale": false,
  "total": 9,
  "totals": [{"line": 0, "direction": "forward", "vehicle_class": "car", "count": 9}],
  "current": {"visible": 5, "in_region": 3},
  "by_direction": {"forward": 9, "reverse": 0},
  "by_class": {"bicycle": 0, "car": 9, "motorcycle": 0, "bus": 0, "truck": 0, "three_wheeler": 0, "van": 0},
  "uncertain_types": 0, "earlier_crossings": 0,
  "minutes": [{
    "minute": 0, "observed_ms": 60000, "processed_frames": 610,
    "average_visible": 3.2, "max_visible": 7,
    "crossings": [{"line": 0, "direction": "forward", "vehicle_class": "car", "count": 9}]
  }],
  "flow": {"value": 529.4, "per_minute": 8.82, "by_direction": {"forward": 529.4, "reverse": 0}, "window_ms": 61200, "reason": null},
  "rate": {"per_minute": 9.0, "crossings": 9, "observed_ms": 60000},
  "traffic": {}
}
```

`age_ms` is the time since the latest result, and `stale` is true after 5 s in a running session.

`current` describes the latest frame and is not a traffic count. `rate` covers the latest 60 s; its
`per_minute` is `null` until 60 s were observed. `line` is the position in `lines`, from 0. `flow.value` is crossings per hour of observed time over the
latest five minutes. It is `null` with reason `less_than_60_s_observed` or `no_counting_line`. In-memory
sessions are lost when the server restarts.

A metric that is unavailable is `null` with a reason, never zero. Unobserved minutes are absent.

**CSV columns:** `session_id, session_name, source, minute, minute_start_utc, observed_ms, line,
direction, vehicle_class, crossings, model_sha256`. For uploads `minute_start_utc` is empty, because
the recording time is unknown. Observed minutes with no crossings are written with a zero.

## Live WebSocket (built)

`/api/v1/ws/live/{session_id}`, protocol version **2**. The server refuses browser origins it does not know
(HTTP 403), and the first message must arrive within 5 s. Clients that send no `Origin` still need a token.

| From | Message | Content |
|---|---|---|
| Browser | `start` (JSON) | `{"type":"start","version":2,"token":"…"}`. Any other version closes the connection with 4400 |
| Server | `ready` (JSON) | `{"type":"ready","version":2,"session_id":"…","resumed":false,"model_version":"yolo26n-v8.4.0","next_frame_id":0,"min_captured_ms":0,"image_size":640,"max_fps":30,"max_width":1280,"max_bytes":524288,"heartbeat_ms":5000,"counting":{…}}` |
| Browser | frame (binary) | 4-byte unsigned frame ID, 8-byte float capture time in ms since start (both big-endian), then JPEG |
| Server | `result` (JSON) | Below; exactly one `result` or `frame_error` per frame |
| Server | `frame_error` (JSON) | `{"type":"frame_error","session_id":"…","frame_id":42,"code":"bad_image"}` |
| Browser | `ping` (JSON) | `{"type":"ping","sent_ms":1234.5}`, every `heartbeat_ms` |
| Server | `pong` (JSON) | `{"type":"pong","sent_ms":1234.5}`, the same value |
| Browser | `configure` (JSON) | `{"type":"configure","lines":[…],"regions":[…],"speed":null}` replaces all three and starts counting from zero. What is left out is empty |
| Browser | `alerts` (JSON) | `{"type":"alerts","level":"heavy","confirm_s":30}`. Counting goes on and `revision` stays; answered by `counting` |
| Browser | `reset` (JSON) | `{"type":"reset"}` keeps the lines and regions and starts counting from zero |
| Server | `counting` (JSON) | `{"type":"counting","session_id":"…","counting":{…}}` confirms either change |
| Server | `config_error` (JSON) | `{"type":"config_error","session_id":"…","code":"invalid_lines","detail":"lines.0.a.x: …"}`, `invalid_regions` or `invalid_speed`. The previous setup keeps counting |
| Browser | `stop` (JSON) | `{"type":"stop","dropped_frames":120}` |
| Server | `ended` (JSON) | `{"type":"ended","session_id":"…","status":"completed","duration_ms":61200,"counting":{…}}` |

```json
{
  "type": "result", "session_id": "…", "frame_id": 42, "captured_ms": 4210.5, "width": 1280, "height": 720,
  "inference_ms": 38.1, "processing_ms": 46.9,
  "vehicles": [{"id": 7, "class": "car", "confidence": 0.83, "box": [0.41, 0.52, 0.55, 0.66], "in_region": true}],
  "visible": 1, "in_region": 1,
  "duration_ms": 61200,
  "counting": {
    "revision": 1, "total": 9,
    "totals": [{"line": 0, "direction": "forward", "vehicle_class": "car", "count": 9}],
    "uncertain_types": 0, "observed_ms": 61200, "earlier_crossings": 0,
    "flow": {"value": 529.4, "per_minute": 8.82, "by_direction": {"forward": 529.4, "reverse": 0}, "window_ms": 61200, "reason": null},
    "rate": {"per_minute": 9.0, "crossings": 9, "observed_ms": 60000},
    "traffic": null,
    "minutes": [{"minute": 1, "observed_ms": 1200, "forward": 0, "reverse": 0}],
    "events": [{"event_id": "…:1:9", "captured_ms": 4210.5, "line": 0, "direction": "forward", "vehicle_class": "car", "class_share": 0.97}]
  }
}
```

**Matching.** `frame_id` and `captured_ms` are the ones sent with the frame; `width` and `height` are those of the
picture that was analysed. Detections, tracks and totals for a frame come in one message, so they can never
disagree. The page keeps the picture it sent and draws the boxes on that picture, not on newer video.

`processing_ms` runs from receiving the frame to sending the result, including any wait for other
sessions.

**Counting state.** The full form, in `ready`, `counting` and `ended`, has every minute, the `lines`, the `regions` and the `speed` setup.
In a `result` it has only the latest two minutes, plus `events`: the crossings confirmed by that frame.
Events have no vehicle ID; `event_id` is session, revision and running number. Totals are absolute, so a client that misses or repeats a message is still
right. `revision` increases on every change or reset; ignore a result with an older one. After a
reconnect, a higher `revision` than expected means that an unconfirmed change was applied.

**Compatibility.** Version 2 replaced version 1 in Phase 05: the address changed, `sequence` became `frame_id` and
`next_sequence` became `next_frame_id`. Version 1 is refused with a clear reason. Ignore unknown fields: a
new field does not change the version.

| `frame_error` code | Meaning |
|---|---|
| `bad_image` | Not a complete, decodable JPEG |
| `bad_dimensions` | A side is under 64 or over 1280 px |
| `bad_time` | Capture time is negative, not a number, or over 10¹² ms |
| `out_of_order` | Frame ID or capture time did not increase |
| `rate_limited` | More frames than the session's `max_fps`. A short burst is allowed, because networks bunch frames |
| `superseded` | A newer frame arrived while this one was waiting |
| `inference_failed` | The model failed on this frame; five in a row close the connection |

**Backpressure.** The browser keeps one frame in flight. If a client sends more, the server keeps only
the newest waiting frame and rejects the one it replaced, so no queue can form. More than 60 messages
a second closes the connection.

**Heartbeat.** Browsers cannot send WebSocket pings themselves, so `ping` finds a dead connection even when the
camera sends nothing. It does not count as activity: a session without frames still ends after 30 s.

**Client timeouts:** 10 s each for `ready`, `pong` and a result, after which the page reconnects; 2 s for `ended`.

**Reconnecting.** A dropped session keeps its tracker for 30 s. If the browser closes with code 1001
(the page was closed or left), the session ends at once and frees its slot. That code can get lost, so the page also sends `POST …/end`. A valid new connection to a running
session takes over from the old one, because after a network change the server may not yet know that the
old one is dead. Starting a new session ends the same visitor's disconnected ones.

`box` is left, top, right, bottom. Frame ID and capture time must both increase, including after a
reconnect. Every tracked vehicle at 0.1 confidence or more is sent; the browser applies the display
filter. A new vehicle appears on its second frame, once the tracker has confirmed it.

| Close code | Meaning | Browser should |
|---|---|---|
| 1000 | Finished | Show the summary |
| 4400 | Protocol broken, or too many messages | Show an error; do not retry |
| 4401 | Token missing or wrong | Create a new workspace |
| 4404 | No such session | Return to the list |
| 4408 | No frame for 30 s | Explain that the tab must stay visible |
| 4409 | Taken over by another connection, or finished | Do not retry |
| 4410 | The time for one session is over. Counts are kept | Show the summary; do not retry |
| 4413 | Message too large | Reduce quality, then retry |
| 4429 | Server full, or 32 connections already open | Show "busy" and offer the sample |
| 4430 | This visitor already has a session open | Explain; do not retry |
| 1011, 1006 | Server error, connection lost | Retry with increasing waits for 30 s |

## Uploaded video (built)

1. Create a session with `"source": "upload"` and the lines, regions and `max_fps`. These cannot change later.
2. `POST …/video` with the file itself as the body and `Content-Type` `video/mp4`, `video/quicktime` or
   `video/webm`. No file name is sent. The answer comes once the file has been received **and checked**.
3. `GET …/video` for progress, about once a second.
4. `POST …/cancel` to stop. The file is deleted before the answer. Counts so far are kept.

```json
{
  "session_id": "…", "status": "running", "stage": "analysing", "videos_ahead": null,
  "received_bytes": 5163844, "width": 1280, "height": 720, "source_fps": 30.0,
  "duration_ms": 12000.0, "position_ms": 4333.3, "max_fps": 30,
  "analysed_frames": 131, "skipped_frames": 0, "ended_early": false, "reason": null,
  "counting": {},
  "latest": {"video_ms": 4333.3, "vehicles": []}
}
```

Every time is **the file's own frame time**, not the time of processing, and `counting` has the same form as
in the live stream. Frames are analysed in order. A frame is skipped only to keep to `max_fps`, and
`skipped_frames` says how many were. `ended_early` means that the file stopped well before its stated length.
Reading progress of a session that has no video gives 409.

| `code` | Status | Meaning |
|---|---|---|
| `unsupported_video` | 415 | Not MP4, MOV or WebM with H.264, H.265, VP8, VP9 or AV1. The content decides, not the name |
| `video_too_large` | 413 | Over 100 MB, declared or received |
| `bad_video` | 422 | Damaged, incomplete or without usable frames |
| `bad_video_dimensions` | 422 | Under 64 px, or over 1920x1080 in either direction |
| `video_too_long` | 422 | Over 5 minutes |
| `upload_timeout` | 408 | Nothing for 20 s, or not finished in 10 minutes |
| `server_full` | 429 | Three videos are held already, or this workspace has one |

After the check, `reason` gives `analysis_timeout` (20 minutes), `analysis_failed`, `bad_video` or
`video_too_long`.

## History (built)

Saved sessions, which survive a server restart. Paths start with `/api/v1/history`. All need the workspace token and
answer 503 `history_unavailable` when there is no database.

| Method and path | Purpose |
|---|---|
| `GET /sessions` | List, newest first. `from`, `to`, `source`, `limit` (1 to 100), `cursor` |
| `POST /sample` | Add the invented sample session; calling it again does not add a second one |
| `GET /sessions/{id}` | Details: model, settings, and each counting period with its lines and calibration |
| `GET /sessions/{id}/summary` | Crossings, average per hour, vehicles visible, longest congestion level, quality flags |
| `GET /sessions/{id}/volume` | Crossings by interval, with directions and types |
| `GET /sessions/{id}/vehicles` | Crossings by type, with shares |
| `GET /sessions/{id}/directions` | Crossings by direction, and by line |
| `GET /sessions/{id}/congestion` | Longest level by interval, and alerts |
| `GET /sessions/{id}/export.csv` | The same intervals as CSV |

| Parameter | Rule |
|---|---|
| `from`, `to` | ISO 8601 **with an offset**; `from` is included and `to` is not. Within a session, whole minutes are used. Refused for uploads, which have no clock time |
| `interval` | `1m`, `5m` or `1h` |
| `timezone` | IANA name such as `Asia/Colombo`; `UTC` if left out |

- **`coverage: missing` with `null` counts means that nothing was counted.** Zero means that it was counted and none crossed.
  See [DATA_MODEL.md](DATA_MODEL.md#intervals-zero-and-missing).
- `synthetic: true` marks invented data, in every answer.
- Another workspace's session gives the same 404 as one that does not exist.
- Track IDs and tokens never appear.

**CSV:** UTF-8 with a byte-order mark. Missing counts are empty cells. The `data` column says
`SYNTHETIC SAMPLE, not real traffic` in every row of a sample. Text that a spreadsheet could run as a formula gets a
leading apostrophe.

| `code` | Status | Meaning |
|---|---|---|
| `history_unavailable` | 503 | No database, or it cannot be reached |
| `no_clock_time` | 422 | A date range was asked of an uploaded video |
| `range_too_long` | 422 | Over 1,500 intervals, or 50,000 in a CSV |

## Inference interface (built)

| Call | Input | Output |
|---|---|---|
| `infer(frame, image_size=None, confidence=0.1, classes=None)` | As below, with a threshold and classes | `Inference`: detections and the time of each stage |
| `VehicleDetector.detect(frame, image_size=None)` | BGR `uint8` array, height x width x 3; optional resolution | `list[Detection]`, pixel boxes, confidence 0.1 or higher; `ValueError` for a bad frame |
| `SessionTracker.update(detections, (height, width), captured_ms=None)` | One frame's detections, **including empty frames**, and its capture time | `list[TrackedVehicle]`, IDs unique within the session |

The API layer converts pixels to 0 to 1. Any replacement model must keep this interface.

## Limits

| Item | Limit |
|---|---|
| Live frame | 512 KB, 1280 px longest side, JPEG only; dimensions checked before decoding |
| Image file | 8 MB, 32 to 4096 px a side, one at a time |
| Uploaded video | 100 MB, 5 minutes, 1920x1080 in either direction |
| Lines / regions / points of a region | 0 to 4 / 0 to 4 / 3 to 12 |
| Text message | 8 KB |
| Kept per session | 24 hours of minutes; older ones are folded into `earlier_crossings`. 2,000 tracks, each forgotten 10 s after it was last seen |
| Names | 80 characters |
| Live sessions | 2, to be reset from a measurement on the host |
| Requests, for each visitor | 600 a minute, then 429 |
| New live connections, for each visitor | 60 a minute |
| Live sessions, and uploads, for each visitor | 1 of each on a public server; 429 `visitor_limit` or close code 4430 |
| Length of a live session | 10 minutes on a public server |
| Body of any request but an upload or picture | 64 KB, with a `Content-Length` |
| Open live connections | 32 |
| Videos held at once | 3 on the server, including the one being analysed; 1 per workspace |
