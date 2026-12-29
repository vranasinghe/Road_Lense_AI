#!/bin/sh
# Makes the database passwords on the first start. Nobody has to choose or see them.
set -eu
for name in admin app; do
  file=/run/roadlens/$name
  [ -s "$file" ] || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' >"$file"
done
chown 70:70 /run/roadlens/admin && chmod 400 /run/roadlens/admin
chown 10001:70 /run/roadlens/app && chmod 440 /run/roadlens/app
chown 70:70 /backups && chmod 700 /backups
