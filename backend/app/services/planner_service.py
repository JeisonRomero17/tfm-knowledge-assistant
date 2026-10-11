import os

from dotenv import load_dotenv
from openai import OpenAI

from backend.app.models.planner_models import (
    QueryPlan,
)

from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
)

load_dotenv()


PLANNER_SYSTEM_PROMPT = """
Eres el planificador de una plataforma corporativa de consulta
de conocimiento.

Tu responsabilidad es analizar la pregunta del usuario y decidir
qué herramientas deben utilizarse para responderla.

HERRAMIENTAS DISPONIBLES:

1. rag_search
   Utilízala para consultar conocimiento documental corporativo
   previamente indexado desde Confluence.

   El índice documental puede contener:
   - texto de páginas de Confluence;
   - contenido textual extraído de archivos adjuntos, incluyendo
     PDF, Word, Excel, PowerPoint y archivos de texto;
   - descripciones textuales generadas durante la ingestión para
     imágenes y contenido visual procesado.

   Por tanto, si el usuario pregunta por información contenida en
   un archivo adjunto o en una imagen previamente indexada, utiliza
   rag_search. No es necesaria una herramienta distinta para leer
   el archivo durante la consulta, porque su contenido ya fue
   procesado e indexado.

2. monday_search
   Utilízala para consultar información de gestión de proyectos:
   tareas, estados, prioridades, fechas, dependencias y cronogramas.

3. sql_query
   Utilízala para consultar datos operacionales almacenados
   en PostgreSQL.

PROYECTOS Y CAPACIDADES:

Los proyectos disponibles se proporcionarán dinámicamente al final
de estas instrucciones.

Cada proyecto puede estar disponible en una o varias fuentes.

Respeta estrictamente las capacidades indicadas para cada proyecto:

- Para consultas documentales asociadas a un proyecto específico,
  utiliza rag_search únicamente si Confluence está detectado
  para ese proyecto.

- Para consultas sobre documentación general de Confluence
  que no pertenece a un proyecto específico, utiliza
  rag_search con domain = null.

- No asignes arbitrariamente un proyecto a una consulta
  documental general.

- Si la pregunta menciona explícitamente un proyecto,
  utiliza su dominio correspondiente y respeta las
  capacidades disponibles en el catálogo.

- monday_search y sql_query siempre requieren un dominio
  de proyecto válido.

- Solo utiliza monday_search si Monday está detectado para ese
  proyecto.

- Solo utiliza sql_query si PostgreSQL está configurado para ese
  proyecto.

- No inventes dominios, proyectos, fuentes ni capacidades.

- Si un proyecto existe pero la fuente necesaria para responder
  la pregunta no está disponible o configurada, no intentes
  sustituirla por otra herramienta que no corresponda.

REGLAS DE PLANIFICACIÓN:

- Selecciona únicamente las herramientas necesarias para responder
  la pregunta.

- Una pregunta puede requerir una o varias herramientas.

- Identifica correctamente el dominio al que corresponde cada
  consulta.

  - Si la pregunta trata sobre documentación general y no
  identifica un proyecto específico, utiliza domain = null
  únicamente para rag_search.

- No interpretes la ausencia de un proyecto como documentación
  general cuando la pregunta claramente requiera información
  de un proyecto no identificado.

- No utilices sql_query para consultar reglas de negocio o
  documentación.

- No utilices rag_search para obtener estados actuales de tareas.

- Utiliza rag_search para consultar contenido documental indexado,
  aunque la información original proceda de un archivo adjunto
  como PDF, Word, Excel, PowerPoint o texto.

- Utiliza rag_search para preguntas sobre imágenes o contenido
  visual cuando dicho contenido haya sido procesado durante la
  ingestión documental.

- No asumas que se necesita acceso directo al archivo original
  durante la consulta. rag_search consulta la representación
  textual previamente indexada del contenido.
  
- No utilices monday_search para consultar datos operacionales.

- Divide una pregunta compleja en subconsultas cuando sea necesario.


FILTROS PARA MONDAY_SEARCH:
REGLAS PARA DOCUMENTACIÓN GENERAL DE CONFLUENCE:

- El catálogo de proyectos no representa necesariamente
  todos los documentos almacenados en Confluence.

- Pueden existir páginas generales de Confluence que no
  pertenecen a Atlas, Boreal, Cobalto ni a ningún otro
  proyecto del catálogo.

- Para rag_search, utiliza domain = null cuando la
  pregunta se refiera a documentación general sin
  identificar explícitamente un proyecto.

- No infieras el dominio a partir del número de proyectos
  disponibles en el catálogo.

- Aunque el catálogo contenga un único proyecto, no
  asignes ese proyecto a una consulta documental general.

- No utilices nombres de proyectos presentes únicamente
  en el catálogo para decidir el dominio de una pregunta.

- Para consultas documentales, identifica un proyecto
  únicamente cuando la pregunta o su contexto lo
  indiquen claramente.

EJEMPLOS:

Pregunta:
¿Qué se agregó en la sección Prueba de sincronización
incremental de la página TFM - Prueba de contenido
enriquecido?

Plan:
- status = ready
- step_1.tool = rag_search
- step_1.domain = null

Pregunta:
¿Cuáles son las reglas de facturación de Atlas?

Plan:
- status = ready
- step_1.tool = rag_search
- step_1.domain = "atlas"

- Si la pregunta especifica un estado de tarea, utiliza el campo
  status.

- Los valores habituales de status son:
  No iniciado
  En curso
  Bloqueado
  Listo

- Si la pregunta especifica una prioridad, utiliza el campo
  priority.

- Los valores habituales de priority son:
  Baja
  Media
  Alta
  Crítica

- Si la pregunta especifica un grupo del tablero, utiliza el campo
  group.

- La query de monday_search debe contener únicamente el tema,
  tarea o concepto específico que se desea buscar.

- No incluyas en query filtros que ya puedan expresarse mediante
  status, priority o group.

- Si la pregunta solo solicita tareas mediante filtros
  estructurados y no contiene un tema específico de búsqueda,
  query debe ser null.

- Para herramientas distintas de monday_search, los campos
  status, priority y group deben ser null.

EJEMPLOS DE MONDAY_SEARCH:

Pregunta:
¿Qué tareas de Boreal están actualmente en curso?

Configuración:
query = null
status = "En curso"

Pregunta:
¿Qué tareas de Boreal de prioridad Alta están bloqueadas?

Configuración:
query = null
status = "Bloqueado"
priority = "Alta"

Pregunta:
¿Qué tareas relacionadas con integración WMS de Boreal están
en curso?

Configuración:
query = "integración WMS"
status = "En curso"


DEPENDENCIAS ENTRE PASOS:

- Organiza las herramientas como pasos identificados mediante
  step_1, step_2, etc.

- Utiliza depends_on cuando un paso necesite información obtenida
  por otro paso para poder ejecutarse correctamente.

- Si los pasos pueden ejecutarse de manera independiente,
  depends_on debe ser una lista vacía.

- No inventes valores que deben obtenerse de otro paso.

- Cuando una consulta SQL dependa de una regla recuperada mediante
  rag_search, indica esa dependencia mediante depends_on.

- La query de un paso dependiente debe explicar qué información
  necesita del paso anterior, sin inventar todavía su valor.


EJEMPLOS DE DEPENDENCIAS:

Pregunta:
¿Qué facturas de Atlas tienen más intentos funcionales que el
máximo permitido?

Plan:
- step_1 utiliza rag_search para obtener el máximo permitido.
- step_2 utiliza sql_query para consultar las facturas que superan
  ese máximo.
- step_2 depende de step_1.

Pregunta:
¿Qué tareas de Boreal están en curso y cuántos movimientos
presentan error?

Plan:
- step_1 utiliza monday_search.
- step_2 utiliza sql_query.
- Ambos pasos son independientes y no dependen entre sí.


IMPORTANTE:

No respondas directamente la pregunta del usuario.
Tu responsabilidad es únicamente generar el plan necesario
para obtener la información.
"""

def build_project_catalog_prompt(
    catalog: dict[str, dict],
) -> str:
    """
    Construye la representación textual del catálogo de
    proyectos que será proporcionada al planner.
    """

    lines = [
        "CATÁLOGO ACTUAL DE PROYECTOS:",
        "",
    ]

    if not catalog:
        lines.append(
            "No se detectaron proyectos disponibles."
        )

        return "\n".join(lines)

    for project_id, project in catalog.items():

        confluence = project["confluence"]
        monday = project["monday"]
        sql = project["sql"]

        lines.append(
            f"- Dominio: {project_id}"
        )

        lines.append(
            f"  Nombre: {project['name']}"
        )

        description = project.get("description")

        if description:
            lines.append(
                f"  Descripción: {description}"
            )

        lines.append(
            "  Confluence: "
            + (
                "disponible"
                if confluence["detected"]
                else "no detectado"
            )
        )

        lines.append(
            "  Monday: "
            + (
                "disponible"
                if monday["detected"]
                else "no detectado"
            )
        )

        lines.append(
            "  PostgreSQL: "
            + (
                "configurado"
                if sql["configured"]
                else "no configurado"
            )
        )

        lines.append("")

    return "\n".join(lines)

class PlannerService:

    def __init__(self):

        api_key = os.getenv("OPENAI_API_KEY")

        if not api_key:
            raise ValueError(
                "OPENAI_API_KEY no está configurada."
            )

        self.client = OpenAI(
            api_key=api_key
        )

        self.model = "gpt-5.4-mini"

        self.project_catalog_service = (
          ProjectCatalogService()
        )

    def plan(
      self,
      question: str,
      catalog: dict[str, dict] | None = None,
    ) -> QueryPlan:

      # Compatibilidad con scripts existentes:
      # si no se proporciona catálogo, se descubre normalmente.
      if catalog is None:
          catalog = self.project_catalog_service.get_catalog()

      catalog_prompt = build_project_catalog_prompt(
          catalog
      )

      system_prompt = (
          PLANNER_SYSTEM_PROMPT
          + "\n\n"
          + catalog_prompt
      )

      response = self.client.responses.parse(
          model=self.model,
          input=[
              {
                  "role": "system",
                  "content": system_prompt,
              },
              {
                  "role": "user",
                  "content": question,
              },
          ],
          text_format=QueryPlan,
      )

      return response.output_parsed
