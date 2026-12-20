#!/usr/bin/env bash
# Guardar únicamente datos generados y validados. Nunca forzar main.
set -euo pipefail
if [[ "${GITHUB_ACTIONS:-}" != true || "${GITHUB_REPOSITORY:-}" != quiquemachado5/sanlorenzo-twitter || "${GITHUB_REF:-}" != refs/heads/main ]]; then
  echo 'La persistencia automática requiere el repositorio y la rama main autorizados.' >&2
  exit 1
fi
if ! git diff --cached --quiet; then
  echo 'Hay cambios previamente preparados ajenos a esta persistencia.' >&2
  exit 1
fi
TASK_PATHS=$(mktemp)
trap 'rm -f "$TASK_PATHS"' EXIT
python - "$TASK_PATHS" <<'PY'
import datetime as dt
from pathlib import Path
import re
import subprocess
import sys
from almacenamiento import _read
from preparar_publicaciones import validate_chapter
from simular import cached_image

changed = subprocess.check_output(['git', 'ls-files', '-m', '-d', '-o', '--exclude-standard', '-z', '--', 'reserva'])
paths = sorted({item.decode('utf-8') for item in changed.split(b'\0') if item})
allowed = re.compile(r'^reserva/(?:(?:evangelios|publicaciones|intentos|estado|calendario-cee|biblia-manifiesto)\.json(?:\.bak)?|biblia/(?:MAT|MRK|LUK|JHN)-\d+\.json(?:\.bak)?|imagenes/\d{4}-\d{2}-\d{2}\.(?:jpg|json(?:\.bak)?))$')
selected = []
for name in paths:
    if not allowed.fullmatch(name):
        continue
    path = Path(name)
    if path.is_symlink():
        raise SystemExit('No guardar enlaces en la reserva')
    if path.exists():
        if path.suffix in ('.json', '.bak'):
            data, _ = _read(path)
            match = re.fullmatch(r'(MAT|MRK|LUK|JHN)-(\d+)\.json(?:\.bak)?', path.name)
            if path.parent.name == 'biblia' and match:
                validate_chapter(data, match[1], int(match[2]))
        if path.parent.name == 'imagenes' and path.suffix in ('.jpg', '.json'):
            metadata = _read(path.with_suffix('.json'))[0]
            day = dt.date.fromisoformat(path.stem)
            if cached_image(day, metadata.get('reference'), metadata.get('source_url'), path.parent) is None:
                raise SystemExit('No guardar una imagen sin metadatos íntegros: ' + name)
    selected.append(name)
Path(sys.argv[1]).write_bytes(b''.join(name.encode('utf-8') + b'\0' for name in selected))
PY
if [[ ! -s "$TASK_PATHS" ]]; then
  echo 'La reserva no tiene cambios que guardar.'
  exit 0
fi
git add -A --pathspec-from-file="$TASK_PATHS" --pathspec-file-nul
if git diff --cached --quiet; then exit 0; fi
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git commit -m 'Actualizar reserva verificada y respaldo sin conexión'
for TASK_ATTEMPT in 1 2 3 4; do
  if git fetch origin main; then
    if ! git rebase origin/main; then
      git rebase --abort
      echo 'Conflicto con cambios recientes; se conserva main sin sobrescribirlos.' >&2
      exit 1
    fi
    if git push origin HEAD:main; then exit 0; fi
  fi
  if [[ "$TASK_ATTEMPT" -lt 4 ]]; then sleep "$((TASK_ATTEMPT * 3))"; fi
done
echo 'No se pudo persistir la reserva tras cuatro intentos.' >&2
exit 1
