# Referencia IPA visible y resaltado de diferencias

**Fecha:** 2026-12-08. **Rama:** `ivan/s08-ipa-contexto`. Ajuste de enfoque solicitado por Ivan sobre D-21. Referencias: RF-06/12, RNF-04/05/06/07/12, S05-CA-04, S08-CA-01/02/07 y S10-CA-02. Propuesta en la rama aislada para revisión de A (DTO/persistencia), B (voz/interfaz) y C (comparación); no integrada en la rama de Nicolás. No acredita precisión fonética, calibración de tolerancia ni eficacia pedagógica.

## Qué se presenta

La línea principal muestra la **pronunciación de referencia** debajo de cada palabra transcrita, con ambas como pareja al cambiar de línea. El título identifica la referencia. Se mantienen la presentación IPA amplia, la ausencia de barras y las muletillas sin valoración. «Ver mi pronunciación» despliega la IPA reconocida, sin colorearla otra vez. El historial usa el mismo componente con las dos vistas y la leyenda.

El resaltado se proyecta sobre los sonidos esperados, usando la misma alineación que compara la referencia con el APR libre del audio:

- Sustitución: referencia `pæt`, APR `bæt` → se señala `p` en la referencia.
- Ausencia de reconocimiento: referencia `pliːz`, APR `pliː` → se señala `z`, conservando el APR tal como salió. No se afirma que la ausencia pruebe una omisión del estudiante.
- Sonido adicional: referencia `pliːz`, APR `pliːzk` → se presenta `pliz` seguido de una pequeña marca `+`. No se marca un sonido correcto de la referencia ni se inventa un fonema esperado. La leyenda añade «+ Sonido adicional» solo cuando corresponde.

La tolerancia visual interna permanece: distancia de una unidad, subrayado tenue; más de una, resaltado ámbar de los segmentos afectados. No es configurable, no oculta las diferencias leves ni introduce una nota, una probabilidad o una etiqueta de acierto. La pronunciación del informe sigue `not_evaluated`.

## Referencia, reconocimiento y datos anteriores

La referencia sigue procediendo de eSpeak/contexto y del léxico explícito de variantes. Se preparan las alternativas antes de mirar el audio y se selecciona la de menor distancia. XLSR sigue reconociendo la IPA libre, sin decodificación forzada por el texto esperado, ni una llamada nueva a Gemma. Las equivalencias y la distancia de comparación no cambian.

La versión `ipa-variants-v3` añade `reference_segments` a `PhoneticWord`, conservando los campos anteriores. Cada segmento contiene `text`, `differs` y `extra_heard` opcional. La concatenación de `text` reproduce exactamente `expected`, incluyendo acentos, diacríticos y espacios; el frontend aplica después la simplificación visual existente. Una inserción tiene texto vacío y el token nativo relacionado en `extra_heard`; si ese token se expande a varios átomos, el token no se presenta como si toda su IPA fuese adicional. El indicador solo señala la frontera del alineamiento. `heard` y `segments` conservan exactamente la IPA original y su segmentación, también al guardar el turno.

Muletillas: referencia, distancia y segmentos de referencia nulos. Comparación vacía, desconocida o no sustentada: segmentos nulos, sin resaltado; se puede mostrar una referencia disponible como guía. Sin referencia: guion neutro. Una referencia sin marcas no constituye por sí sola una pronunciación validada.

Los turnos antiguos con `expected` pero sin `reference_segments` muestran la referencia en neutro y permiten consultar `heard`. **No se reutilizan los antiguos segmentos observados como si fueran segmentos esperados**. Si no tenían referencia, se conserva el guion y la consulta de lo reconocido. No se recalcula nada a partir del audio ya eliminado. El contrato y fixtures se regeneran juntos; el fixture no cambia. Los consumidores estrictos anteriores necesitan actualizar su esquema para recibir el campo nuevo.

Persistencia y cierre no cambian: JSON opcional dentro del turno, lectura autorizada por propietario, espera acotada de las tareas fonéticas, publicación del informe y borrado de temporales. No se modifica la política de conservación ni se guarda una grabación completa para el historial.

## Evidencia ejecutada

- `uv run --locked pytest`: **62 aprobadas**, con la advertencia existente de Starlette/httpx. El escenario de publicación/reinicio conserva por separado IPA reconocida, referencia y segmentos de referencia. Los turnos antiguos sin IPA y las comparaciones tardías siguen pasando.
- `~/modelos-habla/venv-voz/bin/python -m unittest discover -s spikes/phonetic-evaluation -p 'test_*.py' -v`: **73 aprobadas**. Cobertura de variantes, sustituciones, ausencias, inserciones al inicio/medio/final, conservación de acentos/espacios, desconocidos, africadas, diftongos y conservación de la IPA nativa.
- Con el mismo entorno, `unittest discover -s servicios/voz -p 'test_*.py' -v`: **5 aprobadas**; se conserva una sola inferencia por turno, se excluyen muletillas y los segmentos reproducen la referencia elegida. `compileall -q servicios spikes/phonetic-evaluation`: aprobado.
- `npm test`: **3 archivos aprobados**, incluidos ambos tonos, exclusiones y compatibilidad del contrato nuevo/anterior. `npm run build`: aprobado, con las advertencias existentes de `use client` en dependencias.
- Chromium, **21 palabras** con datos controlados a 1280 y 390 px: referencia principal distinta de la IPA reconocida, sustituciones fuertes en `good`, diferencia leve en `choose`, ausencia en `hard`, marca adicional en `what`, muletillas excluidas, referencia antigua sin marcas inventadas y comparación desconocida en neutro. Cada IPA permanece debajo de su palabra, sin desbordamiento ni errores JavaScript. «Ver mi pronunciación» despliega el APR original sin nuevos colores. Captura móvil inspeccionada; arnés y capturas fuera de Git.
- Recorrido real con almacenamiento temporal y presentación abreviada solo en el arnés: Libra → Cohere → XLSR/eSpeak → evento WebSocket `phonetics.turn` → cierre con informe → historial → reinicio de la API. Frase sintética «Hmm, uh, it is hard to choose what I want.»: **10 palabras, 8 comparadas, 2 muletillas excluidas**, todas con versión `ipa-variants-v3`. En cada palabra comparable, los segmentos nativos concatenan `heard` y los nuevos concatenan `expected`. El historial conserva exactamente las filas del evento tras reiniciar y el audio temporal se elimina. Sin `practice.error`.

Se recargaron los servicios habituales después de comprobar que no había prácticas activas. La API y el servicio de voz reutilizan los modelos existentes; no se descargaron pesos. Para ver el nuevo frontend, recargar la página.

Pendiente: prueba humana con micrófono, anotación independiente, calibración de falsos señalamientos y revisión de A/B. Los tiempos y errores del STT pueden desplazar la asignación a palabras; el léxico no cubre todas las variantes y la alternativa más cercana no demuestra la intención de un homógrafo. No se declara «incorrecto» como juicio validado solo porque exista una diferencia del APR.
