# API contract

Status: the rows marked **built** and the live WebSocket exist. The rest is planned. For built
HTTP endpoints, the generated OpenAPI file (`/openapi.json`) is the source of truth.

## Conventions

- JSON in `snake_case`; times in ISO 8601 UTC; coordinates from 0 to 1 from the top left.
- Send `Authorization: Bearer <workspace token>` except where marked public. Never put it in a URL.
- Errors use `application/problem+json`: `type`, `title`, `status`, `detail`, `code`.
- Another workspace's resource returns 404, not 403.

## HTTP

| Method and path | Purpose | Success | Main errors |
|---|---|---|---|
| `GET /health/live` | Process is up (public, **built**) | 200 | |
| `GET /health/ready` | Model is loaded, with its version; if not, a `reason` (public, **built**) | 200 | 503 |
| `GET /api/v1/model` | Name, version, checksum, source, training dataset, licence, device, class map, and evaluation or `null` (public, **built**) | 200 | 503 |
| `POST /api/v1/workspaces` | Create an anonymous workspace; token shown once (public, **built**) | 201 | 429 |
| `DELETE /api/v1/workspaces/current` | Delete everything in it (**built**) | 204 | |
| `POST /api/v1/detections` | Detect vehicles in one image; for development and tests (**built**) | 200 | 401, 408, 413, 415, 422, 429, 500, 503 |
| `POST /api/v1/sessions` | Create a session (**built**) | 201 | 401, 422 |
| `GET /api/v1/sessions` | List, newest first, 100 at most (**built**; no paging, as 100 are kept) | 200 | |
| `GET /api/v1/sessions/{id}` | Details and status (**built**) | 200 | 404 |
| `DELETE /api/v1/sessions/{id}` | Delete it (**built**) | 204 | 404, 409 if running |
| `POST /api/v1/sessions/{id}/video` | Upload and queue a video | 202 | 409, 413, 415, 422, 429 |
| `POST /api/v1/sessions/{id}/cancel` | Cancel a queued or running video | 202 | 409 |
| `GET /api/v1/sessions/{id}/metrics` | Totals and minutes (**built**) | 200 | 404 |
| `GET /api/v1/sessions/{id}/export.csv` | CSV download | 200 | 404 |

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

Clients may send `camera` or `upload`; only the server creates `synthetic`.
**Forward** means crossing from the left of the line to its right, when looking from `a` to `b` on
screen. In the example, forward is toward the bottom of the picture. The default names are Direction A
(forward) and Direction B (reverse). A line is refused if a coordinate is outside 0 to 1, it is shorter
than 0.05, or both directions have the same name. A region is refused if its edges cross or touch, it is
smaller than 0.002 of the picture, or a line lies outside every region. The rules are in [COUNTING.md](COUNTING.md).

**Metrics**

```json
{
  "source": "camera", "revision": 1, "lines": [], "regions": [],
  "duration_ms": 61200, "observed_ms": 61200,
  "total": 9,
  "totals": [{"line": 0, "direction": "forward", "vehicle_class": "car", "count": 9}],
  "current": {"visible": 5, "in_region": 3},
  "by_direction": {"forward": 9, "reverse": 0},
  "by_class": {"bicycle": 0, "car": 9, "motorcycle": 0, "bus": 0, "truck": 0},
  "uncertain_types": 0, "earlier_crossings": 0,
  "minutes": [{
    "minute": 0, "observed_ms": 60000, "processed_frames": 610,
    "average_visible": 3.2, "max_visible": 7,
    "crossings": [{"line": 0, "direction": "forward", "vehicle_class": "car", "count": 9}]
  }],
  "flow": {"value": 529.4, "per_minute": 8.82, "window_ms": 61200, "reason": null},
  "rate": {"per_minute": 9.0, "crossings": 9, "observed_ms": 60000},
  "congestion": {"value": null, "reason": "not_validated"},
  "speed_kmh": {"value": null, "reason": "not_calibrated"}
}
```

`current` describes the latest frame and is not a traffic count. `rate` covers the latest 60 s; its
`per_minute` is `null` until 60 s were observed. `line` is the position in `lines`, from 0. `flow.value` is crossings per hour of observed time over the
latest five minutes. It is `null` with reason `less_than_60_s_observed` or `no_counting_line`. In-memory
sessions are lost when the server restarts.

A metric that is unavailable is `null` with a reason, never zero. Unobserved minutes are absent.

**CSV columns:** `session_id, session_name, source, minute, minute_start_utc, observed_ms, line,
direction, vehicle_class, crossings, model_sha256`. For uploads `minute_start_utc` is empty, because
the recording time is unknown. Observed minutes with no crossings are written with a zero.

## Live WebSocket (built)

`/api/v1/sessions/{id}/stream`. The server refuses browser origins it does not know (HTTP 403), and the
first message must arrive within 5 s. Clients that send no `Origin` still need a token.

| From | Message | Content |
|---|---|---|
| Browser | `start` (JSON) | `{"type":"start","version":1,"token":"…"}` |
| Server | `ready` (JSON) | `{"type":"ready","session_id":"…","resumed":false,"model_version":"yolo26n-v8.4.0","next_sequence":0,"min_captured_ms":0,"max_width":1280,"max_bytes":524288,"counting":{…}}` |
| Browser | frame (binary) | 4-byte unsigned sequence, 8-byte float capture time in ms since start (both big-endian), then JPEG |
| Server | `result` (JSON) | Below; exactly one `result` or `frame_error` per frame |
| Server | `frame_error` (JSON) | `{"type":"frame_error","session_id":"…","sequence":42,"code":"bad_image"}` |
| Browser | `configure` (JSON) | `{"type":"configure","lines":[…],"regions":[…]}` replaces both and starts counting from zero. A list left out is empty |
| Browser | `reset` (JSON) | `{"type":"reset"}` keeps the lines and regions and starts counting from zero |
| Server | `counting` (JSON) | `{"type":"counting","session_id":"…","counting":{…}}` confirms either change |
| Server | `config_error` (JSON) | `{"type":"config_error","session_id":"…","code":"invalid_lines","detail":"lines.0.a.x: …"}`, or `invalid_regions`. The previous setup keeps counting |
| Browser | `stop` (JSON) | `{"type":"stop","dropped_frames":120}` |
| Server | `ended` (JSON) | `{"type":"ended","session_id":"…","status":"completed","duration_ms":61200,"counting":{…}}` |

```json
{
  "type": "result", "session_id": "…", "sequence": 42, "captured_ms": 4210.5,
  "inference_ms": 38.1, "processing_ms": 46.9,
  "vehicles": [{"id": 7, "class": "car", "confidence": 0.83, "box": [0.41, 0.52, 0.55, 0.66], "in_region": true}],
  "visible": 1, "in_region": 1,
  "duration_ms": 61200,
  "counting": {
    "revision": 1, "total": 9,
    "totals": [{"line": 0, "direction": "forward", "vehicle_class": "car", "count": 9}],
    "uncertain_types": 0, "observed_ms": 61200, "earlier_crossings": 0,
    "flow": {"value": 529.4, "per_minute": 8.82, "window_ms": 61200, "reason": null},
    "rate": {"per_minute": 9.0, "crossings": 9, "observed_ms": 60000},
    "minutes": [{"minute": 1, "observed_ms": 1200, "forward": 0, "reverse": 0}],
    "events": [{"event_id": "…:1:9", "captured_ms": 4210.5, "line": 0, "direction": "forward", "vehicle_class": "car", "class_share": 0.97}]
  }
}
```

`processing_ms` runs from receiving the frame to sending the result, including any wait for other
sessions.

**Counting state.** The full form, in `ready`, `counting` and `ended`, has every minute, the `lines` and the `regions`.
In a `result` it has only the latest two minutes, plus `events`: the crossings confirmed by that frame.
Events have no vehicle ID; `event_id` is session, revision and running number. Totals are absolute, so a client that misses or repeats a message is still
right. `revision` increases on every change or reset; ignore a result with an older one. After a
reconnect, a higher `revision` than expected means that an unconfirmed change was applied.

**Compatibility.** Phases 02 to 04 only added message types and fields. A Phase 01 client that ignores unknown
fields still works.

| `frame_error` code | Meaning |
|---|---|
| `bad_image` | Not a complete, decodable JPEG |
| `bad_dimensions` | A side is under 64 or over 1280 px |
| `bad_time` | Capture time is negative, not a number, or over 10¹² ms |
| `out_of_order` | Sequence or capture time did not increase |
| `superseded` | A newer frame arrived while this one was waiting |
| `inference_failed` | The model failed on this frame; five in a row close the connection |

**Backpressure.** The browser keeps one frame in flight. If a client sends more, the server keeps only
the newest waiting frame and rejects the one it replaced, so no queue can form. More than 60 messages
a second closes the connection.

**Reconnecting.** A dropped session keeps its tracker for 30 s. If the browser closes with code 1001
(the page was closed or left), the session ends at once and frees its slot. A valid new connection to a running
session takes over from the old one, because after a network change the server may not yet know that the
old one is dead. Starting a new session ends the same visitor's disconnected ones.

`box` is left, top, right, bottom. Sequence and capture time must both increase, including after a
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
| 4413 | Message too large | Reduce quality, then retry |
| 4429 | Server full | Show "busy" and offer the sample |
| 1011, 1006 | Server error, connection lost | Retry with increasing waits for 30 s |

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
| Uploaded video | 100 MB, 5 minutes, 1920 px longest side |
| Lines / regions / points of a region | 0 to 4 / 0 to 4 / 3 to 12 |
| Text message | 8 KB |
| Kept per session | 24 hours of minutes; older ones are folded into `earlier_crossings`. 2,000 tracks, each forgotten 10 s after it was last seen |
| Names | 80 characters |
| Live sessions | 2, to be reset from a measurement on the host |
| Queued videos | 3 |
