"""Punto de restauración y copia aislada para implementar la revisión 18 sin tocar el árbol activo.

- `preparar <destino>`: guarda en `revision_18/estado/` un zip con el código (backend, scripts, suites y
  apoyos de la raíz, frontend/src y herramientas de docs/revisiones) y su manifiesto sha256 (contenido con
  LF). Después copia el árbol a `<destino>`. Nunca incluye `.env*`, `.git` ni `node_modules`.
- `diff <copia>`: diff unificado de la copia frente al punto de restauración (cambiados, nuevos y
  retirados).

El árbol activo (en el que corre el uvicorn del usuario con --reload) no se modifica. La base de datos no
se toca.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_18\\herramientas\\copia_aislada.py preparar ..\\prototype_r18
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_18\\herramientas\\copia_aislada.py diff ..\\prototype_r18
"""
import difflib
import hashlib
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path.cwd()
OUT = Path(__file__).resolve().parents[1] / 'estado'
ZIP, MANIFEST = OUT / 'estado_previo_revision_18.zip', OUT / 'MANIFEST.sha256'
INCLUDE = ['backend/**/*.py', 'scripts/**/*.py', '*.py', 'frontend/src/**/*', 'docs/revisiones/**/*.py']
EXCLUDED_PARTS = {'__pycache__', 'node_modules', '.git'}


def files(root):
    found = set()
    for pattern in INCLUDE:
        for path in root.glob(pattern):
            rel = path.relative_to(root)
            if (path.is_file() and not EXCLUDED_PARTS & set(rel.parts) and not path.name.startswith('.env')
                    and ' OLD' not in path.name and ' backup' not in path.name):
                found.add(rel.as_posix())
    return sorted(found)


def text(data):
    try:
        return data.decode('utf-8').replace('\r\n', '\n')
    except UnicodeDecodeError:
        return data


def digest(data):
    content = text(data)
    return hashlib.sha256(content.encode('utf-8') if isinstance(content, str) else content).hexdigest()


def ignore(directory, names):
    skipped = {name for name in names if name in EXCLUDED_PARTS or name.startswith('.env')}
    if Path(directory).name == 'frontend':
        skipped |= {name for name in names if name != 'src'}
    return list(skipped)


def preparar(target):
    target = Path(target).resolve()
    if target.exists():
        raise SystemExit(f'{target} ya existe: no se sobrescribe.')
    OUT.mkdir(parents=True, exist_ok=True)
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    lines = [f'# Punto de restauración previo a la revisión 18 · {datetime.now(timezone.utc).isoformat(timespec="seconds")}'
             f' · commit base {head} (árbol con cambios sin confirmar) · sha256 del contenido con LF']
    with zipfile.ZipFile(ZIP, 'w', zipfile.ZIP_DEFLATED) as archive:
        for rel in files(ROOT):
            data = (ROOT / rel).read_bytes()
            archive.writestr(rel, data)
            lines.append(f'{digest(data)}  {rel}')
    MANIFEST.write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
    shutil.copytree(ROOT, target, ignore=ignore)
    print(f'{len(lines) - 1} archivos -> {ZIP.name} (sha256 {hashlib.sha256(ZIP.read_bytes()).hexdigest()}); '
          f'copia en {target}')


def diff(copy):
    copy = Path(copy).resolve()
    with zipfile.ZipFile(ZIP) as archive:
        before = {name: text(archive.read(name)) for name in archive.namelist()}
    now = {rel: text((copy / rel).read_bytes()) for rel in files(copy)}
    for rel in sorted(set(before) | set(now)):
        old, new = before.get(rel), now.get(rel)
        if old == new:
            continue
        if isinstance(old, bytes) or isinstance(new, bytes):
            sys.stdout.write(f'Binary files a/{rel} and b/{rel} differ\n')
            continue
        sys.stdout.writelines(difflib.unified_diff(
            (old or '').splitlines(keepends=True), (new or '').splitlines(keepends=True),
            'a/' + rel if old is not None else '/dev/null', 'b/' + rel if new is not None else '/dev/null'))


if __name__ == '__main__':
    {'preparar': preparar, 'diff': diff}[sys.argv[1]](sys.argv[2])
