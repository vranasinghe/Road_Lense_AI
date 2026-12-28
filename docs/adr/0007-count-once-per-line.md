# 0007. Count each track once per line, with a dead band

Status: accepted, implemented

**Context.** Boxes shake, so a vehicle waiting on a line appears to cross it many times. The requirements
allow 1 to 4 lines and at most one count per track and line. Lines may be changed during a session.

**Decision.**

- A vehicle's position is the bottom centre of its box. It counts when it has been clearly on one side,
  is then clearly on the other, and its path passed between the line's ends.
- "Clearly" means more than a dead band away: 0.01 of the picture height by default.
- One count per track and line, even if the vehicle turns back. A vehicle that returns with a new ID
  counts again.
- Changing lines or resetting starts all totals from zero and keeps the tracker. A draft line stays in
  the browser until it is saved.

**Alternatives.** Box overlap with the line counts vehicles that only pass near it. Counting each
re-crossing would match some survey rules, but would also turn tracking noise into counts.

**Consequences.** Counts depend on stable IDs. If the ID changes near the line, a vehicle is usually
missed, and can in rare cases be counted twice. [COUNTING.md](../COUNTING.md) has the simulated effect.
