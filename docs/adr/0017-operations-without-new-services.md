# 0017: Operate one server without new services

Status: accepted, 2026-12-29 (Phase 10)

## Context

A public server needs copies of its backups elsewhere, someone who notices when it breaks, and a way to try it before everyone can. A restored backup must also not bring back what visitors deleted. One person runs
RoadLens, on one small server.

## Decision

- **Deletions:** a table holds the random ID and time of each deletion for as long as sessions are kept. A restore applies it in the same transaction. The list leaves the server every hour, backups every night.
- **Copies elsewhere:** `age` encrypts to a public key, `rclone` sends. The private key is never on the server.
- **Monitoring:** one Python script without dependencies, started by a systemd timer every five minutes. It sends a message when a problem begins and ends, and calls an outside address that notices when the calls stop.
- **Testers first:** one shared key in a link sets a cookie, checked by Caddy.
- **Deployment key:** SSH runs one fixed command, which accepts only commits on `main`.

## Alternatives

| Alternative | Why not |
|---|---|
| Prometheus, Grafana, Loki | More memory and more to keep safe than RoadLens itself |
| Deleting inside old backups | They would have to be decrypted, changed and sent again, so the private key would be on the server |
| Random IDs only in the database | Lost together with the server |
| Accounts for testers | Personal data for a few days of testing |
| A managed database | Costs as much as the server, and needs a second place in the privacy text |

## Consequences

- If a server is lost, deletions of its last hour can come back.
- Whoever loses the private key loses the copies.
- A tester can pass the link on. It limits who comes; it is not a login.
- The numbers that raise an alarm come from the development computer, and must be set again on a real server.
