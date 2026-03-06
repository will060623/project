#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SCHEMA_FILE="${ROOT_DIR}/app/sql/init_postgres.sql"

PG_CONTAINER_NAME="${PG_CONTAINER_NAME:-attack-sim-postgres}"
PG_IMAGE="${PG_IMAGE:-postgres:16}"
PG_PORT="${PG_PORT:-5432}"
PG_DB="${PG_DB:-attack_simulator}"
PG_USER="${PG_USER:-simulator}"
PG_PASSWORD="${PG_PASSWORD:-simulator123}"
WITH_SEED="${1:-}"

if [[ ! -f "${SCHEMA_FILE}" ]]; then
  echo "[ERROR] schema file not found: ${SCHEMA_FILE}" >&2
  exit 1
fi

if ! docker ps -a --format '{{.Names}}' | grep -qx "${PG_CONTAINER_NAME}"; then
  echo "[INFO] creating postgres container: ${PG_CONTAINER_NAME}"
  docker run -d \
    --name "${PG_CONTAINER_NAME}" \
    -e "POSTGRES_DB=${PG_DB}" \
    -e "POSTGRES_USER=${PG_USER}" \
    -e "POSTGRES_PASSWORD=${PG_PASSWORD}" \
    -p "${PG_PORT}:5432" \
    "${PG_IMAGE}" >/dev/null
else
  if ! docker ps --format '{{.Names}}' | grep -qx "${PG_CONTAINER_NAME}"; then
    echo "[INFO] starting existing postgres container: ${PG_CONTAINER_NAME}"
    docker start "${PG_CONTAINER_NAME}" >/dev/null
  else
    echo "[INFO] postgres container already running: ${PG_CONTAINER_NAME}"
  fi
fi

echo "[INFO] waiting for postgres readiness..."
for _ in $(seq 1 60); do
  if docker exec "${PG_CONTAINER_NAME}" pg_isready -U "${PG_USER}" -d "${PG_DB}" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

if ! docker exec "${PG_CONTAINER_NAME}" pg_isready -U "${PG_USER}" -d "${PG_DB}" >/dev/null 2>&1; then
  echo "[ERROR] postgres is not ready after timeout" >&2
  exit 1
fi

echo "[INFO] applying schema: ${SCHEMA_FILE}"
docker exec -i "${PG_CONTAINER_NAME}" psql -U "${PG_USER}" -d "${PG_DB}" < "${SCHEMA_FILE}" >/dev/null

if [[ "${WITH_SEED}" == "--seed-mitre" ]]; then
  echo "[INFO] seeding mitre_techniques from linux_attack_lookup.json"
  python3 "${ROOT_DIR}/app/scripts/seed_mitre_techniques.py"
fi

cat <<EOF
[DONE] PostgreSQL bootstrap completed.
  container: ${PG_CONTAINER_NAME}
  host:      localhost
  port:      ${PG_PORT}
  db:        ${PG_DB}
  user:      ${PG_USER}
EOF
