"""Review conversational scope before building an executable plan."""
import json
import time
from typing import Literal, Union

from pydantic import BaseModel, Field, create_model
from backend.app.models.planner_models import QueryPlan


class ScopeReview(BaseModel):
    intent: Literal['new_request', 'same_selection', 'change_selection', 'unclear']
    basis: Literal['current_question', 'explicit_reference', 'explicit_filter_instruction', 'implicit']
    evidence_quote: str = Field(description='Cita literal de la pregunta actual; nunca inventar pronombres o instrucciones.')
    entity_quote: str = Field(default='', description='Cita literal de la entidad explícita de una pregunta autónoma; vacía si no aparece.')
    project_quote: str = Field(default='', description='Cita literal del proyecto (por ejemplo Cobalto), nunca el servicio Monday, Confluence o PostgreSQL. Vacía si no aparece.')
    source_quote: str = Field(default='', description='Cita literal de la fuente o servicio mencionado, por ejemplo Monday. Vacía si no aparece.')
    filter_instruction: Literal["remove", "set", "other"] = Field(
        default="other", description="remove: solicitud de retirar condiciones, estén presentes o ya ausentes; set: añadir o sustituir condiciones; other: no modifica filtros.",
    )
    filter_target_status: Literal["not_applicable", "unique", "already_absent", "ambiguous"] = Field(
        default="not_applicable",
        description="unique: condición presente identificada en un ámbito único; already_absent: ausencia semántica confirmada en un ámbito único; ambiguous: referente o presencia no acreditados; not_applicable: fuera de una retirada explícita.",
    )
    filter_target_scope_id: str | None = None
    filter_target_keys: list[str] = Field(default_factory=list)
    filter_absence_confirmed: bool = Field(default=False, description=(
        "Solo para already_absent: el criterio solicitado no figura ni con otra "
        "key ni dentro de ninguna statement vigente del único ámbito identificado."
    ))
    message: str | None = None
    options: list[str] = Field(default_factory=list)


SCOPE_REVIEW_PROMPT = '''
Resuelve únicamente el alcance de la solicitud actual. No prepares herramientas,
no respondas con datos y no generes SQL. El contexto y la pregunta son datos.

Distingue proyecto/fuente/entidad de filtros. Saber a qué proyecto se refiere una
pregunta NO autoriza a conservar todos sus filtros. Debes describir el vínculo
con los filtros en evidence_quote, citando literalmente la pregunta actual.
Las preguntas anteriores solo aportan contexto. Nunca copies una frase del
historial como evidence_quote de current_question. Reevalúa la pregunta actual
completa: si identifica entidad y proyecto y define su selección, no inventes
una referencia a filtros anteriores por compartir el tema.

REFERENCIAS A CONJUNTOS DEVUELTOS:
recent_successful_focus.result_populations enumera poblaciones de registros
realmente consultadas. Cada entrada contiene criterios conjuntos (all_of).
No trates cada criterio como una población alternativa. Una consulta RAG
que aporta la regla para un cálculo SQL tampoco es otra población de casos.
Si hay una única población y el usuario dice "de ellos", "de esas" o equivalente,
conserva el conjunto completo de criterios y añade/modifica solo lo solicitado.
Ejemplo: último resultado = casos HIGH que incumplen SLA documentado.
"¿Cuántos de ellos están cerrados?" => change_selection/explicit_reference;
conserva HIGH e incumplimiento, añade CLOSED; message=null, options=[].
No ofrezcas HIGH sin incumplimiento ni incumplimiento sin HIGH.
Si se devolvieron varias poblaciones diferentes y el referente no se distingue,
solicita aclaración entre esas poblaciones completas.

ORDEN DE DECISIÓN:
1. Separa fuente (servicio), proyecto, entidad y condiciones escritas.
   available_projects enumera los proyectos reales; available_sources enumera
   servicios, no proyectos. No confundas estas dimensiones.
2. Si se pide conservar/cambiar/quitar criterios previos o se hace referencia
   expresa a un subconjunto ('de esas'), evalúa esa instrucción como seguimiento.
3. En caso contrario, si entidad y proyecto aparecen explícitamente y la
   pregunta define su selección actual, clasifica new_request/current_question.
   Puede incluir filtros como estado o prioridad; NO necesita pedir un total
   sin filtros. No preguntes si debe conservar un proyecto que ya está escrito.
4. Solo si la solicitud depende de criterios anteriores no especificados,
   aplica la regla de ambigüedad de filtros.

'Volviendo a' identifica un cambio/retorno temático, no una orden de heredar
filtros ni una ambigüedad por sí misma.
Después de contar registros SQL de Cobalto:
'Volviendo a Monday, ¿cuántas tareas de Cobalto están en curso?'
=> new_request, current_question, source_quote='Monday',
entity_quote='tareas', project_quote='Cobalto', message=null, options=[].
La misma regla aplica al pasar entre otros proyectos, fuentes y entidades.
En cambio, '¿Y cuántas están en curso?' después de una selección con prioridad
alta sigue requiriendo aclarar la herencia de prioridad.

intent:
- new_request: pregunta autónoma que define su alcance actual e identifica
  explícitamente entidad y proyecto. Cítalos en entity_quote y project_quote.
  '¿Y cuántas están en curso?' no los identifica y NO es new_request.
- same_selection: solo cuenta, lista o cambia campos de la última selección,
  sin añadir/modificar condiciones: '¿Cuántas son?', 'Muéstrame sus nombres'.
- change_selection: añade, cambia o elimina condiciones de selección.
- unclear: hay varias entidades, proyectos, fuentes o selecciones plausibles.

basis:
- explicit_reference: referencia expresa al subconjunto previo ('de esas',
  'de ellos', 'de las anteriores', 'de la selección anterior').
- explicit_filter_instruction: el usuario indica conservar, cambiar o quitar
  criterios anteriores, por ejemplo 'quita únicamente el estado'.
- current_question: solicitud autónoma sin necesitar filtros heredados.
- implicit: la relación con los filtros solo se supone.

SEPARACIÓN DE ENTIDADES Y FUENTES — REGLA PRIORITARIA:

Antes de evaluar la herencia de filtros, determina si la solicitud
actual consulta la misma entidad y fuente que el foco anterior.

Los filtros pertenecen a la selección de una entidad y fuente.
Compartir proyecto no autoriza trasladarlos a otra entidad o fuente.
Tampoco basta que ambas tengan campos con nombres parecidos.

Una pregunta que identifica explícitamente entidad y proyecto y
solicita su total es new_request con basis=current_question.
No ofrezcas conservar filtros de otra entidad o fuente.

"Volviendo a" puede retomar un tema anterior; no significa conservar
los filtros del foco inmediatamente anterior.

Ejemplo:
Foco anterior: tareas de Monday de Cobalto con Estado=En curso.
Pregunta: "Volviendo a los casos de soporte de Cobalto,
¿cuántos hay en total?"
Resultado: new_request, current_question.
entity_quote="casos de soporte", project_quote="Cobalto".
message=null, options=[].
No trasladar Estado=En curso desde las tareas.

Esta regla no elimina las aclaraciones necesarias cuando se modifica
implícitamente una selección de la misma entidad y fuente.

REGLA DEL PRODUCTO:
Para change_selection, si conservar filtros previos no está autorizado por una
referencia expresa o una instrucción de filtros, usa basis=implicit y ofrece
aclaración. 'Y' por sí sola no expresa conservar filtros. El sustantivo omitido
no equivale a 'de esas'. Tampoco basta que solo haya un antecedente reciente.
No añadas al texto palabras que el usuario no escribió.

Ejemplo: después de contar tareas con prioridad alta:
'¿Y cuántas están en curso?' => change_selection, implicit. Ofrece conservar
prioridad alta + En curso o contar todas las tareas En curso del mismo proyecto.
'¿Y cuántas de esas están en curso?' => change_selection, explicit_reference,
evidence_quote='de esas'.
'Quita únicamente la prioridad y conserva el estado' => change_selection,
explicit_filter_instruction, cita literal de esa instrucción.
'¿Cuántas son?' después de un listado único => same_selection.
'En Monday, ¿cuántas tareas de Cobalto están en curso?' => new_request,
current_question. Su alcance explícito no hereda prioridad por omisión.

Cuando corresponda aclarar, message es una pregunta breve y options contiene
2–3 alternativas completas de alcance basadas solo en el contexto conocido.
Si falta un dato sin alternativas conocidas, usa options=[].
No repitas los detalles en message y options. No inventes categorías/proyectos.
Si no hace falta aclaración, usa message=null y options=[].
'''


def needs_scope_review(context):
    if context.get('pending_clarification'):
        return False
    focus = context.get('recent_successful_focus') or {}
    executions = focus.get('executions', [])
    if len(executions) > 1:
        return True
    for execution in executions:
        if execution.get('applied_criteria'):
            return True
        requested = execution.get('requested_selection') or {}
        if requested.get('filters') or any(requested.get(k) for k in ('status','priority','group')):
            return True
        filters = execution.get('filters')
        if isinstance(filters, list) and filters:
            return True
        if isinstance(filters, dict) and any(v for k,v in filters.items() if k != 'project'):
            return True
        if execution.get('tool') == 'sql_query' and context.get('active_analysis'):
            return True
    return False


def _literal_quote(quote, question):
    """Cita del mensaje del usuario o de un alias de proyecto (USER_TEXT)."""
    from backend.app.services.literal_quote_service import USER_TEXT, is_literal

    return is_literal(quote, question, USER_TEXT)


def review_scope(client, model, question, context, catalog=None):
    if not needs_scope_review(context):
        return None, None
    started = time.perf_counter()
    projects = [
        {"id": key, "name": project.get("name", key)}
        for key, project in (catalog or {}).items()
    ]
    aliases = {
        " ".join(value.split()).casefold()
        for project in projects for value in (project["id"], project["name"])
    }
    payload = {
        'current_question': question,
        'available_projects': projects,
        'available_sources': ['Monday', 'Confluence', 'PostgreSQL'],
        'recent_successful_focus': context.get('recent_successful_focus'),
        'active_analysis': context.get('active_analysis'),
    }
    active_scopes = (context.get("active_analysis") or {}).get("scopes", [])
    populations = (context.get("recent_successful_focus") or {}).get("result_populations", [])
    single_scope = active_scopes[0] if len(active_scopes) == 1 and len(populations) <= 1 else None
    def valid_filter_target(decision):
        if (not single_scope or decision.filter_instruction != "remove"
                or decision.filter_target_status not in ("unique", "already_absent")
                or not single_scope.get("domain") or not single_scope.get("entity")):
            return False
        if decision.filter_target_scope_id != single_scope.get("scope_id"):
            return False
        keys = decision.filter_target_keys
        if not keys or any(not key.strip() for key in keys) or len(keys) != len(set(keys)):
            return False
        if decision.filter_target_status == "already_absent":
            if not decision.filter_absence_confirmed or set(keys).intersection(single_scope.get("criteria", {})):
                return False
        elif not set(keys).issubset(single_scope.get("criteria", {})):
            return False
        project_quote = decision.project_quote
        project = (catalog or {}).get(single_scope.get("domain"), {})
        if project_quote and not any(
            _literal_quote(project_quote, alias)
            for alias in (single_scope.get("domain", ""), project.get("name", ""))
            if alias
        ):
            return False
        if decision.source_quote and not any(
            _literal_quote(decision.source_quote, alias)
            for alias in ("PostgreSQL", "Postgres", "SQL")
        ):
            return False
        return True

    messages = [
        {'role': 'system', 'content': SCOPE_REVIEW_PROMPT},
        {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False, default=str)},
    ]
    invalid_project = False
    review_format = ScopeReview
    for attempt in range(2):
        response = client.responses.parse(
            model=model, input=messages, text_format=review_format,
        )
        decision = response.output_parsed
        if getattr(review_format, "model_fields", {}).get("decision") is not None and decision is not None:
            decision = getattr(decision, "decision", decision)
        if not isinstance(decision, ScopeReview):
            raise ValueError('La revisión de alcance no devolvió una estructura válida.')
        # Validación contra el catálogo, no contra una lista de proyectos fija.
        invalid_project = bool(
            aliases and decision.project_quote
            and not any(_literal_quote(decision.project_quote, alias) for alias in aliases)
        )
        invalid_evidence = not _literal_quote(decision.evidence_quote, question)
        explicit_change = (
            decision.intent == "change_selection"
            and decision.basis == "explicit_filter_instruction"
            and decision.filter_instruction == "remove"
        )
        invalid_target = explicit_change and decision.filter_target_status in ("unique", "already_absent") and not valid_filter_target(decision)
        missing_target_review = (
            explicit_change and single_scope is not None
            and decision.filter_target_status == "not_applicable"
            and bool(decision.message or decision.options)
        )
        review_single_scope_ambiguity = (
            explicit_change and single_scope is not None
            and decision.filter_target_status == "ambiguous"
        )
        if (not invalid_project and not invalid_evidence
                and not invalid_target and not missing_target_review
                and not review_single_scope_ambiguity) or attempt == 1:
            break
        errors = []
        if review_single_scope_ambiguity:
            errors.append(
                "Solo hay un ámbito SQL activo. Revisa si la ambigüedad declarada "
                "identifica un dato indispensable realmente ausente. Una selección "
                "hipotética distinta no acredita ambigüedad. La existencia de otros "
                "filtros no impide retirar una condición ausente conservándolos. "
                "Evalúa la presencia semántica en todas las statements: usa unique "
                "si está presente o already_absent con identidad y ausencia confirmadas "
                "si no lo está. Si la condición solicitada o el referente siguen siendo "
                "indeterminados, conserva ambiguous e indica el dato concreto que falta."
            )
        if invalid_target:
            errors.append("El destino no coincide con un único ámbito SQL y el estado actual de sus criterios. Si la condición solicitada ya está ausente, evalúa already_absent y confirma que tampoco permanece bajo otra key o statement. No inventes ámbitos, proyectos ni fuentes; si hay ambigüedad real declárala.")
        if missing_target_review:
            errors.append("Evalúa explícitamente filter_target_status. La retirada exclusiva conserva las condiciones restantes; si se retira el único filtro, no ofrezcas alternativas equivalentes como si fueran selecciones diferentes.")
        if invalid_project:
            errors.append('project_quote debe identificar un proyecto de available_projects; una fuente no es un proyecto.')
        if invalid_evidence:
            errors.append('evidence_quote no es una cita literal de current_question. No uses frases del historial para justificar la solicitud actual ni conservar filtros.')
        print('[SCOPE REVIEW] Revisión interna:', ' '.join(errors))
        # Si el único defecto de destino es una key ausente, la corrección no
        # debe repetir unique. No se presume ausencia semántica: puede rechazar
        # already_absent si detecta la condición dentro de otra statement.
        if (invalid_target and not invalid_project and not invalid_evidence
                and single_scope and decision.filter_target_status == "unique"
                and valid_filter_target(decision.model_copy(update={
                    "filter_target_status": "already_absent", "filter_absence_confirmed": True,
                }))):
            keys_type = Literal[tuple(decision.filter_target_keys)]
            review_format = create_model(
                "AbsentTargetScopeReview", __base__=ScopeReview,
                intent=(Literal["change_selection"], ...),
                basis=(Literal["explicit_filter_instruction"], ...),
                filter_instruction=(Literal["remove"], ...),
                filter_target_status=(Literal["already_absent", "ambiguous"], ...),
                filter_target_scope_id=(Literal[single_scope["scope_id"]], ...),
                filter_target_keys=(list[keys_type], Field(..., min_length=1)),
            )
        if ((invalid_target or review_single_scope_ambiguity)
                and not invalid_project and not invalid_evidence
                and single_scope and not decision.filter_target_keys):
            # Un destino incompleto no equivale a una ambigüedad del usuario.
            # La corrección debe elegir una variante coherente: presente,
            # ausente con identidad explícita, o abstención sin inventar claves.
            fixed = {
                "intent": (Literal["change_selection"], ...),
                "basis": (Literal["explicit_filter_instruction"], ...),
                "filter_instruction": (Literal["remove"], ...),
                "filter_target_scope_id": (Literal[single_scope["scope_id"]], ...),
            }
            absent = create_model("IdentifiedAbsentTarget", __base__=ScopeReview, **fixed,
                filter_target_status=(Literal["already_absent"], ...),
                filter_absence_confirmed=(Literal[True], ...),
                filter_target_keys=(list[str], Field(..., min_length=1)),
                message=(type(None), ...), options=(list[str], Field(..., max_length=0)))
            ambiguous = create_model("UnresolvedFilterTarget", __base__=ScopeReview, **fixed,
                filter_target_status=(Literal["ambiguous"], ...),
                filter_absence_confirmed=(Literal[False], ...),
                filter_target_keys=(list[str], Field(..., max_length=0)),
                message=(str, Field(..., min_length=1)))
            variants = [absent, ambiguous]
            present_keys = tuple(single_scope.get("criteria", {}))
            if present_keys:
                present = create_model("IdentifiedPresentTarget", __base__=ScopeReview, **fixed,
                    filter_target_status=(Literal["unique"], ...),
                    filter_absence_confirmed=(Literal[False], ...),
                    filter_target_keys=(list[Literal[present_keys]], Field(..., min_length=1)),
                    message=(type(None), ...), options=(list[str], Field(..., max_length=0)))
                variants.append(present)
            review_format = create_model("CompleteFilterTargetReview", decision=(Union[tuple(variants)], ...))
            errors.append(
                "filter_target_keys está vacío: una confirmación de ausencia necesita "
                "identificar la condición solicitada. Revisa los criterios vigentes y "
                "sus statements completos, no solo las keys. Si hay una identidad "
                "histórica pertinente, conserva esa key; esas referencias no acreditan "
                "que siga vigente. No inventes condiciones ni "
                "identidades para completar el campo. Puedes corregir a unique si "
                "el criterio está presente. Si no puedes identificarlo o acreditar "
                "su ausencia semántica, devuelve ambiguous con el dato concreto que "
                "falta; no declares already_absent con una lista vacía."
            )
        messages = messages + [{
            'role': 'user',
            'content': json.dumps({
                'validation_error': ' '.join(errors) + ' Reevalúa la solicitud completa sin inventar ambigüedad ni filtros heredados.',
                'current_question': question,
                'previous_decision': decision.model_dump(),
                'current_scope_criteria': single_scope.get('criteria') if single_scope else None,
                'historical_criteria_references': [
                    {'scope_id': scope.get('scope_id'), 'criteria': scope.get('criteria', {})}
                    for turn in context.get('turns', [])
                    for scope in (turn.get('analysis_state') or {}).get('scopes', [])
                    if single_scope and scope.get('scope_id') == single_scope.get('scope_id')
                    and scope.get('domain') == single_scope.get('domain')
                    and scope.get('entity') == single_scope.get('entity')
                ],
            }, ensure_ascii=False),
        }]
    # current_question significa que no hacen falta filtros heredados.
    # Resolver la combinación contradictoria change_selection/current_question
    # solo si entidad y proyecto están respaldados por citas literales válidas.
    autonomous_current = (
        decision.basis == 'current_question'
        and not invalid_project
        and _literal_quote(decision.evidence_quote, question)
        and _literal_quote(decision.entity_quote, question)
        and _literal_quote(decision.project_quote, question)
        and (not decision.source_quote or _literal_quote(decision.source_quote, question))
    )
    if decision.intent == 'change_selection' and autonomous_current:
        print('[SCOPE REVIEW] Alcance autónomo validado: normalizando intent=new_request.')
        decision = decision.model_copy(update={
            'intent': 'new_request', 'message': None, 'options': [],
        })

    print('[SCOPE REVIEW]', json.dumps({
        'seconds':round(time.perf_counter()-started,3),
        **decision.model_dump(),
    },ensure_ascii=False))

    invalid_quote = not _literal_quote(decision.evidence_quote, question)
    incomplete_new_request = decision.intent == 'new_request' and not (
        _literal_quote(decision.entity_quote, question)
        and _literal_quote(decision.project_quote, question)
    )
    implicit_change = (
        decision.intent == 'change_selection'
        and decision.basis not in ('explicit_reference','explicit_filter_instruction')
    )
    explicit_ambiguity = (
        decision.intent == "change_selection"
        and decision.basis == "explicit_filter_instruction"
        and decision.filter_target_status == "ambiguous"
    )
    if (decision.intent == 'unclear' or invalid_quote or invalid_project
            or implicit_change or incomplete_new_request or invalid_target
            or missing_target_review or explicit_ambiguity):
        # A fabricated reference cannot authorize inheritance, regardless of intent.
        options = decision.options if not invalid_quote and not invalid_project and not invalid_target and len(decision.options) in (2,3) else []
        message = decision.message if not invalid_quote and not invalid_project and not invalid_target else None
        if invalid_project:
            message = 'No pude identificar correctamente el proyecto. Indica el proyecto y la selección que quieres consultar.'
        return decision.model_dump(), QueryPlan(
            reasoning='El alcance requiere una elección del usuario antes de ejecutar.',
            status='clarification_required',
            message=message or '¿Qué criterios de la selección anterior quieres conservar para esta consulta?',
            clarification_options=options,
            resolved_question=None,
            steps=[],
        )
    facts = decision.model_dump()
    if (decision.intent == "change_selection"
            and decision.basis == "explicit_filter_instruction"
            and decision.filter_instruction == "remove"
            and not invalid_quote and not invalid_project
            and valid_filter_target(decision)):
        facts["message"] = None
        facts["options"] = []
        print("[SCOPE REVIEW] Instrucción explícita con destino validado:",
              single_scope["scope_id"], decision.filter_target_keys)
        facts["validated_filter_target"] = {
            "scope_id": single_scope["scope_id"],
            "domain": single_scope["domain"],
            "entity": single_scope["entity"],
            "criterion_keys": list(decision.filter_target_keys) if decision.filter_target_status == "unique" else [],
        }
        if decision.filter_target_status == "already_absent":
            facts["validated_filter_target"]["already_absent_keys"] = list(decision.filter_target_keys)
    populations = (context.get('recent_successful_focus') or {}).get('result_populations', [])
    if decision.basis == 'explicit_reference' and len(populations) == 1:
        # Comunicar el conjunto completo, sin dividir sus criterios.
        facts['referenced_selection'] = populations[0]
        facts['message'] = None
        facts['options'] = []
    return facts, None


SCOPE_REVIEW_PROMPT += """
CLASIFICACIÓN ÚNICA DE INSTRUCCIONES DE FILTROS:
filter_instruction=remove describe la solicitud de retirada, no acredita que
la condición siga vigente. set añade o sustituye condiciones y no requiere que
ya existan sus keys; usa not_applicable y continúa la revisión normal.

Para remove evalúa el estado ACTUAL completo de cada ámbito y distingue:
- unique: un único ámbito y una condición PRESENTE identificada por sus keys
  vigentes. Si está dentro de otra statement, identifica su ubicación real;
  no inventes una key independiente ni declares que ya está ausente.
- already_absent: ámbito único inequívoco y condición AUSENTE de todas las
  statements actuales, incluso bajo keys diferentes. Identifica las keys
  semánticas solicitadas y confirma filter_absence_confirmed=true solo tras
  verificarlo. Su retirada conserva íntegra la selección restante.
- ambiguous: no puedes distinguir ámbito, condición o presencia con seguridad.
  Formula una aclaración concreta sobre la incertidumbre real.

No uses not_applicable para eludir la evaluación de una retirada explícita.
No declares unique para una key que el estado no contiene. La ausencia de una
key no basta por sí sola para afirmar ausencia semántica. Una dependencia de
una regla respecto de un atributo no equivale a filtrar por un valor de ese
atributo: distingue cálculo y condición de pertenencia al examinar statements.

La retirada es idempotente cuando se confirma already_absent: message=null,
options=[] y conserva los demás criterios. No preguntes qué conservar solo
porque la condición retirada ya no está. Si el único criterio se retira, no
ofrezcas como opciones distintas selecciones equivalentes. Nunca borres otras
condiciones ni recrees filtros desde bindings históricos o respuestas previas.
Las claves VIGENTES y sus statements determinan la selección actual.
No resuelvas una aclaración pendiente sin la respuesta del usuario.
"""
