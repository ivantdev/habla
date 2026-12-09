# IPA del MVP: contexto, variantes y resaltado

**Fecha:** 2026-12-08. **Rama:** `ivan/s08-ipa-contexto`, basada en `nicolas/s05-mvp-producto` (`c8f0615`). Cambio solicitado por Ivan sobre [D-21](../REQUIREMENTS.md), con referencias a RF-06, RNF-04/05/06 y S08-CA-01/02/04/07. No acredita la validación pedagógica ni cierra estos criterios.

## Comportamiento

**Actualización de presentación:** [Referencia IPA visible](REFERENCIA-IPA-MVP.md) sustituye la visualización inicial del APR por la referencia resaltada y permite consultar el APR en «Ver mi pronunciación». La evidencia histórica de este documento conserva las condiciones de cada entrega.

- Se mantiene XLSR como APR, sin cambiar pesos, precisión numérica ni decodificación CTC libre. La frase inglesa procede del STT y la IPA reconocida procede del audio; ninguna referencia reescribe esa IPA.
- El panel mantiene cada palabra con su IPA debajo al cambiar de línea. Solo los segmentos con diferencias llevan resaltado. Una ausencia de reconocimiento se representa con un guion, conservando vacía la cadena observada de ese segmento; no afirma que el estudiante omitiera un sonido. La [actualización de presentación e historial](CONVERSACION-IPA-MVP.md) documenta la simplificación visual, la eliminación de barras y la exclusión de muletillas.
- eSpeak recibe también la frase completa. Sus grupos se asignan a palabras únicamente si conservan el número de fronteras y cada grupo difiere como máximo en una unidad normalizada de alguna referencia aislada o del léxico de esa palabra. Si falla esa comprobación, se usan las referencias aisladas y las variantes disponibles. Esta salvaguarda no constituye una alineación contextual validada: tampoco resuelve todos los homógrafos.
- Hay variantes explícitas para `a`, `the`, `to`, `and`, `can`, `for`, `bought` y `read`. Se extraen de los datos de CMUdict distribuidos con `cmudict==1.1.3`; solo se incluyen esas ocho entradas y sus alternativas, junto con [la licencia de los datos](../../spikes/phonetic-evaluation/reference-variants-LICENSE.txt). El [archivo](../../spikes/phonetic-evaluation/reference-variants.json) conserva versión y hash SHA-256 del diccionario fuente. No se incorpora el wrapper Python ni otra dependencia. ARPAbet se convierte con el inventario existente, preservando AH0 como schwa; no se evalúa estrés léxico.
- Se elige la referencia con menor distancia, conservando todas las alternativas y la procedencia de la seleccionada. Una coincidencia con una alternativa lexical no demuestra que fuera la intención del hablante. No se generan variantes a partir del audio para obligar una coincidencia.
- Tolerancia interna fija de una unidad: las diferencias de hasta una unidad reciben subrayado tenue; las mayores conservan resaltado ámbar. No hay selector de sensibilidad en el producto. Es una tolerancia **visual y experimental**, no un porcentaje de acierto ni un umbral de confianza calibrado. Las diferencias pequeñas siguen visibles y no pasan a ser aciertos. La interfaz muestra «Pronunciación» y una leyenda breve; los detalles técnicos y de variantes quedan en estos documentos y en los DTO.
- Un reconocedor vacío, un símbolo desconocido o una referencia sin mapeo dejan la comparación no disponible. Se conserva la IPA nativa. La versión `ipa-variants-v2` añade exclusión de muletillas a `ipa-variants-v1`; la actual `ipa-variants-v3` añade la proyección de diferencias sobre la referencia. Utiliza el inventario inglés v2 y expande africadas de forma simétrica. Conserva contrastes, repeticiones y símbolos desconocidos.

## Límites y revisión

Gemma sigue atendiendo conversación, gramática y repeticiones. No se añade otra llamada por turno que compita con el tutor en su único slot. Su eventual revisión de frase + IPA sigue siendo un experimento posterior, no un juicio fonético validado. No se cambia el informe de pronunciación (`not_evaluated`).

El texto del STT y sus tiempos pueden equivocarse; segmentar por ellos no demuestra qué fonema produjo la persona en cada palabra. El léxico es pequeño y no cubre todas las variantes dialectales o reducciones. Comparar con la alternativa más próxima puede ocultar una diferencia semántica de un homógrafo: por eso no se declara pronunciación correcta.

La propuesta modifica voz/frontend de B y añade campos opcionales a `PhoneticWord` de A: `segments`, `reference_variants`, `reference_source`, `comparison_status` y `comparison_version`. Los mensajes anteriores siguen siendo aceptados por el consumidor nuevo; un consumidor antiguo que prohíba campos extra necesita actualizar su esquema antes de recibir los mensajes enriquecidos. Revisores: Nicolás (voz y presentación), Sebastián (DTO/esquema) e Ivan (referencias y comparación). La rama de Nicolás se conserva intacta y no se integra automáticamente. No se modifica la orquestación ni se introduce una llamada al LLM en la ruta fonética.

## Cierre voluntario con informe (ajuste de D-21)

«Terminar práctica» reemplaza el botón visible de cancelación. Tras confirmarlo, `POST /practices/:id/finish` detiene captura y reproducción, pasa a `processing`, recupera la transcripción del turno recibido que estuviera pendiente y genera el informe con hasta tres temas. Reutiliza el análisis ya disponible durante el repaso y conserva los logros registrados; los temas activos o pendientes quedan para repasar. No exige seguir repitiendo para publicar. Sin intervenciones utilizables, publica las categorías como no evaluadas. Usa la misma barrera de citas, borrado de temporales y reintento de publicación que el recorrido normal. El cliente abre el informe al completar.

`/cancel` conserva su semántica de aborto sin informe para errores de preparación y cancelación técnica. Desconectar el canal conserva también el comportamiento existente. No se reconstruyen informes de sesiones canceladas previamente cuyo audio ya se borró.

## Evidencia ejecutada en la primera entrega

- `uv run --locked pytest`: **51 aprobadas**. Advertencia existente de deprecación de Starlette/httpx.
- `npm test`: **3 archivos de pruebas aprobados**, incluidos compatibilidad de DTO y sensibilidad.
- `npm run build`: aprobado; advertencias de directivas `use client` de dependencias.
- Con `~/modelos-habla/venv-voz/bin/python`, `unittest discover -s spikes/phonetic-evaluation -p 'test_*.py' -v`: **71 aprobadas**. Incluyen variantes, contraste /b–p/, inserción, ausencia de reconocimiento, símbolos desconocidos, conservación de IPA y equivalencias de representación.
- Con el mismo entorno, `unittest discover -s servicios/voz -p 'test_*.py' -v`: **3 aprobadas**. Contexto con formas débiles, rechazo de grupos fusionados/desplazados y una sola inferencia acústica por turno.
- `python -m compileall -q servicios spikes/phonetic-evaluation`: aprobado.
- Chromium: panel con datos controlados en 1280×800 y 390×844, dos líneas, segmentos aislados, tres sensibilidades, referencias desplegables y ausencia de desbordamiento o errores JavaScript. Capturas temporales fuera de Git.
- Servicio actualizado real: Libra → Cohere → fonética sobre «I can read a book, and I bought the blue plate.». **11 palabras**, respuesta validada con los DTO nuevos, fuentes contextuales y lexicales, concatenación de segmentos idéntica a la IPA nativa en todas las palabras evaluadas. Audio sintético, no una medición de precisión ni una prueba humana.
- API y WebSocket con los servicios reales: turno con esa misma frase, recepción de `phonetics.turn` con las 11 palabras y sus segmentos, conservación de IPA y respuesta completa de Gemma/voz hasta `tutor.audio_ended`, sin `practice.error`. Se usó almacenamiento temporal y una introducción breve en el arnés de prueba, sin modificar los datos del usuario.

Pendientes: prueba con el micrófono real del usuario, anotación humana independiente, calibración de incertidumbre, evaluación de falsos señalamientos/cobertura y revisión de A/B. No se repitieron los experimentos públicos ni la prueba final; no se reclama mejora medida de detección.

## Evidencia del ajuste de producto y cierre voluntario

- `uv run --locked pytest`: **59 aprobadas**, con la advertencia existente de Starlette/httpx. Los ocho escenarios nuevos cubren cierre sin intervención, grabación en curso, ASR pendiente, tutor hablando, repaso activo, reintento de análisis, reintento de commit y agotamiento del reintento. Verifican cita, estado final, disponibilidad en historial, operación persistida, liberación del cupo y limpieza de temporales; los tests de cancelación técnica siguen aprobados.
- `npm test`: **3 archivos aprobados**; `npm run build`: aprobado, con las advertencias existentes de directivas `use client` en dependencias.
- Chromium, API y frontend con simuladores y datos separados: frase e IPA sin selector ni detalles técnicos; «Seguir practicando» cierra el diálogo; «Terminar y ver informe» abre el informe con la cita y el tema para repasar. Sin errores JavaScript; informe sin desbordamiento horizontal a 390×844.
- Modelos reales con almacenamiento temporal y audio sintético «Yesterday he go to the market and buy many apple.»: cierre antes del plazo, una sola intervención final conservada, informe con **tres temas** y citas verificadas contra esa transcripción, historial disponible y audio temporal eliminado. Se abrevia únicamente la presentación en el arnés. No es una medición de precisión ni una prueba humana con micrófono.
- La API habitual se reinicia desde esta rama tras comprobar que no hay práctica activa. Los datos existentes y la rama de Nicolás se conservan.

## Reproducción

Arranque habitual desde esta rama según el [README](../../README.md). Los modelos y entornos locales se reutilizan. El léxico pequeño ya está incluido con su procedencia y no requiere descargas. El DTO se regenera con `uv run --locked python -m habla.schema` y los fixtures con `uv run --locked python -m habla.fixtures`.

```sh
~/modelos-habla/venv-voz/bin/python -m unittest discover -s servicios/voz -p 'test_*.py' -v
~/modelos-habla/venv-voz/bin/python -m unittest discover -s spikes/phonetic-evaluation -p 'test_*.py' -v
```
