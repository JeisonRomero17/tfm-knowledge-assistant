"""Correspondencia entre las pruebas anteriores a la revisión 18 y las de la copia (sin red ni LLM).

Compara cada método test_* de las suites verificar_*.py del punto de restauración con la copia:
- igual: mismo código;
- migrada: sigue activa con código cambiado (se muestran las líneas cambiadas);
- archivada: marcada con unittest.skip «ARCHIVADA (revisión 18): motivo; sustituta: clase»;
- retirada: ya no existe (no debe haber ninguna).
Lista también las pruebas nuevas.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_18\\herramientas\\correspondencia_pruebas.py
"""
import ast
import difflib
import json
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ZIP = HERE / 'estado' / 'estado_previo_revision_18.zip'


def tests_of(source):
    tree = ast.parse(source)
    found = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name.startswith('test'):
                    decorators = [ast.get_source_segment(source, d) for d in item.decorator_list]
                    body = ast.get_source_segment(source, item)
                    found[f'{node.name}.{item.name}'] = {'decorators': decorators, 'source': body}
    return found


def main():
    with zipfile.ZipFile(ZIP) as archive:
        before = {name: archive.read(name).decode('utf-8').replace('\r\n', '\n') for name in archive.namelist()
                  if name.startswith('verificar_') and name.endswith('.py')}
    now = {path.name: path.read_text(encoding='utf-8') for path in Path('.').glob('verificar_*.py')}
    rows, counts = [], {'igual': 0, 'migrada': 0, 'archivada': 0, 'retirada': 0, 'nueva': 0}
    for name in sorted(set(before) | set(now)):
        old, new = tests_of(before.get(name, '')), tests_of(now.get(name, ''))
        for test in sorted(set(old) | set(new)):
            if test not in old:
                status, detail = 'nueva', ''
            elif test not in new:
                status, detail = 'retirada', ''
            else:
                archived = [d for d in new[test]['decorators'] if 'ARCHIVADA (revisión 18)' in d]
                if archived:
                    status, detail = 'archivada', archived[0].split('ARCHIVADA (revisión 18): ', 1)[1].rstrip('")')
                elif new[test]['source'] == old[test]['source'] and new[test]['decorators'] == old[test]['decorators']:
                    status, detail = 'igual', ''
                else:
                    changed = [line[1:].strip() for line in difflib.unified_diff(
                        old[test]['source'].splitlines(), new[test]['source'].splitlines(), lineterm='', n=0)
                        if line.startswith('+') and not line.startswith('+++')]
                    status, detail = 'migrada', ' | '.join(changed)[:400]
            counts[status] += 1
            if status != 'igual':
                rows.append({'suite': name, 'test': test, 'status': status, 'detail': detail})
    lines = ['# Correspondencia de pruebas (revisión 18)', '',
             'Generado por `herramientas/correspondencia_pruebas.py` comparando el punto de restauración con la copia.',
             '', '| Estado | Pruebas |', '|---|---|'] + [f'| {k} | {v} |' for k, v in counts.items()] + [
             '', '| Suite | Prueba | Estado | Motivo o cambio |', '|---|---|---|---|']
    for row in rows:
        detail = row['detail'].replace('|', '\\|')
        lines.append(f"| {row['suite']} | {row['test']} | {row['status']} | {detail} |")
    (HERE / 'CORRESPONDENCIA_PRUEBAS.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (HERE / 'correspondencia_pruebas.json').write_text(json.dumps({'counts': counts, 'rows': rows}, ensure_ascii=False,
                                                                  indent=1), encoding='utf-8')
    print(counts)


if __name__ == '__main__':
    main()
