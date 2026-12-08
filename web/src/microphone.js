// Micrófono del MVP (D-21): captura a 16 kHz con el worklet del spike de audio y detecta el fin de turno por
// energía, como spikes/flujo-agente/server.py, pero en el navegador. Es semidúplex: no escucha mientras suena
// el tutor ni mientras espera su respuesta, para no transcribir la voz del tutor como si fuera del estudiante.
// Excepción: con `bargeIn` (conversación), una voz fuerte y sostenida retoma la palabra y el tutor se calla.

const FRAME_MS = 20;
const THRESHOLD = 0.02; // RMS (0-1) para considerar voz
const MIN_SPEECH_MS = 300; // los turnos más cortos se descartan sin enviarse
export const THINK_OPTIONS = [1000, 1500, 2500]; // silencio que cierra el turno: «tiempo para pensar»
const PAUSE_MS = 300; // silencio a partir del cual se muestra «Sigo escuchando…»
const BARGE_THRESHOLD = 0.05; // más alto que THRESHOLD para que el eco del tutor no retome la palabra
const BARGE_MIN_MS = 400;
const PREROLL_FRAMES = 10; // 200 ms antes de detectar voz, para no comerse el inicio de la palabra

export class Microphone {
  constructor(audio, stream, onState, thinkMs = 1500) {
    this.audio = audio;
    this.stream = stream;
    this.onState = onState;
    this.thinkMs = thinkMs;
    this.enabled = false; // la fase permite hablar (conversación antes del cierre o un tema activo)
    this.bargeIn = false; // se puede retomar la palabra mientras el tutor prepara o dice su respuesta
    this.waiting = false; // envió un turno y espera la respuesta del tutor
    this.reset();
  }

  async start() {
    this.media = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    await this.audio.audioWorklet.addModule("/capture-worklet.js");
    this.source = this.audio.createMediaStreamSource(this.media);
    this.node = new AudioWorkletNode(this.audio, "capture-16k");
    this.node.port.onmessage = ({ data }) => {
      try {
        this.frame(data.pcm, data.rms);
      } catch {
        // El canal se cerró a mitad de turno: se apaga el micrófono sin dejar una excepción suelta.
        this.reset();
        this.enabled = false;
        this.report();
      }
    };
    this.source.connect(this.node);
  }

  stop() {
    this.node?.port.close();
    this.source?.disconnect();
    this.media?.getTracks().forEach((track) => track.stop());
    this.enabled = false;
  }

  reset() {
    this.preroll = [];
    this.pending = null; // frames de un turno que aún no llega al mínimo de voz
    this.turnId = null;
    this.seq = 0;
    this.voicedMs = 0;
    this.silenceMs = 0;
    this.barged = false; // el turno actual empezó retomando la palabra
    this.bargeMs = 0;
  }

  // La respuesta llegó (o el turno se descartó): vuelve a escuchar cuando termine de sonar el tutor.
  release() {
    this.waiting = false;
    this.report();
  }

  // Se acabó el tiempo: el turno en curso puede terminar con su pausa normal, pero no se abre otro.
  finishTurn() {
    this.bargeIn = false;
    if (this.pending || this.turnId) this.lastTurn = true;
    else this.setEnabled(false);
  }

  setEnabled(enabled) {
    this.lastTurn = false;
    if (this.enabled === enabled) return;
    this.enabled = enabled;
    if (!enabled) this.abort();
    this.report();
  }

  state() {
    if (!this.enabled) return "off";
    if (this.barged) return this.silenceMs >= PAUSE_MS ? "pausing" : "speaking";
    if (this.waiting) return "waiting";
    if (this.stream.tutorPlaying()) return "tutor";
    if (this.turnId && this.silenceMs >= PAUSE_MS) return "pausing";
    return this.pending || this.turnId ? "speaking" : "listening";
  }

  report() {
    const state = this.state();
    if (state !== this.last) {
      this.last = state;
      this.onState(state);
    }
  }

  abort() {
    if (this.turnId) this.stream.endTurn(this.turnId, this.seq - 1);
    this.reset();
  }

  // Mientras el tutor prepara o dice su respuesta: solo una voz fuerte y sostenida retoma la palabra.
  listenForBargeIn(pcm, rms) {
    this.preroll.push(pcm);
    if (this.preroll.length > PREROLL_FRAMES) this.preroll.shift();
    this.bargeMs = rms >= BARGE_THRESHOLD ? this.bargeMs + FRAME_MS : 0;
    if (this.bargeMs < BARGE_MIN_MS) return false;
    const frames = this.preroll;
    const voiced = this.bargeMs;
    this.reset();
    this.waiting = false;
    this.barged = true;
    this.voicedMs = voiced;
    this.turnId = this.stream.beginTurn(); // avisa al servidor y corta el audio del tutor
    for (const item of frames) this.stream.sendFrame(this.turnId, this.seq++, item);
    return true;
  }

  frame(pcm, rms) {
    if (!this.enabled || (!this.barged && (this.waiting || this.stream.tutorPlaying()))) {
      if (this.pending || this.turnId) this.abort();
      if (this.enabled && this.bargeIn && this.listenForBargeIn(pcm, rms)) {
        this.report();
        return;
      }
      if (!this.bargeIn || !this.enabled) this.preroll = [];
      this.report();
      return;
    }
    this.bargeMs = 0;
    const voiced = rms >= THRESHOLD;
    if (!this.pending && !this.turnId) {
      this.preroll.push(pcm);
      if (this.preroll.length > PREROLL_FRAMES) this.preroll.shift();
      if (voiced) {
        this.pending = this.preroll;
        this.preroll = [];
        this.voicedMs = FRAME_MS;
      }
      this.report();
      return;
    }
    if (voiced) {
      this.voicedMs += FRAME_MS;
      this.silenceMs = 0;
    } else {
      this.silenceMs += FRAME_MS;
    }
    if (this.turnId) {
      this.stream.sendFrame(this.turnId, this.seq++, pcm);
    } else {
      this.pending.push(pcm);
      if (this.voicedMs >= MIN_SPEECH_MS) {
        this.turnId = this.stream.beginTurn();
        for (const item of this.pending) this.stream.sendFrame(this.turnId, this.seq++, item);
        this.pending = null;
      }
    }
    if (this.silenceMs >= this.thinkMs) {
      if (this.turnId) {
        this.stream.endTurn(this.turnId, this.seq - 1);
        this.waiting = true;
      }
      this.reset();
      if (this.lastTurn) this.setEnabled(false);
    }
    this.report();
  }
}
