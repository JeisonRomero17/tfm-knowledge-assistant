"""Análisis de cada E6 de la revalidación sobre su salida grabada. Solo lectura: sin red, LLM ni base.

Para cada E6_n y cada candidato SQL que llegó a la revisión documental por regla:
- forma: si compara el valor con un CASE de constantes (la forma que acredita r20), con una constante simple u otra;
- activación: null_propagation que RECIBIÓ el revisor en la petición grabada (verified/unknown y con qué se compara);
- veredicto documental: errores de SQL y de revisión de [SQL DOCUMENTARY RULE CHECK] y validez de [SQL OPERATION REVIEW];
y por caso: resultado final, reparaciones, latencia, llamadas y coste.
Activación no es efecto: un null_propagation verified solo acredita que las filas sin rama aplicable quedan fuera; no que las
constantes de SLA ni las condiciones WHEN sean correctas. Eso lo decide la revisión por regla, unidad por unidad.
Uso, desde prototype/: ..\\.venv\\Scripts\\python.exe -X utf8 <este script> [<dir_salida>]
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / 'salida'


def jsonl(path):
    return [json.loads(l) for l in Path(path).read_text(encoding='utf-8').splitlines() if l.strip()] if Path(path).exists() else []


def prefixed(lines, prefix):
    return [json.loads(l[len(prefix):]) for l in lines if l.startswith(prefix)]


def form(entry):
    prop = entry['null_propagation']
    kinds = prop.get('compared_with') or []
    if any(k.startswith('case_of_') for k in kinds):
        return 'case_de_constantes'
    if kinds:
        return 'constante_simple'
    return 'otra'


def value_context(review):
    """La entrada de filter_contexts del valor comparado (no la del CASE de objetivos por prioridad)."""
    entries = [e for e in review['verified_facts'].get('filter_contexts', []) if 'priority' not in e['case']]
    return entries[0] if entries else None


def main():
    summary = json.loads((OUT / 'resumen.json').read_text(encoding='utf-8'))
    bodies = {}
    for round_dir in sorted(p for p in OUT.iterdir() if p.is_dir()):
        for item in jsonl(round_dir / 'registro' / 'entradas.jsonl'):
            bodies[(round_dir.name, item['attempt'])] = item['body']
    report = {'ledger': summary['ledger'], 'stopped': summary['stopped'], 'casos': {}}
    for record in summary['registros']:
        case, round_id = record['caso'], record['ronda']
        folder = OUT / round_id / case
        row = {k: record.get(k) for k in ('resultado', 'segundos', 'coste_usd', 'llamadas', 'criterios_fallidos')}
        if not folder.exists():
            report['casos'][f'{round_id}/{case}'] = row
            continue
        lines = (folder / 'log.txt').read_text(encoding='utf-8').splitlines()
        calls = jsonl(folder / 'llamadas.jsonl')
        row['reparaciones_sql'] = sum(1 for l in lines if l.startswith('[SQL REPAIR REQUEST]'))
        row['reparacion_fallida'] = any(l.startswith('[SQL REPAIR FAILED]') for l in lines)
        row['revisiones_de_operacion'] = [r.get('valid') for r in prefixed(lines, '[SQL OPERATION REVIEW] ')]
        row['revisiones_documentales'] = [{k: r.get(k) for k in ('sql_errors', 'review_errors')} for r in prefixed(lines, '[SQL DOCUMENTARY RULE CHECK] ')]
        if case.startswith('E6'):
            candidates = []
            for call in calls:
                if call.get('format') != 'DocumentaryRuleReview':
                    continue
                review = json.loads(bodies[(round_id, call['attempt'])]['input'][-1]['content'])
                entry = value_context(review)
                candidates.append({'candidato': review.get('sql_candidate_id'),
                                   'forma': form(entry) if entry and entry['null_propagation']['status'] == 'verified' else ('sin_contexto' if not entry else 'no_acreditada'),
                                   'compara_con_case': _compares_with_case(review['sql']),
                                   'null_propagation': entry['null_propagation'] if entry else None})
            row['candidatos_revision_documental'] = candidates
            row['aparecio_comparacion_con_case'] = any(c['compara_con_case'] for c in candidates)
            row['comprobacion_nueva_activada'] = any(c['forma'] == 'case_de_constantes' for c in candidates)
            errors = [e for r in prefixed(lines, '[SQL OPERATION REVIEW] ') for e in (r.get('errors') or [])]
            row['condiciones_indeterminadas'] = sum(1 for e in errors if e.startswith('Condición documental indeterminada'))
            row['negaciones_documentales'] = sum(1 for e in errors if 'no implementada' in e.lower() or 'not_implemented' in e)
            contrast = folder / 'contraste.json'
            if contrast.exists():
                data = json.loads(contrast.read_text(encoding='utf-8'))
                matrix = ((data.get('matriz') or {}).get('report') or {})
                row['contraste_v6'] = {'datos_actuales_iguales': (matrix.get('current_data') or {}).get('equal'),
                                       'matriz_utc': ((matrix.get('matrix') or {}).get('UTC') or {}).get('agree')}
        report['casos'][f'{round_id}/{case}'] = row
    if OUT == HERE / 'salida':  # sobre otra salida (p. ej. una ejecución anterior) solo se muestra: no se escribe en su evidencia
        (HERE / 'analisis_e6.json').write_text(json.dumps(report, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=1))


def _compares_with_case(sql):
    """True si un CASE se compara con otro CASE: `END [)] <op> [(] CASE` (forma textual, solo para el registro)."""
    import re
    return bool(re.search(r'END\s*\)*\s*(<=|>=|<>|!=|<|>|=)\s*\(*\s*CASE\b', ' '.join(sql.split()), re.I))


if __name__ == '__main__':
    main()
