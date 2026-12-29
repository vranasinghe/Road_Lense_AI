# 0005. Store minute totals only, in anonymous workspaces

Status: accepted. The storage part was replaced by [0013](0013-saved-history.md) in Phase 07; anonymous workspaces stay.

**Decision.** Save counts per minute, never footage, boxes or track IDs. Visitors get a random
workspace token instead of an account; the server stores only its SHA-256 hash.

**Alternatives.** Accounts add personal data and password handling for no MVP benefit. Cookies would
need the frontend and backend on the same site, which free hosting may not allow. Storing individual
crossings would allow finer analysis but records more about individual vehicles.

**Consequences.** A lost token means lost access. The token is in browser storage, so a script
injection could read it; the content security policy and short retention limit the harm. Counts
cannot be recalculated later with different lines.
