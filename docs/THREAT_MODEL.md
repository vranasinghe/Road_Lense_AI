# Threat model

Scope: the planned public demo. Only the controls marked **built** exist today.

**Assets:** visitors' footage, count data, workspace tokens, server capacity, the integrity of
published results.
**Trust boundaries:** browser to server; server to database; server to downloaded packages and
weights. All browser input is untrusted, including frames, times and names.

| ID | Threat | Severity | Control | Check |
|---|---|---|---|---|
| T-01 | Flood of sessions, uploads or workspaces exhausts the CPU | High | Limits on live sessions, open connections, frame rate, messages, workspaces per address and videos held; newest-frame-only waiting; uploads give way to live video (**built and tested**); 10-minute live limit planned for the demo | Load test past each limit |
| T-02 | Small image that expands to a huge one | High | Byte limit, then read dimensions before decoding, for live frames and image files. One image file at a time, with 10 s to arrive | **Built and tested** |
| T-03 | Malicious video exploits the native decoder | High | Separate decoder process with an allowed list of containers, codecs and local files only; limits on size, length, dimensions, threads and time; stopped with its session (**built and tested**). Non-root container and a memory limit are planned | Malformed-file tests; fuzzing not done |
| T-04 | Altered model file runs code when loaded | High | Pinned SHA-256 checked before loading | **Built and tested** |
| T-05 | Reading another visitor's session, live or saved | High | Workspace check in every query; 404 response; random UUIDs | **Built and tested** |
| T-06 | Another website opens a WebSocket from a visitor's browser | Medium | `Origin` list, and a token in the first message | **Built and tested** |
| T-07 | Token theft | Medium | Never in URLs or logs, hashed in the database, content security policy that limits connections to the API | **Built**; the policy still allows inline scripts, which Next.js needs without per-request nonces |
| T-08 | Script in a session or line name | Medium | React escaping; no raw HTML | **Built**: length limits and React escaping; names are never logged, which a test checks |
| T-09 | Spreadsheet formula in an exported name | Medium | Neutralise leading `=`, `+`, `-`, `@`, tab, return and full-width forms, also after spaces; names cannot contain control characters | **Built and tested** |
| T-10 | Upload path or filename tricks | Medium | The file name is never sent; server-made name in a private folder | **Built and tested** |
| T-11 | Footage left on disk after a crash | Medium | Delete at the end of each analysis, at startup and shutdown, and after 1 hour at most | **Built and tested** |
| T-12 | Vulnerable or malicious dependency | Medium | Lockfile, CI audit, no runtime installs | Lockfile **built**; CI not yet run |
| T-13 | Errors reveal internal details | Low | Generic messages; cause only in logs | **Built and tested** |
| T-14 | Fake counts from a modified client | Low | Accepted: it affects only that visitor's workspace. Public claims come only from evaluation files | None |
| T-16 | Crafted counting input: bad coordinates, tangled polygons, too many lines, endless tracks or time | Medium | Strict validation, 4 lines and 4 regions of 12 points at most, 8 KB messages inside the message rate limit, bounded tracks and minutes, capped capture time | **Built and tested** |
| T-17 | An estimate is taken for a fact: a congestion level or speed is used for a safety or legal decision | Medium | Labelled as an untested estimate in the page and `validated: false` in the API; withheld with a reason when data is poor; no speed of a single vehicle; enforcement is out of scope (**built and tested**) | Validation in SRS section 6 |
| T-18 | Crafted speed or alert settings | Low | Strict types and limits, unknown fields refused, bounded records and alerts | **Built and tested** |
| T-15 | Demo data mistaken for real traffic | Medium | `sample` source set by the server; marked in the list, above the data, in every API answer and in every CSV row | **Built and tested** |
| T-19 | SQL injection through names, filters or cursors | High | Parameters only, through SQLAlchemy; strict types for every filter | **Built and tested** |
| T-20 | Database address or password leaks through errors or logs | High | Kept as a secret setting; logs name only the kind of error; visitors get a general message | **Built and tested** |
| T-21 | Costly history queries or endless stored rows | Medium | At most 1,500 intervals an answer, 50,000 in a CSV and 100 sessions a page; limits on waiting records; deletion after 30 days | **Built and tested**, but no limit per visitor on requests or stored sessions |
| T-22 | A changed or malicious model file or dataset | High | Only versions in `models.json`, with SHA-256 checked before loading; dataset files checked against the publisher's checksums, and downloads only over HTTPS from one named host | **Built and tested** |

## Accepted risks

- The connection and video limits are for the whole server, not per address, so one abuser can use them up.
  Slow uploads can hold a place for up to 10 minutes. Add per-address limits at the proxy before public release.
- The video decoder has no memory limit of its own until it runs in a container.
- The per-address limit sees the proxy's address if the server is behind one. Configure trusted proxy
  headers before public release.
- Anonymous access means determined abuse can still make the demo unavailable.
- Pillow 13.0.0 advisory GHSA-rr9w-vmjp-9cg9 has no fix. RoadLens does not use the affected
  `ImageMath` feature. Review when a fix is released.
- CI's audit skips `torch` and `torchvision` because of their `+cpu` version suffix.
