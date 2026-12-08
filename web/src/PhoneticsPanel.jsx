import React from "react";
import { segmentDescription, segmentTone } from "./phonetics.js";

export default function PhoneticsPanel({ words }) {
  return (
    <section className="phonetics" aria-labelledby="phonetics-title">
      <h2 id="phonetics-title">Pronunciación</h2>
      {words?.length > 0 ? <>
        <p className="phonetic-sentence" lang="en">{words.map((word) => word.word).join(" ")}</p>
        <p className="ipa phonetic-transcription" lang="und" aria-label="IPA reconocida del último turno">
          <span aria-hidden="true">/</span>{words.map((word, index) => <React.Fragment key={index}>
            {index > 0 && " "}<span className="ipa-word">{word.segments?.length
              ? word.segments.map((segment, j) => {
                const tone = segmentTone(word, segment);
                const content = segment.text || (segment.missing_reference ? "∅" : "");
                return tone ? <mark key={j} className={`ipa-${tone}`} title={segmentDescription(segment)}>
                  {content}<span className="sr-only"> ({segmentDescription(segment)})</span>
                </mark> : <React.Fragment key={j}>{content}</React.Fragment>;
              }) : word.heard || <span className="ipa-unavailable" title="Sin IPA reconocida para esta palabra">—</span>}</span>
          </React.Fragment>)}<span aria-hidden="true">/</span>
        </p>
        <p className="phonetic-legend"><span>Sonidos para practicar</span><span>Variación leve</span></p>
      </> : <p className="muted ipa-empty">Aparecerán cuando termines de hablar.</p>}
    </section>
  );
}
