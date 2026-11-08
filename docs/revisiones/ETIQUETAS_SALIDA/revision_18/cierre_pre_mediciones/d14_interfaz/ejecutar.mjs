// Prueba offline de D14: monta el App.tsx real en jsdom, con fetch simulado que devuelve respuestas reales grabadas.
// Sin red, sin LLM y sin escribir en el repositorio. Instrucciones: INSTRUCCIONES.md.
// Uso: node ejecutar.mjs <ruta de prototype> <carpeta con jsdom instalado>
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { mkdtempSync, readFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const [repo, jsdomFolder] = process.argv.slice(2);
if (!repo || !jsdomFolder) {
  console.error('Uso: node ejecutar.mjs <ruta de prototype> <carpeta con jsdom instalado>');
  process.exit(2);
}
const here = path.dirname(fileURLToPath(import.meta.url));
const front = path.join(repo, 'frontend');
const require = createRequire(path.join(front, 'package.json'));
const { rolldown } = await import(pathToFileURL(require.resolve('rolldown')).href);

const bundle = await rolldown({
  input: path.join(here, 'entrada.tsx'),
  platform: 'browser',
  resolve: { modules: [path.join(front, 'node_modules')], alias: { '@app': path.join(front, 'src/App.tsx') } },
  moduleTypes: { '.css': 'empty' },
  transform: { define: {
    'import.meta.env.VITE_API_BASE_URL': '"http://prueba.invalid"',
    'process.env.NODE_ENV': '"development"' } },
});
const out = path.join(mkdtempSync(path.join(os.tmpdir(), 'd14-')), 'salida.mjs');
await bundle.write({ file: out, format: 'esm' });
const { JSDOM } = await import(pathToFileURL(path.join(jsdomFolder, 'node_modules/jsdom/lib/api.js')).href);

async function run(name, body, expected) {
  const dom = new JSDOM('<!doctype html><div id="root"></div>', { url: 'http://localhost:5173/', pretendToBeVisual: true });
  const g = globalThis;
  for (const key of ['window', 'document', 'HTMLElement', 'Node', 'Element', 'Event', 'MouseEvent', 'KeyboardEvent', 'getComputedStyle']) {
    Object.defineProperty(g, key, { value: key === 'window' ? dom.window : dom.window[key], configurable: true, writable: true });
  }
  Object.defineProperty(g, 'navigator', { value: dom.window.navigator, configurable: true, writable: true });
  g.IS_REACT_ACT_ENVIRONMENT = true;
  g.ResizeObserver = dom.window.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
  dom.window.HTMLElement.prototype.scrollTo = function () {};
  g.requestAnimationFrame = (f) => setTimeout(f, 0);
  const calls = [];
  g.fetch = async (url) => {
    calls.push(String(url));
    return new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });
  };
  const { montar } = await import(pathToFileURL(out).href + `?${name}${Date.now()}`);
  await montar(dom.window.document.getElementById('root'), dom, 'pregunta de prueba');
  const text = dom.window.document.body.textContent;
  const checks = {
    llamo_a_api_simulada: calls.length === 1 && calls[0].startsWith('http://prueba.invalid/api/query'),
    apertura_visible: text.includes('No se pudo completar la respuesta solicitada'),
    aviso_visible: !!dom.window.document.querySelector('p.warning') && text.includes('La evidencia disponible podría ser insuficiente.'),
    estado_visible: !!dom.window.document.querySelector('p.status'),
    fuentes_visibles: text.includes('Fuentes utilizadas'),
    tipo_error_visible: text.includes('partial_synthesis'),
  };
  const ok = Object.entries(expected).every(([k, v]) => checks[k] === v);
  console.log(name, ok ? 'CUMPLE' : 'NO CUMPLE', JSON.stringify(checks));
  return ok;
}

const parcial = JSON.parse(readFileSync(path.join(repo, 'docs/revisiones/EJECUCION_REAL_2026-10-28/ronda_6/listado.json'), 'utf8'));
const completa = JSON.parse(readFileSync(path.join(repo, 'docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion/validacion_e3b/salida/E3b/respuesta_http.json'), 'utf8'));
const results = [
  await run('parcial_real', parcial, { llamo_a_api_simulada: true, apertura_visible: true, aviso_visible: true, estado_visible: false, fuentes_visibles: true, tipo_error_visible: false }),
  // Control: sin evidence_sufficient=false el aviso desaparece, así que la prueba distingue.
  await run('parcial_sin_marca', { ...parcial, evidence_sufficient: true }, { aviso_visible: false, apertura_visible: true }),
  await run('completa_E3b', completa, { apertura_visible: false, aviso_visible: false, estado_visible: false }),
];
console.log(results.every(Boolean) ? 'RESULTADO: CUMPLE' : 'RESULTADO: NO CUMPLE');
process.exit(results.every(Boolean) ? 0 : 1);
