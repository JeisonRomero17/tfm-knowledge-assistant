from sentence_transformers import SentenceTransformer


MODEL_NAME = "BAAI/bge-m3"
EMBEDDING_DIMENSION = 1024


class EmbeddingService:
    def __init__(self):
        print(
            f"Cargando modelo de embeddings: "
            f"{MODEL_NAME}"
        )

        self.model = SentenceTransformer(
            MODEL_NAME
        )

        print("Modelo de embeddings cargado.")

    def build_embedding_text(self, chunk):
        """
        Construye el texto utilizado exclusivamente para generar
        el embedding del chunk.

        El contenido original permanece intacto en chunk["text"].

        Para contenido enriquecido de Confluence se incorpora
        contexto estructural del attachment, como nombre de archivo,
        hoja, página, diapositiva o imagen.
        """

        parts = [
            f"Título: {chunk.get('page_title', '')}",
            f"Ruta: {chunk.get('path', '')}",
        ]

        section = chunk.get("section")

        if section:
            parts.append(
                f"Sección: {section}"
            )

        content_type = chunk.get(
            "content_type",
            "page_text",
        )

        metadata = (
            chunk.get("content_metadata")
            or {}
        )

        # ============================================================
        # Contexto de attachments
        # ============================================================

        if content_type in {
            "attachment_text",
            "visual_description",
        }:

            filename = metadata.get(
                "attachment_filename"
            )

            if filename:
                parts.append(
                    f"Archivo adjunto: {filename}"
                )

            media_type = metadata.get(
                "attachment_media_type"
            )

            if media_type:
                parts.append(
                    f"Tipo de archivo: {media_type}"
                )

            sheet_name = metadata.get(
                "sheet_name"
            )

            if sheet_name:
                parts.append(
                    f"Hoja: {sheet_name}"
                )

            page_number = metadata.get(
                "page_number"
            )

            if page_number is not None:
                parts.append(
                    f"Página del archivo: {page_number}"
                )

            slide_number = metadata.get(
                "slide_number"
            )

            if slide_number is not None:
                parts.append(
                    f"Diapositiva: {slide_number}"
                )

            image_index = metadata.get(
                "image_index"
            )

            if image_index is not None:
                parts.append(
                    f"Imagen: {image_index}"
                )

            shape_index = metadata.get(
                "shape_index"
            )

            if shape_index is not None:
                parts.append(
                    f"Elemento visual: {shape_index}"
                )

        # ============================================================
        # Tipo de contenido
        # ============================================================

        if content_type == "attachment_text":

            parts.append(
                "Tipo de contenido: "
                "texto extraído de archivo adjunto"
            )

        elif content_type == "visual_description":

            parts.append(
                "Tipo de contenido: "
                "descripción de contenido visual"
            )

        # ============================================================
        # Contenido original
        # ============================================================

        parts.append(
            f"Contenido:\n{chunk.get('text', '')}"
        )

        return "\n".join(parts)

    def embed_chunks(self, chunks):
        """
        Genera embeddings normalizados para una
        colección de chunks.
        """

        texts = [
            self.build_embedding_text(chunk)
            for chunk in chunks
        ]

        embeddings = self.model.encode(
            texts,
            normalize_embeddings=True,
            show_progress_bar=True,
        )

        return embeddings

    def embed_query(self, query):
        """
        Genera el embedding normalizado de una consulta.
        """

        embedding = self.model.encode(
            query,
            normalize_embeddings=True,
        )

        return embedding