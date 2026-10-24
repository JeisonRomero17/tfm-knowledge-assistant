"""Errores públicos de OpenAI: nunca publicar el cuerpo ni str(exception)."""
from openai import APIError, APIConnectionError, APITimeoutError

def classify_openai_error(error: Exception) -> dict | None:
    if not isinstance(error, APIError):
        return None
    status = getattr(error, "status_code", None)
    body = getattr(error, "body", None)
    body = body if isinstance(body, dict) else {}
    nested = body.get("error")
    if isinstance(nested, dict):
        body = nested
    code = body.get("code") or getattr(error, "code", None)
    kind = body.get("type") or getattr(error, "type", None)
    reason = "provider_error"
    retryable = False
    message = "OpenAI no pudo procesar la solicitud."
    if status == 429 and (code in {"credit_balance_exhausted", "insufficient_quota"} or kind == "insufficient_quota"):
        reason = "insufficient_quota"
        message = "OpenAI no tiene créditos o cuota disponibles. Revisa la facturación antes de repetir la consulta."
    elif status == 429:
        reason = "rate_limit"
        retryable = True
        message = "OpenAI ha limitado temporalmente las solicitudes. Inténtalo de nuevo más tarde."
    elif isinstance(error, APITimeoutError):
        reason = "timeout"
        retryable = True
        message = "OpenAI no respondió a tiempo. Inténtalo de nuevo."
    elif isinstance(error, APIConnectionError):
        reason = "connection_error"
        retryable = True
        message = "No se pudo conectar con OpenAI. Inténtalo de nuevo."
    elif status in (401, 403):
        reason = "authentication_error" if status == 401 else "permission_denied"
        message = "La configuración de acceso a OpenAI no permite completar la consulta. Revisa las credenciales y los permisos."
    elif isinstance(status, int) and status >= 500:
        reason = "service_unavailable"
        retryable = True
        message = "OpenAI no está disponible temporalmente. Inténtalo de nuevo más tarde."
    return {"type": "external_service_error", "message": message,
            "retryable": retryable, "service": "openai",
            "status_code": status, "code": reason}
