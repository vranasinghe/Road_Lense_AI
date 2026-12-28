# 0002. YOLO26n through Ultralytics

Status: accepted. The owner chose AGPL-3.0 for RoadLens on 2026-12-28.

**Decision.** Use YOLO26n, pinned to release v8.4.0 by SHA-256 and verified before every load, because
`.pt` files are pickles that can execute code. Telemetry and runtime package installs are switched
off before import. Without valid weights the server starts but reports not ready.

**Alternatives.** A permissively licensed detector would avoid AGPL-3.0. None has been tested here.
Larger YOLO26 models may be more accurate but will be slower.

**Consequences.** Offering RoadLens publicly means publishing its complete source under AGPL-3.0,
with a visible link to it (FR-DEM-03). The detector interface keeps replacement possible.
