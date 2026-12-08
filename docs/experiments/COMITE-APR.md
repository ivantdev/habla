# Comité XEUS + XLSR: experimento y decisión para el MVP

**Fecha:** 2026-12-05. **Responsable:** Ivan (C). **Estado:** experimento solicitado y ejecutado; propuesta de incorporación, sin integrar módulos de A/B ni cerrar S01-P-01/S08-P-01. Evidencia parcial para S01-CA-02/S01-CA-03 y S08-CA-01/S08-CA-04. [Evidencia reproducible](results/s01-committee-evidence.json), [perfil experimental](results/s01-committee-experimental-profile.json), [métricas](METRICS.md).

## Decisión

**No adoptar el acuerdo obligatorio de XEUS y XLSR como detector principal del MVP.** Las reglas probadas reducen falsos señalamientos a costa de perder demasiados errores anotados. El comité estricto apenas mejora la precisión puntual frente a la base conservadora, sin una mejora de precisión concluyente en este conjunto.

Mantener la base GOP conservadora como **línea de trabajo del detector**, con sus limitaciones, y XEUS como **contraste experimental**. La preferencia anterior por XEUS como reconocedor libre no implica que sea el mejor detector calibrado de errores. Son tareas y métricas diferentes. Tampoco se ha validado que esta base sea suficiente para el informe pedagógico: su recall es bajo y el intervalo de precisión es amplio.

La arquitectura de dos rutas puede conservar ambas hipótesis, versiones e intervalos. Por ahora, no convertir su acuerdo en «alta confianza», ni usar su desacuerdo como veto obligatorio. La adopción de otra fusión requiere evidencia nueva; este resultado no descarta todos los comités posibles.

## Datos, entradas y separación de voces

Se reutilizaron las mismas 900 muestras anotadas de validación de L2-ARCTIC, 29.757 oportunidades canónicas: **4.373 errores anotados y 25.384 oportunidades etiquetadas correctas**. Partición fijada en [protocol.json](../../spikes/phonetic-evaluation/protocol.json): ABA (árabe), ERMS (español), HKK (coreano), LXC (chino), PNV (vietnamita), SVBI (hindi). La revisión del mirror es `cc02fd37197966e5de11ad737f7affd577c61992`, licencia CC-BY-NC-4.0.

| Modelo | Revisión | Licencia |
| --- | --- | --- |
| `facebook/wav2vec2-xlsr-53-espeak-cv-ft` | `2c733782da5604684829819a5eb744c193fe9398` | Apache-2.0 |
| `changelinglab/PhoneticXeus` | `ed64f14aeb0e903a80a825cf67a079aa8f93d3ac` | CC-BY-NC-SA-4.0 |

No se ejecutó nueva inferencia pública: se reutilizaron puntuaciones GOP, hipótesis agrupadas e intervalos de ambos modelos. Se verificaron revisión, protocolo, manifiesto, hashes del audio/anotación, duración, referencia, orden y todas las oportunidades entre motores. Cero enunciados fallidos en las fuentes. El emparejamiento no elimina casos desfavorables.

Los umbrales se ajustan por sonido esperado usando el GOP posterior de cada modelo, mínimo 20 detecciones y tres hablantes de apoyo. No se promedian puntuaciones de escalas diferentes ni se entrena un clasificador. Además del ajuste sobre todo el conjunto, se ejecutan **seis folds dejando fuera un hablante de validación**: cada umbral y soporte se recalculan con las otras cinco voces. Las etiquetas y tiempos humanos no llegan a `classify`; se usan para calibrar/evaluar, no para construir la decisión acústica.

No es prueba final: ya hubo estudios previos sobre estas voces. Seis hablantes, uno por L1, no permiten separar efectos de lengua y hablante ni afirmar pocos sesgos. Las diferencias etiquetadas del corpus no equivalen automáticamente a errores de comprensión de RNF-06. La exposición de los modelos preentrenados a datos externos tampoco se elimina con nuestra partición.

## Reglas comparadas

El [protocolo v1](../../spikes/phonetic-evaluation/committee_protocol.json) fija dos motores individuales y dos comités. Tras observar la pérdida de recall, la [extensión v2](../../spikes/phonetic-evaluation/committee_protocol_v2.json) añade el comparador conservador anterior y la calibración conjunta. Es una extensión exploratoria, no confirmación independiente; v1 y sus resultados se conservan localmente.

- **Base / XEUS:** umbrales independientes por sonido, objetivo de precisión 0,70 en calibración.
- **Base conservadora (`base_p80`):** procedimiento anterior con objetivo 0,80 en calibración; la meta oficial continúa siendo 0,70. No se cambia el objetivo para presentar el comité como ganador.
- **Base corroborada:** el umbral de la base señala diferencia; ambos reconocedores discrepan de la referencia, proponen la misma alternativa agrupada y sus intervalos se solapan o distan como máximo 80 ms.
- **Ambos calibrados:** regla anterior y, además, XEUS supera su propio umbral independiente.
- **Acuerdo calibrado:** misma corroboración acústica; umbral de la base ajustado solo con los casos elegibles de las cinco voces de calibración. El hablante excluido no participa en esa selección.

La igualdad de alternativas expande diftongos y africadas en ambos lados. `<other>`, hipótesis sin mapeo y desacuerdos no corroboran. Los 80 ms son una regla fija exploratoria, no una tolerancia temporal validada. Las hipótesis proceden de las agrupaciones/alineaciones GOP ya existentes, con sus límites de inventario; no se afirma que sean diagnóstico fiable de fonemas producidos. No se evaluó un comité basado en nuevas alineaciones aprendidas, otras ponderaciones o ajuste fino.

## Resultados en las voces excluidas

Cada oportunidad se predice una vez con umbrales ajustados sin su hablante. Precisión: errores anotados entre señalamientos. Recall: errores detectados entre **los 4.373 errores**, incluidos los abstencionados. Los porcentajes no son probabilidades de que una lectura completa sea correcta.

| Variante | TR | FR | Precisión | Recall | Cobertura evaluada |
| --- | ---: | ---: | ---: | ---: | ---: |
| Base, calibración 0,70 | 594 | 429 | 58,1 % | 13,58 % | 30,2 % |
| XEUS, calibración 0,70 | 160 | 103 | 60,8 % | 3,66 % | 15,3 % |
| Base conservadora | 227 | 97 | 70,1 % | 5,19 % | 9,8 % |
| Base corroborada | 94 | 58 | 61,8 % | 2,15 % | 24,0 % |
| Ambos calibrados | 42 | 17 | 71,2 % | 0,96 % | 11,6 % |
| Acuerdo calibrado | 44 | 42 | 51,2 % | 1,01 % | 11,4 % |

El comité estricto elimina 80 falsos señalamientos frente a la base conservadora, pero pierde **185 detecciones verdaderas**. Sus 59 señalamientos son insuficientes para sostener una precisión estable entre voces. IC 95 % por bootstrap de hablantes, 2.000 remuestras, semilla 20261205:

- Base conservadora: precisión 59,3–76,8 %; recall 2,95–7,55 %.
- Ambos calibrados: precisión 50,0–89,8 %; recall 0,41–1,65 %.
- Diferencia emparejada comité menos base conservadora: precisión −13,6 a +16,0 puntos porcentuales; recall −6,48 a −2,28 puntos.

El bootstrap no reajusta umbrales en cada remuestra y no convierte seis voces en una muestra amplia. El ajuste sobre las mismas voces aparenta mejores cifras: base conservadora 81,1 % de precisión/5,69 % de recall; comité estricto 81,6 %/1,62 %. Por eso la decisión usa también la comprobación con voces excluidas y no solo ese ajuste.

Desglose exploratorio por L1 del comité estricto: árabe 3 TR/5 FR, chino 19/2, hindi 5/0, coreano 9/8, español 5/1 y vietnamita 1/1. Cinco detecciones sin falsos en una voz no significan precisión perfecta general. Tablas completas por L1, sonido y tipo de error quedan en el informe local y el resumen versionado; las inserciones siguen separadas, sin inventar oportunidades esperadas para ellas.

Un desglose posterior de los 324 señalamientos de la base conservadora tampoco respalda elevar confianza por coincidencia: los 68 corroborados por la regla menos estricta tienen 43 TR/25 FR (63,2 %); los 256 restantes, 184/72 (71,9 %). No se utilizó ese desglose para ajustar otra regla. Los motores pueden compartir equivocaciones.

## Abstenciones y salida lista para revisar

`committee.py` implementa la fusión experimental sobre resultados del mismo PCM y referencia, con revisiones compatibles con el perfil. Conserva todas las oportunidades, hipótesis agrupadas de cada motor, GOP bruto, umbrales, intervalos, motivo, método y versiones. Rechaza fuentes distintas, oportunidades faltantes o duplicadas y revisiones incompatibles. El marcador `candidate` significa candidato experimental, no error pedagógico aprobado.

Hay dos estados de cobertura: `evaluated` y `not_evaluated`. Este último conserva motivo (`sound_not_calibrated`, desacuerdo, hipótesis sin mapeo o evidencia inválida). No se exporta «pronunciación correcta». La matriz binaria TR/FR/FA/TA cuenta todas las oportunidades según METRICS §2; una abstención es una no detección para ese cómputo, **sin convertirse en oportunidad evaluada correctamente en la cobertura o el informe**. Por eso el recall no mejora artificialmente eliminando errores dudosos. La precisión de diagnóstico queda indefinida: `diagnostic_available=false`.

En el audio de Ivan «David bought…», la prueba técnica del perfil estricto devuelve **27 oportunidades, dos evaluadas y cero candidatos**. El resto queda no evaluado. Esto demuestra que la fusión conserva cobertura, no que la pronunciación fuera perfecta. No hay etiqueta humana independiente para calcular precisión de esa grabación. La repetición con nueva inferencia real en la RTX 5090 confirmó estos conteos; se conserva también la reproducción sobre las salidas guardadas. La evidencia identifica por separado ambas comprobaciones.

## Propuesta concreta para incorporar al MVP

1. Mantener inferencias acústicas libres y separadas del texto esperado/hipótesis del LLM. La referencia conocida ayuda a ubicar oportunidades; no debe obligar al APR a reconocer la pronunciación canónica.
2. Usar el detector GOP conservador como base experimental de candidatos; sus umbrales no se transfieren a XEUS. Mantener la segunda salida como comparación interna hasta demostrar que mejora la decisión. No activar las reglas de comité probadas como filtro obligatorio del informe.
3. Entregar al generador del informe unidades, fuente de audio, intervalo, referencia/variantes revisadas, candidatos y limitaciones. Las hipótesis de los motores son evidencia etiquetada como tal, no afirmaciones automáticas de lo que dijo el usuario. El LLM no arbitra por intuición qué motor tiene razón.
4. Convertir un candidato en observación solo con la guía RNF-06 y evidencia suficiente. Si no la hay, conservar incertidumbre o ausencia de observaciones sustentadas; no dar nota global ni aprobar por una lista vacía.
5. Antes del adaptador real, revisar con B/C referencias alternativas de las cinco anclas, validez y guía; medir falsos señalamientos y cobertura en nuevas grabaciones revisadas. Congelar una versión antes de prueba final. No trasladar automáticamente los resultados canónicos a eSpeak ni a conversación libre.

Quedan listos el experimento reproducible, las reglas de fusión y su salida revisable. **No queda validado un detector de alta calidad ni una mejora del informe pedagógico.** La siguiente inversión útil es la referencia/anotación de las cinco anclas, no endurecer otra votación hasta que parezca buena en validación. No se modifica el mecanismo acordado de la iteración 1, no se entrena el clasificador de una iteración posterior y no se conectan interfaces reales sin resolver sus decisiones.

## Reproducción y verificaciones

Desde la raíz, con las fuentes del estudio inicial ya preparadas, sin GPU:

```sh
data/apr/.venv/bin/python spikes/phonetic-evaluation/evaluate_committee.py --output data/apr/runs/committee-replay
```

`--output` debe ser nuevo. El protocolo v1 se puede repetir con `--protocol spikes/phonetic-evaluation/committee_protocol.json`. La ejecución guarda perfiles, umbrales por fold, desgloses, predicciones por oportunidad e IC en `data/apr/`. Compara puntos de operación fijos; no genera nuevas curvas completas de precisión-recall. El informe de esta entrega está en `data/apr/runs/committee-validation-v2-delivery/report.json`; hashes y revisión de las fuentes están en la evidencia versionada.

Para probar el perfil experimental con un audio propio y la demo encendida con XEUS/base, según el [README](../../spikes/phonetic-evaluation/README.md):

```sh
data/apr/.venv/bin/python spikes/phonetic-evaluation/run_committee.py --audio habla-prueba-david-bought.webm --text 'David bought a very big bag for the trip.' --profile docs/experiments/results/s01-committee-experimental-profile.json --output data/apr/runs/committee-user-replay
```

El perfil versionado es experimental, no aprobado para producto. El comando no guarda otra copia del audio ni genera un informe LLM. No se usaron prueba final, SpeechOcean ni servicios externos. Pasaron **51 pruebas** del módulo y compilación Python; se comprobaron hashes, exclusión de hablantes de calibración y enlaces locales. Las pruebas incluyen identidad de audio/revisión/referencia, contraste de hipótesis, umbrales propios, límites temporales, abstención y preservación del denominador; cambiar etiquetas o tiempos humanos no cambia la predicción acústica. No se cambió el frontend ni se repitió su prueba de navegador. Pendientes revisión pedagógica, referencias y evaluación independiente de anclas.
