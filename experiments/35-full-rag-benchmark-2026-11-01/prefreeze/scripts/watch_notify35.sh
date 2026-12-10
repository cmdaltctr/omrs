#!/usr/bin/env bash
# Mac launcher for mac_watch35.py with caffeinate and Telegram alerts.
#
# Usage: pass the exact same arguments as mac_watch35.py, for example:
#   bash experiments/35-full-rag-benchmark-2026-11-01/prefreeze/scripts/watch_notify35.sh \
#     --pod-id <POD_ID> --commit <COMMIT> \
#     --examples experiments/35-full-rag-benchmark-2026-11-01/classify-examples.json \
#     --stages main_e4b_c1024_stages.txt
#
# Credentials: ~/.config/omrs/secrets/telegram.env (mode 600, TG_TOKEN and TG_CHAT_ID).
# TG_TOKEN goes to curl on stdin (-K -) and never appears in arguments, logs or output.
# Alerts fire on start, major phase milestones, critical failure lines and final exit
# (never on --dry-run).
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WATCHER="$HERE/../watch/mac_watch35.py"
TG_ENV="${TG_ENV:-$HOME/.config/omrs/secrets/telegram.env}"
TG_MAX_ALERTS="${TG_MAX_ALERTS:-20}"
TG_TOKEN=""
TG_CHAT_ID=""
DRY_RUN=0
POD_ID="unknown"
STAGES="session"
ALERTS=0

parse_meta() {
  local prev="" arg
  for arg in "$@"; do
    case "$prev" in
      --pod-id) POD_ID="$arg"; prev=""; continue ;;
      --stages) STAGES="${arg%_stages.txt}"; prev=""; continue ;;
    esac
    case "$arg" in
      --pod-id|--stages) prev="$arg" ;;
      --pod-id=*) POD_ID="${arg#*=}" ;;
      --stages=*) STAGES="${arg#*=}"; STAGES="${STAGES%_stages.txt}" ;;
      --dry-run) DRY_RUN=1 ;;
    esac
  done
}

file_mode() {
  local mode
  if mode="$(stat -c '%a' "$1" 2>/dev/null)" && [ -n "$mode" ]; then
    printf '%s' "$mode"
  elif mode="$(stat -f '%Lp' "$1" 2>/dev/null)" && [ -n "$mode" ]; then
    printf '%s' "$mode"
  fi
}

load_telegram() {
  [ "$DRY_RUN" = 0 ] || return 0
  if [ ! -f "$TG_ENV" ]; then
    printf 'watch_notify35: %s not found; Telegram alerts disabled\n' "$TG_ENV" >&2
    return 0
  fi
  local mode
  mode="$(file_mode "$TG_ENV")"
  case "$mode" in
    600|400) ;;
    *)
      printf 'watch_notify35: %s must be mode 600 (found %s); Telegram alerts disabled\n' \
        "$TG_ENV" "${mode:-unknown}" >&2
      return 0
      ;;
  esac
  local k v
  while IFS='=' read -r k v || [ -n "$k" ]; do
    v="${v%$'\r'}"
    v="${v%\"}"; v="${v#\"}"
    v="${v%\'}"; v="${v#\'}"
    case "$k" in
      TG_TOKEN) TG_TOKEN="$v" ;;
      TG_CHAT_ID) TG_CHAT_ID="$v" ;;
    esac
  done <"$TG_ENV"
}

notify() {
  [ "$DRY_RUN" = 0 ] && [ -n "$TG_TOKEN" ] && [ -n "$TG_CHAT_ID" ] || return 0
  printf 'url = "https://api.telegram.org/bot%s/sendMessage"\n' "$TG_TOKEN" \
    | curl -fsS --connect-timeout 15 --max-time 30 -X POST -K - \
      -d "chat_id=${TG_CHAT_ID}" --data-urlencode "text=$1" >/dev/null 2>&1 || true
}

maybe_milestone() {
  local line="$1"
  case "$line" in
    *"== setup: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): setup passed" ;;
    *"== seal-fb: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): seal-fb done (1/4 datasets indexed)" ;;
    *"== seal-legal: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): seal-legal done (2/4 datasets indexed)" ;;
    *"== seal-bio: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): seal-bio done (3/4 datasets indexed)" ;;
    *"== seal-fs: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): seal-fs done (4/4 datasets indexed)" ;;
    *"== g2-seal-fs: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): G2 rebuild sealed, running comparison" ;;
    *"== g2-cmp-fb: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): g2-cmp-fb passed" ;;
    *"== g2-cmp-legal: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): g2-cmp-legal passed" ;;
    *"== g2-cmp-bio: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): g2-cmp-bio passed" ;;
    *"== g2-cmp-fs: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): g2-cmp-fs passed, starting searches" ;;
    *"== check-search: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): all 32 searches verified, packing final outputs" ;;
    *"== unpack-meta: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): metadata unpacked, starting answers" ;;
    *"== g1-fb-r4b-hon-t20k: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): answers + G1 done for FinanceBench (1/4)" ;;
    *"== g1-legal-r4b-hon-t20k: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): answers + G1 done for Legal (2/4)" ;;
    *"== g1-bio-r4b-hon-t20k: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): answers + G1 done for BioASQ (3/4)" ;;
    *"== gate-g1: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): all 20 answers + Gate G1 passed (4/4), starting claim judges" ;;
    *"== judge-fb-r4b-hon-t20k: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): claim judges done for FinanceBench (1/4)" ;;
    *"== judge-legal-r4b-hon-t20k: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): claim judges done for Legal (2/4)" ;;
    *"== judge-bio-r4b-hon-t20k: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): claim judges done for BioASQ (3/4)" ;;
    *"== judge-fs-r4b-hon-t20k: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): claim judges done for FreshStack (4/4), starting Ragas" ;;
    *"== ragas-fb-r4b-hon-t20k: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): Ragas done for FinanceBench (1/4)" ;;
    *"== ragas-legal-r4b-hon-t20k: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): Ragas done for Legal (2/4)" ;;
    *"== ragas-bio-r4b-hon-t20k: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): Ragas done for BioASQ (3/4)" ;;
    *"== ragas-fs-r4b-hon-t20k: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): Ragas done for FreshStack (4/4), starting claim-kinds" ;;
    *"== check-kinds: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): all Phase 2 outputs verified, packing final archive" ;;
    *"== closedbook-fs: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): closed-book answers done (4/4), starting oracle" ;;
    *"== oracle-fs: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): oracle answers done (4/4), starting Ragas" ;;
    *"== ragas-cbown-fs: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): Ragas done for closedbook-own (1/3)" ;;
    *"== ragas-cbrag-fs: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): Ragas done for closedbook-rag (2/3)" ;;
    *"== check-ragas-oracle: ok"*)
      notify "Exp35 ${STAGES} (${POD_ID}): all baseline outputs verified, packing final archive" ;;
  esac
}

maybe_alert() {
  local line="$1"
  maybe_milestone "$line"
  [ "$ALERTS" -lt "$TG_MAX_ALERTS" ] || return 0
  case "$line" in
    *"POD_STOP_FAILED"*|*"STOP:"*|*"FAILED"*|*"HASH_MISMATCH"*|*"OFFSITE_NOT_VERIFIED"*|\
    *"STAGE_NOT_PULLED"*|*"POD_KEPT:"*|*"OUTPUTS MISSING"*|*"INTERNAL ERROR"*|*"REFUSED:"*)
      ALERTS=$((ALERTS + 1))
      notify "Exp35 ${STAGES} (${POD_ID}): ${line:0:220}"
      ;;
  esac
}

parse_meta "$@"
load_telegram
notify "Exp35 ${STAGES} (${POD_ID}): started"

WATCH_CMD=()
if [ "${WATCH_NO_CAFFEINATE:-0}" != 1 ] && command -v caffeinate >/dev/null 2>&1; then
  WATCH_CMD+=(caffeinate -i)
fi
if [ -n "${WATCH_CMD_OVERRIDE:-}" ]; then
  WATCH_CMD+=("$WATCH_CMD_OVERRIDE")
else
  WATCH_CMD+=(uv run --no-sync python "$WATCHER")
fi

TMP_DIR="$(mktemp -d)"
FIFO="$TMP_DIR/watch.fifo"
mkfifo "$FIFO"
cleanup() { rm -rf "$TMP_DIR"; }
trap cleanup EXIT

"${WATCH_CMD[@]}" "$@" >"$FIFO" 2>&1 &
WATCH_PID=$!
trap 'kill -TERM "$WATCH_PID" 2>/dev/null || true' TERM
trap 'kill -INT "$WATCH_PID" 2>/dev/null || true' INT
trap 'kill -HUP "$WATCH_PID" 2>/dev/null || true' HUP

exec 3<"$FIFO"
last_line=""
while true; do
  if IFS= read -r line <&3; then
    printf '%s\n' "$line"
    [ -n "$line" ] && last_line="$line"
    maybe_alert "$line"
  else
    kill -0 "$WATCH_PID" 2>/dev/null || break
  fi
done
exec 3<&-

rc=0
while true; do
  wait "$WATCH_PID"
  rc=$?
  kill -0 "$WATCH_PID" 2>/dev/null || break
done

notify "Exp35 ${STAGES} (${POD_ID}) ended (exit=${rc}): ${last_line:0:220}"
exit "$rc"
