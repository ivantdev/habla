import React from "react";
import { displayIPA, isFiller, segmentDescription, segmentTone } from "./phonetics.js";

export function PronunciationLine({ words }) {
  return <p className="phonetic-phrase" aria-label="Palabras y pronunciación">
    {words.map((word, index) => <span className="phonetic-pair" key={index}>
      <span className="phonetic-word" lang="en">{word.word}</span>
      <span className="ipa phonetic-transcription" lang="und">
        {isFiller(word.word) || word.comparison_status === "excluded"
          ? <span className="ipa-unavailable" aria-label="Muletilla">—</span>
          : word.heard || word.segments?.length ? <>
            {word.segments?.length
              ? word.segments.map((segment, j) => {
                const tone = segmentTone(word, segment);
                const content = displayIPA(segment.text) || (segment.missing_reference ? "–" : "");
                if (!content) return null;
                return tone ? <mark key={j} className={`ipa-${tone}`} title={segmentDescription(segment)}>
                  {content}<span className="sr-only"> ({segmentDescription(segment)})</span>
                </mark> : <React.Fragment key={j}>{content}</React.Fragment>;
              }) : displayIPA(word.heard)}
          </> : <span className="ipa-unavailable" title="Sin pronunciación reconocida">—</span>}
      </span>
    </span>)}
  </p>;
}

export default function PhoneticsPanel({ words }) {
  return (
    <section className="phonetics" aria-labelledby="phonetics-title">
      <h2 id="phonetics-title">Pronunciación</h2>
      {words?.length > 0 ? <>
        <PronunciationLine words={words} />
        <p className="phonetic-legend"><span>Sonidos para practicar</span><span>Variación leve</span></p>
      </> : <p className="muted ipa-empty">Aparecerán cuando termines de hablar.</p>}
    </section>
  );
}
