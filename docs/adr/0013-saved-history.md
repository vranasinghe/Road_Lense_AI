# 0013. Saved history: events and minutes, written in repeatable batches

Status: accepted, implemented. Replaces the storage part of [0005](0005-aggregates-and-anonymous-workspaces.md); its
anonymous workspaces stay.

**Context.** Phase 07 asks for saved crossing events with temporary track IDs inside their session, totals at three
intervals, and history with access controls. Decision 0005 had chosen minute totals only. An earlier instruction still
applies: "Do not permanently store individual tracking IDs."

**Decision.**

- **Events are stored, without identity.** The track ID is kept while a session runs, and erased when it ends. This meets both
  instructions.
- **Only minutes are stored.** Longer intervals are added up when read.
- **Counting never waits for the database.** New records collect in memory and one recorder saves them every 5 s, in one
  transaction per session, on another thread.
- **Every write can be repeated**, through fixed event IDs, full totals and a save number.
- **An eighth table, `workspaces`,** holds token hashes, since access control needs an owner. A visitor gets a row only when
  their first session is saved.
- **The database is optional.** Without it, everything except history works, and the page says so.
- **Saving and deleting take turns,** so deleted data cannot be written back.
- **PostgreSQL only.** Tests use a real, temporary PostgreSQL, not SQLite, because conflicts and locks are what needs testing.

**Alternatives.** Writing each event at once would lose less in a crash, but ties live speed to the database. Storing all three
intervals reads slightly faster, but they can disagree, and hours depend on the time zone. A queue such as Kafka or Redis, or
TimescaleDB, is not justified at this size. Never storing the track ID would be simpler, but the owner asked for it.

**Consequences.** A crash loses up to one save interval. Server and database must agree on the schema: the server refuses to
save until `alembic upgrade head` has been run. **One server process per database** is assumed, because a second
one starting would mark the first one's sessions as interrupted.
