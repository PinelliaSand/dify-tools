#!/usr/bin/env bash
set -euo pipefail

export LANG="${LANG:-C.UTF-8}"
export LC_ALL="${LC_ALL:-C.UTF-8}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if command -v python3 >/dev/null 2>&1; then
  PYTHON_CMD=python3
elif command -v python >/dev/null 2>&1; then
  PYTHON_CMD=python
else
  echo "Python not found. Please install python3 first."
  exit 1
fi

echo "Preview only. No documents will be deleted in this step."
"$PYTHON_CMD" 07_clear_dify_documents_by_local_folders.py --env .env "$@"

echo
echo "This will delete documents from Dify datasets whose names exactly match local department folders."
echo "Other Dify datasets will NOT be touched."
printf "Type YES to execute deletion: "
read -r CONFIRM

if [[ "$CONFIRM" != "YES" ]]; then
  echo "Cancelled. Nothing deleted."
  exit 0
fi

"$PYTHON_CMD" 07_clear_dify_documents_by_local_folders.py --env .env --execute "$@"
echo
echo "Clear completed. See clear_dify_report.txt"
