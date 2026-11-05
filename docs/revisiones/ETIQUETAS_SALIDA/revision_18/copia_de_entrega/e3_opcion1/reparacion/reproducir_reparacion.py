r"""Reproducción offline (sin red ni LLM) de la reparación de E3b tras la opción 1.

Recorrido de producción por SQLService.ask con el plan de salida REGISTRADO de E3b (respuesta grabada de mini):
generación en SQL completo (agrupación por estado) -> rechazo simulado de la validación semántica -> la única
reparación. Se registra el formato que recibe la reparación y si una respuesta estructurada (conteo sin columnas)
sería aceptada y ejecutada. Las respuestas del generador y del revisor son sustitutos: solo se examina el contrato
que producción ofrece y lo que acepta, no lo que haría el modelo.

Uso: ..\.venv\Scripts\python.exe -X utf8 -I docs\revisiones\E5_R1\herramientas\run_offline.py . <este script>
"""
import contextlib
import copy
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')

import backend.app.services.sql_service as sm  # noqa: E402
import backend.app.services.text_to_sql_service as tsm  # noqa: E402

R18 = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18')
RUN = R18 / 'e3' / 'ejecucion_2' / 'salida' / 'e3b'
SCHEMA = json.loads((R18 / 'e2' / 'esquema_dominio_cobalto.json').read_text(encoding='utf-8'))
GROUPED_SQL = ("SELECT c.status, COUNT(*) AS casos\nFROM support.cases AS c\nWHERE c.priority = 'HIGH'\n"
               "GROUP BY c.status\nORDER BY c.status;")
STRUCTURED_REPAIR = {'operation': 'count', 'columns': [], 'order_by': [], 'limit': None, 'criteria': [
    {'key': 'population', 'conditions': []},
    {'key': 'priority', 'conditions': [{'kind': 'column', 'column': 'priority', 'duration': None, 'operator': 'eq',
                                        'values': ['HIGH'], 'value_quote': 'HIGH', 'value_source': 'literal',
                                        'derivation': None}]}]}


def recorded():
    read = lambda name: {r['index']: r for r in map(json.loads, (RUN / name).read_text(encoding='utf-8').splitlines())}
    ins, outs = read('entradas.jsonl'), read('llamadas.jsonl')
    log = (RUN / 'log.txt').read_text(encoding='utf-8').splitlines()
    start = next(i for i, line in enumerate(log) if line.startswith('[SQL ENTRADA] '))
    end = next(i for i in range(start + 1, len(log)) if log[i].startswith('['))
    question = '\n'.join([log[start]] + log[start + 1:end]).split(' question=', 1)[1]
    plan = next(r for r in outs.values() if r['format'] == 'AuthorizedOutputPlan')['output_parsed']
    schema_text = json.loads(next(r for r in ins.values() if r['format'] == 'AuthorizedOutputPlan')
                             ['input'][-1]['content'])['authorized_schema']
    return question, plan, schema_text


def run(repair_reply='structured'):
    """Devuelve lo que ve y acepta producción. repair_reply: 'structured' (conteo sin columnas) o 'sql'."""
    question, plan, schema_text = recorded()
    sent = []

    def parse(**kwargs):
        fmt = kwargs['text_format']
        sent.append(fmt.__name__)
        if fmt.__name__ == 'AuthorizedOutputPlan':
            return SimpleNamespace(output_parsed=fmt.model_validate(plan))
        if len(sent) == 2:  # generación: SQL completo agrupado
            data = {'answerable': True, 'structured_query': None, 'sql': GROUPED_SQL,
                    'tables_used': ['support.cases'], 'explanation': 'agrupado'}
        else:  # la única reparación
            data = {'answerable': True, 'sql': '' if repair_reply == 'structured' else GROUPED_SQL,
                    'tables_used': ['support.cases'], 'explanation': 'reparado',
                    'structured_query': STRUCTURED_REPAIR if repair_reply == 'structured' else None}
        try:
            return SimpleNamespace(output_parsed=fmt.model_validate(data))
        except Exception as exc:  # noqa: BLE001 - el contrato no admite esa respuesta
            raise RuntimeError(f'contrato {fmt.__name__} rechaza la respuesta: {type(exc).__name__}') from exc
    generator = tsm.TextToSQLService.__new__(tsm.TextToSQLService)
    generator.client, generator.model = SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini'
    service = sm.SQLService.__new__(sm.SQLService)
    service.text_to_sql = generator
    calls = {'semantic': 0}

    def semantic(**kwargs):
        calls['semantic'] += 1
        if calls['semantic'] == 1:
            raise ValueError('Revisión simulada: rechazo del primer candidato.')
    executed = []

    def execute(sql, domain):
        executed.append(sql)
        return {'domain': domain, 'sql': sql, 'tables_used': ['support.cases'], 'columns': ['count'], 'rows': [{'count': 10}], 'row_count': 1, 'returned_row_count': 1,
                'total_row_count': 1, 'truncated': False}
    out, outcome = io.StringIO(), {}
    with contextlib.redirect_stdout(out), \
            patch.object(tsm, 'build_sql_context', lambda domain: schema_text), \
            patch.object(tsm, 'get_domain_schema', lambda domain: copy.deepcopy(SCHEMA)), \
            patch.object(sm, 'get_domain_schema', lambda domain: copy.deepcopy(SCHEMA)), \
            patch.object(sm, 'validate_sql', lambda **kwargs: None), \
            patch.object(sm, 'validate_sql_semantics', semantic), \
            patch.object(sm, 'validate_sql_operation', lambda **kwargs: None), \
            patch.object(sm, 'execute_read_only_sql', execute):
        try:
            result = service.ask(question=question, domain='cobalto', dependency_context=None)
            outcome = {'status': 'executed', 'executed_sql': executed[-1], 'repaired': result.get('sql_repaired')}
        except Exception as exc:  # noqa: BLE001
            outcome = {'status': 'rejected', 'error': f'{type(exc).__name__}: {exc}'[:300]}
    modes = [line for line in out.getvalue().splitlines() if line.startswith('[SQL GENERATION MODE]')]
    return {'formats': sent, 'generation_mode': modes, **outcome}


if __name__ == '__main__':
    for reply in ('structured', 'sql'):
        report = run(reply)
        report['grouping_kept'] = 'GROUP BY' in (report.get('executed_sql') or '')
        print(json.dumps({'repair_reply': reply, **report}, ensure_ascii=False, indent=1))
