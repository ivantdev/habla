# ¡Habla!

Proyecto de Sistemas Inteligentes para practicar conversación en inglés con un tutor de voz. Al terminar, el tutor repasa con el estudiante, por repetición, tres temas de gramática y vocabulario sacados de la conversación.

## Qué puedes probar

**MVP del producto ([D-21](docs/REQUIREMENTS.md#7-decisiones-y-parámetros-por-completar)).** Con los modelos locales (modo `real`), eliges tema, nivel y duración y conversas por voz con el tutor. Al cerrar cada turno, la pantalla muestra la pronunciación de referencia (IPA) debajo de cada palabra y resalta los sonidos para practicar según la comparación con el reconocedor fonético. «Ver mi pronunciación» permite consultar también la IPA reconocida. Es una ayuda para practicar, no una nota ni un diagnóstico validado. Al vencer el tiempo, el tutor se despide y pasa a la corrección. Repasa hasta tres temas («You said "he do homework". Repeat with me: he does homework.»), con dos intentos por tema y una pista si fallas. La práctica termina con un resumen, y el informe queda en el historial.

El panel presenta cada palabra con su IPA debajo, sin barras y con resaltado por segmento y una tolerancia interna fija. Las muletillas no se comparan. La comparación admite referencias contextuales y variantes de diccionario. «Terminar práctica» permite cerrar antes de tiempo y consultar el informe con lo trabajado, sin completar el repaso oral. El detalle de sesión incluye la conversación y la IPA guardada en cada turno. [Comportamiento de la comparación](docs/verification/IPA-CONTEXTO-MVP.md) · [Presentación e historial](docs/verification/CONVERSACION-IPA-MVP.md) · [Referencia resaltada](docs/verification/REFERENCIA-IPA-MVP.md).

Sin GPU, el modo `fixture` (por defecto) recorre el mismo flujo con audio y modelos simulados.

## Componentes y conectores

[![Diagrama de componentes y conectores de HABLA, desde el navegador hasta FastAPI y el almacenamiento local](docs/architecture/COMPONENTS.png)](docs/architecture/COMPONENTS.svg)

Haz clic en el diagrama para ampliarlo.

1. **Interfaz y proxy.** React muestra la práctica, el informe y el historial. Vite sirve la interfaz en el puerto `3000` y reenvía las solicitudes de `/api/v1` a FastAPI en el puerto `8000`.
2. **HTTP y WebSocket.** Por HTTP, la interfaz consulta datos JSON. El WebSocket lleva los eventos (transcripción, fonética de cada turno y estado de la corrección) y el audio PCM: el micrófono del estudiante a 16 kHz y la voz del tutor a 24 kHz.
3. **Orquestación e informe.** El orquestador controla el estado y el reloj de la práctica: conversación, cierre y corrección. Coordina los adaptadores de voz, tutor, fonética y gramática, que son simulados (`habla/simulators.py`) o reales (`habla/adapters/`). Pasa el informe por la barrera de citas y lo publica tras limpiar el audio temporal. El diagrama aún muestra el flujo anterior con frases ancla.
4. **Almacenamiento e historial.** SQLite guarda el estado de las sesiones, los informes y los metadatos de audio. El gestor de audio guarda las muestras disponibles en `data/audio/` por defecto. Si el equipo activa el corpus, el orquestador archiva una copia de la sesión antes de limpiar.

[Correspondencia con el código](docs/architecture/ARCHITECTURE.md#correspondencia-con-el-código) · [Fuente editable en Mermaid](docs/architecture/COMPONENTS.mmd)

## Arranque local

Requiere Python 3.12, uv, un navegador de escritorio y Node.js 22.12 o posterior de la serie 22, o Node.js 24 en adelante. [Instalar uv](https://docs.astral.sh/uv/)

### Instala las dependencias

Ejecuta estos comandos desde la raíz del repositorio clonado, donde están `package.json` y `pyproject.toml`.

```sh
uv sync --locked --python 3.12
npm ci
```

Si PowerShell bloquea `npm.ps1`, usa `npm.cmd` en los comandos de npm.

### Terminal 1 · API

Inicia el backend desde la raíz del repositorio y deja abierta la terminal.

```sh
uv run --locked python -m uvicorn habla.app:app --host 127.0.0.1 --port 8000 --ws-max-size 8192
```

### Terminal 2 · Web

Abre otra terminal en la misma carpeta e inicia el frontend.

```sh
npm run dev
```

Abre la práctica en el navegador. En el modo `fixture`, la banda superior indica el modo de prueba y los botones generan los turnos y las repeticiones. La sonda de la API comprueba también el proxy de Vite.

[Abrir la práctica](http://127.0.0.1:3000/practica) · [Ver mis sesiones](http://127.0.0.1:3000/sesiones) · [Comprobar la API](http://127.0.0.1:3000/api/v1/health)

### Con los modelos locales (modo `real`)

Requiere Linux, GPU NVIDIA y los modelos y entornos de `~/modelos-habla` (`HABLA_HOME`), fuera del repositorio. En este equipo (2× RTX 5060 Ti de 16 GB) todo cabe junto:

| Pieza | Modelo | Dónde corre |
| --- | --- | --- |
| Tutor, análisis D-20 y comprobación de repeticiones | Gemma 4 31B Q4_K_M + MTP en `llama-server` (:8081) | Repartido en las dos GPU |
| STT literal | Cohere Transcribe 2.0 nano (`VOZ_ASR=2b` para el modelo de 2B, donde quepa) | Servicio de voz (:8090), GPU 0 |
| TTS | Libra-TTS 0.1.1, voz `nina` | Servicio de voz, GPU 1 |
| Fonética en vivo | wav2vec2-xlsr-53-espeak-cv-ft y eSpeak NG (código de `spikes/phonetic-evaluation`) | Servicio de voz, GPU 0 |

1. Arranca llama-server y el servicio de voz; el script espera a que respondan y muestra la VRAM. `servicios/servidores.sh voz` reinicia solo el servicio de voz y `servicios/servidores.sh stop` los apaga.

   ```sh
   servicios/servidores.sh
   ```

2. Arranca la API en modo real (en lugar del paso de la terminal 1) y la web como arriba:

   ```sh
   HABLA_MODE=real uv run --locked python -m uvicorn habla.app:app --host 127.0.0.1 --port 8000 --ws-max-size 8192
   ```

3. Abre la práctica y permite el micrófono. Usa auriculares si puedes: el turno termina tras la pausa que elijas en «Tiempo para pensar» (1, 1,5 o 2,5 s) y, si vuelves a hablar fuerte mientras el tutor responde, el tutor se calla y continúas tu turno; sin auriculares, su voz podría cortarlo.

El servicio de voz (`servicios/voz/servicio.py`) corre en su propio entorno (`venv-voz`: torch 2.15 y la rama main de transformers) y la API lo llama por HTTP. Si no está instalado `espeak-ng`, usa la libespeak-ng que trae `piper-tts` para la IPA esperada. Para usar la de Ivan, instala el paquete del sistema (`sudo apt install espeak-ng`). Mediciones y versiones en [MVP-VOZ.md](docs/experiments/MVP-VOZ.md).

Para presentar desde otra red (por ejemplo, un auditorio) con este PC como backend, publica la web por un túnel HTTPS de Cloudflare y define `HABLA_PUBLIC_ORIGIN` con su URL. [Presentar con Cloudflare Tunnel](docs/verification/DEMO-TUNEL.md)

Para probar el recorrido sin navegador (turnos sintetizados con Libra, reloj adelantado) o medir la latencia, con los servidores en marcha: `PYTHONPATH=. ~/modelos-habla/venv-voz/bin/python servicios/recorrido.py` (`--latencia 4` para 20 turnos).

### Simula un fallo

Detén la API si está activa y arráncala con un escenario de demostración, por ejemplo `report_fail_once` (falla una vez el análisis de gramática y vocabulario). Escenarios disponibles: `asr_fail_once`, `tutor_fail_once`, `tts_fail_once`, `report_fail_once`, `report_unavailable` y `commit_fail_once`. [Escenarios de demostración](docs/architecture/ADR-003-fixture-operation.md)

```powershell
$env:HABLA_MODE = "demo"
$env:HABLA_DEMO_SCENARIO = "report_fail_once"
uv run --locked python -m uvicorn habla.app:app --host 127.0.0.1 --port 8000 --ws-max-size 8192
```

## Comprobaciones

```sh
uv run --locked pytest
npm test
npm run build
```

Los fixtures y el esquema compartido permiten probar productores y consumidores sin GPU. [Fixtures v1](contracts/fixtures/platform-v1.json) · [Esquema compartido](contracts/v1.json) · [Evidencia de verificación](docs/verification/PLATFORM-ITERATION-1.md)

## Documentación

- Alcance del MVP y criterios de aceptación. [Requisitos](docs/REQUIREMENTS.md)
- Hitos, reparto del trabajo y alcance de la demo del *Shark Tank*. [Plan por iteraciones](docs/ROADMAP.md)
- Módulos, contratos compartidos y etapas de integración. [Especificaciones](docs/specs/README.md)
- Stack y decisiones de arranque local. [ADR-001](docs/architecture/ADR-001-local-development.md)
- Qué se mide, cómo y con qué responsables. [Métricas de evaluación](docs/experiments/METRICS.md)
