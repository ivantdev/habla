import React, { useEffect, useRef, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { ArrowRight, AudioLines, ChevronDown, MessageCircle, Mic, RotateCcw } from "lucide-react";
import { api, practicePath, reasonLabel } from "./api.js";
import { conforms } from "./contract.js";
import { FixtureStream } from "./fixture-stream.js";
import { Microphone } from "./microphone.js";
import { AppLayout, TopicIcon, topicDetails } from "./ui.jsx";

const micLabels = {
  off: "Un momento…",
  tutor: "El tutor está hablando",
  listening: "Tu turno: habla cuando quieras",
  speaking: "Te escucho…",
  waiting: "El tutor está pensando…",
};
const topicStatus = { pending: "Pendiente", active: "Ahora", achieved: "Logrado", review: "Para repasar" };
const categoryName = { grammar: "Gramática", vocabulary: "Vocabulario" };

function RemainingTime({ endsAt, onEnd }) {
  const [seconds, setSeconds] = useState(0);
  const ended = useRef(onEnd);
  ended.current = onEnd;
  useEffect(() => {
    const update = () => {
      const left = Math.max(0, Math.ceil((Date.parse(endsAt) - Date.now()) / 1000));
      setSeconds(left);
      if (left === 0) ended.current?.();
    };
    update();
    const timer = setInterval(update, 250);
    return () => clearInterval(timer);
  }, [endsAt]);
  const minutes = String(Math.floor(seconds / 60)).padStart(2, "0");
  return <time className="timer" aria-label="Tiempo restante">{minutes}:{String(seconds % 60).padStart(2, "0")}</time>;
}

function Ipa({ value }) {
  return value ? <span className="ipa" lang="und">/{value}/</span> : <span className="muted">—</span>;
}

// Lo que oye el reconocedor fonético (D-21). No es una nota ni un diagnóstico validado.
function PhoneticsPanel({ live, words }) {
  return (
    <section className="phonetics" aria-labelledby="phonetics-title">
      <h2 id="phonetics-title">Lo que oye el reconocedor</h2>
      <p className="muted">Fonemas (IPA) detectados mientras hablas. Es una ayuda para practicar, no una nota ni un diagnóstico.</p>
      <p className="ipa-band" aria-live="off"><Ipa value={live} /></p>
      {words?.length > 0 && (
        <ul className="ipa-words" aria-label="Fonemas por palabra del último turno">
          {words.map((word, index) => (
            <li key={index} className={word.differences ? "differs" : undefined}>
              <strong lang="en">{word.word}</strong>
              <span>Oído <Ipa value={word.heard} /></span>
              {word.expected && <span>Esperado <Ipa value={word.expected} /></span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function TopicCard({ topic, index }) {
  return (
    <li className={"topic-card " + topic.status} aria-current={topic.status === "active" ? "step" : undefined}>
      <div className="topic-card-head">
        <span>Tema {index + 1} · {categoryName[topic.category]}</span>
        <span className={"status-badge " + (topic.status === "achieved" ? "complete" : "pending")}>{topicStatus[topic.status]}</span>
      </div>
      <div className="report-quote"><strong>Dijiste</strong><blockquote lang="en">“{topic.student_quote}”</blockquote></div>
      <div className="report-quote correct"><strong>Repite</strong><blockquote lang="en">“{topic.correction_en}”</blockquote></div>
      <p>{topic.explanation_es}</p>
      {topic.last_attempt && (
        <p className="attempt">Tu intento ({topic.attempts} de 2): <span lang="en">“{topic.last_attempt}”</span></p>
      )}
      {topic.hint_en && topic.status !== "achieved" && <p className="hint" lang="en">{topic.hint_en}</p>}
      {topic.phonetics && (
        <p className="ipa-line">Oído <Ipa value={topic.phonetics.heard} />
          {topic.phonetics.expected && <> · esperado <Ipa value={topic.phonetics.expected} /></>}</p>
      )}
    </li>
  );
}

export default function Practice({ catalog, scenario, mode, simulation }) {
  const real = mode === "real";
  const [selection, setSelection] = useState({ level: "A2", topic_id: "restaurant", duration_seconds: 300 });
  const [view, setView] = useState(null);
  const [turns, setTurns] = useState([]);
  const [incident, setIncident] = useState(null);
  const [speaking, setSpeaking] = useState(false);
  const [timeUp, setTimeUp] = useState(false);
  const [micState, setMicState] = useState("off");
  const [live, setLive] = useState(null);
  const [phonetics, setPhonetics] = useState(null);
  const [correction, setCorrection] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const cancelDialog = useRef(null);
  const connection = useRef({ mounted: false, view: null, stream: null, audio: null, mic: null });

  useEffect(() => {
    const current = connection.current;
    current.mounted = true;
    return () => {
      current.mounted = false;
      current.mic?.stop();
      current.stream?.close();
      current.audio?.close().catch(() => {});
    };
  }, []);

  function apply(next) {
    const current = connection.current;
    if (!current.mounted || current.view?.id !== next.id || current.view.state_version > next.state_version) return;
    current.view = next;
    setView(next);
  }

  async function refresh(id) {
    if (connection.current.view?.id === id) apply(await api(practicePath(id), "Practice"));
  }

  function streamEvent(id, event) {
    if (connection.current.view?.id !== id || !connection.current.mounted) return;
    const { type, payload } = event;
    if (type === "practice.state_changed") {
      if (payload.status !== "conversation") setSpeaking(false);
      if (payload.status !== "recoverable_error") setIncident(null);
      refresh(id).catch((error) => setError(error.message));
    } else if (type === "transcript.updated" && conforms("Turn", payload)) {
      setTurns((prior) => {
        const updated = prior.filter((turn) => turn.id !== payload.id);
        return [...updated, payload].sort((left, right) => left.sequence - right.sequence);
      });
    } else if (type === "practice.error") {
      setIncident(payload.retryable ? payload : null);
      connection.current.mic?.release();
    } else if (type === "tutor.audio_started") {
      setSpeaking(true);
      connection.current.mic?.release();
    } else if (type === "tutor.audio_ended" || type === "tutor.interrupted") {
      setSpeaking(false);
    } else if (type === "student.turn_discarded") {
      connection.current.mic?.release();
    } else if (type === "phonetics.partial") {
      setLive(payload.ipa);
    } else if (type === "phonetics.turn" && payload.words?.every((word) => conforms("PhoneticWord", word))) {
      setPhonetics(payload.words);
    } else if (type === "correction.updated" && conforms("CorrectionState", payload)) {
      setCorrection(payload);
    }
  }

  async function action(work) {
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (error) {
      if (connection.current.mounted) setError(error.message);
    } finally {
      if (connection.current.mounted) setBusy(false);
    }
  }

  function begin(event) {
    event.preventDefault();
    action(async () => {
      const current = connection.current;
      if (!current.audio && typeof AudioContext === "function") current.audio = new AudioContext();
      current.audio?.resume().catch(() => {});
      const created = await api("/practices", "Practice", {
        method: "POST", body: { ...selection, catalog_version: catalog.version },
      });
      if (!current.mounted) {
        await api(`${practicePath(created.id)}/cancel`, "Operation", {
          method: "POST", body: { state_version: created.state_version },
        });
        return;
      }
      current.view = created;
      setTurns([]);
      setIncident(null);
      setSpeaking(false);
      setTimeUp(false);
      setLive(null);
      setPhonetics(null);
      setCorrection(null);
      apply(created);
      try {
        const stream = new FixtureStream(
          created.id, current.audio, (event) => streamEvent(created.id, event),
          () => {
            if (current.mounted && current.view?.id === created.id) {
              refresh(created.id).catch((error) => setError(error.message));
            }
          },
        );
        current.stream = stream;
        await stream.ready;
        if (real) {
          const mic = new Microphone(current.audio, stream, (state) => current.mounted && setMicState(state));
          try {
            await mic.start();
          } catch {
            mic.stop();
            throw new Error("No se pudo usar el micrófono. Revisa el permiso del navegador e inténtalo de nuevo.");
          }
          current.mic = mic;
        }
        if (current.mounted) {
          apply(await api(`${practicePath(created.id)}/start`, "Practice", {
            method: "POST", body: { state_version: created.state_version },
          }));
        }
      } catch (error) {
        current.mic?.stop();
        current.mic = null;
        current.stream?.close();
        await api(`${practicePath(created.id)}/cancel`, "Operation", {
          method: "POST", body: { state_version: current.view.state_version },
        }).catch(() => {});
        await refresh(created.id).catch(() => {});
        throw error;
      }
    });
  }

  function command(name, fields = {}) {
    action(async () => {
      const current = connection.current.view;
      await api(`${practicePath(current.id)}/${name}`, "Operation", {
        method: "POST", body: { state_version: current.state_version, ...fields },
      });
      await refresh(current.id);
    });
  }

  const phase = view?.status;
  const active = Boolean(view && phase !== "completed" && phase !== "incomplete");
  const selectedTopic = catalog.topics.find((topic) => topic.id === selection.topic_id);
  const activeTopic = catalog.topics.find((topic) => topic.id === view?.topic_id);
  const lastTurn = turns.at(-1);
  const canSpeak = (phase === "conversation" && !timeUp) || (phase === "correction" && correction?.active != null);

  useEffect(() => {
    connection.current.mic?.setEnabled(canSpeak);
  }, [canSpeak]);

  useEffect(() => {
    if (phase === "completed" || phase === "incomplete") {
      connection.current.mic?.stop();
      connection.current.mic = null;
    }
  }, [phase]);

  function reset() {
    const current = connection.current;
    current.mic?.stop();
    current.mic = null;
    current.stream?.close();
    current.stream = null;
    current.view = null;
    setView(null);
    setError("");
  }

  if (phase === "completed" && !correction) return <Navigate to={"/sesiones/" + view.id} replace />;
  const voiceLabel = real ? micLabels[micState] : speaking ? "El tutor está hablando" : "Tu turno";

  const sessionContext = active && (
    <>
      <span className="session-topic">{activeTopic?.label_es ?? view.topic_id} · {view.level}</span>
      {phase === "conversation" && <RemainingTime endsAt={view.conversation_ends_at} onEnd={() => setTimeUp(true)} />}
      {phase === "correction" && <span className="session-topic">Corrección</span>}
    </>
  );

  return (
    <AppLayout
      scenario={scenario}
      simulation={simulation}
      className={!view ? "practice-content" : phase === "conversation" ? "conversation-content" : "focused-content"}
      sessionContext={sessionContext}
      sessionControls={active && (
        <button className="text-button" disabled={busy} onClick={() => cancelDialog.current.showModal()}>
          Cancelar práctica
        </button>
      )}
    >
      {error && <p className="notice error" role="alert">{error}</p>}

      {!view && (
        <form className="practice-setup" onSubmit={begin}>
          <header className="setup-heading">
            <h1>¿De qué hablamos hoy?</h1>
            <p>Elige un escenario real para conversar en inglés con tu tutor de voz.</p>
          </header>

          <fieldset className="topic-grid" disabled={busy}>
            <legend className="sr-only">Tema de conversación</legend>
            {catalog.topics.map((topic) => (
              <label key={topic.id} className="topic-option">
                <input type="radio" name="topic" value={topic.id} checked={selection.topic_id === topic.id}
                  onChange={() => setSelection({ ...selection, topic_id: topic.id })} />
                <span><TopicIcon topicId={topic.id} /><strong>{topic.label_es}</strong></span>
              </label>
            ))}
          </fieldset>
          {selectedTopic && (
            <div className="selected-topic">
              <strong>Escenario · {selectedTopic.label_es}</strong>
              <p>{topicDetails[selectedTopic.id]?.description}</p>
            </div>
          )}

          <div className="setup-controls">
            <div className="setup-options">
              <fieldset disabled={busy}>
                <legend>Nivel</legend>
                <div className="segmented">
                  {catalog.levels.map((level) => (
                    <label key={level}>
                      <input type="radio" name="level" value={level} checked={selection.level === level}
                        onChange={() => setSelection({ ...selection, level })} />
                      <span>{level}</span>
                    </label>
                  ))}
                </div>
              </fieldset>
              <fieldset disabled={busy}>
                <legend>Duración de conversación</legend>
                <div className="segmented">
                  {[300, 600].map((duration) => (
                    <label key={duration}>
                      <input type="radio" name="duration" value={duration} checked={selection.duration_seconds === duration}
                        onChange={() => setSelection({ ...selection, duration_seconds: duration })} />
                      <span>{duration / 60} min</span>
                    </label>
                  ))}
                </div>
              </fieldset>
            </div>
            <div className="setup-action">
              <div>
                <span className="audio-mode">{real
                  ? <><Mic size={15} aria-hidden="true" />Micrófono</>
                  : <><AudioLines size={15} aria-hidden="true" />Audio simulado</>}</span>
                <button disabled={busy}>
                  {busy ? "Preparando…" : "Comenzar práctica"}
                  {busy ? <span className="spinner" aria-hidden="true" /> : <ArrowRight size={17} aria-hidden="true" />}
                </button>
              </div>
              <p>La duración solo cubre la conversación. Después repasarás con el tutor tres temas de gramática y vocabulario.</p>
            </div>
          </div>
        </form>
      )}

      {phase === "ready" && (
        <section className="support-state" role="status">
          <span className="spinner" aria-hidden="true" />
          <h1>Abriendo el canal de práctica…</h1>
        </section>
      )}

      {phase === "conversation" && (
        <>
          <section className="voice-stage" aria-labelledby="voice-state">
            <div className={"voice-wave" + (speaking || micState === "speaking" ? " speaking" : "")} aria-hidden="true">
              {[10, 16, 28, 43, 24, 53, 32, 60, 39, 49, 23, 33, 19, 26, 12].map((height, index) => (
                <i key={index} style={{ height, animationDelay: (index * 0.08) + "s" }} />
              ))}
            </div>
            <h1 id="voice-state" aria-live="polite">{timeUp ? "Se acabó el tiempo" : voiceLabel}</h1>
            {timeUp ? (
              <p className="notice" role="status">El tutor se despide y después pasamos a la corrección de gramática y vocabulario.</p>
            ) : real ? (
              <p className="muted">Habla en inglés. El turno termina cuando haces una pausa.</p>
            ) : (
              <>
                <p className="muted">Envía un turno simulado para continuar la conversación.</p>
                <button disabled={busy} onClick={() => action(() => connection.current.stream.sendTurn())}>
                  <MessageCircle size={17} aria-hidden="true" />Enviar turno simulado
                </button>
              </>
            )}
            {lastTurn && (
              <div className="last-turn">
                <span>{lastTurn.speaker === "student" ? "Tú" : "Tutor"} · Último turno</span>
                <blockquote lang="en">“{lastTurn.text}”</blockquote>
              </div>
            )}
          </section>
          <PhoneticsPanel live={live} words={phonetics} />
          <details className="transcript-section">
            <summary>Transcripción <ChevronDown size={17} aria-hidden="true" /></summary>
            <div className="transcript" role="log" aria-label="Transcripción en inglés">
              {turns.length === 0 && <p className="muted">Los turnos aparecerán aquí durante la práctica.</p>}
              {turns.map((turn) => (
                <div key={turn.id} className="transcript-turn">
                  <p><strong>{turn.speaker === "student" ? "Tú" : "Tutor"}</strong>
                    {turn.status === "interrupted" && <small>Interrumpido</small>}</p>
                  <p lang="en">{turn.text}</p>
                </div>
              ))}
            </div>
          </details>
        </>
      )}

      {phase === "correction" && !correction && (
        <section className="support-state" role="status">
          <span className="spinner large" aria-hidden="true" />
          <h1>Pasamos a la corrección de gramática y vocabulario</h1>
          <p>Estamos eligiendo tres temas de tu conversación para practicarlos.</p>
        </section>
      )}

      {phase === "correction" && correction && (
        <section className="correction-stage" aria-labelledby="correction-title">
          <header>
            <h1 id="correction-title">Corrección de gramática y vocabulario</h1>
            <p className="muted">{correction.topics.length > 0
              ? "Escucha al tutor y repite la frase correcta. Tienes dos intentos por tema."
              : "No encontramos errores para practicar en esta conversación."}</p>
            <p className="mic-state" role="status">
              <span className={"voice-dot" + (speaking || micState === "speaking" ? " speaking" : "")} aria-hidden="true" />
              {real ? micLabels[micState] : speaking ? "El tutor está hablando" : "Tu turno"}
            </p>
            {!real && correction.active != null && (
              <button disabled={busy || speaking} onClick={() => action(() => connection.current.stream.sendTurn())}>
                <MessageCircle size={17} aria-hidden="true" />Enviar repetición simulada
              </button>
            )}
          </header>
          <ol className="topic-cards">
            {correction.topics.map((topic, index) => <TopicCard key={topic.id} topic={topic} index={index} />)}
          </ol>
          {live && correction.active != null && <PhoneticsPanel live={live} />}
        </section>
      )}

      {phase === "completed" && correction && (
        <section className="correction-stage final-stage" aria-labelledby="final-title">
          <header>
            <h1 id="final-title">Práctica terminada</h1>
            <p className="muted">{correction.topics.length > 0
              ? "Este es el resumen de los temas que repasaste. Los que quedaron para repasar aparecen también en tu informe."
              : "No hubo temas de gramática ni vocabulario para repasar en esta conversación."}</p>
          </header>
          {correction.topics.length > 0 && (
            <ol className="topic-cards">
              {correction.topics.map((topic, index) => <TopicCard key={topic.id} topic={topic} index={index} />)}
            </ol>
          )}
          <div className="actions">
            <button onClick={reset}>Nueva práctica</button>
            <Link className="button secondary" to={"/sesiones/" + view.id}>Ver informe</Link>
          </div>
        </section>
      )}

      {phase === "recoverable_error" && (
        <section className="support-state" role="status">
          <h1>Algo falló durante la práctica</h1>
          <p>Puedes reintentar la operación una vez.</p>
          {incident && (
            <button disabled={busy} onClick={() => command("retry", { operation_id: incident.operation_id })}>
              <RotateCcw size={17} aria-hidden="true" />Reintentar
            </button>
          )}
        </section>
      )}

      {phase === "incomplete" && (
        <section className="support-state">
          <h1>Práctica incompleta</h1>
          <p>{reasonLabel[view.reason_code] ?? "La práctica terminó antes de que se generara el informe."}</p>
          <div className="actions">
            <button onClick={reset}>Comenzar otra práctica</button>
            <Link className="button secondary" to="/sesiones">Ver historial</Link>
          </div>
        </section>
      )}

      {active && (
        <dialog ref={cancelDialog} aria-labelledby="cancel-title" aria-describedby="cancel-description">
          <h2 id="cancel-title">¿Cancelar la práctica?</h2>
          <p id="cancel-description">La sesión quedará incompleta y tendrás que iniciar otra práctica.</p>
          <form className="actions" method="dialog">
            <button className="secondary" autoFocus>Seguir practicando</button>
            <button className="danger" type="button" disabled={busy} onClick={() => {
              cancelDialog.current.close();
              command("cancel");
            }}>Cancelar práctica</button>
          </form>
        </dialog>
      )}
    </AppLayout>
  );
}
