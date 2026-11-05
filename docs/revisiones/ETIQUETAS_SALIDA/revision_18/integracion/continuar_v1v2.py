"""Continuación V1 → V2 con caché parcial (opción b; NO EJECUTADA), con el código de referencia_r4.

Reutiliza validar_integrado.py (guarda, límites, paradas previas y criterios de exactitud de E6) y repetir_v1v2.py
(solo los turnos V1 y V2). Cambia únicamente el tratamiento de la caché de reglas, sin tocar producción:

- Parada previa: las reglas ya guardadas deben ser exactamente las congeladas (página, versión, hash, contrato,
  modelo y md5) y seguir vigentes: la estructura guardada de su página tiene la misma versión y el mismo
  storage_sha256, su contract_sha256 es el vigente y su modelo es el de extracción configurado. Si alguna no lo es,
  el arnés se detiene antes de llamar y no borra nada.
- V1 (E6): todos los criterios de exactitud de E6, más la caché parcial: se reutilizan las páginas cuya clave ya
  estaba guardada y se extraen únicamente las que faltaban (ni más ni menos), cada una una vez, con el modelo
  configurado; las filas existentes quedan idénticas.
- V2 (E6, otra conversación; solo si V1 pasa): los mismos criterios de exactitud y reutilización completa: todas las
  páginas solicitadas estaban en la caché, ninguna llamada RuleExtraction, ninguna línea de extracción, filas
  idénticas antes y después, y comprobación por regla ejecutada con ellas.

Qué página pide la comprobación lo registra validar_integrado.run_turn (envoltorio de solo observación sobre
sql_semantic_validator_service.rules_for_structure, el único punto de llamada).

Uso, desde prototype/ (con la clave y la base de .env cargadas por el lanzador, sin mostrarlas):
    python -X utf8 <este script> congelar --autorizado <dir>          (lecturas gratuitas)
    python -X utf8 <este script> ejecutar --autorizado <dir_salida> <dir_congelado>
"""
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('repetir_v1v2', HERE / 'repetir_v1v2.py')
rv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rv)
vi, e3 = rv.vi, rv.vi.e3

EXTRACTION_MODEL = vi.MODELS['DOCUMENTARY_EXTRACTION_MODEL']
_base_db_state = vi.db_state


def contract_sha256():
    from backend.app.services.documentary_rule_service import CONTRACT_SHA256
    return CONTRACT_SHA256


# ---------------------------------------------------------------- estado de la caché (solo lectura)

def db_state(conversation_id=None):
    state = _base_db_state(conversation_id)
    if not state.get('tables'):
        return state
    rows = vi.read_only([
        ("SELECT page_id, version, storage_sha256, contract_sha256, model, md5(rules::text) "
         "FROM assistant_config.documentary_rules ORDER BY page_id, version, model", None),
        ("SELECT s.page_id, s.version, s.storage_sha256 FROM assistant_config.confluence_page_structure s "
         "WHERE s.page_id IN (SELECT page_id FROM assistant_config.documentary_rules) "
         "ORDER BY s.page_id, s.version", None),
    ])
    structures = {}
    for page_id, version, digest in rows[1]:
        structures.setdefault(str(page_id), []).append([version, digest])
    return {**state, 'rule_rows': [list(r) for r in rows[0]], 'rule_structures': structures}


def row_validity(row, structures, contract):
    page_id, version, digest, row_contract, model, _ = row
    return {'estructura_misma_version_y_hash': structures.get(str(page_id)) == [[version, digest]],
            'contrato_vigente': row_contract == contract, 'modelo_configurado': model == EXTRACTION_MODEL}


def rules_precheck(initial, index):
    frozen = index.get('rules_at_freeze')
    if frozen is None:
        raise SystemExit('La congelación no registra las reglas guardadas: congela con este arnés.')
    if initial['rule_rows'] != frozen:
        raise SystemExit(f'Las reglas guardadas cambiaron desde la congelación: {initial["rule_rows"]} != {frozen}')
    contract = contract_sha256()
    invalid = {f'{row[0]} v{row[1]}': checks for row in initial['rule_rows']
               for checks in [row_validity(row, initial['rule_structures'], contract)] if not all(checks.values())}
    if invalid:
        raise SystemExit(f'Reglas guardadas no vigentes (no se borra nada): {invalid}')


# ---------------------------------------------------------------- congelación (lecturas gratuitas)

def congelar(out_dir, references=None, plain=None, state=None):
    index = vi.congelar(out_dir, references=references, plain=plain)
    initial = (state or vi.db_state)()
    if not initial.get('tables'):
        raise SystemExit('Faltan las tablas de la revisión 18.')
    index['rules_at_freeze'] = initial['rule_rows']
    index['rules_validity_at_freeze'] = {f'{row[0]} v{row[1]}': row_validity(row, initial['rule_structures'],
                                                                             contract_sha256())
                                         for row in initial['rule_rows']}
    index['contract_sha256'] = contract_sha256()
    (Path(out_dir) / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'reglas_congeladas': [row[:2] + [row[5]] for row in index['rules_at_freeze']],
                      'vigentes': index['rules_validity_at_freeze']}, ensure_ascii=False))
    return index


# ---------------------------------------------------------------- criterios

def _key(entry):
    return (str(entry['page_id']), entry['version'], entry['storage_sha256'], entry['contract_sha256'], entry['model'])


def evaluate(turn, result, index, guard, before, after, out):
    formats = [r.get('format') for r in guard.records]
    extraction_lines = [json.loads(line.split('] ', 1)[1]) for line in result['log'].splitlines()
                        if line.startswith('[DOCUMENTARY RULE EXTRACTION] ')]
    before_rows = {tuple([str(r[0]), *r[1:5]]): r[5] for r in before['rule_rows']}
    after_rows = {tuple([str(r[0]), *r[1:5]]): r[5] for r in after['rule_rows']}
    new_keys = set(after_rows) - set(before_rows)
    requests = result.get('rule_requests') or []
    requested = {_key(r) for r in requests}
    missing = {k for k in requested if k not in before_rows}
    extracted_pages = sorted({(str(line['page_id']), line['version']) for line in extraction_lines})
    first_attempts = [(str(line['page_id']), line['version']) for line in extraction_lines if line['attempt'] == 1]
    new_pages = sorted({k[:2] for k in new_keys})
    result = {**result, 'rules_extracted_pages': sorted({k[0] for k in new_keys})}
    checks, contrast, _ = e3.evaluate_e3a(result, out)  # todos los criterios de exactitud de E6
    (out / 'contraste.json').write_text(json.dumps(contrast, ensure_ascii=False, indent=1, default=str),
                                        encoding='utf-8')
    checks.pop('reglas_extraidas_automaticamente', None)  # sustituido por los criterios de caché parcial
    contract = contract_sha256()
    checks['reglas_solicitadas_por_la_comprobacion'] = bool(requests) and all(
        r.get('cached_before_call') is not None and 'exception' not in r for r in requests)
    checks['reglas_vigentes_para_cada_pagina_solicitada'] = bool(requested) and all(
        k[3] == contract and k[4] == EXTRACTION_MODEL and k in after_rows for k in requested)
    checks['reglas_existentes_sin_cambios'] = all(after_rows.get(k) == digest for k, digest in before_rows.items())
    checks['reutilizadas_desde_la_cache'] = all(r['cached_before_call'] for r in requests if _key(r) in before_rows)
    extraction_records = [r for r in guard.records if r.get('format') == 'RuleExtraction']
    checks['extraidas_solo_las_paginas_que_faltaban'] = (
        extracted_pages == sorted({k[:2] for k in missing}) == new_pages and new_keys == missing
        and bool(extraction_records) == bool(missing)
        and all(r.get('model') == EXTRACTION_MODEL for r in extraction_records))
    checks['cada_pagina_extraida_una_vez'] = sorted(first_attempts) == sorted({k[:2] for k in missing})
    checks['comprobacion_por_regla_con_reglas_guardadas'] = 'DocumentaryRuleReview' in formats
    if turn['kind'] == 'e6_cache':
        checks['reutilizacion_completa_sin_extraccion'] = (
            bool(requests) and not missing and all(r['cached_before_call'] for r in requests)
            and 'RuleExtraction' not in formats and not extraction_lines and before['rule_rows'] == after['rule_rows'])
    (out / 'cache_reglas.json').write_text(json.dumps({
        'solicitadas': [list(k[:2]) for k in sorted(requested)], 'faltaban': [list(k[:2]) for k in sorted(missing)],
        'extraidas_log': [list(p) for p in extracted_pages], 'filas_nuevas': [list(p) for p in new_pages],
        'llamadas_rule_extraction': len(extraction_records)}, ensure_ascii=False, indent=1), encoding='utf-8')
    return checks


vi.db_state = db_state
vi.rules_precheck = rules_precheck
vi.evaluate = evaluate

if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'congelar' and sys.argv[2] == '--autorizado':
        congelar(sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        vi.ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: continuar_v1v2.py congelar --autorizado <dir> | ejecutar --autorizado <dir_salida> '
                         '<dir_congelado>. Sin autorización no se lee ni se llama a nada.')
