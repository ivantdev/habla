// Sensibilidad visual, sin estimar probabilidad de error o de acierto.
const SMALL_DIFFERENCE_MARGIN = 1;

export function segmentTone(word, segment) {
  if (!segment.differs || word.comparison_status !== "difference" || word.differences == null) return null;
  return word.differences <= SMALL_DIFFERENCE_MARGIN ? "uncertain" : "difference";
}

export function segmentDescription(segment) {
  return segment.missing_reference
    ? `Segmento sin reconocer: /${segment.missing_reference}/.`
    : "Revisa este sonido.";
}
