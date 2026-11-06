"""Sin llamadas ni base: qué casos anteriores recorren el código cambiado en r4-r7.

Lee la batería integrada (integracion/ejecucion/salida, código congelado_r3) y las ejecuciones posteriores, y comprueba con
el código actual, para cada caso:
- r4 (contrato y ciclo del intérprete): si el caso llama a AnalysisChange (y qué prompt recibió frente al vigente);
- r5 (diagnóstico de ámbito no ejecutado): si la decisión grabada tiene un ámbito no ejecutado con salidas;
- r6 (corrección de fragmentos): si el plan grabado tiene un paso SQL con fragmento ausente o no literal;
- r7 (hechos): si los verified_facts que produce r7 para su SQL difieren de los de r6 (copia verificada en comparacion_m1/hechos_r6);
- M2 (hipotético): si el caso llama a DocumentaryRuleReview.

Uso, desde prototype/: ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')
HERE = Path(__file__).resolve().parent
I = HERE.parent
FACTS_R6 = I / 'latencia_e6/comparacion_m1/hechos_r6/sql_operation_facts_service_r6.py'
SCHEMA = json.loads((I.parent / 'e2/esquema_dominio_cobalto.json').read_text(encoding='utf-8'))


def lines(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines()] if Path(path).exists() else []


def main():
    import backend.app.services.analysis_state_service as asm
    import backend.app.services.planner_service as pm
    import backend.app.services.sql_operation_facts_service as f7
    from backend.app.models.planner_models import QueryPlan
    spec = importlib.util.spec_from_file_location('f6', FACTS_R6)
    f6 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(f6)
    run = I / 'ejecucion/salida'
    summary = json.loads((run / 'resumen.json').read_text(encoding='utf-8'))
    report = {}
    for turn, data in summary['turns'].items():
        if 'calls_by_format' not in data or turn.startswith('V'):
            continue
        calls, entries = lines(run / turn / 'llamadas.jsonl'), lines(run / turn / 'entradas.jsonl')
        formats = [c['format'] for c in calls]
        response = json.loads((run / turn / 'respuesta.json').read_text(encoding='utf-8'))
        changes = [c['output_parsed'] for c in calls if c['format'] == 'AnalysisChange']
        plans = [c['output_parsed'] for c in calls if c['format'] == 'QueryPlan']
        unexecuted = [s['scope_id'] for ch in changes for s in ch['scopes']
                      if s['scope_id'] not in ch['execute_scope_ids'] and any(k['kind'] == 'output' for k in s['changes'])]
        question = response.get('question')
        defects = [d for p in plans for d in pm.sql_fragment_defects(QueryPlan.model_validate(p), question)]
        sql = data.get('executed_sql')
        sql = sql[0] if isinstance(sql, list) and sql else sql
        schema = SCHEMA
        same_facts = None
        contexts = None
        if sql:
            contexts = (f7.operation_facts(sql, schema).get('filter_contexts'))
            same_facts = {k: v for k, v in f6.operation_facts(sql, schema).items()} == f7.operation_facts(sql, schema)
        # Prompt de estado enviado (congelado_r3) frente al vigente: el contrato de r4 es la única diferencia.
        state_entry = next((e for c, e in zip(calls, entries) if c['format'] == 'AnalysisChange'), None)
        state_prompt_same = None if state_entry is None else state_entry['input'][0]['content'] == asm.STATE_SYSTEM_PROMPT
        planner_entry = next((e for c, e in zip(calls, entries) if c['format'] == 'QueryPlan'), None)
        report[turn] = {
            'pregunta': question, 'herramientas': sorted({f for f in formats}), 'pasa_entonces': data.get('passes'),
            'llamadas': data.get('calls'), 'coste_usd': data.get('cost_usd'), 'sql': bool(sql),
            'r4_llama_interprete': 'AnalysisChange' in formats, 'r4_prompt_estado_igual_al_vigente': state_prompt_same,
            'r4_ambitos_ejecutados': [len(ch['execute_scope_ids']) for ch in changes], 'r4_ambitos_propuestos': [len(ch['scopes']) for ch in changes],
            'r5_ambito_no_ejecutado_con_salida': unexecuted, 'r6_defectos_de_fragmento': defects,
            'r6_prompt_planificador_incluido': None if planner_entry is None else pm.PLANNER_SYSTEM_PROMPT in planner_entry['input'][0]['content'],
            'r7_hechos_iguales_a_r6': same_facts, 'r7_filter_contexts': contexts,
            'm2_llama_comprobacion_por_regla': 'DocumentaryRuleReview' in formats}
    (HERE / 'afectacion.json').write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    for turn, r in report.items():
        print(turn, json.dumps({k: v for k, v in r.items() if k not in ('herramientas',)}, ensure_ascii=False)[:560])
        print('   formatos:', r['herramientas'])


if __name__ == '__main__':
    main()
