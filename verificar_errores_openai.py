"""Regresión acumulada. Excepciones SDK reales, servicios simulados, sin red."""
from verificar_decoradores_plan import *
import httpx
import time
import openai
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend.app.api.query import router
from backend.app.services.openai_error_service import classify_openai_error
from verificar_limites_sql import sql_service, query as structured_query
from verificar_evidencia_sintesis import service as synthesis_service, generation, monday
from verificar_aclaraciones import InvalidClarificationReply

SECRET="sk-PRIVATE prompt-interno"
def provider_error(status=429, code="credit_balance_exhausted", kind="insufficient_quota"):
    cls={429:openai.RateLimitError,401:openai.AuthenticationError,
         403:openai.PermissionDeniedError,500:openai.InternalServerError}.get(status,openai.BadRequestError)
    return cls(SECRET,response=httpx.Response(status,request=httpx.Request("POST","https://example.invalid")),
               body={"error":{"code":code,"type":kind,"message":SECRET}})

def endpoint(error, conversation="conv"):
    app=FastAPI();app.include_router(router)
    app.state.orchestrator=SimpleNamespace(ask=Mock(side_effect=error))
    payload={"question":"Cuenta casos"}
    if conversation:payload["conversation_id"]=conversation
    with TestClient(app,raise_server_exceptions=False) as client:
        return client.post("/api/query",json=payload)

class OpenAIErrorTests(unittest.TestCase):
    def test_quota_is_non_retryable_sanitized(self):
        result=classify_openai_error(provider_error())
        self.assertEqual(result["code"],"insufficient_quota")
        self.assertFalse(result["retryable"]);self.assertNotIn(SECRET,str(result))
    def test_flat_sdk_body_is_supported(self):
        exc=provider_error();exc.body={"code":"credit_balance_exhausted"}
        self.assertEqual(classify_openai_error(exc)["code"],"insufficient_quota")
    def test_quota_by_type_is_supported(self):
        self.assertEqual(classify_openai_error(provider_error(code=None))["code"],"insufficient_quota")
    def test_rate_limit_is_distinct_and_retryable(self):
        result=classify_openai_error(provider_error(code="rate_limit_exceeded",kind="rate_limit"))
        self.assertEqual(result["code"],"rate_limit");self.assertTrue(result["retryable"])
    def test_auth_and_permissions_are_not_retryable(self):
        for status,code in [(401,"authentication_error"),(403,"permission_denied")]:
            with self.subTest(status=status):
                result=classify_openai_error(provider_error(status))
                self.assertEqual(result["code"],code);self.assertFalse(result["retryable"])
    def test_server_failure_is_retryable(self):
        result=classify_openai_error(provider_error(500))
        self.assertTrue(result["retryable"]);self.assertEqual(result["code"],"service_unavailable")
    def test_timeout_is_distinct_from_connection_failure(self):
        request=httpx.Request("POST","https://example.invalid")
        for exc,code in [(openai.APITimeoutError(request=request),"timeout"),
                         (openai.APIConnectionError(request=request),"connection_error")]:
            with self.subTest(code=code):
                result=classify_openai_error(exc)
                self.assertEqual(result["code"],code);self.assertTrue(result["retryable"])
    def test_bad_request_does_not_claim_retry_will_help(self):
        self.assertFalse(classify_openai_error(provider_error(400))["retryable"])
    def test_unknown_exceptions_are_not_provider_errors(self):
        self.assertIsNone(classify_openai_error(ValueError("credit_balance_exhausted")))
    def test_endpoint_returns_standard_failed_envelope(self):
        response=endpoint(provider_error());self.assertEqual(response.status_code,200)
        result=response.json();QueryResponse.model_validate(result)
        self.assertEqual(result["status"],"failed")
        self.assertEqual(result["conversation_id"],"conv")
        self.assertEqual(result["sources"],[]);self.assertIsNone(result["answer"])
        self.assertIsNone(result["evidence_sufficient"]);self.assertNotIn(SECRET,response.text)
    def test_endpoint_assigns_conversation_when_absent(self):
        from uuid import UUID
        UUID(endpoint(provider_error(),None).json()["conversation_id"])
    def test_unknown_exception_preserves_http_500(self):
        self.assertEqual(endpoint(RuntimeError("bug")).status_code,500)
    def test_invalid_clarification_preserves_http_409(self):
        self.assertEqual(endpoint(InvalidClarificationReply("Respuesta inválida")).status_code,409)
    def test_tool_failure_is_classified_without_raw_provider_body(self):
        obj=O["OrchestratorService"].__new__(O["OrchestratorService"])
        obj._execute_step=Mock(side_effect=provider_error())
        step=SimpleNamespace(preparation_error=None)
        result=obj._execute_step_safely(step,None)
        self.assertEqual(result["error"]["code"],"insufficient_quota")
        self.assertNotIn(SECRET,str(result))
    def test_sql_review_provider_failure_does_not_trigger_sql_repair(self):
        from backend.app.models.sql_models import SQLGenerationResult
        gen=SQLGenerationResult(answerable=True,sql="",tables_used=["support.cases"],
              explanation="Lista",structured_query=structured_query(limit=3))
        obj,execute,review=sql_service(gen,provider_error())
        with self.assertRaises(openai.RateLimitError):obj.ask("Lista casos","cobalto")
        obj.text_to_sql.repair.assert_not_called();execute.assert_not_called()
    def test_synthesis_repair_preserves_provider_exception(self):
        obj=synthesis_service(generation(["inventado"]),provider_error())
        with self.assertRaises(openai.RateLimitError):obj.synthesize("Cuenta",monday())
        self.assertEqual(obj.client.responses.parse.call_count,2)
    def test_metadata_fallback_does_not_hide_provider_failure(self):
        from verificar_aclaraciones import P
        from verificar_metadata_monday import CATALOG, TECHNICAL
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=provider_error())))
        with self.assertRaises(openai.RateLimitError):
            P["deferred_monday_metadata_catalog"](client,"mock","Consulta",{},TECHNICAL,CATALOG)
        self.assertEqual(client.responses.parse.call_count,1)
    def test_failed_tool_provider_error_survives_public_response(self):
        obj=O["OrchestratorService"].__new__(O["OrchestratorService"])
        obj._build_dependency_context=Mock(return_value=None)
        obj._execute_step=Mock(side_effect=provider_error())
        obj.synthesis_service=SimpleNamespace(synthesize=Mock())
        proposed=plan(steps=[{"step_id":"s","tool":"sql_query","domain":"cobalto","query":"Cuenta"}])
        result=obj._execute_validated_plan("Cuenta",proposed,{},{"valid":True},{},time.perf_counter())
        QueryResponse.model_validate(result)
        self.assertEqual(result["status"],"failed")
        self.assertEqual(result["error"]["type"],"external_service_error")
        self.assertEqual(result["error"]["details"][0]["code"],"insufficient_quota")
        obj.synthesis_service.synthesize.assert_not_called()
        self.assertNotIn(SECRET,str(result))
    def test_initial_synthesis_preserves_provider_exception(self):
        obj=synthesis_service(provider_error())
        with self.assertRaises(openai.RateLimitError):obj.synthesize("Cuenta",monday())
        self.assertEqual(obj.client.responses.parse.call_count,1)

if __name__=="__main__":unittest.main(verbosity=2)
