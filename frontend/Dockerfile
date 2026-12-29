# RoadLens website and the public entrance: Caddy serves the pages, and passes /api to the server.
# Build from the repository's root:
#   docker build -f frontend/Dockerfile .

FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS build
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY LICENSE frontend ./
ARG ROADLENS_COMMIT=""
ARG ROADLENS_SOURCE_URL="https://github.com/vranasinghe/Road-Lense-AI"
# An empty address means the same one as the website, so one image fits every domain.
ENV NEXT_TELEMETRY_DISABLED=1 ROADLENS_STATIC=1 NEXT_PUBLIC_API_URL="" \
    NEXT_PUBLIC_COMMIT=$ROADLENS_COMMIT NEXT_PUBLIC_SOURCE_URL=$ROADLENS_SOURCE_URL
RUN npm run build && node scripts/csp.mjs out csp.caddy

FROM golang:1.27-alpine@sha256:8a75a689dd0c842764e6df05ff6d8a06fd2c2824f3668352f747bef28e6b39fa AS caddy
WORKDIR /src
COPY infrastructure/caddy ./
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 GOFLAGS=-mod=readonly go build -trimpath -ldflags "-s -w" -o /caddy .

FROM alpine:3@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e
# The upgrade takes fixes that are newer than the base image.
RUN apk upgrade --no-cache && apk add --no-cache ca-certificates \
    && addgroup -g 10002 web && adduser -D -H -u 10002 -G web web \
    && install -d -o web -g web -m 700 /data
COPY --from=caddy /caddy /usr/bin/caddy
COPY infrastructure/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /src/csp.caddy /etc/caddy/csp.caddy
COPY --from=build /src/out /srv
ARG ROADLENS_COMMIT=""
ARG ROADLENS_SOURCE_URL="https://github.com/vranasinghe/Road-Lense-AI"
ENV XDG_DATA_HOME=/data XDG_CONFIG_HOME=/tmp
LABEL org.opencontainers.image.title="RoadLens AI website" \
      org.opencontainers.image.licenses="AGPL-3.0-only" \
      org.opencontainers.image.source=$ROADLENS_SOURCE_URL \
      org.opencontainers.image.revision=$ROADLENS_COMMIT
USER 10002:10002
EXPOSE 8080 8443
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --start-interval=1s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8081/"]
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
