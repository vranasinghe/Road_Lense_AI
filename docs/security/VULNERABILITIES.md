# Known vulnerabilities

State on 2026-12-29. **RoadLens is not free of known vulnerabilities.** This page lists what the scanners find, what was
fixed, and what is accepted and why. Scans run on every change and every Monday; an exception ends on its date, and the check then fails until
someone looks again.

## Summary

| Where | Tool | Result |
|---|---|---|
| Python packages | pip-audit | 1 finding, no fix (Pillow, below) |
| PyTorch CPU builds, which pip-audit skips | Trivy, on `uv.lock` | None |
| npm packages | npm audit | None |
| Website image, system packages | Trivy | None. It had 12, fixed by an update during the build |
| Website image, Caddy | Trivy | 3, no fix (go-jose, below). Caddy's own release had 19; it is now built here from the same version with current libraries and Go 1.27.5 |
| Server image, system packages | Trivy | 235, none with a fix (Debian, below) |
| Secrets in all commits and both images | gitleaks, Trivy | None |

Every finding of the image scans: [phase-09-images.json](../evidence/phase-09-images.json).

## Accepted, with an end date of 2027-03-31

**Reviewed again on 2026-12-29 for Phase 10:** the final images of 0.10.0 were scanned, with the same findings as before: 235 in Debian, 1 in Pillow, 3 in Caddy. None is critical and none has a fix. Pillow 13.0.0 is still the newest version, Caddy 2.11.9 too, and go-jose version 3 has no fix. **The owner has not yet confirmed these exceptions.** Before a public release they must.

### Pillow: CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9)

- **What:** dividing the most negative 32-bit number by -1 in Pillow's `ImageMath` crashes the process. It cannot read or change data. All versions up to 13.0.0 are affected. Its authors call it low, Trivy medium.
- **Fix:** written upstream ([pull request 10641](https://github.com/python-pillow/Pillow/pull/10641)) but in no release yet.
- **Can a visitor reach it?** No. RoadLens uses Pillow only to read JPEG, PNG and WebP pictures. A search of our code and all installed packages finds no use of `ImageMath` outside Pillow itself.
- **What we did:** the affected compiled file, `PIL/_imagingmath`, is deleted while the server image is built. The build fails if the file is ever renamed.
- **What remains:** a development computer still has the file. Risk: very low.
- **Ends when:** Pillow releases the fix. Update, then remove the exception and the deletion.

### go-jose v3: CVE-2026-116585, -116586, -116587

- **What:** crafted keys or tokens make a program use much processor time or memory. One is high, two are medium.
- **Fix:** none in version 3.
- **Can a visitor reach it?** Not in our setup. Caddy uses it inside its own private certificate authority. That works only for the address `localhost`, and its network service is not switched on. Certificates for real domains
  come from a public authority through other code.
- **What remains:** low. Reading Caddy's list of imports supports this; no attack was tried.
- **Ends when:** Caddy moves to version 4.

## Debian packages in the server image

Trivy lists 53 high, 83 medium, 68 low and 31 unrated findings, and **no critical one**. Debian has released no fix for any. Many are the same flaw counted once for each package. The high ones are in
util-linux (`mount`, `login`), systemd, ncurses, Perl and SQLite.

Why they are not blocking: RoadLens never runs these programs or opens an SQLite file. The process is not root, cannot gain rights, has a read-only disk, and cannot reach the internet. An attacker would first need
to run code inside the container. CI therefore ignores findings **without** a fix and fails on any high or critical one **with** a fix. A smaller base image without these packages would be
better, and is worth trying when PyTorch supports one.

## Keeping up

- Base images, actions and tools are fixed to exact versions, so they do not update by themselves. When the weekly check fails, update the digest and run everything again.
- A flaw that visitors can reach, high or critical, with a fix: update and deploy the same week. If it is being used in attacks: stop the site first (`docker compose stop web`).
