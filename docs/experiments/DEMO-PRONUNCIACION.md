# Demo local de pronunciación — SPEC-01 / SPEC-08

**Fecha:** 2026-12-05. **Responsable:** Ivan (C). **Estado:** banco experimental solicitado para probar el micrófono; separado de la aplicación y de las interfaces del MVP. No cierra S01-P-01/S08-P-01 ni constituye aceptación de S08-CA-*. [Arranque y requisitos](../../spikes/phonetic-evaluation/README.md#web-local-para-probar-el-micrófono).

## Qué permite probar

1. Elegir una de las cinco frases propuestas o escribir texto en inglés de hasta 180 caracteres.
2. Ver su IPA esperada, generada por eSpeak NG 1.52.0, voz `en-us`.
3. Grabar hasta 20 segundos o cargar audio. FFmpeg lo convierte a mono/16 kHz en memoria.
4. Ver la IPA reconocida directamente del audio por `facebook/wav2vec2-xlsr-53-espeak-cv-ft`, revisión `2c733782da5604684829819a5eb744c193fe9398`, sin condicionar esa decodificación al texto.
5. Examinar la alineación CTC y el GOP por unidad, con el perfil conservador experimental ya documentado. Se conservan las variantes IPA esperadas al mostrar las unidades; no se reemplaza schwa por la vocal primaria de una agrupación.

El modelo se carga una vez y se calienta antes de abrir el servidor. Se probó en RTX 5090, `cuda:1`, con el entorno fijado del experimento. La duración mostrada mide el análisis de esa solicitud; no es el estudio de latencia RNF-01. Modelo y referencia corren en este equipo. Los bytes de grabaciones y resultados no se escriben a disco ni se envían a proveedores; el reproductor del navegador mantiene su copia temporal hasta reemplazarla/cerrar la página.

Los umbrales se leen del perfil versionado en [evidencia inicial](results/s01-initial-evidence.json), no se recalibran al grabar. Solo L/P/TH/Z tienen umbral. Las demás unidades aparecen «Sin umbral»; «Sin señalamiento» no significa acierto. IPA libre, alineación y diferencias acústicas pueden equivocarse. La interfaz no emite nota global ni convierte una diferencia en corrección pedagógica aprobada.

## Hipótesis sobre lo que quiso decir el usuario

Ivan explicó la ruta prevista con Nicolás: hipótesis de texto → IPA esperada, comparada con APR acústico → IPA observada. El campo editable permite pegar esa hipótesis, sin integrar el módulo LLM de B. El texto de prueba conocido permite observar primero la parte acústica sin incertidumbre sobre el contenido solicitado.

Hipótesis para contrastar después, sin resultados todavía: admitir variantes legítimas de pronunciación y mantener varios candidatos de texto cuando su reconstrucción sea incierta. Una diferencia que depende del candidato debería conservarse como incierta. La reconstrucción tampoco debería reescribir gramática o vocabulario y atribuir luego al usuario las diferencias de esa reescritura. Ninguna de estas hipótesis se implementa automáticamente como regla pedagógica en esta demo.

## Comprobaciones ejecutadas

- 33 pruebas unitarias del módulo; nuevas comprobaciones de remuestreo real 48 kHz estéreo → 16 kHz mono, preservación de un tono de 440 Hz, rechazo de formatos/duraciones inválidos, validación de texto y conservación de variantes IPA al mostrarlas.
- Sintaxis JavaScript con `node --check spikes/phonetic-evaluation/web/app.js`; compilación Python y `git diff --check`.
- Chromium con micrófono simulado a partir de `ABA/arctic_a0003.wav` (validación pública, sin tocar prueba): grabación WebM, respuesta real de GPU, reproducción disponible, IPA libre y comparación por unidad. El dispositivo simulado puede repetir el archivo: no es una medición de precisión ni una grabación humana nueva.
- Carga WAV: HTTP 200. Silencio: HTTP 200 con aviso de señal baja y sin hipótesis ni tabla. Audio corrupto: HTTP 400. Origen externo: HTTP 403. Sin errores JavaScript durante el recorrido y sin desbordamiento horizontal a 390 px; inspección visual de escritorio y resultado.

**Pendiente:** el permiso y señal de micrófono físico del equipo de Ivan, revisión humana de pronunciación/tiempos, compatibilidad con otros navegadores y calidad pedagógica. Estas verificaciones técnicas no prueban que las señales del modelo sean errores reales ni sustituyen las [métricas de validación](EVALUACION-FONETICA-INICIAL.md).
