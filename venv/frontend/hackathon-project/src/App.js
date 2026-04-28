import React, { useEffect, useState, useCallback } from "react";
import axios from "axios";
import Map, { Marker, Popup } from "react-map-gl/maplibre";
import "maplibre-gl/dist/maplibre-gl.css";
import "./App.css";

const API = "http://127.0.0.1:8000";

const AP_LOCATION_HINTS = {
  hormiguero: [-76.558, 3.248],
  saladito: [-76.637, 3.549],
  felidia: [-76.626, 3.541],
  leonera: [-76.611, 3.577],
  golondrina: [-76.564, 3.421],
  buitrera: [-76.554, 3.362],
  villacarmelo: [-76.627, 3.521],
  pance: [-76.591, 3.357],
  castilla: [-76.532, 3.461],
  andes: [-76.610, 3.519],
  palmar: [-76.593, 3.499],
  chorros: [-76.578, 3.487],
  aguacatal: [-76.558, 3.472],
  navarro: [-76.496, 3.382],
  "la paz": [-76.562, 3.474],
  siloe: [-76.542, 3.439],
  canaveralejo: [-76.546, 3.435],
};

function apCoords(apName) {
  const lower = apName.toLowerCase();
  for (const [key, coords] of Object.entries(AP_LOCATION_HINTS)) {
    if (lower.includes(key)) return coords;
  }
  let h = 0;
  for (let i = 0; i < apName.length; i++) {
    h = Math.imul(31, h) + apName.charCodeAt(i);
    h |= 0;
  }
  return [
    -76.5324943 + ((h & 0xff) - 128) / 800,
    3.4517923 + (((h >> 8) & 0xff) - 128) / 800,
  ];
}

const STATUS_COLOR = { online: "#4dff88", offline: "#ff4d4d", dormant: "#ffd633" };
const PRIORITY_COLOR = { ALTA: "#ff4d4d", MEDIA: "#ffd633", BAJA: "#4dff88" };

function StatsBar({ stats }) {
  if (!stats) return null;
  const { aps, clients, events } = stats;
  return (
    <div className="stats-bar">
      <div className="stat-card">
        <span className="stat-value" style={{ color: "#4dff88" }}>{aps.online}</span>
        <span className="stat-label">APs Online</span>
      </div>
      <div className="stat-card">
        <span className="stat-value" style={{ color: "#ff4d4d" }}>{aps.offline}</span>
        <span className="stat-label">Offline</span>
      </div>
      <div className="stat-card">
        <span className="stat-value" style={{ color: "#ffd633" }}>{aps.dormant}</span>
        <span className="stat-label">Dormant</span>
      </div>
      <div className="stat-card">
        <span className="stat-value" style={{ color: "#00e5ff" }}>{aps.availability_pct}%</span>
        <span className="stat-label">Disponibilidad</span>
      </div>
      <div className="stat-card">
        <span className="stat-value">{clients.total}</span>
        <span className="stat-label">Clientes</span>
      </div>
      <div className="stat-card">
        <span className="stat-value">{clients.total_usage_gb} GB</span>
        <span className="stat-label">Uso total</span>
      </div>
      <div className="stat-card">
        <span className="stat-value">{events.recent_24h}</span>
        <span className="stat-label">Eventos 24h</span>
      </div>
    </div>
  );
}

function ReasoningSteps({ steps }) {
  const [open, setOpen] = useState(false);
  if (!steps || steps.length === 0) return null;
  return (
    <div className="reasoning-wrapper">
      <button className="reasoning-toggle" onClick={() => setOpen((o) => !o)}>
        {open ? "▲" : "▶"} Ver razonamiento ({steps.length} pasos)
      </button>
      {open && (
        <div className="reasoning-steps">
          {steps.map((s, i) => (
            <div key={i} className={`step step-${s.type}`}>
              <div className="step-header">
                <span className="step-num">#{s.iteration}</span>
                <span className={`step-badge badge-${s.type}`}>
                  {s.type === "action" ? "⚙ ACCIÓN" : s.type === "final" ? "✓ FINAL" : s.type === "error" ? "✗ ERROR" : "💭 THOUGHT"}
                </span>
              </div>
              {s.thought && <p className="step-thought">{s.thought}</p>}
              {s.action && (
                <div className="step-action">
                  <code>{s.action.tool}({JSON.stringify(s.action.params)})</code>
                </div>
              )}
              {s.observation && (
                <details className="step-obs">
                  <summary>Observación</summary>
                  <pre>{s.observation}</pre>
                </details>
              )}
              {s.answer && <p className="step-answer">{s.answer}</p>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function AgentView() {
  const [agentType, setAgentType] = useState("operativo");
  const [query, setQuery] = useState("");
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [orchestrating, setOrchestrating] = useState(false);
  const [orchResult, setOrchResult] = useState(null);

  const runAgent = async () => {
    if (!query.trim()) return;
    setLoading(true);
    setResult(null);
    try {
      const res = await axios.post(`${API}/agent/${agentType}`, { query });
      setResult(res.data);
    } catch (e) {
      setResult({ error: e.message });
    } finally {
      setLoading(false);
    }
  };

  const runOrchestrate = async () => {
    setOrchestrating(true);
    setOrchResult(null);
    try {
      const res = await axios.post(`${API}/orchestrate`, {
        query: "Genera un reporte ejecutivo completo del estado de la red WiFi de Cali",
      });
      setOrchResult(res.data);
    } catch (e) {
      setOrchResult({ error: e.message });
    } finally {
      setOrchestrating(false);
    }
  };

  return (
    <div className="agent-view">
      <div className="agent-panel">
        <h2>Ejecutar Agente</h2>
        <div className="agent-controls">
          <select
            className="agent-select"
            value={agentType}
            onChange={(e) => setAgentType(e.target.value)}
          >
            <option value="operativo">🔧 Agente Operativo</option>
            <option value="estrategico">📈 Agente Estratégico</option>
            <option value="dashboard">📊 Agente Dashboard</option>
            <option value="orquestador">🎯 Agente Orquestador</option>
          </select>
          <textarea
            className="agent-query"
            rows={3}
            placeholder="Escribe tu consulta para el agente..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && e.ctrlKey && runAgent()}
          />
          <button className="btn-primary" onClick={runAgent} disabled={loading || !query.trim()}>
            {loading ? "⏳ Razonando..." : "▶ Ejecutar"}
          </button>
        </div>

        {result && !result.error && (
          <div className="agent-result">
            <div className="result-header">
              <span className="agent-badge">{result.agent}</span>
              <span className="iter-count">{result.iterations} iteraciones</span>
            </div>
            <div className="final-answer">{result.final_answer}</div>
            <ReasoningSteps steps={result.reasoning_steps} />
          </div>
        )}
        {result?.error && <div className="error-box">Error: {result.error}</div>}
      </div>

      <div className="orch-panel">
        <h2>Orquestación Multi-Agente</h2>
        <p className="orch-desc">
          Ejecuta los 4 agentes en cadena: Operativo detecta problemas → Estratégico lee la
          memoria y recomienda → Orquestador consolida el reporte ejecutivo.
        </p>
        <button className="btn-orch" onClick={runOrchestrate} disabled={orchestrating}>
          {orchestrating ? "⏳ Orquestando..." : "🚀 Orquestar todo"}
        </button>

        {orchResult && !orchResult.error && (
          <div className="orch-result">
            <div className="orch-meta">
              <span>ID: {orchResult.orchestration_id}</span>
              <span>📋 {orchResult.work_orders_created} órdenes</span>
              <span>💡 {orchResult.insights_stored} insights</span>
            </div>
            <div className="final-answer">{orchResult.executive_summary}</div>
            {orchResult.agents_run?.map((ar, i) => (
              <div key={i} className="orch-agent-section">
                <h4>{ar.result.agent}</h4>
                <p>{ar.result.final_answer}</p>
                <ReasoningSteps steps={ar.result.reasoning_steps} />
              </div>
            ))}
          </div>
        )}
        {orchResult?.error && <div className="error-box">Error: {orchResult.error}</div>}
      </div>
    </div>
  );
}

function WorkOrdersView({ orders }) {
  if (!orders.length)
    return <div className="empty-state">No hay órdenes de trabajo. Ejecuta el Agente Operativo para generarlas.</div>;
  return (
    <div className="orders-view">
      {orders.map((o) => (
        <div key={o.id} className="order-card">
          <div className="order-header">
            <span className="order-id">#{o.id}</span>
            <span className="order-badge" style={{ background: PRIORITY_COLOR[o.priority] + "33", color: PRIORITY_COLOR[o.priority] }}>
              {o.priority}
            </span>
            <span className="order-status">{o.status}</span>
          </div>
          <div className="order-ap">{o.ap_name}</div>
          <div className="order-type">{o.issue_type}</div>
          <div className="order-desc">{o.description}</div>
          <div className="order-time">{new Date(o.created_at).toLocaleString("es-CO")}</div>
        </div>
      ))}
    </div>
  );
}

function MemoryView({ insights }) {
  if (!insights.length)
    return <div className="empty-state">Memoria vacía. Ejecuta agentes para que guarden hallazgos.</div>;
  return (
    <div className="memory-view">
      {[...insights].reverse().map((m) => (
        <div key={m.id} className="memory-card">
          <div className="memory-header">
            <span className="memory-agent">{m.agent}</span>
            <span className="memory-type">{m.type}</span>
            <span className="memory-time">{new Date(m.timestamp).toLocaleTimeString("es-CO")}</span>
          </div>
          <p className="memory-content">{m.content}</p>
        </div>
      ))}
    </div>
  );
}

function ChatWidget({ onClose }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  const send = async () => {
    if (!input.trim()) return;
    const q = input.trim();
    setInput("");
    setMessages((m) => [...m, { role: "user", text: q }]);
    setLoading(true);
    try {
      const res = await axios.post(`${API}/chat`, { pregunta: q });
      setMessages((m) => [
        ...m,
        { role: "ai", text: res.data.respuesta, steps: res.data.reasoning },
      ]);
    } catch {
      setMessages((m) => [...m, { role: "ai", text: "Error al contactar el agente." }]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="chat-widget">
      <div className="chat-header">
        <span>🤖 Sentinel AI</span>
        <button className="chat-close" onClick={onClose}>✕</button>
      </div>
      <div className="chat-messages">
        {messages.length === 0 && (
          <p className="chat-hint">Pregúntame sobre el estado de la red...</p>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg msg-${m.role}`}>
            <p>{m.text}</p>
            {m.steps && <ReasoningSteps steps={m.steps} />}
          </div>
        ))}
        {loading && <div className="msg msg-ai"><span className="typing">⏳ Razonando…</span></div>}
      </div>
      <div className="chat-input-row">
        <input
          className="chat-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()}
          placeholder="Escribe tu pregunta..."
        />
        <button className="chat-send" onClick={send} disabled={loading}>▶</button>
      </div>
    </div>
  );
}

export default function App() {
  const [tab, setTab] = useState("dashboard");
  const [dashboard, setDashboard] = useState(null);
  const [workOrders, setWorkOrders] = useState([]);
  const [memory, setMemory] = useState([]);
  const [hovered, setHovered] = useState(null);
  const [showChat, setShowChat] = useState(false);

  const fetchDashboard = useCallback(async () => {
    try {
      const res = await axios.get(`${API}/dashboard`);
      setDashboard(res.data);
    } catch {}
  }, []);

  const fetchWorkOrders = useCallback(async () => {
    try {
      const res = await axios.get(`${API}/work-orders`);
      setWorkOrders(res.data.work_orders || []);
    } catch {}
  }, []);

  const fetchMemory = useCallback(async () => {
    try {
      const res = await axios.get(`${API}/memory`);
      setMemory(res.data.insights || []);
    } catch {}
  }, []);

  useEffect(() => {
    fetchDashboard();
    fetchWorkOrders();
    fetchMemory();
    const id = setInterval(() => {
      fetchDashboard();
      fetchWorkOrders();
      fetchMemory();
    }, 3000);
    return () => clearInterval(id);
  }, [fetchDashboard, fetchWorkOrders, fetchMemory]);

  const aps = dashboard?.critical_aps?.aps || [];

  return (
    <div className="app">
      <header className="header">
        <div className="header-left">
          <span className="logo">📡 WiFi Sentinel AI</span>
          <span className="subtitle">Cali · Multi-Agent ReAct</span>
        </div>
        <nav className="tabs">
          {[
            { id: "dashboard", label: "Dashboard" },
            { id: "agentes", label: "Agentes" },
            { id: "ordenes", label: `Órdenes ${workOrders.length ? `(${workOrders.length})` : ""}` },
            { id: "memoria", label: `Memoria ${memory.length ? `(${memory.length})` : ""}` },
          ].map((t) => (
            <button
              key={t.id}
              className={`tab ${tab === t.id ? "tab-active" : ""}`}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>
        <button className="btn-chat-toggle" onClick={() => setShowChat((s) => !s)}>
          🤖 Chat
        </button>
      </header>

      {dashboard && <StatsBar stats={dashboard.stats} />}

      <div className="main">
        {tab === "dashboard" && (
          <>
            <div className="map-container">
              <Map
                initialViewState={{ longitude: -76.5324943, latitude: 3.4517923, zoom: 11 }}
                mapStyle="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json"
                style={{ width: "100%", height: "100%" }}
              >
                {aps.map((ap, i) => {
                  const [lng, lat] = apCoords(ap.ap_name);
                  const color = STATUS_COLOR[ap.status] || "#888";
                  return (
                    <Marker key={i} longitude={lng} latitude={lat}>
                      <div
                        className="marker"
                        style={{ background: color, boxShadow: `0 0 10px ${color}88` }}
                        onMouseEnter={() => setHovered({ ...ap, lng, lat })}
                        onMouseLeave={() => setHovered(null)}
                      />
                    </Marker>
                  );
                })}
                {hovered && (
                  <Popup longitude={hovered.lng} latitude={hovered.lat} closeButton={false} closeOnClick={false}>
                    <div className="popup">
                      <b>{hovered.ap_name}</b>
                      <div style={{ color: STATUS_COLOR[hovered.status] || "#888" }}>{hovered.status}</div>
                      {hovered.issues?.length > 0 && (
                        <ul>
                          {hovered.issues.map((iss, j) => <li key={j}>{iss}</li>)}
                        </ul>
                      )}
                    </div>
                  </Popup>
                )}
              </Map>
            </div>

            <aside className="panel">
              <h2>⚠️ APs Críticos</h2>
              {aps.filter((ap) => ap.issues?.length > 0).map((ap, i) => (
                <div key={i} className="alert-card">
                  <div className="alert-row">
                    <span className="ap-name">{ap.ap_name}</span>
                    <span
                      className="badge"
                      style={{
                        background: (PRIORITY_COLOR[ap.priority] || "#888") + "33",
                        color: PRIORITY_COLOR[ap.priority] || "#888",
                      }}
                    >
                      {ap.priority}
                    </span>
                  </div>
                  <div
                    className="ap-status"
                    style={{ color: STATUS_COLOR[ap.status] || "#888" }}
                  >
                    {ap.status}
                  </div>
                  {ap.issues.map((iss, j) => (
                    <div key={j} className="ap-issue">• {iss}</div>
                  ))}
                </div>
              ))}

              {dashboard?.recent_insights?.length > 0 && (
                <>
                  <h2 style={{ marginTop: 20 }}>💡 Últimos Insights</h2>
                  {dashboard.recent_insights.map((m, i) => (
                    <div key={i} className="insight-mini">
                      <span className="insight-agent">{m.agent}</span>
                      <p>{m.content}</p>
                    </div>
                  ))}
                </>
              )}

              {workOrders.length > 0 && (
                <>
                  <h2 style={{ marginTop: 20 }}>📋 Órdenes Abiertas</h2>
                  {workOrders.slice(-5).map((o) => (
                    <div key={o.id} className="order-mini">
                      <span className="order-id">#{o.id}</span>
                      <span>{o.ap_name}</span>
                      <span
                        className="badge"
                        style={{ background: (PRIORITY_COLOR[o.priority] || "#888") + "33", color: PRIORITY_COLOR[o.priority] || "#888" }}
                      >
                        {o.priority}
                      </span>
                    </div>
                  ))}
                </>
              )}
            </aside>
          </>
        )}

        {tab === "agentes" && <AgentView />}
        {tab === "ordenes" && <WorkOrdersView orders={workOrders} />}
        {tab === "memoria" && <MemoryView insights={memory} />}
      </div>

      {showChat && <ChatWidget onClose={() => setShowChat(false)} />}
    </div>
  );
}
