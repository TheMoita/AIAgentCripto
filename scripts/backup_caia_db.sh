#!/usr/bin/env bash
set -euo pipefail

export PATH="/usr/local/bin:/usr/bin:/bin"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SRC="${REPO_ROOT}/backend/data/ai_agent_cripto.db"
BACKUP_DIR="${BACKUP_DIR:-$HOME/backups/caia}"

if ! command -v sqlite3 >/dev/null 2>&1; then
  echo "[ERROR] sqlite3 não está instalado. Instala com: sudo apt-get install -y sqlite3" >&2
  exit 1
fi

if [[ ! -f "$SRC" ]]; then
  echo "[ERROR] Base de dados não encontrada: $SRC" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"

STAMP="$(date +"%Y%m%d_%H%M%S")"
DST="${BACKUP_DIR}/ai_agent_cripto_${STAMP}.db"

sqlite3 -cmd ".timeout 5000" "$SRC" ".backup '$DST'"

INTEGRITY="$(sqlite3 "$DST" "PRAGMA integrity_check;")"
if [[ "$INTEGRITY" != "ok" ]]; then
  echo "[ERROR] Verificação de integridade falhou para $DST: $INTEGRITY" >&2
  rm -f "$DST"
  exit 1
fi

find "$BACKUP_DIR" -maxdepth 1 -type f -name 'ai_agent_cripto_*.db' -mtime +14 -delete

echo "[OK] $(date '+%Y-%m-%d %H:%M:%S') Backup validado: $DST"
