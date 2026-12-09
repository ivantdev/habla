import assert from "node:assert/strict";
import test from "node:test";
import { displayIPA, isFiller, segmentDescription, segmentTone } from "../src/phonetics.js";
import { conforms } from "../src/contract.js";

test("la tolerancia suaviza diferencias pequeñas sin declararlas correctas", () => {
  const word = { comparison_status: "difference", differences: 1 };
  assert.equal(segmentTone(word, { differs: true }), "uncertain");
  assert.equal(segmentTone(word, { differs: false }), null);
  assert.equal(segmentTone({ ...word, differences: 2 }, { differs: true }), "difference");
});

test("variantes y comparaciones no disponibles no generan marcas de error", () => {
  for (const status of ["variant", "match", "unavailable", "excluded", undefined]) {
    assert.equal(segmentTone({ comparison_status: status, differences: null }, { differs: true }), null);
  }
  assert.equal(segmentDescription({ text: "t", differs: true }), "Practica este sonido.");
  assert.equal(segmentDescription({ text: "", differs: true, extra_heard: "k" }), "Se reconoció un sonido adicional.");
});

test("la presentación simplifica duración y r sin fusionar vocales inglesas", () => {
  assert.equal(displayIPA("hɑːɹd tʃuːz wɑːnt"), "hɑrd tʃuz wɑnt");
  assert.equal(displayIPA("iː ɪ uː ʊ æ ɑː ʌ ə θ ð"), "i ɪ u ʊ æ ɑ ʌ ə θ ð");
  assert.equal(displayIPA("pʰ t͡ʃ ɡ"), "p tʃ g");
});

test("las muletillas tampoco se resaltan en registros anteriores", () => {
  for (const word of ["Hmm,", "mmm", "MM…", "ah!", "uh,", "umm", "erm"]) {
    assert.ok(isFiller(word), word);
    assert.equal(segmentTone({ word, comparison_status: "difference", differences: 5 }, { differs: true }), null);
  }
  for (const word of ["a", "am", "arm", "humming", "human", "hum", "hard"]) assert.equal(isFiller(word), false, word);
});

test("el contrato acepta mensajes anteriores y mensajes con segmentos y variantes", () => {
  const word = { word: "bought", heard: "bɔt", expected: "bɔːt", differences: 0 };
  assert.ok(conforms("PhoneticWord", word));
  const extra = { ...word, comparison_status: "variant", comparison_version: "ipa-variants-v1",
    reference_source: "cmudict-1.1.3", reference_variants: ["bɑːt", "bɔːt"],
    segments: [{ text: "b", differs: false, missing_reference: null }],
    reference_segments: [{ text: "b", differs: false, extra_heard: null },
      { text: "", differs: true, extra_heard: "k" }] };
  assert.ok(conforms("PhoneticWord", extra));
  assert.equal(conforms("PhoneticWord", { ...extra, comparison_status: "correct" }), false);
  assert.equal(conforms("PhoneticWord", { ...extra, segments: [{ text: "b", differs: "yes" }] }), false);
  assert.equal(conforms("PhoneticWord", { ...extra, reference_segments: [{ text: "b", differs: "yes" }] }), false);
});
