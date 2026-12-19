#!/usr/bin/env bash
# Cutover for this application only. Keeps all earlier DBs and backups.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
base=/root/giorgos-hetzner
domain=giorgos-health.mmverse.app
dynamic=/data/coolify/proxy/dynamic/giorgos-health.yaml
install -d -m 700 "$base"
route() {
  local target="$1"
  cat > "$base/route.yaml" <<EOF
http:
  routers:
    giorgos-health-https:
      rule: "Host(\`$domain\`)"
      entryPoints:
        - https
      service: giorgos-health-web
      middlewares:
        - giorgos-health-private-headers
      tls:
        certResolver: letsencrypt
    giorgos-health-http:
      rule: "Host(\`$domain\`)"
      entryPoints:
        - http
      service: giorgos-health-web
      middlewares:
        - giorgos-health-redirect
  middlewares:
    giorgos-health-redirect:
      redirectScheme:
        scheme: https
        permanent: true
    giorgos-health-private-headers:
      headers:
        customResponseHeaders:
          X-Robots-Tag: "noindex, nofollow, noarchive"
          Cache-Control: "no-store"
        contentTypeNosniff: true
        stsSeconds: 31536000
  services:
    giorgos-health-web:
      loadBalancer:
        servers:
          - url: "http://$target:8000"
EOF
  install -m 644 "$base/route.yaml" "$dynamic.tmp"
  mv "$dynamic.tmp" "$dynamic"
}
source_connection() {
  test -s "$base/source-uri"
  IFS= read -r uri < "$base/source-uri" || true
  [[ "$uri" == postgresql://* || "$uri" == postgres://* ]]
  [[ "$uri" != *\?* ]]
  uri="$uri?sslmode=require"
}
source_psql() {
  docker run --rm -i postgres:18 psql -d "$uri" -X -A -t -v ON_ERROR_STOP=1 "$@"
}
counts_sql() {
  cat <<'SQL'
SELECT format('SELECT %L || chr(9) || count(*)::text FROM %I.%I',tablename,schemaname,tablename)
FROM pg_tables WHERE schemaname='public' ORDER BY tablename
\gexec
SELECT 'medical_document_bytes' || chr(9) || coalesce(sum(octet_length(data)),0)::text FROM core_medicaldocument;
SELECT 'medical_document_digest' || chr(9) || coalesce(string_agg(md5(data), ',' ORDER BY id),'') FROM core_medicaldocument;
SQL
}

case "${1:-}" in
  prepare)
    test -d /data/coolify/proxy/dynamic
    test ! -e "$dynamic" || { echo "Existing Giorgos route: refusing to overwrite"; exit 1; }
    docker inspect -f '{{json .NetworkSettings.Networks}}' coolify-proxy | grep -q '"coolify"'
    docker network inspect coolify >/dev/null
    install -d -m 755 "$base/maintenance"
    printf '%s\n' '<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex,nofollow"><title>Giorgos Health</title><h1>Giorgos Health</h1><p>Η νέα διεύθυνση προετοιμάζεται. Συνεχίστε να χρησιμοποιείτε την υπάρχουσα εφαρμογή μέχρι να ολοκληρωθεί η μεταφορά.</p>' > "$base/maintenance/index.html"
    chmod 644 "$base/maintenance/index.html"
    if ! docker inspect giorgos-maintenance >/dev/null 2>&1; then
      docker run -d --name giorgos-maintenance --network coolify --restart unless-stopped -v "$base/maintenance:/www:ro" busybox:musl httpd -f -p 8000 -h /www
    fi
    route giorgos-maintenance
    echo "Dedicated HTTPS route installed; no medical data exposed."
    ;;
  credential)
    read -r -s -p "Render database connection (hidden): " source
    echo
    printf '%s\n' "$source" > "$base/source-uri"
    unset source
    if ! (source_connection; source_psql -c 'SELECT 1;' | grep -qx 1); then
      echo "Source TLS verification failed; stop before changing production." >&2
      exit 1
    fi
    echo "Source connection verified with Render-managed TLS (sslmode=require)."
    ;;
  verify)
    source_connection
    source_psql -c 'SELECT 1;' | grep -qx 1
    echo "Source connection verified with Render-managed TLS (sslmode=require)."
    ;;
  tls)
    curl --silent --show-error --fail --resolve "$domain:443:127.0.0.1" "https://$domain/" >/dev/null
    echo "HTTPS and certificate verified."
    ;;
  sync)
    # Operator must first freeze source writes (suspend only the old web service).
    test -f "$dynamic"
    grep -q 'giorgos-maintenance:8000' "$dynamic"
    source_connection
    # Service is suspended; close only remaining idle sessions owned by this same role.
    # Do not terminate active or idle-in-transaction sessions.
    source_psql -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=current_database() AND usename=current_user AND backend_type='client backend' AND pid<>pg_backend_pid() AND state='idle';" >/dev/null
    test "$(source_psql -c "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND backend_type='client backend' AND pid<>pg_backend_pid();")" = 0 || { echo "Other source DB clients detected; stop." >&2; exit 1; }
    stamp=$(date +%Y%m%d%H%M%S)
    db="giorgos_live_$stamp"
    dump="$base/final-$stamp.dump"
    counts_sql | source_psql > "$base/source-$stamp.counts"
    docker run --rm postgres:18 pg_dump -Fc -d "$uri" > "$dump.partial"
    test -s "$dump.partial"
    mv "$dump.partial" "$dump"
    sha256sum "$dump" > "$dump.sha256"
    counts_sql | source_psql > "$base/source-after-$stamp.counts"
    cmp -s "$base/source-$stamp.counts" "$base/source-after-$stamp.counts" || { echo "Source changed during backup; stop." >&2; exit 1; }
    docker exec giorgos-db createdb -U postgres "$db"
    docker exec -i giorgos-db pg_restore -U postgres -d "$db" --no-owner --no-acl --exit-on-error --single-transaction < "$dump"
    counts_sql | docker exec -i giorgos-db psql -U postgres -d "$db" -X -A -t -v ON_ERROR_STOP=1 > "$base/destination-$stamp.counts"
    cmp -s "$base/source-$stamp.counts" "$base/destination-$stamp.counts" || { echo "Source/destination count or document checksum mismatch; stop." >&2; exit 1; }
    echo "Exact counts for all public tables and medical document digests match."
    wc -l < "$base/destination-$stamp.counts"
    test ! -e "$base/live.env"
    sed -e "s|/giorgos_health$|/$db|" -e "s|^ALLOWED_HOSTS=.*|ALLOWED_HOSTS=$domain,localhost,127.0.0.1|" "$base/stage.env" > "$base/live.env"
    docker inspect giorgos-web-live >/dev/null 2>&1 && { echo "Live container exists; stop."; exit 1; }
    docker run -d --name giorgos-web-live --network giorgos-private --env-file "$base/live.env" --restart unless-stopped giorgos-health:hetzner-stage
    docker exec giorgos-web-live python manage.py check
    docker exec giorgos-web-live python manage.py migrate --check
    docker exec -i giorgos-web-live python manage.py shell < deploy/hetzner/qa.py
    docker network connect coolify giorgos-web-live
    route giorgos-web-live
    echo "CUTOVER READY: route now uses verified final database; old service stays suspended."
    ;;
  *)
    echo "Usage: $0 prepare|credential|tls|sync" >&2
    exit 2
    ;;
esac
