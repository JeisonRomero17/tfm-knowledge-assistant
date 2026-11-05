"""Lista experimental de reglas del SLA (página 524330, versión 6) para el brazo B. Sin red ni LLM.

La lista es un INSUMO EXPERIMENTAL para revisar y aprobar. No es una extracción automática validada ni
se incorpora a producción. Solo se escriben aquí los tramos de unidades (fragmento y números de unidad):
el texto de cada cita y de su contexto, su referencia {fragment_id, fragment_hash, sentence_from,
sentence_to} y las copias solapadas se obtienen con las funciones de producción
(documentary_reference_service), sin reescribir ni interpretar el texto.

- Cada regla es una frase o un grupo contiguo de unidades que depende de su primera unidad (p. ej. una
  fila de la tabla o una frase y su continuación). No se clasifica qué es normativo: toda frase de la
  página v6 que no es un encabezado es una regla; los encabezados y frases introductorias quedan como
  contexto de las reglas que dependen de ellos.
- Las copias de texto solapado entre fragmentos se agrupan en la regla (exactas o cortadas por el
  troceado); se conservan todas sus referencias.
- Los fragmentos de otras páginas recibidos con la consulta se listan aparte como excluidos.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
PILOT = HERE.parents[1] / 'revision_16' / 'piloto' / 'piloto.py'
RULES_JSON = HERE / 'reglas_sla_v6.json'
RULES_MD = HERE / 'REGLAS_SLA_V6.md'
PAGE, VERSION = '524330', 6
F1, F2, F3 = 'confluence_524330_0000', 'confluence_524330_0001', 'confluence_524330_0002'

# Estructura documental externa a los fragmentos: en el HTML original de la misma versión, la lista de
# fechas inconsistentes tiene tres elementos y «el tiempo transcurrido calculado es negativo:» encabeza solo
# el primero (R25 y R26). La ingesta actual la pierde (texto plano); este experimento la usa.
STRUCTURE_SOURCE = 'docs/revisiones/ETIQUETAS_SALIDA/revision_12/publicacion_sla/pagina_524330_v6_storage.html'

# (id, fragmento, (primera, última) unidad citada, [(primera, última) unidades de contexto])
SPEC = [
    ('R01', F1, (2, 2), [(1, 1)]),
    ('R02', F1, (3, 3), [(1, 1)]),
    ('R03', F1, (4, 7), [(1, 1)]),
    ('R04', F1, (8, 11), [(1, 1)]),
    ('R05', F1, (12, 15), [(1, 1)]),
    ('R06', F1, (16, 19), [(1, 1)]),
    ('R07', F1, (20, 20), [(1, 1)]),
    ('R08', F2, (1, 1), []),
    ('R09', F2, (2, 2), []),
    ('R10', F2, (3, 3), []),
    ('R11', F2, (4, 4), []),
    ('R12', F2, (5, 5), [(4, 4)]),
    ('R13', F2, (6, 7), []),
    ('R14', F2, (8, 8), []),
    ('R15', F2, (9, 9), []),
    ('R16', F2, (10, 10), []),
    ('R17', F2, (12, 13), [(11, 11)]),
    ('R18', F2, (15, 15), [(14, 14)]),
    ('R19', F2, (16, 16), [(14, 14)]),
    ('R20', F2, (18, 18), [(17, 17)]),
    ('R21', F2, (19, 19), [(17, 17)]),
    ('R22', F2, (20, 20), [(17, 17)]),
    ('R23', F2, (22, 22), [(21, 21)]),
    ('R24', F2, (23, 23), [(21, 22)]),
    ('R25', F2, (27, 27), [(24, 26)]),
    ('R26', F2, (28, 28), [(24, 26)]),
    ('R27', F2, (29, 29), [(24, 25)]),
    ('R28', F2, (30, 30), [(24, 25)]),
    ('R29', F2, (31, 31), [(24, 24)]),
    ('R30', F3, (7, 7), [(6, 6)]),
    ('R31', F3, (9, 10), [(8, 8)]),
    ('R32', F3, (12, 12), [(11, 11)]),
    ('R33', F3, (13, 13), [(11, 12)]),
    ('R34', F3, (15, 15), [(14, 14)]),
    ('R35', F3, (16, 16), [(14, 15)]),
    ('R36', F3, (18, 19), [(17, 17)]),
]
# Observaciones de lectura que la lista NO resuelve (decisión de quien la revisa).
NOTES = [
    'R25-R28: el contexto sigue la estructura del HTML original de la misma página v6 (' + STRUCTURE_SOURCE + '): '
    'la lista tiene tres elementos y «el tiempo transcurrido calculado es negativo:» encabeza solo el primero, '
    'que contiene R25 y R26 (contexto: unidades 24-26); R27 y R28 son elementos propios (contexto: unidades '
    '24-25). Los fragmentos que recibe el sistema son texto plano sin esa estructura: este experimento usa '
    'estructura documental que la ingesta actual pierde, y sus resultados no demuestran que el sistema pueda '
    'recuperarla automáticamente.',
    'R30: el fragmento 2 termina con «No sustituye a» (unidad cortada por el troceado); la frase completa '
    'está en el fragmento 3, unidad 7. La cita usa la frase completa y conserva la copia cortada.',
    'R13: la frase «No detiene ni reinicia…» depende de su sujeto en la frase anterior; ambas forman una '
    'regla.',
    'R03-R06: cada fila de la tabla es una regla con sus cuatro unidades («Prioridad:», valor, «SLA '
    'objetivo:», valor).',
    'No se clasifica qué frases son normativas: frases descriptivas como R01 o R16 son reglas y la '
    'comprobación puede declararlas not_applicable con motivo.',
]


def recorded_fragments():
    from backend.app.services.documentary_reference_service import documentary_fragments
    spec = importlib.util.spec_from_file_location('piloto', PILOT)
    piloto = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(piloto)
    _, _, context = piloto._replay_module().recorded()
    return documentary_fragments([], context)


def unit_copies(fragments):
    """{(fragment_id, unidad): [{fragment_id, unit, kind}]} para el texto solapado entre fragmentos.

    `exact`: los mismos caracteres de la página y la unidad completa en ambos fragmentos
    (overlapping_units de producción). `cut`: la misma posición de la página, pero el troceado corta la
    unidad en uno de los dos fragmentos (fragment_overlap de producción)."""
    from backend.app.services.documentary_reference_service import fragment_overlap, overlapping_units
    exact = {(a['fragment_id'], ua, b['fragment_id'], ub) for a, ua, b, ub in overlapping_units(fragments)}
    copies = {}
    for first in fragments:
        for second in fragments:
            size = fragment_overlap(first, second)
            if not size:
                continue
            offset = len(first['text']) - size
            for ub, (start, end) in enumerate(second['units'], start=1):
                if start >= size:
                    continue
                page_start, page_end = start + offset, min(end, size) + offset
                for ua, (a_start, a_end) in enumerate(first['units'], start=1):
                    if a_start < page_end and page_start < a_end:
                        kind = 'exact' if (first['fragment_id'], ua, second['fragment_id'], ub) in exact else 'cut'
                        copies.setdefault((first['fragment_id'], ua), []).append(
                            {'fragment_id': second['fragment_id'], 'unit': ub, 'kind': kind})
                        copies.setdefault((second['fragment_id'], ub), []).append(
                            {'fragment_id': first['fragment_id'], 'unit': ua, 'kind': kind})
    return copies


def _ref(fragment, first, last, fragments):
    from backend.app.services.documentary_reference_service import DocumentRef, resolve_document_ref
    ref = {'fragment_id': fragment['fragment_id'], 'fragment_hash': fragment['fragment_hash'],
           'sentence_from': first, 'sentence_to': last}
    text, error = resolve_document_ref(DocumentRef(**ref), fragments)
    if error:
        raise ValueError(f'referencia no resoluble {ref}: {error}')
    return {'ref': ref, 'text': text}


def build(fragments=None):
    fragments = fragments or recorded_fragments()
    by_id = {fragment['fragment_id']: fragment for fragment in fragments}
    copies = unit_copies(fragments)
    rules = []
    for rule_id, fragment_id, (first, last), context in SPEC:
        fragment = by_id[fragment_id]
        cited = _ref(fragment, first, last, fragments)
        rule_copies = []
        for unit in range(first, last + 1):
            for copy in copies.get((fragment_id, unit), []):
                other = by_id[copy['fragment_id']]
                rule_copies.append({**_ref(other, copy['unit'], copy['unit'], fragments), 'kind': copy['kind'],
                                    'of_unit': unit})
        context_items = []
        for c_first, c_last in context:
            item = _ref(fragment, c_first, c_last, fragments)
            item['copies'] = [{**_ref(by_id[c['fragment_id']], c['unit'], c['unit'], fragments), 'kind': c['kind'],
                               'of_unit': unit}
                              for unit in range(c_first, c_last + 1) for c in copies.get((fragment_id, unit), [])]
            context_items.append(item)
        rules.append({'id': rule_id, 'cita': cited['text'], 'procedencia': cited['ref'], 'copias': rule_copies,
                      'contexto': context_items})
    others = [{'fragment_id': f['fragment_id'], 'page_id': f['page_id'], 'version': f['version'],
               'fragment_hash': f['fragment_hash'],
               'units': [f['text'][a:b] for a, b in f['units']]}
              for f in fragments if str(f['page_id']) != PAGE]
    data = {'estado': 'PENDIENTE DE APROBACIÓN: insumo experimental, no extracción automática validada; la '
                      'aprobación no autoriza su incorporación a producción ni valida E6',
            'alcance': 'solo las reglas de la página SLA 524330 v6; las frases de otras páginas quedan excluidas',
            'estructura_externa': {'fuente': STRUCTURE_SOURCE, 'reglas': ['R25', 'R26', 'R27', 'R28'],
                                   'nota': 'estructura que la ingesta actual pierde; no se recupera automáticamente'},
            'pagina': PAGE, 'version': VERSION,
            'fragmentos': [{k: f[k] for k in ('fragment_id', 'page_id', 'version', 'fragment_hash')}
                           for f in fragments if str(f['page_id']) == PAGE],
            'reglas': rules, 'observaciones': NOTES, 'otros_fragmentos_recibidos_no_incluidos': others}
    return data


def render_markdown(data):
    lines = ['# Reglas del SLA de Cobalto (página 524330, versión 6): lista experimental', '',
             f'**Estado:** {data["estado"]}.', '', f'**Alcance:** {data["alcance"]}.', '',
             f'**Estructura documental externa:** el contexto de {", ".join(data["estructura_externa"]["reglas"])} '
             f'sigue `{data["estructura_externa"]["fuente"]}`; {data["estructura_externa"]["nota"]}.', '',
             'Cada cita es el texto exacto de las unidades indicadas, obtenido con `resolve_document_ref` de '
             'producción. «Copias» son las mismas posiciones de la página en otro fragmento solapado.', '',
             '| Regla | Cita literal | Procedencia (fragmento: unidades) | Contexto literal | Copias solapadas |',
             '|---|---|---|---|---|']
    def cell(text):
        return text.replace('|', '\\|').replace('\n', ' ')
    for rule in data['reglas']:
        ref = rule['procedencia']
        context = ' / '.join(f'«{cell(c["text"])}» ({c["ref"]["fragment_id"][-4:]}: '
                             f'{c["ref"]["sentence_from"]}-{c["ref"]["sentence_to"]})' for c in rule['contexto']) or '—'
        copies = ', '.join(f'{c["ref"]["fragment_id"][-4:]}:{c["ref"]["sentence_from"]} ({c["kind"]})'
                           for c in rule['copias']) or '—'
        lines.append(f'| {rule["id"]} | «{cell(rule["cita"])}» | {ref["fragment_id"]}: {ref["sentence_from"]}-'
                     f'{ref["sentence_to"]} | {context} | {copies} |')
    lines += ['', '## Observaciones (no resueltas por la lista)', '']
    lines += [f'- {note}' for note in data['observaciones']]
    lines += ['', '## Fragmentos de otras páginas recibidos con la consulta (excluidos)', '',
              'Se reciben junto a la página v6, pero no forman parte de ella. Quedan excluidos: este brazo solo '
              'comprueba las reglas de la página SLA v6. Se listan para dejar constancia de lo excluido.', '']
    for other in data['otros_fragmentos_recibidos_no_incluidos']:
        lines.append(f'- **{other["fragment_id"]}** (página {other["page_id"]}, versión {other["version"]}): '
                     + ' · '.join(f'«{cell(u)}»' for u in other['units']))
    return '\n'.join(lines) + '\n'


def main():
    data = build()
    RULES_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    RULES_MD.write_text(render_markdown(data), encoding='utf-8')
    print(len(data['reglas']), 'reglas;', 'sha256',
          hashlib.sha256(RULES_JSON.read_bytes()).hexdigest())


if __name__ == '__main__':
    main()
