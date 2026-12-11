#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

python=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    python="$candidate"
    break
  fi
done
if [[ -z "$python" ]]; then
  echo 'Python 3.13+ não encontrado. Instale o Python e habilite-o no PATH.' >&2
  exit 1
fi
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo 'Node.js 22.12+ e npm não encontrados. Instale-os e habilite-os no PATH.' >&2
  exit 1
fi

"$python" manage.py setup
"$python" manage.py local "$@"
