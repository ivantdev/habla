// Sensibilidad visual, sin estimar probabilidad de error o de acierto.
const SMALL_DIFFERENCE_MARGIN = 1;

export function isFiller(word) {
  return /^(?:h?m{2,}|h+m+|u+h+|u+m+|a+h+|e+r+m*|e+h+)$/i.test(word.replace(/^[\s.,!?;:"'…—–()[\]]+|[\s.,!?;:"'…—–()[\]]+$/g, ""));
}

// Presentación amplia americana. No modifica el APR guardado ni sus contrastes vocálicos.
export function displayIPA(ipa) {
  return (ipa ?? "").replace(/[ːˑʰ͜͡]/gu, "").replaceAll("ɹ", "r").replaceAll("ɡ", "g");
}

export function segmentTone(word, segment) {
  if (isFiller(word.word ?? "")) return null;
  if (!segment.differs || word.comparison_status !== "difference" || word.differences == null) return null;
  return word.differences <= SMALL_DIFFERENCE_MARGIN ? "uncertain" : "difference";
}

export function segmentDescription(segment) {
  return segment.missing_reference
    ? `Sonido sin reconocer: ${displayIPA(segment.missing_reference)}.`
    : "Revisa este sonido.";
}
