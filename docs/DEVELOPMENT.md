# Development

Run these from `backend/`:

| Task | Command |
|---|---|
| Run the server | `uv run python -m app` |
| Install | `uv sync` |
| Get weights (5.5 MB, checksum verified) | `uv run python ../scripts/fetch_weights.py` |
| Get test photos (26 MB, checksum verified) | `uv run python ../scripts/fetch_samples.py` |
| Get road clips (129 MB, checksum verified) | `uv run python ../scripts/fetch_samples.py --clips` |
| Test | `uv run pytest` (tests that need missing weights or photos are skipped and listed) |
| Lint and format | `uv run ruff check --config pyproject.toml . ../scripts ../ml` and `uv run ruff format --config pyproject.toml . ../scripts ../ml` |
| Types | `uv run mypy` |
| Benchmark | `uv run python ../scripts/benchmark.py --output ../docs/evidence/my-run.json` |
| Image benchmark by stage | `uv run python ../scripts/benchmark_images.py --output ../docs/evidence/my-images.json` |
| Live benchmark | `uv run python ../scripts/benchmark_live.py --output ../docs/evidence/my-live-run.json` |
| Uploads: speed, effect on live use, and anything left behind (about 1 minute) | `uv run python ../scripts/check_uploads.py load --output ../docs/evidence/my-uploads.json` |
| Uploaded counts against the evaluation's (needs the clips) | `uv run python ../scripts/check_uploads.py compare --output ../docs/evidence/my-comparison.json` |
| Counts against labelled clips (about 3 minutes on the CPU) | `uv run python ../ml/evaluation/evaluate_clips.py --output ../docs/evidence/my-clips.json`. Add `--sizes 960` or `--device cuda` to vary it |
| Congestion against labelled windows, and whether supervised models may be compared | `uv run python ../ml/evaluation/evaluate_congestion.py --output ../docs/evidence/my-congestion.json`. Add `--device cuda` on a GPU |
| Counting under simulated faults | `uv run python ../ml/evaluation/simulate_counting.py --output ../docs/evidence/my-simulation.json` |

Start the server with `python -m app`, not the `uvicorn` command: it sets message limits and keeps
client addresses out of the logs.

**Try the image endpoint** with the server running, in PowerShell from the top folder:

```powershell
$token = (Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/v1/workspaces).token
Invoke-RestMethod -Method Post "http://127.0.0.1:8000/api/v1/detections?image_size=1280" -InFile data/samples/chiangmai.jpg -ContentType image/jpeg -Headers @{Authorization="Bearer $token"} | ConvertTo-Json -Depth 5
```

Run these from `frontend/`:

| Task | Command |
|---|---|
| Install | `npm ci` |
| Run on <http://localhost:3100> | `npm run dev` |
| Unit tests, types, lint | `npm test`, `npm run typecheck`, `npm run lint` |
| Browser tests with the real model and a fake camera | `npm run e2e` (uses your installed Chrome; ports 3100 and 8000 must be free) |
| Try this computer's real camera, with both servers running; saves numbers, never pictures | `node e2e/real-camera.mjs ../docs/evidence/my-camera.json` |

Browsers only allow cameras on HTTPS or localhost. A phone on your network therefore can't use the
development address; it needs an HTTPS address for both frontend and backend.

Settings for both halves are environment variables. To change them, copy `.env.example` to `.env` in the
repository's top folder.

## GPU

The lockfile pins CPU PyTorch. For an NVIDIA GPU, make a second environment with a CUDA build that your
driver supports. These versions were tested with an RTX 4060 Laptop GPU and driver 560.94:

```powershell
uv venv --python 3.12 .venv-gpu
uv pip install --python .venv-gpu torch==2.14.1+cu126 torchvision --index-url https://download.pytorch.org/whl/cu126
uv pip install --python .venv-gpu -e .
.venv-gpu/Scripts/python -m app
```

`ROADLENS_DEVICE=auto` uses the GPU when it works and otherwise falls back to the CPU. The project should
stay outside OneDrive, which would sync gigabytes of packages.
