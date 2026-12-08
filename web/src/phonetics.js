// Sensibilidad visual, sin estimar probabilidad de error o de acierto.
export function segmentTone(word, segment, margin) {
  if (!segment.differs || word.comparison_status !== "difference" || word.differences == null) return null;
  return word.differences <= margin ? "uncertain" : "difference";
}

export function segmentDescription(segment) {
  return segment.missing_reference
    ? `La referencia incluye /${segment.missing_reference}/; el reconocedor no lo identificó. No confirma una omisión.`
    : "Diferencia entre el reconocimiento y la referencia; puede deberse al reconocedor o a una variante.";
}
