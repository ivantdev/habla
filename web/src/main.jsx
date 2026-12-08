import React, { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { api } from "./api.js";
import { Compare, History, Session } from "./History.jsx";
import Practice from "./Practice.jsx";
import { AppLayout } from "./ui.jsx";
import "@fontsource-variable/manrope";
import "@fontsource-variable/source-sans-3";
import "./style.css";

const scenarios = {
  anchor_invalid: "Muestra no evaluable",
  anchor_fail_once: "Fallo recuperable del validador",
  asr_fail_once: "Fallo recuperable de reconocimiento",
  tutor_fail_once: "Fallo recuperable del tutor",
  tts_fail_once: "Fallo recuperable de síntesis",
  report_fail_once: "Fallo recuperable del informe",
  report_unavailable: "Fallo persistente del informe",
  commit_fail_once: "Fallo al publicar",
  slow_evaluation: "Evaluación lenta",
};

function App() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [load, setLoad] = useState(0);
  const location = useLocation();
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [location.pathname]);
  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    setError("");
    Promise.all([api("/health", null, options), api("/catalog", "Catalog", options)])
      .then(([health, catalog]) => setData({ health, catalog }))
      .catch((error) => { if (error.name !== "AbortError") setError(error.message); });
    return () => controller.abort();
  }, [load]);
  if (error || !data) {
    return (
      <AppLayout className="support-content">
        {error ? (
          <section className="support-state">
            <h1>Conecta la API local</h1>
            <p className="muted" role="alert">{error}</p>
            <button onClick={() => setLoad((prior) => prior + 1)}>Volver a conectar</button>
          </section>
        ) : <p className="loading-line" role="status"><span className="spinner" />Cargando el catálogo…</p>}
      </AppLayout>
    );
  }

  const { catalog, health } = data;
  const scenario = scenarios[health.scenario];
  return (
    <Routes>
      <Route path="/practica" element={<Practice catalog={catalog} scenario={scenario} />} />
      <Route element={<AppLayout scenario={scenario}><Outlet /></AppLayout>}>
        <Route path="/sesiones" element={<History catalog={catalog} />} />
        <Route path="/sesiones/:id" element={<Session catalog={catalog} />} />
        <Route path="/comparar" element={<Compare catalog={catalog} />} />
      </Route>
      <Route path="*" element={<Navigate to="/practica" replace />} />
    </Routes>
  );
}

createRoot(document.getElementById("root")).render(
  <StrictMode><BrowserRouter><App /></BrowserRouter></StrictMode>,
);
