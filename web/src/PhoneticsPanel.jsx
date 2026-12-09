import React from "react";
import { displayIPA, isFiller, segmentDescription, segmentTone } from "./phonetics.js";

export function PronunciationLine({ words, reference = true }) {
  return <p className="phonetic-phrase" aria-label={reference ? "Palabras y pronunciación de referencia" : "Palabras y pronunciación reconocida"}>
    {words.map((word, index) => <span className="phonetic-pair" key={index}>
      <span className="phonetic-word" lang="en">{word.word}</span>
      <span className="ipa phonetic-transcription" lang="und">
        {isFiller(word.word) || word.comparison_status === "excluded"
          ? <span className="ipa-unavailable" aria-label="Muletilla">—</span>
          : !reference ? displayIPA(word.heard) || <span className="ipa-unavailable">—</span>
          : word.expected ? <>
            {word.reference_segments?.length
              ? word.reference_segments.map((segment, j) => {
                const tone = segmentTone(word, segment);
                const content = segment.extra_heard ? <sup>+</sup> : displayIPA(segment.text);
                if (!content) return null;
                return tone ? <mark key={j} className={`ipa-${tone}`} title={segmentDescription(segment)}>
                  {content}<span className="sr-only"> ({segmentDescription(segment)})</span>
                </mark> : <React.Fragment key={j}>{content}</React.Fragment>;
              }) : displayIPA(word.expected)}
          </> : <span className="ipa-unavailable" title="Referencia no disponible">—</span>}
      </span>
    </span>)}
  </p>;
}

export function PronunciationComparison({ words }) {
  return <>
    <PronunciationLine words={words} />
    <details className="phonetic-heard">
      <summary>Ver mi pronunciación</summary>
      <PronunciationLine words={words} reference={false} />
    </details>
    <p className="phonetic-legend">
      <span className="legend-difference">Sonidos para practicar</span>
      <span className="legend-uncertain">Variación leve</span>
      {words.some((word) => word.reference_segments?.some((segment) => segment.extra_heard)) && <span>+ Sonido adicional</span>}
    </p>
  </>;
}

export default function PhoneticsPanel({ words }) {
  return (
    <section className="phonetics" aria-labelledby="phonetics-title">
      <h2 id="phonetics-title">Pronunciación de referencia</h2>
      {words?.length > 0 ? <>
        <PronunciationComparison words={words} />
      </> : <p className="muted ipa-empty">Aparecerán cuando termines de hablar.</p>}
    </section>
  );
}
