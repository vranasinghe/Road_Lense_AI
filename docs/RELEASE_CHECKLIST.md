# Release checklist

For a public release. A person ticks each line after **doing** it, not after reading the code. States are for version 0.10.0 on 2026-12-29; the evidence is in the [Phase 10 report](phases/PHASE-10-REPORT.md).

## Before

| Check | State |
|---|---|
| All checks on GitHub pass for this exact commit | See the report |
| `CHANGELOG.md` names the version, and server and website have the same one | PASS |
| `python scripts/release_manifest.py` matches the commit, and lists only approved models | PASS |
| Backup and restore give the same totals, and what visitors deleted stays deleted | PASS |
| Rollback, also across a database change | PASS in the [rehearsal](evidence/phase-10-rehearsal.json) |
| An encrypted copy elsewhere can be fetched and restored with only the private key | PASS in the rehearsal, with a folder in place of a storage provider |
| No high or critical flaw that visitors can reach | PASS, with the exceptions in [VULNERABILITIES.md](security/VULNERABILITIES.md) |
| The owner has read and accepted those exceptions | **BLOCKED: waits for the owner** |
| The repository is public | PASS |
| **The owner approved the host, its cost and the release** | **DEFERRED by the owner on 2026-12-29** |

## On the real address, while only testers get in

All BLOCKED, as there is no host.

- [ ] `server-setup.sh` finished, and a second login with the key works
- [ ] HTTPS without a warning, and `http://` leads to it
- [ ] Without the testers' link: 403. With it: the site
- [ ] Android Chrome and iPhone Safari: every line of [DEVICES.md](DEVICES.md)
- [ ] One session reaches 5 frames a second or more (NFR-PER-04), measured there and written into [BENCHMARKS.md](BENCHMARKS.md)
- [ ] One hour with two visitors: memory level, no restarts. Then set the limits in `monitor.py` again
- [ ] Upload, sample video, history, export, delete
- [ ] A third visitor sees "busy"
- [ ] The source link in the footer opens exactly the running commit
- [ ] `/metrics` and `/docs` answer 404
- [ ] The About page names the host, the place, and how long the host keeps its own logs, as in the host's policy
- [ ] `systemctl start roadlens-backup` says `Sent`; the copy was fetched and restored once
- [ ] An alert reached the phone, and stopping the server made the outside check complain
- [ ] Rollback on the server

Then, and only with the owner's approval: empty `ROADLENS_TESTER_KEY`, deploy the same commit again, and make the release tag.

## Never claim

- That accuracy is known for Sri Lanka, or that three-wheelers and vans are recognised by the default model
- That congestion levels or speeds are validated
- That Safari or phones work, until someone has tried them
- That authorities or customers use RoadLens
