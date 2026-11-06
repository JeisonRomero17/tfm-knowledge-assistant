"""Prototipo de M2 (solo para evaluar la propuesta; NO es código de producción ni se importa desde backend/).

Contrato compacto de DocumentaryRuleReview:
    {sql_candidate_id, evidence: [{id, line_from, line_to, code}],
     rules: {R<n>: {status, evidence_ids, reason}}, exhaustive_assertions: {A<n>: {status, evidence_ids, situation, reason}}}

`expandir` lo convierte a la forma que ya recibe `documentary_rule_check_service.decide`, que no cambia: resolver referencias y
decidir sigue siendo el mismo código.
"""
from pydantic import BaseModel, Field, StrictInt, create_model
from typing import Literal


def clave(ref):
    return ref['line_from'], ref['line_to'], ref['code']


def compactar(review, candidate_id, variante='C'):
    """Respuesta grabada del contrato actual → contrato compacto.

    A = candidate_id una vez y sin summary. B = A + tabla de evidencias. C = B + reason vacío en `implemented`."""
    evidencia, ids = [], {}

    def citar(refs):
        out = []
        for ref in refs or []:
            key = clave(ref)
            if key not in ids:
                ids[key] = f'E{len(ids) + 1}'
                evidencia.append({'id': ids[key], 'line_from': ref['line_from'], 'line_to': ref['line_to'], 'code': ref['code']})
            out.append(ids[key])
        return out

    def reason(decision):
        return '' if variante == 'C' and decision.get('status') == 'implemented' else decision.get('reason', '')

    if variante == 'A':
        strip = lambda refs: [{k: r[k] for k in ('line_from', 'line_to', 'code')} for r in refs or []]
        return {'sql_candidate_id': candidate_id,
                'rules': {k: {'status': v['status'], 'sql_lines': strip(v.get('sql_lines')), 'reason': v.get('reason', '')}
                          for k, v in review['rules'].items()},
                'exhaustive_assertions': {k: {'status': v['status'], 'sql_lines': strip(v.get('sql_lines')),
                                              'situation': v.get('situation', ''), 'reason': v.get('reason', '')}
                                          for k, v in (review.get('exhaustive_assertions') or {}).items()}}
    rules = {k: {'status': v['status'], 'evidence_ids': citar(v.get('sql_lines')), 'reason': reason(v)}
             for k, v in review['rules'].items()}
    answers = {k: {'status': v['status'], 'evidence_ids': citar(v.get('sql_lines')), 'situation': v.get('situation', ''),
                   'reason': v.get('reason', '')} for k, v in (review.get('exhaustive_assertions') or {}).items()}
    return {'sql_candidate_id': candidate_id, 'evidence': evidencia, 'rules': rules, 'exhaustive_assertions': answers}


def expandir(compacta):
    """Contrato compacto → forma de `decide`. Devuelve (revisión, defectos).

    Un id inexistente o duplicado no se resuelve: la decisión queda sin sql_lines y `decide` la bloquea como hoy una referencia
    inválida. El candidate_id único se copia a cada referencia, así que `resolve_sql_refs` sigue rechazando otro candidato."""
    defectos, tabla, repetidos = [], {}, set()
    for item in compacta.get('evidence') or []:
        if item['id'] in tabla:
            repetidos.add(item['id'])
        tabla[item['id']] = item

    def referencias(owner, ids):
        malos = [i for i in ids or [] if i not in tabla or i in repetidos]
        if malos:
            defectos.append({'decision': owner, 'evidence_ids_invalidos': malos})
            return []
        return [{'candidate_id': compacta['sql_candidate_id'], 'line_from': tabla[i]['line_from'],
                 'line_to': tabla[i]['line_to'], 'code': tabla[i]['code']} for i in ids or []]

    rules = {k: {'status': v['status'], 'sql_lines': referencias(k, v.get('evidence_ids')), 'reason': v.get('reason', '')}
             for k, v in (compacta.get('rules') or {}).items()}
    answers = {k: {'status': v['status'], 'sql_lines': referencias(k, v.get('evidence_ids')),
                   'situation': v.get('situation', ''), 'reason': v.get('reason', '')}
               for k, v in (compacta.get('exhaustive_assertions') or {}).items()}
    usadas = {i for v in list((compacta.get('rules') or {}).values()) + list((compacta.get('exhaustive_assertions') or {}).values())
              for i in v.get('evidence_ids') or []}
    sin_uso = sorted(set(tabla) - usadas)
    return {'rules': rules, 'exhaustive_assertions': answers}, {'defectos': defectos, 'evidencias_sin_uso': sin_uso}


def formato_compacto(rule_ids, assertion_ids):
    """Esquema estricto propuesto: una propiedad obligatoria por regla y por afirmación, igual que hoy."""

    class EvidenceItem(BaseModel):
        """Fragmento del candidato; se cita por su id desde cualquier decisión."""
        id: str = Field(description="Identificador corto, único en la respuesta: E1, E2…")
        line_from: StrictInt = Field(description="Línea del primer lexema de code.")
        line_to: StrictInt = Field(description="Línea del último lexema de code, inclusive.")
        code: str = Field(description="Expresión ejecutable exacta y contigua. Un literal o un comentario no es código.")

    class RuleDecision(BaseModel):
        """Decisión sobre una regla documental."""
        status: Literal["implemented", "not_implemented", "not_applicable", "undetermined"] = Field(description=(
            "implemented: la consulta debe aplicarla y el SQL la aplica (evidence_ids cita ese código; reason vacío). "
            "not_implemented: debe aplicarla y no la aplica (evidence_ids, el código examinado; reason, qué falta). "
            "not_applicable: no afecta a la consulta pedida (reason, una frase). undetermined: no puedes decidir (reason)."))
        evidence_ids: list[str] = Field(description="Ids de evidence que sustentan la decisión.")
        reason: str = Field(description="Vacío en implemented; obligatorio en los demás estados.")

    class ExtraExclusions(BaseModel):
        """Respuesta a una afirmación de exhaustividad."""
        status: Literal["none", "found", "undetermined"] = Field(description="Igual que en el contrato vigente.")
        evidence_ids: list[str] = Field(description="Con found, ids del código que excluye; si no, [].")
        situation: str = Field(description="Con found, el caso excluido que el conjunto no menciona; si no, ''.")
        reason: str = Field(description="Motivo.")

    rules = create_model("DocumentaryRuleDecisions", **{rule_id: (RuleDecision, ...) for rule_id in rule_ids})
    assertions = create_model("ExhaustiveAssertionChecks", **{a: (ExtraExclusions, ...) for a in assertion_ids})
    return create_model("DocumentaryRuleReview", __doc__="Comprobación de reglas documentales contra el SQL.",
                        sql_candidate_id=(str, Field(description="sql_candidate_id del SQL revisado.")),
                        evidence=(list[EvidenceItem], Field(description="Fragmentos citados, sin repetir.")),
                        rules=(rules, Field(description="Decisiones por regla.")),
                        exhaustive_assertions=(assertions, Field(description="Respuestas por afirmación.")))
