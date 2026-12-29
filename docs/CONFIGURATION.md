# Configuration

Settings are environment variables, or lines in a `.env` file. Development needs none of them;
[.env.example](../.env.example) lists every one with its default. For a public server, copy
[production.env.example](../infrastructure/production.env.example) instead.

## Three modes

`ROADLENS_ENVIRONMENT` chooses how strict the server is.

| Mode | For | Rules |
|---|---|---|
| `development` (default) | Working on RoadLens | Everything is allowed |
| `testing` (default of `docker-compose.yml`) | Trying the containers on one computer | As production, but `http://localhost` is accepted, and the commit may be missing |
| `production` (default of the server image) | A public server | Unsafe settings are refused |

A refused setting stops the server before it opens a port. It prints every problem at once, names the
setting, and never prints a value that could be secret.

## What testing and production refuse

| Setting | Refused | Why |
|---|---|---|
| `ROADLENS_MODEL` | A version that has not passed its evaluation | Approval is recorded with the model in `models.json`, so no variable can grant it |
| `ROADLENS_ALLOW_UNAPPROVED_MODEL` | `true` | As above |
| `ROADLENS_WEIGHTS_PATH`, `ROADLENS_WEIGHTS_SHA256` | Any value | A file of your own has no recorded evaluation |
| `ROADLENS_VEHICLE_CLASSES` | Renaming a class | A bus must not be reported as a van. Leaving a class out is allowed |
| `ROADLENS_IMAGE_ENDPOINT` | `true` | It bypasses the session limits |
| `ROADLENS_LOG_LEVEL`, `ROADLENS_LOG_JSON` | `DEBUG`, `false` | Library details must not reach the logs |
| `ROADLENS_ALLOWED_ORIGINS` | None, `*`, a path, or an address without HTTPS | Only our own website may open the stream |
| `ROADLENS_TRUSTED_PROXIES` | Everyone (`0.0.0.0/0`), or not an address | Anyone could pretend to be another visitor |
| Database password, `ROADLENS_METRICS_TOKEN` | Shorter than 16 characters | Guessing |
| `ROADLENS_LIVE_TIME_LIMIT_S`, `ROADLENS_MAX_SESSIONS_PER_VISITOR` | 0 (no limit) | One visitor could keep the server for themselves |
| `ROADLENS_COMMIT`, `ROADLENS_SOURCE_URL` | Missing (production only) | The AGPL gives visitors the right to the source of what is running |
| `ROADLENS_HOST_NOTICE` | Missing (production only) | Visitors must be told who else may keep records of their connection |
| Any other `ROADLENS_` name | Always | A misspelt limit would otherwise be ignored in silence |

No request to the API can change the model or any of these.

## Limits on visitors

A visitor is one network address, or one /64 network for IPv6. Several people behind one address, such
as a university, share these limits. That is the price of asking nobody to sign in.

| Setting | Containers | Why |
|---|---|---|
| `ROADLENS_MAX_LIVE_SESSIONS` | 2 | Sessions share one model. See [BENCHMARKS.md](BENCHMARKS.md) |
| `ROADLENS_MAX_SESSIONS_PER_VISITOR` | 1 | One visitor cannot take every place. Counted separately for cameras and uploads |
| `ROADLENS_LIVE_TIME_LIMIT_S` | 600 | Others get a turn |
| `ROADLENS_MAX_VIDEOS` | 2 | One is analysed, one waits. 100 MB each at most |
| `ROADLENS_WORKSPACES_PER_MINUTE` | 10 | Each creates a database row |
| `ROADLENS_CONNECTIONS_PER_MINUTE` | 60 | A page that reconnects needs a few |
| `ROADLENS_REQUESTS_PER_MINUTE` | 600 | The history page needs about ten at once |
| `ROADLENS_MAX_MEMORY_SHARE` | 0.9 | New work is refused before the system stops the server |

The addresses are kept only in memory, as codes made with a key that changes at every start.

## Secrets

The containers need no secret from you. On the first start, two database passwords are made and kept in
the `secrets` volume. RoadLens uses its own database account, which cannot administer the database.

`ROADLENS_METRICS_TOKEN` is optional. With it, `GET /metrics` answers in Prometheus format to requests
that carry the token. The web container never passes that path on, so it stays inside the server.
