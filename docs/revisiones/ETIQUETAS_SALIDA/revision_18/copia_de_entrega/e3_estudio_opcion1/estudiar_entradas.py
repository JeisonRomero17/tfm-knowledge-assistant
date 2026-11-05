"""Estudio offline (sin red ni LLM) de las peticiones exactas de generación (llamada 6) y reparación (llamada 12)
de E3a: qué documentación recibieron, cómo llegó el defecto de zona horaria, qué instrucciones las rigen y qué
hicieron los candidatos. Solo lee `e3/ejecucion/salida/e3a/`; escribe `hallazgos.json` en esta carpeta.

Uso, desde la copia aislada: ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
RUN = HERE.parent / 'ejecucion' / 'salida' / 'e3a'
UTC_RULE = 'La fecha de creación y la fecha de cierre registradas se interpretan en UTC.'
ZONE = re.compile(r'UTC|zona horaria|AT TIME ZONE|timezone\(|zona de (la )?sesi', re.I)


def calls():
    ins = {r['index']: r for r in map(json.loads, (RUN / 'entradas.jsonl').read_text(encoding='utf-8').splitlines())}
    outs = {r['index']: r for r in map(json.loads, (RUN / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines())}
    return ins, outs


def zone_facts(sql):
    from backend.app.services.sql_semantic_validator_service import _operation_facts
    schema = json.loads((HERE.parents[1] / 'e2' / 'esquema_dominio_cobalto.json').read_text(encoding='utf-8'))
    refs = _operation_facts(sql, schema)['temporal_context']['naive_timestamp_references']
    return {'references': len(refs), 'with_zone': sum(r['zone_applied'] for r in refs),
            'computation_references_without_zone': sum(r['occurrences'] for r in refs if not r['zone_applied'])}


def main():
    ins, outs = calls()
    gen, rep = ins[6], ins[12]
    assert gen['format'] == 'RelatedSQLGenerationResult' and rep['format'] == 'EntitySQLGenerationResult'
    payload_gen, payload_rep = json.loads(gen['input'][-1]['content']), json.loads(rep['input'][-1]['content'])
    system = gen['input'][0]['content']
    predicate = json.loads(ins[4]['input'][-1]['content']) if ins[4]['input'][-1]['content'].startswith('{') else None
    error = payload_rep['validation_error']
    defects = [part.split('»', 1)[0].split('«', 1)[-1][:90] for part in error.split('Condición documental no implementada')[1:]]
    candidates = [outs[i]['output_parsed'].get('sql') for i in (6, 12)]
    findings = {
        'documentacion': {
            'regla_utc_en_dependency_context_generacion': UTC_RULE in payload_gen['dependency_context'],
            'regla_utc_en_dependency_context_reparacion': UTC_RULE in payload_rep['dependency_context'],
            'documentation_evidence': [payload_gen.get('documentation_evidence'), payload_rep.get('documentation_evidence')],
            'esquema_declara_timestamp_without_time_zone': 'created_at: timestamp without time zone' in payload_gen['authorized_schema'],
            'documentary_predicate_reviews_citas': payload_gen['documentary_predicate_reviews'][0]['document_quotes'],
            'regla_utc_en_documentary_predicate_reviews': any('UTC' in q for q in payload_gen['documentary_predicate_reviews'][0]['document_quotes']),
            'revision_de_predicados_recibio_la_regla_utc': UTC_RULE in ins[4]['input'][-1]['content'],
        },
        'defecto_utc_en_la_reparacion': {
            'en_validation_error': UTC_RULE in error and 'No fija UTC' in error,
            'defectos_documentales_en_orden': defects,
            'repair_instruction': payload_rep['repair_instruction'],
        },
        'instrucciones': {
            'prompt_de_sistema_identico_en_ambas': system == rep['input'][0]['content'],
            'menciones_de_zona_en_el_prompt_de_sistema': len(ZONE.findall(system)),
            'menciones_de_zona_en_el_mensaje_developer': len(ZONE.findall(gen['input'][1]['content'])),
            'repair_instruction_habla_de_un_defecto_en_singular': 'el defecto concreto de validation_error' in payload_rep['repair_instruction'],
            'alguna_instruccion_contra_aplicar_zona': None,  # ninguna encontrada: ver ESTUDIO.md §2
        },
        'candidatos': {
            'generacion': zone_facts(candidates[0]) if candidates[0] else None,
            'reparacion': zone_facts(candidates[1]) if candidates[1] else None,
            'reparacion_corrige': {
                'etiqueta_sin_asignar_reutilizada': 'GROUP BY' in candidates[1] and "THEN 'Sin asignar'" not in candidates[1].split('GROUP BY', 1)[1],
                'cierre_posterior_al_instante': 'c.closed_at <= CURRENT_TIMESTAMP' in candidates[1],
                'creacion_posterior_al_instante_en_cerrados': 'c.created_at <= CURRENT_TIMESTAMP' in candidates[1],
                'aplica_utc': 'AT TIME ZONE' in candidates[1].upper() or 'TIMEZONE(' in candidates[1].upper(),
            },
        },
        'modelos': {i: ins[i]['model'] for i in (4, 6, 12)},
    }
    (HERE / 'hallazgos.json').write_text(json.dumps(findings, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(findings, ensure_ascii=False, indent=1))
    return findings


if __name__ == '__main__':
    main()
