# Analizador de gramática y vocabulario del informe (S09-P-01)

**Estado:** primera ronda del spike, 2026-12-04. **Decisión (2026-12-07, [D-20](../REQUIREMENTS.md#7-decisiones-y-parámetros-por-completar)):** el analizador usa la solución A con Gemma 4 31B y el prompt `llm-v2-estricto`, con el criterio amplio de RNF-06 (ver §6). Quedan abiertos cómo acotar el informe y el cambio de ASR. **Responsable:** Nicolás (B); revisa Ivan (C). **Spec:** [SPEC-09](../specs/SPEC-09-final-report.md) (S09-P-01, insumo para ADR-002).
**Requisitos que toca:** RF-08, RNF-04, RNF-05, RNF-06, RT-06, S09-RF-03, S09-RF-04, S09-RF-07. **Relacionado:** [métricas §6](METRICS.md#6-informe-rnf-04-rt-05-rt-06), [C-06 de los contratos](../architecture/CONTRACTS.md#c-06-informe-y-comparación) y [calidad del tutor](https://github.com/ivantdev/habla/blob/nicolas/s05-mvp-gemma/docs/experiments/CALIDAD-Y-LATENCIA-TUTOR.md) (rama `nicolas/s05-mvp-gemma`, aún sin fusionar; observación sobre Whisper en su §6).

El informe tiene que señalar errores de gramática y vocabulario del estudiante con una cita literal de un turno suyo, sin inventar ejemplos ni dar nota (S09-RF-03, RNF-04). Este spike compara varias formas de generar esas observaciones. Todas pasan por la misma barrera de citas y se miden contra el mismo corpus anotado. Código y replicación: [`spikes/gramatica/`](../../spikes/gramatica/README.md).

## Resumen

1. **Un LLM local con salida JSON forzada (solución A) es claramente la mejor opción de esta ronda.** Con Gemma 4 31B y las preguntas del tutor como contexto obtiene:
   - precisión 0,966 y recall 0,960;
   - recall 0,923 en los errores que cambian el significado;
   - el 100 % de las citas pasa la barrera;
   - explicaciones en español todas las veces, sin nota;
   - unos 5 s por sesión.

   Los resultados son casi idénticos en las tres repeticiones.
2. **Dar al LLM las preguntas del tutor sube el recall** (0,898 → 0,960 con el 31B y 0,858 → 0,915 con el 12B) sin bajar la precisión. Ejemplo: «On Saturday I go to the park» solo es un error si se sabe que la pregunta fue *What did you do last weekend?*. Esto afecta a SPEC-09 §7, que hoy dice «la etapa lingüística recibe solo turnos finales del estudiante y contexto necesario»; propongo que ese contexto sean las preguntas del tutor, sin que sean citables.
3. **Los híbridos (D) son muy precisos, pero el detector limita el recall.**
   - Con LanguageTool, D1 llega a precisión 1,0 pero recall 0,22, y no detecta ningún falso amigo ni ningún error de significado.
   - Con GEC + ERRANT, D2 llega a recall 0,49. El modelo GEC reescribe frases en vez de corregirlas de forma mínima, y llega a inventar contenido.
4. **Gemma 4 12B es viable como alternativa** (precisión 0,958 y recall 0,915 con contexto), pero falla más los falsos amigos: recall 0,692 en errores de significado. Además, en este equipo es más lento que el 31B optimizado (7 s frente a 5 s por sesión), porque el 31B usa MTP y reparto tensorial.
   - **Qwen no mejora a Gemma.** Con el mismo prompt, Qwen3.8 27B queda por debajo del 31B (precisión 0,943 y recall 0,853) y no detecta tres falsos amigos que el 31B sí encuentra (*discussed*, *constipated* y *library*). Qwen3-8B no es una alternativa ligera viable (recall 0,57–0,59). El enfoque A también funciona con otra familia de modelos, pero el modelo que elijamos sí importa.
5. **El ASR conserva casi todos los errores**: Whisper `large-v3-turbo` con voz sintética deja intactos 55 de 59 (93 %). Pierde sobre todo el pasado en *-ed* delante de consonante («I travel to» → «traveled to»; «I arrive late» → «arrived late»), que acústicamente casi no se distingue. Un prompt de aprendiz o beam search no cambian el resultado. Con voz real con acento la pérdida es bastante mayor (ver §5).
6. **Las cifras son optimistas.** La misma persona (Claude Code) escribió el corpus, el gold y los prompts a partir de la misma guía, y Nicolás todavía no ha revisado el gold. Sirven para descartar opciones y elegir la arquitectura, no como precisión del producto (RT-06).

## 1. Qué se hizo

### 1.1 Corpus

[`corpus/sintetico.txt`](../../spikes/gramatica/corpus/sintetico.txt) contiene 16 conversaciones con este contenido:
- los cinco temas del catálogo en los niveles A2, B1 y B2;
- 87 turnos del estudiante, con el estilo de una transcripción de Whisper;
- 59 errores anotados: 38 de gramática y 21 de vocabulario. De ellos, **13 cambian el significado**, como *embarrassed* por embarazada, *assist to*, *I'm boring* o *actually* por actualmente;
- 18 trampas aceptables que no deben señalarse: *gonna*, *there's two*, *less people*, *me and my wife*, fragmentos, una autocorrección y platos colombianos;
- 34 turnos limpios.

La anotación sigue el borrador de [guía de anotación](../../spikes/gramatica/corpus/GUIA-ANOTACION.md). La guía distingue tres niveles: comprensión, error claro y aceptable. Así se miden las dos lecturas posibles de RNF-06.

### 1.2 Soluciones

| ID | Solución | Detalle |
| --- | --- | --- |
| A | LLM con salida JSON forzada | Una llamada por sesión a `llama-server` con `response_format: json_schema`. El esquema limita `turn_id` a los ids de turnos del estudiante y pide cita, categoría, gravedad, corrección y explicación en español. Prompt: [`llm-v1`](../../spikes/gramatica/prompts/llm-v1.txt). Hay dos variantes: solo turnos del estudiante, o la conversación con las líneas del tutor sin id (no citables) |
| D1 | LanguageTool → LLM juez | LanguageTool 6.6 local, sin las reglas de puntuación, mayúsculas y estilo. El LLM decide qué candidatos conservar y los explica ([`juez-v1`](../../spikes/gramatica/prompts/juez-v1.txt)). La cita es la del detector |
| D2 | GEC + ERRANT → LLM juez | `pszemraj/flan-t5-large-grammar-synthesis` (Apache-2.0, CPU) corrige cada oración, y ERRANT 3.0.2 alinea y tipa las ediciones. Los tipos léxicos (`R:NOUN`, `R:VERB`…) se asignan a vocabulario y el resto a gramática |
| — | Detectores solos | Subproducto: LanguageTool y GEC sin LLM, para ver el techo de recall de D1 y D2 |

Todas las soluciones pasan por [`comun.py`](../../spikes/gramatica/comun.py), que reproduce la regla de `validate_draft` de la rama `sebastian/s00-arquitectura`:
- la categoría tiene que ser `grammar` o `vocabulary`;
- el turno tiene que ser un turno final del estudiante;
- la cita tiene que ser una subcadena exacta de ese turno;
- tiene que haber explicación.

Antes de validar se reparan las citas que solo difieren en mayúsculas, comillas, espacios o puntuación de los bordes. Nunca se acepta texto que no exista en el turno.

### 1.3 Métricas

[`evaluar.py`](../../spikes/gramatica/evaluar.py) aplica METRICS §6. Una observación válida acierta si su cita se solapa con un error anotado del mismo turno. Cada error se cuenta una sola vez: primero frente a las trampas y después por mayor solapamiento. Señalar una trampa, repetir un error o marcar algo sin anotación cuenta como falso positivo.

- **Precisión:** aciertos ÷ observaciones válidas.
- **Recall:** errores hallados ÷ errores anotados (comprensión + error).
- **Recall de comprensión:** el mismo cálculo, solo con los errores que cambian el significado.

Las observaciones sin anotación quedan listadas en el informe de cada corrida para adjudicarlas a mano. En esta ronda, A solo tuvo dos, ambas del 12B, y ninguna era un error que el gold hubiera omitido: «waited one hour», que no es error, y «to buy books» (ver §3.1).

### 1.4 Equipo y configuración

- **Equipo:** 2× RTX 5060 Ti de 16 GB, llama.cpp `e4b620a`.
- **Gemma 4 31B Q4_K_M:** configuración de la [§9.5 de calidad del tutor](https://github.com/ivantdev/habla/blob/nicolas/s05-mvp-gemma/docs/experiments/CALIDAD-Y-LATENCIA-TUTOR.md#9-configuración-optimizada-de-gemma-4-31b-y-qwen38-27b-2026-11-22) (`-sm tensor`, MTP, `--swa-full`) con `-c 8192`. Con 16384 la KV no cabe.
- **Gemma 4 12B Q4_K_M:** una GPU, 9,8 GB.
- **Qwen3.8 27B NVFP4-MTP-HIGHEST** (`esatapedico/Qwen3.8-27B-NVFP4-MTP-GGUF`, snapshot `55bc204`): la configuración ganadora del tutor (`-sm tensor`, `-ctxcp 4`, MTP n=2, `--no-reasoning-preserve` y la plantilla `qwen38-system-medio.jinja`). Usa 10,9 GB por GPU.
- **Qwen3-8B Q4_K_M:** una GPU, 5,9 GB.
- **Generación:** temperatura 0,2, semillas 1000 a 1002 y razonamiento desactivado. Tres repeticiones por configuración con LLM.
- **Pista ASR:** whisper.cpp `6680804` con `large-v3-turbo` y Piper `en_US-lessac-medium`.
- **Versiones de Python:** transformers 5.26, torch 2.15 (CPU), spaCy 3.8 con `en_core_web_sm` 3.8.0, y el modelo GEC en el snapshot `924f44b`.

## 2. Resultados

Medias de tres repeticiones (una para los detectores solos, que son deterministas). «Palabras/cita» es la longitud media de las citas acertadas; las del gold miden 1,8–2,0 palabras.

| Corrida | Precisión | Recall | Recall comprensión | Gram. P / R | Voc. P / R | Trampas señaladas | FP en turnos limpios | Palabras/cita | Categoría correcta | s/sesión |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **A · 31B · con tutor** | **0,966** | **0,960** | **0,923** | 0,946 / 0,965 | 1,000 / 0,952 | 2/18 | 1 | 3,8 | 0,93 | 4,9 |
| A · 31B · solo estudiante | 0,964 | 0,898 | 0,846 | 0,944 / 0,921 | 1,000 / 0,857 | 2/18 | 1 | 3,8 | 0,91 | 4,7 |
| A · 12B · con tutor | 0,958 | 0,915 | 0,692 | 0,940 / 0,974 | 1,000 / 0,810 | 2/18 | 1 | 2,9 | 0,91 | 7,1 |
| A · 12B · solo estudiante | 0,938 | 0,858 | 0,692 | 0,936 / 0,912 | 0,942 / 0,762 | 2/18 | 1,3 | 2,9 | 0,90 | 6,8 |
| A · Qwen3.8 27B · con tutor | 0,943 | 0,853 | 0,743 | 0,921 / 0,938 | 1,000 / 0,698 | 3/18 | 2 | 3,1 | 0,93 | 5,5 |
| A · Qwen3.8 27B · solo estudiante | 0,940 | 0,803 | 0,692 | 0,918 / 0,886 | 1,000 / 0,651 | 3/18 | 2 | 3,1 | 0,92 | 5,2 |
| A · Qwen3-8B · con tutor | 0,821 | 0,570 | 0,436 | 0,871 / 0,711 | 0,711 / 0,317 | 3,7/18 | 6,3 | 5,3 | 0,87 | 3,4 |
| A · Qwen3-8B · solo estudiante | 0,875 | 0,593 | 0,359 | 0,944 / 0,763 | 0,678 / 0,286 | 1,3/18 | 4 | 5,1 | 0,86 | 3,3 |
| D1 · LanguageTool → 31B | 1,000 | 0,220 | 0,000 | 1,000 / 0,342 | — / 0,000 | 0/18 | 0 | 1,5 | 0,92 | 1,7 |
| D1 · LanguageTool → 12B | 0,929 | 0,220 | 0,000 | 0,929 / 0,342 | — / 0,000 | 1/18 | 0 | 1,5 | 1,00 | 2,3 |
| D2 · GEC+ERRANT → 31B | 0,926 | 0,492 | 0,231 | 0,975 / 0,684 | 0,650 / 0,143 | 0/18 | 0 | 1,1 | 1,00 | 8,0 |
| LanguageTool solo | 0,684 | 0,220 | 0,000 | 0,684 / 0,342 | — / 0,000 | 5/18 | 4 | 1,5 | 1,00 | 0,3 |
| GEC+ERRANT solo | 0,295 | 0,559 | 0,231 | 0,325 / 0,763 | 0,229 / 0,190 | 9/18 | 31 | 1,1 | 0,88 | 7,4 |

Validez estructural: **1,0 en todas las corridas.** El esquema JSON limita `turn_id` a los turnos del estudiante y, en la práctica, el LLM copia las citas literalmente: de las 672 citas que generó el LLM, solo hubo que reparar 2, las dos por mayúsculas. Ninguna observación de A citó al tutor, porque sus líneas no tienen id.

## 3. Análisis

### 3.1 Solución A (LLM)

- **Falsos positivos.** Son dos y siempre los mismos: *there's two restaurants* y *less people*, que la guía considera variación aceptable del habla. Un profesor podría marcarlos, así que dependen del criterio de RNF-06 que acuerde el equipo, no del modelo.
- **Errores que no encuentra.**
  - El 31B con contexto no encuentra *the pizza* (artículo genérico), *in small tasks* (debería ser *into*) y el falso amigo *Actually* (actualmente).
  - El 12B pierde también *constipated*, *discuss* (discutir) y *library* (librería): conoce peor los falsos amigos del español, que son justo los errores que cambian el significado. En «I like going to the library to buy books», el 12B entiende *library* como biblioteca y corrige la parte equivocada: «to buy books» → «to borrow books».
- **Citas.**
  - Son más largas que el mínimo: el 31B usa 3,8 palabras de media, por ejemplo «I work a lot yesterday» en vez de «work». Son válidas y legibles, pero para la vista del informe y para alinear audio en la iteración 2 conviene pedir citas más cortas o recortarlas.
  - Si una cita abarca un error y una trampa a la vez, como «She cook arepas», cuenta como acierto.
- **Explicaciones.**
  - Están en español, tratan de tú, son accionables y no dan nota (S09-RF-07).
  - Ejemplo: «'Assist' significa ayudar. Para decir que vas a una reunión o clase, debes usar el verbo 'attend'».
  - La revisión fue automática y se leyó una muestra; **falta la revisión humana.**
- **Categoría.** El modelo acierta la categoría en el 91–93 % de los aciertos. Casi todas las discrepancias son casos fronterizos de la guía, como *boring/bored* y los calcos de edad.
- **Estabilidad.** Con temperatura 0,2, las tres repeticiones de Gemma difieren como mucho en una observación.
- **Otros modelos (Qwen, mismo prompt `llm-v1`).**
  - Qwen3.8 27B con contexto no detecta 8 errores, frente a 3 del 31B. Entre ellos están cuatro falsos amigos que cambian el significado: *discussed* (discutir), *Actually*, *constipated* y *library*, además de *funny/fun* y *lost/missed*. La precisión en vocabulario sigue en 1,0: lo que hace es callar, no inventar. También señala una trampa más que Gemma, *Me and my wife*.
  - Qwen3-8B pierde más de la mitad de los errores de vocabulario, usa citas de más de 5 palabras y con contexto marca 6 turnos limpios. No sirve como alternativa pequeña. Para equipos sin 2 GPU, la opción sigue siendo Gemma 12B.
  - Como el prompt se escribió y ajustó con Gemma, a Qwen le puede faltar algo de ajuste. Aun así, la diferencia en falsos amigos es demasiado grande para atribuirla solo al prompt, y en la demo usar Gemma no gasta VRAM extra porque ya está cargado para el tutor.

### 3.2 Soluciones D (detector → juez)

- **El juez hace bien su trabajo.** Pasa la precisión de LanguageTool de 0,684 a 1,0 y la de GEC de 0,295 a 0,926, y descarta todas las trampas.
- **Pero no puede recuperar lo que el detector no propone.**
  - LanguageTool solo cubre gramática superficial: concordancia, *more cheap*, *a/an*. No detecta ningún error de vocabulario ni de significado.
  - El modelo GEC tiende a reescribir frases enteras. Por ejemplo, «Yesterday I go to a italian restaurant…» → «I went to a Italian restaurant yesterday…», o «My sister is embarrassed, so she rested a lot» → «My sister is angry, so she reschedules». Además, ERRANT ancla las inserciones en la palabra vecina, así que algunas citas no apuntan al error (FP «I» en *I was boring*).
- **Coste.** D añade un componente más (Java o un modelo de 3 GB) y no supera a A en ninguna métrica salvo la longitud de las citas. **No recomiendo seguir con D.** Un GEC de edición mínima, como `grammarly/coedit-large`, podría mejorar D2, pero tiene licencia CC-BY-NC y difícilmente pasaría el recall de A.

### 3.3 Pista ASR

[`asr_fidelidad.py`](../../spikes/gramatica/asr_fidelidad.py) sintetiza con Piper cada turno con errores y lo transcribe con whisper-server en tres variantes:

| Variante | Errores conservados | Normalizados | Otro | Trampas conservadas |
| --- | --- | --- | --- | --- |
| Base (temperatura 0, greedy) | 55/59 (93 %) | 3 | 1 | 16/18 |
| Beam 5 | 55/59 (93 %) | 3 | 1 | 16/18 |
| Prompt de aprendiz | 56/59 (95 %) | 2 | 1 | 16/18 |

Los errores que Whisper pierde:
- **Normalizados:** «I travel to» → «traveled to», «I arrive late» → «arrived late» y «didn't accepted that» → «didn't accept it that».
- **Otro:** «my team win yesterday» → «my team wing», que es un fallo acústico.

El patrón es el pasado regular delante de una consonante, donde el sonido de *-ed* se funde con la palabra siguiente. La observación de la [§6 de calidad del tutor](https://github.com/ivantdev/habla/blob/nicolas/s05-mvp-gemma/docs/experiments/CALIDAD-Y-LATENCIA-TUTOR.md#6-limitaciones) («teached» → «teach») apunta en la misma dirección. Con voz sintética nativa, el sesgo del modelo de lenguaje de Whisper es pequeño. Con acento L2 real, el ASR tiene más motivos para «arreglar» lo dicho. Con Speak & Improve esto se confirmó (ver §5): con acento real, Whisper normaliza bastantes más errores que con voz sintética, sobre todo marcas morfológicas pequeñas.

### 3.4 Dónde falla la solución elegida

Solución A con Gemma 4 31B, contexto del tutor y `llm-v2-estricto`. En el corpus sintético, los fallos se repiten en las tres repeticiones:

- **No detecta un falso amigo:** *Actually I work on Saturdays* (*actualmente* → *currently*). La frase es gramatical y solo es un error por lo que el estudiante quiso decir.
- **Detecta falsos amigos pero les baja la gravedad.** *assist to* (*asistir*), *win two million pesos* (*ganar*), *discuss* (*discutir*) y *library* (*librería*) salen con `severity: error` en vez de `comprension`. Si el informe se acota filtrando por `severity`, desaparecerían justo estos errores.
- **Señala variaciones aceptables:** *there's two*, *less people*, *Me and my wife* y *different than*. Las dos últimas aparecen con v2: el prompt exigente aplica la gramática prescriptiva.
- **Corrige estilo sin que haya error:** *Not much* → *Not often* y *for one hour* → *for an hour*.
- **Confunde la categoría** en casos dudosos: *boring/bored* como vocabulario, *have thirty years* como gramática y *discuss* como gramática. No afecta la detección, pero sí la precisión por categoría que pide RT-06.
- **No inventa citas:** ninguna observación fue rechazada por la barrera.

Con Speak & Improve, frente a la hoja etiquetada por Qwen, los patrones son estos (las cifras quedan fuera del repo por la licencia):
- Le cuestan sobre todo las preposiciones, los artículos, los pronombres y los verbos mal elegidos.
- Detecta bien la forma verbal y los plurales.
- Hay que leer estos patrones con cautela: los grupos son pequeños y la hoja no está revisada por una persona.

A esto se suma lo que el ASR normaliza antes de que el texto llegue al analizador (§3.3 y §5).

## 4. Limitaciones

- **Corpus sintético y redactado por el mismo autor que los prompts.** Las trampas se parecen a lo que el prompt pide no señalar, y los errores son prototípicos de hispanohablantes. Faltan las disfluencias, repeticiones y frases a medias del habla real. Las cifras son un techo.
- **Gold sin revisión humana.** Lo escribió Claude Code; Nicolás debe revisarlo antes de citar estas cifras como resultado. No hay segundo anotador ni kappa.
- **Muestra pequeña.** Son 59 errores y 13 de comprensión: un error de comprensión mueve el recall de comprensión 0,077. Las diferencias entre las variantes de A son orientativas.
- **ASR con voz sintética.** Mide el sesgo del modelo de lenguaje del ASR, no el efecto del acento.
- **Modelos comparados con un prompt pensado para Gemma.** No se ajustaron prompts por modelo.
- **No se probó todavía:** el techo con una API externa (X), la verificación en dos pasadas (E), que no hizo falta porque A no alucinó citas, ni el analizador sobre la transcripción de Whisper de extremo a extremo (con Speak & Improve, el analizador leyó la transcripción manual).

## 5. Corpus público (Speak & Improve 2025)

Es la validación con habla L2 real. Nicolás se registró y aceptó la licencia el 2026-12-04. Según la [página del dataset](https://researchdatasets.cambridge.org/datasets/speak-and-improve-corpus-2025) y su licencia:
- Son unas 315 h, con una parte de unas 55 h transcrita a mano, con disfluencias y corrección de errores. El texto anotado viene en un zip de 52 MB y el audio se descarga aparte. Las respuestas transcritas de dev están en `data.flac.dev.01.zip`; `dev.02` solo trae audio sin transcribir.
- No hay L1 por hablante, así que la muestra no se limita a hispanohablantes.
- La licencia es solo para investigación y docencia no comercial, y no permite usar el corpus en materiales de enseñanza de inglés (cláusula 9). Ningún fragmento puede acabar en el contenido de Habla, las frases ancla ni los prompts.
- No se puede redistribuir el corpus ni derivados (cláusulas 4 y 8). Tampoco se pueden publicar estadísticas, benchmarks ni modelos derivados sin consentimiento escrito de CUP&A (cláusula 4).
- Sí se pueden publicar trabajos académicos que describan los experimentos, con como mucho 5 extractos y 200 palabras, sin audio y citando el corpus (cláusulas 6 y 7). Piden avisar a researchdatasets@cambridge.org.
- Pide usar los LLM solo en local. Este spike ya cumple eso.

Por eso **las cifras obtenidas con S&I no van en este repositorio**. Están en un informe local fuera del repo (`~/modelos-habla/datos/speak-improve-2025/derivados/RESULTADOS-SANDI.md`) para el informe del curso, salvo que CUP&A autorice publicarlas aquí. Lo que sigue es el método y las conclusiones cualitativas.

**Método** (código en el repo, datos fuera):
- [`sandi.py`](../../spikes/gramatica/sandi.py) toma 50 tests de dev de nivel A2 y B1 (semilla fija).
  - Cada test es una sesión: la pregunta de cada parte hace de línea del tutor y la transcripción manual fluida (sin disfluencias y con los errores) es el turno del estudiante.
  - El gold son las ediciones de ERRANT entre la transcripción fluida y la corregida por S&I, todas con nivel «e», porque S&I corrige todo sin distinguir lo que cambia el significado.
- Se corrió la solución A (31B con contexto) sobre esa muestra.
  - La precisión se comparó con una línea base de citas aleatorias de la misma longitud, porque con un gold tan denso el criterio de solapamiento es generoso.
  - También se revisaron a mano los falsos positivos y los aciertos con una corrección distinta.
- [`hoja_anotacion.py`](../../spikes/gramatica/hoja_anotacion.py) saca 150 correcciones para reetiquetarlas con los niveles de la guía (c/e/a), sin mostrar qué señaló el modelo, y calcula el recall con el criterio amplio y el estricto.
- La hoja la etiquetó **Qwen3.8 27B en local** ([`etiquetar_hoja.py`](../../spikes/gramatica/etiquetar_hoja.py)), con la definición de los niveles de la guía y una explicación en español por fila. La licencia pide usar LLM solo en local, y distinguir `e` de `a` exige un nivel de inglés avanzado: Qwen propone y una persona revisa. No se usó Gemma porque es el analizador que se mide. La propuesta queda en `nivel_qwen`; la columna `nivel` es la que se revisa. **Sesgo:** el gold de niveles lo puso un LLM, y en el corpus sintético Qwen pierde falsos amigos, así que puede quedarse corto en `c`.
- [`asr_sandi.py`](../../spikes/gramatica/asr_sandi.py) transcribe el audio real con Whisper `large-v3-turbo` y busca cada error con su palabra vecina a cada lado. Como control usa ventanas sin errores.

**Conclusiones:**
- **La solución A mantiene la precisión con habla L2 real**, muy por encima de la línea base aleatoria. Casi todo lo que señala también lo corrigió un anotador de Cambridge. La mayoría de sus «falsos positivos» son errores reales que S&I no corrigió, y unos pocos son sobrecorrecciones de estilo que dependen del criterio de RNF-06.
- **El recall frente a S&I es bajo a propósito**: el prompt aplica RNF-06 y S&I corrige todo. Para medirlo con nuestro criterio, la hoja se etiquetó el 2026-12-07 con [`etiquetar_hoja.py`](../../spikes/gramatica/etiquetar_hoja.py) (ver método).
- **Con la hoja etiquetada por Qwen, el recall de A sigue siendo bajo también con el criterio amplio.** Casi todas las correcciones quedaron como `e` y muy pocas como `c`, así que el criterio estricto no se puede medir con esta muestra. Es un resultado provisional: falta la revisión humana.
- **El ASR es el cuello de botella con acento real.** Whisper normaliza bastantes más errores que con voz sintética, sobre todo plurales, concordancia sujeto-verbo, forma verbal y artículos. El prompt de aprendiz no lo corrige. Esos errores no pueden llegar al informe con ninguna solución de análisis.

## 6. Decisión para S09-P-01 y siguientes pasos

**Decisión (2026-12-07, D-20):**
- **Criterio de RNF-06: amplio.** El informe señala los errores que cambian el significado (`comprension`) y los errores claros que un profesor marcaría en inglés hablado (`error`), y no las variaciones normales del habla (`aceptable`), según la [guía de anotación](../../spikes/gramatica/corpus/GUIA-ANOTACION.md). Por eso el prompt es [`llm-v2-estricto`](../../spikes/gramatica/prompts/llm-v2-estricto.txt) (ver el siguiente paso 6).
- **Arquitectura del analizador:** solución A con Gemma 4 31B, el mismo modelo del tutor, así que no ocupa VRAM extra en la demo. Se descartan los híbridos D y Qwen.
  - Una llamada por sesión al terminar la conversación.
  - Esquema JSON con `turn_id` limitado a los turnos del estudiante.
  - Las preguntas del tutor como contexto no citable.
  - Barrera de citas y reparación trivial antes de publicar.
- **Fallback:** Gemma 4 12B, si la máquina de la demo no puede tener cargado el 31B.
- **Ajuste de la interfaz.** `adapters.linguistic(turns)` debe devolver las dos categorías (`grammar` y `vocabulary`), no una sola `Category`. Hoy el orquestador de `sebastian/s00-arquitectura` lo trata todo como vocabulario y deja la gramática siempre vacía. Hay que proponérselo a Sebastián (A) en un pull request.
- **ASR:** Ivan (C) evalúa si se puede cambiar el STT por uno más literal (siguiente paso 4). El analizador no cambia; solo recibe mejores transcripciones.

**Pendientes de decidir:**
1. **Acotar el informe.** Con el criterio amplio salen demasiadas observaciones para un estudiante A2–B1 y el análisis tarda más por sesión. Propuesta inicial, sin decidir:
   - mostrar siempre las observaciones de vocabulario y las de `comprension`, sin fiarse solo de la `severity` del modelo, que rebaja falsos amigos (§3.4);
   - agrupar errores repetidos del mismo tipo en una sola observación con varias citas;
   - poner un tope de observaciones `error` de gramática, ordenadas por frecuencia.

   Cada opción se puede medir con `evaluar.py` sobre el corpus sintético y con la hoja de S&I.
2. **Cambiar SPEC-09 §7** para que la etapa lingüística reciba las preguntas del tutor como contexto.
3. **Meta numérica de RT-06**, que debe fijarse antes de medir con datos reales (METRICS §6).

**Siguientes pasos:**
1. Nicolás revisa el gold sintético y la guía de anotación, y la acuerda con Ivan.
2. Revisar la hoja de Speak & Improve etiquetada por Qwen (columna `nivel`, con `explicacion_es`), sobre todo las `e` que podrían ser `c`, y volver a calcular el recall. Ivan puede revisarla con su nivel de inglés.
3. Medir A con sesiones reales del corpus del equipo (D-16) y de extremo a extremo (analizador sobre la transcripción de Whisper).
4. Ivan prueba si se puede cambiar el ASR por uno más literal (por ejemplo CTC). Si no se puede, se declara en el informe que los errores morfológicos pequeños pueden no detectarse. El problema está en el ASR, no en el analizador.
5. Prompt v3: citas más cortas y ajuste según la forma de acotar el informe.
6. **Pendiente (2026-12-07): los LLM son poco estrictos frente a Cambridge.** Gemma deja sin señalar buena parte de las correcciones de S&I, incluso las que Qwen etiquetó como errores claros (`e`). Se probó un prompt exigente ([`llm-v2-estricto`](../../spikes/gramatica/prompts/llm-v2-estricto.txt)), que solo cambia el párrafo de criterio para pedir todos los errores, también los pequeños:
   - **Corpus sintético** (3 repeticiones): precisión 0,906–0,935 (antes 0,966), recall 0,983 (antes 0,949–0,966), recall de comprensión igual (0,923) y aceptables señaladas 4/18 (antes 2/18; las nuevas son *Me and my wife* y *different than*).
   - **Speak & Improve:** el recall con el criterio amplio de la hoja sube a más del doble con una pérdida pequeña de precisión, pero señala bastantes más variaciones aceptables y emite muchas más observaciones por sesión. Las cifras están en el informe local.
   - **Conclusión:** v2 es el prompt para el criterio amplio, que se eligió (D-20), pero el informe tendría demasiadas observaciones para un estudiante. Queda pendiente acotarlo (pendiente 1).

## 7. Replicación

Desde `spikes/gramatica/`, con el entorno descrito en su [README](../../spikes/gramatica/README.md):

```bash
P=~/modelos-habla/venv/bin/python
$P -m pytest -q test_spike.py
./servidores.sh gemma31
$P correr.py --sol llm --contexto --label gemma31-llm-v1-contexto --reps 3
$P correr.py --sol llm --label gemma31-llm-v1 --reps 3
$P correr.py --sol det-lt --label det-lt
$P correr.py --sol det-gec --label det-gec
$P correr.py --sol hibrido-lt --label gemma31-hibrido-lt --reps 3
$P correr.py --sol hibrido-gec --label gemma31-hibrido-gec --reps 3
./servidores.sh gemma12   # y las mismas corridas de llm e hibrido-lt con etiquetas gemma12-*
QWEN27=<ruta a Qwen3.8-27B-NVFP4-MTP-HIGHEST.gguf> ./servidores.sh qwen27   # corridas llm con etiquetas qwen27-*
./servidores.sh qwen8     # corridas llm con etiquetas qwen8-*
$P resumen.py             # tabla de la §2
```

Para la pista ASR hace falta whisper-server en `:8082`; con `./servidores.sh gemma31 asr` arranca junto al LLM. Luego se corre `$P asr_fidelidad.py --label whisper-turbo-lessac`.

Las corridas de este documento son las de `out/*-20261204-*`, que no se versionan.

Speak & Improve (requiere el corpus descargado con licencia; `S` es la carpeta `sandi-corpus-2025` y el audio de `data.flac.dev.01.zip` va en `$S/data/`):

```bash
S=~/modelos-habla/datos/speak-improve-2025/sandi-corpus-2025
F=~/modelos-habla/datos/speak-improve-2025/derivados/sandi-dev-A2B1-50.txt
$P sandi.py --raiz $S                         # muestra, gold ERRANT y mapa turno→audio
./servidores.sh gemma31
$P correr.py --sol llm --contexto --corpus $F --max-tokens 4096 --label sandi-gemma31-llm-v1-contexto
$P hoja_anotacion.py $F                       # hoja de 150 correcciones para reetiquetar
QWEN27=<ruta del GGUF> ./servidores.sh qwen27
$P etiquetar_hoja.py ${F%.txt}.hoja.tsv       # propone c/e/a con explicación; luego se revisa «nivel»
$P hoja_anotacion.py $F --recall out/sandi-gemma31-llm-v1-contexto-<fecha>.json [--columna nivel_qwen]
./servidores.sh stop                          # whisper-server suelto en :8082 (GPU 1) para la pista ASR
$P asr_sandi.py --corpus $F --audio $S/data/flac/dev/01 --label turbo
```
