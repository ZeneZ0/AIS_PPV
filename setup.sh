#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  umask 077
  sed -e "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" -e "s/^DEMO_PASSWORD=$/DEMO_PASSWORD=$(openssl rand -hex 32)/" -e "s/^ADMIN_PASSWORD=$/ADMIN_PASSWORD=$(openssl rand -hex 32)/" .env.example >.env
fi
docker compose build api
docker compose up -d --no-build
echo "http://127.0.0.1:$(sed -n 's/^PPV_PORT=//p' .env)"
