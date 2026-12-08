import assert from "node:assert/strict";
import test from "node:test";
import { segmentDescription, segmentTone } from "../src/phonetics.js";
import { conforms } from "../src/contract.js";

test("la tolerancia suaviza diferencias pequeñas sin declararlas correctas", () => {
  const word = { comparison_status: "difference", differences: 1 };
  assert.equal(segmentTone(word, { differs: true }, 0), "difference");
  assert.equal(segmentTone(word, { differs: true }, 1), "uncertain");
  assert.equal(segmentTone(word, { differs: false }, 1), null);
  assert.equal(segmentTone({ ...word, differences: 3 }, { differs: true }, 2), "difference");
});

test("variantes y comparaciones no disponibles no generan marcas de error", () => {
  for (const status of ["variant", "match", "unavailable", undefined]) {
    assert.equal(segmentTone({ comparison_status: status, differences: null }, { differs: true }, 0), null);
  }
  assert.match(segmentDescription({ missing_reference: "t" }), /No confirma una omisión/);
});

test("el contrato acepta mensajes anteriores y mensajes con segmentos y variantes", () => {
  const word = { word: "bought", heard: "bɔt", expected: "bɔːt", differences: 0 };
  assert.ok(conforms("PhoneticWord", word));
  const extra = { ...word, comparison_status: "variant", comparison_version: "ipa-variants-v1",
    reference_source: "cmudict-1.1.3", reference_variants: ["bɑːt", "bɔːt"],
    segments: [{ text: "b", differs: false, missing_reference: null }] };
  assert.ok(conforms("PhoneticWord", extra));
  assert.equal(conforms("PhoneticWord", { ...extra, comparison_status: "correct" }), false);
  assert.equal(conforms("PhoneticWord", { ...extra, segments: [{ text: "b", differs: "yes" }] }), false);
});
