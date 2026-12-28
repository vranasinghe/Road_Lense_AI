# API contract

Status: Phase 01 built the rows marked **built** and the live WebSocket. The rest is planned. For built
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
| `GET /health/ready` | Model is loaded (public, **built**) | 200 | 503 |
| `GET /api/v1/model` | Model, hash, device, classes, evaluation or `null` (public, **built**) | 200 | 503 |
| `POST /api/v1/workspaces` | Create an anonymous workspace; token shown once (public, **built**) | 201 | 429 |
| `DELETE /api/v1/workspaces/current` | Delete everything in it (**built**) | 204 | |
| `POST /api/v1/sessions` | Create a session (**built**, without lines or region) | 201 | 401, 422 |
| `GET /api/v1/sessions` | List, newest first, 100 at most (**built**; no paging, as 100 are kept) | 200 | |
| `GET /api/v1/sessions/{id}` | Details and status (**built**) | 200 | 404 |
| `DELETE /api/v1/sessions/{id}` | Delete it (**built**) | 204 | 404, 409 if running |
| `POST /api/v1/sessions/{id}/video` | Upload and queue a video | 202 | 409, 413, 415, 422, 429 |
| `POST /api/v1/sessions/{id}/cancel` | Cancel a queued or running video | 202 | 409 |
| `GET /api/v1/sessions/{id}/metrics` | Minute totals | 200 | 404 |
| `GET /api/v1/sessions/{id}/export.csv` | CSV download | 200 | 404 |

**Create a session.** Phase 01 accepts `name`, `source` (`camera`) and `image_size` (320, 480 or 640,
default 640). Unknown fields are rejected, so `lines` and `region` below give 422 until Phase 02.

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
  "region": [{"x": 0, "y": 0.3}, {"x": 1, "y": 0.3}, {"x": 1, "y": 1}, {"x": 0, "y": 1}]
}
```

`region` may be `null`. Clients may send `camera` or `upload`; only the server creates `synthetic`.
**Forward** means crossing from the left of the line to its right, when looking from `a` to `b` on
screen. In the example, forward is toward the bottom of the picture.

**Metrics**

```json
{
  "source": "camera",
  "minutes": [{
    "minute": 0, "observed_ms": 60000, "processed_frames": 610,
    "average_visible": 3.2, "max_visible": 7,
    "crossings": [{"line_id": "…", "direction": "forward", "vehicle_class": "car", "count": 9}]
  }],
  "flow": {"value": null, "reason": "less_than_60_s_observed"},
  "congestion": {"value": null, "reason": "not_validated"},
  "speed_kmh": {"value": null, "reason": "not_calibrated"}
}
```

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
| Server | `ready` (JSON) | `{"type":"ready","session_id":"…","resumed":false,"next_sequence":0,"min_captured_ms":0,"max_width":1280,"max_bytes":524288}` |
| Browser | frame (binary) | 4-byte unsigned sequence, 8-byte float capture time in ms since start (both big-endian), then JPEG |
| Server | `result` (JSON) | Below; exactly one `result` or `frame_error` per frame |
| Server | `frame_error` (JSON) | `{"type":"frame_error","session_id":"…","sequence":42,"code":"bad_image"}` |
| Browser | `stop` (JSON) | `{"type":"stop","dropped_frames":120}` |
| Server | `ended` (JSON) | `{"type":"ended","session_id":"…","status":"completed"}` |

```json
{
  "type": "result", "session_id": "…", "sequence": 42, "captured_ms": 4210.5,
  "inference_ms": 38.1, "processing_ms": 46.9,
  "vehicles": [{"id": 7, "class": "car", "confidence": 0.83, "box": [0.41, 0.52, 0.55, 0.66]}]
}
```

`processing_ms` runs from receiving the frame to sending the result, including any wait for other
sessions. Phase 02 adds `totals` and `observed_ms`.

| `frame_error` code | Meaning |
|---|---|
| `bad_image` | Not a complete, decodable JPEG |
| `bad_dimensions` | A side is under 64 or over 1280 px |
| `bad_time` | Capture time is negative or not a number |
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
| `VehicleDetector.detect(frame, image_size=None)` | BGR `uint8` array, height x width x 3; optional resolution | `list[Detection]`, pixel boxes, confidence 0.1 or higher; `ValueError` for a bad frame |
| `SessionTracker.update(detections, (height, width), captured_ms=None)` | One frame's detections, **including empty frames**, and its capture time | `list[TrackedVehicle]`, IDs unique within the session |

The API layer converts pixels to 0 to 1. Any replacement model must keep this interface.

## Limits

| Item | Limit |
|---|---|
| Live frame | 512 KB, 1280 px longest side, JPEG only; dimensions checked before decoding |
| Uploaded video | 100 MB, 5 minutes, 1920 px longest side |
| Lines / region points | 1 to 4 / 3 to 12 |
| Names | 80 characters |
| Live sessions | 2, to be reset from a measurement on the host |
| Queued videos | 3 |
