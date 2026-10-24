"""Review conversational scope before building an executable plan."""
import json
import time
from typing import Literal

from pydantic import BaseModel, Field
from backend.app.models.planner_models import QueryPlan


class ScopeReview(BaseModel):
    intent: Literal['new_request', 'same_selection', 'change_selection', 'unclear']
    basis: Literal['current_question', 'explicit_reference', 'explicit_filter_instruction', 'implicit']
    evidence_quote: str = Field(description='Cita literal de la pregunta actual; nunca inventar pronombres o instrucciones.')
    entity_quote: str = Field(default='', description='Cita literal de la entidad explícita de una pregunta autónoma; vacía si no aparece.')
    project_quote: str = Field(default='', description='Cita literal del proyecto (por ejemplo Cobalto), nunca el servicio Monday, Confluence o PostgreSQL. Vacía si no aparece.')
    source_quote: str = Field(default='', description='Cita literal de la fuente o servicio mencionado, por ejemplo Monday. Vacía si no aparece.')
    filter_instruction: Literal["remove", "set", "other"] = Field(
        default="other", description="remove: retirar un criterio vigente; set: añadir o sustituir condiciones; other: no es una modificación de filtros.",
    )
    filter_target_status: Literal["not_applicable", "unique", "ambiguous"] = Field(
        default="not_applicable",
        description="Para instrucciones explícitas de filtros: unique solo si un único ámbito y sus criterios vigentes están identificados; ambiguous si hay referentes reales distintos.",
    )
    filter_target_scope_id: str | None = None
    filter_target_keys: list[str] = Field(default_factory=list)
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
    quote = quote.strip()

    # Admite comillas envolventes añadidas al presentar una cita.
    # El contenido interior debe seguir siendo literal.
    quote_pairs = {
        '"': '"',
        "'": "'",
        "“": "”",
        "‘": "’",
        "«": "»",
    }

    while (
        len(quote) >= 2
        and quote[0] in quote_pairs
        and quote[-1] == quote_pairs[quote[0]]
    ):
        quote = quote[1:-1].strip()

    quote = " ".join(quote.split()).casefold()
    question = " ".join(question.split()).casefold()

    return bool(quote) and quote in question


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
                or decision.filter_target_status != "unique"
                or not single_scope.get("domain") or not single_scope.get("entity")):
            return False
        if decision.filter_target_scope_id != single_scope.get("scope_id"):
            return False
        keys = decision.filter_target_keys
        if not keys or len(keys) != len(set(keys)):
            return False
        if not set(keys).issubset(single_scope.get("criteria", {})):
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
    for attempt in range(2):
        response = client.responses.parse(
            model=model, input=messages, text_format=ScopeReview,
        )
        decision = response.output_parsed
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
        invalid_target = explicit_change and decision.filter_target_status == "unique" and not valid_filter_target(decision)
        missing_target_review = (
            explicit_change and single_scope is not None
            and decision.filter_target_status == "not_applicable"
            and bool(decision.message or decision.options)
        )
        if (not invalid_project and not invalid_evidence
                and not invalid_target and not missing_target_review) or attempt == 1:
            break
        errors = []
        if invalid_target:
            errors.append("El destino declarado unique no coincide con un único ámbito SQL vigente y sus keys reales. No inventes ámbitos, keys, proyectos ni fuentes; si hay ambigüedad real declárala.")
        if missing_target_review:
            errors.append("Evalúa explícitamente filter_target_status: no ofrezcas conservar sin prioridad frente a todos los casos como alternativas si el único filtro vigente es priority. La instrucción 'quita únicamente' ya conserva los demás criterios.")
        if invalid_project:
            errors.append('project_quote debe identificar un proyecto de available_projects; una fuente no es un proyecto.')
        if invalid_evidence:
            errors.append('evidence_quote no es una cita literal de current_question. No uses frases del historial para justificar la solicitud actual ni conservar filtros.')
        print('[SCOPE REVIEW] Revisión interna:', ' '.join(errors))
        messages = messages + [{
            'role': 'user',
            'content': json.dumps({
                'validation_error': ' '.join(errors) + ' Reevalúa la solicitud completa sin inventar ambigüedad ni filtros heredados.',
                'current_question': question,
                'previous_decision': decision.model_dump(),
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
            "criterion_keys": list(decision.filter_target_keys),
        }
    populations = (context.get('recent_successful_focus') or {}).get('result_populations', [])
    if decision.basis == 'explicit_reference' and len(populations) == 1:
        # Comunicar el conjunto completo, sin dividir sus criterios.
        facts['referenced_selection'] = populations[0]
        facts['message'] = None
        facts['options'] = []
    return facts, None


SCOPE_REVIEW_PROMPT += """
INSTRUCCIONES EXPLÍCITAS DE FILTROS:
filter_instruction distingue remove (quitar criterios vigentes), set (añadir
o sustituir condiciones) y other. Este cotejo de keys VIGENTES es para remove:
no exijas que una condición nueva de una instrucción set ya exista.
Para set usa filter_target_status=not_applicable y continúa la revisión normal
de su alcance; no la bloquees por ausencia de la nueva key en el estado previo.
Evalúa filter_target_status, filter_target_scope_id y filter_target_keys contra
active_analysis.scopes y sus criterios vigentes. No inventes keys ni copies
filtros que ya no estén vigentes. unique requiere un único referente inequívoco.
'Quita únicamente el filtro de prioridad' conserva todos los demás criterios:
si hay una sola selección y contiene priority, usa change_selection,
explicit_filter_instruction, filter_instruction=remove, unique, su scope_id y
filter_target_keys=['priority'].
message=null y options=[]. Si priority era el único criterio, el resultado
coincide con todos los registros de esa entidad; esas NO son dos alternativas.
Si además existe SLA u otro filtro, se conserva; no ofrezcas quitarlo también.
Si hay varios ámbitos posibles o varias condiciones de prioridad sin una
referencia que las distinga, ambiguous y pregunta por esos referentes reales.
Un valor ausente o un filtro que no se puede identificar no autoriza unique.
Para solicitudes que no modifican filtros usa not_applicable.
"""
