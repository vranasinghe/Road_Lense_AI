# 0010. Results are drawn on the frame they came from

Status: accepted, implemented. Extends [0004](0004-websocket-frames.md).

**Context.** Boxes were drawn over live video that had already moved on by 50 to 100 ms or more, so they
trailed behind fast vehicles, and slow networks made it worse. The requirement is that results are never drawn
over an unrelated, newer frame.

**Decision.**

- The page keeps the picture it sent. When the result with that frame ID arrives, it draws the picture on a
  canvas and the boxes over it in one step. If the shapes differ, as when a phone is turned, it drops the result.
- After 2 s without a result, the canvas and boxes disappear and the plain camera view returns.
- Protocol version 2 at `/api/v1/ws/live/{session_id}`: frame IDs instead of sequence numbers, the analysed
  picture's size in every result, a heartbeat, a frame rate per session, and refusal of other versions.
- One `result` message carries detections, tracks and totals together.

**Alternatives.** Moving boxes forward by predicted motion hides the delay, but shows positions the model never
gave. Sending the drawn picture back from the server doubles the traffic. Separate messages for detections,
tracks and totals could arrive or be lost separately, and would then disagree.

**Consequences.** The picture is as old as the delay shown on screen, and moves at the analysed rate rather than
the camera's. The page and server must be updated together.
