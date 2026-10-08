import re
import unicodedata

from backend.app.connectors.monday import (
    get_boards,
    get_board,
)
from backend.app.services.monday_normalizer import (
    normalize_board,
)

from backend.app.services.project_catalog_service import (
    extract_monday_project_domain,
)

# ============================================================
# Normalización textual
# ============================================================

STOPWORDS = {
    "de",
    "del",
    "la",
    "las",
    "el",
    "los",
    "un",
    "una",
    "y",
    "en",
    "que",
    "cual",
    "es",
    "esta",
    "para",
    "por",
    "con",
    "se",
    "su",
    "al",
    "proyecto",
    "estado",
}


def normalize_text(text: str | None) -> str:
    """
    Normaliza texto para comparaciones:
    - minúsculas
    - elimina tildes
    - elimina caracteres especiales
    - normaliza espacios
    """

    if not text:
        return ""

    text = text.lower()

    text = unicodedata.normalize(
        "NFD",
        text,
    )

    text = "".join(
        char
        for char in text
        if unicodedata.category(char) != "Mn"
    )

    text = re.sub(
        r"[^a-z0-9\s]",
        " ",
        text,
    )

    text = re.sub(
        r"\s+",
        " ",
        text,
    )

    return text.strip()


def tokenize(text: str | None) -> set[str]:
    """
    Convierte un texto en un conjunto de términos útiles.
    """

    normalized = normalize_text(text)

    return {
        token
        for token in normalized.split()
        if token not in STOPWORDS
    }


# ============================================================
# Ranking
# ============================================================

def calculate_score(
    query: str | None,
    item: dict,
) -> float:

    query_tokens = tokenize(query)

    task_tokens = tokenize(
        item.get("task")
    )

    description_tokens = tokenize(
        item.get("description")
    )

    if not query_tokens:
        return 1.0

    task_matches = len(
        query_tokens.intersection(
            task_tokens
        )
    )

    description_matches = len(
        query_tokens.intersection(
            description_tokens
        )
    )

    return (
        task_matches
        + 0.5 * description_matches
    )


def has_meaningful_query(
    query: str | None,
) -> bool:
    """
    Determina si la consulta contiene términos útiles
    para realizar ranking textual.

    Palabras genéricas relacionadas con la consulta de
    tareas no deben utilizarse para descartar resultados
    que ya cumplen los filtros estructurados.
    """

    generic_terms = {
        "tarea",
        "tareas",
        "actualmente",
        "actual",
        "curso",
        "estado",
        "estados",
        "prioridad",
        "prioridades",
        "pendiente",
        "pendientes",
    }

    query_tokens = tokenize(query)

    meaningful_tokens = (
        query_tokens - generic_terms
    )

    return bool(meaningful_tokens)


# ============================================================
# Servicio Monday
# ============================================================

class MondayService:

    def get_all_items(
        self,
        project: str | None = None,
        board_id: str | None = None,
    ) -> list[dict]:
        """
        Recupera y normaliza los items de Monday.

        Si recibe board_id y project, utiliza directamente
        el tablero descubierto en el catálogo.

        En caso contrario, mantiene el descubrimiento
        dinámico tradicional.
        """

        # Ruta optimizada: tablero ya identificado
        if board_id is not None and project is not None:

            board = get_board(str(board_id))
            board["domain"] = project

            return normalize_board(board)

        # Ruta tradicional, compatible con otros scripts
        boards = get_boards()
        all_items = []

        project_normalized = (
            normalize_text(project)
            if project
            else None
        )

        for board_summary in boards:

            domain = extract_monday_project_domain(
                board_summary.get("description")
            )

            if not domain:
                continue

            if project_normalized:
                if normalize_text(domain) != project_normalized:
                    continue

            board = get_board(
                board_summary["id"]
            )

            board["domain"] = domain

            all_items.extend(
                normalize_board(board)
            )

        return all_items

    def search(
        self,
        query: str | None = None,
        project: str | None = None,
        status: str | None = None,
        priority: str | None = None,
        group: str | None = None,
        top_k: int = 3,
        board_id: str | None = None,
    ) -> dict:
        """
        Busca tareas de Monday aplicando primero filtros
        estructurados y posteriormente ranking textual.

        Parámetros:
        - query: texto relacionado con la tarea.
        - project: dominio lógico del proyecto.
        - status: estado de la tarea.
        - priority: prioridad de la tarea.
        - group: grupo de Monday.
        - top_k: máximo de resultados.
        """

        items = self.get_all_items(
            project=project,
            board_id=board_id,
        )

        ranked_items = []

        for item in items:

            # ----------------------------------------------------
            # Filtro por proyecto
            # ----------------------------------------------------

            if project:

                project_normalized = normalize_text(
                    project
                )

                domain_normalized = normalize_text(
                    item.get("domain")
                )

                if (
                    project_normalized
                    != domain_normalized
                ):
                    continue

            # ----------------------------------------------------
            # Filtro por estado
            # ----------------------------------------------------

            if status:
                if (
                    normalize_text(
                        item.get("status")
                    )
                    != normalize_text(status)
                ):
                    continue

            # ----------------------------------------------------
            # Filtro por prioridad
            # ----------------------------------------------------

            if priority:
                if (
                    normalize_text(
                        item.get("priority")
                    )
                    != normalize_text(priority)
                ):
                    continue

            # ----------------------------------------------------
            # Filtro por grupo
            # ----------------------------------------------------

            if group:
                if (
                    normalize_text(
                        item.get("group")
                    )
                    != normalize_text(group)
                ):
                    continue

            # ----------------------------------------------------
            # Ranking textual
            # ----------------------------------------------------

            if has_meaningful_query(query):

                score = calculate_score(
                    query,
                    item,
                )

                if score <= 0:
                    continue

            else:

                # Los filtros estructurados ya determinan
                # qué tareas cumplen la consulta.
                score = 1.0

            ranked_items.append({
                **item,
                "score": round(score, 4),
            })

        ranked_items.sort(
            key=lambda item: item["score"],
            reverse=True,
        )

        # ============================================================
        # Límite de resultados
        # ============================================================

        # Solo aplicamos top_k cuando existe una consulta textual
        # significativa sobre la cual se realizó ranking.
        #
        # Si la consulta es puramente estructurada, por ejemplo:
        #
        #   status = "En curso"
        #   query = None
        #
        # deben devolverse todos los elementos que cumplen los filtros.

        if has_meaningful_query(query):

            ranked_items = ranked_items[
                :top_k
            ]

        return {
            "source": "monday",
            "query": query,
            "filters": {
                "project": project,
                "status": status,
                "priority": priority,
                "group": group,
            },
            "items": ranked_items,
        }