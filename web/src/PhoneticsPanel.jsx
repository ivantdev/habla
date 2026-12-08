import React, { useState } from "react";
import { segmentDescription, segmentTone } from "./phonetics.js";

export default function PhoneticsPanel({ words }) {
  const [margin, setMargin] = useState(1);
  return (
    <section className="phonetics" aria-labelledby="phonetics-title">
      <h2 id="phonetics-title">Lo que oye el reconocedor</h2>
      <p className="muted">Tu último turno y su IPA. Los tramos señalados son diferencias para revisar, no errores confirmados.</p>
      {words?.length > 0 ? <>
        <p className="phonetic-sentence" lang="en">{words.map((word) => word.word).join(" ")}</p>
        <p className="ipa phonetic-transcription" lang="und" aria-label="IPA reconocida del último turno">
          <span aria-hidden="true">/</span>{words.map((word, index) => <React.Fragment key={index}>
            {index > 0 && " "}<span className="ipa-word">{word.segments?.length
              ? word.segments.map((segment, j) => {
                const tone = segmentTone(word, segment, margin);
                const content = segment.text || (segment.missing_reference ? "∅" : "");
                return tone ? <mark key={j} className={`ipa-${tone}`} title={segmentDescription(segment)}>
                  {content}<span className="sr-only"> ({segmentDescription(segment)})</span>
                </mark> : <React.Fragment key={j}>{content}</React.Fragment>;
              }) : word.heard || <span className="ipa-unavailable" title="Sin IPA reconocida para esta palabra">—</span>}</span>
          </React.Fragment>)}<span aria-hidden="true">/</span>
        </p>
        <label className="phonetic-sensitivity">Sensibilidad del resaltado
          <select value={margin} onChange={(event) => setMargin(Number(event.target.value))}>
            <option value={0}>Alta</option><option value={1}>Media</option><option value={2}>Baja</option>
          </select>
        </label>
        <p className="phonetic-legend"><span>Diferencia para revisar</span><span>Subrayado tenue: diferencia pequeña e incierta</span></p>
        <details className="phonetic-references">
          <summary>Referencias y variantes</summary>
          <p className="muted">Referencias automáticas y variantes de diccionario. Coincidir con ellas no confirma que la pronunciación sea correcta. ∅ indica un segmento no reconocido.</p>
          <dl>{words.map((word, index) => <React.Fragment key={index}>
            <dt lang="en">{word.word}</dt><dd className="ipa" lang="und">
              {(word.reference_variants?.length ? word.reference_variants : [word.expected]).filter(Boolean)
                .map((ipa) => `/${ipa}/`).join(" · ") || "Sin referencia disponible"}
              {word.comparison_status === "unavailable" && <span className="muted"> · comparación no disponible</span>}
            </dd>
          </React.Fragment>)}</dl>
        </details>
      </> : <p className="muted ipa-empty">Aparecerán cuando termines de hablar.</p>}
    </section>
  );
}
