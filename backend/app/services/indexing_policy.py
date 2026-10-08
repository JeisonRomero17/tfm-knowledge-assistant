EXCLUDED_LABEL = "rag-exclude"


def is_indexable(document):
    """
    Determina si un documento debe formar parte
    del índice documental utilizado por el RAG.

    Por defecto, una página actual con contenido
    es indexable.

    La organización puede excluir explícitamente
    una página mediante la etiqueta 'rag-exclude'.
    """

    content = document.get(
        "content",
        "",
    )

    # No indexar páginas sin contenido.
    if not content.strip():
        return False

    # Solo indexar páginas vigentes.
    if document.get("status") != "current":
        return False

    # Obtener y normalizar las etiquetas.
    labels = document.get(
        "labels",
        [],
    )

    normalized_labels = {
        label.strip().lower()
        for label in labels
        if label
    }

    # Permitir exclusión explícita por configuración
    # de la propia fuente documental.
    if EXCLUDED_LABEL in normalized_labels:
        return False

    return True