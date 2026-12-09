# Voz y corrección del MVP del producto (D-21)

**Estado:** mediciones del 2026-12-08 en la rama `nicolas/s05-mvp-producto`; propuesta pendiente de revisión del equipo. **Responsable:** Nicolás (B); revisan Sebastián (plataforma) e Ivan (fonética). **Decisión:** [D-21](../REQUIREMENTS.md).
**Requisitos que toca:** RF-03, RF-05, RF-08, RNF-01, RNF-04, RNF-06, S05-P-02, S09-RF-03, S09-RF-07. **Relacionado:** [gramática y vocabulario (D-20)](GRAMATICA-VOCABULARIO.md), [calidad y latencia del tutor](CALIDAD-Y-LATENCIA-TUTOR.md) y [comité APR](COMITE-APR.md).

El MVP cambia la voz del prototipo ([flujo-agente](../../spikes/flujo-agente/README.md): Whisper y Piper) por Cohere Transcribe 2.0 y Libra-TTS, y añade la fonética en vivo y la corrección por repetición. Este documento registra qué se instaló, qué se midió antes de adoptar el cambio de ASR y cómo se eligen los 3 temas de la corrección.

## Resumen

- **El ASR nuevo no corrige más que Whisper.** Con voz sintética, Cohere nano conserva 56 de 59 errores (95 %), el 2B 54 (92 %) y Whisper `large-v3-turbo` 55 (93 %). Los modos `verbatim` y `clean` dan lo mismo. Con acento real no se midió (§2).
- **Se queda el nano.** Es el más fiel, cabe junto a Gemma 31B sin tocar la caché del LLM y ocupa 874 MB frente a 4,1 GB.
- **D-20 se mantiene.** Con la caché KV en 8 bits (la opción para que cupiera el 2B), el analizador da P 0,916 y R 0,983, frente a 0,921 y 0,983 con la configuración de D-20. No hizo falta adoptarla.
- **Latencia:** 728 ms de p50 y 979 ms de p95 (n = 20) desde el fin del turno hasta el primer audio del tutor, con transcripción incluida. La apertura tarda 0,3–0,6 s y los 3 temas están listos unos 13 s después de la despedida (§3).
- **Corrección:** con 4 turnos sintéticos con errores, el recorrido elige «he go → he went», «She don't like → She doesn't like» e «I have 20 years → I am 20 years old», y las repeticiones se juzgan bien (§4).

## 1. Componentes, versiones y hardware

| Pieza | Modelo o versión | Licencia | Dónde corre |
| --- | --- | --- | --- |
| Tutor, analizador D-20 y juez de repeticiones | Gemma 4 31B it Q4_K_M + borrador MTP, llama.cpp `e4b620a` (2026-11-19) | Gemma | llama-server en `:8081`, las dos GPU (`-sm tensor`) |
| STT | `CohereLabs/cohere-transcribe-2.0-nano` `5c711e6`, bf16, `transcript_mode=verbatim` | Apache-2.0 | servicio de voz, GPU física 0 |
| STT alternativo (no usado) | `CohereLabs/cohere-transcribe-2.0` `48365bd` | Apache-2.0 | — |
| TTS | `Ekam/Libra-TTS` HF `a29b9e6`, paquete `libra-tts` 0.1.1 (git `2642632`), 24 kHz | Apache-2.0 | servicio de voz, GPU física 1 |
| Fonética | `facebook/wav2vec2-xlsr-53-espeak-cv-ft` `2c73378`, fp16; IPA esperada con eSpeak NG | Apache-2.0 | servicio de voz, GPU física 0 |

- **Configuración de llama-server:** `-c 8192 -np 1 --jinja -sm tensor -fa on --swa-full --spec-type draft-mtp --spec-draft-n-max 3`, es decir, la de la §9.5 de [calidad del tutor](CALIDAD-Y-LATENCIA-TUTOR.md#95-lectura-y-configuración-recomendada). Caché KV en q8_0 (`-ctk q8_0 -ctv q8_0`) desde 2026-12-08: con f16 quedaban ~0,5 GB libres en la GPU de Cohere y XLSR, y un turno de ~29 s agotó la memoria ([DEMO-TUNEL](../verification/DEMO-TUNEL.md#incidente-falta-de-memoria-en-la-gpu)). Con q8_0 la calidad D-20 fue P 0,916 / R 0,983 frente a 0,921 / 0,983 con f16; no se volvió a medir la política del tutor (D-19).
- **Entorno de voz (`~/modelos-habla/venv-voz`):**
  - Python 3.12.15;
  - torch 2.15.0+cu132;
  - transformers 5.28.0.dev0 (`792ede7`; Cohere Transcribe 2.0 todavía no está en una versión publicada);
  - piper-tts 1.8.0;
  - FastAPI 0.165.2.
- **eSpeak:** si no está el ejecutable `espeak-ng`, el servicio usa la libespeak que trae piper (`/salud` informa cuál usa).
- **Hardware:**
  - 2× RTX 5060 Ti de 16 GB (driver 595.99.02);
  - Ryzen 9 7900X;
  - 26 GB de RAM;
  - Linux 7.0.
- **VRAM con todo cargado:** 15,5 y 15,8 GB de 16,3 GB tras la corrida de latencia con caché f16; 14,1 y 14,1 GB tras un recorrido completo con q8_0. Libra va sola en una GPU porque reserva mucha memoria al sintetizar. Cohere y XLSR comparten la otra.
- **Arranque:** [`servicios/servidores.sh`](../../servicios/servidores.sh). El servicio está en [`servicios/voz/servicio.py`](../../servicios/voz/servicio.py) y reutiliza sin modificarlas las funciones de `spikes/phonetic-evaluation/` de la rama `ivan/s01-calibrador-local`.

## 2. Fidelidad del ASR

Riesgo principal del cambio: si el ASR «arregla» lo que dice el estudiante, la corrección se queda sin material. Se repitió la pista de [GRAMATICA-VOCABULARIO.md](GRAMATICA-VOCABULARIO.md) con [`asr_fidelidad.py`](../../spikes/gramatica/asr_fidelidad.py), al que se añadió la opción `--motor cohere-nano|cohere-2b`. Las condiciones son las mismas: corpus sintético, 59 errores anotados y voz Piper `en_US-lessac-medium`.

| ASR | Variante | Conservados | Normalizados | Otro | Aceptables conservados |
| --- | --- | --- | --- | --- | --- |
| Whisper large-v3-turbo (D-20) | greedy | 55 (93 %) | 4 | 0 | — |
| Cohere nano | verbatim / clean | **56 (95 %)** | 3 | 0 | 16/18 |
| Cohere 2B | verbatim / clean | 54 (92 %) | 4 | 1 | 16/18 |

- **Lo que pierde el nano:**
  - «didn't accepted» → «didn't accept it»;
  - «travel» → «traveled», un pasado en *-ed* delante de consonante, igual que Whisper;
  - «informations» → «information».
- **Lo que pierde además el 2B:**
  - «depends of» → «depends on»;
  - «arrive» → «arrived»;
  - «win» → «winged».
- **Resultados:** `spikes/gramatica/out/asr-cohere-{nano,2b}-lessac-20261208-*.{md,json}` (fuera de git, como el resto de `out/`).
- **No medido:** acento real (Speak & Improve). Con Whisper, el acento real hacía que se normalizaran bastantes más errores (§5 de GRAMATICA-VOCABULARIO), y es probable que pase lo mismo con Cohere. Es la primera medición pendiente.

## 3. Latencia

Medida con [`servicios/recorrido.py --latencia 4`](../../servicios/recorrido.py). El script levanta la API en modo real dentro del proceso y la conecta a llama-server y al servicio de voz. Envía 5 frases con errores sintetizadas con Libra, 4 veces cada una, en frames de 20 ms a ritmo de micrófono. Todos los turnos van en una misma práctica del tema *restaurant*, nivel B1.

| Medida | Desde | Hasta | Resultado |
| --- | --- | --- | --- |
| Respuesta del tutor (n = 20) | `student.turn_ended` | `tutor.audio_started` (primera frase sintetizada, justo antes de enviar su primer frame) | p50 **728 ms**, p95 **979 ms**, mín 562, máx 1062 |
| Apertura | `POST /start` | `tutor.audio_started` | 316–602 ms |
| Temas listos | vencimiento del plazo | `correction.updated` con temas | 12,6–13,8 s (2 corridas) |

- **Qué incluye la respuesta:**
  1. transcripción del turno completo con Cohere;
  2. primera frase de Gemma, que se corta en una coma tras 3 o más palabras o al pasar de 8 palabras;
  3. síntesis de esa frase con Libra.

  No se midió el desglose.
- **Comparación con la ruta anterior:** no es directa. Los 172–242 ms de Whisper y Piper ([§9.5](CALIDAD-Y-LATENCIA-TUTOR.md#95-lectura-y-configuración-recomendada)) se contaban *después* de la transcripción; aquí la transcripción está incluida.
- **Corrida anterior** con otro script (audio de Libra remuestreado desde 24 kHz): p50 756 ms y p95 1032 ms (n = 20).
- **Diferencias con [METRICS §7](METRICS.md#7-latencia-rnf-01):**
  - son 20 turnos, no 100;
  - el punto de partida es la marca de fin de turno, no el fin de la voz: el navegador la envía tras el «tiempo para pensar» que elige el estudiante (1, 1,5 o 2,5 s de silencio; VAD por energía, umbral RMS 0,02). Con el valor por defecto, el estudiante espera unos 2,2 s en total. La medición es de cuando la pausa era de 700 ms; el tiempo del servidor no cambia;
  - el punto final es el aviso `tutor.audio_started`, que sale cuando la primera frase ya está sintetizada y justo antes de enviar su primer frame; no es el primer audio audible, y el cliente añade unos 0,2 s de margen.

  Aun así, cumple la referencia propuesta (p95 < 2 s).
- **Temas listos:** los ~13 s son el análisis D-20 de la conversación entera, que arranca en paralelo con la despedida del tutor. La pantalla muestra un indicador de espera.

Diagnóstico posterior de reproducción del tutor (2026-12-08): [conversión por bloques de 20 ms y Bluetooth](../verification/VOZ-REPRODUCCION-MVP.md). La corrección propuesta conserva Libra/Nina y crea el contexto del navegador a los 24 kHz del PCM. Las mediciones de latencia anteriores no incluyen esta nueva comprobación ni una prueba física con Bluetooth.

## 4. Selección de los 3 temas y repetición

El analizador de D-20 produce muchas observaciones por sesión, y D-20 dejaba pendiente cómo acotar lo que se muestra. [`habla/correction.py`](../../habla/correction.py) (`select_topics`) aplica esta regla:

1. **Barrera de citas:** la cita debe aparecer literal en un turno final del estudiante (se reparan las diferencias triviales) y la corrección debe cambiar alguna palabra.
2. **Un tema por cambio de palabras:** se agrupan por categoría y por las palabras que cambian; «he do» y «she do», con «do → does», son el mismo tema.
3. **Orden de prioridad:**
   1. lo que dificulta la comprensión;
   2. lo más frecuente;
   3. un turno que aún no tiene tema, para repartir;
   4. una corrección corta, de 8 palabras o menos;
   5. a igualdad, lo que apareció primero.
4. **Ocurrencia elegida:** de cada tema se usa la corrección más corta, que es la más fácil de repetir.

Para cada tema, el tutor dice con plantillas fijas en inglés:

> You said "…". Repeat with me: …

La frase modelo se sintetiza lenta. Hay 2 intentos por tema:

- **Primero, comparación normalizada:** minúsculas, sin puntuación ni muletillas y números en palabras; la forma correcta debe aparecer seguida dentro de lo dicho.
- **Si no coincide, Gemma decide** con JSON `{correct, hint}`. Así se aceptan, por ejemplo, las contracciones. El prompt pide una pista de 12 palabras como máximo.
- **Si el segundo intento falla,** el tema queda en «review» y se pasa al siguiente.

El informe publicado conserva la cita, la forma correcta, la explicación en español y el resultado de la repetición. La pronunciación figura como `not_evaluated`.

Recorrido real del 2026-12-08 (`servicios/recorrido.py` sin opciones):

1. La despedida anunció la corrección: «…Our conversation is now complete, so I will move on to some grammar and vocabulary corrections for you.»
2. Se eligieron 3 temas.
3. Se acertó el primero.
4. El segundo se falló dos veces: hubo pista («Use 'doesn't' instead of 'don't' for she.») y el tema quedó en «review».
5. Se acertó el tercero.
6. Se publicó el informe y no quedó audio temporal.

## 5. Limitaciones

- **Voz del estudiante:** toda la voz es sintética (Piper en §2, Libra en §3 y §4). Los recorridos con micrófono y acento real están en [MVP-PRODUCTO.md](../verification/MVP-PRODUCTO.md).
- **D-20 de punta a punta:** no se midió sobre la transcripción de Cohere. La cota que da §2 es que, con voz sintética, el ASR no deja ver como mucho 3 de 59 errores.
- **Fonética en vivo:** muestra lo que oye el reconocedor (XLSR), no una evaluación. Ivan advirtió que su alineación no debe leerse como «pronunciaste X en esta palabra». La comparación por palabra del MVP es la parte más expuesta a esa lectura (ver [COMITE-APR.md](COMITE-APR.md)).
- **XLSR en fp16:** no se comparó con fp32.
- **Una sesión a la vez:** todo cabe con una sola sesión activa y 8192 tokens de contexto. No se midió cuánto contexto consume una conversación de 10 minutos.

## 6. Replicación

```bash
servicios/servidores.sh                                   # llama-server + servicio de voz
PYTHONPATH=. ~/modelos-habla/venv-voz/bin/python servicios/recorrido.py              # recorrido con corrección
PYTHONPATH=. ~/modelos-habla/venv-voz/bin/python servicios/recorrido.py --latencia 4 # latencia, n = 20
cd spikes/gramatica && CUDA_VISIBLE_DEVICES=0 ~/modelos-habla/venv-voz/bin/python asr_fidelidad.py \
  --motor cohere-nano --label cohere-nano-lessac          # con el servicio de voz apagado (servidores.sh stop)
```
