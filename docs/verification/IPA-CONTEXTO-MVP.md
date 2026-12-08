# IPA del MVP: contexto, variantes y resaltado

**Fecha:** 2026-12-08. **Rama:** `ivan/s08-ipa-contexto`, basada en `nicolas/s05-mvp-producto` (`c8f0615`). Cambio solicitado por Ivan sobre [D-21](../REQUIREMENTS.md), con referencias a RF-06, RNF-04/05/06 y S08-CA-01/02/04/07. No acredita la validación pedagógica ni cierra estos criterios.

## Comportamiento

- Se mantiene XLSR como APR, sin cambiar pesos, precisión numérica ni decodificación CTC libre. La frase inglesa procede del STT y la IPA reconocida procede del audio; ninguna referencia reescribe esa IPA.
- El panel muestra la frase y debajo la IPA espaciada por palabra. Solo los segmentos con diferencias llevan resaltado. Una ausencia de reconocimiento se representa con `∅`, conservando vacía la cadena observada de ese segmento; no afirma que el estudiante omitiera un sonido.
- eSpeak recibe también la frase completa. Sus grupos se asignan a palabras únicamente si conservan el número de fronteras y cada grupo difiere como máximo en una unidad normalizada de alguna referencia aislada o del léxico de esa palabra. Si falla esa comprobación, se usan las referencias aisladas y las variantes disponibles. Esta salvaguarda no constituye una alineación contextual validada: tampoco resuelve todos los homógrafos.
- Hay variantes explícitas para `a`, `the`, `to`, `and`, `can`, `for`, `bought` y `read`. Se extraen de los datos de CMUdict distribuidos con `cmudict==1.1.3`; solo se incluyen esas ocho entradas y sus alternativas, junto con [la licencia de los datos](../../spikes/phonetic-evaluation/reference-variants-LICENSE.txt). El [archivo](../../spikes/phonetic-evaluation/reference-variants.json) conserva versión y hash SHA-256 del diccionario fuente. No se incorpora el wrapper Python ni otra dependencia. ARPAbet se convierte con el inventario existente, preservando AH0 como schwa; no se evalúa estrés léxico.
- Se elige la referencia con menor distancia, conservando todas las alternativas y la procedencia de la seleccionada. Una coincidencia con una alternativa lexical no demuestra que fuera la intención del hablante. No se generan variantes a partir del audio para obligar una coincidencia.
- Sensibilidad alta/media/baja: las diferencias de hasta 0/1/2 unidades, respectivamente, reciben subrayado tenue; las mayores conservan resaltado ámbar. Es una tolerancia **visual y experimental**, no un porcentaje de acierto ni un umbral de confianza calibrado. Las diferencias pequeñas siguen visibles y no pasan a ser aciertos.
- Un reconocedor vacío, un símbolo desconocido o una referencia sin mapeo dejan la comparación no disponible. Se conserva la IPA nativa. La normalización `ipa-variants-v1` utiliza el inventario inglés v2 y expande africadas de forma simétrica; conserva contrastes, repeticiones y símbolos desconocidos.

## Límites y revisión

Gemma sigue atendiendo conversación, gramática y repeticiones. No se añade otra llamada por turno que compita con el tutor en su único slot. Su eventual revisión de frase + IPA sigue siendo un experimento posterior, no un juicio fonético validado. No se cambia el informe de pronunciación (`not_evaluated`).

El texto del STT y sus tiempos pueden equivocarse; segmentar por ellos no demuestra qué fonema produjo la persona en cada palabra. El léxico es pequeño y no cubre todas las variantes dialectales o reducciones. Comparar con la alternativa más próxima puede ocultar una diferencia semántica de un homógrafo: por eso no se declara pronunciación correcta.

La propuesta modifica voz/frontend de B y añade campos opcionales a `PhoneticWord` de A: `segments`, `reference_variants`, `reference_source`, `comparison_status` y `comparison_version`. Los mensajes anteriores siguen siendo aceptados por el consumidor nuevo; un consumidor antiguo que prohíba campos extra necesita actualizar su esquema antes de recibir los mensajes enriquecidos. Revisores: Nicolás (voz y presentación), Sebastián (DTO/esquema) e Ivan (referencias y comparación). La rama de Nicolás se conserva intacta y no se integra automáticamente. No se modifica la orquestación ni se introduce una llamada al LLM en la ruta fonética.

## Evidencia ejecutada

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

## Reproducción

Arranque habitual desde esta rama según el [README](../../README.md). Los modelos y entornos locales se reutilizan. El léxico pequeño ya está incluido con su procedencia y no requiere descargas. El DTO se regenera con `uv run --locked python -m habla.schema` y los fixtures con `uv run --locked python -m habla.fixtures`.

```sh
~/modelos-habla/venv-voz/bin/python -m unittest discover -s servicios/voz -p 'test_*.py' -v
~/modelos-habla/venv-voz/bin/python -m unittest discover -s spikes/phonetic-evaluation -p 'test_*.py' -v
```
