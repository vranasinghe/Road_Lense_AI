# Development

Run these from `backend/`:

| Task | Command |
|---|---|
| Run the server | `uv run python -m roadlens` |
| Install | `uv sync` |
| Get weights (5.5 MB, checksum verified) | `uv run python scripts/fetch_weights.py` |
| Test | `uv run pytest` |
| Lint and format | `uv run ruff check .` and `uv run ruff format .` |
| Types | `uv run mypy` |
| Benchmark | `uv run python scripts/benchmark.py --output ../docs/evidence/my-run.json` |
| Live benchmark | `uv run python scripts/benchmark_live.py --output ../docs/evidence/my-live-run.json` |
| Counting under simulated faults | `uv run python scripts/simulate_counting.py --output ../docs/evidence/my-simulation.json` |

Start the server with `python -m roadlens`, not the `uvicorn` command: it sets message limits and keeps
client addresses out of the logs.

Run these from `frontend/`:

| Task | Command |
|---|---|
| Install | `npm ci` |
| Run on <http://localhost:3100> | `npm run dev` |
| Unit tests, types, lint | `npm test`, `npm run typecheck`, `npm run lint` |
| Browser tests with the real model and a fake camera | `npm run e2e` (uses your installed Chrome; ports 3100 and 8000 must be free) |

Browsers only allow cameras on HTTPS or localhost. A phone on your network therefore can't use the
development address; it needs an HTTPS address for both frontend and backend.

Settings are `ROADLENS_*` environment variables; see `backend/.env.example`.

## GPU

The lockfile pins CPU PyTorch. For an NVIDIA GPU, make a second environment with a CUDA build that your
driver supports. These versions were tested with an RTX 4060 Laptop GPU and driver 560.94:

```powershell
uv venv --python 3.12 .venv-gpu
uv pip install --python .venv-gpu torch==2.14.1+cu126 torchvision --index-url https://download.pytorch.org/whl/cu126
uv pip install --python .venv-gpu -e .
.venv-gpu/Scripts/python -m roadlens
```

`ROADLENS_DEVICE=auto` uses the GPU when it works and otherwise falls back to the CPU. The project should
stay outside OneDrive, which would sync gigabytes of packages.
