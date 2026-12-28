# 0004. JPEG frames over WebSocket, one in flight

Status: accepted, implemented in Phase 01. On localhost, 95% of frames were drawn within 103 ms on CPU

**Decision.** The browser sends one JPEG and waits for its result before sending the newest frame.

**Alternatives.**
- *WebRTC:* better video compression, but needs signalling, usually a TURN server, and harder
  matching of results to frames.
- *Detection in the browser (ONNX):* frames never leave the device and hosting is cheap, but speed
  depends on the phone and the Python tracking and counting would need rewriting. Not measured.

**Consequences.** Simple, and delay cannot build up, but frame rate falls as network delay rises.
Reconsider browser detection if the public host cannot reach 5 FPS (NFR-PER-04).
