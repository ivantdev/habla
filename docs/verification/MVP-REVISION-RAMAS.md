# Revisión de las ramas de origen del MVP (D-21)

**Fecha:** 2026-12-08. **Revisor:** Claude Code siguiendo la pauta [revisión de ramas](../../skills/revision-de-ramas/SKILL.md), antes de integrar en `nicolas/s05-mvp-producto`.

El MVP parte de `main` (que ya incluye `nicolas/s09-spike-gramatica`, PR #7) e integra tres ramas con un merge cada una:

- `sebastian/s00-interfaz-stitch`, en `6e4c22f`;
- `nicolas/s05-mvp-gemma`, en `ecbe3d6`;
- `ivan/s01-calibrador-local`, en `bf1fae2`.

Cada informe tiene dos partes:

- lo que se encontró **antes** de integrar, que se conserva tal como se entregó;
- un apartado **Seguimiento en el MVP** con lo que se hizo con cada hallazgo.

## origin/sebastian/s00-interfaz-stitch (interfaz y plataforma)

- **Estado:** d5fb1c3 (2026-12-08, Ivan, «integra el diseño de Stitch»), sobre 3 commits de Sebastián (36f74a7, 75f3d4a, cc9619a). Está 4 commits por delante y 12 por detrás de main. Es `sebastian/s00-arquitectura` (PR #6) más el commit de Stitch.
- **Aporta:**
  - backend FastAPI (`habla/`):
    - máquina de estados en SQLite: ready→conversation→anchors→processing→completed;
    - reloj por `tick()` cada 100 ms;
    - canal WebSocket con cabecera binaria de 56 bytes;
    - almacenamiento, validador del informe e historial;
  - contratos (`contracts/v1.json` y fixtures);
  - frontend React 19 / Vite 8 con el diseño de Stitch;
  - ADR-001, ADR-003 y verificación.
- **Queda fuera para el MVP:**
  - captura de micrófono simulada (`FixtureStream.sendTurn`, tono de 420 Hz);
  - simuladores de ASR, tutor y TTS;
  - tutor sin historial;
  - anclas cableadas en el orquestador, el informe y el contrato.
- **Puntos de integración:**

  | Punto | Ubicación |
  | --- | --- |
  | inyección de adaptadores | `orchestration.py:85` |
  | ASR | `orchestration.py:396` |
  | tutor | `orchestration.py:405` |
  | TTS | `orchestration.py:406` |
  | cierre por reloj | `tick()` `:122-123` → `_close_conversation` `:219-227` |
  | `_speak` (frames de 882 B a 22 050 Hz) | `orchestration.py:432-461` |
  | `receive_audio`, para la fonética | `orchestration.py:359-375` |
  | eventos | `_notify`, con payload libre |
  | `TRANSITIONS` | `storage.py:14-19` |
  | enum `Status` | `contracts.py:23-30` |

- **Dependencias:** Python 3.12 + uv, Node ≥ 22.12, puertos 8000 (API) y 3000 (Vite). `HABLA_MODE` solo admite `fixture` o `demo`.
- **Riesgos:**
  - sin conflictos (merge-tree limpio);
  - `habla/` es módulo de A;
  - el plazo `model_seconds=10` es para ASR, LLM y TTS juntos;
  - `speech_start` se ignora mientras responde el tutor;
  - la cola de salida es de 128;
  - el TTS no va en streaming;
  - las etiquetas de simulación son fijas;
  - la documentación de verificación está desactualizada (fuentes).
- **Pruebas:**
  - `uv sync --locked`, `npm ci` y `npm run build`: OK;
  - `npm test`: 2/2;
  - **`uv run --locked pytest`: intermitente en Linux.** Hubo de 1 a 4 fallos en 6 de 8 corridas: `CancelledError` al cerrar el WebSocket del TestClient, y `wait_for("incomplete")` que no llega en 4 s. La causa raíz no se determinó. Sebastián declara 20/20 en Windows.
- **Criterios:** la rama declara S00, S04, S06, S09, S10 y S12 en perfil simulado; esta revisión no los da por comprobados. No toca SPEC-05.
- **Recomendación:** integrar con cambios: aislar las pruebas inestables, acordar con Sebastián los cambios en `habla/` (fase de corrección, sin anclas) y registrar la decisión.

**Seguimiento en el MVP.**

- **Causa de la intermitencia, encontrada y corregida en `habla/ws.py`:**
  - el `finally` hacía `await gather` de las tareas canceladas mientras anyio cancelaba, lo que duplicaba la cuenta de cancelaciones. Ya no espera;
  - `detach` se llama antes de cancelar. Antes, la cancelación interrumpía el `await` y no liberaba el cupo: es lo que hacía fallar `test_atomic_slot` en HEAD.

  Desde entonces la suite pasó 5 de 5 corridas.
- **Anclas:** se quitaron del recorrido y en su lugar está el estado `correction`.
- **Plazos y voz:** en modo `real` el plazo es de 60 s, el TTS va frase a frase y el audio del tutor sale a 24 kHz.
- **Turnos:** `speech_start` sigue sin interrumpir al tutor, porque el cliente es semidúplex.
- **Propuestas para Sebastián:** todos los cambios en `habla/` se le proponen en el PR (ver [MVP-PRODUCTO.md](MVP-PRODUCTO.md#cambios-en-módulos-de-otras-personas)).

## origin/nicolas/s05-mvp-gemma (flujo de voz)

- **Estado:** 5abfad9 (2026-11-22). Está 5 commits por delante y 7 por detrás de main, sin PR.
- **Aporta:**
  - `spikes/flujo-agente`: MVP semidúplex con:
    - el worklet de `spikes/audio-channel`;
    - fin de turno por energía en el servidor (`--rms 0.02 --hangover-ms 600 --min-speech-ms 300`);
    - streaming del LLM con corte por frase;
    - Piper frase a frase;
  - `servidores-gemma.sh`;
  - `calidad.py`, con el bloque de fase al final (`calidad.py:170-173`);
  - `perfil.py`;
  - CALIDAD-Y-LATENCIA-TUTOR.md;
  - ELECCION-LLM-TUTOR.md, donde Gemma 31B es candidato, no decisión.
- **Dependencias:**
  - Gemma 4 31B Q4_K_M + MTP;
  - Whisper y Piper, que el MVP sustituye;
  - el puerto 8000 coincide con el de la app de Sebastián.
- **Riesgos:**
  - sin conflictos (merge-tree limpio con main y con la rama de Sebastián);
  - protocolo propio en vez de C-04. En C-04 el cliente marca el fin de turno con `student.speech_started` y `student.turn_ended`, con cabecera de 40 bytes;
  - las firmas `tutor()` y `tts()` de Sebastián no tienen historial ni streaming.
- **Defectos leídos en el código:**
  1. `SENTENCE_END` con `$` corta frases a mitad del streaming ("3." + "50");
  2. si falla el LLM quedan dos `user` seguidos;
  3. la apertura usa un `user` oculto en vez de la fase `opening`;
  4. la fase va dentro del system, lo que cierra peor: 15/30 frente a 30/30 con la fase al final;
  5. `build_system_prompt` solo admite el tema restaurante (AssertionError con otro tema);
  6. no hay pre-roll;
  7. el umbral de energía es fijo.
- **Pruebas:**
  - `py_compile` OK en `server`, `bench`, `calidad` y `perfil`;
  - `node --check` y `bash -n` OK;
  - pytest de `spikes/audio-channel`: 24 passed;
  - la simulación del fin de turno con tonos es correcta;
  - se omitió la prueba de extremo a extremo con modelos.
- **Criterios:** S05-P-02 (candidato), POL-10/D-19 y POL-13; evidencia parcial de S05-CA-03. No queda comprobado ningún S05-CA.
- **Recomendación:** integrar; adaptar (no copiar) corrigiendo los defectos 1, 3, 4 y 5.

**Seguimiento en el MVP.** El código se adaptó en `habla/adapters/tutor.py` y `web/src/microphone.js`. El spike queda como estaba.

| Defecto | Solución en el MVP |
| --- | --- |
| 1 | Un fin de frase cuenta solo si va seguido de espacio. |
| 2 | `messages` fusiona los roles consecutivos. |
| 3 | La apertura lleva solo el system con la fase `opening`. |
| 4 | El bloque de fase va al final del historial. |
| 5 | La ficha sale de FICHAS.md o, si no la hay, del catálogo. |
| 6 | El pre-roll es de 10 frames. |
| 7 | **Sigue abierto:** el umbral sigue fijo (RMS 0,02 en el navegador). |

El fin de turno pasa al cliente, que envía `student.turn_ended`, como pide C-04.

## origin/ivan/s01-calibrador-local (fonemas)

- **Estado:** 549ab96 (2026-12-05). Está 8 commits por delante y 7 por detrás de main. Contiene s01-comite-apr, s01-demo-pronunciacion y s01-investigacion-apr, pero no s01-full-duplex. Sin PR visible.
- **Aporta:**
  - `spikes/phonetic-evaluation` (44 .py, demo web y locks), y 10 documentos y 10 JSON en `docs/experiments`;
  - +3 líneas en AGENTS.md y +4 en METRICS.md.
- **Funciones reutilizables:**
  - **IPA libre:** `recognition.ctc_symbols` (greedy; beam no mejoró) + `Engine.infer` de `web_demo.py:92-96`. Puerta de silencio con RMS < 0,001.
  - **IPA esperada:** `audit_g2p.reference_from_text` (espeak-ng con `--stdin` y salto de línea) → `parse_ipa` (ARPAbet; si un símbolo no tiene mapeo, la frase queda sin alinear).
  - **Comparación global:** `recognition.compare_reference` (Levenshtein, sin palabras).
  - **Por fonema con tiempos:** `phonetics.score_phones` / `xeus.score_xeus`.
- **Detector ligero:** no se adopta (árboles P 65 % R 13 %; GOP conservador P 70 % R 5 %).
- **Modelos:**
  - XLSR base `facebook/wav2vec2-xlsr-53-espeak-cv-ft@2c73378`: Apache-2.0, ~300M, pico medido de 1,44 GB en fp32;
  - KoelLabs: AGPL, acceso restringido;
  - PhoneticXEUS: ~600M, CC-BY-NC-SA, carga código descargado.

  Ningún peso estaba en disco.
- **Dependencias:** torch 2.14.1+cu130, transformers 5.26.0, scipy y praatio. Falta el ejecutable `espeak-ng` (están libespeak-ng1 y espeak-ng-data 1.52.0) y también `ffmpeg`.
- **Riesgos:**
  - merge limpio, pero toca AGENTS.md y METRICS.md, que son compartidos;
  - la conversación libre era de la iteración 2 en el ROADMAP, que el equipo ya no sigue;
  - Ivan advierte que la alineación global no debe convertirse en «pronunciaste X en esta palabra»;
  - las variantes aceptables por palabra no están implementadas;
  - `xeus.py` usa rutas relativas y `snapshot_download` sin modo offline.
- **Pruebas:**
  - unittest, 62 casos: 59 OK, 1 omitido (falta espeak-ng) y 4 errores de subtest por falta de ffmpeg (entorno);
  - `compileall`, `node --check` y `git diff --check` OK;
  - no se probó nada con modelos ni GPU.
- **Criterios:** según Ivan, S01-CA-01 a 03 y S08-CA-01/04/07 parciales; ninguno se comprobó aquí.
- **Recomendación:** integrar. Para el MVP:
  - envolver sus funciones desde un módulo propio sin editar sus archivos;
  - usar XLSR base (Apache, sin código remoto);
  - instalar espeak-ng;
  - descargar los pesos fijados;
  - presentar la IPA como «lo que oye el reconocedor».

**Seguimiento en el MVP.**

- `servicios/voz/servicio.py` importa `ctc_symbols` y `normalized_atoms` de `recognition`, `PHONE_IPA` y `edit_alignment` de `phonetics` y `DIPHTHONGS` de `xeus`, todos de `spikes/phonetic-evaluation/`, sin modificarlos. La consulta a eSpeak está copiada de `audit_g2p.py` y no importada.
- Usa XLSR base en `2c73378`, en fp16.
- Sin `espeak-ng` instalado, recurre a la libespeak que trae piper.
- La interfaz rotula la IPA como lo que oye el reconocedor, y el informe no evalúa la pronunciación.
- **Riesgo abierto:** el MVP añade una comparación por palabra (ventanas por palabra con XLSR frente a eSpeak), que es la lectura contra la que advierte Ivan. Se le pide revisarla en el PR (ver [MVP-PRODUCTO.md](MVP-PRODUCTO.md#riesgos-abiertos)).
