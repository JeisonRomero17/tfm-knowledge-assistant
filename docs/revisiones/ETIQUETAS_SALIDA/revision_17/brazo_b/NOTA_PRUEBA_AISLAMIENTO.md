# Fallo de una prueba del brazo B: defecto de aislamiento de la prueba, no del backend

## Observado

`prueba_brazo_b_offline.py`: 23/24. Falla
`ArmBHarnessTests.test_refuses_without_approval_with_retries_on_changed_code_or_existing_output`, en la
línea 422:

```python
self.assertFalse((HERE / 'aprobacion.json').exists())
```

`AssertionError: True is not false`.

## Causa

- **La aserción comprueba el estado del repositorio, no el comportamiento del arnés.**
  - La prueba ejecuta el arnés con aprobaciones temporales: una ausente y otra con un sha256 distinto.
  - Comprueba que el arnés se niega a llamar en ambos casos (`SystemExit`, ninguna llamada al cliente
    simulado).
  - La última línea añadía una comprobación ajena: que el archivo real `brazo_b/aprobacion.json` no
    existiera.
- **Esa línea solo era cierta antes de la aprobación.** El usuario aprobó la lista y los criterios, y se
  creó `brazo_b/aprobacion.json`. Desde entonces la aserción falla.

## Por qué no es un fallo funcional

- El backend de producción no interviene: `aprobacion.json` es un archivo del arnés experimental. El diff
  de producción frente a la instantánea sigue siendo idéntico a `OPCIONES_1_2.diff`.
- Las aserciones que prueban el control siguen pasando dentro de la misma prueba, antes de la última
  línea:
  - el arnés se niega sin aprobación, con aprobación obsoleta, con `max_retries` distinto de 0, con código
    cambiado y con una salida existente;
  - no se hace ninguna llamada.
- La ejecución real del brazo B se hizo con la aprobación válida y quedó registrada en
  `ejecucion_1/VERSION_CODIGO.json`.

## Corrección propuesta (no aplicada)

- Sustituir la última aserción por una que no dependa del estado del repositorio. Por ejemplo, comprobar
  que la prueba no crea ni modifica `brazo_b/aprobacion.json`: registrar su existencia y su sha256 al
  empezar y compararlos al terminar.
- No se aplica sin tu decisión, porque cambia `prueba_brazo_b_offline.py`, entregada con el brazo B ya
  ejecutado. Esa prueba no entra en la huella de código congelada (`code_version`), así que corregirla no
  invalida la congelación del brazo B ni la del experimento con gpt-6.1-sol.
