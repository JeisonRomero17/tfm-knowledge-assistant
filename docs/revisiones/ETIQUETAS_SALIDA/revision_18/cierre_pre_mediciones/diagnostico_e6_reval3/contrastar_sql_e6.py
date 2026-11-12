"""Contraste en solo lectura de los SQL de E6 de la tercera revalidación con la referencia independiente v6 y los contraejemplos.

Sin LLM ni llamadas de pago. Reutiliza sin cambios las herramientas de la base:
- matriz de 30 casos (revision_14/herramientas/comparar_sql_ejecutado.py), con los datos actuales frente a la referencia v6;
- 7 complementos e identidad (revision_15/herramientas/complementos_identidad.py);
- 15 contraejemplos de E2 con la sesión en UTC, la del ejecutor;
- el ejecutor real (READ ONLY, rollback) en UTC y con la conexión iniciada en America/Lima.
Todas las herramientas abren conexiones de solo lectura y deshacen al terminar: no escriben en la base.

Los SQL se leen de `sql/` (copiados tal cual de `[SQL CANDIDATE]` del log de R1 y de `sql_original.sql` de R3, el SQL sin la proyección del evaluador) y se comprueban
contra su SHA-256 de candidato registrado en el log, para que el contraste sea del texto exacto que se revisó.
Uso, desde prototype/: python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script>
"""
import hashlib
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
EVALUADOR = HERE.parent.parent / 'integracion' / 'evaluador_e6'
# Identificador de candidato registrado en el log (sql_candidate: SHA-256 del texto revisado). R3 se ejecutó sin reparación.
SQLS = {'R1_original': 'sql-9db44fb9291875e1', 'R1_reparado': 'sql-c62a0a5cd83fc60d', 'R3_ejecutado': 'sql-5655da5e6ea821aa'}
# Columnas del resultado: las de la proyección de cada SQL (R1 no llegó a ejecutarse en la batería).
COLUMNS = {'R1_original': ['agente_asignado', 'casos_sla_incumplido'], 'R1_reparado': ['agente_asignado', 'casos_sla_incumplido'],
           'R3_ejecutado': ['nombre_agente', 'casos_sla_incumplido']}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    from backend.app.repositories.vector_repository import POSTGRES_DB, POSTGRES_PORT
    cab = load('cableado_e6', EVALUADOR / 'cableado.py')
    ev, rv = cab.evaluador, cab.cargar()
    e3 = rv.e3
    reference = rv.e6_reference_by_label()
    report = {'base': {'puerto': POSTGRES_PORT, 'nombre': POSTGRES_DB}, 'referencia_independiente': reference, 'sql': {}}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for name, candidate in SQLS.items():
            raw = (HERE / 'sql' / f'{name}.sql').read_text(encoding='utf-8')
            if candidate is not None and 'sql-' + hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16] != candidate:
                raise SystemExit(f'{name}: el texto no coincide con el candidato registrado {candidate}.')
            label, count = ev.resolve_columns(COLUMNS[name])
            sql = ev.normalized_sql(raw, label, count)
            path = Path(folder) / f'{name}.sql'
            path.write_text(sql, encoding='utf-8')
            code_m, matrix = e3.tool(e3.TOOLS['matriz'], path, Path(folder) / f'{name}_m.json')
            code_c, complements = e3.tool(e3.TOOLS['complementos'], path, Path(folder) / f'{name}_c.json')
            if code_m != 0 or code_c != 0 or not matrix or not complements:
                raise SystemExit(f'{name}: una herramienta de contraste falló ({code_m}, {code_c}).')
            e2 = rv.e2_under_contract(sql)
            utc, lima = rv.run_through_executor(raw, 'UTC'), rv.run_through_executor(raw, 'America/Lima')
            checks = {'datos_actuales_igual_referencia': bool(matrix['current_data']['equal']),
                      'contrato_utc_matriz_30_30': matrix['matrix']['UTC']['agree'] == 30,
                      'contrato_utc_complementos_7_7': complements['UTC']['complements']['agree'] == 7,
                      'contrato_utc_identidad': bool(complements['UTC']['identity']['preserved']),
                      'contrato_utc_contraejemplos_e2': all(x['agrees'] for x in e2.values()),
                      'ejecutor_utc_igual_referencia': ev.by_label(utc) == reference,
                      'ejecutor_lima_igual_utc': lima == utc}
            report['sql'][name] = {'candidato': candidate, 'criterios': checks, 'todos': all(checks.values()),
                                   'matriz': {zone: matrix['matrix'][zone]['agree'] for zone in ('UTC', 'America/Lima')},
                                   'complementos': {zone: complements[zone]['complements']['agree'] for zone in ('UTC', 'America/Lima')},
                                   'contraejemplos_e2': f"{sum(x['agrees'] for x in e2.values())}/{len(e2)}",
                                   'desacuerdos_matriz_utc': matrix['matrix']['UTC']['disagreements'],
                                   'filas_ejecutor_utc': ev.by_label(utc), 'instante_datos_actuales': matrix['current_data'].get('reference_t_ref')}
    out = HERE / 'contraste'
    out.mkdir(exist_ok=True)
    (out / 'resultado.json').write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str) + '\n', encoding='utf-8')
    print(json.dumps({k: {'todos': v['todos'], **v['criterios'], 'matriz': v['matriz'], 'complementos': v['complementos'], 'e2': v['contraejemplos_e2'],
                          'filas': v['filas_ejecutor_utc']} for k, v in report['sql'].items()}, ensure_ascii=False, indent=1))
    print('referencia', reference, 'base', report['base'])


if __name__ == '__main__':
    main()
