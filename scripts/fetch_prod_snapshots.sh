#!/usr/bin/env bash
# Fetch production snapshots via Railway admin creds + python exporter.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BASE_URL="${PROD_BASE_URL:-https://thyroid-quiz-production.up.railway.app}"
TMP_DIR="${PROD_TMP_DIR:-$ROOT/.tmp}"
ARTIFACTS_DIR="${PROD_ARTIFACTS_DIR:-$ROOT/artifacts/prod_snap_20260722}"
EVIDENCE_DIR="$ROOT/.omo/ulw-loop/prod-refresh-20260722/evidence"
EVIDENCE_FILE="$EVIDENCE_DIR/cloud-fetch-prod.txt"
RAILWAY_SERVICE="${RAILWAY_SERVICE:-thyroid-quiz}"
RAILWAY_ENV="${RAILWAY_ENV:-production}"
TS="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"

mkdir -p "$TMP_DIR" "$ARTIFACTS_DIR" "$EVIDENCE_DIR"

log() { printf '%s\n' "$*"; }

wake_prod() {
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' "$BASE_URL/" || true)"
  if [[ "$code" == "200" ]]; then
    log "prod homepage OK (HTTP 200)"
    return 0
  fi
  log "prod not ready (HTTP ${code:-curl-fail}); attempting railway redeploy"
  if command -v npx >/dev/null 2>&1; then
    npx @railway/cli redeploy -s "$RAILWAY_SERVICE" -y || true
  fi
  for _ in $(seq 1 30); do
    sleep 5
    code="$(curl -s -o /dev/null -w '%{http_code}' "$BASE_URL/" || true)"
    if [[ "$code" == "200" ]]; then
      log "prod awake (HTTP 200)"
      return 0
    fi
  done
  log "warning: prod may still be sleeping (last HTTP ${code:-curl-fail})"
}

load_railway_admin_creds() {
  if [[ -n "${INIT_ADMIN_USERNAME:-}" && -n "${INIT_ADMIN_PASSWORD:-}" ]]; then
    log "using INIT_ADMIN_* from environment"
    return 0
  fi
  if ! command -v npx >/dev/null 2>&1; then
    log "npx unavailable; cannot read Railway variables"
    return 1
  fi
  local vars_json
  if ! vars_json="$(npx @railway/cli variables --json -s "$RAILWAY_SERVICE" -e "$RAILWAY_ENV" 2>/dev/null)"; then
    log "railway variables fetch failed (CLI not authenticated?)"
    return 1
  fi
  export INIT_ADMIN_USERNAME="$(
    INIT_ADMIN_USERNAME="${INIT_ADMIN_USERNAME:-}" \
    python3 - <<'PY' "$vars_json"
import json, os, sys
data = json.loads(sys.argv[1])
print(data.get("INIT_ADMIN_USERNAME") or os.environ.get("INIT_ADMIN_USERNAME") or "")
PY
  )"
  export INIT_ADMIN_PASSWORD="$(
    INIT_ADMIN_PASSWORD="${INIT_ADMIN_PASSWORD:-}" \
    python3 - <<'PY' "$vars_json"
import json, os, sys
data = json.loads(sys.argv[1])
print(data.get("INIT_ADMIN_PASSWORD") or os.environ.get("INIT_ADMIN_PASSWORD") or "")
PY
  )"
  if [[ -z "${INIT_ADMIN_USERNAME}" || -z "${INIT_ADMIN_PASSWORD}" ]]; then
    log "INIT_ADMIN_USERNAME/PASSWORD missing from Railway variables"
    return 1
  fi
  log "loaded INIT_ADMIN_USERNAME from Railway (password redacted)"
  return 0
}

run_fetch() {
  export PROD_BASE_URL="$BASE_URL"
  export PROD_TMP_DIR="$TMP_DIR"
  python3 -m scripts.fetch_prod_auc_points
}

mirror_outputs() {
  local names=(
    answers_dl.csv
    answers_export.csv
    auc_curve_points.json
    auc_curve_points_no_feedback.json
    feedback_question_ids.json
    prod_users.json
  )
  cp -f "$TMP_DIR/answers_dl.csv" "$TMP_DIR/answers_export.csv"
  for name in "${names[@]}"; do
    cp -f "$TMP_DIR/$name" "$ARTIFACTS_DIR/$name"
  done
}

write_evidence() {
  python3 - <<'PY' "$EVIDENCE_FILE" "$TS" "$TMP_DIR"
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

evidence_path = Path(sys.argv[1])
timestamp = sys.argv[2]
tmp_dir = Path(sys.argv[3])

def count_csv_rows(path: Path) -> int:
    if not path.exists() or path.stat().st_size == 0:
        return 0
    text = path.read_text(encoding="utf-8-sig")
    lines = [line for line in text.splitlines() if line.strip()]
    return max(0, len(lines) - 1)

users_path = tmp_dir / "prod_users.json"
curve_path = tmp_dir / "auc_curve_points.json"
answers_path = tmp_dir / "answers_dl.csv"

user_count = 0
if users_path.exists() and users_path.stat().st_size:
    users = json.loads(users_path.read_text(encoding="utf-8"))
    user_count = len(users) if isinstance(users, list) else 0

point_count = 0
if curve_path.exists() and curve_path.stat().st_size:
    curve = json.loads(curve_path.read_text(encoding="utf-8"))
    point_count = len(curve) if isinstance(curve, list) else 0

answer_rows = count_csv_rows(answers_path)

lines = [
    f"timestamp_utc: {timestamp}",
    f"user_count: {user_count}",
    f"answer_rows: {answer_rows}",
    f"auc_curve_point_count: {point_count}",
    f"tmp_dir: {tmp_dir}",
]
evidence_path.parent.mkdir(parents=True, exist_ok=True)
evidence_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
PY
}

main() {
  wake_prod
  if ! load_railway_admin_creds; then
    exit 1
  fi
  run_fetch
  mirror_outputs
  write_evidence
}

main "$@"
