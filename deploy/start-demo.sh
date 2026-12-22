#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
if [ ! -e demo.env ]; then
  (set -C; printf 'DEMO_SECRET=%s\nDEMO_ROOT_PASSWORD=%s\nDEMO_DB_PASSWORD=%s\n' "$(openssl rand -hex 48)" "$(openssl rand -hex 28)" "$(openssl rand -hex 24)" >demo.env)
fi
if [ "$#" -eq 0 ]; then set -- up --build -d --wait; fi
exec docker compose --env-file demo.env -f compose.demo.yml "$@"
