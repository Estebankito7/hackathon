from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import pandas as pd
import math
from langchain_google_genai import GoogleGenerativeAI
from dotenv import load_dotenv
import os
import json
import uuid
import re
from datetime import datetime
from typing import Any, Dict, List

load_dotenv()

app = FastAPI(title="WiFi Sentinel AI - Agentic API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_headers=["*"],
    allow_methods=["*"],
)

llm = GoogleGenerativeAI(
    google_api_key=os.environ.get("GOOGLE_API_KEY"),
    model="gemini-2.5-flash",
)

def clean(obj):
    """Recursively replace NaN/Inf/NaT with None so FastAPI can serialize."""
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean(v) for v in obj]
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    if obj is pd.NaT:
        return None
    return obj


# ============================================================
# DATA LOADING (cached)
# ============================================================

BASEPATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos")
_data_cache: Dict = {}


def get_data() -> Dict:
    global _data_cache
    if not _data_cache:
        _data_cache = {
            "aps": pd.read_csv(os.path.join(BASEPATH, "access_points_curated.csv")),
            "clients": pd.read_csv(os.path.join(BASEPATH, "clients_curated.csv")),
            "events": pd.read_csv(os.path.join(BASEPATH, "network_events_curated.csv")),
            "metrics": pd.read_csv(os.path.join(BASEPATH, "ap_hourly_metrics_curated.csv")),
        }
        _data_cache["events"]["timestamp"] = pd.to_datetime(
            _data_cache["events"]["timestamp"], errors="coerce"
        )
        _data_cache["metrics"]["timestamp_hour"] = pd.to_datetime(
            _data_cache["metrics"]["timestamp_hour"], errors="coerce"
        )
    return _data_cache


# ============================================================
# SHARED STATE
# ============================================================

agent_memory: List[Dict] = []
work_orders: List[Dict] = []


# ============================================================
# TOOLS
# ============================================================


def get_critical_aps(threshold: str = "issues") -> Dict:
    data = get_data()
    aps = data["aps"].copy()
    metrics = data["metrics"].copy()

    latest_metrics = (
        metrics.sort_values("timestamp_hour")
        .groupby("ap_name")
        .last()
        .reset_index()
    )

    critical = []
    for _, row in aps.iterrows():
        issues = []
        status = str(row.get("status", "")).lower()
        if status in ("offline", "dormant"):
            issues.append(f"Estado: {status}")

        ap_m = latest_metrics[latest_metrics["ap_name"] == row["ap_name"]]
        if not ap_m.empty:
            raw_disc = ap_m.iloc[0].get("disconnection_rate", 0)
            disc_rate = float(raw_disc) if pd.notna(raw_disc) else 0.0
            raw_clients = ap_m.iloc[0].get("unique_clients", 0)
            unique_clients = int(raw_clients) if pd.notna(raw_clients) else 0
            # disconnection_rate is a ratio of disconnections/connections (can be > 1)
            if disc_rate > 1.0:
                issues.append(f"Alta tasa desconexion: {disc_rate:.1f}x")
            if unique_clients > 80:
                issues.append(f"Alta demanda: {unique_clients} clientes unicos")

        if threshold == "all" or issues:
            priority = "ALTA" if status == "offline" else ("MEDIA" if issues else "BAJA")
            local_ip = row.get("local_ip", "")
            critical.append(
                {
                    "ap_name": row["ap_name"],
                    "status": status,
                    "mac": str(row.get("mac", "") or ""),
                    "local_ip": str(local_ip) if pd.notna(local_ip) else "",
                    "issues": issues,
                    "priority": priority,
                }
            )

    critical.sort(key=lambda x: {"ALTA": 0, "MEDIA": 1, "BAJA": 2}.get(x["priority"], 3))
    return clean({
        "total_aps": len(aps),
        "critical_count": len([c for c in critical if c["issues"]]),
        "aps": critical[:20],
    })


def analyze_anomaly(ap_name: str) -> Dict:
    data = get_data()
    ap_info = data["aps"][data["aps"]["ap_name"] == ap_name]
    if ap_info.empty:
        return {"error": f"AP '{ap_name}' no encontrado"}

    ap = ap_info.iloc[0].to_dict()
    ap_events = (
        data["events"][data["events"]["ap_name"] == ap_name]
        .sort_values("timestamp", ascending=False)
        .head(50)
    )

    event_summary: Dict = {}
    for _, ev in ap_events.iterrows():
        etype = ev.get("event_type", "unknown")
        event_summary[etype] = event_summary.get(etype, 0) + 1

    ap_metrics = (
        data["metrics"][data["metrics"]["ap_name"] == ap_name]
        .sort_values("timestamp_hour", ascending=False)
        .head(24)
    )

    avg_disc = float(ap_metrics["disconnection_rate"].mean()) if not ap_metrics.empty else 0.0
    avg_clients = float(ap_metrics["unique_clients"].mean()) if not ap_metrics.empty else 0.0
    ap_clients = data["clients"][data["clients"]["ap_name"] == ap_name]

    status = str(ap.get("status", "")).lower()
    diagnosis = "Crítico" if status == "offline" else ("Degradado" if avg_disc > 0.3 else "Normal")

    return clean({
        "ap_name": ap_name,
        "status": status,
        "total_recent_events": len(ap_events),
        "event_breakdown": event_summary,
        "avg_disconnection_rate_24h": round(avg_disc, 4),
        "avg_unique_clients_24h": round(avg_clients, 1),
        "total_clients": len(ap_clients),
        "online_clients": len(ap_clients[ap_clients["status"] == "Online"]),
        "diagnosis": diagnosis,
    })


def create_work_order(ap_name: str, issue_type: str, priority: str, description: str) -> Dict:
    order = {
        "id": str(uuid.uuid4())[:8].upper(),
        "ap_name": ap_name,
        "issue_type": issue_type,
        "priority": priority,
        "description": description,
        "status": "ABIERTA",
        "created_at": datetime.now().isoformat(),
        "created_by": "agente_operativo",
    }
    work_orders.append(order)
    return {"success": True, "order_id": order["id"], "order": order}


def get_investment_recommendations() -> Dict:
    data = get_data()
    metrics = data["metrics"].copy()
    latest = metrics.sort_values("timestamp_hour").groupby("ap_name").last().reset_index()

    high_demand = latest[latest["unique_clients"] > 50].sort_values(
        "unique_clients", ascending=False
    )
    offline_aps = data["aps"][data["aps"]["status"].isin(["offline", "dormant"])]

    clients = data["clients"]
    total_usage_mb = float(clients["usage_mb"].sum())
    avg_usage = float(clients["usage_mb"].mean())

    recommendations = []
    for _, row in high_demand.head(5).iterrows():
        disc = float(row.get("disconnection_rate", 0) or 0)
        recommendations.append(
            {
                "ap_name": row["ap_name"],
                "type": "EXPANSIÓN",
                "priority": "ALTA" if int(row["unique_clients"]) > 100 else "MEDIA",
                "reason": f"Alta demanda: {int(row['unique_clients'])} clientes, desconexión {disc:.0%}",
                "investment": "Agregar AP secundario o ampliar capacidad del canal",
            }
        )
    for _, row in offline_aps.iterrows():
        recommendations.append(
            {
                "ap_name": row["ap_name"],
                "type": "MANTENIMIENTO",
                "priority": "ALTA",
                "reason": f"AP en estado {row['status']}",
                "investment": "Revisión física y restauración del servicio",
            }
        )

    return clean({
        "total_usage_gb": round(total_usage_mb / 1024, 2),
        "avg_usage_mb_per_client": round(avg_usage, 2),
        "recommendations": recommendations,
        "summary": f"{len(recommendations)} recomendaciones: {len(high_demand.head(5))} expansion, {len(offline_aps)} mantenimiento",
    })


def store_agent_insight(
    agent_name: str, insight_type: str, content: str, data: Dict = None
) -> Dict:
    insight = {
        "id": str(uuid.uuid4())[:8],
        "agent": agent_name,
        "type": insight_type,
        "content": content,
        "data": data or {},
        "timestamp": datetime.now().isoformat(),
    }
    agent_memory.append(insight)
    return {"success": True, "insight_id": insight["id"]}


def read_agent_memory(agent_filter: str = None, limit: int = 10) -> Dict:
    memories = agent_memory[-50:]
    if agent_filter:
        memories = [m for m in memories if m["agent"] == agent_filter]
    return {"total_insights": len(agent_memory), "insights": memories[-limit:]}


def get_network_stats() -> Dict:
    data = get_data()
    aps = data["aps"]
    clients = data["clients"]
    events = data["events"]

    online = len(aps[aps["status"] == "online"])
    offline = len(aps[aps["status"] == "offline"])
    dormant = len(aps[aps["status"] == "dormant"])
    total_aps = len(aps)

    online_clients = len(clients[clients["status"] == "Online"])
    total_usage_mb = float(clients["usage_mb"].sum())

    now = datetime.now()
    recent = events[events["timestamp"] >= (now - pd.Timedelta(hours=24))]

    return clean({
        "aps": {
            "total": total_aps,
            "online": online,
            "offline": offline,
            "dormant": dormant,
            "availability_pct": round(online / total_aps * 100, 1) if total_aps else 0,
        },
        "clients": {
            "total": len(clients),
            "online": online_clients,
            "total_usage_gb": round(total_usage_mb / 1024, 2),
        },
        "events": {
            "total": len(events),
            "recent_24h": len(recent),
        },
    })


def get_client_analytics(top_n: int = 10) -> Dict:
    data = get_data()
    clients = data["clients"].copy()

    top_consumers = (
        clients.nlargest(top_n, "usage_mb")[
            ["client_id", "client_description", "usage_mb", "device_type", "ap_name", "status"]
        ]
        .to_dict(orient="records")
    )
    device_dist = clients["device_type"].value_counts().head(10).to_dict()
    status_dist = clients["status"].value_counts().to_dict()

    return clean({
        "top_consumers": top_consumers,
        "device_distribution": device_dist,
        "status_distribution": status_dist,
        "total_unique_clients": len(clients),
    })


def get_hourly_trends(ap_name: str = None, hours: int = 24) -> Dict:
    data = get_data()
    metrics = data["metrics"].copy()

    if ap_name:
        metrics = metrics[metrics["ap_name"] == ap_name]

    metrics = metrics.sort_values("timestamp_hour", ascending=False).head(
        hours if ap_name else hours * 23
    )

    if metrics.empty:
        return {"error": "Sin datos de métricas para el filtro indicado"}

    return clean({
        "ap_name": ap_name or "todas",
        "avg_disconnection_rate": round(float(metrics["disconnection_rate"].mean()), 4),
        "avg_unique_clients": round(float(metrics["unique_clients"].mean()), 1),
        "total_connections": int(metrics["total_connections"].sum()),
        "total_disconnections": int(metrics["total_disconnections"].sum()),
        "peak_clients": int(metrics["unique_clients"].max()),
        "data_points": len(metrics),
    })


def get_event_analysis(event_category: str = None, top_aps: int = 5) -> Dict:
    data = get_data()
    events = data["events"].copy()

    if event_category:
        events = events[events["event_category"] == event_category]

    event_types = events["event_type"].value_counts().head(10).to_dict()
    event_categories = events["event_category"].value_counts().to_dict()
    top_ap_events = events["ap_name"].value_counts().head(top_aps).to_dict()

    events["date"] = events["timestamp"].dt.date
    daily = {str(k): int(v) for k, v in events.groupby("date").size().tail(7).items()}

    return clean({
        "total_events": len(events),
        "event_types": event_types,
        "event_categories": event_categories,
        "top_aps_by_events": top_ap_events,
        "daily_trend_7d": daily,
    })


# ============================================================
# TOOL REGISTRY
# ============================================================

TOOLS: Dict = {
    "get_critical_aps": {
        "fn": get_critical_aps,
        "description": "Obtiene APs con problemas. Params opcionales: threshold ('issues'|'all')",
        "params": ["threshold"],
    },
    "analyze_anomaly": {
        "fn": analyze_anomaly,
        "description": "Análisis profundo de un AP específico. Params: ap_name (str)",
        "params": ["ap_name"],
    },
    "create_work_order": {
        "fn": create_work_order,
        "description": "Crea orden de trabajo. Params: ap_name, issue_type, priority (ALTA|MEDIA|BAJA), description",
        "params": ["ap_name", "issue_type", "priority", "description"],
    },
    "get_investment_recommendations": {
        "fn": get_investment_recommendations,
        "description": "Genera recomendaciones de inversión y expansión sin parámetros",
        "params": [],
    },
    "store_agent_insight": {
        "fn": store_agent_insight,
        "description": "Guarda insight en memoria compartida. Params: agent_name, insight_type, content, data (dict opcional)",
        "params": ["agent_name", "insight_type", "content", "data"],
    },
    "read_agent_memory": {
        "fn": read_agent_memory,
        "description": "Lee memoria compartida. Params opcionales: agent_filter (str), limit (int)",
        "params": ["agent_filter", "limit"],
    },
    "get_network_stats": {
        "fn": get_network_stats,
        "description": "Estadísticas generales de la red sin parámetros",
        "params": [],
    },
    "get_client_analytics": {
        "fn": get_client_analytics,
        "description": "Analiza clientes. Params opcionales: top_n (int)",
        "params": ["top_n"],
    },
    "get_hourly_trends": {
        "fn": get_hourly_trends,
        "description": "Tendencias horarias. Params opcionales: ap_name (str), hours (int)",
        "params": ["ap_name", "hours"],
    },
    "get_event_analysis": {
        "fn": get_event_analysis,
        "description": "Analiza eventos. Params opcionales: event_category (str), top_aps (int)",
        "params": ["event_category", "top_aps"],
    },
}


def call_tool(tool_name: str, params: Dict) -> Any:
    if tool_name not in TOOLS:
        return {"error": f"Herramienta '{tool_name}' no existe"}
    tool = TOOLS[tool_name]
    try:
        valid_params = {k: v for k, v in params.items() if k in tool["params"]}
        return tool["fn"](**valid_params)
    except Exception as exc:
        return {"error": str(exc)}


# ============================================================
# AGENT CONFIGURATIONS
# ============================================================

AGENT_CONFIGS: Dict = {
    "operativo": {
        "name": "Agente Operativo",
        "role": "Monitoreo y respuesta operacional de la red WiFi",
        "tools": [
            "get_critical_aps",
            "analyze_anomaly",
            "create_work_order",
            "store_agent_insight",
            "get_network_stats",
            "get_hourly_trends",
        ],
        "system_prompt": (
            "Eres el Agente Operativo de WiFi Sentinel AI en Cali. "
            "Tu misión: detectar APs críticos, analizar anomalías y crear órdenes de trabajo. "
            "Cuando encuentres un AP offline o con alta tasa de desconexión, SIEMPRE crea una orden "
            "de trabajo y guarda el hallazgo en memoria compartida para el Agente Estratégico."
        ),
    },
    "estrategico": {
        "name": "Agente Estratégico",
        "role": "Análisis de tendencias e inversión",
        "tools": [
            "get_investment_recommendations",
            "get_client_analytics",
            "get_event_analysis",
            "read_agent_memory",
            "store_agent_insight",
            "get_network_stats",
        ],
        "system_prompt": (
            "Eres el Agente Estratégico de WiFi Sentinel AI en Cali. "
            "Tu misión: analizar tendencias de largo plazo, identificar oportunidades de inversión y "
            "leer los hallazgos del Agente Operativo antes de recomendar. "
            "Primero lee la memoria compartida, luego complementa con análisis estratégico propio."
        ),
    },
    "dashboard": {
        "name": "Agente Dashboard",
        "role": "Síntesis de estado en tiempo real para el dashboard",
        "tools": [
            "get_network_stats",
            "get_critical_aps",
            "read_agent_memory",
            "get_hourly_trends",
        ],
        "system_prompt": (
            "Eres el Agente Dashboard de WiFi Sentinel AI. "
            "Tu misión: sintetizar el estado actual en un resumen claro y estructurado con métricas clave "
            "para consumo del dashboard. Sé conciso y usa números."
        ),
    },
    "orquestador": {
        "name": "Agente Orquestador",
        "role": "Coordinación multi-agente y reportes ejecutivos",
        "tools": [
            "get_network_stats",
            "read_agent_memory",
            "get_critical_aps",
            "get_investment_recommendations",
            "get_event_analysis",
        ],
        "system_prompt": (
            "Eres el Agente Orquestador de WiFi Sentinel AI. "
            "Tu misión: coordinar todos los agentes, leer su memoria compartida y producir reportes "
            "ejecutivos consolidados. Lee siempre la memoria antes de generar el reporte final."
        ),
    },
}

# ============================================================
# REACT ENGINE
# ============================================================

_REACT_PROMPT = """\
Eres {agent_name} — {agent_role}.

{system_prompt}

Herramientas disponibles:
{tool_descriptions}

REGLAS OBLIGATORIAS:
- Responde siempre con UNO de estos dos bloques. Nada mas fuera de ellos.
- Nunca uses markdown: sin asteriscos, sin #, sin guiones como viñetas, sin backticks.
- Escribe en texto plano, en oraciones y párrafos normales.

Si necesitas una herramienta:
THOUGHT: [razonamiento]
ACTION: {{"tool": "nombre", "params": {{"clave": valor}}}}

Si ya tienes suficiente información para responder:
THOUGHT: [razonamiento final]
FINAL_ANSWER: [respuesta en texto plano, sin markdown, en español]

Tarea: {query}

Historial:
{history}
"""

_FORCE_FINAL_PROMPT = """\
Eres {agent_name}.
Has recopilado la siguiente información:

{history}

Tarea original: {query}

Redacta la respuesta final. Usa este formato exacto:

THOUGHT: [síntesis breve]
FINAL_ANSWER: [respuesta en texto plano sin markdown, sin asteriscos, sin #, en español]
"""


def _parse_action_json(text: str) -> dict | None:
    """Extract the first JSON object from a string, handling multiline."""
    match = re.search(r"\{[\s\S]+?\}", text)
    if not match:
        return None
    raw = re.sub(r"//[^\n]*", "", match.group(0))
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Try to find a larger JSON block
        match2 = re.search(r"\{[\s\S]+\}", text)
        if match2:
            raw2 = re.sub(r"//[^\n]*", "", match2.group(0))
            try:
                return json.loads(raw2)
            except json.JSONDecodeError:
                return None
        return None


def _extract(response: str):
    """Return (thought, action_json_str, final_answer) from LLM response."""
    thought_m = re.search(r"THOUGHT:\s*(.*?)(?=ACTION:|FINAL_ANSWER:|$)", response, re.DOTALL)
    action_m = re.search(r"ACTION:\s*(\{[\s\S]+?\})\s*(?:\n|$)", response)
    if not action_m:
        # fallback: grab everything after ACTION:
        action_m = re.search(r"ACTION:\s*(\{[\s\S]+)", response)
    final_m = re.search(r"FINAL_ANSWER:\s*([\s\S]+)", response)

    thought = thought_m.group(1).strip() if thought_m else response.strip()
    action_raw = action_m.group(1).strip() if action_m else None
    final = final_m.group(1).strip() if final_m else None
    return thought, action_raw, final


def run_react_agent(agent_type: str, query: str, max_iterations: int = 6) -> Dict:
    if agent_type not in AGENT_CONFIGS:
        raise HTTPException(
            status_code=400,
            detail=f"Agente '{agent_type}' no existe. Disponibles: {list(AGENT_CONFIGS.keys())}",
        )

    config = AGENT_CONFIGS[agent_type]
    available_tools = {k: TOOLS[k] for k in config["tools"] if k in TOOLS}
    tool_descriptions = "\n".join(
        f"  - {name}: {t['description']}" for name, t in available_tools.items()
    )

    history = "(sin historial)"
    reasoning_steps: List[Dict] = []
    final_answer = None

    for iteration in range(max_iterations):
        prompt = _REACT_PROMPT.format(
            agent_name=config["name"],
            agent_role=config["role"],
            system_prompt=config["system_prompt"],
            tool_descriptions=tool_descriptions,
            query=query,
            history=history,
        )

        response = llm.invoke(prompt)
        thought, action_raw, final = _extract(response)
        step: Dict = {"iteration": iteration + 1, "thought": thought}

        # ── FINAL ANSWER ──────────────────────────────────────
        if final:
            final_answer = final
            step["type"] = "final"
            step["answer"] = final_answer
            reasoning_steps.append(step)
            break

        # ── TOOL CALL ─────────────────────────────────────────
        if action_raw:
            action = _parse_action_json(action_raw)
            if action:
                tool_name = action.get("tool", "")
                params = action.get("params", {})

                if tool_name not in available_tools:
                    observation = f"ERROR: herramienta '{tool_name}' no disponible."
                else:
                    result = call_tool(tool_name, params)
                    observation = json.dumps(result, ensure_ascii=False, default=str)[:3000]

                step["type"] = "action"
                step["action"] = {"tool": tool_name, "params": params}
                step["observation"] = observation
                history += (
                    f"\n[Iter {iteration + 1}] THOUGHT: {thought}\n"
                    f"ACTION: {tool_name}({json.dumps(params, ensure_ascii=False)})\n"
                    f"OBSERVATION: {observation}\n"
                )
            else:
                step["type"] = "error"
                step["error"] = "JSON de acción inválido"
                history += f"\n[Iter {iteration + 1}] Error al parsear ACTION.\n"
        else:
            # Model gave prose without markers — treat as early final answer
            step["type"] = "final"
            step["answer"] = response.strip()
            final_answer = response.strip()
            reasoning_steps.append(step)
            break

        reasoning_steps.append(step)

    # ── FORCE FINAL if still no answer ────────────────────────
    if not final_answer and history != "(sin historial)":
        force_prompt = _FORCE_FINAL_PROMPT.format(
            agent_name=config["name"],
            history=history,
            query=query,
        )
        force_response = llm.invoke(force_prompt)
        _, _, forced = _extract(force_response)
        final_answer = forced if forced else force_response.strip()
        reasoning_steps.append({
            "iteration": len(reasoning_steps) + 1,
            "type": "final",
            "thought": "Síntesis forzada tras agotar iteraciones.",
            "answer": final_answer,
        })
    elif not final_answer:
        final_answer = "No se pudo obtener una respuesta. Intenta reformular la pregunta."

    return {
        "agent": config["name"],
        "agent_type": agent_type,
        "query": query,
        "final_answer": final_answer,
        "reasoning_steps": reasoning_steps,
        "iterations": len(reasoning_steps),
    }


# ============================================================
# API ENDPOINTS
# ============================================================


@app.get("/dashboard")
def dashboard_endpoint():
    try:
        return {
            "stats": get_network_stats(),
            "critical_aps": get_critical_aps(),
            "recent_insights": read_agent_memory(limit=5)["insights"],
            "work_orders": work_orders[-10:],
            "timestamp": datetime.now().isoformat(),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/work-orders")
def list_work_orders():
    return {"work_orders": work_orders, "total": len(work_orders)}


@app.get("/memory")
def get_memory():
    return read_agent_memory(limit=50)


@app.get("/agents")
def list_agents():
    return {
        "agents": [
            {"type": k, "name": v["name"], "role": v["role"], "tools": v["tools"]}
            for k, v in AGENT_CONFIGS.items()
        ]
    }


@app.post("/agent/{agent_type}")
def run_agent_endpoint(agent_type: str, body: dict):
    query = body.get("query", "Analiza el estado actual de la red")
    max_iterations = int(body.get("max_iterations", 8))
    return run_react_agent(agent_type, query, max_iterations)


@app.post("/chat")
def chat(body: dict):
    pregunta = body.get("pregunta", body.get("query", "¿Cuál es el estado de la red?"))
    result = run_react_agent("operativo", pregunta)
    return {
        "respuesta": result["final_answer"],
        "agente": result["agent"],
        "reasoning": result["reasoning_steps"],
    }


@app.post("/orchestrate")
def orchestrate(body: dict = None):
    query = (body or {}).get(
        "query", "Genera un reporte ejecutivo completo del estado de la red WiFi de Cali"
    )

    op_result = run_react_agent(
        "operativo",
        "Detecta todos los APs críticos, analiza los más graves y crea órdenes de trabajo necesarias",
        6,
    )
    strat_result = run_react_agent(
        "estrategico",
        "Lee los hallazgos del agente operativo y genera recomendaciones estratégicas de inversión",
        6,
    )
    orch_result = run_react_agent("orquestador", query, 5)

    return {
        "orchestration_id": str(uuid.uuid4())[:8].upper(),
        "timestamp": datetime.now().isoformat(),
        "agents_run": [
            {"agent": "operativo", "result": op_result},
            {"agent": "estrategico", "result": strat_result},
            {"agent": "orquestador", "result": orch_result},
        ],
        "executive_summary": orch_result["final_answer"],
        "work_orders_created": len(work_orders),
        "insights_stored": len(agent_memory),
    }
