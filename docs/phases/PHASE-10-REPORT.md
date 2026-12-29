# Phase 10 report: operational validation and portfolio release

Date: 2026-12-29

> RoadLens 0.10.0 is finished as a project that runs on one computer with Docker. Everything for a public server is written and was rehearsed on this computer: setup, updates, rollback, encrypted copies, alerts, recovery.
> **It is not deployed.** The owner decided not to rent a server now. No phone was tried, and accuracy in Sri Lanka is still unknown.

## The three decisions

| Gate | Decision | Why |
|---|---|---|
| **Engineering** | **Ready** as a local, Docker-based project | Tests, containers, recovery and the one-hour run below |
| **Public release** | **Not ready** | No server, domain, public certificate or cloud measurement; no phone tried; the owner has not confirmed the vulnerability exceptions |
| **Model validation (research)** | **Not met.** YOLO26n stays the only approved model | No Sri Lankan data. Neither trained model passes the rules, and the rules were not changed |

## Phase objective

Finish and check the operational side of RoadLens, and prepare the portfolio, without buying, publishing or promoting anything that the owner did not approve.

## Repository state before changes

Checked first: local and remote both at `ac84c2c` (now `a848324`, see [COMMITS.md](../COMMITS.md)), clean, public. All 11 jobs of run 52490175196 had passed. That run is gone: during this phase the owner replaced the repository on GitHub by a new one,
[Road_Lense_AI](https://github.com/vranasinghe/Road_Lense_AI), and shortened its history to fewer than 20 commits. The files did not change by that. The logs confirm the counts of Phase 09: 819 backend tests, 117 frontend unit tests, 66 in Chromium, 8 in Firefox, 8 in
WebKit, 17 container checks. The instructions name an `AGENTS.md`; **there is none for the project** (`frontend/AGENTS.md` came with Next.js), so the README and `docs/` were used.

## Owner's decisions in this phase

| Question | Answer |
|---|---|
| Hosting | Not now. Finish as a local project |
| Copy of the trained models | To the owner's private cloud folder |
| Disk space | Clear the download caches of npm and uv |
| Pushing the Phase 10 commits | Yes, after the scans pass, as one commit that replaces the last one, so that the history stays below 20 |

## Architecture decisions

[0017](../adr/0017-operations-without-new-services.md): operate one server with scripts and systemd timers, not with new services. The structure of the application is unchanged. No new runtime dependency. `age` and `rclone` are installed only on a server, from Ubuntu's packages.
The picture of the final system is in the [README](../../README.md#how-it-works), and in detail in [ARCHITECTURE.md](../ARCHITECTURE.md).

## Implemented functionality

- **Deleted stays deleted.** A list of random IDs and times survives with the backups, and a restore applies it in the same transaction. Without a usable list the restore refuses.
- **Copies elsewhere:** nightly, encrypted to a key that is not on the server, read back and compared, kept 14 days. The list of deletions goes every hour.
- **Monitoring:** containers, address, certificate, disk, memory, speed, errors and age of backups, every five minutes. A message when a problem begins and ends.
- **Server setup** in one script: updates, firewall, SSH keys only, Docker, regular jobs, a deployment key that can only start commits of `main`.
- **Testers first:** a link with a key, until the owner opens the site.
- **Privacy:** production does not start until it says who hosts it and what they record. The About page shows it.
- **Rollback across a database change**, by itself when an update fails.

## Files created and modified

**Created (31):** `backend/migrations/versions/0003_deletions.py`, `backend/tests/test_operations.py`, `docs/COMMITS.md`, `docs/DEVICES.md`, `docs/EVALUATION_PLAN.md`, `docs/adr/0017-operations-without-new-services.md`, `docs/evidence/model-backup.json`, `docs/evidence/phase-10-rehearsal.json`, `docs/evidence/phase-10-soak.json`, `docs/evidence/phase-10-stack.json`, `docs/images/history.png`, `docs/images/live.png`, `docs/images/phone.png`, `docs/phases/PHASE-10-REPORT.md`, `docs/portfolio/CASE_STUDY.md`, `docs/portfolio/DEMO_VIDEO.md`, `infrastructure/monitor.py`, `infrastructure/offsite.sh`, `infrastructure/operations.env.example`, `infrastructure/postgres/deletions.sh`, `infrastructure/server-setup.sh`, `infrastructure/ssh-deploy.sh`, `infrastructure/systemd/roadlens-backup.service`, `infrastructure/systemd/roadlens-backup.timer`, `infrastructure/systemd/roadlens-deletions.service`, `infrastructure/systemd/roadlens-deletions.timer`, `infrastructure/systemd/roadlens-failed@.service`, `infrastructure/systemd/roadlens-monitor.service`, `infrastructure/systemd/roadlens-monitor.timer`, `scripts/backup_models.py`, `scripts/soak_stack.py`

**Changed (45):** `.env.example`, `.github/workflows/ci.yml`, `CHANGELOG.md`, `README.md`, `backend/Dockerfile`, `backend/app/__init__.py`, `backend/app/api/app.py`, `backend/app/core/config.py`, `backend/app/core/production.py`, `backend/app/models/tables.py`, `backend/app/repositories/history.py`, `backend/pyproject.toml`, `backend/tests/conftest.py`, `backend/tests/test_history_store.py`, `backend/tests/test_production.py`, `backend/uv.lock`, `docker-compose.production.yml`, `docker-compose.yml`, `docs/API_CONTRACT.md`, `docs/ARCHITECTURE.md`, `docs/BENCHMARKS.md`, `docs/CONFIGURATION.md`, `docs/DATA_MODEL.md`, `docs/DEPLOYMENT.md`, `docs/HOSTING.md`, `docs/PRIVACY.md`, `docs/RELEASE_CHECKLIST.md`, `docs/ROADMAP.md`, `docs/THREAT_MODEL.md`, `docs/TRACEABILITY.md`, `docs/phases/PHASE-09-REPORT.md`, `docs/security/VULNERABILITIES.md`, `frontend/Dockerfile`, `frontend/next.config.ts`, `frontend/package-lock.json`, `frontend/package.json`, `frontend/src/components/about.tsx`, `frontend/src/lib/api.ts`, `frontend/tests/about.test.tsx`, `infrastructure/Caddyfile`, `infrastructure/deploy.sh`, `infrastructure/postgres/backup.sh`, `infrastructure/postgres/restore.sh`, `infrastructure/production.env.example`, `scripts/check_stack.py`

**Removed:** none

## Commands executed

`docker compose build`, `up`; `server-setup.sh`, `deploy.sh`, `offsite.sh`, `monitor.py` and the systemd units inside an Ubuntu 24.04 container; `scripts/check_stack.py`, `scripts/soak_stack.py`, `scripts/backup_models.py`, `scripts/release_manifest.py`, `scripts/check_docs.py`, `scripts/check_licences.py`; `pytest`, `ruff`, `mypy`, `npm test`,
`npm run e2e`, `tsc`, `eslint`; `pip-audit`, `npm audit`, `trivy`, `gitleaks`, `shellcheck`, `actionlint`; with the owner's permission `npm cache clean`, `uv cache clean` and `git push`.

## Tests and actual results

| Check | Result |
|---|---|
| Backend tests | **829 passed** on Windows, 6 skipped there because they need Linux. **All 835 passed** on GitHub |
| Lint, types, format, shell scripts, workflows | Clean |
| Frontend unit tests | **118 passed** |
| Browser tests, Chromium | **66 passed**, on Windows and on GitHub |
| Browser tests, Firefox and WebKit, on GitHub | **16 passed** (8 each), simulated camera |
| Running containers from outside | **18 of 18 passed** ([record](../evidence/phase-10-stack.json)) |
| pip-audit, npm audit, licences | 1 known finding (Pillow); 0; no conflict |
| Trivy, both final images | None critical, none with a fix, no secrets. The same 239 findings as in Phase 09 |
| gitleaks, all commits | No secrets |

The run on GitHub was [52519652522](https://github.com/vranasinghe/Road_Lense_AI/actions/runs/52519652522): all 11 jobs passed. It checked the same code before the links to the new repository, the pictures and this report were added. A report cannot contain the result for the commit that it is part of,
so the final one is on the [page of all runs](https://github.com/vranasinghe/Road_Lense_AI/actions).

Failures on the way: the first one-hour run was lost when the program that had started it was closed, and was repeated in full. A short trial showed that the measuring script stored two figures under one name; that was fixed before the run that counts.

**The rehearsal** ([record](../evidence/phase-10-rehearsal.json)): a clean Ubuntu 24.04 with its own systemd, firewall and SSH, set up only by our script. Real HTTPS on `https://localhost`, with a private certificate.

| Situation | Back after | Lost |
|---|---|---|
| Update with a change of the database | 9.6 s | Nothing |
| Update that fails after changing the database | 18.2 s, by itself | Nothing |
| Rollback across the change | 8.7 s | Nothing |
| All containers and data gone | 8.3 s to deploy with images at hand, 9.6 s to fetch, decrypt and restore | Whatever came after the last backup: up to a day |
| Restart of the whole server | 4 s | Live sessions end |
| Server process killed during a session | 2.7 s | 37 of 327 frames, within the 10 s that are allowed |
| Database stopped and started | 4.0 s | Nothing: what waits is saved later |

These are times on a fast laptop. A real server also has to build the images, which takes minutes. **Not tried:** falling back to another model, because only one is approved.

The rehearsal found faults that no unit test had shown, all fixed:

- The regular jobs would have started only after the first restart of the server. No backup would have been made until then.
- The testers' link opened an empty page.
- A failed update across a database change left the site down with the script of 0.9.0. The new one returns, and says clearly when it cannot.
- If a message could not be sent, the monitor forgot that it had to send it.
- `/history/`, with a slash at the end, was "not found" (seen while making screenshots).
- The About page said that only totals are saved. The time and type of each crossing are saved too, and it now says so.

## Performance measurements

**No cloud figure exists.** Everything here is from the development laptop (i9-13900HX), limited to 2 processors. [BENCHMARKS.md](../BENCHMARKS.md) has all of it.

**One hour without a break** ([record](../evidence/phase-10-soak.json)): two visitors monitored all the time and began again whenever the ten minutes of a session were over. A third asked for a place every 20 seconds, and a video was uploaded about every five minutes. All input was synthetic.

| | |
|---|---|
| Frames analysed | 116,154, by both visitors together 32 a second. Slowest and fastest six minutes: 31.6 and 33.0 |
| Frame sent until result | 62 ms in the middle, 78 ms at the 95th percentile, from the first minutes to the last |
| Memory of the server | 370 MB after 6 minutes, 374 MB at the end, 391 MB at most while a video was analysed; the limit is 1,536 MB |
| Memory of database and website | 60 to 63 MB, 59 to 74 MB |
| Processor | Both processors fully used all the time |
| Database | 5 connections all the time; grew from 10.8 to 11.2 MB |
| Third visitor | Turned away 179 times. Let in once, when a session had just ended |
| Uploads | 13 of 13 finished, no file left |
| Restarts, warnings, errors in the log | 0, 0, 0 |
| Connections lost | 0. The server ended 10 sessions because their time was over, as it should |

The simulated visitors wait for each result, so this run cannot show how many frames a real camera would skip. The 4 MB that memory grew in 54 minutes are too few to tell a slow leak from normal variation; only days would show it.

**Slower networks,** one visitor, delay added to the server's network card, 15 s each:

| Network | Frames a second | 95th percentile |
|---|---|---|
| No added delay | 25.6 | 47 ms |
| 40 ms, as measured to Bangalore | 13.5 | 79 ms |
| 135 ms, as measured to Frankfurt | 5.7 | 172 ms |
| 100 ms, varying by 30 ms, 1% lost | 7.2 | 157 ms |

So the place of a server matters as much as its processor: from Frankfurt, one session would be just above the required 5. A rented processor is slower than this laptop's, so the result on a server can be lower.

**Disk:** drive C: had 4.6 GB free at the lowest point, because memory was full and Windows had enlarged its page file. Clearing two download caches freed about 35 GB. Docker still holds about 27 GB of unused images and 21 GB of unused build
cache, mostly of other projects, so nothing there was removed.

## Acceptance criteria results

### Engineering

| Criterion | Status | Evidence |
|---|---|---|
| Baseline commit, CI and test counts verified | PASS | Above |
| Trained models protected | PARTIAL | [model-backup.json](../evidence/model-backup.json). Both match their checksums, before and after copying. The copies had not left the computer when this was written |
| All tests pass | PASS | Tests above |
| Checks on GitHub for the final commit | PASS for the run named above; the final commit: see the page of all runs | [Runs](https://github.com/vranasinghe/Road_Lense_AI/actions) |
| Deleted sessions stay deleted after a restore | PASS | `check_stack.py`, `test_history_store.py`, rehearsal: 404 and 401 after the restore |
| Encrypted copies elsewhere, with integrity check, retention and failure notice | PARTIAL | All of it worked in the rehearsal, with a second folder as "elsewhere". A real storage provider was never used |
| Monitoring with alerts | PARTIAL | Failed backup, lost database and their end were reported. The limits need a real server |
| Server hardening script | PASS in the rehearsal | `server-setup.sh`; Docker's group is as strong as `root`, which [DEPLOYMENT.md](../DEPLOYMENT.md#first-deployment) explains |
| Rollback and disaster recovery | PASS in the rehearsal | Table above |
| One-hour stability | PASS on this computer | [phase-10-soak.json](../evidence/phase-10-soak.json). A server was not measured |
| 30-day retention unchanged | PASS | `test_history_store.py` |
| Uploaded files removed after success, error and cancelling | PASS | `test_videos.py`, `check_stack.py`, and no file left after each upload of the one-hour run |
| Release manifest | PASS | `scripts/release_manifest.py`; GitHub makes it for each commit, with the lists of materials, in the file `containers` of the run |

### Public release

| Criterion | Status | Evidence |
|---|---|---|
| Host compared, with prices of the day | PASS | [HOSTING.md](../HOSTING.md) |
| Host rented, deployed | DEFERRED | Owner's decision |
| Domain `roadlens.venuja.online` | DEFERRED | Free: it has no DNS record. Nothing was changed |
| HTTPS with a public certificate | BLOCKED | No host |
| 5 frames a second on the host (NFR-PER-04) | BLOCKED | No host. Laptop figures do not count |
| Android Chrome | UNVALIDATED | [DEVICES.md](../DEVICES.md) has the test sheet, and a way to try it now with a cable |
| iPhone Safari | UNVALIDATED | Needs a public address |
| Privacy text names the real host | BLOCKED | Production enforces that something is written; the owner must make it true |
| No reachable high or critical flaw | PASS, as far as scans and reading show | [VULNERABILITIES.md](../security/VULNERABILITIES.md) |
| Owner accepts the four exceptions | BLOCKED | Waits for the owner |
| Release approved, tag made | DEFERRED | No tag was made |

### Research

| Criterion | Status | Evidence |
|---|---|---|
| Evaluation plan for Sri Lanka | PASS | [EVALUATION_PLAN.md](../EVALUATION_PLAN.md) |
| Detection, counting and tracking accuracy in Sri Lanka | UNVALIDATED | No data |
| Three-wheelers and vans | UNVALIDATED | The default model does not know them |
| Congestion levels, speed | UNVALIDATED | No labels or reference speeds |
| Promotion of a trained model | DEFERRED | The rules are not met |

### Portfolio

| Criterion | Status | Evidence |
|---|---|---|
| README with real screens, diagram, model comparison and limits | PASS | [README](../../README.md) |
| Portfolio text | PASS | [CASE_STUDY.md](../portfolio/CASE_STUDY.md). Not put on the website; the owner does that |
| Video script | PASS | [DEMO_VIDEO.md](../portfolio/DEMO_VIDEO.md) |
| Video | BLOCKED | The owner records it |

## Security and privacy findings

- **Accepted for now, until 2027-03-31:** one flaw in Pillow and three in a library of Caddy. None has a fix, and none can be reached by a visitor in our setup. Looked at again on 2026-12-29; nothing changed. Debian's packages in the server image have findings without a fix.
- **RoadLens is not free of vulnerabilities.** Passing scans do not show that. No independent person has reviewed it.
- If a server is lost, deletions of its last hour could come back with a backup.
- The host will keep records of connections that RoadLens cannot see. The privacy text says so.
- A testers' link can be passed on. It is not a login.
- Secret scans of all commits found nothing. Road footage and trained models are not in Git.

## Remaining limitations

- No real server, network, storage provider, alert service, phone or Safari was used.
- One hour is the longest run. Days were not tested.
- The rehearsal ran in a container on Windows' Linux, not on a separate machine. Its firewall rules were installed, but not attacked from outside.
- The limits in `monitor.py` come from this laptop.
- One process holds all sessions, so an update ends them.
- Accuracy in real use is unknown.

## What the owner has to do

1. **Check that the model copies have left this computer.** The two files are in the private cloud folder and match their checksums, but its sync program was not running, so they were still marked "Sync pending".
2. Read [VULNERABILITIES.md](../security/VULNERABILITIES.md) and accept the four exceptions, or not.
3. Try an Android phone with [the test sheet](../DEVICES.md).
4. Record the video, and add the project to the website.
5. For a public site, later: rent a server, set the DNS record, choose storage and an alert service, then follow [DEPLOYMENT.md](../DEPLOYMENT.md) and the [checklist](../RELEASE_CHECKLIST.md).

## Completion status

**Engineering: ready as a local project. Public release: deferred by the owner. Model accuracy in Sri Lanka: not validated.**

## Recommended next phase

No new features. First the Sri Lankan evaluation, beginning with the small step in the [plan](../EVALUATION_PLAN.md): three places, 300 vehicles, with permission. It is the only thing that can turn "works" into "is accurate". A public server is worth its cost after a phone has been tried.
