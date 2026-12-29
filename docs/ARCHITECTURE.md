# Architecture

A modular monolith: one FastAPI process, one PostgreSQL database, one Next.js frontend, exported as static files. Inference is
a separate component inside the process, behind a small interface, so it can move out later.
Reasons are in the [decision records](adr/).

**Built:** the live path from camera to counts, and uploaded video: `frontend/`, `api/`, `services/`, `vision/`, `tracking/`
and `analytics/`, saved history: `models/` and `repositories/`, and clip evaluation in `ml/evaluation/`.
Containers and deployment: `infrastructure/`.
**Planned:** the rest of the evaluation tools.

## Components

```mermaid
flowchart TB
  subgraph Browser["Frontend: Next.js"]
    CAM[Camera and frame capture]
    OVR[Overlay and live metrics]
    DASH[History, export, model page]
  end
  subgraph Server["Backend: one FastAPI process"]
    API[HTTP API and WebSocket]
    LIVE[Live session manager]
    JOB[Video worker, one at a time]
    subgraph Vision["Computer vision pipeline"]
      DET[VehicleDetector, shared]
    end
    subgraph Engine["Per session"]
      TRK[SessionTracker]
      CNT[Region filter and line counter]
      ANA[Traffic analytics]
    end
    STORE[Persistence layer]
  end
  DB[(PostgreSQL)]
  EVAL[Evaluation tools, offline] --> RES[Committed results file]
  CAM -->|JPEG frames| API
  API -->|results| OVR
  DASH <--> API
  API --> LIVE
  API --> JOB
  LIVE --> DET
  JOB --> DET
  DET --> TRK --> CNT --> ANA
  ANA -->|totals per minute| STORE --> DB
  API <--> STORE
  EVAL -.->|reuses| Vision
  EVAL -.->|reuses| Engine
  RES --> API
```

| Layer | Module (`backend/app/`) | May import | Responsibility |
|---|---|---|---|
| Presentation | `frontend/` (separate app) | API contract only | Camera, drawing, charts |
| Application | `api/` | All below | HTTP, WebSocket, message shapes, errors |
| Services | `services/` | Vision, tracking, counting, analytics | Frame validation, processing, workspaces and lifecycle; no web imports |
| Vision | `vision/` | Its own types | Frame to detected vehicles; whether the camera moved |
| Tracking | `tracking/` | Vision | Detections to tracked vehicles |
| Counting | `analytics/counting/` | Vision types | Geometry, region filter, crossings, class vote |
| Analytics | `analytics/` | Vision and counting types | Minute totals, flow; measurements, data quality, congestion, speed and alerts ([ANALYTICS.md](ANALYTICS.md)) |
| Persistence (Phase 07) | `models/`, `repositories/` | Counting and analytics types | SQLAlchemy models, queries, retention |
| Evaluation | `ml/evaluation/` (top folder) | Vision, tracking, counting, analytics | Section 6 of the [SRS](SRS.md) |

`analytics/`, including counting, is plain Python with no web, database or model imports. That makes it
testable with scripted paths, and guarantees that live, uploaded and evaluation runs share one
implementation.

## Live frame lifecycle

```mermaid
sequenceDiagram
  participant C as Camera
  participant B as Browser
  participant S as Session (server)
  participant D as Detector (shared)
  participant P as PostgreSQL
  B->>S: Connect, then start message with token
  S-->>B: ready
  loop One frame in flight
    C->>B: Newest frame replaces any waiting frame
    B->>S: Frame ID, capture time, JPEG
    S->>S: Check size and dimensions, then decode
    S->>D: detect(frame)
    D-->>S: Vehicles at 0.1 confidence or higher
    S->>S: Track, filter by region, count, update totals
    S-->>B: Result with the same frame ID
    B->>B: Draw that frame and its boxes together, then send the newest
    Note over S: Frame memory is released
  end
  S->>P: Save new events and minutes every 5 s
  B->>S: stop
  S->>P: Final save, status completed
  S-->>B: ended
```

- **Backpressure:** the next frame is sent only after a result returns. Slow inference lowers the
  frame rate rather than adding delay. Skipped camera frames are counted and shown.
- **Time:** tracking and metrics use capture time, not arrival time. A gap over 2 s is unobserved.
- **Order:** detection, tracking, region filter, counting. The region is applied after tracking so
  IDs survive when a vehicle briefly leaves it ([decision 0009](adr/0009-regions-and-numbered-crossings.md)).
- **Counting** runs on the event loop after inference, so it never races a change of lines, and needs no
  locks. See [COUNTING.md](COUNTING.md).
- **Traffic conditions** are updated with every frame after counting, measured twice a second, and sent when they
  change. The camera check needs the picture, so it runs once a second on the inference thread, taking about 10 ms.
- **Tracker memory:** ByteTrack measures its memory in frames, so it is adjusted to about 1 second at the
  session's measured rate, between 3 and 60 frames. After a gap over 2 s, old tracks are dropped and
  their IDs are not reused. Tracks are also dropped when the picture changes size.
- **Saving:** the event loop collects new events and minutes in a `Journal`; the `Recorder` saves them from another thread. A slow or
  missing database never delays a frame ([decision 0013](adr/0013-saved-history.md)).
- **Threads:** decoding uses the shared thread pool. One inference thread serves sessions in arrival
  order, and each session has at most one frame there.

## Session isolation

| Shared by all sessions | Owned by one session |
|---|---|
| Detector (stateless between frames, protected by a lock) | Tracker, counter, class votes, totals, traffic conditions, camera check, alerts, frame IDs, socket |

```mermaid
stateDiagram-v2
  [*] --> created
  created --> queued: video uploaded
  created --> running: live start
  queued --> running: worker free
  queued --> cancelled: user cancels
  queued --> interrupted: server restarts
  running --> completed: stop or end of file
  running --> interrupted: 30 s disconnected or server restarts
  running --> cancelled: user cancels video
  running --> failed: unrecoverable error
  completed --> [*]
  interrupted --> [*]
  cancelled --> [*]
  failed --> [*]
```

A session runs once. Changing its lines, or a reset, starts a new counting period from zero, so every
total refers to one known setup. The tracker keeps running. State lives in process memory, so the server must run as **one worker process**. All
sessions share its throughput. Measured on the reference machine at 640: two sessions get 12.5 FPS each on
CPU and about 26 on GPU; four on CPU get 6.4. The default limit is therefore two, and must be set again
from a measurement on the real host. For containers, see [BENCHMARKS.md](BENCHMARKS.md).

## Live and uploaded video

| | Live camera | Uploaded video |
|---|---|---|
| Goal | Low delay | Complete, repeatable results |
| Transport | WebSocket | HTTP upload, then status polling |
| When inference is slow | Skips frames | Takes longer, skips nothing planned |
| Frames used | Whatever rate is achieved | Every frame, up to 30 per second of video by default |
| Clock | Capture time in the browser | Timestamps in the file |
| Repeatable | No | Yes, on the same machine and software |
| Runs | Up to the session limit | One at a time, short queue; gives way to live sessions |
| Raw data | Memory only | Temporary file, deleted after use |

**Sampling.** The plan was 10 frames per second of video. On the labelled clips that matched 122 of 140 crossings,
against 138 with every frame ([COUNTING.md](COUNTING.md#real-clips)), so every frame is now used. Above `max_fps`
the frames nearest an even spacing are kept. Pictures are reduced to 1280 px, as in live use and evaluation.

Because sampling differs, live and uploaded results for the same scene can differ. They are labelled
by source and never merged into one accuracy figure. While a camera is live, the worker pauses after each frame
for three times as long as the inference took, so live video keeps most of the model.

**Decoding** runs in a separate process that accepts only listed formats and codecs, and is stopped with its
session ([decision 0011](adr/0011-uploaded-video.md)). The browser draws a result only when its own copy of the
video shows exactly that frame.

**Live drawing.** The page draws the analysed picture on a canvas over the video, together with its boxes, so
they always match; the picture is therefore as old as the delay shown on screen. After 2 s without a result,
the plain camera view returns, without boxes ([decision 0010](adr/0010-protocol-v2-matched-frames.md)).

## Data ownership

| Data | Owner | Lifetime |
|---|---|---|
| Camera frames | Browser, then one session | Until the result is sent |
| Uploaded file | Video worker | Until finished, 1 hour at most |
| Boxes | One session | Memory only |
| Track IDs | One session | Memory; in its crossing events until the session ends |
| Crossing events, minute totals, alerts, settings | Workspace, in PostgreSQL | 30 days after the session ended, or until deleted |
| Evaluation results | Repository | Versioned with the code |

Only the persistence layer writes to the database. See [DATA_MODEL.md](DATA_MODEL.md),
[API_CONTRACT.md](API_CONTRACT.md) and [PRIVACY.md](PRIVACY.md).

## Deployment

```mermaid
flowchart LR
  U[Phone or laptop] -->|HTTPS and WSS, ports 80 and 443| W
  subgraph H["One Linux server, Docker Compose"]
    W["web: Caddy with the finished pages"] -->|"/api and /health only"| B["backend: one process, 2 CPU, 1.5 GB"]
    B --> P[("db: PostgreSQL")]
    M["secrets, migrate: once at every start"] --> P
    K["backup, deletions, restore: when asked"] --> P
  end
  B -.- X["No way to the internet"]
  P -.- X
```

- Only `web` has open ports. `backend` and `db` are on networks that lead nowhere else.
- Every container has a read-only disk, no special rights, and limits on memory and processes. None runs its service as root.
- The approved weights are inside the image, and their SHA-256 is checked at build and at start.
- `/metrics` needs a token, and `web` never passes it on.
- When the server is down, `web` still serves the pages, which then say so.
- Decisions: [0015](adr/0015-containers-and-static-frontend.md), [0016](adr/0016-fair-use-without-accounts.md). Steps: [DEPLOYMENT.md](DEPLOYMENT.md).

**Admission.** New work passes these gates in order: requests per minute for the visitor, body size, token, memory below 90%, sessions for the visitor, sessions for the server. A refusal
names its reason, and running work is never harmed by it.

The host is not chosen; see [HOSTING.md](HOSTING.md).

## Known limitations

- Boxes trail moving vehicles by the measured delay, because the preview is live and results are not.
- One process is a single point of failure, and a restart ends live sessions. Only one server process may use a database.
- Accuracy on real traffic is unmeasured, and ByteTrack settings are untuned.
- The pretrained model has no three-wheeler, van or pickup class. See [MODEL_CARD.md](MODEL_CARD.md) for the trained one.
- A steady camera is assumed. Movement is reported, and withholds speed and congestion, but counts are not corrected.
- Congestion levels and speeds are unvalidated estimates. See [ANALYTICS.md](ANALYTICS.md#evaluation).
- Counts need enough frames: in simulation, fast vehicles are missed below about 12 FPS. See
  [COUNTING.md](COUNTING.md).
