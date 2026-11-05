import re
import unicodedata

from backend.app.connectors.confluence import (
    get_space,
    get_pages,
)

from backend.app.connectors.monday import (
    get_boards,
)

from backend.app.core.schema_registry import (
    SCHEMA_REGISTRY,
)

from backend.app.connectors.confluence import (
    get_space,
    get_pages,
    get_page_labels,
)

from backend.app.connectors.confluence import (
    get_space,
    search_project_pages,
    ConfluenceConfigurationError,
    ConfluenceExternalError,
)

from backend.app.connectors.monday import (
    MondayConfigurationError,
    MondayExternalError,
    MondayResourceNotFoundError,
)

import logging
import time

from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)

# ============================================================
# Disponibilidad por fuente
# ============================================================

SOURCE_LABELS = {
    "confluence": "Confluence",
    "monday": "Monday",
    "postgresql": "PostgreSQL",
}


class CatalogConfigurationError(ValueError):
    """La configuración de proyectos de una fuente es contradictoria."""

    def __init__(self, service: str, message: str):
        super().__init__(message)
        self.service = service


def classify_source_error(error: Exception) -> dict | None:
    """
    Clasifica solo los fallos esperados de una fuente externa:
    no disponible (caída, red, límite) o configuración inválida.
    Cualquier otra excepción devuelve None y debe propagarse.
    """

    if isinstance(error, (MondayExternalError, ConfluenceExternalError)):
        service = "monday" if isinstance(error, MondayExternalError) else "confluence"
        # El estado HTTP distingue credenciales o permisos (401/403) y un
        # recurso inexistente (404) de una caída del servicio.
        status = {
            401: "invalid_configuration",
            403: "invalid_configuration",
            404: "resource_not_found",
        }.get(getattr(error, "status_code", None), "unavailable")
    elif isinstance(error, MondayResourceNotFoundError):
        service, status = "monday", "resource_not_found"
    elif isinstance(error, MondayConfigurationError):
        service, status = "monday", "invalid_configuration"
    elif isinstance(error, ConfluenceConfigurationError):
        service, status = "confluence", "invalid_configuration"
    elif isinstance(error, CatalogConfigurationError):
        service, status = error.service, "invalid_configuration"
    else:
        return None

    return {
        "service": service,
        "status": status,
        "message": str(error),
        "retryable": (
            bool(getattr(error, "retryable", False))
            if status == "unavailable"
            else False
        ),
        "status_code": getattr(error, "status_code", None),
    }


def source_failure(source: dict) -> dict:
    """Error público de un paso que necesita una fuente no consultable."""

    label = SOURCE_LABELS.get(source["service"], source["service"])

    if source["status"] == "unavailable":
        error_type = "source_unavailable"
        message = (
            f"{label} no pudo consultarse en esta solicitud: "
            f"{source['message']}"
        )
    elif source["status"] == "resource_not_found":
        error_type = "source_resource_not_found"
        message = (
            f"{label} respondió, pero el recurso solicitado no existe "
            f"o no es accesible: {source['message']}"
        )
    else:
        error_type = "source_configuration_error"
        message = (
            f"La configuración de {label} no es válida: "
            f"{source['message']}"
        )

    return {
        "type": error_type,
        "message": message,
        "retryable": source["retryable"],
        "service": source["service"],
        "status_code": source.get("status_code"),
    }


class ProjectCatalog(dict):
    """
    Catálogo de una sola solicitud: proyectos y estado de cada fuente.

    Se construye en cada get_catalog() y no se guarda en el servicio, para
    que la disponibilidad de una petición no se mezcle con la de otra.
    Un catálogo parcial no acredita que un proyecto ausente no exista.
    """

    def __init__(self, projects=(), sources: dict | None = None):
        super().__init__(projects)
        self.sources = dict(sources or {})

    @property
    def partial(self) -> bool:
        return any(
            source["status"] != "available"
            for source in self.sources.values()
        )

    def failed_sources(self) -> dict[str, dict]:
        return {
            name: source
            for name, source in self.sources.items()
            if source["status"] != "available"
        }


def catalog_sources(catalog) -> dict[str, dict]:
    """Estado por fuente; un dict simple se considera completo."""
    return getattr(catalog, "sources", None) or {}

# ============================================================
# Normalización
# ============================================================

def normalize_project_key(
    name: str,
) -> str:
    """
    Convierte el nombre de un proyecto en una clave
    normalizada.

    Ejemplos:
        Proyecto Atlas -> atlas
        Proyecto Boreal -> boreal
        Proyecto Orión -> orion
    """

    text = name.strip().lower()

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
        r"^proyecto\s+",
        "",
        text,
    )

    text = re.sub(
        r"[^a-z0-9]+",
        "_",
        text,
    )

    return text.strip("_")

def extract_monday_project_domain(
    description: str | None,
) -> str | None:
    """
    Extrae la identidad lógica de un proyecto desde la
    descripción de un board de Monday.

    Convención:

        project-domain: <domain>

    La identidad del proyecto es independiente del nombre
    visible y del ID técnico del board.
    """

    if not description:
        return None

    match = re.search(
        r"(?:^|\n)\s*project-domain\s*:\s*([^\n\r]+)",
        description,
        flags=re.IGNORECASE,
    )

    if not match:
        return None

    raw_domain = match.group(1).strip()

    if not raw_domain:
        return None

    domain = normalize_project_key(
        raw_domain
    )

    return domain or None

def resolve_confluence_domain(
    document: dict,
    confluence_projects: dict[str, dict],
) -> str | None:
    """
    Determina a qué proyecto pertenece un documento de
    Confluence utilizando la jerarquía de páginas.

    La identidad del proyecto proviene del catálogo
    descubierto mediante labels project-<id>, no del
    título de las páginas.

    Si la página no pertenece a ningún proyecto conocido,
    devuelve None.
    """

    page_id = str(
        document["page_id"]
    )

    hierarchy_ids = {
        page_id,
    }

    for ancestor in document.get(
        "ancestors",
        [],
    ):
        ancestor_id = ancestor.get(
            "id"
        )

        if ancestor_id:
            hierarchy_ids.add(
                str(ancestor_id)
            )

    matches = []

    for (
        project_id,
        project,
    ) in confluence_projects.items():

        root_page_id = str(
            project["page_id"]
        )

        if root_page_id in hierarchy_ids:
            matches.append(
                project_id
            )

    if not matches:
        return None

    if len(matches) > 1:
        raise ValueError(
            "La página de Confluence pertenece a "
            "más de un proyecto del catálogo: "
            f"{matches}"
        )

    return matches[0]

# ============================================================
# Project Catalog
# ============================================================

class ProjectCatalogService:

    # --------------------------------------------------------
    # Confluence
    # --------------------------------------------------------

    def _discover_confluence_projects(
        self,
    ) -> dict[str, dict]:

        space = get_space()
        pages = search_project_pages()

        projects = {}

        for page in pages:

            page_id = str(page["id"])

            for label in page["labels"]:

                raw_key = label[len("project-"):]

                key = normalize_project_key(raw_key)

                if not key:
                    continue

                if key in projects:
                    raise CatalogConfigurationError(
                        "confluence",
                        "Más de una página de Confluence "
                        f"declara el dominio '{key}'.",
                    )

                projects[key] = {
                    "name": page.get("title") or key,
                    "page_id": page_id,
                    "space_id": str(space["id"]),
                    "space_key": space["key"],
                    "label": label,
                }

        return projects

    # --------------------------------------------------------
    # Monday
    # --------------------------------------------------------

    def _discover_monday_projects(
        self,
    ) -> dict[str, dict]:
        """
        Descubre proyectos en Monday mediante metadata
        declarada en la descripción del board.

        Convención:

            project-domain: <domain>

        El nombre visible y el ID técnico del board no
        determinan la identidad lógica del proyecto.
        """

        boards = get_boards()

        projects = {}

        for board in boards:

            domain = extract_monday_project_domain(
                board.get("description")
            )

            if not domain:
                continue

            if domain in projects:
                raise CatalogConfigurationError(
                    "monday",
                    "Más de un board de Monday declara "
                    f"el dominio '{domain}'.",
                )

            projects[domain] = {
                "name": (
                    board.get("name")
                    or domain
                ),
                "board_id": str(
                    board["id"]
                ),
                "state": board.get(
                    "state"
                ),
                "description": board.get(
                    "description"
                ),
            }

        return projects

    # --------------------------------------------------------
    # PostgreSQL / Schema Registry
    # --------------------------------------------------------

    def _discover_sql_projects(
        self,
    ) -> dict[str, dict]:
        """
        Obtiene los proyectos que tienen configuración
        semántica disponible para PostgreSQL.

        A diferencia de Confluence y Monday, esta fuente
        depende del Schema Registry configurado manualmente.
        """

        projects = {}

        for (
            domain,
            config,
        ) in SCHEMA_REGISTRY.items():

            projects[domain] = {
                "name": config["name"],
                "description": config[
                    "description"
                ],
                "tables": list(
                    config["tables"].keys()
                ),
                "entities": [
                    {"table": table, "description": definition.get("description", "")}
                    for table, definition in config["tables"].items()
                ],
            }

        return projects

    # --------------------------------------------------------
    # Catálogo consolidado
    # --------------------------------------------------------

    def get_catalog(
        self,
    ) -> dict[str, dict]:
        """
        Construye el catálogo consolidado de proyectos
        combinando Confluence, Monday y Schema Registry.
        """

        start_total = time.perf_counter()

        # ====================================================
        # Descubrir Confluence y Monday en paralelo.
        # No se utiliza caché: cada solicitud consulta
        # nuevamente las fuentes externas.
        # ====================================================

        def discover_with_timing(source_name, service, discover_fn):
            start = time.perf_counter()

            # Solo los fallos esperados de la fuente se conservan como
            # estado; los errores de programación se propagan.
            try:
                projects = discover_fn()
            except Exception as error:
                failure = classify_source_error(error)

                if failure is None:
                    raise

                logger.warning(
                    "[CATALOG] %s no consultable: status=%s retryable=%s",
                    source_name,
                    failure["status"],
                    failure["retryable"],
                )

                return {}, failure

            logger.warning(
                "[CATALOG] %s: %.2fs, proyectos=%d",
                source_name,
                time.perf_counter() - start,
                len(projects),
            )

            return projects, {
                "service": service,
                "status": "available",
                "message": None,
                "retryable": False,
                "status_code": None,
            }


        with ThreadPoolExecutor(max_workers=2) as executor:

            confluence_future = executor.submit(
                discover_with_timing,
                "Confluence",
                "confluence",
                self._discover_confluence_projects,
            )

            monday_future = executor.submit(
                discover_with_timing,
                "Monday",
                "monday",
                self._discover_monday_projects,
            )

            confluence_projects, confluence_status = confluence_future.result()
            monday_projects, monday_status = monday_future.result()

        def presence(found, source_status):
            # Una fuente fallida no acredita ausencia.
            if found is not None:
                return "detected"
            if source_status["status"] == "available":
                return "not_detected"
            return source_status["status"]

        start = time.perf_counter()
        sql_projects = self._discover_sql_projects()
        logger.warning(
            "[CATALOG] PostgreSQL Registry: %.2fs, proyectos=%d",
            time.perf_counter() - start,
            len(sql_projects),
        )

        project_keys = (
            set(confluence_projects)
            | set(monday_projects)
            | set(sql_projects)
        )

        catalog = {}

        for key in sorted(
            project_keys
        ):

            confluence = (
                confluence_projects.get(
                    key
                )
            )

            monday = (
                monday_projects.get(
                    key
                )
            )

            sql = (
                sql_projects.get(
                    key
                )
            )

            name = (
                (
                    confluence
                    or monday
                    or sql
                    or {}
                ).get(
                    "name",
                    key,
                )
            )

            catalog[key] = {
                "project_id": key,
                "name": name,

                # Descripción semántica del proyecto, cuando
                # está configurada en el Schema Registry.
                "description": (
                    sql.get("description")
                    if sql
                    else None
                ),

                "confluence": {
                    "status": presence(confluence, confluence_status),
                    "detected": (
                        confluence
                        is not None
                    ),
                    "page_id": (
                        confluence.get(
                            "page_id"
                        )
                        if confluence
                        else None
                    ),
                    "space_id": (
                        confluence.get(
                            "space_id"
                        )
                        if confluence
                        else None
                    ),
                },

                "monday": {
                    "status": presence(monday, monday_status),
                    "detected": (
                        monday
                        is not None
                    ),
                    "board_id": (
                        monday.get(
                            "board_id"
                        )
                        if monday
                        else None
                    ),
                    "state": (
                        monday.get(
                            "state"
                        )
                        if monday
                        else None
                    ),
                },

                "sql": {
                    "status": "configured" if sql else "not_configured",
                    "configured": (
                        sql
                        is not None
                    ),
                    "entities": sql.get("entities", []) if sql else [],
                    "tables": (
                        sql.get(
                            "tables",
                            [],
                        )
                        if sql
                        else []
                    ),
                },
            }

        logger.warning(
            "[CATALOG] TOTAL: %.2fs, dominios=%d",
            time.perf_counter() - start_total,
            len(catalog),
        )
                
        return ProjectCatalog(
            catalog,
            sources={
                "confluence": confluence_status,
                "monday": monday_status,
                "postgresql": {
                    "service": "postgresql",
                    "status": "available",
                    "message": None,
                    "retryable": False,
                    "status_code": None,
                },
            },
        )

        # --------------------------------------------------------
    # Consulta de proyectos y capacidades
    # --------------------------------------------------------

    def get_project(
        self,
        project_id: str,
    ) -> dict | None:
        """
        Obtiene un proyecto del catálogo utilizando
        su identificador normalizado.
        """

        project_key = normalize_project_key(
            project_id
        )

        catalog = self.get_catalog()

        return catalog.get(
            project_key
        )

    def project_exists(
        self,
        project_id: str,
    ) -> bool:
        """
        Indica si un proyecto existe en alguna de las
        fuentes conocidas por la plataforma.
        """

        return (
            self.get_project(
                project_id
            )
            is not None
        )

    def has_capability(
        self,
        project_id: str,
        capability: str,
    ) -> bool:
        """
        Indica si una capacidad está disponible para
        un proyecto.

        Capacidades soportadas:
        - confluence
        - monday
        - postgresql
        """

        project = self.get_project(
            project_id
        )

        if not project:
            return False

        if capability == "confluence":
            return project[
                "confluence"
            ][
                "detected"
            ]

        if capability == "monday":
            return project[
                "monday"
            ][
                "detected"
            ]

        if capability == "postgresql":
            return project[
                "sql"
            ][
                "configured"
            ]

        return False