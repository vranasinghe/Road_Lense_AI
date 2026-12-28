# RoadLens AI

Real-time traffic intelligence from a phone camera, laptop camera or uploaded road video:
detect, classify, track and count vehicles, then turn the results into traffic analytics.

**Status: Phase 01 (live detection and tracking).** The browser streams a camera to the server and draws
tracked vehicle boxes with type, confidence and temporary ID. There is no counting, video upload,
database or public deployment yet. **Accuracy on real traffic has not been evaluated.**

## Quick start

Requires [uv](https://docs.astral.sh/uv/), which installs Python 3.12, and Node.js 24.

Terminal 1, the server:

```powershell
cd backend
uv sync
uv run python scripts/fetch_weights.py
uv run python -m roadlens
```

Terminal 2, the interface:

```powershell
cd frontend
npm ci
npm run dev
```

Then open <http://localhost:3100> and press **Start camera**.

## Documents

- [Requirements and MVP scope](docs/SRS.md)
- [Architecture](docs/ARCHITECTURE.md) and [decision records](docs/adr/)
- [Data model](docs/DATA_MODEL.md) and [API contract](docs/API_CONTRACT.md)
- [Privacy](docs/PRIVACY.md) and [threat model](docs/THREAT_MODEL.md)
- [Roadmap](docs/ROADMAP.md)
- [Development guide](docs/DEVELOPMENT.md)
- [Model and data licensing](docs/LICENSING.md)
- [Requirement traceability](docs/TRACEABILITY.md)
- [Phase 01 report](docs/phases/PHASE-01-REPORT.md)
- [Phase 00 report](docs/phases/PHASE-00-REPORT.md)

## Licence

[GNU AGPL v3.0](LICENSE) (`AGPL-3.0-only`). See [licensing notes](docs/LICENSING.md) for the model and data.
