"""Reconstrucción de la ejecución real 0d0961024c71 por el recorrido de
producción completo, con los datos exactos del registro.

- Real: SQLService.ask, _execute_checked, validate_sql (autorización),
  validate_sql_semantics (barrera y P4a), validate_sql_operation (resolución
  de referencias, condiciones, cobertura), la única reparación y el esquema
  del dominio (introspección de solo lectura).
- Grabado: la consulta del paso ([SQL ENTRADA]), el contexto de dependencias
  ([SQL CONTEXTO DEPENDENCIAS]), las revisiones de predicados y la decisión
  de orden, los dos candidatos ([SQL CANDIDATE]) y las dos salidas del
  revisor de operación ([SQL OPERATION REVIEW]).
- Las salidas registradas del revisor ya incluyen los errores que añadió el
  backend. Se reconstruye la salida cruda con errors=[] y se comprueba que el
  backend vuelve a producir EXACTAMENTE la lista registrada: si el revisor
  hubiera devuelto errores propios, la comparación fallaría.
- No se ejecuta SQL: si el recorrido llegara al ejecutor, falla.

Uso, desde prototype/ (lee el esquema en solo lectura, sin LLM):
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> [salida.json]
"""
import contextlib
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, '.')
import backend.app.services.sql_semantic_validator_service as vm  # noqa: E402
import backend.app.services.sql_service as sm  # noqa: E402
from backend.app.models.sql_models import SQLGenerationResult  # noqa: E402

HERE = Path(__file__).resolve().parent
RECORD = HERE.parent / 'registro'


def recorded():
    entries = json.loads((RECORD / 'registro_0d0961024c71.json').read_text(encoding='utf-8'))
    by = {}
    for entry in entries:
        by.setdefault(entry['tag'], []).append(entry)
    lines = (RECORD / 'sql_entrada.txt').read_text(encoding='utf-8').split('\n')
    question = '\n'.join([lines[0].split('question=', 1)[1]] + lines[1:]).rstrip('\n')
    context = (RECORD / 'contexto_dependencias.json').read_text(encoding='utf-8').rstrip('\n')
    return by, question, context


def raw_review(logged):
    """Salida cruda del revisor: la registrada sin los errores del backend."""
    return {**logged, 'errors': []}


def generation(sql, by):
    result = SQLGenerationResult(answerable=True, sql=sql, structured_query=None,
                                 tables_used=['support.cases', 'support.agents'], explanation='registrado')
    object.__setattr__(result, '_requires_full_sql', True)
    object.__setattr__(result, '_documentary_predicate_reviews', by['SQL PREDICATE REVIEW'][0]['json'])
    object.__setattr__(result, '_ordering_decision', by['SQL ORDERING DECISION'][0]['json'])
    return result


def replay(first_sql=None, repaired_sql=None, reviews=None):
    """Recorrido de producción. Por defecto, los datos registrados; las pruebas
    pueden sustituir un candidato o una revisión (siempre salidas crudas)."""
    by, question, context = recorded()
    first_sql = first_sql or by['SQL CANDIDATE'][0]['json']['sql']
    repaired_sql = repaired_sql or by['SQL CANDIDATE'][1]['json']['sql']
    reviews = list(reviews or [raw_review(item['json']) for item in by['SQL OPERATION REVIEW']])
    formats = []

    def parse(**kwargs):
        formats.append(getattr(kwargs['text_format'], '__name__', str(kwargs['text_format'])))
        if not reviews:
            raise AssertionError('llamada al revisor no prevista por el registro')
        # Revisiones 16-17: las salidas grabadas son del contrato anterior; se
        # migran con la regla M17 de soporte_citas_sql, que conserva sus errores
        # (omitida o sin desglose -> undetermined, nunca non_condition).
        from soporte_citas_sql import validating
        return SimpleNamespace(output_parsed=validating(kwargs['text_format'], kwargs).model_validate(
            reviews.pop(0)))

    client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
    service = sm.SQLService.__new__(sm.SQLService)
    service.text_to_sql = SimpleNamespace(model='replay', client=client,
                                          generate=Mock(return_value=generation(first_sql, by)),
                                          repair=Mock(return_value=generation(repaired_sql, by)))
    log, result = io.StringIO(), None
    with patch.object(sm, 'execute_read_only_sql', side_effect=AssertionError('no debe ejecutarse SQL')) as database, \
            contextlib.redirect_stdout(log):
        try:
            result = service.ask(question, 'cobalto', dependency_context=context)
        except ValueError as exc:
            result = exc
    return {'result': result, 'log': log.getvalue(), 'formats': formats, 'database': database,
            'repair': service.text_to_sql.repair, 'by': by}


def logged_lines(log, tag):
    prefix = f'[{tag}] '
    return [line[len(prefix):] for line in log.splitlines() if line.startswith(prefix)]


def main(out=None):
    run = replay()
    by, log = run['by'], run['log']
    replayed_reviews = [json.loads(item) for item in logged_lines(log, 'SQL OPERATION REVIEW')]
    report = {
        'call_sequence': run['formats'],
        'repair_calls': run['repair'].call_count,
        'database_calls': run['database'].call_count,
        'final_error': str(run['result']),
        'review_errors_equal': [replayed['errors'] == original['json']['errors']
                                for replayed, original in zip(replayed_reviews, by['SQL OPERATION REVIEW'])],
        'repair_request_equal': logged_lines(log, 'SQL REPAIR REQUEST') == [by['SQL REPAIR REQUEST'][0]['text']],
        'repair_failed_equal': logged_lines(log, 'SQL REPAIR FAILED') == [by['SQL REPAIR FAILED'][0]['text']],
        'documentary_conditions_lines': [json.loads(item) for item in logged_lines(log, 'SQL DOCUMENTARY CONDITIONS')],
        'documentary_conditions_equal_first': (json.loads(logged_lines(log, 'SQL DOCUMENTARY CONDITIONS')[0])
                                               == by['SQL DOCUMENTARY CONDITIONS'][0]['json']),
    }
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if out:
        Path(out).write_text(text, encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else None)
