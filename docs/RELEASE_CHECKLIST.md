# Release checklist

For every public release. A person ticks each line after **doing** it, not after reading the code. The states below are for version 0.9.0 on 2026-12-29.

## Before

| Check | State |
|---|---|
| All checks on GitHub pass for this exact commit | See the [phase report](phases/PHASE-09-REPORT.md) |
| `CHANGELOG.md` names the version, and server and website have the same one | PASS |
| `python scripts/release_manifest.py` matches the commit, and lists only approved models | See the phase report |
| Backup and restore give the same totals | PASS |
| Rollback was tried | See the phase report |
| No high or critical flaw that visitors can reach | PASS, with the exceptions in [VULNERABILITIES.md](security/VULNERABILITIES.md) |
| The repository is public | PASS: it is public on GitHub |
| **The owner approved the host, its cost and the release** | **BLOCKED: not asked for yet** |

## On the real address

| Check | State |
|---|---|
| HTTPS without a warning, and `http://` leads to it | BLOCKED: no host |
| Android Chrome and iPhone Safari: camera, line, counts, stop | BLOCKED: no host |
| One session reaches 5 frames a second or more (NFR-PER-04) | BLOCKED: no host |
| Upload, sample video, history, export, delete | BLOCKED: no host |
| A third visitor sees "busy" | BLOCKED: no host |
| The source link in the footer opens exactly the running commit | BLOCKED: no host |
| `/metrics` and `/docs` answer 404 | BLOCKED: no host |
| The privacy text names the host, and how long the host keeps its own logs | BLOCKED: no host |
| A backup runs every night, and a copy leaves the server | BLOCKED: no host |
| Rollback on the server | BLOCKED: no host |

## Never claim

- That accuracy is known for Sri Lanka, or that three-wheelers and vans are recognised by the default model
- That congestion levels or speeds are validated
- That Safari or phones work, until someone has tried them
