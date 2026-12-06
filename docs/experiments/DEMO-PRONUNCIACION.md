# Demo local de pronunciación — SPEC-01 / SPEC-08

**Fecha:** 2026-12-05. **Responsable:** Ivan (C). **Estado:** banco experimental solicitado para probar el micrófono; separado de la aplicación y de las interfaces del MVP. No cierra S01-P-01/S08-P-01 ni constituye aceptación de S08-CA-*. [Arranque y requisitos](../../spikes/phonetic-evaluation/README.md#web-local-para-probar-el-micrófono).

## Qué permite probar

1. Elegir una de las cinco frases propuestas o escribir texto en inglés de hasta 180 caracteres.
2. Ver su IPA esperada, generada por eSpeak NG 1.52.0, voz `en-us`.
3. Grabar hasta 20 segundos o cargar audio. FFmpeg lo convierte a mono/16 kHz en memoria.
4. Comparar las IPA nativas de PhoneticXEUS, KoelLabs English y la base anterior sobre exactamente el mismo PCM. El texto no condiciona la decodificación libre.
5. Ver la distancia a la referencia en un inventario común, bajo el supuesto solicitado de que la lectura es correcta. Descargar la grabación o volver a comparar el mismo audio, incluso con otra hipótesis de texto.
6. Examinar la alineación CTC por unidad. Solo la base anterior conserva su perfil GOP experimental; no se transfieren sus umbrales a los modelos nuevos. Se conservan las variantes IPA esperadas al mostrar las unidades.

Los modelos se cargan una vez y se calientan antes de abrir el servidor. Se probó en RTX 5090, `cuda:1`, con el entorno fijado del experimento. La duración mostrada mide el análisis de esa solicitud; no es el estudio de latencia RNF-01. Modelos y referencia corren en este equipo. El servidor no escribe grabaciones/resultados a disco ni los envía a proveedores; el navegador mantiene una copia temporal y permite descargarla explícitamente. El script de comprobación pública sí guarda sus resultados en el directorio local indicado.

Los umbrales se leen del perfil versionado en [evidencia inicial](results/s01-initial-evidence.json), no se recalibran al grabar. Solo L/P/TH/Z tienen umbral. Las demás unidades aparecen «Sin umbral»; «Sin señalamiento» no significa acierto. IPA libre, alineación y diferencias acústicas pueden equivocarse. La interfaz no emite nota global ni convierte una diferencia en corrección pedagógica aprobada.

## Modelos y comparación de reconocimiento

| Modelo | Revisión inmutable | Licencia |
| --- | --- | --- |
| `changelinglab/PhoneticXeus` | `ed64f14aeb0e903a80a825cf67a079aa8f93d3ac` | CC-BY-NC-SA-4.0 |
| `KoelLabs/xlsr-english-01` | `67d248e15989203d3538ae04e8d2cf44f5b3edad` | AGPL-3.0 |
| `facebook/wav2vec2-xlsr-53-espeak-cv-ft` | `2c733782da5604684829819a5eb744c193fe9398` | Apache-2.0 |

XEUS usa el cargador local revisado del estudio inicial, con autocondicionamiento y pesos estrictos. KoelLabs/base usan su extractor oficial y Transformers; todos reciben mono/16 kHz, float32, inferencia sin entrenamiento y CTC greedy. Se verifica la identidad del PCM con SHA-256 en cada respuesta. KoelLabs ya pudo descargarse tras habilitar el acceso y verificar el hash LFS de los pesos.

La métrica de esta pantalla es distancia de Levenshtein respecto al texto esperado, con `english-atoms-v2-ignore-nasalization-aspiration` en `recognition.py`: los diftongos se dividen, las variantes explícitas del inventario se agrupan, se omiten aspiración y nasalización, y /ɝ/ y /ɚ/ comparten ER. Motivo: comparar IPA estrecha de XEUS con una referencia fonémica inglesa sin penalizar esos rasgos por sí solos. Esta simplificación pierde detalles fonéticos; las salidas nativas se muestran intactas. Los símbolos sin mapeo conservan identidad y cuentan como diferencias. CTC colapsa repeticiones antes de normalizar; no se borran repeticiones fonéticas reales.

El denominador común cuenta átomos normalizados de la referencia. No se compara con PER ARPAbet del estudio anterior, no es probabilidad de acierto y puede superar 100 % si hay muchas inserciones. Referencia conocida y supuesto de lectura correcta permiten contrastar hipótesis, pero no aportan una transcripción humana independiente ni confianza calibrada. No se seleccionó automáticamente un modelo ni se ajustaron umbrales.

## Comprobación técnica de seis muestras

`compare_samples.py` selecciona la primera anotación por nombre de cada hablante de validación: `ABA`, `ERMS`, `HKK`, `LXC`, `PNV`, `SVBI`, todos `arctic_a0003`. Mismo texto de lectura; seis L1, partición y revisión del corpus fijadas en [protocol.json](../../spikes/phonetic-evaluation/protocol.json). Comando y hashes quedan en [evidencia resumida](results/s01-demo-three-models-evidence.json); informe completo local en `data/apr/runs/demo-three-models-v2/report.json`.

| Modelo | Ediciones / 234 átomos esperados | Distancia relativa |
| --- | --- | --- |
| PhoneticXEUS | 30 / 234 | 12,8 % |
| KoelLabs English | 31 / 234 | 13,2 % |
| Base anterior | 55 / 234 | 23,5 % |

**Alcance:** comprobación de funcionamiento y comparación homogénea; aporta evidencia exploratoria para S01-CA-03 y S08-CA-01 sin cerrarlos. El texto canónico no transcribe necesariamente los sonidos producidos; seis muestras del mismo texto son insuficientes para elegir ganador. [KoelLabs declara entrenamiento con L2-ARCTIC](https://huggingface.co/KoelLabs/xlsr-english-01). No se usó la partición de prueba ni SpeechOcean. Las nuevas grabaciones del usuario permiten una comparación exploratoria adicional fuera de esas muestras; falta un conjunto independiente con transcripción fonética revisada para afirmar rendimiento general o pocos sesgos.

El intento técnico v1 quedó conservado localmente: penalizaba nasalización/aspiración y no es comparable con v2. Se corrigió la regla de representación para todos los modelos, sin modificar los audios ni ajustar reglas por muestra.

## Condiciones de acceso de KoelLabs

La [página del modelo](https://huggingface.co/KoelLabs/xlsr-english-01) exige compartir información de Hugging Face con sus autores; el acceso estándar comparte usuario/correo, según la [documentación de acceso restringido](https://huggingface.co/docs/hub/models-gated). No se conserva aquí copia del formulario exacto aceptado por Ivan ni se encontraron condiciones adicionales en los metadatos de la tarjeta consultada.

La licencia declarada es [AGPL-3.0](https://choosealicense.com/licenses/agpl-3.0/): permite uso privado y comercial, exige conservar avisos/licencia y establece obligaciones de fuente y misma licencia al distribuir obras cubiertas; una versión modificada ofrecida por red debe ofrecer su código fuente correspondiente a esos usuarios. No se concluye aquí cómo se extenderían esas obligaciones a una futura arquitectura del producto. La inferencia de esta demo es local, sin envío de grabaciones a HF/KoelLabs.

## Hipótesis sobre lo que quiso decir el usuario

Ivan explicó la ruta prevista con Nicolás: hipótesis de texto → IPA esperada, comparada con APR acústico → IPA observada. El campo editable permite pegar esa hipótesis, sin integrar el módulo LLM de B. El texto de prueba conocido permite observar primero la parte acústica sin incertidumbre sobre el contenido solicitado.

Hipótesis para contrastar después, sin resultados todavía: admitir variantes legítimas de pronunciación y mantener varios candidatos de texto cuando su reconstrucción sea incierta. Una diferencia que depende del candidato debería conservarse como incierta. La reconstrucción tampoco debería reescribir gramática o vocabulario y atribuir luego al usuario las diferencias de esa reescritura. Ninguna de estas hipótesis se implementa automáticamente como regla pedagógica en esta demo.

## Comprobaciones ejecutadas

- 39 pruebas unitarias del módulo; incluyen remuestreo real 48 kHz estéreo → 16 kHz mono, preservación de un tono de 440 Hz, rechazo de formatos/duraciones inválidos, validación de texto y conservación de variantes IPA. Nuevas pruebas de representación común, símbolos desconocidos, repeticiones CTC y conservación de ediciones; cambiar el texto esperado no cambia el reconocimiento libre del audio.
- Sintaxis JavaScript con `node --check spikes/phonetic-evaluation/web/app.js`; compilación Python y `git diff --check`.
- Chromium con micrófono simulado a partir de `ABA/arctic_a0003.wav` (validación pública, sin tocar prueba): grabación WebM, tres respuestas reales de GPU, hashes PCM iguales, tres distancias, reproducción y cambio entre detalles XEUS/KoelLabs. El dispositivo simulado puede repetir el archivo: no es una medición de precisión ni una grabación humana nueva.
- Carga WAV: HTTP 200. Silencio: HTTP 200 con aviso de señal baja y sin hipótesis ni tabla. Audio corrupto: HTTP 400. Origen externo: HTTP 403. Sin errores JavaScript durante el recorrido y sin desbordamiento horizontal a 390 px; inspección visual de escritorio y resultado.

**Pendiente:** el permiso y señal de micrófono físico del equipo de Ivan, revisión humana de pronunciación/tiempos, compatibilidad con otros navegadores y calidad pedagógica. Estas verificaciones técnicas no prueban que las señales del modelo sean errores reales ni sustituyen las [métricas de validación](EVALUACION-FONETICA-INICIAL.md).

**Seguimiento:** [auditoría de tolerancias y selección provisional](TOLERANCIAS-Y-SELECCION-APR.md), con el archivo de micrófono entregado por Ivan, 27 condiciones de inferencia y una comparación candidata de africadas. No cambia la configuración ni la normalización v2 de esta demo.
