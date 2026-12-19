#!/usr/bin/env bash
# Stage only. No public ports, no changes to the Render service, no seed or migration commands.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
docker inspect giorgos-db >/dev/null
test "$(docker inspect -f '{{.State.Running}}' giorgos-db)" = true
docker exec giorgos-db psql -U postgres -d giorgos_health -Atc 'SELECT count(1) FROM core_auditlog;' | grep -Eq '^[1-9][0-9]+$'
if docker container inspect giorgos-web-stage >/dev/null 2>&1; then
  echo "Stage container already exists; refusing to overwrite." >&2; exit 1
fi
docker build -f deploy/hetzner/Dockerfile -t giorgos-health:hetzner-stage .
if ! docker network inspect giorgos-private >/dev/null 2>&1; then
  docker network create --internal giorgos-private >/dev/null
fi
if ! docker inspect -f '{{json .NetworkSettings.Networks}}' giorgos-db | grep -q '"giorgos-private"'; then
  docker network connect giorgos-private giorgos-db
fi
install -d -m 700 /root/giorgos-hetzner
envfile=/root/giorgos-hetzner/stage.env
if [ ! -e "$envfile" ]; then
  dbpass=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' giorgos-db | sed -n 's/^POSTGRES_PASSWORD=//p')
  test -n "$dbpass"
  { printf 'DATABASE_URL=postgresql://postgres:%s@giorgos-db:5432/giorgos_health\n' "$dbpass"
    printf 'SECRET_KEY=%s\n' "$(openssl rand -hex 48)"
    printf 'DEBUG=False\nALLOWED_HOSTS=localhost,127.0.0.1\nGIORGOS_DISABLE_PUSH=1\n'
  } > "$envfile"
  chmod 600 "$envfile"
  unset dbpass
fi
docker run -d --name giorgos-web-stage --network giorgos-private --env-file "$envfile" --restart unless-stopped giorgos-health:hetzner-stage
docker exec giorgos-web-stage python manage.py check
docker exec giorgos-web-stage python manage.py migrate --check
for i in $(seq 1 15); do
  if docker exec giorgos-web-stage python -c "import urllib.request; r=urllib.request.urlopen('http://127.0.0.1:8000/',timeout=5); assert r.status==200; print('Local login HTTP 200')"; then
    echo "Stage smoke test passed, not publicly exposed."
    exit 0
  fi
  sleep 2
done
echo "Stage smoke test failed; inspect container logs without exposing data." >&2
exit 1
