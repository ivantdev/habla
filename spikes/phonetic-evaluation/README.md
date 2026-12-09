# Evaluación fonética fuera de línea — SPEC-01 / SPEC-08

El helper `pronunciation.py` se reutiliza en la propuesta de panel del MVP para comparar referencias alternativas y localizar segmentos IPA. Es una comparación informativa, separada de la calibración GOP descrita aquí. [Comportamiento, procedencia del léxico y comprobaciones](../../docs/verification/IPA-CONTEXTO-MVP.md).

Prototipo experimental de C: audio → fonemas → alineación CTC → GOP → umbral en validación. No está conectado a la aplicación. Respeta el alcance de anclas en inglés de C-09; no entrena un clasificador ni consume prueba.

## Entorno reproducido

Desde la raíz del repositorio, con `uv` y Python 3.12:

```sh
uv --cache-dir /tmp/habla-apr-uv-cache venv --python 3.12 data/apr/.venv
uv --cache-dir /tmp/habla-apr-uv-cache pip install --python data/apr/.venv/bin/python --torch-backend cu130 torch==2.14.1
uv --cache-dir /tmp/habla-apr-uv-cache pip install --python data/apr/.venv/bin/python -r spikes/phonetic-evaluation/requirements.lock
```

El lock corresponde a Linux, PyTorch CUDA 13.0 y las GPU del PC de Ivan. `nvidia-smi` debe funcionar en el contexto donde se ejecute la inferencia. En esta sesión el sandbox no ve el controlador; fuera de él sí funciona. Los modelos del estudio inicial son públicos; KoelLabs, añadido a la demo, requiere acceso en Hugging Face.

## Datos y evaluación

Las particiones están fijadas en [protocol.json](protocol.json) antes de inferir validación. La descarga verifica los SHA-256 LFS de una revisión inmutable del mirror de L2-ARCTIC. Extrae únicamente las 150 muestras anotadas por hablante de validación, sus transcripciones y anotaciones. Guarda la licencia original y la procedencia en `data/apr/l2-arctic/`. Uso experimental no comercial; no redistribuir los audios en Git.

```sh
HF_HOME=data/apr/hf-cache data/apr/.venv/bin/python spikes/phonetic-evaluation/prepare.py
HF_HOME=data/apr/hf-cache HF_HUB_DISABLE_TELEMETRY=1 data/apr/.venv/bin/python spikes/phonetic-evaluation/evaluate.py --output data/apr/runs/gop-validation-v1 --device cuda:0
```

Las comparaciones usan el mismo comando con `--model huper`, `--model w2v2-lv60` o `--model xeus` y otro `--output`. Sus revisiones y licencias están fijadas en `evaluate.py`.

Los primeros tres modelos usan clases de Transformers. PhoneticXEUS ejecuta código de su revisión fija, descargado en `data/apr/vendor/`; se inspeccionó antes de ejecutar. `xeus.py` carga todos los pesos safetensors con `strict=True`, conserva autocondicionamiento en capas 4/8/12 y usa una ruta local para evitar que el wrapper upstream resuelva código de `main`. Así se evita además una incompatibilidad de ese wrapper con el cargador de Transformers 5. Sus diftongos se alinean como dos átomos IPA y se agregan a una oportunidad esperada; no se equipara su tasa de errores atómicos con PER ARPAbet ni se calcula diagnóstico de sonidos producidos.

`--output` exige un directorio nuevo. Los logits se conservan en `data/apr/logits/w2v2-base/`, con hash de audio, revisión y vocabulario. Para repetir la puntuación sin GPU ni descargar pesos:

```sh
data/apr/.venv/bin/python spikes/phonetic-evaluation/evaluate.py --cached-only --device cpu --output data/apr/runs/gop-validation-replay
```

Variantes ensayadas, también sobre los mismos logits y sin entrenamiento:

```sh
data/apr/.venv/bin/python spikes/phonetic-evaluation/rescore_ctc.py --input data/apr/runs/gop-validation-v2 --output data/apr/runs/gop-af-sd-replay --device cuda:0
data/apr/.venv/bin/python spikes/phonetic-evaluation/calibrate.py --input data/apr/runs/gop-validation-v2 --output data/apr/runs/gop-calibrated-replay
data/apr/.venv/bin/python spikes/phonetic-evaluation/calibrate.py --input data/apr/runs/gop-validation-v2 --target-precision .80 --output data/apr/runs/gop-p80-replay
data/apr/.venv/bin/python spikes/phonetic-evaluation/rescore_free.py --input data/apr/runs/gop-validation-v2 --output data/apr/runs/gop-free-replay
```

`gop-validation-v2` es la repuntuación actual del modelo base, generada con `evaluate.py --cached-only`. Para reproducir desde cero basta ejecutar `evaluate.py` con ese nombre como salida. `rescore_ctc.py` calcula GOP-CTC-AF-SD por enumeración de sustituciones/borrado y suma CTC de sus alineaciones. `calibrate.py` explora umbrales por sonido y registra soporte mínimo de 20 detecciones en tres hablantes, junto con la comprobación dejando fuera un hablante de validación. Esta variante por sonido requiere revisión de S01-P-01/S08-P-01; no sustituye automáticamente el umbral global del plan.

La salida incluye `units.jsonl` (oportunidades y errores), `utterances.json` (hashes y denominadores), curvas precisión-recall y `report.json` (configuración, resultados e intervalos por hablante). El umbral se elige solo en validación. Las inserciones se cuentan aparte: no tienen una unidad esperada a la que atribuirlas en METRICS §2. No se declara medida la detección de inserciones.

## Verificaciones

```sh
data/apr/.venv/bin/python -m unittest discover -s spikes/phonetic-evaluation -p 'test_*.py' -v
data/apr/.venv/bin/python -m compileall -q spikes/phonetic-evaluation
git diff --check
```

La alineación se contrasta con enumeración exhaustiva de rutas CTC pequeñas, incluidas repeticiones y blanks. Las métricas cubren denominadores nulos, empates, selección del umbral y bootstrap por hablante. Estas comprobaciones no sustituyen las pruebas de producto S08-CA-*.

## Límites del experimento

- El texto fonético esperado se reconstruye desde las etiquetas canónicas del corpus; los tiempos y errores humanos no entran en la puntuación. La transferencia a G2P de frases nuevas requiere otra comprobación.
- El mapeo ARPAbet/IPA y sus variantes están explícitos en `phonetics.py`. Se elimina estrés léxico, `AX` se agrupa con `AH` y se corrigen dos erratas originales (`ER)` y `Y_`). Las desviaciones `*` conservan la etiqueta de error del corpus; no prueban un problema de comprensión según RNF-06.
- GOP es una razón de posteriors en estados no blank de Viterbi CTC. Su puntuación no es una probabilidad de error. La segunda variante exige además desacuerdo de la decodificación libre; no se usa ASR → G2P como observación acústica.
- Los intervalos estimados son de estados acústicos alineados. Las omisiones pueden forzar una alineación débil. Falta calibrar incertidumbre y validez de anclas antes del adaptador real.
- Los resultados son de calibración sobre seis hablantes; el bootstrap no convierte seis hablantes en una muestra amplia ni elimina el optimismo de seleccionar en validación.

Investigación y resultados: [investigación APR](../../docs/experiments/INVESTIGACION-APR.md), [métricas](../../docs/experiments/METRICS.md).

`adapter.py` normaliza puntuaciones compatibles con C-05 para fixtures, con versiones, IDs estables, cobertura y evidencia separadas. Conserva GOP en nats como escala de confianza, omite el diagnóstico observado y exige unidades revisadas pedagógicamente para emitir evidencia. No autoriza audio, valida anclas, ejecuta la cola ni publica en sesiones: esas conexiones siguen pendientes.

## Validez de anclas

```sh
HF_HOME=data/apr/hf-cache data/apr/.venv/bin/python spikes/phonetic-evaluation/validity.py --output data/apr/runs/anchor-validity-synthetic-v1 --device cuda:0
```

Usa los 900 originales y, sobre los primeros 20 enunciados de cada hablante de validación, genera silencio, truncado al primer 25 %, ruido sin voz y referencia de otro texto. La voz con ruido a 0 dB se informa como estrés sin etiqueta humana. Calibra energía y apoyo acústico del texto, conservando errores de pronunciación como muestras válidas. El objetivo técnico de falso inválido ≤1 % es exploratorio; no es un criterio aprobado. No sustituye las muestras grabadas con B ni la prueba de micrófono del producto.

## Transferencia del texto a la referencia fonética

Con eSpeak NG 1.52.0 instalado en el sistema, sin GPU ni nueva inferencia:

```sh
data/apr/.venv/bin/python spikes/phonetic-evaluation/audit_g2p.py --output data/apr/runs/g2p-transfer-replay
```

Se genera la referencia desde las 900 transcripciones de validación y se comprueba la alineación con los logits XLSR existentes. Se preservan diftongos y se descomponen los tokens compuestos mediante el inventario explícito. Si un sonido no tiene mapeo, toda la referencia queda sin alinear: no se elimina el sonido ni se rechaza la voz del estudiante. No se reasignan etiquetas humanas a oportunidades distintas para calcular precisión.

El comando termina el texto de `--stdin` con un salto de línea: sin él, esta versión de eSpeak puede pronunciar mal la última palabra (`time` como /tɪm/). La prueba con `time` y `game` verifica este comportamiento usando el ejecutable real. [Resultados y referencias provisionales](../../docs/experiments/TRANSFERENCIA-G2P.md).

## Web local para probar el micrófono

Desde la raíz, con el entorno anterior, `espeak-ng` y `ffmpeg` instalados:

```sh
HF_HOME=data/apr/hf-cache HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 data/apr/.venv/bin/python spikes/phonetic-evaluation/web_demo.py --device cuda:1 --port 8766 --models xeus koel w2v2-base
```

Abrir **http://localhost:8766**, elegir o editar una frase, permitir el micrófono y pulsar «Detener y comparar». También admite cargar audio de hasta 20 segundos/4 MB, volver a comparar el mismo audio y descargarlo mediante una acción explícita. Se cargan y calientan una vez PhoneticXEUS, KoelLabs English y la base anterior. `--device cpu` permite ejecutarlos sin CUDA. No se necesitan paquetes web adicionales.

Los pesos deben estar descargados: XEUS y la base usan las revisiones del estudio inicial. KoelLabs está fijado en `67d248e15989203d3538ae04e8d2cf44f5b3edad`. Aceptar primero el acceso en [su página](https://huggingface.co/KoelLabs/xlsr-english-01), iniciar sesión con `data/apr/.venv/bin/hf auth login` y descargar:

```sh
data/apr/.venv/bin/hf download KoelLabs/xlsr-english-01 --revision 67d248e15989203d3538ae04e8d2cf44f5b3edad --cache-dir data/apr/hf-cache/hub
```

Este comando usa la sesión HF habitual; no cambiar `HF_HOME` al descargar si el token está en la ubicación predeterminada. El servidor sí usa la caché local y modo sin conexión. Para ejecutarlo sin KoelLabs, usar `--models xeus w2v2-base`; para cargar solo la base, `--models w2v2-base`.

La IPA esperada procede del texto mediante eSpeak; las tres IPA nativas proceden del audio mediante decodificación CTC libre. La distancia usa el mismo inventario inglés normalizado para todos, divide diftongos y omite nasalización/aspiración. Se conservan símbolos desconocidos como diferencias. Bajo el supuesto de lectura correcta, menor distancia favorece al reconocedor; no es confianza ni precisión de detección. La tabla adicional usa alineación forzada: solo la base conserva sus umbrales experimentales L/P/TH/Z, sin transferirlos a XEUS/KoelLabs. Una referencia no mapeada conserva la IPA libre y omite la comparación. La señal de muy baja energía no genera hipótesis fonéticas.

El servidor escucha solo en `127.0.0.1`, limita las entradas, verifica origen/Host y admite un análisis a la vez. El audio se decodifica en memoria y no se guarda; el reproductor conserva una copia temporal en el navegador. No existe historial, API del producto ni envío de grabaciones a proveedores externos.

Esta prueba con micrófono fue solicitada explícitamente por Ivan y permanece en el módulo experimental de C. No conecta las interfaces reales bloqueadas en S01-P-01/S08-P-01 ni declara cerrados sus criterios. El campo de texto permite pegar una hipótesis de lo que quiso decir el usuario; no integra ni modifica el trabajo LLM de B. Antes de comparar en conversación hay que tratar su incertidumbre y las variantes aceptables de pronunciación. [Decisiones y comprobaciones de esta demo](../../docs/experiments/DEMO-PRONUNCIACION.md).

Comprobación técnica de los tres modelos, con el servidor encendido y un directorio nuevo:

```sh
data/apr/.venv/bin/python spikes/phonetic-evaluation/compare_samples.py --output data/apr/runs/demo-three-models-replay
```

Usa la primera muestra anotada de cada uno de los seis hablantes de validación, sin tocar prueba. Registra hashes del mismo PCM, versiones, textos y salidas. KoelLabs declara entrenamiento con L2-ARCTIC: esta comprobación no mide generalización ni selecciona al ganador. Licencias: XEUS CC-BY-NC-SA-4.0, KoelLabs AGPL-3.0 y base Apache-2.0; el acceso HF a KoelLabs implica compartir información de la cuenta con sus autores, sin enviarles grabaciones locales.

Comprobar también la sintaxis del cliente:

```sh
node --check spikes/phonetic-evaluation/web/app.js
```

## Auditoría de tolerancias y configuración

`audit_options.py` compara tres entradas (original, ganancia y recorte de extremos por energía) con CTC greedy y prefix beam sin LM de anchos 8/32 para cada modelo, sobre un audio local. Registra revisiones, hashes, entorno y logits; no cambia la demo ni calibra confianza. Su comparación candidata v3 expande africadas para comprobar diferencias de tokenización, conservando aparte la métrica v2 publicada.

```sh
HF_HOME=data/apr/hf-cache HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 data/apr/.venv/bin/python spikes/phonetic-evaluation/audit_options.py --audio habla-prueba-david-bought.webm --text 'David bought a very big bag for the trip.' --device cuda:1 --output data/apr/runs/ivan-david-options-replay
```

El archivo de voz se suministra localmente, está ignorado por Git y no se descarga. `--output` exige un directorio nuevo; se guardan allí informes, logits y las tres entradas PCM. Una lectura asumida correcta no aporta etiquetas humanas de precisión/recall. [Resultados, configuración recomendada y propuesta de tolerancias](../../docs/experiments/TOLERANCIAS-Y-SELECCION-APR.md).

## Experimento del comité XEUS/base

Con las salidas iniciales `gop-validation-v2` y `xeus-validation-v1` preparadas, sin GPU:

```sh
data/apr/.venv/bin/python spikes/phonetic-evaluation/evaluate_committee.py --output data/apr/runs/committee-replay
```

Compara motores individuales, la base conservadora y tres reglas de corroboración. Verifica audio, anotaciones y oportunidades; recalibra sin el hablante excluido en cada fold. Conserva errores no detectados al calcular recall y registra aparte abstenciones/cobertura. `--output` debe ser nuevo. Protocolos versionados en `committee_protocol.json` y `committee_protocol_v2.json`; perfiles, predicciones y reportes se guardan localmente.

Para una grabación con el servidor local encendido:

```sh
data/apr/.venv/bin/python spikes/phonetic-evaluation/run_committee.py --audio habla-prueba-david-bought.webm --text 'David bought a very big bag for the trip.' --profile docs/experiments/results/s01-committee-experimental-profile.json --output data/apr/runs/committee-user-replay
```

El perfil requiere exactamente XEUS/base en las revisiones fijadas. La fusión verifica el mismo PCM y referencia; conserva candidatos, evidencia y cobertura, sin declarar diagnóstico de fonemas producidos. No modifica la demo ni integra el producto. [Resultados y decisión para el MVP](../../docs/experiments/COMITE-APR.md): las reglas de acuerdo obligatorio ensayadas no se recomiendan como detector principal.

## Puntuador Phonoryx ya entrenado

Prueba sin entrenamiento propio y sin servicios externos. No se adopta como detector: [resultados y límites](../../docs/experiments/PUNTUADOR-PREENTRENADO.md). El adaptador de frases sigue el benchmark por palabra de Phonoryx (MIT); los pesos publicados conservan los términos FunASR 1.1.

Preparar por separado del entorno de la demo:

```sh
git clone https://github.com/zhihz/Phonoryx.git data/apr/vendor/phonoryx
git -C data/apr/vendor/phonoryx checkout e875968163e20fd411415ae31d90afed6c31f143
uv pip install --python data/apr/.venv/bin/python --target data/apr/phonoryx-deps --no-deps -r spikes/phonetic-evaluation/requirements-phonoryx.lock
HF_HOME=data/apr/hf-cache data/apr/.venv/bin/python data/apr/vendor/phonoryx/scripts/download_model.py --output data/apr/phonoryx-model/SenseVoiceSmall
```

Los checkpoints se usan directamente desde `assets/research-heads/`, verificando el manifiesto; no se ejecutan scripts de entrenamiento. Prueba con audio propio:

```sh
PYTHONPATH=data/apr/phonoryx-deps:data/apr/vendor/phonoryx/src HF_HUB_OFFLINE=1 data/apr/.venv/bin/python spikes/phonetic-evaluation/run_phonoryx.py --audio habla-prueba-david-bought.webm --text 'David bought a very big bag for the trip.' --output data/apr/runs/phonoryx-user-replay --device cuda:1
```

Repetir la evaluación pública, con la validación L2-ARCTIC preparada por los pasos iniciales:

```sh
PYTHONPATH=data/apr/phonoryx-deps:data/apr/vendor/phonoryx/src HF_HUB_OFFLINE=1 data/apr/.venv/bin/python spikes/phonetic-evaluation/evaluate_phonoryx.py --output data/apr/runs/phonoryx-validation-replay --device cuda:1
```

`--output` exige un directorio nuevo. Las puntuaciones 0–2 por sonido y 0–10 por palabra no son probabilidades. El comando no genera observaciones pedagógicas ni una nota global. No cambia los modelos de la web en 8766.

## Detector ligero local entrenado

Experimento autorizado por Ivan para adelantar esta comparación de la iteración 2. [Resultados](../../docs/experiments/CALIBRADOR-LIGERO-RESULTADOS.md): no se adopta ninguna de las variantes ensayadas. Se entrenan pesos pequeños en CPU sobre características acústicas de XLSR/XEUS; los reconocedores permanecen congelados. No hay APIs ni gastos. Requiere la preparación y evaluación de validación anteriores.

```sh
uv --cache-dir /tmp/habla-apr-uv-cache pip install --python data/apr/.venv/bin/python --target data/apr/detector-deps --no-deps -r spikes/phonetic-evaluation/requirements-detector.lock
data/apr/.venv/bin/python spikes/phonetic-evaluation/prepare_training.py
HF_HOME=data/apr/hf-cache HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 data/apr/.venv/bin/python spikes/phonetic-evaluation/extract_detector_training.py --output data/apr/runs/detector-training-features-replay --device cuda:1
PYTHONPATH=data/apr/detector-deps data/apr/.venv/bin/python spikes/phonetic-evaluation/train_detector.py --training data/apr/runs/detector-training-features-replay --output data/apr/runs/detector-logistic-replay
PYTHONPATH=data/apr/detector-deps data/apr/.venv/bin/python spikes/phonetic-evaluation/train_detector.py --training data/apr/runs/detector-training-features-replay --protocol spikes/phonetic-evaluation/detector_hist_protocol.json --output data/apr/runs/detector-hist-replay
PYTHONPATH=data/apr/detector-deps data/apr/.venv/bin/python spikes/phonetic-evaluation/train_detector.py --training data/apr/runs/detector-training-features-replay --protocol spikes/phonetic-evaluation/detector_hist_protocol.json --calibration-target 0.8 --output data/apr/runs/detector-hist-p80-replay
```

`prepare_training.py` descarga y verifica solo los doce hablantes de entrenamiento; YBAA tiene 149 anotaciones, los demás 150. La extracción produce exactamente las mismas oportunidades para ambos motores y registra las dos anotaciones YDCK con límites de un tier auxiliar inconsistentes, sin cambiar sus fonemas. `train_detector.py` verifica hashes, revisiones, audios y particiones; ajusta pesos únicamente con entrenamiento y elige capacidad/umbral dejando fuera cada voz de validación. Las categorías desconocidas no amplían el vocabulario entrenado.

`report.json` contiene métricas al recalibrar con toda validación (`in_sample`) y excluyendo hablantes (`held_out`), desglose por L1, IC, tiempos, comandos y hashes. `profile.json`, `detector.joblib`, curva PR y predicciones se conservan en el directorio local ignorado; `eligible_for_demo_adoption` es falso en las tres variantes. La puntuación del clasificador no es una probabilidad calibrada de error. No se conecta a la web ni a C-05. La prueba final permanece reservada.
