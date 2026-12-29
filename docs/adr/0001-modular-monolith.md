# 0001. Modular monolith with an in-process inference component

Status: accepted, 2026-12-28

**Context.** One developer, a small demo, and a detector that handles about 25 frames per second at
640 on the reference CPU.

**Decision.** One FastAPI process and one PostgreSQL database. Inference sits behind
`VehicleDetector`. Uploaded video is analysed one job at a time; its decoder is a separate process ([0011](0011-uploaded-video.md)).

**Alternatives.** A separate inference service or a Redis/Celery queue would isolate load, but adds
network transfer of frames, more deployment and more failure modes with no measured need.

**Consequences.** Only one worker process can run, because session state is in memory. A restart ends
live sessions. Revisit when measured demand exceeds one process, or a GPU host is needed separately.
