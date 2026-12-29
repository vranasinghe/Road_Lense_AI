# Development

Run these from `backend/`:

| Task | Command |
|---|---|
| Run the server | `uv run python -m app` |
| Install | `uv sync` |
| Get weights (5.5 MB, checksum verified) | `uv run python ../scripts/fetch_weights.py` |
| Get test photos (26 MB, checksum verified) | `uv run python ../scripts/fetch_samples.py` |
| Get road clips (129 MB, checksum verified) | `uv run python ../scripts/fetch_samples.py --clips` |
| Create or update the database tables | `uv run alembic upgrade head`; see [Saved history](#saved-history) |
| Test | `uv run pytest` (tests that need missing weights, photos or PostgreSQL are skipped and listed) |
| Lint and format | `uv run ruff check --config pyproject.toml . ../scripts ../ml` and `uv run ruff format --config pyproject.toml . ../scripts ../ml` |
| Types | `uv run mypy` |
| Benchmark | `uv run python ../scripts/benchmark.py --output ../docs/evidence/my-run.json` |
| Image benchmark by stage | `uv run python ../scripts/benchmark_images.py --output ../docs/evidence/my-images.json` |
| Live benchmark | `uv run python ../scripts/benchmark_live.py --output ../docs/evidence/my-live-run.json` |
| History: speed, effect on live use, and what a killed server loses (under 2 minutes; needs PostgreSQL's programs) | `uv run python ../scripts/benchmark_history.py --output ../docs/evidence/my-history.json` |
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
| Browser tests with the real model and a fake camera | `npm run e2e -- --project chromium` (uses your installed Chrome and PostgreSQL's programs; ports 3100 and 8000 must be free) |
| Try this computer's real camera, with both servers running; saves numbers, never pictures | `node e2e/real-camera.mjs ../docs/evidence/my-camera.json` |

Firefox and WebKit run the main paths: `npx playwright install firefox webkit`, then `--project firefox` or `--project webkit`. Playwright's WebKit for **Windows** has no camera
or video support, and Windows may block its Firefox, so rely on the Linux run in CI. To test the containers instead, set `ROADLENS_URL=http://localhost:8080`.

Check the containers from outside with `uv run python ../scripts/check_stack.py` in `backend/`. It restarts and kills them, and replaces their database by a backup.

Browsers only allow cameras on HTTPS or localhost. A phone on your network therefore can't use the
development address; it needs an HTTPS address for both frontend and backend.

Settings for both halves are environment variables. To change them, copy `.env.example` to `.env` in the
repository's top folder.

## Saved history

History needs PostgreSQL. Without it, everything else still works. With the server running on your computer, create a database and a user
once, choosing your own password (run it from PostgreSQL's `bin` folder, or add that to your path):

```powershell
psql -U postgres -c "CREATE ROLE roadlens LOGIN PASSWORD 'choose-one'" -c "CREATE DATABASE roadlens OWNER roadlens"
```

Put the address in `.env`, which Git ignores, then create the tables from `backend/`:

```
ROADLENS_DATABASE_URL=postgresql://roadlens:choose-one@127.0.0.1:5432/roadlens
```

```powershell
uv run alembic upgrade head
```

Run that again after an update that adds a migration. Until then the server refuses to save, and logs `history_unavailable` with the reason
`not_migrated`. Run only one server for each database.

To try it without setting anything up, start the server with a temporary database that is **deleted when it stops**:

```powershell
uv run python ../scripts/private_postgres.py python -m app
```

Tests and benchmarks use such temporary databases too. They have their own folder and port, and never touch a PostgreSQL that is already running.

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
