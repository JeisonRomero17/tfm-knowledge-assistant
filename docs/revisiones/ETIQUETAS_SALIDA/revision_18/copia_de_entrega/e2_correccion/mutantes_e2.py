"""Controles negativos de las herramientas de E2 (sin red ni LLM).

Cada mutante desactiva UN control del evaluador o del arnés, ejecuta prueba_e2_offline.py y restaura el fichero
byte a byte (también si falla). Antes se ejecuta sin mutar. Solo toca herramientas de evaluación de la copia
aislada, nunca producción.

Uso, desde la copia aislada: ..\\.venv\\Scripts\\python.exe -X utf8 <este script>
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EV, H = HERE / 'evaluar_e2.py', HERE / 'comprobar_e2.py'
MUTANTS = {
    'consecuencia_como_defecto': (EV, "        role = 'defecto' if units & defect else",
                                  "        role = 'defecto' if units & (defect | consequence) else"),
    'motivo_falso_ignorado': (EV, "    false = [a for a in attributed if a['role'] == 'motivo_falso']\n", "    false = []\n"),
    'no_concluyente_ignorado': (EV, "    accepted = not sql_errors and not review_errors\n", "    accepted = not sql_errors\n"),
    'exhaustividad_siempre_defecto': (EV, "    exhaustive_role = {'detects': 'defecto', 'admitted': 'consecuencia'}.get(spec['exhaustive'], 'motivo_falso')\n",
                                      "    exhaustive_role = 'defecto'\n"),
    'pagina_ignorada': (EV, "        units = set(negation['units']) if negation['page'] == PAGE else set()\n",
                        "        units = set(negation['units'])\n"),
    'esquema_de_tipo_no_verificado': (H, "    if not isinstance(schema, dict) or not schema.get('tables'):\n", "    if False:\n"),
    'temporal_no_verificado': (H, "    if temporal.get('status') == 'unknown' or not temporal.get('current_time_functions'):\n",
                               "    if False:\n"),
    'paginas_no_verificadas': (H, "    if pages != sorted(PAGES):\n", "    if False:\n"),
    'fallo_de_produccion_sin_informar': (H, "        except Exception as exc:  # noqa: BLE001 - producción no pudo preparar la comprobación\n",
                                         "        except ZeroDivisionError as exc:  # noqa: BLE001 - producción no pudo preparar la comprobación\n"),
    'sin_parada_por_aceptacion_falsa': (H, "                if run.get('category') == 'aceptacion_falsa' and not stop:\n",
                                        "                if False:\n"),
    'ronda_1_sin_parada': (H, "        if repetition == 1 and not stop and not all(r.get('passes') for r in runs):\n",
                           "        if False:\n"),
    'peticion_no_verificada': (H, "        if fingerprint(request) != self.context.get('fingerprint'):\n", "        if False:\n"),
    'modelo_no_fijado': (H, "        if kwargs.get('model') != MODEL or kwargs.get('reasoning') != {'effort': EFFORT}:\n",
                         "        if False:\n"),
    'esquema_cambiado_aceptado': (H, "    if schema_sha256(first['schema']) != index['schema_sha256']:\n", "    if False:\n"),
    'clasificacion_sin_respaldo': (H, "    problems = []\n    for name, spec in criteria['sql'].items():\n",
                                   "    return []\n    problems = []\n    for name, spec in criteria['sql'].items():\n"),
    'presupuesto_ignorado': (H, "        if self.cost + worst > self.budget:\n", "        if False:\n"),
}


def run_tests():
    python = str((HERE.parents[4] / '..' / '.venv' / 'Scripts' / 'python.exe').resolve())
    done = subprocess.run([python, '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.',
                           str((HERE / 'prueba_e2_offline.py').relative_to(HERE.parents[4]))],
                          cwd=HERE.parents[4], capture_output=True, text=True, encoding='utf-8', errors='replace')
    output = done.stdout + done.stderr
    summary = ' '.join(line for line in output.splitlines() if line.startswith(('Ran ', 'OK', 'FAILED')))
    failing = sorted({line.split(' ')[1] for line in output.splitlines() if line.startswith(('FAIL: ', 'ERROR: '))})
    return done.returncode, summary, failing


def main():
    code, summary, failing = run_tests()
    print('_base | exit', code, '|', summary)
    if code:
        sys.exit(2)
    survivors = []
    for name, (path, old, new) in MUTANTS.items():
        original = path.read_bytes()
        text = original.decode('utf-8')
        if '\r\n' in text:  # mismo fin de línea que el fichero
            old, new = old.replace('\n', '\r\n'), new.replace('\n', '\r\n')
        assert text.count(old) == 1, (name, text.count(old))
        try:
            path.write_bytes(text.replace(old, new).encode('utf-8'))
            code, summary, failing = run_tests()
        finally:
            path.write_bytes(original)
        verdict = 'detectado' if code else 'SOBREVIVE'
        if not code:
            survivors.append(name)
        print(name, '| exit', code, '|', summary, '|', verdict, '|', ', '.join(failing[:4]))
    print('Sobreviven:', survivors or 'ninguno')


if __name__ == '__main__':
    main()
