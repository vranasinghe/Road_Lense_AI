# 0015. Containers: static pages behind Caddy, and one strict server image

Status: accepted, 2026-12-29

**Decision.**

- **The interface is exported as finished files** and served by Caddy, which is also the reverse proxy. No page needs a Node.js server.
- **The API has the same address as the pages.** One web image therefore fits every domain, and the browser needs no cross-origin rights.
- **Scripts are allowed by their SHA-256**, computed after the build. The policy has no `unsafe-inline` for scripts, which the
  development server still needs.
- **Three modes**, and production refuses to start with unsafe settings ([CONFIGURATION.md](../CONFIGURATION.md)).
- **The approved weights are inside the image**, checked at build time and again at every load. A start downloads nothing, and the server
  has no way out to the internet.
- **Images are built on the server from a commit**, not taken from a registry. The commit is the version, the source link and the
  image name at once.
- **`opencv-python-headless`** replaces `opencv-python`: the same code without windows, so the image needs no graphics libraries.

**Alternatives.** Node.js in production: a second runtime to update, for no gain. nginx with a certificate tool: two parts where Caddy is one.
Kubernetes: far more than one process needs. A registry such as GHCR: worth it with a second server.

**Consequences.** The server builds for a few minutes at each deployment and needs disk for it. A page's address cannot carry data that only
a server could render. With a separate frontend host, the API's address and origins must be set, and the script hashes added there.
