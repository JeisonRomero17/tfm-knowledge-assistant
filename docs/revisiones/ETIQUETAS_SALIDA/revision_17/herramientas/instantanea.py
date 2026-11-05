"""Copia identificada del estado del código al cerrar la revisión 17.

No existe una base fiable del estado anterior a la revisión 17 (ver README §9):
esta instantánea es la base para el diff exacto de los cambios siguientes.

Guarda en un zip el backend, los scripts, las suites y apoyos de la raíz
(*.py), frontend/src y las herramientas de pruebas y del piloto, y escribe un
manifiesto con el SHA-256 de cada archivo (contenido normalizado a LF, como lo
leen las herramientas de diff). Nunca incluye .env ni otros secretos.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_17\\herramientas\\instantanea.py crear
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_17\\herramientas\\instantanea.py diff > cambios.diff
`diff` compara el árbol actual con la instantánea (archivos cambiados, nuevos
y retirados) en formato unificado.
"""
import difflib
import hashlib
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path.cwd()
OUT = Path(__file__).resolve().parents[1] / 'estado'
ZIP, MANIFEST = OUT / 'estado_revision_17.zip', OUT / 'MANIFEST.sha256'
INCLUDE = ['backend/**/*.py', 'scripts/**/*.py', '*.py', 'frontend/src/**/*', 'core/**/*.py',
           'docs/revisiones/E5_R1/herramientas/*.py', 'docs/revisiones/ETIQUETAS_SALIDA/revision_16/piloto/*.py',
           'docs/revisiones/ETIQUETAS_SALIDA/revision_17/herramientas/*.py']
EXCLUDED_PARTS = {'__pycache__', 'node_modules', '.git'}


def files():
    found = set()
    for pattern in INCLUDE:
        for path in ROOT.glob(pattern):
            rel = path.relative_to(ROOT)
            if path.is_file() and not EXCLUDED_PARTS & set(rel.parts) and not path.name.startswith('.env') \
                    and ' OLD' not in path.name and ' backup' not in path.name:
                found.add(rel.as_posix())
    return sorted(found)


def text(data):
    """Texto con LF; los binarios (p. ej. imágenes de frontend/src) quedan como bytes."""
    try:
        return data.decode('utf-8').replace('\r\n', '\n')
    except UnicodeDecodeError:
        return data


def digest(data):
    content = text(data)
    return hashlib.sha256(content.encode('utf-8') if isinstance(content, str) else content).hexdigest()


def crear():
    OUT.mkdir(parents=True, exist_ok=True)
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    lines = [f'# Instantánea revisión 17 · {datetime.now(timezone.utc).isoformat(timespec="seconds")} · '
             f'commit base {head} (el árbol tiene cambios sin confirmar) · sha256 del contenido con LF']
    with zipfile.ZipFile(ZIP, 'w', zipfile.ZIP_DEFLATED) as archive:
        for rel in files():
            data = (ROOT / rel).read_bytes()
            archive.writestr(rel, data)
            lines.append(f'{digest(data)}  {rel}')
    MANIFEST.write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
    print(f'{len(lines) - 1} archivos -> {ZIP.name}; zip sha256 {hashlib.sha256(ZIP.read_bytes()).hexdigest()}')


def diff():
    with zipfile.ZipFile(ZIP) as archive:
        before = {name: text(archive.read(name)) for name in archive.namelist()}
    now = {rel: text((ROOT / rel).read_bytes()) for rel in files()}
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
    {'crear': crear, 'diff': diff}[sys.argv[1]]()
