"""Cierre previo a las mediciones: texto de Q4, configuración de modelos y sesión SQL en UTC (sin red ni LLM)."""
from verificar_propagacion_null_intervalo import *

import ast
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dotenv.main import DotEnv

from backend.app.core import llm_config

VALIDATED = dict(llm_config.VALIDATED_ENV)


class CierreQ4PromptTests(unittest.TestCase):
    SOURCE = Path('backend/app/services/sql_semantic_validator_service.py').read_text(encoding='utf-8')

    def test_obsolete_refutation_is_gone(self):
        self.assertNotIn('missing_not_excluded', self.SOURCE)
        self.assertNotIn('null_propagation verificada) y', self.SOURCE)

    def test_current_refutation_sentence_remains(self):
        self.assertIn('(identity_merge\nde una clave verificada) y registra cada contradicción; las demás bloquean.', self.SOURCE)
        self.assertIn('def _identity_proof', self.SOURCE)


class ConfiguracionModelosTests(unittest.TestCase):
    def config(self, **env):
        return llm_config.effective_configuration(env)

    def test_no_variables_is_default_and_not_validated(self):
        result = self.config()
        self.assertEqual((result['profile'], result['validated'], result['problems']), ('default', False, []))
        self.assertTrue(all(s['model'] == llm_config.DEFAULT_MODEL and s['model_origin'] == 'predeterminado'
                            for s in result['stages'].values()))

    def test_explicit_default_is_accepted(self):
        result = self.config(LLM_PROFILE='default')
        self.assertEqual((result['profile'], result['problems']), ('default', []))

    def test_explicit_default_with_variables_stops(self):
        self.assertTrue(self.config(LLM_PROFILE='default', SYNTHESIS_MODEL='x')['problems'])

    def test_eight_validated_values_without_profile(self):
        result = self.config(**VALIDATED)
        self.assertEqual((result['profile'], result['validated'], result['problems']), ('validated', True, []))

    def test_validated_profile_reports_names_of_missing_and_different(self):
        env = {**VALIDATED, 'LLM_PROFILE': 'validated', 'SYNTHESIS_MODEL': 'otro'}
        del env['SQL_GENERATION_EFFORT']
        problem = ' '.join(self.config(**env)['problems'])
        self.assertIn('SQL_GENERATION_EFFORT', problem)
        self.assertIn('SYNTHESIS_MODEL', problem)
        self.assertNotIn('otro', problem)

    def test_partial_without_profile_stops(self):
        self.assertTrue(self.config(SYNTHESIS_MODEL='gpt-6.1-sol', SYNTHESIS_EFFORT='medium')['problems'])

    def test_different_complete_set_without_profile_stops(self):
        self.assertTrue(self.config(**{**VALIDATED, 'SYNTHESIS_EFFORT': 'high'})['problems'])

    def test_custom_keeps_intentional_defaults_and_shows_origin(self):
        result = self.config(LLM_PROFILE='custom', SYNTHESIS_MODEL='gpt-6.1-sol', SYNTHESIS_EFFORT='high')
        self.assertEqual(result['problems'], [])
        self.assertFalse(result['validated'])
        self.assertEqual(result['stages']['synthesis'], {'model': 'gpt-6.1-sol', 'model_origin': 'variable',
                                                         'effort': 'high', 'effort_origin': 'variable'})
        self.assertEqual(result['stages']['check']['model_origin'], 'predeterminado')

    def test_custom_effort_without_model_stops(self):
        self.assertTrue(self.config(LLM_PROFILE='custom', SYNTHESIS_EFFORT='high')['problems'])

    def test_invalid_effort_stops_in_every_profile(self):
        for profile in ('custom', None):
            env = {'SYNTHESIS_MODEL': 'x', 'SYNTHESIS_EFFORT': 'alto'}
            if profile:
                env['LLM_PROFILE'] = profile
            self.assertTrue(any('SYNTHESIS_EFFORT no válido' in p for p in self.config(**env)['problems']))

    def test_unknown_profile_stops(self):
        self.assertTrue(self.config(LLM_PROFILE='produccion')['problems'])

    def test_empty_values_count_as_absent(self):
        self.assertEqual(self.config(SYNTHESIS_MODEL='', SYNTHESIS_EFFORT=' ')['profile'], 'default')

    def test_announce_logs_then_stops(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(llm_config.LLMConfigurationError):
            llm_config.announce_configuration({'SYNTHESIS_MODEL': 'x'})
        self.assertTrue(output.getvalue().startswith('[LLM CONFIG] {'))

    def test_log_never_contains_credentials(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            llm_config.announce_configuration({**VALIDATED, 'OPENAI_API_KEY': 'sk-secreto-prueba',
                                               'POSTGRES_PASSWORD': 'clave-prueba'})
        self.assertNotIn('secreto', output.getvalue())
        self.assertNotIn('clave-prueba', output.getvalue())

    def test_env_file_route_and_process_precedence(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'prueba.env'
            path.write_text('\n'.join(f'{k}={v}' for k, v in VALIDATED.items()) + '\n', encoding='utf-8')
            clean = {k: v for k, v in os.environ.items() if k not in VALIDATED and k != 'LLM_PROFILE'}
            with patch.dict(os.environ, clean, clear=True):
                DotEnv(path, override=False).set_as_environment_variables()  # lo que hace load_dotenv; run_offline la anula
                self.assertTrue(llm_config.effective_configuration()['validated'])
                self.assertEqual(llm_config.request_options('check'),
                                 {'model': 'gpt-6.1-sol', 'reasoning': {'effort': 'medium'}})
            with patch.dict(os.environ, {**clean, 'SYNTHESIS_EFFORT': 'high'}, clear=True):
                DotEnv(path, override=False).set_as_environment_variables()  # lo que hace load_dotenv; run_offline la anula
                self.assertEqual(llm_config.documentary_model('synthesis'), ('gpt-6.1-sol', 'high'))

    def test_request_options_are_unchanged_without_variables(self):
        clean = {k: v for k, v in os.environ.items() if k not in VALIDATED}
        with patch.dict(os.environ, clean, clear=True):
            self.assertEqual(llm_config.request_options('synthesis'), {'model': 'gpt-5.4-mini'})

    def test_startup_checks_before_loading_models(self):
        tree = ast.parse(Path('backend/main.py').read_text(encoding='utf-8'))
        lifespan = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == 'lifespan')
        calls = [n.value.func.id for n in lifespan.body if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                 and isinstance(n.value.func, ast.Name)]
        self.assertEqual(calls[0], 'announce_configuration')
        source = Path('backend/main.py').read_text(encoding='utf-8')
        self.assertLess(source.index('announce_configuration()'), source.index('orchestrator = OrchestratorService()'))

    def test_fixed_stage_report_matches_services(self):
        services = 'backend/app/services/'
        self.assertIn('self.model = "gpt-5.4-mini"', Path(services + 'planner_service.py').read_text(encoding='utf-8'))
        self.assertIn('SYNTHESIS_MODEL = "gpt-5.4-mini"', Path(services + 'synthesis_service.py').read_text(encoding='utf-8'))
        self.assertIn('self.model = "gpt-5.4-mini"', Path(services + 'text_to_sql_service.py').read_text(encoding='utf-8'))
        self.assertEqual(set(llm_config.FIXED_STAGES.values()), {llm_config.DEFAULT_MODEL})

    def test_env_example_documents_every_variable_without_secrets(self):
        text = Path('.env.example').read_text(encoding='utf-8')
        for name, value in VALIDATED.items():
            self.assertIn(f'{name}={value}', text)
        self.assertIn('LLM_PROFILE=validated', text)
        for line in text.splitlines():
            if line.startswith(('OPENAI_API_KEY=', 'CONFLUENCE_API_TOKEN=', 'MONDAY_API_TOKEN=', 'POSTGRES_PASSWORD=')):
                self.assertNotRegex(line.split('=', 1)[1], r'^(sk-|ATATT|eyJ)')


if __name__ == '__main__':
    unittest.main(verbosity=1)
