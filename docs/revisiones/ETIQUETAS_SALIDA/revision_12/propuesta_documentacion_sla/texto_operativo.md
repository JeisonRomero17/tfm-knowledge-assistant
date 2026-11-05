Instante de referencia. La «fecha y hora actual de la consulta» es el inicio de la transacción de lectura que ejecuta la consulta. Es un único instante, el mismo para todos los casos evaluados en esa ejecución, y no cambia mientras se ejecuta.

Zona horaria. La fecha de creación y la fecha de cierre registradas se interpretan en UTC. El instante de referencia también se expresa en UTC.

Fechas necesarias. Para un caso abierto ( OPEN o IN_PROGRESS ) son necesarias la fecha de creación y el instante de referencia. Para un caso cerrado ( CLOSED ) son necesarias la fecha de creación y la fecha de cierre. Si falta una fecha necesaria, el cumplimiento del SLA del caso no puede determinarse.

Fecha de cierre en casos abiertos. En un caso abierto ( OPEN o IN_PROGRESS ) la fecha de cierre no interviene en el cálculo del SLA ni en la comprobación de consistencia de sus fechas, aunque tenga valor. El tiempo transcurrido se calcula desde la fecha de creación hasta el instante de referencia.

Fechas inconsistentes. Son inconsistentes, y el cumplimiento del SLA del caso no puede determinarse, las fechas de un caso en estas situaciones:
- el tiempo transcurrido calculado es negativo: en un caso cerrado, la fecha de cierre es anterior a la fecha de creación; en un caso abierto, la fecha de creación es posterior al instante de referencia;
- en un caso cerrado, la fecha de cierre es posterior al instante de referencia;
- en un caso cerrado, la fecha de creación es posterior al instante de referencia.

Esta lista es exhaustiva para las inconsistencias temporales de este cálculo. No sustituye a las reglas sobre fechas ausentes, estados sin regla de cálculo ni otras condiciones documentadas del SLA.

Estados sin regla de cálculo. Los casos RESOLVED, los de cualquier otro estado no indicado en esta sección y los que no tienen estado no tienen una regla de cálculo del SLA definida. Su cumplimiento no puede determinarse.

Medida. El tiempo transcurrido es la diferencia exacta entre las dos fechas, con la precisión con que están registradas, incluidos los microsegundos. No se trunca ni se redondea antes de compararlo con el SLA objetivo.

Tratamiento de las fechas. Las fechas ausentes o inconsistentes no se corrigen ni se sustituyen para calcular el SLA. No se sustituyen por la fecha de última actualización ni por ninguna otra fecha, y una duración negativa no se convierte en cero.

Casos indeterminados. Un caso cuyo cumplimiento no puede determinarse no se cuenta como incumplido ni como cumplido: queda fuera de ambos recuentos.
