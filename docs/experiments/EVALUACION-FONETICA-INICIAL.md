# Evaluación fonética inicial — SPEC-01 / SPEC-08

**Fecha:** 2026-12-05. **Responsable:** Ivan (C). **Estado:** resultados reales de validación y perfil experimental; no selección final, aceptación pedagógica ni integración productiva. [Código y comandos](../../spikes/phonetic-evaluation/README.md), [protocolo fijado](../../spikes/phonetic-evaluation/protocol.json), [métricas](METRICS.md), [investigación](INVESTIGACION-APR.md).

## Resultado y decisión de trabajo

El umbral global de GOP consigue precisión de 0,70 con una cobertura de errores demasiado baja. Cambiar el modelo sin cambiar la calibración no resuelve el problema. Calibrar umbrales **fijos por sonido** mejora el recall, pero sobreajusta con tan pocos hablantes. La opción más conservadora ensayada con XLSR alcanza **81,1 % de precisión y 5,7 % de recall en calibración**; al dejar fuera cada hablante obtiene **70,1 % y 5,2 %**. Es una base para continuar, no un resultado de alta cobertura ni evidencia de ausencia de sesgos.

Para acelerar el MVP se conserva la ruta wav2vec2 → CTC/GOP y se prepara C-05 fuera de línea. Este estudio inicial no entrenó un clasificador. El [experimento posterior autorizado](CALIBRADOR-LIGERO-RESULTADOS.md) sí lo hizo y no obtuvo una mejora suficiente para adoptarlo. Los umbrales por sonido son una exploración posterior al resultado global débil: deben revisarse en S01-P-01/S08-P-01 antes de sustituir el umbral global previsto por el plan. No se cambia el requisito ni se toca prueba para mejorar el resultado.

## Datos, particiones y permisos

L2-ARCTIC v5.0, habla leída y anotaciones manuales. Procedencia: [autores](https://psi.engr.tamu.edu/l2-arctic-corpus/) y [mirror público](https://huggingface.co/datasets/chikingsley/l2-arctic-release-v5.0), revisión `cc02fd37197966e5de11ad737f7affd577c61992`. El mirror incluye README y licencia original **CC BY-NC 4.0**; se conservan localmente. Cada ZIP se verificó contra el SHA-256 LFS de esa revisión. Esto comprueba la integridad del mirror, no una firma independiente de los autores.

| Partición | Hablantes | Uso realizado |
| --- | --- | --- |
| Entrenamiento reservado | ASI, BWC, EBVS, HJK, HQTV, MBMPS, NCC, RRBI, SKA, THV, YBAA, YDCK | Ninguno en este estudio; usados después en el [calibrador ligero](CALIBRADOR-LIGERO-RESULTADOS.md) |
| Validación | ABA, ERMS, HKK, LXC, PNV, SVBI | 150 grabaciones por hablante; calibración y análisis exploratorio |
| Prueba reservada | NJS, TLV, TNI, TXHC, YKWK, ZHAA | No descargada ni inferida |

Cero hablantes compartidos. Validación cubre árabe, español, coreano, chino, vietnamita e hindi: un hablante por L1, tres mujeres y tres hombres según los metadatos originales. **900 grabaciones, 29.757 fonemas esperados: 25.384 correctos, 3.632 sustituciones y 741 omisiones.** Otras **267 inserciones** se contabilizan aparte: no se inventa una oportunidad esperada ni se declara medida su detección. Ningún fallo de alineación en estas 900 muestras.

La secuencia canónica se reconstruye de los fonemas esperados del corpus. La anotación de error y los tiempos humanos se usan exclusivamente para contrastar la salida, nunca para calcular GOP o forzar los límites. Una [auditoría posterior de G2P](TRANSFERENCIA-G2P.md) comprobó mapeo y alineación desde texto, pero todavía falta medir su efecto sobre la detección con referencias revisadas.

## Modelos y métodos ejecutados

| Modelo | Revisión | Licencia declarada |
| --- | --- | --- |
| `facebook/wav2vec2-xlsr-53-espeak-cv-ft` | `2c733782da5604684829819a5eb744c193fe9398` | Apache 2.0 |
| `huper29/huper_recognizer` | `05884d75879e7d124a6fb4216d09e3d9d1058879` | MIT |
| `facebook/wav2vec2-lv-60-espeak-cv-ft` | `ae45363bf3413b374fecd9dc8bc1df0e24c3b7f4` | Apache 2.0 |
| `changelinglab/PhoneticXeus` | `ed64f14aeb0e903a80a825cf67a079aa8f93d3ac` | CC BY-NC-SA 4.0 |

Audio remuestreado a 16 kHz, inferencia float32, sin entrenamiento, prompts ni ASR textual. HuPER usa ARPAbet; se acepta su fusión `AO → AA` y `DX → T`, explícita y limitada. El vocabulario IPA se agrupa según `phonetics.py`: no se mide estrés léxico y quedan diferencias de inventario sin resolver.

Se probaron razón de posteriors sobre Viterbi CTC, posterior del fonema esperado sobre estados no blank y **GOP-CTC-AF-SD**, que marginaliza alineaciones y enumera sustitución/borrado de una unidad, siguiendo [Cao et al., Interspeech 2024](https://www.isca-archive.org/interspeech_2024/cao24b_interspeech.pdf). No se implementó SDI con inserciones arbitrarias. También se probó exigir desacuerdo del reconocimiento libre. La enumeración de rutas pequeñas verifica tanto Viterbi como el denominador de AF-SD.

Durante la auditoría se corrigió el separador `|` de HuPER: no es un fonema desconocido, se marginaliza con blank. Sus resultados `v1` previos a la corrección no se usan como comparación válida. Se añadieron pruebas de regresión y se repuntuó sin repetir la inferencia.

PhoneticXEUS cargó todos sus pesos safetensors estrictamente y mantuvo autocondicionamiento en capas 4/8/12. Se fijó también el código local para que su wrapper no descargara `pxeus` desde una revisión flotante. Se evitó el cargador remoto incompatible con Transformers 5 sin modificar el modelo upstream. Su inventario descompone diftongos: se alinean átomos y se agregan a la misma oportunidad ARPAbet. Esa adaptación y sus variantes incompletas limitan la comparación; el diagnóstico de fonemas producidos no se mide para este modelo.

## Resultados de calibración

Selección de umbral global según METRICS: máximo recall con precisión ≥ 0,70. Aquí se muestra la razón de posteriors alineada, conservando todos los fonemas en el denominador:

| Modelo | TR | FR | FA | TA | Precisión | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| XLSR | 75 | 32 | 4.298 | 25.352 | 70,1 % | 1,7 % |
| HuPER, separadores corregidos | 29 | 12 | 4.344 | 25.372 | 70,7 % | 0,7 % |
| LV60 | 11 | 4 | 4.362 | 25.380 | 73,3 % | 0,3 % |
| PhoneticXEUS, adaptación atómica | 3 | 3 | 4.370 | 25.381 | 50,0 % | 0,07 % |

AF-SD con umbral global tampoco resuelve la baja detección: XLSR 22 TR/6 FR y HuPER corregido 35 TR/15 FR. Los resultados de todos los métodos, umbrales, curvas locales y hashes quedan en los artefactos de cada ejecución.

GOP en segmentos reconocidos libremente tampoco alcanzó 0,70 con un umbral global. PhoneticXEUS con posterior global consiguió 1 TR/0 FR: el 100 % sobre una sola detección no es evidencia de rendimiento útil. Estos resultados describen esta adaptación y puntuación, no una clasificación general de calidad de los reconocedores.

Para umbrales por sonido se exige soporte de al menos 20 detecciones en tres hablantes. Los sonidos sin ese soporte no emiten detecciones; sus oportunidades siguen en las métricas, evitando mejorar recall por exclusión. Se utiliza GOP de posterior, sin red/clasificador adicional:

| Modelo y objetivo al calibrar | TR | FR | Precisión en calibración | Recall en calibración | Precisión al excluir un hablante | Recall al excluir un hablante |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| XLSR, 0,70 | 703 | 290 | 70,8 % | 16,1 % | 58,1 % | 13,6 % |
| HuPER, 0,70 | 686 | 284 | 70,7 % | 15,7 % | 58,4 % | 12,1 % |
| LV60, 0,70 | 468 | 190 | 71,1 % | 10,7 % | 55,8 % | 7,3 % |
| PhoneticXEUS, 0,70 | 215 | 88 | 71,0 % | 4,9 % | 60,8 % | 3,7 % |
| XLSR, 0,80 | 249 | 58 | 81,1 % | 5,7 % | 70,1 % | 5,2 % |
| HuPER, 0,80 | 317 | 78 | 80,3 % | 7,2 % | 67,6 % | 4,3 % |
| LV60, 0,80 | 178 | 43 | 80,5 % | 4,1 % | 71,3 % | 3,9 % |
| PhoneticXEUS, 0,80 | 65 | 15 | 81,3 % | 1,5 % | 70,0 % | 1,4 % |

El objetivo 0,80 es una variante conservadora exploratoria; no reemplaza la meta oficial de 0,70 ni se presenta como el umbral óptimo de METRICS. La comprobación excluyendo un hablante recalibra únicamente con los otros cinco. Sigue siendo un análisis en validación, ya explorada, y no una prueba final independiente.

Para XLSR/0,80: bootstrap de 2.000 remuestreos por hablante, semilla 20261205. IC95 % de precisión en calibración **75,2–85,2 %**; al excluir un hablante, **59,3–76,8 %**. El intervalo amplio impide afirmar precisión ≥0,70 para usuarios nuevos. Los sonidos habilitados son `/l, p, θ, z/`; los umbrales y el soporte se conservan en el perfil experimental. El diagnóstico del sonido producido sigue siendo débil y se omite en el adaptador normalizado.

### Sesgos y criterio pedagógico

Desglose XLSR/0,80 en calibración; los conteos son pequeños y L1 está confundida con hablante:

| L1 | TR | FR | Precisión |
| --- | ---: | ---: | ---: |
| Árabe | 18 | 9 | 66,7 % |
| Chino | 51 | 11 | 82,3 % |
| Hindi | 62 | 13 | 82,7 % |
| Coreano | 37 | 10 | 78,7 % |
| Español | 58 | 7 | 89,2 % |
| Vietnamita | 23 | 8 | 74,2 % |

No se afirma bajo sesgo, generalización a otras L1 ni eficacia pedagógica. Las etiquetas `*` de L2-ARCTIC incluyen desviaciones del acento de referencia, incluso sin cambio de identidad fonémica: **no equivalen automáticamente a errores RNF-06**. La guía de B/C y sus casos comprensibles son indispensables antes de emitir correcciones al usuario. SpeechOcean762 permanece para contraste posterior, con error = 0 y acento = 1 según METRICS; no se ha ejecutado ni se han usado sus etiquetas para ajustar.

La separación por hablante corresponde a nuestros experimentos; no se auditó exhaustivamente la procedencia de entrenamiento de cada checkpoint. No equivale a demostrar ausencia de contaminación del preentrenamiento.

## Recursos y reproducibilidad

Linux x86_64, Python 3.12.12, PyTorch 2.14.1+cu130, Transformers 5.26.0, praatio 6.2.2; [lock del entorno](../../spikes/phonetic-evaluation/requirements.lock). Inferencias de validación en RTX 4090 con driver 620.85.02. El primer intento en la 5090 falló por memoria ocupada por otro proceso; se cambió de GPU sin detenerlo. No se contabiliza ese fallo como resultado fonético.

La comprobación técnica inicial en RTX 5090, sobre un único audio público de LibriSpeech de 5,855 s, produjo IPA: tres forwards calientes de unos 13 ms y pico asignado de 1,44 GB en CUDA. Excluye preprocesamiento, decodificación, carga y cola: **no es la medición de latencia del producto RNF-01**. El primer forward tardó 13,89 s; importa calentar el modelo antes de la demo.

`data/apr/` conserva audios, modelos, manifiestos, logits y predicciones; está ignorado por Git. Los resultados resumidos con hashes se guardan en [evidencia JSON](results/s01-initial-evidence.json). Las curvas completas quedan en cada `data/apr/runs/*/*-pr.json`; el README documenta cómo regenerarlas.

## Validez de anclas: comprobación controlada

Con el modelo XLSR se generaron 120 casos por condición: silencio, ruido sin voz, audio limitado al primer 25 % y referencia de otro texto. Se usaron los primeros 20 enunciados por hablante de validación; los 900 originales se trataron como positivos. La política se calibró con objetivo técnico de falso inválido ≤1 %, aún no acordado como aceptación de producto. Selección: RMS ≥0,001 y posterior medio esperado ≤3 nats; la cobertura por coincidencia no aportó filtro adicional.

Resultado: **0/900 falsos inválidos y 0/480 falsos válidos**. Los **865 originales con errores fonéticos anotados** siguieron siendo válidos. Al dejar fuera un hablante y calibrar con los otros cinco también hubo cero fallos en estos casos. Bootstrap por hablante da intervalos nulos por no haber fallos observados; no acota fallos raros ni nuevas condiciones.

Otros 120 casos con voz y ruido a 0 dB se dejaron sin etiqueta de evaluabilidad: se aceptaron 72. Esto es una tasa de aceptación de estrés, no exactitud. Los negativos sintéticos son fuertes: no prueban detección de pequeños truncados, reverberación, micrófonos reales o textos muy parecidos. Falta la revisión y grabación con B antes de cerrar RNF-14/S08-CA-03.

## Integración y evidencia pendiente

- **S01-CA-01:** manifiesto, partición de 24 hablantes sin solapamiento y hashes ejecutados; procedencia/licencia declarada del mirror documentada.
- **S01-CA-02:** selección, empates, denominadores y caso sin detecciones comprobados; meta numérica observada en calibración con recall y límites visibles.
- **S01-CA-03:** no se ejecutó Azure: no hay acceso/presupuesto confirmado. No se inventa comparación externa.
- **S08-CA-04:** normalización C-05 verificada con fixtures: conserva oportunidades, unidades no calibradas y referencias; no satisface por sí sola integración de audio real.
- **S01-CA-06/S08-CA-03:** evidencia técnica controlada de validez registrada; pendientes anclas/micrófono reales, revisión y criterios acordados.
- **S08-CA-01/05/06/07:** pendientes de integración, concurrencia/publicación y revisión pedagógica. No se marcan satisfechos por estas pruebas unitarias.

Próximos pasos para un MVP útil: cerrar las cinco anclas y la guía con B; medir validez con silencio, truncado, ruido, texto distinto y pronunciación incorrecta pero evaluable; comprobar G2P/alineación y la evidencia temporal de esas anclas; revisar el perfil preliminar; conectar mediante Audio/Evaluator sin modificar módulos ajenos. No procede publicar correcciones a partir de esta calibración sin esos pasos.

Se preparó una [propuesta de anclas y guía](PROPUESTA-ANCLAS-Y-GUIA.md) para concretar la revisión. El [calibrador ligero propuesto](PROPUESTA-CALIBRADOR-LIGERO.md) fue posteriormente autorizado y entrenado: [resultados y límites](CALIBRADOR-LIGERO-RESULTADOS.md).
