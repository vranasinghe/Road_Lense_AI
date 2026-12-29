# Data model

PostgreSQL, through SQLAlchemy. `backend/app/models/tables.py` defines the tables and
`backend/migrations/` creates them; a test checks that the two agree. Tested on PostgreSQL 18 only. The reasons are in
[decision 0013](adr/0013-saved-history.md).

```mermaid
erDiagram
  workspaces ||--o{ monitoring_sessions : owns
  model_versions |o--o{ monitoring_sessions : "was used by"
  model_versions |o--o{ crossing_events : detected
  monitoring_sessions ||--o{ source_configurations : "is counted in periods"
  source_configurations ||--o| calibration_records : "may have"
  source_configurations ||--o{ crossing_events : contains
  source_configurations ||--o{ traffic_aggregates : "has minutes"
  source_configurations ||--o{ congestion_alerts : raised
  deletions
```

| Table | One row is | Key | Holds |
|---|---|---|---|
| `workspaces` | An anonymous visitor | `id`; `token_hash` unique | Only the SHA-256 hash of the token |
| `monitoring_sessions` | One camera, upload or sample session | `id` | Name, source, status, frames, start, end, settings, `lost_records`, `save_number` |
| `source_configurations` | A **counting period**: one setup of lines and regions | session, `revision` | Lines, regions and the settings that the results depend on |
| `model_versions` | A model file that was used | `id`; version and SHA-256 unique together | Name, version, checksum, licence |
| `crossing_events` | One counted crossing | `event_id`; session, revision and number unique together | Line, direction, type, time, model |
| `traffic_aggregates` | One **minute** of a counting period | session, revision, minute | Counts by direction and type, observed time, time at each congestion level, quality flags |
| `congestion_alerts` | One alert | session, revision, number | Highest level, times, how it ended |
| `deletions` | A session or workspace that a visitor deleted | `id` | Its random ID and the time. Kept for the retention time, so that a restored backup cannot bring it back |
| `calibration_records` | The road distance entered for a counting period | session, revision | Two lines and the distance |

**Types in `traffic_aggregates`:** one column for each of the seven. Three-wheeler and van were added by migration 0002; older rows hold 0. A 0 there
can also mean that the model could not recognise the type, so read it together with the session's model version.

**Workspaces are an eighth table**, added to the seven requested, because access control needs an owner for each session.

## Rules

- **Deleting** a workspace or session deletes everything below it. Model versions stay; they describe no visitor.
  The ID goes into `deletions` in the same transaction.
- **The database refuses bad rows:** unknown sources, statuses, types or directions; an ended session without an end;
  over 60 s observed in a minute; and totals that differ from their directions or types.
- **Indexes:** sessions by workspace and start (the list), sessions by end (retention), minutes by session and time, and
  the model columns.

## Saving

- **Event IDs are stable:** `session:revision:number`, where the number is the crossing's place in the count.
- **Saving again changes nothing.** Events that exist are skipped. Minutes, alerts and sessions are written as full
  totals, not additions. `save_number` stops a late, older save from overwriting a newer one.
- **One save is one transaction**, with the session's row locked. It is stored whole or not at all.
- **When:** every 5 s (`ROADLENS_SAVE_INTERVAL_S`, 10 at most) and when a session ends.
- **If the database is away,** monitoring continues and saving is tried again. At most 20,000 events, 1,000 counting periods and
  200 ended sessions wait. Anything beyond is counted in `lost_records` and shown on the page.
- **After a crash,** the next start marks running sessions `interrupted`, ending when they were last saved.

## Times

- Every stored time is UTC. The time zone is applied when reading, so summer time and half-hour zones work.
- **Camera:** the server's clock at the first frame, plus the camera's own frame times. It is set again when the
  two drift more than 5 s apart, for example after the computer slept.
- **Uploads have no clock time.** A file does not reliably say when it was filmed, so its rows hold a position in the video, and
  asking for a date range gives an error rather than a guess.
- `position_ms` is the time since the first frame. An event's time is that of the frame that confirmed the crossing.

## Intervals, zero and missing

Only minutes are stored. Five minutes and one hour are added up from them, so they cannot disagree. Hours follow the
selected time zone. Counts from different counting periods are added in the series and listed apart by line.

| `coverage` | Meaning | Counts |
|---|---|---|
| `complete` | Counted for at least 90% of the interval | A number. **0 is measured** |
| `partial` | Counted for some of it | A number, which may be too low |
| `missing` | Nothing was counted: no video, or no counting line | `null`, never 0 |

Average vehicles visible is `vehicle_ms / observed_ms`, and the average congestion score is `score_ms` over the time with an
estimate. Congestion values are the untested estimates described in [ANALYTICS.md](ANALYTICS.md#evaluation).

## Temporary track IDs

`crossing_events.track_id` links events to tracks **only while the session runs**. The transaction that ends the session
erases it, and so does the next server start after a crash. It is never returned by the API or exported.

## Never stored

Frames, video, boxes, positions of vehicles, single speeds, IP addresses, location, file names, or the workspace token itself.

## Sample sessions

A sample has source `sample`, no model, and `synthetic: true` in every answer. It is three hours of invented numbers, with a
15-minute gap and some minutes of measured zero, and exists to show how the page works.

Evaluation results are versioned files, not tables.
