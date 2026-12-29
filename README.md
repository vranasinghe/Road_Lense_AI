# RoadLens AI

Real-time traffic intelligence from a phone camera, laptop camera or uploaded road video:
detect, classify, track and count vehicles, then turn the results into traffic analytics.

**Status: Phase 08 (custom detector).** The browser streams a camera to the server and draws tracked
vehicle boxes. Draw a line across the road to count vehicles by type and direction, with live charts, and a region
around it to ignore everything else.
A video file can be analysed in the same way, using its own frame times.
From the same data RoadLens estimates congestion and shows what each estimate is made of, warns about poor data, raises
alerts in the page, and gives an average speed once you enter a distance measured on the road. **Congestion levels and
speeds are untested estimates**: in a first check, congestion agreed with only 2 of 6 labels ([results](docs/ANALYTICS.md#evaluation)).
With PostgreSQL, sessions are saved: the **History** page shows them by minute, five minutes or hour, separates
"nothing observed" from "no vehicles", and exports CSV. No video is stored. There is no public deployment yet. Two detectors that also know three-wheelers and vans were trained on Indian
traffic cameras. They beat the pretrained model there, but **are not approved**: nothing was tested in Sri Lanka ([model card](docs/MODEL_CARD.md)). **Accuracy on real traffic is not established:**
counts were compared with only five short clips so far ([results](docs/COUNTING.md#real-clips)).

## Quick start

Requires [uv](https://docs.astral.sh/uv/), which installs Python 3.12, and Node.js 24.

Terminal 1, the server:

```powershell
cd backend
uv sync
uv run python ../scripts/fetch_weights.py
uv run python -m app
```

Terminal 2, the interface:

```powershell
cd frontend
npm ci
npm run dev
```

Then open <http://localhost:3100> and press **Start camera**, or choose **Video file**. A phone needs HTTPS; see the
[development guide](docs/DEVELOPMENT.md). Saved history is optional and needs [a database](docs/DEVELOPMENT.md#saved-history).

## Repository layout

| Folder | Contents |
|---|---|
| `backend/app/` | Server: `api`, `core` (settings, logging), `services` (live sessions, uploads), `vision`, `tracking`, `analytics` (counting, totals, congestion, speed, alerts), `models` and `repositories` (database) |
| `backend/migrations/` | Database tables, as Alembic migrations |
| `frontend/` | Next.js interface |
| `ml/` | `datasets` (sources, download, checks, splits), `training`, `experiments` (run records), `evaluation` (counting, congestion and detector scoring, approval rules) |
| `scripts/` | Model download, benchmarks and the synthetic test camera |
| `docs/` | Requirements, design, decisions, reports and evidence |

The deployment folder is added when it has content; see
[decision 0008](docs/adr/0008-repository-layout.md).

## Documents

- [Requirements and MVP scope](docs/SRS.md)
- [Architecture](docs/ARCHITECTURE.md) and [decision records](docs/adr/)
- [How detection works, and why confidence is not accuracy](docs/DETECTION.md)
- [Model card](docs/MODEL_CARD.md), [training guide](docs/TRAINING.md), [datasets](docs/DATASETS.md) and [annotation rules](docs/ANNOTATION.md)
- [How counting works](docs/COUNTING.md)
- [How traffic conditions are measured, and their limits](docs/ANALYTICS.md)
- [Data model](docs/DATA_MODEL.md) and [API contract](docs/API_CONTRACT.md)
- [Privacy](docs/PRIVACY.md) and [threat model](docs/THREAT_MODEL.md)
- [Roadmap](docs/ROADMAP.md)
- [Development guide](docs/DEVELOPMENT.md)
- [Model and data licensing](docs/LICENSING.md)
- [Requirement traceability](docs/TRACEABILITY.md)
- [Phase 08 report](docs/phases/PHASE-08-REPORT.md)
- [Phase 07 report](docs/phases/PHASE-07-REPORT.md)
- [Phase 06 report](docs/phases/PHASE-06-REPORT.md)
- [Phase 05 report](docs/phases/PHASE-05-REPORT.md)
- [Phase 04 report](docs/phases/PHASE-04-REPORT.md)
- [Phase 03 report](docs/phases/PHASE-03-REPORT.md)
- [Phase 02 report](docs/phases/PHASE-02-REPORT.md)
- [Phase 01 report](docs/phases/PHASE-01-REPORT.md)
- [Phase 00 report](docs/phases/PHASE-00-REPORT.md)

## Licence

[GNU AGPL v3.0](LICENSE) (`AGPL-3.0-only`). See [licensing notes](docs/LICENSING.md) for the model and data.
