# 0009. Regions apply after tracking, and crossings are numbered

Status: accepted, implemented

**Context.** A camera often sees parked cars, side roads or a second carriageway. Counting must leave them
out without disturbing the vehicles that matter. Totals must also stay right when an event arrives twice.

**Decision.**

- Up to four polygons of 3 to 12 points, combined as a union. None means the whole picture.
- Every vehicle is tracked. The region is checked afterwards, on the ground point.
- A crossing counts if the point where the path meets the line is inside a region, not where the vehicle is
  when the crossing is confirmed. A region may therefore be a narrow band around a line.
- Crossings are numbered within a counting period, and totals accept only a higher number than the last.
- Lines and regions are saved together. Any change starts a new counting period.

**Alternatives.** Hiding everything outside the region before detection or tracking gives new IDs to
vehicles that touch the edge, and new IDs cause missed counts. Remembering every event ID would also stop
duplicates, but the list grows for as long as a session runs. Using a hash with the vehicle's ID inside
would put a temporary ID in the data.

**Consequences.** A region does not make detection faster. Events must reach the totals in order, which
holds because one session is processed on one event loop.
