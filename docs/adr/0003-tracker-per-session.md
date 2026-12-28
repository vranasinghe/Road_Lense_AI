# 0003. One ByteTrack instance per session

Status: accepted, implemented

**Context.** `model.track(persist=True)` stores tracking state on the shared model, which would mix
vehicles from different users.

**Decision.** Share one stateless detector and give each session its own `BYTETracker`. Keep the
detector's confidence floor at 0.1, because ByteTrack uses low-confidence boxes to recover partly
hidden vehicles.

**Consequences.** A test interleaves two sessions. The code depends on an Ultralytics internal class,
so upgrades must pass the tracker tests. Track memory is set from the real frame rate (Phase 01).
