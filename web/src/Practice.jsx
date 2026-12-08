import React, { useEffect, useRef, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { ArrowRight, AudioLines, ChevronDown, MessageCircle, RotateCcw } from "lucide-react";
import { api, practicePath, reasonLabel } from "./api.js";
import { conforms } from "./contract.js";
import { FixtureStream, sampleWave } from "./fixture-stream.js";
import { AppLayout, TopicIcon, topicDetails } from "./ui.jsx";

const stages = {
  acoustic: "Evaluando muestras",
  linguistic: "Revisando la transcripción",
  report: "Preparando el informe",
  cleanup: "Limpiando el audio temporal",
};

function RemainingTime({ endsAt }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const update = () => setSeconds(Math.max(0, Math.ceil((Date.parse(endsAt) - Date.now()) / 1000)));
    update();
    const timer = setInterval(update, 250);
    return () => clearInterval(timer);
  }, [endsAt]);
  const minutes = String(Math.floor(seconds / 60)).padStart(2, "0");
  return <time className="timer" aria-label="Tiempo restante">{minutes}:{String(seconds % 60).padStart(2, "0")}</time>;
}

export default function Practice({ catalog, scenario }) {
  const [selection, setSelection] = useState({ level: "A2", topic_id: "restaurant", duration_seconds: 300 });
  const [view, setView] = useState(null);
  const [turns, setTurns] = useState([]);
  const [attempts, setAttempts] = useState([]);
  const [incident, setIncident] = useState(null);
  const [stage, setStage] = useState(null);
  const [speaking, setSpeaking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const cancelDialog = useRef(null);
  const connection = useRef({ mounted: false, view: null, stream: null, audio: null });

  useEffect(() => {
    const current = connection.current;
    current.mounted = true;
    return () => {
      current.mounted = false;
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

  async function refreshAttempts(id) {
    const list = await api(`${practicePath(id)}/anchor-attempts`, "AttemptList");
    if (connection.current.mounted && connection.current.view?.id === id) {
      setAttempts((prior) => {
        const known = new Map(prior.map((item) => [item.id, item]));
        for (const item of list.items) {
          if (!known.has(item.id) || known.get(item.id).status === "pending") known.set(item.id, item);
        }
        return [...known.values()];
      });
    }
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
    } else if (type === "anchor.validated") {
      refreshAttempts(id).catch((error) => setError(error.message));
    } else if (type === "practice.error") {
      setIncident(payload.retryable ? payload : null);
    } else if (type === "processing.updated") {
      setStage(payload.stage);
    } else if (type === "tutor.audio_started") {
      setSpeaking(true);
    } else if (type === "tutor.audio_ended" || type === "tutor.interrupted") {
      setSpeaking(false);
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
      setAttempts([]);
      setIncident(null);
      setStage(null);
      setSpeaking(false);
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
        if (current.mounted) {
          apply(await api(`${practicePath(created.id)}/start`, "Practice", {
            method: "POST", body: { state_version: created.state_version },
          }));
        }
      } catch (error) {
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

  function sendAnchor(phraseId) {
    action(async () => {
      const current = connection.current.view;
      const form = new FormData();
      form.set("phrase_id", phraseId);
      form.set("state_version", current.state_version);
      form.set("audio", sampleWave(), "muestra.wav");
      await api(`${practicePath(current.id)}/anchor-attempts`, "AnchorAttempt", { method: "POST", body: form });
      await refreshAttempts(current.id);
      await refresh(current.id);
    });
  }

  const phase = view?.status;
  const active = Boolean(view && phase !== "completed" && phase !== "incomplete");
  const currentAnchor = catalog.anchors.find((phrase) =>
    !attempts.some((item) => item.phrase_id === phrase.id && item.status === "valid"));
  const lastAttempt = attempts.filter((attempt) => attempt.phrase_id === currentAnchor?.id).at(-1);
  const selectedTopic = catalog.topics.find((topic) => topic.id === selection.topic_id);
  const activeTopic = catalog.topics.find((topic) => topic.id === view?.topic_id);
  const lastTurn = turns.at(-1);

  function reset() {
    const current = connection.current;
    current.stream?.close();
    current.stream = null;
    current.view = null;
    setView(null);
    setError("");
  }

  if (phase === "completed") return <Navigate to={"/sesiones/" + view.id} replace />;

  const sessionContext = active && (
    <>
      <span className="session-topic">{activeTopic?.label_es ?? view.topic_id} · {view.level}</span>
      {phase === "conversation" && <RemainingTime endsAt={view.conversation_ends_at} />}
    </>
  );

  return (
    <AppLayout
      scenario={scenario}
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
                <span className="audio-mode"><AudioLines size={15} aria-hidden="true" />Audio simulado</span>
                <button disabled={busy}>
                  {busy ? "Preparando…" : "Comenzar práctica"}
                  {busy ? <span className="spinner" aria-hidden="true" /> : <ArrowRight size={17} aria-hidden="true" />}
                </button>
              </div>
              <p>La duración solo cubre la conversación. Después leerás cinco frases y recibirás un informe.</p>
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
            <div className={"voice-wave" + (speaking ? " speaking" : "")} aria-hidden="true">
              {[10, 16, 28, 43, 24, 53, 32, 60, 39, 49, 23, 33, 19, 26, 12].map((height, index) => (
                <i key={index} style={{ height, animationDelay: (index * 0.08) + "s" }} />
              ))}
            </div>
            <h1 id="voice-state" aria-live="polite">{speaking ? "El tutor está hablando" : "Tu turno"}</h1>
            <p className="muted">Envía un turno simulado para continuar la conversación.</p>
            <button disabled={busy} onClick={() => action(() => connection.current.stream.sendTurn())}>
              <MessageCircle size={17} aria-hidden="true" />Enviar turno simulado
            </button>
            {lastTurn && (
              <div className="last-turn">
                <span>{lastTurn.speaker === "student" ? "Tú" : "Tutor"} · Último turno</span>
                <blockquote lang="en">“{lastTurn.text}”</blockquote>
              </div>
            )}
          </section>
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

      {phase === "anchors" && currentAnchor && (
        <section className="reading-stage" aria-label="Lectura en voz alta">
          <div className="reading-progress">
            <div aria-hidden="true">{catalog.anchors.map((phrase) => (
              <i key={phrase.id} className={phrase.position <= currentAnchor.position ? "reached" : undefined} />
            ))}</div>
            <p role="status">Frase {currentAnchor.position} de {catalog.anchors.length}</p>
          </div>
          <div className="phrase-card">
            <h1 lang="en">{currentAnchor.text_en}</h1>
            <div className="audio-player" key={currentAnchor.id}>
              <span>Escuchar referencia</span>
              <audio controls preload="none" aria-label="Referencia de prueba"
                src={"/api/v1/references/" + encodeURIComponent(currentAnchor.reference_audio_id)} />
            </div>
          </div>
          <button disabled={busy || lastAttempt?.status === "pending"} onClick={() => sendAnchor(currentAnchor.id)}>
            <AudioLines size={17} aria-hidden="true" />
            {lastAttempt?.status === "pending" ? "Validando muestra…" : "Enviar muestra sintética"}
          </button>
          {lastAttempt?.status === "invalid" ? (
            <p className="notice error" role="status">
              Muestra no evaluable. {lastAttempt.attempt_number < 3
                ? "Repeticiones disponibles: " + (3 - lastAttempt.attempt_number) + "."
                : "Se agotaron las repeticiones."}
            </p>
          ) : <p className="muted reading-hint">Puedes repetir hasta dos veces si una muestra no se puede evaluar.</p>}
        </section>
      )}

      {(phase === "processing" || (phase === "anchors" && !currentAnchor)) && (
        <section className="support-state" role="status">
          <span className="spinner large" aria-hidden="true" />
          <h1>Preparando tu informe</h1>
          <p>{stages[stage] ?? "Estamos reuniendo las observaciones de tu práctica."}</p>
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
