#!/usr/bin/env bash
set -euo pipefail

backend_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
data_dir="$backend_dir/data/pgdata"
socket_dir="$backend_dir/data/pgsocket"

case "${1:-start}" in
  start)
    postgres_version=$(postgres --version)
    if [[ ! $postgres_version =~ ([0-9]+)\. ]] || (( BASH_REMATCH[1] < 18 )); then
      printf 'Instale PostgreSQL 18 ou superior e coloque seus binários no PATH.\n' >&2
      exit 1
    fi

    install -d -m 700 "$data_dir" "$socket_dir"
    if [[ ! -f "$data_dir/PG_VERSION" ]]; then
      initdb -D "$data_dir" --no-locale --encoding=UTF8 --auth-local=peer --auth-host=scram-sha-256
    fi
    if ! pg_ctl -D "$data_dir" status >/dev/null 2>&1; then
      printf -v socket_arg '%q' "$socket_dir"
      pg_ctl -D "$data_dir" -l "$backend_dir/data/postgres.log" \
        -o "-c listen_addresses='' -p 5432 -k $socket_arg" -w start
    fi
    psql_args=(-h "$socket_dir" -p 5432 -U "$(id -un)")
    if [[ $(psql "${psql_args[@]}" -XqAt -d postgres -c "SELECT 1 FROM pg_database WHERE datname = 'radar_academico'") != 1 ]]; then
      createdb "${psql_args[@]}" radar_academico
    fi
    ;;
  stop)
    pg_ctl -D "$data_dir" -w stop
    ;;
  *)
    printf 'Uso: bash backend/postgres-local.sh [start|stop]\n' >&2
    exit 2
    ;;
esac
