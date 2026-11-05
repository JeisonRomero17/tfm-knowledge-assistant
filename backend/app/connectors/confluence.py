import os

import requests
from dotenv import load_dotenv
from backend.app.services.confluence_normalizer import (
    normalize_confluence_storage,
)

load_dotenv()


CONFLUENCE_BASE_URL = os.getenv("CONFLUENCE_BASE_URL")
CONFLUENCE_EMAIL = os.getenv("CONFLUENCE_EMAIL")
CONFLUENCE_API_TOKEN = os.getenv("CONFLUENCE_API_TOKEN")
CONFLUENCE_SPACE_KEY = os.getenv("CONFLUENCE_SPACE_KEY")
CONFLUENCE_TIMEOUT_SECONDS = 30


class ConfluenceExternalError(RuntimeError):
    """
    Error controlado producido al comunicarse con Confluence.
    """

    def __init__(
        self,
        message: str,
        retryable: bool,
        status_code: int | None = None,
    ):
        super().__init__(message)

        self.retryable = retryable
        self.status_code = status_code


class ConfluenceConfigurationError(RuntimeError):
    """
    La configuración local de Confluence no permite consultar la fuente.
    No es una caída del servicio: reintentar no la corrige.
    """


def validate_config():
    required = {
        "CONFLUENCE_BASE_URL": CONFLUENCE_BASE_URL,
        "CONFLUENCE_EMAIL": CONFLUENCE_EMAIL,
        "CONFLUENCE_API_TOKEN": CONFLUENCE_API_TOKEN,
        "CONFLUENCE_SPACE_KEY": CONFLUENCE_SPACE_KEY,
    }

    missing = [
        name
        for name, value in required.items()
        if not value
    ]

    if missing:
        raise ConfluenceConfigurationError(
            "Faltan variables de entorno: "
            + ", ".join(missing)
        )


def get_session():
    validate_config()

    session = requests.Session()

    session.auth = (
        CONFLUENCE_EMAIL,
        CONFLUENCE_API_TOKEN,
    )

    session.headers.update({
        "Accept": "application/json"
    })

    return session

def _request(
    session: requests.Session,
    method: str,
    url: str,
    **kwargs,
):
    """
    Ejecuta una llamada HTTP a Confluence aplicando timeout
    y clasificando los errores externos.
    """

    kwargs.setdefault(
        "timeout",
        CONFLUENCE_TIMEOUT_SECONDS,
    )

    try:
        response = session.request(
            method=method,
            url=url,
            **kwargs,
        )

        response.raise_for_status()

        return response

    except requests.Timeout as error:
        raise ConfluenceExternalError(
            message=(
                "Timeout al comunicarse con Confluence."
            ),
            retryable=True,
        ) from error

    except requests.ConnectionError as error:
        raise ConfluenceExternalError(
            message=(
                "Error de conexión con Confluence."
            ),
            retryable=True,
        ) from error

    except requests.HTTPError as error:
        status_code = (
            error.response.status_code
            if error.response is not None
            else None
        )

        retryable = (
            status_code == 429
            or (
                status_code is not None
                and 500 <= status_code <= 599
            )
        )

        raise ConfluenceExternalError(
            message=(
                "Error HTTP de Confluence"
                + (
                    f" ({status_code})."
                    if status_code is not None
                    else "."
                )
            ),
            retryable=retryable,
            status_code=status_code,
        ) from error

    except requests.RequestException as error:
        raise ConfluenceExternalError(
            message=(
                "Error inesperado de comunicación "
                "con Confluence."
            ),
            retryable=False,
        ) from error
    
def get_space():
    """
    Obtiene el espacio configurado utilizando su key.
    """

    session = get_session()

    url = (
        f"{CONFLUENCE_BASE_URL}"
        f"/wiki/api/v2/spaces"
    )

    response = _request(
        session=session,
        method="GET",
        url=url,
        params={
            "keys": CONFLUENCE_SPACE_KEY
        },
    )

    data = response.json()

    results = data.get("results", [])

    if not results:
        raise ConfluenceConfigurationError(
            f"No se encontró el espacio "
            f"{CONFLUENCE_SPACE_KEY}"
        )

    return results[0]

def get_pages(space_id):
    """
    Obtiene todas las páginas del espacio de Confluence.

    Sigue automáticamente la paginación de la API, por lo que
    no depende de una cantidad fija de páginas.
    """

    session = get_session()

    url = (
        f"{CONFLUENCE_BASE_URL}"
        f"/wiki/api/v2/spaces/{space_id}/pages"
    )

    params = {
        "limit": 100,
        "body-format": "storage",
    }

    pages = []

    while url:
        response = _request(
            session=session,
            method="GET",
            url=url,
            params=params,
        )

        data = response.json()

        pages.extend(data.get("results", []))

        next_link = (
            data
            .get("_links", {})
            .get("next")
        )

        if next_link:
            if next_link.startswith("http"):
                url = next_link
            else:
                url = (
                    f"{CONFLUENCE_BASE_URL}"
                    f"{next_link}"
                )

            # El next de Confluence ya contiene los parámetros
            # necesarios para continuar la paginación.
            params = None
        else:
            url = None

    return pages

def get_page_by_title(space_id, title):
    """
    Busca una página por su título dentro del espacio.
    """

    pages = get_pages(space_id)

    for page in pages:
        if page.get("title") == title:
            return page

    raise RuntimeError(
        f"No se encontró la página: {title}"
    )

def get_page_content(page_id):
    """
    Obtiene el contenido de una página en formato storage.
    """

    session = get_session()

    url = (
        f"{CONFLUENCE_BASE_URL}"
        f"/wiki/api/v2/pages/{page_id}"
    )

    response = _request(
        session=session,
        method="GET",
        url=url,
        params={
            "body-format": "storage"
        },
    )

    return response.json()

def get_page_ancestors(page_id):
    """
    Obtiene los ancestros de una página de Confluence.

    La lista permite reconstruir la ubicación jerárquica
    de la página dentro del espacio.
    """

    session = get_session()

    url = (
        f"{CONFLUENCE_BASE_URL}"
        f"/wiki/api/v2/pages/{page_id}/ancestors"
    )

    response = _request(
        session=session,
        method="GET",
        url=url,
        params={
            "limit": 100
        },
    )

    data = response.json()

    return data.get("results", [])

def extract_storage(page):
    """
    Extrae el contenido storage de una página obtenida
    mediante la API de Confluence.
    """

    return (
        page
        .get("body", {})
        .get("storage", {})
        .get("value", "")
    )

def build_page_path(ancestors, page_title):
    """
    Construye una representación textual de la jerarquía.
    """

    titles = [
        ancestor.get("title")
        for ancestor in ancestors
        if ancestor.get("title")
    ]

    titles.append(page_title)

    return " > ".join(titles)

def build_page_url(page):
    """
    Construye la URL navegable de una página de Confluence
    utilizando el enlace devuelto por la API.

    Soporta enlaces absolutos y rutas relativas,
    evitando duplicar el segmento /wiki.
    """

    webui = page.get("_links", {}).get("webui")

    if not webui:
        return None

    # Si Confluence devuelve una URL absoluta,
    # la conservamos directamente.
    if webui.startswith(("https://", "http://")):
        return webui

    # Normalizamos la URL base y la ruta relativa.
    base_url = CONFLUENCE_BASE_URL.rstrip("/")
    relative_path = "/" + webui.lstrip("/")

    # Las rutas navegables de Confluence Cloud
    # deben incluir el contexto /wiki.
    if not relative_path.startswith("/wiki/"):
        relative_path = "/wiki" + relative_path

    return base_url + relative_path

def get_page_labels(page_id):
    """
    Obtiene dinámicamente las etiquetas asociadas
    a una página de Confluence.
    """

    validate_config()

    session = get_session()

    url = (
        f"{CONFLUENCE_BASE_URL.rstrip('/')}"
        f"/wiki/api/v2/pages/{page_id}/labels"
    )

    labels = []

    while url:
        response = _request(
            session=session,
            method="GET",
            url=url,
            params={
                "limit": 100
            },
        )

        data = response.json()

        for label in data.get("results", []):
            name = label.get("name")

            if name:
                labels.append(name)

        next_url = (
            data.get("_links", {})
            .get("next")
        )

        if next_url:
            if next_url.startswith("http"):
                url = next_url
            else:
                url = (
                    f"{CONFLUENCE_BASE_URL.rstrip('/')}"
                    f"{next_url}"
                )
        else:
            url = None

    return labels

def search_project_pages() -> list[dict]:
    """
    Busca páginas raíz de proyectos en Confluence mediante CQL.

    Convención:
        project-<domain>

    Devuelve páginas con sus etiquetas, conservando
    paginación y manejo de errores del conector.
    """

    session = get_session()

    url = (
        f"{CONFLUENCE_BASE_URL.rstrip('/')}"
        "/wiki/rest/api/search"
    )

    # CQL admite búsquedas de etiquetas, pero no asumimos
    # que exista un operador de prefijo para label.
    # Buscamos páginas etiquetadas mediante una consulta
    # CQL más amplia y luego filtramos localmente.
    #
    # IMPORTANTE: esta consulta debe validarse contra
    # la API real antes de sustituir el descubrimiento.
    cql = (
        f'space = "{CONFLUENCE_SPACE_KEY}" '
        'AND type = page'
    )

    results = []
    start = 0
    limit = 100

    while True:

        response = _request(
            session=session,
            method="GET",
            url=url,
            params={
                "cql": cql,
                "start": start,
                "limit": limit,
                "expand": "content.metadata.labels",
            },
        )

        data = response.json()

        page_results = data.get(
            "results",
            [],
        )

        for result in page_results:

            content = result.get(
                "content",
                {},
            )

            labels_data = (
                content
                .get("metadata", {})
                .get("labels", {})
            )

            labels = [
                label.get("name", "")
                for label in labels_data.get(
                    "results",
                    [],
                )
            ]

            project_labels = [
                label
                for label in labels
                if label.lower().startswith("project-")
            ]

            if not project_labels:
                continue

            results.append({
                "id": str(content["id"]),
                "title": content.get("title"),
                "labels": project_labels,
            })

        if len(page_results) < limit:
            break

        start += len(page_results)

    return results

def get_page_attachments(page_id):
    """
    Obtiene dinámicamente todos los archivos adjuntos
    asociados a una página de Confluence.

    Sigue automáticamente la paginación de la API.
    """

    session = get_session()

    url = (
        f"{CONFLUENCE_BASE_URL.rstrip('/')}"
        f"/wiki/api/v2/pages/{page_id}/attachments"
    )

    attachments = []

    params = {
        "limit": 100,
    }

    while url:
        response = _request(
            session=session,
            method="GET",
            url=url,
            params=params,
        )

        data = response.json()

        attachments.extend(
            data.get("results", [])
        )

        next_url = (
            data
            .get("_links", {})
            .get("next")
        )

        if next_url:
            if next_url.startswith("http"):
                url = next_url
            else:
                url = (
                    f"{CONFLUENCE_BASE_URL.rstrip('/')}"
                    f"{next_url}"
                )

            # El enlace next ya contiene los parámetros
            # necesarios para continuar.
            params = None

        else:
            url = None

    return attachments

def download_attachment(attachment_id: str) -> bytes:
    """
    Descarga el contenido binario de un attachment de Confluence.

    Primero consulta la metadata del attachment para obtener
    su URL oficial de descarga y luego descarga los bytes.
    """

    session = get_session()

    metadata_url = (
        f"{CONFLUENCE_BASE_URL.rstrip('/')}"
        f"/wiki/api/v2/attachments/{attachment_id}"
    )

    response = _request(
        session=session,
        method="GET",
        url=metadata_url,
    )

    attachment = response.json()

    download_link = (
        attachment
        .get("_links", {})
        .get("download")
    )

    if not download_link:
        raise RuntimeError(
            f"El attachment {attachment_id} "
            "no contiene _links.download."
        )

    if download_link.startswith("http"):
        download_url = download_link

    elif download_link.startswith("/wiki/"):
        download_url = (
            f"{CONFLUENCE_BASE_URL.rstrip('/')}"
            f"{download_link}"
        )

    else:
        download_url = (
            f"{CONFLUENCE_BASE_URL.rstrip('/')}"
            f"/wiki"
            f"{download_link}"
        )

    response = _request(
        session=session,
        method="GET",
        url=download_url,
    )

    return response.content

if __name__ == "__main__":
    space = get_space()

    print("Conexión exitosa con Confluence")
    print("-------------------------------")
    print(f"ID:     {space['id']}")
    print(f"Key:    {space['key']}")
    print(f"Nombre: {space['name']}")

    print("\nBuscando página...")

    page = get_page_by_title(
        space["id"],
        "Atlas - Gestión de facturas rechazadas"
    )

    print("\nPágina encontrada")
    print("-------------------------------")
    print(f"ID:     {page['id']}")
    print(f"Título: {page['title']}")

    content = get_page_content(page["id"])

    print("\nContenido recibido desde Confluence")
    print("-----------------------------------")

    storage = (
        content
        .get("body", {})
        .get("storage", {})
        .get("value", "")
    )

    print(storage)

    print("\nContenido normalizado")
    print("-----------------------------------")

    normalized = normalize_confluence_storage(storage)

    print(normalized)