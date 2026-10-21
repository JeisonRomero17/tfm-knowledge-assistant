import ast
import copy
import importlib.util
import json
import re
import sqlite3
import sys
import types
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Cargar los módulos sin iniciar la aplicación ni acceder a servicios externos.
for name in ('backend', 'backend.app', 'backend.app.models'):
    sys.modules[name] = types.ModuleType(name)
def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
models = load('backend.app.models.sql_models', ROOT / 'backend/app/models/sql_models.py')
compiler = load('compiler', ROOT / 'backend/app/services/structured_sql_service.py')
formula = 'Para abiertos, desde creación hasta ahora. Para cerrados, desde creación hasta cierre, en horas corridas. Incumple si es estrictamente mayor.'
doc = 'Prioridad HIGH: SLA objetivo 8 horas.\n' + formula
schema = {'domain':'cobalto','tables':[{'qualified_name':'support.cases',
 'columns':[{'name':n,'type':t} for n,t in [('case_id','integer'),('priority','text'),('status','text'),('created_at','timestamp'),('closed_at','timestamp')]],
 'categorical_values':{'priority':['HIGH','LOW','MEDIUM','CRITICAL'],'status':['OPEN','IN_PROGRESS','CLOSED']}}]}
criteria = {
 'population':{'origin':'user','statement':'Casos de soporte con prioridad HIGH.','evidence_quote':'casos HIGH'},
 'status':{'origin':'user','statement':'Casos HIGH cerrados.','evidence_quote':'cerrados'},
 'sla_rule':{'origin':'user','statement':'Incumplen SLA de 12 horas para HIGH.','evidence_quote':'12 horas'},
}
scope = {'scope_id':'cobalto.support.cases','domain':'cobalto','entity':'support.cases','criteria':criteria,'documentation_evidence':[{'text':doc}]}
def col(column, value, op='eq'):
 return {'kind':'column','column':column,'duration':None,'operator':op,'values':[value],'value_quote':''}
def sla(n):
 return {'kind':'duration','column':None,'duration':{'start_column':'created_at','end_column':'closed_at','status_column':'status','finished_values':['CLOSED'],'running_values':['OPEN','IN_PROGRESS'],'unit':'hours','evidence_quote':formula},'operator':'gt','values':[str(n)],'value_quote':'Prioridad HIGH: SLA objetivo 8 horas.'}
def query(bindings=None, operation='count', columns=None, order=None):
 if bindings is None:bindings=[{'key':'population','conditions':[col('priority','HIGH')]},{'key':'status','conditions':[col('status','CLOSED')]},{'key':'sla_rule','conditions':[sla(12)]}]
 return models.SQLStructuredQuery(operation=operation, columns=columns or [], order_by=order or [], criteria=bindings)

def rejected(fn, fragment):
 try:fn()
 except ValueError as exc:
  assert fragment in str(exc), str(exc)
 else:raise AssertionError('No se rechazó '+fragment)

# Ejecutar la selección generada con un adaptador temporal para SQLite.
# No es una prueba de sintaxis PostgreSQL: EXTRACT se adapta a una función Python.
db=sqlite3.connect(':memory:')
db.execute("ATTACH DATABASE ':memory:' AS support")
db.execute('CREATE TABLE support.cases(case_id INTEGER, priority TEXT, status TEXT, created_at TEXT, closed_at TEXT)')
for i in range(1,41):
 high=i%4==2
 closed=i in (18,38)
 db.execute('INSERT INTO support.cases VALUES(?,?,?,?,?)',(i,'HIGH' if high else 'LOW','CLOSED' if closed else 'OPEN','2026-09-01 00:00:00','2026-09-01 10:00:00' if closed else None))
db.create_function('epoch_delta',2,lambda end,start:(datetime.fromisoformat(end)-datetime.fromisoformat(start)).total_seconds() if end and start else None)
db.create_function('query_now',0,lambda:'2026-10-21 00:00:00')
def run(sql):
 sql=re.sub(r'EXTRACT\(EPOCH FROM \(("[^"]+"|CURRENT_TIMESTAMP) - ("[^"]+")\)\)',r'epoch_delta(\1, \2)',sql)
 sql=sql.replace('CURRENT_TIMESTAMP','query_now()')
 return db.execute(sql).fetchall()

compiled=compiler.compile_structured_query(query(),scope,schema)
assert run(compiled['sql'])==[(0,)]
assert scope.get('selection_contract') is None
print('Migración desde estado previo sin contrato: 0 cerrados con SLA 12h.')
cached=copy.deepcopy(scope);cached['selection_contract']=compiled['selection_contract']
assert run(compiler.compile_structured_query(query([{'key':'sla_rule','conditions':[sla(8)]}]),cached,schema)['sql'])==[(0,)]
print('Un valor propuesto de 8 no reemplaza las 12 horas ya conservadas.')
rejected(lambda:compiler.compile_structured_query(query([{'key':'population','conditions':[col('priority','HIGH')]},{'key':'status','conditions':[col('status','CLOSED')]},{'key':'sla_rule','conditions':[sla(8)]}]),scope,schema),'cantidades')

for threshold,expected in [(8,2),(12,0)]:
 changed=copy.deepcopy(cached)
 changed['criteria']['sla_rule']['statement']=f'Incumplen SLA de {threshold} horas para HIGH.'
 sql=compiler.compile_structured_query(query([{'key':'sla_rule','conditions':[sla(threshold)]}]),changed,schema)['sql']
 assert run(sql)==[(expected,)]
print('Cambio explícito 12→8→12 conserva prioridad y estado: 0→2→0.')

high=copy.deepcopy(scope);high['criteria'].pop('status')
q=query([{'key':'population','conditions':[col('priority','HIGH')]},{'key':'sla_rule','conditions':[sla(12)]}])
assert run(compiler.compile_structured_query(q,high,schema)['sql'])==[(8,)]
only_high=copy.deepcopy(scope);only_high['criteria']={'population':criteria['population']}
qh=query([{'key':'population','conditions':[col('priority','HIGH')]}])
assert run(compiler.compile_structured_query(qh,only_high,schema)['sql'])==[(10,)]
ql=query([{'key':'population','conditions':[col('priority','HIGH')]}],operation='list',columns=['case_id','priority'],order=['case_id'])
assert [r[0] for r in run(compiler.compile_structured_query(ql,only_high,schema)['sql'])]==list(range(2,39,4))
all_cases=copy.deepcopy(scope);all_cases['criteria']={'population':{'origin':'user','statement':'Todos los casos.'}}
assert run(compiler.compile_structured_query(query([{'key':'population','conditions':[]}]),all_cases,schema)['sql'])==[(40,)]
print('Conteo/listado HIGH=10, incumplidos HIGH 12h=8, total=40.')

# Fechas faltantes/inconsistentes no se cuentan como incumplimiento.
for row in [(42,'HIGH','CLOSED',None,'2026-09-01 10:00:00'),(46,'HIGH','CLOSED','2026-09-01 00:00:00',None),(50,'HIGH','CLOSED','2026-09-02 00:00:00','2026-09-01 00:00:00'),(54,'HIGH','OPEN','2027-01-01 00:00:00',None)]:
 db.execute('INSERT INTO support.cases VALUES(?,?,?,?,?)',row)
assert run(compiler.compile_structured_query(query(),scope,schema)['sql'])==[(0,)]
assert run(compiler.compile_structured_query(q,high,schema)['sql'])==[(8,)]
print('Fechas ausentes, intervalos negativos y creación futura quedan fuera.')

rejected(lambda:compiler.compile_structured_query(query([]),scope,schema),'Falta')
rejected(lambda:compiler.compile_structured_query(query([{'key':'population','conditions':[]},{'key':'population','conditions':[]}]),scope,schema),'duplicadas')
rejected(lambda:compiler.compile_structured_query(query([{'key':'inventada','conditions':[]}]),scope,schema),'desconocidas')
rejected(lambda:compiler.compile_structured_query(query([{'key':'population','conditions':[col('no_existe','HIGH')]}]),scope,schema),'Columna')
rejected(lambda:compiler.compile_structured_query(query([{'key':'population','conditions':[col('priority','HACK')]}]),scope,schema),'Valor')
missing_docs=copy.deepcopy(scope);missing_docs['documentation_evidence']=[]
rejected(lambda:compiler.compile_structured_query(query(),missing_docs,schema),'cita documental')
documentary=copy.deepcopy(scope);documentary['criteria']['sla_rule']={'origin':'documentation','statement':'Incumplen el SLA documentado para HIGH.'}
rejected(lambda:compiler.compile_structured_query(query(),documentary,schema),'valor numérico')
assert run(compiler.compile_structured_query(query([{'key':'population','conditions':[col('priority','HIGH')]},{'key':'status','conditions':[col('status','CLOSED')]},{'key':'sla_rule','conditions':[sla(8)]}]),documentary,schema)['sql'])==[(2,)]
print('Controles de claves, columnas, categorías, evidencia y umbrales: OK.')

# Persistir el contrato por la función real de memoria modificada.
s = (
    ROOT / "backend/app/services/analysis_state_service.py"
).read_text(encoding="utf-8-sig")
t=ast.parse(s)
t.body=[n for n in t.body if isinstance(n,ast.FunctionDef) and n.name in ('remember_documentation','documentary_dependencies')]
ns={'copy':copy,'json':json}
exec(compile(t,'state_helpers','exec'),ns)
result={'analysis_state':{'scopes':[scope]},'plan':{'steps':[{'step_id':'s','tool':'sql_query','analysis_scope_id':scope['scope_id'],'depends_on':[],'domain':'cobalto'}]},'steps':{'s':{'status':'success','result':{'selection_contract':compiled['selection_contract']}}}}
ns['remember_documentation'](result)
assert result['analysis_state']['scopes'][0]['selection_contract']==compiled['selection_contract']
print('Contrato guardado en el mismo ámbito de conversación: OK.')
print('Sin llamadas reales al modelo ni a PostgreSQL. Selecciones verificadas con adaptación temporal en SQLite.')
