# D14: la interfaz muestra el aviso de respuesta incompleta (prueba offline)

**Qué comprueba:** monta el `frontend/src/App.tsx` real en jsdom y le entrega, con `fetch` simulado, respuestas reales grabadas. Sin red, sin
LLM y sin escribir en el repositorio.

| Respuesta simulada | Debe verse | No debe verse |
|---|---|---|
| Parcial real (`EJECUCION_REAL_2026-10-28/ronda_6/listado.json`) | apertura «No se pudo completar…», aviso «La evidencia disponible podría ser insuficiente», fuentes | «Estado:» y el tipo `partial_synthesis` |
| Control: la misma con `evidence_sufficient: true` | apertura | aviso |
| Completa real de E3b | — | apertura y aviso |

El control demuestra que la prueba distingue: el aviso depende de `evidence_sufficient`.

## Reproducirla

`jsdom` no es dependencia del proyecto y `frontend/package.json` no cambia. Se instala aparte, fuera del repositorio. Desde PowerShell:

```powershell
$d = Join-Path $env:TEMP "d14_jsdom"; New-Item -ItemType Directory -Force $d | Out-Null
Push-Location $d; npm init -y | Out-Null; npm install --no-audit --no-fund jsdom@24.1.3; Pop-Location
# desde prototype\ (requiere frontend\node_modules)
node docs\revisiones\ETIQUETAS_SALIDA\revision_18\cierre_pre_mediciones\d14_interfaz\ejecutar.mjs (Get-Location).Path $d
```

Debe terminar con `RESULTADO: CUMPLE` y código de salida 0. El resultado grabado está en `resultado.txt`.

## Límites

- jsdom no aplica CSS: acredita que los elementos están en el DOM, no su aspecto en un navegador real.
- La respuesta parcial es de una versión anterior a la revisión 18. Su forma coincide con la que produce el código actual (`_partial_result`).
- El frontend no distingue el tipo `partial_synthesis`; D14 se conserva porque el usuario ve la apertura y el aviso.
