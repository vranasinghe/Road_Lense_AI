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
| `backup`, `deletions`, `restore` | Run only when asked | `db` |

All run without root rights (`secrets` needs them for a moment to hand over files, without a network),
with a read-only disk. `backend` and `db` cannot reach the internet.

## First deployment

**Not done yet.** The owner decided on 2026-12-29 not to rent a server for now ([HOSTING.md](HOSTING.md)). All steps except the domain, the public certificate and a real storage provider were [rehearsed](evidence/phase-10-rehearsal.json) in a clean Ubuntu 24.04 on the development computer.

1. Rent an Ubuntu 24.04 server with the size in [BENCHMARKS.md](BENCHMARKS.md#recommended-size), and give it your SSH key.
   Let only ports 22, 80 and 443 through the host's own firewall. Turn on disk encryption if the host offers it.
2. Point the domain's DNS record (type A, and AAAA if the server has IPv6) to the server, and wait until it resolves.
3. As `root` on the server:

   ```bash
   apt-get update && apt-get install -y git
   git clone https://github.com/vranasinghe/Road_Lense_AI.git /home/roadlens/roadlens
   bash /home/roadlens/roadlens/infrastructure/server-setup.sh
   ```

   It installs updates (and does so every day, with a restart at 21:30 UTC if one is needed), Docker, a firewall and the regular jobs, and turns off SSH passwords.
   Keep this window open, and check in a second one that you can still log in.
4. As the user `roadlens` (`su - roadlens`):

   ```bash
   cd roadlens
   cp infrastructure/production.env.example .env && chmod 600 .env   # then fill in the empty lines
   ./infrastructure/deploy.sh "$(git rev-parse HEAD)"
   ```

5. Set up [copies away from the server](#a-copy-away-from-the-server) and [monitoring](#monitoring).
6. Go through [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) on the real address, with real phones.

**Testers first.** While `ROADLENS_TESTER_KEY` is set, only people who opened `https://THE-ADDRESS/enter/THE-KEY` get in; it leaves a cookie for
14 days. To open the site to everyone, empty the line in `.env` and run `deploy.sh` with the same commit again. That is the release, so it needs the owner's approval.

**Who can do what.** Whoever may use Docker can become `root`. So `roadlens` has no password, and the key of the GitHub workflow is tied to
[ssh-deploy.sh](../infrastructure/ssh-deploy.sh): it can start a commit from `main`, and nothing else. Docker also opens its ports past the server's firewall; only 80 and 443 are
named in the Compose files.

`deploy.sh` saves a backup, builds the images of that commit, updates the tables, waits until all is
healthy, and checks that the server reports the commit it was asked for. If any of that fails, it returns to the
version from before. Live sessions end during the change; saved history stays.

## From GitHub, with approval

The `deploy` workflow runs the same script over SSH. It starts only by hand, only for a commit on `main`
whose checks have all passed, and only after a person approves it. To set it up, make an environment named `production` in
the repository's settings with yourself as required reviewer, the variables `DEPLOY_HOST` and `DEPLOY_USER`,
and the secrets `DEPLOY_KEY` and `DEPLOY_KNOWN_HOSTS`. Make the key only for this (`ssh-keygen -t ed25519`), and give its public half to the server:
`server-setup.sh "ssh-ed25519 ..."`. `DEPLOY_USER` is `roadlens`. Until then the workflow stops at the first step.

## Rollback

```bash
./infrastructure/deploy.sh EARLIER_COMMIT
```

The earlier images are still on the server, so this takes seconds. Remove old ones with `docker image rm`, but keep the last.

**When the newer version changed the tables**, `deploy.sh` first lets it undo that, because an earlier version refuses tables it does not know. If data would no longer fit, it
stops and changes nothing. Then restore the backup that was made before the change. Going back to 0.9.0 also drops the list of [deleted sessions](#what-visitors-deleted-stays-deleted), so
do not restore a backup there.

**The model** goes back with the version, because its file is inside the image. Only approved models can run at all.

## Backup and restore

```bash
docker compose -f docker-compose.yml -f docker-compose.production.yml run --rm backup
```

It saves totals, crossings and session names. It holds **no** pictures, and **no** temporary vehicle numbers, even if a session
is running. Backups older than 14 days are deleted. On a server, a timer runs it every night at 20:30 UTC.

### A copy away from the server

The `backups` volume is on the same disk as the database, so a broken disk takes both. [offsite.sh](../infrastructure/offsite.sh) encrypts each backup, sends it to storage that you
choose, and reads it back to check it.

1. **On your own computer**, not the server: `age-keygen -o roadlens-backup.key`. Keep this file safe, in two places. Without it no copy can ever be read. Whoever has only the server or the storage cannot read them.
2. On the server, as `roadlens`: `rclone config`, for your storage. Name it `offsite`. Give it access to one folder only, and turn off the storage's own version history, or deleted copies live on there.
3. In `/etc/roadlens.env`, set `ROADLENS_OFFSITE=offsite:roadlens` and the public key (`age1...`) as `ROADLENS_OFFSITE_KEY`.
4. As `root`: `systemctl start roadlens-backup && journalctl -u roadlens-backup -n 5` must say `Sent`.

### What visitors deleted stays deleted

RoadLens remembers the random ID and time of every deletion for 30 days, and nothing else about it. After that no backup can matter, since a restored session would be too old to keep. A
restore deletes those sessions again in the same step, before anyone can see them. The list goes to the other storage **every hour**, so it also covers a lost server.

If neither the database nor a list newer than the backup is there, the restore refuses. `WITHOUT_DELETIONS=yes` overrides that. Use it only if you can accept, and tell visitors, that something they deleted
may be back. **What remains:** if the server is lost, deletions from its last hour can come back. Only the same visitor's browser could open them.

### Restore

To restore, stop the server first. It replaces everything, or changes nothing if it fails:

```bash
docker compose -f docker-compose.yml -f docker-compose.production.yml stop backend
docker compose -f docker-compose.yml -f docker-compose.production.yml run --rm restore roadlens-20270101T020000Z.sql.gz
docker compose -f docker-compose.yml -f docker-compose.production.yml up -d --wait
```

**After losing the server:** make a new one with the steps above, put the private key on it for a moment, and as `roadlens` with the variables of `/etc/roadlens.env`:

```bash
./infrastructure/offsite.sh list
./infrastructure/offsite.sh fetch roadlens-20270101T020000Z /path/to/roadlens-backup.key
```

Then restore as above and remove the key from the server.

## Monitoring

[monitor.py](../infrastructure/monitor.py) looks every five minutes at the containers, the public address and its certificate, disk, memory, speed, errors and the age of the backups. It tells you when a problem begins and
when it ends. `journalctl -u roadlens-monitor` has every look as one line of JSON. Set in `/etc/roadlens.env`:

- `ROADLENS_ALERT_URL`: gets each message as a POST, such as a private topic of [ntfy](https://ntfy.sh) on your phone
- `ROADLENS_PING_URL`: called after every look, such as a check of [healthchecks.io](https://healthchecks.io). **It is the only one that notices a server that is down.**

The limits are at the top of the file. Those for speed follow from the five frames a second that one session needs. Set them again after measuring on the server.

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
