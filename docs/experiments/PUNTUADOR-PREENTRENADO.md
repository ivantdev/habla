# Evaluación sin entrenamiento propio: Phonoryx

**Fecha:** 2026-12-05 (America/Bogota). **Responsable:** Ivan (C). Evidencia exploratoria parcial para S01-CA-02/S01-CA-03 y S08-CA-04. No cierra la selección, RNF-06 ni la integración real. [Protocolo](../../spikes/phonetic-evaluation/phonoryx_protocol.json), [resumen verificable](results/s01-phonoryx-evidence.json).

El usuario indicó que no cuenta con presupuesto para entrenar. **No se inició entrenamiento ni ajuste fino**, no se alquiló cómputo y no se usó una API de pago. Se descargaron pesos publicados y se ejecutó inferencia en la RTX 5090. La demo anterior sigue disponible y conserva sus motores.

## Candidato y adaptación

[Phonoryx](https://github.com/zhihz/Phonoryx), revisión `e875968163e20fd411415ae31d90afed6c31f143`: SenseVoiceSmall congelado, cabeza CTC y puntuador supervisado `context-v1` ya publicados. Base `FunAudioLLM/SenseVoiceSmall`, revisión `3847d57b6bdf2dd8875cb1508d2af43d80a16bf7`. Se comprobaron hashes de las cabezas, identidad de la base e inventario; carga estricta con `weights_only=True`. Código MIT; pesos con condiciones FunASR 1.1, conservadas localmente. No se describe el conjunto como pesos MIT.

La [ficha de modelo](https://github.com/zhihz/Phonoryx/blob/e875968163e20fd411415ae31d90afed6c31f143/MODEL_CARD.md) declara entrenamiento de las cabezas en LibriSpeech/SpeechOcean. Sus correlaciones publicadas no son precisión de detección. SpeechOcean **no es un conjunto nuevo para este candidato**, y su prueba fue observada por los autores. No se descargó ni evaluó SpeechOcean en este experimento.

Su CLI con contexto acepta una palabra. Para frases se adaptó el procedimiento por palabra del benchmark publicado: una sola extracción acústica y alineación de la frase; características y puntuación por grupos de palabra. Las referencias de palabras proceden de CMUdict, primera variante. En validación se mantienen los mismos fonemas canónicos que GOP y se asignan a palabras mediante edición entre referencias textuales. No se utilizan tiempos humanos ni fonemas percibidos para puntuar o segmentar. Las fronteras ambiguas quedan sin puntuación; no se ocultan oportunidades.

La adaptación usa PyTorch/torchaudio del entorno existente, versiones distintas de las recomendadas upstream. Las dependencias adicionales están aisladas en `data/apr/phonoryx-deps/`. El funcionamiento comprobado es local en este entorno; no se afirma portabilidad certificada.

## Resultado

Mismas 900 grabaciones de validación L2-ARCTIC: 29.757 oportunidades, 4.373 errores anotados. El protocolo se fijó antes de la inferencia pública de este candidato, después de una prueba técnica con el audio de Ivan. Se compararon umbral global y por sonido con objetivo 0,70; seis folds recalibran dejando fuera la voz que se predice. Las 900 muestras ya se habían explorado con otros métodos: no es prueba final independiente.

| Política | TR | FR | Precisión | Recall |
| --- | ---: | ---: | ---: | ---: |
| Phonoryx, global | 91 | 102 | 47,2 % | 2,08 % |
| Phonoryx, por sonido | 35 | 35 | 50,0 % | 0,80 % |
| GOP conservador, comparación anterior | 227 | 97 | 70,1 % | 5,19 % |

IC95 % por bootstrap de hablantes, 2.000 remuestras: global, precisión 35,1–58,0 % y recall 1,05–3,19 %; por sonido, precisión 37,0–70,0 % y recall 0,52–1,08 %. No se reajustan los umbrales en cada remuestra.

Siete frases no pudieron puntuarse por palabras ausentes del diccionario (`promoter's`, `tomfoolery`). Sus 291 oportunidades permanecen en el denominador; otras 22 unidades carecen de pertenencia inequívoca a palabra. Total: **313 oportunidades sin puntuación supervisada**. No se eliminan sus errores del recall. La política por sonido además se abstiene donde no hay calibración apoyada por al menos 20 detecciones en tres voces. No se midió diagnóstico del sonido producido.

En «David bought…» el modelo devuelve 3,54/10 para `bought` y 9,74–9,98 para las demás palabras. Son valoraciones del modelo, **no porcentajes de acierto ni correcciones verificadas**. Esa grabación no tiene anotación humana independiente. Que parezca razonable en ella no compensa el resultado público.

**Decisión: no sustituir GOP ni incorporar Phonoryx como detector del MVP.** Tampoco modificar la métrica para aprobarlo. El protocolo incluye un objetivo de ingeniería deseado de recall 0,20 para evitar un sistema casi mudo; es adicional y no reemplaza RNF-03. Este candidato no cumple ninguno de los dos objetivos.

La comprobación adicional de umbrales por sonido sobre AF-SD y segmentos libres tampoco mejora la base conservadora: en las mismas voces excluidas, AF-SD XLSR con objetivo 0,80 obtiene 183 TR/96 FR (65,6 %/4,18 %); HuPER AF-SD, 195/84 (69,9 %/4,46 %). XLSR sobre segmentos libres obtiene mayor precisión, 140/44 (76,1 %), pero recall 3,20 %. Son exploraciones sobre validación ya observada, sin entrenamiento de pesos. Se reproducen con `calibrate.py`, `--score score`, `--target-precision .80` y las fuentes locales `gop-af-sd-validation-v1`, `huper-af-sd-validation-v2` y `gop-free-validation-v1`.

La conclusión operativa sigue siendo que los candidatos locales comprobados no están listos como evaluador fiable de todo el inglés. El usuario confirmó **cero gasto y ejecución exclusivamente local**: las APIs de pago quedan descartadas para esta tarea. No se han enviado grabaciones ni activado cobros. La comparación con Microsoft continúa sin ejecutarse; no se afirma su calidad sin medirla.

Los umbrales por contraste tampoco resuelven la cobertura general. HuPER, calibración 0,80, obtiene 215 TR/53 FR: precisión 80,2 % (IC95 % 66,3–88,0 %) y recall 4,92 % (3,13–6,65 %). Casi todas sus detecciones con voz excluida son `Z:S` (214 TR/51 FR); el perfil ajustado completo solo habilita `ER:AH`, `P:B` y `Z:S`. No se convierte esa precisión acotada en calidad general ni se corrige automáticamente la falta de roticidad o sonoridad. [Evidencia](results/s01-contrast-evidence.json). Reproducción: `data/apr/.venv/bin/python spikes/phonetic-evaluation/calibrate_contrasts.py --output data/apr/runs/huper-contrasts-replay`.

**Acuerdo posterior:** tras aclarar el costo, el usuario autorizó explícitamente entrenar el detector ligero en este equipo, manteniendo los reconocedores congelados, cero gasto y la prueba reservada. Esto habilita el experimento antes propuesto; no modifica los resultados negativos anteriores ni autoriza entrenar modelos grandes o usar APIs externas.

## Reproducir

Preparación y comandos exactos en el [README del experimento](../../spikes/phonetic-evaluation/README.md). Informe completo: `data/apr/runs/phonoryx-validation-v1/report.json`; salidas por oportunidad y frase en el mismo directorio. El resumen versionado contiene hashes, conteos, exclusión de hablantes y limitaciones. Audio, pesos, dependencias y corpus siguen fuera de Git.

Pasaron 54 pruebas del módulo, compilación Python y comprobaciones de enlaces, hashes y denominadores. No se cambió el frontend, no se integró otro módulo y no se certificó calidad pedagógica ni ausencia de sesgos.
