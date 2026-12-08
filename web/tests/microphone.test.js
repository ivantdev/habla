import assert from "node:assert/strict";
import test from "node:test";
import { Microphone } from "../src/microphone.js";
import { conforms } from "../src/contract.js";

function fakeStream() {
  const sent = { begun: 0, frames: [], ended: [], playing: false };
  return {
    sent,
    beginTurn() { sent.begun += 1; return "turn-" + sent.begun; },
    sendFrame(turnId, seq) { sent.frames.push([turnId, seq]); },
    endTurn(turnId, lastSeq) { sent.ended.push([turnId, lastSeq]); },
    tutorPlaying() { return sent.playing; },
  };
}

function feed(mic, rms, count) {
  for (let i = 0; i < count; i++) mic.frame(new ArrayBuffer(640), rms);
}

test("el micrófono envía el turno con pre-roll y lo cierra tras la pausa", () => {
  const stream = fakeStream();
  const states = [];
  const mic = new Microphone(null, stream, (state) => states.push(state));
  mic.setEnabled(true);
  feed(mic, 0, 12); // silencio: solo llena el pre-roll (10 frames)
  feed(mic, 0.1, 20); // 400 ms de voz: a los 300 ms empieza el turno
  assert.equal(stream.sent.begun, 1);
  assert.equal(stream.sent.frames[0][1], 0);
  feed(mic, 0, 74); // 1,48 s de silencio: con el tiempo para pensar por defecto (1,5 s) sigue escuchando
  assert.deepEqual(stream.sent.ended, []);
  feed(mic, 0, 1); // 1,5 s cierran el turno
  assert.deepEqual(stream.sent.ended, [["turn-1", stream.sent.frames.length - 1]]);
  assert.equal(stream.sent.frames.length, 9 + 20 + 75); // el pre-roll de 10 frames incluye el primero con voz
  assert.deepEqual(states, ["listening", "speaking", "pausing", "waiting"]);
  feed(mic, 0.1, 30); // esperando al tutor: no escucha
  assert.equal(stream.sent.begun, 1);
  mic.release();
  assert.equal(states.at(-1), "listening");
});

test("el micrófono descarta ruidos cortos y no escucha mientras suena el tutor", () => {
  const stream = fakeStream();
  const mic = new Microphone(null, stream, () => {});
  mic.setEnabled(true);
  feed(mic, 0.1, 5); // 100 ms de voz
  feed(mic, 0, 40);
  assert.equal(stream.sent.begun, 0);
  stream.sent.playing = true;
  feed(mic, 0.1, 40);
  assert.equal(stream.sent.begun, 0);
  stream.sent.playing = false;
  mic.setEnabled(false);
  feed(mic, 0.1, 40);
  assert.equal(stream.sent.begun, 0);
});

test("el tiempo para pensar elegido decide cuándo se cierra el turno", () => {
  for (const thinkMs of [1000, 2500]) {
    const stream = fakeStream();
    const mic = new Microphone(null, stream, () => {}, thinkMs);
    mic.setEnabled(true);
    feed(mic, 0.1, 20);
    feed(mic, 0, thinkMs / 20 - 1);
    assert.equal(stream.sent.ended.length, 0);
    feed(mic, 0, 1);
    assert.equal(stream.sent.ended.length, 1);
  }
});

test("con bargeIn, una voz fuerte y sostenida retoma la palabra mientras habla el tutor", () => {
  const stream = fakeStream();
  const states = [];
  const mic = new Microphone(null, stream, (state) => states.push(state), 1000);
  mic.setEnabled(true);
  stream.sent.playing = true;
  feed(mic, 0.1, 40); // voz fuerte sin bargeIn: no interrumpe
  assert.equal(stream.sent.begun, 0);
  mic.bargeIn = true;
  feed(mic, 0.03, 40); // voz débil (eco del tutor): no interrumpe
  feed(mic, 0.1, 10); // 200 ms: ruido corto
  feed(mic, 0.03, 5);
  assert.equal(stream.sent.begun, 0);
  feed(mic, 0.1, 20); // 400 ms de voz fuerte seguida: retoma la palabra
  assert.equal(stream.sent.begun, 1);
  assert.equal(stream.sent.frames.length, 10); // el pre-roll acompaña al inicio
  feed(mic, 0.1, 10); // el tutor sigue «sonando» en el simulacro, pero el turno continúa
  feed(mic, 0, 50);
  assert.deepEqual(stream.sent.ended, [["turn-1", 69]]);
  assert.equal(states.at(-1), "waiting");
});

test("al acabarse el tiempo, el turno en curso termina con su pausa y no se abre otro", () => {
  const stream = fakeStream();
  const states = [];
  const mic = new Microphone(null, stream, (state) => states.push(state), 1000);
  mic.setEnabled(true);
  feed(mic, 0.1, 20); // está hablando
  mic.finishTurn();
  feed(mic, 0.1, 10); // sigue hablando: no se corta
  assert.equal(stream.sent.ended.length, 0);
  feed(mic, 0, 50); // su pausa normal cierra el turno
  assert.equal(stream.sent.ended.length, 1);
  assert.equal(states.at(-1), "off");
  feed(mic, 0.1, 40);
  assert.equal(stream.sent.begun, 1);
  const idle = new Microphone(null, fakeStream(), () => {});
  idle.setEnabled(true);
  idle.finishTurn(); // en silencio: se apaga enseguida
  assert.equal(idle.state(), "off");
});

test("el contrato acepta el estado de la corrección y la fonética por palabra", () => {
  const topic = {
    id: "t1", category: "grammar", turn_id: "turn", student_quote: "he do", correction_en: "he does",
    explanation_es: "Tercera persona.", status: "review", attempts: 2, last_attempt: "he do", hint_en: "Add -s.",
    phonetics: { word: "he does", heard: "hiːduː", expected: "hiː dʌz", differences: 2 },
  };
  assert.ok(conforms("CorrectionState", { ready: true, active: null, topics: [topic] }));
  assert.equal(conforms("CorrectionState", { ready: true, active: 0, topics: [topic, topic, topic, topic] }), false);
  assert.equal(conforms("CorrectionTopic", { ...topic, attempts: 3 }), false);
  assert.ok(conforms("PhoneticWord", { word: "he", start: 0, end: 0.2, heard: "hiː", expected: null, differences: null }));
});
