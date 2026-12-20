#!/bin/bash
# Deploy one pinned commit:
#   deploy.sh control|worker SHA [--check]     --check enables the synthetic feature
#   deploy.sh rollback control|worker          return to the previous release
# Secrets live in /etc/hearts (root only), never in Git, arguments or output.
set -euo pipefail
umask 077
[ "$(id -u)" = 0 ] || { echo 'run as root' >&2; exit 1; }
root=/opt/hearts
etc=/etc/hearts
repository=${HEARTS_REPOSITORY:-https://github.com/benjohnbill/Hearts.git}
mkdir -p "$root/releases" "$root/backups" "$etc"
exec 9>"$root/lock"
flock -n 9 || { echo 'another deployment is running' >&2; exit 1; }

if [ "${1:-}" = rollback ]; then
  role=${2:?role}
  read -r sha check < "$root/$role.previous"
else
  role=${1:?role}; sha=${2:?commit SHA}; check=${3:-}
fi
[[ $role =~ ^(control|worker)$ ]] || { echo 'role must be control or worker' >&2; exit 1; }
[[ $sha =~ ^[0-9a-f]{40}$ ]] || { echo 'give the full commit SHA' >&2; exit 1; }
[[ $check =~ ^(--check)?$ ]] || { echo 'unknown option' >&2; exit 1; }
environment=$etc/$role.env
release=$root/releases/$sha

fetch() {
  [ -d "$release/.git" ] && [ "$(git -C "$release" rev-parse HEAD)" = "$sha" ] && return
  rm -rf "$release"
  umask 022   # image users and mounted configuration must be able to read the checkout
  git init -q "$release"
  git -C "$release" fetch -q --depth 1 "$repository" "$sha"
  git -C "$release" -c advice.detachedHead=false checkout -q FETCH_HEAD
  umask 077
  [ "$(git -C "$release" rev-parse HEAD)" = "$sha" ]
}

# Server B keeps the only copy of its password and hands Server A a SCRAM verifier.
secrets() {
  if [ "$role" = control ]; then
    [ -f "$environment" ] || {
      : "${HEARTS_PRIVATE_IP:?set on the first deployment}"
      printf 'HEARTS_PRIVATE_IP=%s\nPOSTGRES_PASSWORD=%s\nHEARTS_APP_PASSWORD=%s\n' \
        "$HEARTS_PRIVATE_IP" "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > "$environment"
    }
    if [ ! -f "$etc/tls/server.key" ]; then
      mkdir -p "$etc/tls"
      openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=hearts-control \
        -keyout "$etc/tls/server.key" -out "$etc/tls/server.crt" 2>/dev/null
    fi
    chown -R 70:70 "$etc/tls"   # postgres in the Alpine image
    if [ "$check" = --check ] && [ ! -f "$etc/check-credentials.json" ]; then
      install -d -m 755 "$etc/check"
      python3 "$release/deploy/aws/check/credentials.py" "$etc/check-credentials.json" "$etc/check/sessions.json"
    fi
  else
    [ -f "$environment" ] || {
      : "${HEARTS_CONTROL_IP:?set on the first deployment}"
      printf 'HEARTS_CONTROL_IP=%s\nHEARTS_WORKER_PASSWORD=%s\n' \
        "$HEARTS_CONTROL_IP" "$(openssl rand -hex 32)" > "$environment"
    }
    sed -n 's/^HEARTS_WORKER_PASSWORD=//p' "$environment" | python3 "$release/deploy/aws/scram.py" > "$etc/worker.verifier"
  fi
}

# compose SHA CHECK ARGS...
compose() {
  local at=$root/releases/$1/deploy/aws option=$2; shift 2
  local files=(-f "$at/$role.yaml")
  [ "$option" = --check ] && files+=(-f "$at/check.$role.yaml")
  HEARTS_SHA=$(basename "$(dirname "$(dirname "$at")")") \
    docker compose --env-file "$environment" "${files[@]}" "$@"
}

build() {
  docker image inspect "hearts-server:$sha" >/dev/null 2>&1 ||
    docker build -q -t "hearts-server:$sha" -f "$release/deploy/aws/server.Dockerfile" "$release"
  [ "$role" = worker ] || docker image inspect "hearts-web:$sha" >/dev/null 2>&1 ||
    docker build -q -t "hearts-web:$sha" -f "$release/deploy/aws/web.Dockerfile" "$release"
}

database() {
  compose "$sha" "$check" up --detach --wait --wait-timeout 90 postgres
  compose "$sha" "$check" exec -T postgres pg_dump -U postgres -Fc hearts > "$root/backups/$(date -u +%Y%m%dT%H%M%SZ)-before-$sha.dump"
  ls -1t "$root"/backups/*.dump | tail -n +6 | xargs -r rm --
  compose "$sha" "$check" run --rm -T migrate
  local verifier=
  [ -f "$etc/worker.verifier" ] && verifier=$(cat "$etc/worker.verifier")
  local app
  app=$(sed -n 's/^HEARTS_APP_PASSWORD=//p' "$environment" | python3 "$release/deploy/aws/scram.py")
  # SQL goes over stdin so that it never appears in a process list.
  {
    printf "ALTER ROLE hearts_app PASSWORD '%s';\n" "$app"
    echo "DO \$\$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'hearts_worker') THEN"
    echo "CREATE ROLE hearts_worker LOGIN NOSUPERUSER NOBYPASSRLS IN ROLE hearts_app; END IF; END \$\$;"
    [ -z "$verifier" ] || printf "ALTER ROLE hearts_worker PASSWORD '%s';\n" "$verifier"
  } | compose "$sha" "$check" exec -T postgres psql -qX -v ON_ERROR_STOP=1 -U postgres -d hearts
}

start() { compose "$1" "$2" up --detach --wait --wait-timeout 120 --remove-orphans; }

current=
[ -f "$root/$role.current" ] && current=$(cat "$root/$role.current")
fetch
secrets
build
# A subshell outside any condition, because Bash ignores errexit inside one.
set +e
(
  set -e
  if [ "$role" = control ]; then database; fi
  start "$sha" "$check"
)
status=$?
set -e
if [ "$status" = 0 ]; then
  [ "$current" = "$sha $check" ] || [ -z "$current" ] || echo "$current" > "$root/$role.previous"
  echo "$sha $check" > "$root/$role.current"
  echo "deployed $role $sha $check"
else
  echo "deployment of $sha failed" >&2
  compose "$sha" "$check" logs --tail 40 >&2 || true
  if [ -n "$current" ]; then
    read -r old option <<< "$current"
    start "$old" "${option:-}" && echo "restored $role $old" >&2
  fi
  exit 1
fi
