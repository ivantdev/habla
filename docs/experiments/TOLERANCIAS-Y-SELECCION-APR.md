# Selección provisional y tolerancias de pronunciación

**Seguimiento:** el [experimento del comité XEUS/base](COMITE-APR.md) ya fue ejecutado. Sus reglas de acuerdo obligatorio no mejoraron suficientemente la detección frente a la base conservadora; distingue reconocimiento libre de detección calibrada y concreta la propuesta para el MVP.

**Fecha:** 2026-12-05. **Responsable:** Ivan (C). **Estado:** investigación y auditoría experimental, sin cambiar el motor de producto ni la configuración de la demo. Aporta evidencia parcial para S01-CA-03/S01-CA-06 y S08-CA-01/S08-CA-07; no cierra esos criterios. Referencias: [demo](DEMO-PRONUNCIACION.md), [métricas](METRICS.md), [guía propuesta para B/C](PROPUESTA-ANCLAS-Y-GUIA.md).

## Decisión recomendada para llegar al MVP

Mantener **PhoneticXEUS como candidato principal** y **XLSR base como contraste de control**. KoelLabs permanece en la comparación experimental, pero estas lecturas no justifican preferirlo. XEUS aventajó a los demás en el total de las cuatro lecturas iniciales pegadas por Ivan; la base ganó ambas lecturas de «David bought…». No hay un ganador final ni un modelo que pueda emitir todas las correcciones con alta confianza. La diferencia agregada es pequeña y la métrica depende de la representación; no se debe elegir para cada frase el modelo que más coincida con la referencia y presentar esa selección como rendimiento de un motor fijo.

Propuesta de configuración inmediata: entrada original mono/16 kHz, inferencia float32, pesos congelados y CTC greedy sin léxico ni LM. Conservar IPA nativa y versión de la comparación. Priorizar representación homogénea y referencias alternativas por palabra, después calibrar detección. Ni un reconocedor más grande ni una distancia menor por sí solos cumplen RNF-03/RNF-06. El uso de dos motores como política del producto sigue siendo una propuesta: exige medir si mejora falsos señalamientos y cobertura frente a un solo motor.

El alcance actual sigue siendo **cinco anclas inglesas de texto conocido**, según C-09. La hipótesis del LLM de Nicolás pertenece al contexto esperado; no debe sustituir la evidencia acústica ni obligar al reconocedor a producir la pronunciación correcta. El soporte multilingüe del modelo tampoco valida automáticamente esta normalización inglesa para otros idiomas.

## Archivo de Ivan y configuraciones ejecutadas

Se analizó `habla-prueba-david-bought.webm`, dejado por Ivan en la raíz y excluido de Git. SHA-256: `2534a3a2daef8a7d7f91d89a7a2dd2607ca0580aefeb1f69073ad7180dc27ea2`. Una sola lectura de un solo hablante; se asume lectura correcta para contrastar reconocimiento. No hay transcripción fonética humana, escucha humana revisada ni etiqueta de comprensibilidad. No es un benchmark ni permite estimar precisión, recall, intervalos por hablante o sesgos entre poblaciones.

El archivo es Opus mono/48 kHz, unos 6,2 segundos. FFmpeg lo decodifica a mono/16 kHz. Pico absoluto 0,466, RMS 0,0367 y cero muestras con magnitud ≥ 0,999: no se observa saturación digital de salida. Esto no demuestra ausencia de ruido ni descarta procesamiento previo del micrófono/navegador.

Se ejecutaron **27 condiciones**: tres modelos × tres entradas × tres decodificaciones, en RTX 5090 (`cuda:1`). Revisiones, hashes PCM, entorno y resultados en [evidencia resumida](results/s01-tolerance-audit-evidence.json); logits/salidas completos locales en `data/apr/runs/ivan-david-options-v2/`. La condición original/greedy reproduce exactamente las IPA y comparaciones del servidor ya abierto.

| Entrada | XEUS | KoelLabs | Base anterior |
| --- | ---: | ---: | ---: |
| Original | 10 / 28 | 13 / 28 | 8 / 28 |
| Solo ganancia uniforme, ×2,040 | 10 / 28 | 13 / 28 | 8 / 28 |
| Solo recorte de extremos con margen de 200 ms | 10 / 28 | 14 / 28 | 8 / 28 |

Son ediciones/átomos de referencia con la normalización v2 actual. En **cada celda**, greedy y prefix beam de anchos 8/32 dieron la misma transcripción. Beam suma probabilidades de rutas CTC, poda a los 20 tokens más probables por frame más blank y no recibe texto, léxico ni LM; no se afirma haber probado todos los decodificadores posibles. La ganancia apuntó a RMS 0,08 y se limitó a pico 0,95. El recorte retuvo el intervalo 0,88–5,64 s usando energía por ventanas de 20 ms y margen de 200 ms; no es un VAD de voz validado. Las transformaciones se probaron por separado.

**Resultado:** conservar la captura original y greedy para este MVP experimental. Aumentar volumen o complejidad del decoder no aportó mejora en este caso. El recorte no se adopta a partir de esta muestra. No se ensayaron denoising, beam con LM, ajuste fino ni cuantización; tampoco se infiere que no puedan ayudar en otros datos.

## Primero corregir representación, después decidir tolerancia

La comparación actual ya agrupa longitud en las clases vocálicas definidas, flap con T, variantes de /l/, aspiración y nasalización. No evalúa estrés léxico. No es IPA estricta ni una medida completa de pronunciación. Debe conservarse junto a la salida nativa para poder auditar qué información perdió.

**Problema comprobado:** /tʃ/ y /dʒ/ pueden ser tokens únicos o secuencias de dos tokens según el modelo; la v2 no expande las africadas como sí hace con los diftongos. Se añadió una comparación candidata v3 al script de auditoría que expande CH → T+SH y JH → D+ZH en referencia e hipótesis. Las pruebas verifican que las tres grafías de la misma africada tienen distancia cero. Esto elimina dependencia del tokenizador; no equivale a validar todos los alófonos o las fronteras de palabra, y cambia el denominador.

En la salida **pegada por Ivan** de «She sees…», sin reinferir un audio que no se conserva aquí, el recálculo v3 da XEUS **5/27**, KoelLabs **6/27**, base **8/27**, frente a 7/26, 6/26 y 8/26 en v2. La diferencia de XEUS incluye el cambio de alineación global al representar igual la africada. No son nuevos resultados de GPU ni una mejora aprendida del modelo. Esta frase cambia incluso el orden de dos candidatos: los porcentajes de la pantalla no bastan para escoger motor. En «David bought…» no hay africadas y v3 no cambia los resultados.

La v3 queda **solo en auditoría**; la demo conserva v2 y sus resultados históricos. Antes de adoptarla hay que regenerar las comparaciones con una versión común y revisar la segmentación. Una alineación global de edición puede desplazar correspondencias entre palabras: no se debe convertir automáticamente cada sustitución de esa alineación en «pronunciaste X en esta palabra».

## Perfil de tolerancia propuesto

Tres decisiones distintas: equivalencia de representación, variante legítima y error pedagógico. No se reducen a «permitir un 20 % de diferencias».

| Situación | Tratamiento propuesto | Límite |
| --- | --- | --- |
| Diftongo/africada en uno o varios tokens; grafías IPA equivalentes | Normalizar de la misma forma en todos los modelos; conservar IPA original | No colapsar repeticiones reales ni borrar símbolos desconocidos |
| Aspiración, nasalización y oscuridad de /l/ | No emitir corrección por el rasgo aislado en esta tarea inglesa | No trasladar esta regla a idiomas con otros contrastes |
| Flap, consonante sin liberación audible y reducciones contextuales | Referencias alternativas por palabra/contexto, revisadas por B/C | No interpretar token ausente como prueba de omisión; tampoco eliminar todas las consonantes finales |
| `a`, `for`, `the` con formas fuertes/débiles | Lista finita de variantes por palabra y contexto en el catálogo | No equiparar globalmente /eɪ/, /a/, /ə/ o /ɔ/, /ɚ/ |
| Variantes dialectales, por ejemplo `bought` con /ɑ/ o /ɔ/ | Admitir alternativas documentadas del término | No aceptar /oʊ/ automáticamente ni fusionar todo el sistema vocálico |
| /b–p/, /v–b/, /s–z/, /ɪ–i/, /æ–ɛ/ | Conservar el contraste en el análisis; candidato a revisión si hay apoyo acústico | No convertir una diferencia del recognizer en diagnóstico humano ni tolerarla globalmente para subir puntuaciones |
| Desacuerdo de motores, alineación débil o sonido sin mapeo | Marcar incertidumbre/localmente no evaluado y medir cobertura | No contarlo como pronunciación correcta, ni invalidar toda la frase por contener diferencias |

Ejemplos documentados: Cambridge distingue las formas fuerte /eɪ/ y débil /ə/ del artículo `a` en su [muestra del diccionario](https://drupal-s3fs-prod.s3.eu-west-1.amazonaws.com/files/6613/8071/3231/cambridge-english-pronouncing-dictionary18-paperback-sample-pages.pdf). La entrada de [bought](https://dictionary.cambridge.org/dictionary/english/bought) presenta /bɑːt/ y /bɔt/ en sus diccionarios estadounidenses. Una única realización de eSpeak no abarca todas esas variantes. Las formas y sus contextos exactos siguen pendientes de revisión del catálogo de B/C.

Las distancias articulatorias PFER/FER pueden servir como **métrica secundaria**, conservando la distancia discreta y el desglose por contraste. [XEUS](https://github.com/changelinglab/PhoneticXeus#pronunciation-scoring) y la [guía de métricas de KoelLabs](https://koellabs.com/blog/phonemic-transcription-metrics) describen comparación por rasgos para distinguir sustituciones cercanas de lejanas. No se implementó PFER en esta auditoría. Una distancia pequeña entre /b/ y /p/ no implica equivalencia léxica ni permite decidir por sí sola la gravedad pedagógica. No se cambia la métrica oficial de detección de METRICS §2.

## Qué constituye evidencia suficiente para una corrección

1. La muestra es válida con errores permitidos; distinguir falta de señal de pronunciación diferente (RNF-14/RF-17).
2. La oportunidad conserva palabra, referencia y variantes revisadas, audio y contexto. La alineación orienta la ubicación, pero no demuestra por sí sola qué sonido ocurrió (RF-06).
3. El detector conserva evidencia del sonido esperado y competidores acústicos; el reconocimiento libre puede discrepar de la referencia sin que se fuerce la salida al texto.
4. Su umbral se elige **en validación etiquetada**, según RNF-03: máximo recall con precisión ≥ 0,70; reportar TR/FR/FA/TA, oportunidades no evaluadas, fallos, curvas y desgloses por L1/sonido. Si no se logra, declararlo. No usar un 80/90 % de posterior bruto como confianza de error.
5. La guía RNF-06 decide si el caso afecta significado o comprensión; una variante de acento legítima no genera corrección. Si el modelo no sustenta un diagnóstico producido, decir «tramo para revisar» y no inventar el fonema observado.

Una política de acuerdo XEUS/base sobre el **mismo contraste y tramo** puede reducir algunos señalamientos dudosos; es una hipótesis para comparar frente al detector individual, no una probabilidad ni una votación validada. Los motores comparten familias/datos y pueden equivocarse juntos. Su desacuerdo no convierte el sonido en acierto. No se transfieren umbrales GOP de la base a XEUS o KoelLabs; no se ha entrenado el [calibrador propuesto](PROPUESTA-CALIBRADOR-LIGERO.md).

## Siguiente contraste acotado

Para las cinco anclas, fijar referencias y variantes revisadas **antes** de medir el nuevo conjunto; conservar lecturas normales y ejemplos con contrastes cambiados deliberadamente, grabados en las mismas condiciones. Una alteración deliberada no es etiqueta hasta confirmar qué se oye. Un mínimo exploratorio manejable sería tres integrantes × cinco frases × dos lecturas normales = 30 audios, más diez controles de contraste por integrante = 30 controles: 60 grabaciones. El tamaño propuesto es de desarrollo, no una promesa estadística ni un requisito acordado.

Nicolás/Ivan anotan comprensibilidad, variantes aceptables y casos inciertos; un segundo revisor permite medir acuerdo. Las muestras usadas para crear reglas quedan en desarrollo y se reservan otras para confirmación, con voces separadas cuando sea posible. Estas lecturas de Ivan no se reutilizan como prueba independiente de reglas diseñadas a partir de ellas. Ejecutar los mismos motores/perfiles en todos los audios, medir falsos señalamientos, recall y cobertura, y congelar un perfil antes de prueba final. Tres integrantes no justifican conclusiones sobre muchos acentos; se mantienen los datos públicos y el límite de exposición de KoelLabs a L2-ARCTIC.

Se conserva así una ruta corta: representación coherente → variantes de las cinco anclas → detector conservador medido → adaptador. La integración real sigue sujeta a los contratos y decisiones B/C de S01-P-01/S08-P-01; esta auditoría no modifica módulos de A/B ni esas decisiones.

## Reproducción y verificaciones

Con pesos/entorno preparados según el [README del experimento](../../spikes/phonetic-evaluation/README.md), desde la raíz:

```sh
HF_HOME=data/apr/hf-cache HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 data/apr/.venv/bin/python spikes/phonetic-evaluation/audit_options.py --audio habla-prueba-david-bought.webm --text 'David bought a very big bag for the trip.' --device cuda:1 --output data/apr/runs/ivan-david-options-replay
```

`--output` debe ser nuevo. El audio debe existir localmente; no se distribuye en Git. Se guardan solo en esa carpeta los logits, vocabularios, PCM de las condiciones e informe. No se descarga ni utiliza prueba final, SpeechOcean, nuevos hablantes públicos ni proveedor externo. No hay ajuste fino ni selección automática de configuración.

Pasaron 43 pruebas del módulo, incluidas enumeración exhaustiva de rutas para comprobar el beam y sus repeticiones, equivalencia de africadas, conservación de contrastes y límite de ganancia/margen de recorte. Se comprobó compilación Python, enlaces locales y `git diff --check`. No se modificó el frontend/servidor ni se repitió la prueba de navegador para este cambio; el recorrido anterior de la demo no verifica una política de tolerancia. Pendientes escucha/anotación humana, referencias alternativas revisadas, calibración y evaluación independiente.
