import base64
import os

from openai import OpenAI


DEFAULT_VISION_MODEL = "gpt-5.4-mini"


class ImageAnalysisService:

    def __init__(
        self,
        model: str = DEFAULT_VISION_MODEL,
    ):
        self.model = model
        self.client = OpenAI(
            api_key=os.getenv(
                "OPENAI_API_KEY"
            )
        )

    def analyze(
        self,
        content: bytes,
        media_type: str,
        filename: str,
    ) -> dict:

        if not media_type.startswith(
            "image/"
        ):
            raise ValueError(
                f"{filename} no es una imagen: "
                f"{media_type}"
            )

        encoded = base64.b64encode(
            content
        ).decode("utf-8")

        data_url = (
            f"data:{media_type};"
            f"base64,{encoded}"
        )

        response = (
            self.client.responses.create(
                model=self.model,
                input=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_text",
                                "text": (
                                    "Analiza esta imagen como "
                                    "contenido de conocimiento "
                                    "corporativo.\n\n"
                                    "Genera una representación "
                                    "textual útil para un sistema "
                                    "RAG.\n\n"
                                    "Incluye únicamente información "
                                    "visible o razonablemente "
                                    "derivable de la imagen:\n"
                                    "- texto visible relevante;\n"
                                    "- componentes o entidades;\n"
                                    "- relaciones entre componentes;\n"
                                    "- pasos o dirección de flujos;\n"
                                    "- cifras, estados y etiquetas;\n"
                                    "- información de tablas o "
                                    "gráficos;\n"
                                    "- significado de diagramas "
                                    "cuando sea observable.\n\n"
                                    "Ignora elementos puramente "
                                    "decorativos cuando no aporten "
                                    "información.\n\n"
                                    "No inventes nombres, relaciones "
                                    "ni datos que no puedan observarse "
                                    "en la imagen.\n\n"
                                    "Responde exclusivamente en "
                                    "español. No utilices palabras "
                                    "ni caracteres de otros idiomas, "
                                    "excepto nombres propios, siglas, "
                                    "marcas o texto que aparezca "
                                    "literalmente en la imagen.\n\n"
                                    "Responde únicamente en texto plano."
                                ),
                            },
                            {
                                "type": "input_image",
                                "image_url": data_url,
                                "detail": "high",
                            },
                        ],
                    }
                ],
            )
        )

        text = (
            response.output_text
            or ""
        ).strip()

        return {
            "text": text,
            "metadata": {
                "filename": filename,
                "media_type": media_type,
                "analysis_type": (
                    "visual_description"
                ),
                "model": self.model,
            },
        }