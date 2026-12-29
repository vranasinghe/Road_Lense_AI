# Threat model

Scope: the planned public demo. Only the controls marked **built** exist today. Phase 10 added T-27 to T-30. The Phase 09 review is in [security/AUDIT.md](security/AUDIT.md).

**Assets:** visitors' footage, count data, workspace tokens, server capacity, the integrity of
published results.
**Trust boundaries:** browser to server; server to database; server to downloaded packages and
weights. All browser input is untrusted, including frames, times and names.

| ID | Threat | Severity | Control | Check |
|---|---|---|---|---|
| T-01 | Flood of sessions, uploads or workspaces exhausts the CPU | High | Limits on live sessions, open connections, frame rate, messages, workspaces per address and videos held; newest-frame-only waiting; uploads give way to live video; one session, one upload and 600 requests a minute for each visitor; 10 minutes a session; "busy" above 90% of memory (**built and tested**) | Load test past each limit |
| T-02 | Small image that expands to a huge one | High | Byte limit, then read dimensions before decoding, for live frames and image files. One image file at a time, with 10 s to arrive | **Built and tested** |
| T-03 | Malicious video exploits the native decoder | High | Separate decoder process with an allowed list of containers, codecs and local files only; limits on size, length, dimensions, threads and time; stopped with its session; 1.5 GB of memory; a container without root rights, a writable disk or a way out (**built and tested**) | Malformed-file tests; fuzzing not done |
| T-04 | Altered model file runs code when loaded | High | Pinned SHA-256 checked before loading | **Built and tested** |
| T-05 | Reading another visitor's session, live or saved | High | Workspace check in every query; 404 response; random UUIDs | **Built and tested** |
| T-06 | Another website opens a WebSocket from a visitor's browser | Medium | `Origin` list, and a token in the first message | **Built and tested** |
| T-07 | Token theft | Medium | Never in URLs or logs, hashed in the database, content security policy that limits connections to the API and scripts to known checksums | **Built and tested**; the development server still allows inline scripts |
| T-08 | Script in a session or line name | Medium | React escaping; no raw HTML | **Built**: length limits and React escaping; names are never logged, which a test checks |
| T-09 | Spreadsheet formula in an exported name | Medium | Neutralise leading `=`, `+`, `-`, `@`, tab, return and full-width forms, also after spaces; names cannot contain control characters | **Built and tested** |
| T-10 | Upload path or filename tricks | Medium | The file name is never sent; server-made name in a private folder | **Built and tested** |
| T-11 | Footage left on disk after a crash | Medium | Delete at the end of each analysis, at startup and shutdown, and after 1 hour at most | **Built and tested** |
| T-12 | Vulnerable or malicious dependency | Medium | Lockfiles, images, actions and tools fixed to exact versions; weekly scans; list of materials; no runtime installs | **Built and tested**; see [VULNERABILITIES.md](security/VULNERABILITIES.md) |
| T-13 | Errors reveal internal details | Low | Generic messages; cause only in logs | **Built and tested** |
| T-14 | Fake counts from a modified client | Low | Accepted: it affects only that visitor's workspace. Public claims come only from evaluation files | None |
| T-16 | Crafted counting input: bad coordinates, tangled polygons, too many lines, endless tracks or time | Medium | Strict validation, 4 lines and 4 regions of 12 points at most, 8 KB messages inside the message rate limit, bounded tracks and minutes, capped capture time | **Built and tested** |
| T-17 | An estimate is taken for a fact: a congestion level or speed is used for a safety or legal decision | Medium | Labelled as an untested estimate in the page and `validated: false` in the API; withheld with a reason when data is poor; no speed of a single vehicle; enforcement is out of scope (**built and tested**) | Validation in SRS section 6 |
| T-18 | Crafted speed or alert settings | Low | Strict types and limits, unknown fields refused, bounded records and alerts | **Built and tested** |
| T-15 | Demo data mistaken for real traffic | Medium | `sample` source set by the server; marked in the list, above the data, in every API answer and in every CSV row | **Built and tested** |
| T-19 | SQL injection through names, filters or cursors | High | Parameters only, through SQLAlchemy; strict types for every filter | **Built and tested** |
| T-20 | Database address or password leaks through errors or logs | High | Kept as a secret setting; logs name only the kind of error; visitors get a general message | **Built and tested** |
| T-21 | Costly history queries or endless stored rows | Medium | At most 1,500 intervals an answer, 50,000 in a CSV and 100 sessions a page; limits on waiting records; deletion after 30 days Requests are limited for each visitor | **Built and tested**; stored sessions have no limit per visitor |
| T-22 | A changed or malicious model file or dataset | High | Only versions in `models.json`, with SHA-256 checked before loading; dataset files checked against the publisher's checksums, and downloads only over HTTPS from one named host | **Built and tested** |
| T-23 | An unsafe setting reaches the public server: experimental model, open origin, weak password, no limits | High | Production mode refuses to start and names each problem; approval is recorded with the model | **Built and tested** |
| T-24 | A visitor pretends to have another address, to escape a limit or use up someone else's | Medium | Only the named proxy network is believed | **Built and tested** |
| T-25 | The database is reached from outside, or a stolen server account takes over the database | High | No port, a network without internet, generated passwords, an account without administrator rights | **Built and tested** |
| T-26 | A change to the build or the CI sneaks in code | High | Actions fixed to commits, no secrets in checks, deployment only by hand after approval from commits on `main` that passed | **Built**; deployment from GitHub not tried |
| T-27 | Backups keep what was deleted, or let someone follow a vehicle | Medium | No temporary vehicle numbers in a backup; deleted after 14 days; a restore applies all later deletions again, and refuses if it cannot know them | **Built and tested** |
| T-28 | Backups are read at the second place, or by whoever takes the server | High | Encrypted before they leave, for a key that is not on the server | **Built and tested** |
| T-29 | The deployment key is stolen | High | Tied to one script that only starts commits from `main`; no shell, no tunnel | **Built and tested** |
| T-30 | Visitors arrive before the release is approved | Medium | A key for testers, which production must name even if empty | **Built and tested** |

## Accepted risks

- Many addresses together can still fill the server. It stays up and says it is busy.
- People behind one address, such as a university, share one visitor's limits.
- Four known flaws in libraries have no fix and are not reachable by visitors. Their exceptions end on 2027-03-31.
- Debian packages in the server image have known flaws without a fix. The container's limits are the protection.
- Whoever may use Docker on the server can become `root` there. Only `root` and the account that runs RoadLens may.
- One person builds, reviews and deploys. Nobody independent has checked the security.
