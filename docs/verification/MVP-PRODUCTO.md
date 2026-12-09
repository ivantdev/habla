# Verificación del MVP del producto (D-21)

**Fecha:** 2026-12-08. **Rama:** `nicolas/s05-mvp-producto`. **Entorno:**

- Linux 7.0, Python 3.12 (API y servicio de voz), Node 24;
- 2× RTX 5060 Ti de 16 GB.

Modelos, versiones y mediciones en [MVP-VOZ.md](../experiments/MVP-VOZ.md). Revisión de las ramas de origen en [MVP-REVISION-RAMAS.md](MVP-REVISION-RAMAS.md).

## Qué cambia

El recorrido de [D-21](../REQUIREMENTS.md):

1. El estudiante elige nivel, tema, duración y tiempo para pensar (1, 1,5 o 2,5 s de silencio cierran su turno).
2. El tutor se presenta con un texto fijo (`INTRO`) que termina preguntando el nombre del estudiante; el reloj arranca al terminar. Gemma saluda por el nombre y lo usa de vez en cuando, también en la despedida; no se guarda entre prácticas.
3. Conversa por voz con el tutor (Gemma 4 31B en llama-server, Cohere Transcribe 2.0 nano y Libra-TTS).
   Si vuelve a hablar mientras el tutor prepara o empieza la respuesta, el tutor se calla y la continuación se une a su turno.
4. Al terminar cada turno, ve palabra por palabra la IPA que oye el reconocedor.
5. Al vencer el plazo nada se corta: el estudiante termina su idea (tope de 20 s) o el tutor su respuesta, y entonces el tutor se despide y anuncia la corrección (`test_time_up_lets_the_student_finish_before_the_farewell`).
6. Repasa hasta 3 temas de gramática o vocabulario por repetición guiada, con 2 intentos por tema.
7. La pantalla final resume los temas y enlaza al informe.

| Pieza | Archivos |
| --- | --- |
| Servicio de voz (STT, TTS y fonética) | [`servicios/voz/servicio.py`](../../servicios/voz/servicio.py), [`servicios/servidores.sh`](../../servicios/servidores.sh), [`servicios/recorrido.py`](../../servicios/recorrido.py) |
| Adaptadores reales | [`habla/adapters/`](../../habla/adapters/): cliente de voz, tutor con historial y streaming, analizador D-20 y juez de repeticiones |
| Corrección | [`habla/correction.py`](../../habla/correction.py): selección de temas, plantillas del tutor, intentos e informe |
| Orquestación | [`habla/orchestration.py`](../../habla/orchestration.py): fase de cierre, estado `correction`, fonética al cerrar cada turno (la IPA en vivo se retiró el 2026-12-08, ver [DEMO-TUNEL](DEMO-TUNEL.md#incidente-falta-de-memoria-en-la-gpu)), síntesis frase a frase y sin anclas |
| Contratos | `Status.CORRECTION`, `CorrectionState`, `CorrectionTopic` y `PhoneticWord`; `Observation` gana `correction_en` y `repetition`. Regenerados `contracts/v1.json` y los fixtures. |
| Web | [`web/src/microphone.js`](../../web/src/microphone.js) (VAD semidúplex con pre-roll) y [`web/src/Practice.jsx`](../../web/src/Practice.jsx) (panel fonético, aviso de tiempo cumplido, pantalla de corrección y pantalla final) |
| Política del tutor | La fase `closing` anuncia la corrección ([POLITICA-TUTOR.md](../content/POLITICA-TUTOR.md)). |

## Comprobaciones ejecutadas

| Comprobación | Resultado |
| --- | --- |
| `uv run --locked pytest` | Ver [estado final](#estado-final-de-las-comprobaciones). Sin GPU: simuladores y servicios falsos (`httpx.MockTransport`). |
| `npm test` | 8/8 |
| `npm run build` | OK |
| `~/modelos-habla/venv-voz/bin/python -m compileall -q servicios` | OK |
| Recorrido real sin navegador (`servicios/recorrido.py`) | OK: apertura, 4 turnos, despedida que anuncia la corrección, 3 temas, acierto, dos fallos con pista que pasan a repaso, acierto, informe publicado y audio temporal borrado. |
| Latencia real (`recorrido.py --latencia 4`) | p50 728 ms y p95 979 ms, n = 20 ([MVP-VOZ §3](../experiments/MVP-VOZ.md#3-latencia)) |
| Fidelidad del ASR y D-20 con caché KV en 8 bits | [MVP-VOZ §2](../experiments/MVP-VOZ.md#2-fidelidad-del-asr) |

Las pruebas añadidas cubren lo que pide el prompt del MVP:

- **Adaptadores con servicios simulados:** `tests/test_adapters.py`.
- **Cierre por tiempo:** `to_correction` y `test_clock_and_stale_commands`.
- **Selección de 3 temas y barrera de citas:**
  - `test_select_topics_*`;
  - `test_report_passes_the_publication_barrier_and_drops_invented_quotes`;
  - `test_only_exact_student_quotes_become_correction_topics`.
- **Repeticiones** (aciertos, contracciones que decide el modelo, fallos y los 2 intentos):
  - `test_repetition_is_normalized_before_asking_the_model`;
  - `test_contractions_are_left_to_the_model`;
  - `test_attempts_success_retry_and_move_on_after_two_failures`;
  - `test_correct_repetition_advances_and_contractions_reach_the_model`.
- **Fonética lenta sin retraso para el tutor:** `test_slow_phonetics_never_delays_the_tutor`.
- **Fallos de cada etapa con reintento manual:**
  - `test_voice_failure_manual_retry_keeps_deadline`;
  - `test_report_retry_and_retention`.
- **Cancelación durante la corrección:** `test_cancel_during_correction_prevents_late_publish`.
- **Presentación y reloj:** `test_tutor_introduces_itself_before_the_clock_starts`.
- **Retomar la palabra** antes de la transcripción (se transcribe todo junto) y mientras el tutor piensa (se descarta su respuesta): `test_student_resumes_before_transcription_and_both_parts_join` y `test_student_resumes_while_the_tutor_thinks`.
- **Micrófono** (pre-roll, ruidos cortos, tiempo para pensar y retomar la palabra con voz fuerte y sostenida): `web/tests/microphone.test.js`.

## Criterios

Solo se citan los criterios con evidencia en esta rama. Las pruebas son con simuladores, salvo donde se indica «real».

| Criterio | Evidencia | Estado |
| --- | --- | --- |
| S05-CA-02 | El turno del estudiante se asocia a su práctica y se transcribe (pruebas y recorrido real). Que no se procese fuera de `conversation` y `correction` solo se leyó en el código, sin prueba dedicada. | Parcial, sin navegador |
| S05-CA-06 | La fonética, que es el análisis lento del MVP, no retrasa al tutor. | Comprobado con simuladores |
| S05-CA-07 | Un fallo de ASR, tutor o TTS (y del servicio real, convertido en `PlatformError` reintentable) emite `practice.error` y solo el reintento manual continúa. | Comprobado con simuladores y servicios falsos |
| S05-CA-05 | El estudiante retoma la palabra con voz fuerte y sostenida (umbral más alto para no confundir el eco del tutor); el tutor se calla y su turno queda interrumpido. Probado con simuladores; la prueba en el navegador con micrófono está pendiente. Sin auriculares, el eco podría cortar al tutor. | Parcial |
| S09-CA-03 | Solo sobreviven las citas literales del estudiante. | Comprobado con simuladores |
| S09-CA-05 | Publicación única y limpieza de temporales (con simuladores y en el recorrido real); una cancelación durante la corrección impide publicar (solo con simuladores). | Comprobado |
| S09-CA-06 | Si el análisis falla, se ofrece reintento; si se agota, la práctica queda incompleta sin informe. | Comprobado con simuladores |

No se comprobaron:

- S05-CA-01 (preflight del micrófono);
- S05-CA-03 (calidad del tutor, medida antes en [CALIDAD-Y-LATENCIA-TUTOR.md](../experiments/CALIDAD-Y-LATENCIA-TUTOR.md));
- S05-CA-04;
- el resto de SPEC-09.

## Recorridos con micrófono

**Pendientes.** Los hace Nicolás en el navegador (`http://127.0.0.1:3000/practica`) con `servicios/servidores.sh` y la API en modo real. El guion de cada recorrido:

1. Elegir el nivel.
2. Conversar 5 minutos cometiendo errores a propósito.
3. Comprobar el cierre del tutor.
4. Repetir los 3 temas, acertando uno y fallando otro dos veces.
5. Llegar a la pantalla final.

| Recorrido | Fecha | Nivel y tema | Qué funcionó | Qué no |
| --- | --- | --- | --- | --- |
| 1 | — | — | — | — |
| 2 | — | — | — | — |

## Cambios en módulos de otras personas

Se proponen a **Sebastián** (plataforma) en el PR; ninguno se fusiona sin su revisión:

- **`habla/` y `contracts/`:**
  - estado `correction` y nuevas transiciones (conversation→correction→completed, error o incomplete);
  - DTO de corrección y fonética;
  - adaptadores reales inyectados en el orquestador;
  - síntesis frase a frase a 24 kHz;
  - plazo de 60 s en modo `real`;
  - nuevos escenarios de simulación;
  - **las anclas se quitan del recorrido**: endpoint `anchor-attempts`, `submit_anchor` y los escenarios de anclas.
- **`habla/ws.py`:** corrección de la intermitencia de `pytest` (ver [MVP-REVISION-RAMAS.md](MVP-REVISION-RAMAS.md)).
- **Restos que el MVP no usa y no se borraron:**
  - `habla/http_uploads.py`;
  - `decode_anchor` en `habla/audio.py`;
  - las transiciones y estados `anchors` y `processing`;
  - el [diagrama de componentes](../architecture/ARCHITECTURE.md#9-componentes-y-conectores-implementados), que ya no refleja el recorrido.

  Decidir con Sebastián si se eliminan.
- **`web/`:** micrófono real, panel fonético y pantallas de corrección y final.
- **AGENTS.md:**
  - se añadió la viñeta de verificación del MVP;
  - el merge con `ivan/s01-calibrador-local` tuvo un conflicto en la lista de verificación, que se resolvió conservando las viñetas de ambas ramas;
  - las referencias al ROADMAP y a C-09 siguen ahí aunque D-21 las sustituye: el cambio se propone en el PR.

A **Ivan** (fonética): `servicios/voz/servicio.py` importa `ctc_symbols` y `normalized_atoms` de `recognition`, `PHONE_IPA` y `edit_alignment` de `phonetics` y `DIPHTHONGS` de `xeus`, todos de `spikes/phonetic-evaluation/`, sin modificarlos. La consulta a eSpeak está copiada de `audit_g2p.py` y no importada.

## Riesgos abiertos

- **Fonética por palabra:** el panel compara, palabra por palabra, la IPA que oye XLSR con la que espera eSpeak. Ivan advirtió que la alineación no debe leerse como «pronunciaste X en esta palabra». La interfaz lo rotula como «lo que oye el reconocedor» y el informe no evalúa la pronunciación, pero la presentación por palabra se acerca a esa lectura. Se pide su revisión.
- **ASR con acento real:** sin medir con Cohere; con Whisper se perdían bastantes más errores (ver [MVP-VOZ §2](../experiments/MVP-VOZ.md#2-fidelidad-del-asr)).
- **Umbral de voz fijo** en el navegador (RMS 0,02); con micrófonos de poca ganancia puede no detectar el turno.
- **Una sesión a la vez:** la VRAM queda casi llena (15,5 y 15,8 GB de 16,3 GB).

## Revisión final de la rama

La hizo un agente revisor el 2026-12-08 siguiendo la pauta [revisión de ramas](../../skills/revision-de-ramas/SKILL.md), sobre el árbol sin commit. No encontró bloqueantes.

**Corregido antes del commit:**

- **Si el LLM no devolvía ninguna frase,** el micrófono se quedaba esperando. Ahora el tutor dice una frase de respaldo (`FALLBACK` en `habla/correction.py`). Prueba: `test_empty_tutor_reply_still_releases_the_microphone`.
- **Si el TTS fallaba a mitad de la presentación de la corrección,** el reintento no repetía la frase modelo. Ahora repite la presentación entera. Prueba: `test_correction_retry_repeats_the_whole_introduction`. Sin el arreglo, la prueba se queda esperando al tutor.
- **Al abortar se cancela el análisis D-20,** que si no seguía ocupando el único slot de llama-server.
- **Micrófono:** si el canal se cierra a mitad de turno, se apaga sin dejar una excepción suelta.
- **Servicio de voz:**
  - rechaza pedidos con `Origin` o con un `Host` que no sea local;
  - valida `rate` (8–48 kHz) y la longitud del texto del TTS.
- **Documentación:**
  - POL-13 y §5.3 de la política del tutor se alinean con D-21;
  - se corrigió qué importa el servicio de voz del código de Ivan;
  - se precisó el punto final de la latencia;
  - S09-CA-05 separa qué se comprobó con simuladores y qué en el recorrido real;
  - se quitó un import sin usar.

**Queda como propuesta para el PR:**

- la fase `correction` no tiene plazo: con el WebSocket abierto y el estudiante en silencio, la práctica ocupa el cupo indefinidamente;
- si el estudiante habla antes de que suene la apertura, ese turno se ignora sin aviso;
- los restos de anclas descritos arriba.

El `main` local está desactualizado; el PR debe compararse con `origin/main`.

## Fallo en la prueba con micrófono (2026-12-08)

En dos prácticas con micrófono, el TTS falló a mitad de la conversación (`TTS_UNAVAILABLE`, `torch.OutOfMemoryError` en Libra-TTS) y la práctica quedó incompleta al vencer la ventana de reintento.

**Causa:** el servicio de voz ejecutaba los modelos en el grupo genérico de hilos de asyncio. Cada hilo nuevo que tocaba la GPU creaba su propio contexto de cuBLAS con memoria reservada, así que la VRAM crecía durante la sesión hasta que Libra, que comparte GPU con llama-server, se quedaba sin margen. Una prueba de carga lo reprodujo: 10 de 40 pedidos fallaron con `CUBLAS_STATUS_ALLOC_FAILED`.

**Arreglo** en [`servicios/voz/servicio.py`](../../servicios/voz/servicio.py) y [`servicios/servidores.sh`](../../servicios/servidores.sh):

- un hilo fijo por modelo;
- `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`;
- si Libra se queda sin memoria, libera la caché y reintenta; si vuelve a fallar, sintetiza la frase en dos mitades.

**Comprobación:**

- dos rondas de la misma prueba de carga (40 pedidos cada una, 30 síntesis de frases largas junto con 10 generaciones de Gemma): 80/80 sin errores y sin crecimiento de VRAM entre rondas;
- el recorrido real funciona igual que antes.



Corrida del 2026-12-08, tras añadir la presentación, el tiempo para pensar y retomar la palabra:

- `uv run --locked pytest`: 51 passed en 3 corridas seguidas;
- `npm test`: 8/8;
- `npm run build`: OK;
- `compileall` de `servicios`: OK;
- `git diff --check` y los enlaces locales: sin errores;
- recorrido real con `servicios/recorrido.py` y los modelos:
  - igual que antes: 3 temas, acierto, dos fallos con pista que pasan a repaso, acierto, informe publicado y sin audio temporal;
  - la apertura empieza con la presentación fija (primer audio a 277 ms), sigue la pregunta de Gemma y el reloj arranca al terminar;
  - temas listos 14,5 s después del cierre;
  - respuesta del tutor entre 826 y 860 ms en 4 turnos;
- servicio de voz: un pedido con `Origin` ajeno devuelve 403 y `rate: 0` devuelve 422.

Los recorridos con micrófono siguen pendientes.
