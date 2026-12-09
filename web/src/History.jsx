import React, { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft, ArrowRight, AudioLines, History as HistoryIcon, Scale, Search } from "lucide-react";
import { api, practicePath, reasonLabel, statusLabel } from "./api.js";
import { EmptyState, PageHeading, StatusBadge } from "./ui.jsx";
import { PronunciationComparison } from "./PhoneticsPanel.jsx";

const formatDate = new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" });
const categories = {
  pronunciation: { name: "Pronunciación", id: "pronunciacion", description: "Puedes consultar la transcripción fonética durante la conversación." },
  grammar: { name: "Gramática", id: "gramatica", description: "Observaciones basadas en la transcripción." },
  vocabulary: { name: "Vocabulario", id: "vocabulario", description: "Uso de palabras y expresiones en la conversación." },
};
const categoryText = {
  no_supported_observations: "Sin observaciones respaldadas.",
  not_evaluated: "No se pudo evaluar.",
};

function useHistory() {
  const [page, setPage] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const request = useRef(null);

  function load(cursor) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError("");
    const query = cursor ? "?cursor=" + encodeURIComponent(cursor) : "";
    api("/history" + query, "HistoryPage", { signal: controller.signal })
      .then((next) => {
        if (!controller.signal.aborted) setPage((prior) => ({
          ...next, items: cursor ? [...prior.items, ...next.items] : next.items,
        }));
      })
      .catch((error) => { if (!controller.signal.aborted) setError(error.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
  }

  useEffect(() => {
    load();
    return () => request.current?.abort();
  }, []);

  return {
    page, error, loading, reload: () => load(),
    more: page?.next_cursor && <button type="button" className="secondary" disabled={loading}
      onClick={() => load(page.next_cursor)}>Cargar más sesiones</button>,
  };
}

function labelFor(catalog, topicId) {
  return catalog.topics.find((topic) => topic.id === topicId)?.label_es ?? topicId;
}

export function History({ catalog }) {
  const { page, error, more, loading, reload } = useHistory();
  const [query] = useSearchParams();
  const navigate = useNavigate();
  const [filter, setFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState(query.has("comparar") ? [] : null);
  const items = (page?.items ?? []).filter((item) =>
    (filter === "all" || item.status === filter) &&
    (labelFor(catalog, item.topic_id) + " " + item.level).toLocaleLowerCase("es").includes(search.trim().toLocaleLowerCase("es")));

  function compare(event) {
    event.preventDefault();
    if (selected?.length !== 2) return;
    const [left, right] = [...selected].sort((a, b) => Date.parse(a.date) - Date.parse(b.date));
    navigate("/comparar?" + new URLSearchParams({ left: left.id, right: right.id }));
  }

  return (
    <div className="history-page">
      <PageHeading title="Historial de prácticas" description="Recupera tus informes o compara dos sesiones completadas.">
        {page?.items.length > 0 && (
          <button className="secondary" type="button" aria-pressed={selected !== null}
            onClick={() => setSelected(selected === null ? [] : null)}>
            <Scale size={17} aria-hidden="true" />{selected ? "Salir de la selección" : "Comparar sesiones"}
          </button>
        )}
      </PageHeading>
      {error && <div className="notice error" role="alert">
        <p>{error}</p><button className="secondary" onClick={reload}>Reintentar</button>
      </div>}
      {!page && loading && <p className="loading-line" role="status"><span className="spinner" />Cargando sesiones…</p>}
      {page?.items.length === 0 && <EmptyState Icon={HistoryIcon} title="Aún no tienes prácticas">
        <p>Cuando termines una sesión, podrás consultar su informe aquí.</p>
        <Link className="button" to="/practica">Comenzar práctica</Link>
      </EmptyState>}
      {page?.items.length > 0 && (
        <form onSubmit={compare} aria-label={selected ? "Seleccionar sesiones para comparar" : "Historial de prácticas"}>
          {selected && (
            <div className="compare-selection-bar">
              <p role="status">Selecciona dos sesiones con informe. {selected.length} de 2 seleccionadas.</p>
              <button disabled={selected.length !== 2}>Ver comparación <ArrowRight size={17} aria-hidden="true" /></button>
            </div>
          )}
          <div className="history-toolbar">
            <div className="filter-tabs" role="group" aria-label="Filtrar sesiones">
              {[["all", "Todas"], ["completed", "Completadas"], ["incomplete", "Incompletas"]].map(([value, label]) => (
                <button key={value} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}</button>
              ))}
            </div>
            <label className="search-input"><Search size={17} aria-hidden="true" />
              <span className="sr-only">Buscar por tema o nivel</span>
              <input type="search" value={search} placeholder="Buscar tema o nivel"
                onChange={(event) => setSearch(event.target.value)} />
            </label>
          </div>
          {items.length === 0 ? <EmptyState Icon={Search} title="No hay sesiones con estos filtros">
            <button className="secondary" type="button" onClick={() => { setFilter("all"); setSearch(""); }}>Ver todas las sesiones</button>
          </EmptyState> : (
            <ul className="session-list">
              {items.map((item) => {
                const topic = labelFor(catalog, item.topic_id);
                const date = formatDate.format(new Date(item.date));
                const checked = selected?.some((session) => session.id === item.id);
                return <li key={item.id}>
                  {selected && item.report_available && (
                    <input className="compare-check" type="checkbox" checked={checked}
                      disabled={!checked && selected.length === 2}
                      aria-label={"Seleccionar " + topic + " del " + date}
                      onChange={(event) => setSelected(event.target.checked
                        ? [...selected, item] : selected.filter((session) => session.id !== item.id))} />
                  )}
                  <div className="session-title">
                    <div><strong>{topic}</strong><span className="level-tag">Nivel {item.level}</span>
                      <StatusBadge status={item.status} label={statusLabel[item.status]} /></div>
                    <p><time dateTime={item.date}>{date}</time><span aria-hidden="true"> · </span>
                      {item.report_available
                        ? item.audio_availability === "available" ? "Informe y audio disponibles" : "Informe disponible · Audio no disponible"
                        : "Sin informe"}
                    </p>
                  </div>
                  <Link className="session-open" to={"/sesiones/" + item.id}>
                    {item.report_available ? "Ver informe" : "Ver detalle"}<ArrowRight size={16} aria-hidden="true" />
                  </Link>
                </li>;
              })}
            </ul>
          )}
          {more && <div className="pagination">{more}</div>}
        </form>
      )}
    </div>
  );
}

function AudioPlayer({ label, url }) {
  const [unavailable, setUnavailable] = useState(false);

  return (
    <div className="audio-player">
      <span>{label}</span>
      {unavailable ? <span className="muted">Audio no disponible.</span>
        : <audio aria-label={label} controls preload="none" src={url} onError={() => setUnavailable(true)} />}
    </div>
  );
}

function RecordingPair({ audioId, referenceId }) {
  return (
    <div className="audio-pair">
      <AudioPlayer label="Tu muestra sintética" url={"/api/v1/audio/" + encodeURIComponent(audioId)} />
      {referenceId && <AudioPlayer label="Referencia de prueba" url={"/api/v1/references/" + encodeURIComponent(referenceId)} />}
    </div>
  );
}

export function Session({ catalog }) {
  const { id } = useParams();
  const [detail, setDetail] = useState(null);
  const [conversation, setConversation] = useState(null);
  const [conversationError, setConversationError] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    const params = { signal: controller.signal };
    setDetail(null);
    setError("");
    setConversation(null);
    setConversationError("");
    const path = practicePath(id);
    api(path, "Practice", params).then(async (view) => {
      const extras = view.status === "completed" ? await Promise.all([
        api(path + "/report", "Report", params), api(path + "/anchor-attempts", "AttemptList", params),
      ]) : [];
      if (!controller.signal.aborted) setDetail({ view, report: extras[0], attempts: extras[1]?.items ?? [] });
    }).catch((error) => { if (error.name !== "AbortError") setError(error.message); });
    api(path + "/conversation", "Conversation", params)
      .then((result) => { if (!controller.signal.aborted) setConversation(result.items); })
      .catch((error) => { if (error.name !== "AbortError") setConversationError(error.message); });
    return () => controller.abort();
  }, [id]);

  const { view, report, attempts = [] } = detail ?? {};
  const recordings = new Map(attempts.filter((item) => item.status === "valid" && item.audio_id).map((item, index) => {
    const phrase = view.anchor_set_version === catalog.anchor_set_version
      ? catalog.anchors.find((phrase) => phrase.id === item.phrase_id) : null;
    return [item.audio_id, { phrase, position: phrase?.position ?? index + 1 }];
  }));
  const linkedRecordings = new Set(report?.categories.pronunciation.observations.map((item) => item.audio_id));
  const otherRecordings = [...recordings].filter(([audioId]) => !linkedRecordings.has(audioId));

  return (
    <div className="session-page">
      <Link className="back" to="/sesiones"><ArrowLeft size={16} aria-hidden="true" />Volver al historial</Link>
      {error && <p className="notice error" role="alert">{error}</p>}
      {!view && !error && <p className="loading-line" role="status"><span className="spinner" />Cargando sesión…</p>}
      {view && !report && (
        <>
          <PageHeading title={view.status === "incomplete" ? "Práctica incompleta" : "Práctica en curso"}
            description={labelFor(catalog, view.topic_id) + " · Nivel " + view.level} />
          <p>{reasonLabel[view.reason_code] ?? "El informe estará disponible al completar la práctica."}</p>
          <Link className="button" to="/practica">Ir a practicar</Link>
        </>
      )}
      {report && (
        <>
          <header className="report-heading">
            <p>{labelFor(catalog, view.topic_id)} <span className="level-tag">Nivel {view.level}</span>
              <time dateTime={view.created_at}>{formatDate.format(new Date(view.created_at))}</time>
              <span>{view.duration_seconds / 60} min</span>
            </p>
            <h1>Informe de la sesión</h1>
            <nav aria-label="Categorías del informe">
              {Object.entries(categories).map(([key, category]) => (
                <a key={key} href={"#" + category.id}>{category.name} ({report.categories[key].observations.length})</a>
              ))}
              <a href="#conversacion">Conversación</a>
            </nav>
          </header>
          {Object.entries(categories).map(([key, { name, id, description }]) => {
            const category = report.categories[key];
            return (
              <section className="report-section" key={key} id={id} aria-labelledby={id + "-titulo"}>
                <h2 id={id + "-titulo"}>{name}</h2>
                <p className="muted">{description}</p>
                {categoryText[category.status] && <p className="report-empty">{categoryText[category.status]}</p>}
                {category.observations.map((item) => {
                  const recording = key === "pronunciation" ? recordings.get(item.audio_id) : null;
                  const quote = item.student_quote ?? recording?.phrase?.text_en;
                  return <article className="observation" key={item.id}>
                    {recording && <h3>Frase {recording.position}</h3>}
                    {quote && (
                      <div className="report-quote">
                        {key !== "pronunciation" && <strong>Lo que dijiste</strong>}
                        <blockquote lang="en">“{quote}”</blockquote>
                      </div>
                    )}
                    {item.correction_en && (
                      <div className="report-quote correct">
                        <strong>Forma correcta</strong>
                        <blockquote lang="en">“{item.correction_en}”</blockquote>
                      </div>
                    )}
                    {recording && <RecordingPair audioId={item.audio_id} referenceId={item.reference_audio_id ?? recording.phrase?.reference_audio_id} />}
                    <p>{item.explanation_es}</p>
                    {item.repetition && (
                      <p><span className={"status-badge " + (item.repetition === "achieved" ? "complete" : "pending")}>
                        {item.repetition === "achieved" ? "Repetición lograda" : "Para repasar"}</span></p>
                    )}
                  </article>;
                })}
                {key === "pronunciation" && otherRecordings.length > 0 && (
                  <details className="recordings">
                    <summary>Escuchar {otherRecordings.length === recordings.size ? "las frases de lectura" : "las demás frases"}</summary>
                    <ul>{otherRecordings.map(([audioId, { phrase, position }]) => (
                      <li key={audioId}><strong lang={phrase ? "en" : "es"}>{phrase?.text_en ?? "Frase " + position}</strong>
                        <RecordingPair audioId={audioId} referenceId={phrase?.reference_audio_id} />
                      </li>
                    ))}</ul>
                  </details>
                )}
              </section>
            );
          })}
          <section className="report-limitations">
            <h2>Alcance de la evaluación</h2>
            {report.limitations.map((limitation) => <p key={limitation}>{limitation}</p>)}
          </section>
          <div className="actions report-actions">
            <Link className="button" to="/practica">Practicar de nuevo</Link>
            <Link className="button secondary" to="/sesiones">Ver historial</Link>
          </div>
        </>
      )}
      {view && <section className="session-conversation" id="conversacion" aria-labelledby="conversation-title">
        <h2 id="conversation-title">Conversación</h2>
        {conversationError && <p role="alert">{conversationError}</p>}
        {!conversation && !conversationError && <p role="status">Cargando conversación…</p>}
        {conversation?.length === 0 && <p className="muted">No hay intervenciones guardadas.</p>}
        {conversation?.length > 0 && <ol>{conversation.map((turn) => <li key={turn.id}>
          <p><strong>{turn.speaker === "student" ? "Tú" : "Tutor"}</strong>
            {turn.status === "interrupted" && <span className="muted"> · Interrumpido</span>}</p>
          {turn.speaker === "student" && turn.phonetics?.length
            ? <><p className="muted">Pronunciación de referencia</p><PronunciationComparison words={turn.phonetics} /></>
            : <p lang="en">{turn.text}</p>}
        </li>)}</ol>}
      </section>}
    </div>
  );
}

function SoundCount({ counts }) {
  return <div className="sound-count">
    <span>{counts.evaluated_opportunities > 0
      ? <><strong>{counts.detected_errors}</strong> {counts.detected_errors === 1 ? "error" : "errores"} de {counts.evaluated_opportunities} {counts.evaluated_opportunities === 1 ? "oportunidad evaluada" : "oportunidades evaluadas"}</>
      : "Sin evidencia evaluable"}</span>
    <small>{counts.not_evaluated_opportunities} sin evaluar</small>
  </div>;
}

export function Compare({ catalog }) {
  const { page, error: historyError, more, loading } = useHistory();
  const [query, setQuery] = useSearchParams();
  const leftId = query.get("left");
  const rightId = query.get("right");
  const [left, setLeft] = useState(leftId ?? "");
  const [right, setRight] = useState(rightId ?? "");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setResult(null);
    setError("");
    setLeft(leftId ?? "");
    setRight(rightId ?? "");
    if (!leftId || !rightId) return;
    const controller = new AbortController();
    const params = { signal: controller.signal };
    api("/comparisons?" + new URLSearchParams({ left: leftId, right: rightId }), "Comparison", params)
      .then(async (comparison) => {
        const sessions = await Promise.all([leftId, rightId].map((id) => api(practicePath(id), "Practice", params)));
        if (!controller.signal.aborted) setResult({ comparison, sessions });
      })
      .catch((error) => { if (error.name !== "AbortError") setError(error.message); });
    return () => controller.abort();
  }, [leftId, rightId]);
  const items = (page?.items ?? []).filter((item) => item.report_available);
  const pending = leftId && rightId && !result && !error;

  function options(selectedId) {
    return (
      <>
        <option value="">Selecciona una sesión</option>
        {selectedId && !items.some((item) => item.id === selectedId) && <option value={selectedId}>Sesión seleccionada</option>}
        {items.map((item) => <option key={item.id} value={item.id}>
          {labelFor(catalog, item.topic_id)} · {item.level} · {formatDate.format(new Date(item.date))}
        </option>)}
      </>
    );
  }

  return (
    <div className="compare-page">
      <Link className="back" to="/sesiones"><ArrowLeft size={16} aria-hidden="true" />Volver al historial</Link>
      <PageHeading title="Comparación de sesiones">
        {result && <Link to="/sesiones?comparar=1" className="button secondary">Cambiar sesiones</Link>}
      </PageHeading>
      {(error || (historyError && !result)) && <p className="notice error" role="alert">{error || historyError}</p>}
      {!result && !pending && (
        <section className="compare-selection">
          <form onSubmit={(event) => { event.preventDefault(); setQuery({ left, right }); }}>
            <div className="compare-fields">
              <label>Sesión 1<select value={left} onChange={(event) => setLeft(event.target.value)}>{options(left)}</select></label>
              <label>Sesión 2<select value={right} onChange={(event) => setRight(event.target.value)}>{options(right)}</select></label>
            </div>
            <div className="compare-actions">
              <p>{page && items.length < 2 ? "Completa dos prácticas para comparar sus resultados por sonido."
                : "Elige dos sesiones que usaron las mismas frases y la misma versión del evaluador."}</p>
              <button disabled={!left || !right || left === right}>Comparar sesiones</button>
            </div>
          </form>
          {more && <div className="pagination">{more}</div>}
        </section>
      )}
      {(pending || (loading && !page && !result)) &&
        <p className="loading-line" role="status"><span className="spinner" />{pending ? "Cargando comparación…" : "Cargando sesiones…"}</p>}
      {result && (
        <>
          <div className="compared-sessions">
            {result.sessions.map((session, index) => (
              <section key={session.id}>
                <p>Sesión {index + 1}</p>
                <h2>{labelFor(catalog, session.topic_id)} · Nivel {session.level}</h2>
                <p><time dateTime={session.created_at}>{formatDate.format(new Date(session.created_at))}</time>
                  {" · " + session.duration_seconds / 60 + " min"}</p>
              </section>
            ))}
          </div>
          <section className="comparison" aria-labelledby="resultado-comparacion">
            <h2 id="resultado-comparacion">Resultados por sonido</h2>
            <p className="muted">Errores detectados sobre las oportunidades evaluadas. Las unidades sin evaluar aparecen por separado.</p>
            <div className="table-scroll" role="region" aria-label="Comparación por sonido" tabIndex={0}>
              <table>
                <thead><tr><th scope="col">Sonido</th><th scope="col">Sesión 1</th><th scope="col">Sesión 2</th></tr></thead>
                <tbody>{result.comparison.sounds.map((row) => (
                  <tr key={row.sound}>
                    <th scope="row"><span className="phoneme">/{row.sound}/</span></th>
                    <td><SoundCount counts={row.left} /></td><td><SoundCount counts={row.right} /></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
            {result.comparison.limitations.length > 0 && (
              <div className="report-limitations">{result.comparison.limitations.map((item) => <p key={item}>{item}</p>)}</div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
