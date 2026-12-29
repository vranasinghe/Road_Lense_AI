#!/bin/sh
# Runs once, when the database is created. The server gets a role that owns only its own database,
# so a flaw in the server cannot become control over PostgreSQL.
set -eu
psql -v ON_ERROR_STOP=1 -v password="$(cat /run/roadlens/app)" --username postgres <<'SQL'
CREATE ROLE roadlens LOGIN PASSWORD :'password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE roadlens OWNER roadlens;
REVOKE CONNECT ON DATABASE roadlens FROM PUBLIC;
REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;
SQL
