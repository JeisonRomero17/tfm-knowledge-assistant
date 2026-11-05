"""¿El SQL ejecutado ejercita la ruta de E6 I3? Comprobación local, sin red.

Lee el SQL de un archivo (copiado de [SQL DIAGNOSTICO].generated_sql) y
clasifica cada CASE de la proyección principal con las funciones reales de la
barrera:
- related_column_residual: la etiqueta de clave nula aceptada por la
  revisión 4 (I3), con `ELSE alias.col` y LEFT JOIN exacto;
- identity_residual: el residuo identidad anterior (no ejercita I3);
- not_exempt: no es una etiqueta exenta.
Indica además si la barrera acepta el SQL completo y si hay COALESCE de
presentación (otra ruta, que no ejercita I3).

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_4\\herramientas\\comprobar_ruta_i3.py <sql.txt>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from backend.app.services import sql_semantic_validator_service as vm

sql = Path(sys.argv[1]).read_text(encoding='utf-8').strip()
raw = vm._sql_evidence_tokens(sql)
tokens = [token for token in raw if not token.startswith(('--', '/*'))]
projection, depths = vm._main_projection(tokens)

cases = []
for frame in vm._case_frames(tokens):
    text = ' '.join(tokens[frame['start']:frame['end'] + 1])
    kind = 'not_exempt'
    if vm._is_residual_identity_label(tokens, frame, projection, depths):
        condition = vm._strip_parentheses(frame['conditions'][0])
        tested = vm._strip_parentheses(condition[:-2])
        residual = vm._strip_parentheses(tokens[frame['else'] + 1:frame['end']])
        same = [t.lower() for t in residual] == [t.lower() for t in tested]
        kind = 'identity_residual' if same else 'related_column_residual'
    cases.append({'case': text, 'classification': kind})

coalesce = [' '.join(tokens[start:close + 1]) for start, close, _ in vm._coalesce_calls(tokens)
            if vm._is_presentation_coalesce(tokens, (start, close, _), projection, depths)]
try:
    vm.assert_documentary_case_residuals(sql)
    barrier = 'accepted'
except ValueError as error:
    barrier = f'rejected: {str(error)[:120]}'

report = {
    'barrier': barrier,
    'cases': cases,
    'presentation_coalesce': coalesce,
    'exercises_i3': barrier == 'accepted' and any(c['classification'] == 'related_column_residual' for c in cases),
}
print(json.dumps(report, ensure_ascii=False, indent=1))
