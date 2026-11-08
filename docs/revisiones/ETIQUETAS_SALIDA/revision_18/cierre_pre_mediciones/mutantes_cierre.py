"""Mutantes uno a uno de los cambios del cierre, sobre una copia exportada de HEAD. Sin red ni LLM."""
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = (REPO.parent / '.venv/Scripts/python.exe')
S = 'backend/app/services/'
CLASSES = ['CierreQ4PromptTests', 'ConfiguracionModelosTests', 'SesionUTCTests', 'ReferenciaTemporalTests', 'VinculoValorIntercambiadoTests',
           'VinculoEtiquetaIntercambiadaTests', 'VinculoNombresParecidosTests', 'VinculoTraduccionTests', 'VinculoVariasMetricasTests',
           'VinculoValoresRepetidosTests', 'VinculoDerivadosTests', 'VinculoNoInterpretableTests', 'VinculoFlujoSintesisTests',
           'VinculoRespuestaRealGrabadaTests', 'DiaActualTests']
MUTANTS = [
    ('Q4 restaurada', S + 'sql_semantic_validator_service.py', 'de una clave verificada) y registra', 'de una clave verificada, missing_not_excluded con null_propagation verificada) y registra'),
    ('arranque sin comprobar', 'backend/main.py', '    announce_configuration()\n', '    pass\n'),
    ('parcial sin perfil aceptada', 'backend/app/core/llm_config.py', 'elif declared is None and defined and not matches_validated:', 'elif False:'),
    ('default con variables aceptada', 'backend/app/core/llm_config.py', 'if declared == "default" and defined:', 'if False:'),
    ('validated sin comparar valores', 'backend/app/core/llm_config.py', 'matches_validated = not missing and not different', 'matches_validated = not missing'),
    ('esfuerzo sin modelo aceptado', 'backend/app/core/llm_config.py', 'if values[effort_name] and not values[model_name]:', 'if False:'),
    ('esfuerzo inválido aceptado', 'backend/app/core/llm_config.py', 'if effort and effort not in EFFORTS:', 'if False:'),
    ('el log no se publica', 'backend/app/core/llm_config.py', 'print("[LLM CONFIG]", json.dumps(configuration, ensure_ascii=False, sort_keys=True), flush=True)', 'pass'),
    ('sin fijar la zona', S + 'sql_executor.py', 'f"SET LOCAL TIME ZONE \'{SESSION_TIME_ZONE}\';"', '"SELECT 1;"'),
    ('instante siempre', S + 'sql_executor.py', 'if uses_current_time(sql):', 'if True:'),
    ('instante después de la consulta', S + 'sql_executor.py',
     '                cursor.execute(TRANSACTION_INSTANT_SQL)\n                transaction_instant, transaction_current_date = cursor.fetchone()\n\n            cursor.execute(sql)\n',
     '                pass\n\n            cursor.execute(sql)\n            cursor.execute(TRANSACTION_INSTANT_SQL)\n            transaction_instant, transaction_current_date = cursor.fetchone()\n'),
    ('extiende UTC a updated_at', 'backend/app/core/schema_registry.py', '    "support.cases.closed_at":', '    "support.cases.updated_at": {"time_zone": "UTC", "source": "x"},\n    "support.cases.closed_at":'),
    ('referencia enviada al modelo', S + 'synthesis_service.py', 'if key != "temporal_reference"', 'if key != "ninguna"'),
    ('sin aviso en criterios', S + 'execution_scope_service.py', 'scope_descriptions(step_results) + temporal_notes(step_results)', 'scope_descriptions(step_results)'),
    ('zona UTC listada como otra', S + 'sql_operation_facts_service.py', "- {'UTC'})", "- set())"),
    ('contradicción de valor no bloquea', S + 'synthesis_service.py', 'if finding["clase"] == VALUE_CONTRADICTION:', 'if False:'),
    ('contradicción de etiqueta no bloquea', S + 'synthesis_service.py', 'elif finding["clase"] == LABEL_CONTRADICTION:', 'elif False:'),
    ('cualquier campo de la fila vale', S + 'value_binding_service.py', '    value = row.data.get(field)\n    if value is None or isinstance(value, bool):\n        return False\n    return any(SynthesisService._same_token(item, token) for item in _tokens(str(value)))',
     '    return any(SynthesisService._same_token(item, token) for value in row.data.values() if value is not None for item in _tokens(str(value)))'),
    ('filas múltiples como contradicción', S + 'value_binding_service.py', '    if len(bound) > 1:\n        return "filas_no_unicas", claims[0]  # la frase no identifica una sola fila: no es inequívoca\n', ''),
    ('negación como contradicción', S + 'value_binding_service.py', 'return ("no_interpretable_comparacion" if negated else VALUE_CONTRADICTION), claims[0]', 'return VALUE_CONTRADICTION, claims[0]'),
    ('negación de etiqueta como contradicción', S + 'value_binding_service.py', '"clase": "no_interpretable_comparacion" if negated else LABEL_CONTRADICTION', '"clase": LABEL_CONTRADICTION'),
    ('sin el más largo primero', S + 'value_binding_service.py', 'sorted(by_value, key=len, reverse=True)', 'sorted(by_value, key=len)'),
    ('sin entidad bloquea', S + 'value_binding_service.py', '        return "sin_entidad", claims[0]\n', '        return VALUE_CONTRADICTION, claims[0]\n'),
    ('varias entidades bloquean', S + 'value_binding_service.py', '        return "varias_entidades", claims[0]\n', '        return VALUE_CONTRADICTION, claims[0]\n'),
    ('reparte por posición', S + 'value_binding_service.py', 'if len(parts) > 1 and all(bool(SynthesisService._answer_values(p)) == bool(_mentions(p, columns)) for p in parts):', 'if len(parts) > 1:'),
    ('referencia inválida como contradicción', S + 'value_binding_service.py', '    if not claims:\n        return "referencia_invalida", None\n', ''),
    ('etiqueta sin clave', S + 'value_binding_service.py', 'is_key_and_label = len(found) == 2 and any(column in keys for column in found)', 'is_key_and_label = True'),
    ('fallo del análisis bloquea', S + 'synthesis_service.py', '            print("[SYNTHESIS VALUE BINDING]", json.dumps({"estado": "no_comprobado", "error": type(exc).__name__}))\n            return\n', '            raise\n'),
    ('el día no se compara', S + 'sql_operation_facts_service.py', "'day_verified': day_basis == 'utc_transaction_day' and current_date == instant[:10],", "'day_verified': day_basis == 'utc_transaction_day',"),
    ('otra zona como día UTC', S + 'sql_operation_facts_service.py', "'utc_transaction_day' if day_zones == {'UTC'} else 'other_zone'", "'utc_transaction_day'"),
    ('aviso sin mecánica', S + 'execution_scope_service.py', 'convirtiendo el valor almacenado con la zona de la sesión (UTC)', 'tal como están'),
    ('hecho del revisor sin actualizar', S + 'sql_operation_facts_service.py', "'session_time_zone_fixed_by_executor': True,", "'session_time_zone_fixed_by_executor': False,"),
]


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', 'verificar_vinculo_valor_fila.py', *CLASSES]
    done = subprocess.run(args, cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=240)
    last = [l for l in (done.stdout + done.stderr).splitlines() if l.startswith(('OK', 'FAILED', 'Ran '))]
    return done.returncode, ' '.join(last[-2:])


with tempfile.TemporaryDirectory() as temp:
    folder = Path(temp) / 'copia'
    folder.mkdir()
    archive = subprocess.run(['git', 'archive', 'HEAD'], cwd=REPO, capture_output=True, check=True).stdout
    import io, tarfile
    tarfile.open(fileobj=io.BytesIO(archive)).extractall(folder, filter='data')
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    survived = []
    for name, path, old, new in [m for m in MUTANTS if not sys.argv[1:] or m[0] in sys.argv[1:]]:
        target = folder / path
        raw = target.read_bytes().decode('utf-8')
        crlf = '\r\n' in raw
        s = raw.replace('\r\n', '\n')
        assert s.count(old) == 1, (name, s.count(old))
        target.write_bytes(((s.replace(old, new)).replace('\n', '\r\n') if crlf else s.replace(old, new)).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:70], flush=True)
        if not code:
            survived.append(name)
        target.write_bytes(raw.encode('utf-8'))
    print('sobreviven:', survived)
