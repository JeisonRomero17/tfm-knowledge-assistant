"""Reproducción offline (sin red ni LLM): cómo trata el flujo SQL completo de producción la combinación de E2
ronda 3 / SQL 13 — defecto del SQL detectado (negación vinculada de b14) más revisión no concluyente
(exhaustividad) — y qué recibe el único intento de reparación.

Recorrido real: SQLService.ask → _execute_checked → validate_sql / validate_sql_semantics → revisión de
criterios (stub) → validate_sql_operation → revisión de operación (stub) → check_rules con la RESPUESTA REAL
GRABADA de la continuación de E2 (ronda 3, SQL 13) → decide → rechazo → TextToSQLService.repair (interceptado:
se registran sus argumentos y no se genera nada). La ejecución SQL está bloqueada. Reglas: juego 3 de E1-R1 por
el almacén en memoria del arnés de E2; esquema: copias de las dos formas de producción.

Uso, desde la copia aislada: ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
import contextlib
import copy
import importlib.util
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, '.')
import backend.app.services.documentary_rule_service as drs  # noqa: E402
import backend.app.services.sql_semantic_validator_service as vm  # noqa: E402
import backend.app.services.sql_service as sm  # noqa: E402
from backend.app.models.sql_models import SQLGenerationResult  # noqa: E402

HERE = Path(__file__).resolve().parent
E2 = HERE.parent / 'e2'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    e2 = load('comprobar_e2', E2 / 'comprobar_e2.py')
    schema = json.loads((E2 / 'esquema_dominio_cobalto.json').read_text(encoding='utf-8'))
    text = (E2 / 'congelado' / 'esquema.txt').read_text(encoding='utf-8')
    sets, found, context = e2.rule_sets(), e2.structures(), e2.recorded()
    sql = e2.read_sql('13_exclusion_de_mas')
    recorded = next(c for c in map(json.loads, (E2 / 'continuacion' / 'salida' / 'llamadas.jsonl').read_text(
        encoding='utf-8').splitlines()) if (c['round'], c['sql']) == (3, '13_exclusion_de_mas'))
    stub = e2.StubReviews(sql)
    original_parse = stub.parse
    sent = {}

    def parse(**kwargs):
        if getattr(kwargs['text_format'], '__name__', '') == 'DocumentaryRuleReview':
            sent['fingerprint'] = e2.fingerprint({'input': kwargs['input'], 'text_format': kwargs['text_format']})
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(recorded['output_parsed']))
        return original_parse(**kwargs)
    stub.responses = SimpleNamespace(parse=parse)
    generation = SQLGenerationResult(answerable=True, sql=sql, structured_query=None,
                                     tables_used=['support.cases', 'support.agents'], explanation='SQL 13 de E2')
    object.__setattr__(generation, '_requires_full_sql', True)
    object.__setattr__(generation, '_documentary_predicate_reviews', context['predicate_reviews'])
    object.__setattr__(generation, '_ordering_decision', context['ordering'])
    repair = Mock(return_value=None)
    service = sm.SQLService.__new__(sm.SQLService)
    service.text_to_sql = SimpleNamespace(model='stub-sin-llamada', client=stub, generate=Mock(return_value=generation),
                                          repair=repair)
    log, outcome = io.StringIO(), None
    with patch.dict(os.environ, e2.ENV), patch.object(drs, 'STORE', e2.MemoryStore(found, sets[3])), \
            patch.object(vm, 'build_sql_context', lambda domain: text), \
            patch.object(vm, 'get_domain_schema', lambda domain: copy.deepcopy(schema)), \
            patch.object(sm, 'execute_read_only_sql', side_effect=AssertionError('no debe ejecutarse SQL')) as database, \
            contextlib.redirect_stdout(log):
        try:
            outcome = service.ask(context['question'], 'cobalto', dependency_context=context['dependency_context'])
        except Exception as exc:  # noqa: BLE001 - se registra el desenlace
            outcome = f'{type(exc).__name__}: {exc}'
    frozen = next(r['fingerprint'] for r in json.loads((E2 / 'congelado_2' / 'indice.json').read_text(encoding='utf-8'))['requests']
                  if (r['round'], r['sql']) == (3, '13_exclusion_de_mas'))
    arguments = repair.call_args.kwargs if repair.called else {}
    error = arguments.get('database_error', '')
    report = {
        'check_request_identical_to_congelado_2': sent.get('fingerprint') == frozen,
        'calls_by_format': stub.formats + ['DocumentaryRuleReview'],
        'sql_executed': database.called,
        'repair_called': repair.call_count,
        'repair_arguments': {k: v for k, v in arguments.items() if k not in ('database_error', 'dependency_context',
                                                                             'documentary_predicate_reviews')},
        'repair_receives_sql_defect_b14': 'Fecha de cierre en casos abiertos' in error and 'no implementada' in error,
        'repair_receives_inconclusive_exhaustiveness': 'falta evidencia para atribuirla' in error,
        'repair_error_full': error,
        'outcome_after_repair_none': outcome if isinstance(outcome, str) else {
            k: outcome.get(k) for k in ('status', 'sql_repaired', 'generated_sql') if isinstance(outcome, dict)},
        'log_tags': sorted({line.split(']')[0] + ']' for line in log.getvalue().splitlines() if line.startswith('[')}),
    }
    (HERE / 'reproduccion_rechazo_13.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'repair_error_full'}, ensure_ascii=False, indent=1))
    print('--- error que recibe la reparación ---')
    print(error)
    return report


if __name__ == '__main__':
    main()
