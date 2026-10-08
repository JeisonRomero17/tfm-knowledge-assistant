from backend.app.connectors.confluence import (
    get_page_attachments,
    download_attachment,
)

from backend.app.services.attachment_extraction_service import (
    AttachmentExtractionService,
    UnsupportedAttachmentTypeError,
)

from backend.app.services.attachment_visual_service import (
    AttachmentVisualService,
)

from backend.app.services.image_normalization_service import (
    ImageNormalizationService,
)

from backend.app.services.image_analysis_service import (
    ImageAnalysisService,
)

from backend.app.services.chunker import (
    chunk_document,
    chunk_attachment_unit,
)


class ConfluenceContentService:

    def __init__(self):
        self.attachment_extraction_service = (
            AttachmentExtractionService()
        )

        self.attachment_visual_service = (
            AttachmentVisualService()
        )

        self.image_normalization_service = (
            ImageNormalizationService()
        )

        self.image_analysis_service = (
            ImageAnalysisService()
        )

    def build_chunks(
        self,
        document: dict,
    ) -> list[dict]:
        """
        Construye todos los chunks indexables asociados
        a una página de Confluence.

        Incluye:
        - texto de la propia página;
        - texto extraído de attachments;
        - descripciones de visuales contenidos en attachments;
        - attachments que son directamente imágenes.
        """

        chunks = []

        # ========================================================
        # 1. Texto de la página
        # ========================================================

        chunks.extend(
            chunk_document(document)
        )

        page_id = str(
            document["page_id"]
        )

        # ========================================================
        # 2. Attachments de la página
        # ========================================================

        attachments = get_page_attachments(
            page_id
        )

        unit_index = 0

        for attachment in attachments:

            attachment_id = str(
                attachment["id"]
            )

            filename = (
                attachment.get("title")
                or attachment_id
            )

            media_type = (
                attachment.get("mediaType")
                or attachment.get("media_type")
                or "application/octet-stream"
            )

            content = download_attachment(
                attachment_id
            )

            attachment_info = {
                "id": attachment_id,
                "title": filename,
                "media_type": media_type,
            }

            # ====================================================
            # 3. Attachment que es directamente una imagen
            # ====================================================

            if media_type.startswith("image/"):

                visual_unit = (
                    self._analyze_visual(
                        content=content,
                        media_type=media_type,
                        filename=filename,
                        location={
                            "image_index": 1,
                            "direct_attachment": True,
                        },
                    )
                )

                visual_chunks = (
                    chunk_attachment_unit(
                        document=document,
                        attachment=attachment_info,
                        unit=visual_unit,
                        unit_index=unit_index,
                    )
                )

                chunks.extend(
                    visual_chunks
                )

                unit_index += 1

                continue

            # ====================================================
            # 4. Texto extraído del attachment
            # ====================================================

            try:
                text_units = (
                    self.attachment_extraction_service.extract(
                        content=content,
                        media_type=media_type,
                        filename=filename,
                    )
                )

            except UnsupportedAttachmentTypeError:
                text_units = []

            for text_unit in text_units:

                text_unit = {
                    "text": text_unit["text"],
                    "metadata": {
                        **text_unit.get(
                            "metadata",
                            {},
                        ),
                        "content_type": (
                            "attachment_text"
                        ),
                    },
                }

                text_chunks = (
                    chunk_attachment_unit(
                        document=document,
                        attachment=attachment_info,
                        unit=text_unit,
                        unit_index=unit_index,
                    )
                )

                chunks.extend(
                    text_chunks
                )

                unit_index += 1

            # ====================================================
            # 5. Visuales contenidos dentro del attachment
            # ====================================================

            visuals = (
                self.attachment_visual_service.discover(
                    content=content,
                    filename=filename,
                )
            )

            for visual in visuals:

                visual_unit = (
                    self._analyze_visual(
                        content=visual["bytes"],
                        media_type=visual["media_type"],
                        filename=filename,
                        location=visual.get(
                            "location",
                            {},
                        ),
                    )
                )

                visual_chunks = (
                    chunk_attachment_unit(
                        document=document,
                        attachment=attachment_info,
                        unit=visual_unit,
                        unit_index=unit_index,
                    )
                )

                chunks.extend(
                    visual_chunks
                )

                unit_index += 1

        return chunks

    def _analyze_visual(
        self,
        content: bytes,
        media_type: str,
        filename: str,
        location: dict,
    ) -> dict:
        """
        Normaliza una imagen y genera su representación
        textual para recuperación RAG.
        """

        (
            normalized_content,
            normalized_media_type,
        ) = self.image_normalization_service.normalize(
            content=content,
            media_type=media_type,
        )

        result = (
            self.image_analysis_service.analyze(
                content=normalized_content,
                media_type=normalized_media_type,
                filename=filename,
            )
        )

        return {
            "text": result["text"],
            "metadata": {
                "content_type": (
                    "visual_description"
                ),
                **location,
                "original_media_type": media_type,
                "normalized_media_type": (
                    normalized_media_type
                ),
                "analysis_model": (
                    result.get(
                        "metadata",
                        {},
                    ).get("model")
                ),
            },
        }