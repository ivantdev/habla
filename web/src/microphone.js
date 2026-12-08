// Micrófono del MVP (D-21): captura a 16 kHz con el worklet del spike de audio y detecta el fin de turno por
// energía, como spikes/flujo-agente/server.py, pero en el navegador. Es semidúplex: no escucha mientras suena
// el tutor ni mientras espera su respuesta, para no transcribir la voz del tutor como si fuera del estudiante.

const FRAME_MS = 20;
const THRESHOLD = 0.02; // RMS (0-1) para considerar voz
const MIN_SPEECH_MS = 300; // los turnos más cortos se descartan sin enviarse
const HANGOVER_MS = 700; // silencio que cierra el turno
const PREROLL_FRAMES = 10; // 200 ms antes de detectar voz, para no comerse el inicio de la palabra

export class Microphone {
  constructor(audio, stream, onState) {
    this.audio = audio;
    this.stream = stream;
    this.onState = onState;
    this.enabled = false; // la fase permite hablar (conversación antes del cierre o un tema activo)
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
  }

  // La respuesta llegó (o el turno se descartó): vuelve a escuchar cuando termine de sonar el tutor.
  release() {
    this.waiting = false;
    this.report();
  }

  setEnabled(enabled) {
    if (this.enabled === enabled) return;
    this.enabled = enabled;
    if (!enabled) this.abort();
    this.report();
  }

  state() {
    if (!this.enabled) return "off";
    if (this.waiting) return "waiting";
    if (this.stream.tutorPlaying()) return "tutor";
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

  frame(pcm, rms) {
    if (!this.enabled || this.waiting || this.stream.tutorPlaying()) {
      if (this.pending || this.turnId) this.abort();
      this.preroll = [];
      this.report();
      return;
    }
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
    if (this.silenceMs >= HANGOVER_MS) {
      if (this.turnId) {
        this.stream.endTurn(this.turnId, this.seq - 1);
        this.waiting = true;
      }
      this.reset();
    }
    this.report();
  }
}
