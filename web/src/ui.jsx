import React from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import {
  AudioLines, BriefcaseBusiness, Check, Circle, Clock3, FlaskConical,
  History, MessageCircle, Newspaper, Plane, Sun, Utensils,
} from "lucide-react";

export const topicDetails = {
  restaurant: { Icon: Utensils, description: "Pide una recomendación, pregunta por el menú y aclara tus restricciones alimentarias." },
  job_interview: { Icon: BriefcaseBusiness, description: "Cuenta tu experiencia y responde preguntas sobre un puesto que te interesa." },
  weekend: { Icon: Sun, description: "Habla de tus pasatiempos y haz planes para el fin de semana." },
  travel: { Icon: Plane, description: "Pregunta cómo llegar a un lugar y conversa sobre tus planes de viaje." },
  news: { Icon: Newspaper, description: "Cuenta una noticia que hayas leído y explica qué piensas de ella." },
};

export function TopicIcon({ topicId, size = 22 }) {
  const Icon = topicDetails[topicId]?.Icon ?? MessageCircle;
  return <Icon size={size} strokeWidth={1.7} aria-hidden="true" />;
}

export function AppLayout({ children, className = "", sessionContext, sessionControls, scenario, simulation = false }) {
  const { pathname } = useLocation();
  const wordmark = <><AudioLines size={23} strokeWidth={2} aria-hidden="true" />¡Habla!</>;

  return (
    <div className="app-layout">
      <a className="skip" href="#contenido">Saltar al contenido</a>
      <header className="topbar">
        <div className="topbar-inner">
          {sessionContext ? (
            <div className="session-context"><span className="brand">{wordmark}</span>{sessionContext}</div>
          ) : (
            <>
              <Link to="/practica" className="brand" aria-label="¡Habla! Inicio">{wordmark}</Link>
              <nav aria-label="Navegación principal">
                <NavLink to="/practica"><MessageCircle size={17} aria-hidden="true" />Practicar</NavLink>
                <NavLink to="/sesiones" className={pathname === "/comparar" ? "active" : undefined}>
                  <History size={17} aria-hidden="true" />Historial
                </NavLink>
              </nav>
            </>
          )}
          <div className="topbar-actions">
            {sessionControls}
            {simulation && <span className="simulation-tag"><FlaskConical size={15} aria-hidden="true" />Modo de prueba</span>}
          </div>
        </div>
      </header>
      <main id="contenido" className={"content " + className} tabIndex={-1}>
        {scenario && <p className="notice scenario"><FlaskConical size={16} aria-hidden="true" />{scenario}</p>}
        {children}
      </main>
    </div>
  );
}

export function PageHeading({ title, description, children }) {
  return (
    <div className="page-heading">
      <div><h1>{title}</h1>{description && <p>{description}</p>}</div>
      {children}
    </div>
  );
}

export function EmptyState({ Icon = MessageCircle, title, children }) {
  return (
    <div className="empty-state">
      <span className="empty-icon"><Icon size={30} strokeWidth={1.5} aria-hidden="true" /></span>
      <h2>{title}</h2>
      {children}
    </div>
  );
}

export function StatusBadge({ status, label }) {
  const complete = status === "completed";
  return (
    <span className={"status-badge " + (complete ? "complete" : status === "incomplete" ? "incomplete" : "pending")}>
      {complete ? <Check size={13} aria-hidden="true" />
        : status === "incomplete" ? <Circle size={10} aria-hidden="true" /> : <Clock3 size={13} aria-hidden="true" />}
      {label}
    </span>
  );
}
