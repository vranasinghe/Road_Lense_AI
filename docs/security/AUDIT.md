# Security audit, Phase 09

Date: 2026-12-29. Done by the same assistant that wrote the code, not by an independent person. Threats are numbered in the [threat model](../THREAT_MODEL.md); known flaws in packages are in
[VULNERABILITIES.md](VULNERABILITIES.md).

## What was found and done

| # | Finding | Severity | Result |
|---|---|---|---|
| 1 | An experimental model could be switched on by a variable on any server | High | Refused in testing and production; approval comes only from the recorded evaluation |
| 2 | One visitor could take every live place and upload place | High | One of each for a visitor, 10 minutes for a session |
| 3 | Unlimited requests and reconnects from one visitor | Medium | Limits per minute, answered with 429 |
| 4 | Behind a proxy, every visitor had the proxy's address | Medium | A named proxy network is trusted, nobody else |
| 5 | The video decoder had no memory limit | High | 1.5 GB of address space, and it is the first to be stopped when memory runs out |
| 6 | Nothing refused work when memory ran low | Medium | "Busy" above 90% |
| 7 | Inline scripts were allowed by the page policy | Medium | Only scripts with a known SHA-256 |
| 8 | API pages and the picture endpoint were open | Low | Only in development |
| 9 | A backup made during a session would have held temporary vehicle numbers | Medium (privacy) | They are left out of every backup |
| 10 | The released Caddy contained 19 known flaws, 5 of them high in Go's own library | Medium | Built here with current parts; 3 remain, not reachable |
| 11 | Backups could not be written at all: wrong owner of the folder | High (reliability) | Found by the first real test, fixed |
| 12 | Actions in CI could change under the same name | Medium | Fixed to commits; no job has a secret |
| 13 | A library wrote unstructured lines to the log | Low | Silenced in the image; library logs are JSON |
| 14 | A visitor who left could hold their place for 30 more seconds, about one time in 50 | Medium (availability) | The page also says goodbye by a separate request; 0 of 508 tries, [phase-09-leaving.json](../evidence/phase-09-leaving.json) |

## How it was checked

| Check | Evidence |
|---|---|
| 17 checks against the running containers | `scripts/check_stack.py`, [phase-09-stack.json](../evidence/phase-09-stack.json) |
| Settings and limits | `backend/tests/test_production.py`, `test_guard.py` |
| Static analysis | Ruff's security rules (`S`), strict mypy, ESLint, Trivy on the Dockerfiles, actionlint on the workflows |
| Secrets | gitleaks on every commit |
| Licences | `scripts/check_licences.py` |

## Not done

- No independent review and no penetration test.
- No fuzzing of the video decoder with damaged files beyond the tests.
- No attack from many addresses at once.
- Nothing was tested on a public address, because there is none.
- Docker Compose files are not covered by Trivy's configuration rules; `check_stack.py` checks their effect instead.
