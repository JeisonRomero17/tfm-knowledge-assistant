# Reglas del SLA de Cobalto (página 524330, versión 6): lista experimental

**Estado:** PENDIENTE DE APROBACIÓN: insumo experimental, no extracción automática validada; la aprobación no autoriza su incorporación a producción ni valida E6.

**Alcance:** solo las reglas de la página SLA 524330 v6; las frases de otras páginas quedan excluidas.

**Estructura documental externa:** el contexto de R25, R26, R27, R28 sigue `docs/revisiones/ETIQUETAS_SALIDA/revision_12/publicacion_sla/pagina_524330_v6_storage.html`; estructura que la ingesta actual pierde; no se recupera automáticamente.

Cada cita es el texto exacto de las unidades indicadas, obtenido con `resolve_document_ref` de producción. «Copias» son las mismas posiciones de la página en otro fragmento solapado.

| Regla | Cita literal | Procedencia (fragmento: unidades) | Contexto literal | Copias solapadas |
|---|---|---|---|---|
| R01 | «Cobalto utiliza niveles de servicio para establecer el tiempo objetivo de atención de las solicitudes.» | confluence_524330_0000: 2-2 | «Niveles de servicio» (0000: 1-1) | — |
| R02 | «El SLA depende de la prioridad asignada al caso.» | confluence_524330_0000: 3-3 | «Niveles de servicio» (0000: 1-1) | — |
| R03 | «Prioridad: CRITICAL SLA objetivo: 2 horas» | confluence_524330_0000: 4-7 | «Niveles de servicio» (0000: 1-1) | — |
| R04 | «Prioridad: HIGH SLA objetivo: 8 horas» | confluence_524330_0000: 8-11 | «Niveles de servicio» (0000: 1-1) | — |
| R05 | «Prioridad: MEDIUM SLA objetivo: 24 horas» | confluence_524330_0000: 12-15 | «Niveles de servicio» (0000: 1-1) | — |
| R06 | «Prioridad: LOW SLA objetivo: 48 horas» | confluence_524330_0000: 16-19 | «Niveles de servicio» (0000: 1-1) | — |
| R07 | «Los casos de prioridad CRITICAL deben recibir atención prioritaria y tienen un SLA objetivo de 2 horas.» | confluence_524330_0000: 20-20 | «Niveles de servicio» (0000: 1-1) | — |
| R08 | «El SLA mide el tiempo transcurrido desde la creación del caso hasta su cierre, en horas corridas.» | confluence_524330_0001: 1-1 | — | — |
| R09 | «Para casos abiertos ( OPEN o IN_PROGRESS ), el tiempo transcurrido se calcula desde la fecha de creación hasta la fecha y hora actual de la consulta.» | confluence_524330_0001: 2-2 | — | — |
| R10 | «Para casos cerrados ( CLOSED ), se calcula desde la fecha de creación hasta la fecha de cierre.» | confluence_524330_0001: 3-3 | — | — |
| R11 | «Un caso incumple el SLA cuando el tiempo transcurrido es estrictamente mayor al SLA objetivo de su prioridad.» | confluence_524330_0001: 4-4 | — | — |
| R12 | «Si ambos tiempos son iguales, todavía no existe incumplimiento.» | confluence_524330_0001: 5-5 | «Un caso incumple el SLA cuando el tiempo transcurrido es estrictamente mayor al SLA objetivo de su prioridad.» (0001: 4-4) | — |
| R13 | «La fecha de última actualización registra cambios en el caso. No detiene ni reinicia el plazo del SLA y no debe utilizarse como sustituto de la fecha de cierre ni del momento actual.» | confluence_524330_0001: 6-7 | — | — |
| R14 | «Si faltan las fechas necesarias o son inconsistentes, no puede determinarse el cumplimiento del SLA de ese caso.» | confluence_524330_0001: 8-8 | — | — |
| R15 | «El SLA objetivo aplicable a cada prioridad corresponde a la tabla de niveles de servicio de esta página.» | confluence_524330_0001: 9-9 | — | — |
| R16 | «Los casos que superan el tiempo objetivo deben identificarse como casos con SLA vencido para facilitar su seguimiento.» | confluence_524330_0001: 10-10 | — | — |
| R17 | «La «fecha y hora actual de la consulta» es el inicio de la transacción de lectura que ejecuta la consulta. Es un único instante, el mismo para todos los casos evaluados en esa ejecución, y no cambia mientras se ejecuta.» | confluence_524330_0001: 12-13 | «Instante de referencia.» (0001: 11-11) | — |
| R18 | «La fecha de creación y la fecha de cierre registradas se interpretan en UTC.» | confluence_524330_0001: 15-15 | «Zona horaria.» (0001: 14-14) | — |
| R19 | «El instante de referencia también se expresa en UTC.» | confluence_524330_0001: 16-16 | «Zona horaria.» (0001: 14-14) | — |
| R20 | «Para un caso abierto ( OPEN o IN_PROGRESS ) son necesarias la fecha de creación y el instante de referencia.» | confluence_524330_0001: 18-18 | «Fechas necesarias.» (0001: 17-17) | — |
| R21 | «Para un caso cerrado ( CLOSED ) son necesarias la fecha de creación y la fecha de cierre.» | confluence_524330_0001: 19-19 | «Fechas necesarias.» (0001: 17-17) | — |
| R22 | «Si falta una fecha necesaria, el cumplimiento del SLA del caso no puede determinarse.» | confluence_524330_0001: 20-20 | «Fechas necesarias.» (0001: 17-17) | — |
| R23 | «En un caso abierto ( OPEN o IN_PROGRESS ) la fecha de cierre no interviene en el cálculo del SLA ni en la comprobación de consistencia de sus fechas, aunque tenga valor.» | confluence_524330_0001: 22-22 | «Fecha de cierre en casos abiertos.» (0001: 21-21) | — |
| R24 | «El tiempo transcurrido se calcula desde la fecha de creación hasta el instante de referencia.» | confluence_524330_0001: 23-23 | «Fecha de cierre en casos abiertos. En un caso abierto ( OPEN o IN_PROGRESS ) la fecha de cierre no interviene en el cálculo del SLA ni en la comprobación de consistencia de sus fechas, aunque tenga valor.» (0001: 21-22) | — |
| R25 | «en un caso cerrado, la fecha de cierre es anterior a la fecha de creación;» | confluence_524330_0001: 27-27 | «Fechas inconsistentes. Son inconsistentes, y el cumplimiento del SLA del caso no puede determinarse, las fechas de un caso en estas situaciones: el tiempo transcurrido calculado es negativo:» (0001: 24-26) | 0002:2 (exact) |
| R26 | «en un caso abierto, la fecha de creación es posterior al instante de referencia;» | confluence_524330_0001: 28-28 | «Fechas inconsistentes. Son inconsistentes, y el cumplimiento del SLA del caso no puede determinarse, las fechas de un caso en estas situaciones: el tiempo transcurrido calculado es negativo:» (0001: 24-26) | 0002:3 (exact) |
| R27 | «en un caso cerrado, la fecha de cierre es posterior al instante de referencia;» | confluence_524330_0001: 29-29 | «Fechas inconsistentes. Son inconsistentes, y el cumplimiento del SLA del caso no puede determinarse, las fechas de un caso en estas situaciones:» (0001: 24-25) | 0002:4 (exact) |
| R28 | «en un caso cerrado, la fecha de creación es posterior al instante de referencia.» | confluence_524330_0001: 30-30 | «Fechas inconsistentes. Son inconsistentes, y el cumplimiento del SLA del caso no puede determinarse, las fechas de un caso en estas situaciones:» (0001: 24-25) | 0002:5 (exact) |
| R29 | «Esta lista es exhaustiva para las inconsistencias temporales de este cálculo.» | confluence_524330_0001: 31-31 | «Fechas inconsistentes.» (0001: 24-24) | 0002:6 (exact) |
| R30 | «No sustituye a las reglas sobre fechas ausentes, estados sin regla de cálculo ni otras condiciones documentadas del SLA.» | confluence_524330_0002: 7-7 | «Esta lista es exhaustiva para las inconsistencias temporales de este cálculo.» (0002: 6-6) | 0001:32 (cut) |
| R31 | «Los casos RESOLVED, los de cualquier otro estado no indicado en esta sección y los que no tienen estado no tienen una regla de cálculo del SLA definida. Su cumplimiento no puede determinarse.» | confluence_524330_0002: 9-10 | «Estados sin regla de cálculo.» (0002: 8-8) | — |
| R32 | «El tiempo transcurrido es la diferencia exacta entre las dos fechas, con la precisión con que están registradas, incluidos los microsegundos.» | confluence_524330_0002: 12-12 | «Medida.» (0002: 11-11) | — |
| R33 | «No se trunca ni se redondea antes de compararlo con el SLA objetivo.» | confluence_524330_0002: 13-13 | «Medida. El tiempo transcurrido es la diferencia exacta entre las dos fechas, con la precisión con que están registradas, incluidos los microsegundos.» (0002: 11-12) | — |
| R34 | «Las fechas ausentes o inconsistentes no se corrigen ni se sustituyen para calcular el SLA.» | confluence_524330_0002: 15-15 | «Tratamiento de las fechas.» (0002: 14-14) | — |
| R35 | «No se sustituyen por la fecha de última actualización ni por ninguna otra fecha, y una duración negativa no se convierte en cero.» | confluence_524330_0002: 16-16 | «Tratamiento de las fechas. Las fechas ausentes o inconsistentes no se corrigen ni se sustituyen para calcular el SLA.» (0002: 14-15) | — |
| R36 | «Un caso cuyo cumplimiento no puede determinarse no se cuenta como incumplido ni como cumplido: queda fuera de ambos recuentos.» | confluence_524330_0002: 18-19 | «Casos indeterminados.» (0002: 17-17) | — |

## Observaciones (no resueltas por la lista)

- R25-R28: el contexto sigue la estructura del HTML original de la misma página v6 (docs/revisiones/ETIQUETAS_SALIDA/revision_12/publicacion_sla/pagina_524330_v6_storage.html): la lista tiene tres elementos y «el tiempo transcurrido calculado es negativo:» encabeza solo el primero, que contiene R25 y R26 (contexto: unidades 24-26); R27 y R28 son elementos propios (contexto: unidades 24-25). Los fragmentos que recibe el sistema son texto plano sin esa estructura: este experimento usa estructura documental que la ingesta actual pierde, y sus resultados no demuestran que el sistema pueda recuperarla automáticamente.
- R30: el fragmento 2 termina con «No sustituye a» (unidad cortada por el troceado); la frase completa está en el fragmento 3, unidad 7. La cita usa la frase completa y conserva la copia cortada.
- R13: la frase «No detiene ni reinicia…» depende de su sujeto en la frase anterior; ambas forman una regla.
- R03-R06: cada fila de la tabla es una regla con sus cuatro unidades («Prioridad:», valor, «SLA objetivo:», valor).
- No se clasifica qué frases son normativas: frases descriptivas como R01 o R16 son reglas y la comprobación puede declararlas not_applicable con motivo.

## Fragmentos de otras páginas recibidos con la consulta (excluidos)

Se reciben junto a la página v6, pero no forman parte de ella. Quedan excluidos: este brazo solo comprueba las reglas de la página SLA v6. Se listan para dejar constancia de lo excluido.

- **confluence_98518_0000** (página 98518, versión 3): «Código:» · «COB-BR-01» · «Regla:» · «Toda solicitud debe contar con un número de caso único.» · «Código:» · «COB-BR-02» · «Regla:» · «Toda solicitud debe tener una prioridad asignada.» · «Código:» · «COB-BR-03» · «Regla:» · «El SLA objetivo se determina según la prioridad del caso.» · «Código:» · «COB-BR-04» · «Regla:» · «Los casos críticos deben recibir atención prioritaria.» · «Código:» · «COB-BR-05» · «Regla:» · «Un caso CLOSED no puede modificarse directamente.» · «Código:» · «COB-BR-06» · «Regla:» · «La reapertura de un caso cerrado requiere autorización.» · «Código:» · «COB-BR-07» · «Regla:» · «Los cambios de estado deben conservarse en el historial de atención.» · «Código:» · «COB-BR-08» · «Regla:» · «Las operaciones relevantes deben mantener información suficiente para su trazabilidad.»
- **confluence_524322_0001** (página 524322, versión 2): «El proyecto contempla:» · «registro de solicitudes de clientes;» · «clasificación por tipo y prioridad;» · «asignación de solicitudes a agentes;» · «seguimiento del estado de los casos;» · «control de niveles de servicio (SLA);» · «integración con el CRM corporativo;» · «gestión de reaperturas;» · «consulta del historial de atención;» · «supervisión de casos críticos.» · «Los principales estados de una solicitud son OPEN, IN_PROGRESS, RESOLVED y CLOSED.» · «Quedan fuera del alcance la gestión comercial de oportunidades, campañas de marketing y facturación de clientes.»
- **confluence_524322_0000** (página 524322, versión 2): «El Proyecto Cobalto tiene como objetivo centralizar la gestión de solicitudes de atención al cliente de NovaCorp mediante un portal que permita registrar, clasificar, asignar y realizar seguimiento de casos.» · «La solución busca proporcionar trazabilidad sobre el ciclo de vida de cada solicitud y facilitar el cumplimiento de los niveles de servicio definidos por la organización.»
