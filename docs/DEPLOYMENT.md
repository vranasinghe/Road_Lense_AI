# Running and deploying

## On this computer

Needs Docker with Compose 2.24 or later, about 6 GB of disk, and nothing else.

```powershell
docker compose up --build --wait
```

Open <http://localhost:8080>. `docker compose down` stops it and keeps the saved history; adding
`--volumes` also deletes the history, its backups and the passwords.

Docker Desktop on Windows and Mac hides visitors' addresses, so there everyone counts as one visitor.

## Containers

| Service | Job | Reachable from |
|---|---|---|
| `web` | Caddy: serves the finished pages, handles HTTPS, passes `/api` on | The internet |
| `backend` | RoadLens and its model, one process | `web` |
| `db` | PostgreSQL | `backend` |
| `secrets`, `migrate` | Run once at every start: make the passwords, update the tables | Nothing |
| `backup`, `restore` | Run only when asked | `db` |

All run without root rights (`secrets` needs them for a moment to hand over files, without a network),
with a read-only disk. `backend` and `db` cannot reach the internet.

## First deployment

**Not done yet: no host has been chosen or approved.** [HOSTING.md](HOSTING.md) compares some.

1. Rent a Linux server with the size in [BENCHMARKS.md](BENCHMARKS.md#recommended-size). Let only ports 22, 80
   and 443 through its firewall. Turn on disk encryption if the host offers it.
2. Install Docker Engine from Docker's own packages.
3. Point the domain's DNS record to the server.
4. As a user who may use Docker:

   ```bash
   git clone https://github.com/vranasinghe/Road-Lense-AI.git roadlens
   cd roadlens
   cp infrastructure/production.env.example .env   # then set ROADLENS_DOMAIN
   ./infrastructure/deploy.sh "$(git rev-parse HEAD)"
   ```

5. Go through [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) on the real address, with a real phone.

`deploy.sh` saves a backup, builds the images of that commit, updates the tables, waits until all is
healthy, and checks that the server reports the commit it was asked for. If any of that fails, it returns to the
version from before. Live sessions end during the change; saved history stays.

## From GitHub, with approval

The `deploy` workflow runs the same script over SSH. It starts only by hand, only for a commit on `main`
whose checks have all passed, and only after a person approves it. To set it up, make an environment named `production` in
the repository's settings with yourself as required reviewer, the variables `DEPLOY_HOST` and `DEPLOY_USER`,
and the secrets `DEPLOY_KEY` and `DEPLOY_KNOWN_HOSTS`. Until then it stops at the first step.

## Rollback

```bash
./infrastructure/deploy.sh EARLIER_COMMIT
```

The earlier images are still on the server, so this takes seconds. Remove old ones with `docker image rm`, but keep the last.

**When the newer version changed the tables**, the earlier one may not understand them. `ls backend/migrations/versions` in both
versions shows it. Then restore the backup that `deploy.sh` made before the change, or undo the migration with
the newer image first:

```bash
docker compose -f docker-compose.yml -f docker-compose.production.yml run --rm migrate python -m alembic downgrade REVISION
```

**The model** goes back with the version, because its file is inside the image. Only approved models can run at all.

## Backup and restore

```bash
docker compose -f docker-compose.yml -f docker-compose.production.yml run --rm backup
```

It saves totals, crossings and session names. It holds **no** pictures, and **no** temporary vehicle numbers, even if a session
is running. Backups older than 14 days are deleted. Run it every night with `cron`.

The files are in the `backups` volume, on the same disk as the database. Copy them somewhere else, or a broken disk takes both:

```bash
docker run --rm -v roadlens_backups:/from:ro -v "$PWD:/to" alpine cp -r /from /to/backups
```

To restore, stop the server first. It replaces everything, or changes nothing if it fails:

```bash
docker compose -f docker-compose.yml -f docker-compose.production.yml stop backend
docker compose -f docker-compose.yml -f docker-compose.production.yml run --rm restore roadlens-20270101T020000Z.sql.gz
docker compose -f docker-compose.yml -f docker-compose.production.yml up -d --wait
```

A restore brings back sessions that visitors deleted after the backup was made. The server deletes those past their 30 days again
by itself, but not the others. After a restore, tell visitors on the site, or delete sessions saved before the restore.

## When something is wrong

| Sign | Look at | Do |
|---|---|---|
| The page says the server cannot be reached | `docker compose ps`, then `docker compose logs backend` | A line starting "RoadLens did not start" names the setting to change |
| No certificate | `docker compose logs web` | Check the DNS record, and that ports 80 and 443 are open |
| "History is unavailable" | `docker compose logs db` | Monitoring goes on. What is waiting is saved when the database returns |
| `backend` restarts again and again | `docker inspect -f "{{.State.OOMKilled}}" roadlens-backend-1` | If `true`, lower the session limits or use a larger server |
| Visitors often see "busy" | `/metrics`, or `live_sessions` in the logs | Measure before raising a limit |
| A leak of any kind is suspected | | `docker compose stop web` closes the site at once and keeps everything for study |

To see the metrics, put a random `ROADLENS_METRICS_TOKEN` in `.env` and start again, then:

```bash
docker compose exec backend python -c "import os,urllib.request as u; print(u.urlopen(u.Request('http://127.0.0.1:8000/metrics',headers={'Authorization':'Bearer '+os.environ['ROADLENS_METRICS_TOKEN']})).read().decode())"
```
