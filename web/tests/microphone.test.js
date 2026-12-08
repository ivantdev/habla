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
  feed(mic, 0, 35); // 700 ms de silencio cierran el turno
  assert.deepEqual(stream.sent.ended, [["turn-1", stream.sent.frames.length - 1]]);
  assert.equal(stream.sent.frames.length, 9 + 20 + 35); // el pre-roll de 10 frames incluye el primero con voz
  assert.deepEqual(states, ["listening", "speaking", "waiting"]);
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
