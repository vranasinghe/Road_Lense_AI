# Data model

Planned for PostgreSQL through SQLAlchemy and Alembic. No tables exist yet.

```mermaid
erDiagram
  workspaces ||--o{ sessions : owns
  sessions ||--o{ counting_lines : has
  sessions ||--o{ observation_minutes : records
  counting_lines ||--o{ crossing_minutes : totals
  workspaces {
    uuid id PK
    bytea token_hash UK
    timestamptz created_at
  }
  sessions {
    uuid id PK
    uuid workspace_id FK
    text name
    text source
    text status
    text end_reason
    jsonb regions
    text model_name
    text model_sha256
    text app_version
    jsonb pipeline_settings
    bigint dropped_frames
    timestamptz created_at
    timestamptz started_at
    timestamptz ended_at
  }
  counting_lines {
    uuid id PK
    uuid session_id FK
    smallint position
    text name
    text forward_name
    text reverse_name
    float ax
    float ay
    float bx
    float by
  }
  observation_minutes {
    uuid session_id PK
    int minute PK
    int observed_ms
    int processed_frames
    bigint vehicle_ms
    int max_visible
  }
  crossing_minutes {
    uuid line_id PK
    int minute PK
    text direction PK
    text vehicle_class PK
    int crossings
  }
```

## Rules

| Item | Rule |
|---|---|
| `source` | `camera`, `upload` or `synthetic`. Set by the server; cannot be edited |
| `status` | `created`, `queued`, `running`, `completed`, `interrupted`, `cancelled`, `failed` |
| `minute` | Whole minutes since the session began: capture time for live, video time for uploads |
| Coordinates | 0 to 1 from the top left; checked by the database |
| `crossings`, `observed_ms` | Not negative; `observed_ms` at most 60,000 |
| Deleting a parent | Deletes its children |
| Index | `sessions (workspace_id, created_at DESC)` and `sessions (created_at)` for retention |

- **Saving is repeatable.** Each save writes the full total for the minute (`INSERT ... ON CONFLICT DO
  UPDATE`), not an increment, so a retry cannot double count.
- **Zero and missing differ.** An observed minute has an `observation_minutes` row. No crossing row
  then means zero. No observation row means no data.
- **Derived values are not stored.** Flow is crossings divided by observed time. Average occupancy is
  `vehicle_ms / observed_ms`.
- **Provenance.** Model hash, software version and settings are saved with every session, so results
  from different models are not compared by mistake.
- **Not yet planned here:** congestion, speed and alerts from Phase 06 live in memory. Decide in Phase 07 which totals
  to store, with their settings and the `validated` mark.
- **Never stored:** frames, video, boxes, track IDs, IP addresses, or location.

Evaluation results are versioned files, not tables. MLflow tracks experiments during development only.
