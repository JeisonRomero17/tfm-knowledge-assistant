"""Apoyo de pruebas: citas SQL de revisores simulados como referencias.

No es una suite. Los revisores LLM citan referencias {candidate_id,
line_from, line_to, code} a las líneas numeradas del candidato que reciben,
con la expresión ejecutable en la que se apoyan. Los fixtures anteriores
expresaban la cita como texto; aquí se traduce a la referencia que daría el
revisor simulado sobre ese candidato, sin decidir su validez:
- la referencia siempre es del candidato recibido y `code` es la cita;
- las líneas son el menor tramo en el que el backend (resolve_sql_refs, la
  misma función de producción) acepta esa expresión como código;
- si no hay ninguno (cita inventada, alterada o que solo aparece dentro de un
  literal o un comentario), las líneas señalan dónde aparece el texto, o todo
  el candidato, y el backend la rechaza por su motivo real.
Así una cita inválida nunca se convierte en una referencia válida.
"""
import json

from backend.app.services.sql_semantic_validator_service import SQLLineRef, resolve_sql_refs, sql_candidate

FOREIGN_CANDIDATE = 'sql-otro-candidato'


def _ref(candidate_id, start, end, code):
    return {'candidate_id': candidate_id, 'line_from': start, 'line_to': end, 'code': code}


def sql_refs(sql, *fragments):
    candidate_id = sql_candidate(sql)['sql_candidate_id']
    lines = sql.split('\n')
    refs = []
    for fragment in fragments:
        span = next(((start + 1, start + length)
                     for length in range(1, len(lines) + 1)
                     for start in range(len(lines) - length + 1)
                     # Modo estricto: el fixture debe citar las líneas reales (sin normalización).
                     if resolve_sql_refs([SQLLineRef(**_ref(candidate_id, start + 1, start + length, fragment))],
                                         sql, normalize=False)[1] is None), None)
        if span is None:
            # Sin respaldo como código: se cita donde aparece el texto (p. ej.
            # dentro de un literal o comentario) o todo el candidato.
            where = next((number for number, line in enumerate(lines, start=1)
                          if fragment and fragment in line), None)
            span = (where, where) if where else (1, len(lines))
        refs.append(_ref(candidate_id, span[0], span[1], fragment))
    return refs


def request_sql(kwargs):
    """SQL candidato que recibió el revisor en la llamada simulada."""
    return json.loads(kwargs['input'][-1]['content'])['sql']


def request_refs(kwargs, *fragments):
    return sql_refs(request_sql(kwargs), *fragments)


def with_sql_refs(data, sql):
    """Convierte un fixture con citas de texto en el formato de referencias."""
    if isinstance(data, list):
        return [with_sql_refs(item, sql) for item in data]
    if not isinstance(data, dict):
        return data
    converted = {}
    for key, value in data.items():
        if key == 'sql_fragments':
            converted['sql_lines'] = sql_refs(sql, *value)
        elif key == 'identity_sql_fragments':
            converted['identity_sql_lines'] = sql_refs(sql, *value)
        else:
            converted[key] = with_sql_refs(value, sql)
    return converted


# ---------------------------------------------------------------------------
# Citas documentales (revisión 13, P2): los revisores citan
# {fragment_id, fragment_hash, sentence_from, sentence_to} sobre los
# fragmentos numerados que reciben. Los fixtures anteriores expresaban la
# cita como texto; aquí se traduce, sin decidir su validez:
# - una cita contenida (sin cambios salvo espacios) en un tramo de unidades de
#   un fragmento recibido se traduce al menor tramo que la contiene;
# - una cita sin respaldo (paráfrasis, texto inventado) se traduce a una
#   referencia a un fragmento no recibido, que el backend rechaza.
# Así una cita inválida nunca se convierte en una referencia válida.
# ---------------------------------------------------------------------------
from backend.app.services.documentary_reference_service import documentary_fragments

FOREIGN_FRAGMENT_HASH = 'doc-fragmento-no-recibido'


def document_fragments(scope=None, dependency_context=None):
    """Los mismos fragmentos que construye el backend para la revisión."""
    return documentary_fragments((scope or {}).get('documentation_evidence', []), dependency_context)


def request_fragments(kwargs):
    """Fragmentos que recibió el revisor en la llamada simulada (formato numerado)."""
    payload = json.loads(kwargs['input'][-1]['content'])
    if 'document_fragments' in payload:
        rendered = payload['document_fragments']
    else:  # revisión 18: la revisión de la operación ya no recibe fragmentos; son los de la validación en curso
        from backend.app.services.documentary_reference_service import render_fragments
        rendered = render_fragments(_M18['fragments'])
    return [{'fragment_id': item['fragment_id'], 'fragment_hash': item['fragment_hash'],
             'sentences': [text for _, text in item['sentences']]} for item in rendered]


def _normalized(text):
    return ' '.join(text.split())


def _sentences(fragment):
    if 'sentences' in fragment:
        return fragment['sentences']
    return [fragment['text'][start:end] for start, end in fragment['units']]


def document_ref(fragments, quote):
    target = _normalized(quote)
    best = None
    for fragment in fragments:
        sentences = _sentences(fragment)
        for length in range(1, len(sentences) + 1):
            if best and best[0] <= length:
                break
            for start in range(len(sentences) - length + 1):
                if target and target in _normalized(' '.join(sentences[start:start + length])):
                    best = (length, fragment, start)
                    break
    if best is None:
        return {'fragment_id': fragments[0]['fragment_id'] if fragments else 'fragmento-no-recibido',
                'fragment_hash': FOREIGN_FRAGMENT_HASH, 'sentence_from': 1, 'sentence_to': 1}
    length, fragment, start = best
    return {'fragment_id': fragment['fragment_id'], 'fragment_hash': fragment['fragment_hash'],
            'sentence_from': start + 1, 'sentence_to': start + length}


def whole_fragment_ref(fragment):
    return {'fragment_id': fragment['fragment_id'], 'fragment_hash': fragment['fragment_hash'],
            'sentence_from': 1, 'sentence_to': len(_sentences(fragment))}


def payload_fragments(kwargs):
    """Fragmentos del payload que recibió el revisor, construidos como en producción."""
    payload = json.loads(kwargs['input'][-1]['content'])
    if 'documentation_evidence' not in payload and 'document_fragments' not in payload and _M18['fragments']:
        # Revisión 18: la revisión de la operación ya no recibe la documentación; son los de la validación en curso.
        return list(_M18['fragments'])
    return documentary_fragments(payload.get('documentation_evidence') or [], payload.get('dependency_context'))


def with_unit_classification(data, kwargs):
    """Migración (revisión 16) de una revisión documental del contrato anterior
    (conditions + non_condition_refs) a la clasificación obligatoria por unidad.

    Regla M16, POSICIONAL y conservadora:
    - unidad dentro de una condición desglosada -> 'condition';
    - unidad dentro de non_condition_refs -> 'non_condition';
    - unidad OMITIDA -> 'condition' sin desglose, que el backend rechaza como
      clasificación incoherente (igual que bloqueaba la cobertura incompleta).
    Nunca convierte una unidad omitida en 'non_condition'. Si la revisión ya
    trae unit_classification, no la toca."""
    from backend.app.services.documentary_reference_service import DocumentRef
    if not isinstance(data, dict) or not kwargs.get('input'):
        return data
    fragments = payload_fragments(kwargs)
    if not fragments:
        return data
    migrated = dict(data)
    checks = []
    for check in data.get('documentary_applicability_checks', []):
        check = dict(check)
        if 'unit_classification' not in check:
            def refs(items):
                found = []
                for item in items:
                    try:
                        found.append(DocumentRef.model_validate(item))
                    except Exception:  # noqa: BLE001 - una referencia mal formada no cubre nada
                        pass
                return found
            in_condition = _covered_spans(refs(c.get('document_ref') for c in check.get('conditions', [])), fragments)
            in_other = _covered_spans(refs(check.get('non_condition_refs', [])), fragments)
            check['unit_classification'] = {
                f'fragment_{position}': {
                    f'u{number}': ('non_condition' if not _inside(fragment, start, end, in_condition[fragment['fragment_hash']])
                                   and _inside(fragment, start, end, in_other[fragment['fragment_hash']])
                                   else 'condition')
                    for number, (start, end) in enumerate(fragment['units'], start=1)}
                for position, fragment in enumerate(fragments, start=1)}
            check['non_condition_refs'] = []
        checks.append(check)
    if 'documentary_applicability_checks' in data:
        migrated['documentary_applicability_checks'] = checks
    return migrated


_RANK = {'not_implemented': 0, 'undetermined': 1, 'implemented': 2, 'not_applicable': 3}


def to_rule_checks(data, kwargs):
    """Migración M17 (revisión 17) de una revisión documental del contrato
    anterior (conditions, non_condition_refs, unit_classification,
    formula_checks, valid) a documentary_rule_checks (units + evidence).

    CONSERVA LOS ERRORES de la salida original; nunca convierte un rechazo en
    aceptación. Posicional y explícita:
    - unidad dentro de condiciones: el estado más restrictivo de ellas
      (not_implemented > undetermined > implemented > not_applicable); las
      implementadas citan la evidencia (sql_lines) de su condición;
    - unidad citada por un aspecto rechazado (formula_checks rejected):
      not_implemented con el motivo del aspecto, salvo que ya lo fuera; un
      aspecto rechazado sin document_refs pasa a issue;
    - unidad citada por un aspecto verificado con evidencia SQL no
      verificable, o que el revisor clasificó como no condición:
      undetermined;
    - unidad 'condition' sin desglose u OMITIDA: undetermined (bloquea, como
      bloqueaba); nunca non_condition;
    - unidad en non_condition_refs o clasificada non_condition: non_condition;
    - valid=false: issue «Aplicabilidad documental rechazada…», que bloquea.
    mode/applicability_columns/selection_criterion_keys se conservan; el
    formato real los ignora cuando la aplicabilidad la fija la revisión de
    predicados."""
    from backend.app.services.documentary_reference_service import DocumentRef
    if not isinstance(data, dict) or 'documentary_applicability_checks' not in data or not kwargs.get('input'):
        return data
    fragments = payload_fragments(kwargs)
    payload = json.loads(kwargs['input'][-1]['content'])
    sql = payload.get('sql') or ''

    def ref_of(item):
        try:
            return DocumentRef.model_validate(item)
        except Exception:  # noqa: BLE001 - una referencia mal formada no cubre nada
            return None

    cache = {}

    def inside(refs, fragment, span):
        valid = tuple(ref for ref in refs if ref is not None)
        if not valid:
            return False
        key = tuple(ref.model_dump_json() for ref in valid)
        if key not in cache:  # tramos cubiertos por esas referencias, calculados una sola vez
            cache[key] = _covered_spans(list(valid), fragments)
        return _inside(fragment, span[0], span[1], cache[key][fragment['fragment_hash']])

    migrated, issues = dict(data), list(data.get('issues', []))
    checks = []
    for check in data['documentary_applicability_checks']:
        evidence, condition_evidence = [], {}
        for index, condition in enumerate(check.get('conditions', [])):
            # Revisión 17 (opción 2): también las sql_lines que la salida original citaba
            # para una condición not_implemented (contenido suyo, no inventado).
            if condition.get('status') in ('implemented', 'not_implemented') and condition.get('sql_lines'):
                evidence_id = f'e{len(evidence) + 1}'
                evidence.append({'evidence_id': evidence_id, 'sql_lines': condition['sql_lines']})
                condition_evidence[index] = evidence_id
        index_values = check.get('unit_classification')
        non_condition_refs = [ref_of(item) for item in check.get('non_condition_refs', [])]
        units = {}
        for position, fragment in enumerate(fragments, start=1):
            values = (index_values or {}).get(f'fragment_{position}', {})
            decided = {}
            for number, span in enumerate(fragment['units'], start=1):
                covering = [(index, condition) for index, condition in enumerate(check.get('conditions', []))
                            if inside([ref_of(condition.get('document_ref'))], fragment, span)]
                if covering:
                    status = min((c.get('status', 'undetermined') for _, c in covering), key=lambda s: _RANK.get(s, 1))
                    chosen = [(i, c) for i, c in covering if c.get('status') == status]
                    decision = {'status': status,
                                'evidence_ids': [condition_evidence[i] for i, _ in chosen if i in condition_evidence],
                                'reason': chosen[0][1].get('reason', '') or 'motivo de la salida original'}
                    if status == 'implemented' and not decision['evidence_ids']:
                        decision = {'status': 'undetermined', 'evidence_ids': [],
                                    'reason': 'implementada sin sql_lines en la salida original'}
                elif values.get(f'u{number}') == 'non_condition' or (
                        index_values is None and inside(non_condition_refs, fragment, span)):
                    decision = {'status': 'non_condition', 'evidence_ids': [], 'reason': ''}
                elif values.get(f'u{number}') == 'condition':
                    decision = {'status': 'undetermined', 'evidence_ids': [],
                                'reason': 'clasificada como condición sin desglose en la salida original'}
                else:
                    decision = {'status': 'undetermined', 'evidence_ids': [],
                                'reason': 'omitida en la salida original'}
                decided[f'u{number}'] = decision
            units[f'fragment_{position}'] = decided
        for formula in check.get('formula_checks', []):
            refs = [ref_of(item) for item in formula.get('document_refs', [])]
            if formula.get('assessment') == 'rejected':
                if not any(ref is not None for ref in refs):
                    issues.append({'aspect': 'other', 'entity': None, 'ordering_claim': None, 'request_quote': None,
                                   'reason': f"Comportamiento documental rechazado ({formula.get('aspect')}): "
                                             f"{formula.get('reason', '')}"})
                    continue
                new_status, reason = 'not_implemented', formula.get('reason', '') or 'aspecto rechazado'
                rejected_ids = []
                if formula.get('sql_lines'):  # el código que la salida original citaba al rechazar
                    rejected_ids = [f'e{len(evidence) + 1}']
                    evidence.append({'evidence_id': rejected_ids[0], 'sql_lines': formula['sql_lines']})
            else:
                lines = formula.get('sql_lines') or []
                unresolved = not lines or (sql and resolve_sql_refs([SQLLineRef(**item) for item in lines], sql)[1])
                new_status, reason = 'undetermined', 'aspecto verificado con evidencia SQL no verificable'
                if not unresolved:
                    new_status, reason = 'undetermined', 'aspecto verificado apoyado en una unidad no condición'
            for position, fragment in enumerate(fragments, start=1):
                for number, span in enumerate(fragment['units'], start=1):
                    if not inside(refs, fragment, span):
                        continue
                    decision = units[f'fragment_{position}'][f'u{number}']
                    if formula.get('assessment') == 'rejected':
                        if decision['status'] != 'not_implemented':
                            units[f'fragment_{position}'][f'u{number}'] = {
                                'status': 'not_implemented', 'evidence_ids': list(rejected_ids), 'reason': reason}
                        elif reason not in decision['reason']:
                            # Varios aspectos rechazados sobre la misma unidad: se conservan todos los motivos.
                            decision['reason'] = f"{decision['reason']}; {reason}"
                            decision['evidence_ids'] += [eid for eid in rejected_ids
                                                         if eid not in decision['evidence_ids']]
                    elif unresolved or decision['status'] == 'non_condition':
                        if decision['status'] not in ('not_implemented', 'undetermined'):
                            units[f'fragment_{position}'][f'u{number}'] = {
                                'status': new_status, 'evidence_ids': [], 'reason': reason}
        if check.get('valid') is False:
            issues.append({'aspect': 'other', 'entity': None, 'ordering_claim': None, 'request_quote': None,
                           'reason': f"Aplicabilidad documental rechazada: {check.get('reason', '')}"})
        new_check = {'key': check['key'], 'evidence': evidence, 'units': units,
                     'summary': check.get('reason', '')}
        for name in ('mode', 'applicability_columns', 'selection_criterion_keys'):
            if name in check:
                new_check[name] = check[name]
        checks.append(new_check)
    del migrated['documentary_applicability_checks']
    migrated['documentary_rule_checks'] = checks
    migrated['issues'] = issues
    return migrated


def criteria_for_contract(data, kwargs):
    """Migración M17 de una revisión de criterios del contrato anterior: la
    comprobación de un criterio documental se retira si lo daba por cubierto
    (ahora lo acredita la revisión documental); si lo rechazaba, se CONSERVA y
    sigue bloqueando (el backend la rechaza como criterio desconocido)."""
    if not isinstance(data, dict) or not kwargs.get('input'):
        return data
    developer = next((item['content'] for item in kwargs['input'] if item.get('role') == 'developer'), '')
    marker = '"documentary_criteria_reviewed_elsewhere": '
    if marker not in developer:
        return data
    documentary = set(json.loads(developer.split(marker, 1)[1].split(']', 1)[0] + ']'))
    return {**data, 'checks': [check for check in data.get('checks', [])
                               if not (check.get('key') in documentary and check.get('covered'))]}


def _covered_spans(refs, fragments):
    """{fragment_hash: [(inicio, fin)]} de las unidades citadas por referencias válidas, más los mismos
    caracteres en los fragmentos solapados. Retirado de producción en la revisión 18; solo lo usa M17."""
    from backend.app.services.documentary_reference_service import fragment_overlap, resolve_document_ref
    spans = {fragment['fragment_hash']: [] for fragment in fragments}
    for ref in refs:
        if resolve_document_ref(ref, fragments)[1]:
            continue
        fragment = next(item for item in fragments if item['fragment_hash'] == ref.fragment_hash)
        spans[fragment['fragment_hash']].extend(fragment['units'][ref.sentence_from - 1:ref.sentence_to])
    direct = {key: list(value) for key, value in spans.items()}
    for first in fragments:
        for second in fragments:
            size = fragment_overlap(first, second)
            if not size:
                continue
            offset = len(first['text']) - size
            for start, end in direct[first['fragment_hash']]:
                start, end = max(start, offset), min(end, len(first['text']))
                if start < end:
                    spans[second['fragment_hash']].append((start - offset, end - offset))
            for start, end in direct[second['fragment_hash']]:
                end = min(end, size)
                if start < end:
                    spans[first['fragment_hash']].append((start + offset, end + offset))
    return spans


def _inside(fragment, start, end, spans):
    text = fragment['text'][start:end]
    return all(character.isspace() or any(a <= start + i < b for a, b in spans) for i, character in enumerate(text))


# ---------------------------------------------------------------------------------------------------------------
# Migración M18 (revisión 18): la revisión documental unidad a unidad se sustituye por la comprobación por regla
# de reglas extraídas de la estructura de la página. Los fixtures anteriores no tienen estructura ni extracción:
# - fragment_structures: pseudoestructura determinista por página a partir de los fragmentos recibidos (un párrafo
#   por unidad de texto distinta, así las copias de un solape son una sola unidad), registrada para la prueba;
# - TestRuleStore: reglas deterministas de esa pseudoestructura (una regla por unidad, sin LLM y sin caché entre
#   pruebas): no prueba la extracción, que tiene sus propias pruebas;
# - to_rule_review: convierte la revisión documental del contrato anterior (o M17) en decisiones por regla
#   CONSERVANDO SUS ERRORES: estado más restrictivo entre las copias (not_implemented > undetermined > implemented >
#   not_applicable); la evidencia SQL citada se conserva; non_condition pasa a not_applicable con motivo; una
#   unidad omitida pasa a undetermined, nunca a no aplicable.
_M18 = {'fragments': [], 'structures': {}}


def fragment_structures(fragments, store=None):
    """Sustituto de prueba de documentary_rule_service.structures_for_fragments."""
    import hashlib
    _M18['fragments'] = list(fragments)
    _M18['structures'] = {}
    _M18['operation_reply'] = None  # nueva validación: la respuesta de la operación se registra después
    pages = {}
    for position, fragment in enumerate(fragments, start=1):
        page = str(fragment.get('page_id') or 'pagina-de-prueba')
        pages.setdefault(page, []).append((position, fragment))
    from backend.app.services.documentary_reference_service import overlapping_units
    position_of = {id(fragment): position for position, fragment in enumerate(fragments, start=1)}
    copy_of = {}  # (posición, unidad) -> (posición, unidad) original: solo copias por solape (posicionales)
    for first, unit_a, second, unit_b in overlapping_units(fragments):
        a, b = (position_of[id(first)], unit_a), (position_of[id(second)], unit_b)
        if a < b:
            copy_of.setdefault(b, a)
    structures = []
    for page, members in pages.items():
        blocks, origin, ids = [], {}, {}
        for position, fragment in members:
            for number, (start, end) in enumerate(fragment['units'], start=1):
                place = (position, number)
                source = copy_of.get(place)
                if source in ids:
                    unit_id = ids[source]
                else:
                    text = _normalized(fragment['text'][start:end])
                    block_id = f'b{len(blocks) + 1}'
                    unit_id = f'{block_id}.u1'
                    blocks.append({'id': block_id, 'kind': 'paragraph', 'text': text, 'context': [],
                                   'units': [{'id': unit_id, 'text': text}]})
                ids[place] = unit_id
                origin.setdefault(unit_id, []).append(place)
        digest = hashlib.sha256('\n'.join(block['text'] for block in blocks).encode('utf-8')).hexdigest()
        versions = {fragment.get('version') for _, fragment in members}
        structure = {'page_id': page, 'version': next(iter(versions)) if len(versions) == 1 else None,
                     'title': None, 'storage_sha256': digest, 'blocks': blocks}
        _M18['structures'][(page, digest)] = {'structure': structure, 'origin': origin}
        structures.append(structure)
    return structures


class TestRuleStore:
    """Almacén de prueba: reglas deterministas (una por unidad) de la pseudoestructura, sin caché."""

    def get(self, key):
        from backend.app.services.documentary_rule_service import RuleExtraction, assemble
        entry = _M18['structures'].get((key['page_id'], key['storage_sha256']))
        if entry is None:
            return None
        rules = [{'rule_id': f'r{n}', 'kind': 'obligation', 'units': [unit['id'] for unit in block['units']],
                  'exception_of': [], 'assertion': None, 'about': [], 'refers_to': [], 'unresolved_references': [],
                  'applies_when': [], 'ambiguous': False, 'ambiguity_reason': ''}
                 for n, block in enumerate(entry['structure']['blocks'], start=1)]
        return assemble(RuleExtraction.model_validate({'rules': rules}), entry['structure'], key)

    def save(self, key, rules):
        pass

    def structures(self, page_id):
        return []


def check_rules_from_operation_reply(client, rule_sets, sql, schema, facts, current_question, criteria, keys,
                                     criterion_checks=()):
    """Sustituto de prueba de documentary_rule_check_service.check_rules: en las suites anteriores, la
    comprobación por regla se responde con la MISMA respuesta simulada de la revisión de la operación que antes
    llevaba la parte documental, migrada con M18. Así se conservan el número de llamadas y los fixtures; la
    llamada real de comprobación (formato, instrucciones, modelo) se prueba en verificar_reglas_automaticas."""
    from backend.app.services import documentary_rule_check_service as check_service
    items, assertions, request = check_service.build_check_request(rule_sets, sql, schema, facts, current_question,
                                                                   criteria)
    if not items and not assertions:
        return [], [f"Ningún texto documental acreditado como implementado para {', '.join(sorted(keys))}: la "
                    "documentación no contiene reglas comprobables."], []
    data = to_rule_review(_M18.get('operation_reply') or {}, {'input': request['input']})
    review = request['text_format'].model_validate(data).model_dump(mode='json')
    user_fragments = [fragment for check in criterion_checks or [] if check.get('covered')
                      for fragment in (check.get('sql_fragments') or [])]
    sql_errors, review_errors = check_service.decide(review, items, assertions, sql, keys, user_fragments)
    print("[SQL DOCUMENTARY RULE CHECK]", json.dumps({
        "keys": sorted(keys), "pages": [rs["key"]["page_id"] for rs in rule_sets], "rules": len(items),
        "exhaustive_assertions": len(assertions), "sql_errors": len(sql_errors), "review_errors": len(review_errors),
        "limitations": [], "source": "M18"}, ensure_ascii=False))
    return sql_errors, review_errors, []


def install_m18():
    """Instala M18 para las suites que usan este apoyo (estado de prueba, no de producción)."""
    import backend.app.services.documentary_rule_service as rule_service
    import backend.app.services.sql_semantic_validator_service as validator
    rule_service.STORE = TestRuleStore()
    validator.structures_for_fragments = fragment_structures
    validator.check_rules = check_rules_from_operation_reply
    if not getattr(validator.SQLOperationReview, '_m18_installed', False):
        original = validator.SQLOperationReview.model_validate.__func__

        def model_validate(cls, obj, *args, **kwargs):
            # La respuesta simulada completa (con su parte documental del contrato anterior) para M18.
            data = obj.model_dump() if hasattr(obj, 'model_dump') else obj
            if cls.__name__ == 'SQLOperationReview' and isinstance(data, dict) and (
                    'documentary_rule_checks' in data or 'documentary_applicability_checks' in data):
                # Solo una respuesta con parte documental: un fixture que vuelve a validar el volcado (ya sin
                # ella) no la borra.
                _M18['operation_reply'] = data
            return original(cls, obj, *args, **kwargs)
        validator.SQLOperationReview.model_validate = classmethod(model_validate)
        validator.SQLOperationReview._m18_installed = True


def _candidate(sql):
    from backend.app.services.sql_semantic_validator_service import sql_candidate
    return sql_candidate(sql)


def _old_unit_decisions(data, sql):
    """{(posición del fragmento, unidad): [decisiones con sql_lines]} de la salida anterior (M17 o anterior)."""
    from backend.app.services.documentary_reference_service import render_fragments
    fragments = _M18['fragments']
    evidence_items = [{'chunk_id': f['fragment_id'], 'text': f['text'], 'version': f.get('version'),
                       'page_id': f.get('page_id')} for f in fragments]
    synthetic = {'input': [{'role': 'user', 'content': json.dumps({
        'sql': sql, **_candidate(sql), 'documentation_evidence': evidence_items, 'dependency_context': None,
        'document_fragments': render_fragments(fragments)}, ensure_ascii=False)}]}
    converted = to_rule_checks(data, synthetic) if isinstance(data, dict) else {}
    found = {}
    for check in (converted or {}).get('documentary_rule_checks', []) or []:
        evidence = {item.get('evidence_id'): item.get('sql_lines') or [] for item in check.get('evidence', []) or []}
        for fragment_key, decisions in (check.get('units') or {}).items():
            position = int(str(fragment_key).split('_')[-1])
            for unit_key, decision in (decisions or {}).items():
                number = int(str(unit_key).lstrip('u'))
                lines = [line for eid in decision.get('evidence_ids') or [] for line in evidence.get(eid, [])]
                found.setdefault((position, number), []).append({**decision, 'sql_lines': lines})
    return found


_M18_RANK = {'not_implemented': 0, 'undetermined': 1, 'implemented': 2, 'not_applicable': 3, 'non_condition': 4}


def to_rule_review(data, kwargs):
    """Migración M18 de una revisión documental anterior a la comprobación por regla (ver arriba)."""
    if not isinstance(data, dict) or 'rules' in data:
        return data
    payload = json.loads(kwargs['input'][-1]['content'])
    old = _old_unit_decisions(data, payload.get('sql') or '')
    rules = {}
    for rule in payload.get('rules', []):
        page = str(rule['provenance']['page_id'])
        entry = next((e for e in _M18['structures'].values() if e['structure']['page_id'] == page), None)
        blocks = entry['structure']['blocks'] if entry else []
        unit_id = (rule['provenance'].get('units') or [None])[0] or next((block['units'][0]['id'] for block in blocks
                                                 if block['text'] == rule['text']), None)
        decisions = [d for place in (entry['origin'].get(unit_id, []) if entry else []) for d in old.get(place, [])]
        if not decisions:
            rules[rule['id']] = {'status': 'undetermined', 'sql_lines': [], 'reason': 'omitida en la salida original'}
            continue
        worst = min(decisions, key=lambda d: _M18_RANK.get(d.get('status'), 1))
        status = worst.get('status')
        if status == 'non_condition':
            rules[rule['id']] = {'status': 'not_applicable', 'sql_lines': [],
                                 'reason': worst.get('reason') or 'clasificada como no condición en la salida original'}
        else:
            lines = [line for d in decisions if d.get('status') == status for line in d.get('sql_lines', [])]
            rules[rule['id']] = {'status': status, 'sql_lines': lines, 'reason': worst.get('reason') or ''}
    assertions = {item['id']: {'status': 'none', 'sql_lines': [], 'situation': '', 'reason': 'sin afirmación en M18'}
                  for item in payload.get('exhaustive_assertions', [])}
    return {'rules': rules, 'exhaustive_assertions': assertions, 'summary': 'migrado (M18)'}


class validating:
    """Valida con el formato real de producción tras las migraciones M17 y M18."""

    def __init__(self, fmt, kwargs):
        self.fmt, self.kwargs = fmt, kwargs

    def model_validate(self, data):
        name = getattr(self.fmt, '__name__', '')
        if name == 'SQLCriteriaReview':
            return self.fmt.model_validate(criteria_for_contract(data, self.kwargs))
        if name == 'DocumentaryRuleReview':
            return self.fmt.model_validate(to_rule_review(data, self.kwargs))
        if 'documentary_rule_checks' not in getattr(self.fmt, 'model_fields', {}):
            # Revisión 18: la operación ya no tiene parte documental. M17 se sigue aplicando para conservar los
            # issues que añade (p. ej. «Aplicabilidad documental rechazada»); la parte documental la lee M18.
            return self.fmt.model_validate(to_rule_checks(data, self.kwargs))
        return self.fmt.model_validate(to_rule_checks(data, self.kwargs))


install_m18()


def with_document_refs(data, fragments, non_condition_quotes=()):
    """Convierte document_quotes en document_refs. Una revisión documental del
    contrato anterior (sin `conditions`) se traduce a su equivalente: cada
    aspecto verified con sus citas es una condición implemented con sus
    sql_lines; los aspectos rejected o not_applicable no aportan condiciones.

    NO clasifica automáticamente el resto de unidades como no condición: así
    una condición omitida sigue impidiendo acreditar la cobertura. Si un
    fixture necesita clasificar otras unidades, las enumera explícitamente en
    `non_condition_quotes` (texto que se traduce a referencias como cualquier
    cita). Las pruebas de P1 construyen sus condiciones directamente."""
    if isinstance(data, list):
        return [with_document_refs(item, fragments) for item in data]
    if not isinstance(data, dict):
        return data
    converted = {}
    for key, value in data.items():
        if key == 'document_quotes':
            converted['document_refs'] = [document_ref(fragments, quote) for quote in value]
        elif key == 'document_quote':  # condición explícita de un fixture
            converted['document_ref'] = document_ref(fragments, value)
        elif key == 'non_condition_quotes':  # clasificación explícita de un fixture
            converted['non_condition_refs'] = [document_ref(fragments, quote) for quote in value]
        else:
            converted[key] = with_document_refs(value, fragments, non_condition_quotes)
    if 'formula_checks' in converted and 'conditions' not in converted:
        converted['conditions'] = [
            {'document_ref': ref, 'aspect': check['aspect'], 'status': 'implemented',
             'sql_lines': check.get('sql_lines', []), 'reason': check.get('reason', '')}
            for check in converted['formula_checks'] if check.get('assessment') == 'verified'
            for ref in check.get('document_refs', [])]
        converted['non_condition_refs'] = [document_ref(fragments, quote) for quote in non_condition_quotes]
    return converted
