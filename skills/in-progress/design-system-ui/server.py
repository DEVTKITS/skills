#!/usr/bin/env python3
"""
Design System UI - Zero-dependency backend (Python standard library only).

Runs with plain `python3 server.py` — no pip install required. Serves the
single-page UI, exposes /llms.txt for agents, and provides the workflow
execute / evaluate / suggest-params / patterns API endpoints with a mock
Gemma 4 12B evaluator (swap `GemmaEvaluator.infer` for a real backend).

Design goals:
  - Actually runs in a bare environment (no FastAPI/torch needed).
  - Single-page: every operation is an API call, no page navigation.
  - Agent-friendly: /llms.txt describes every action a bot can take.
"""

from __future__ import annotations

import json
import logging
import ipaddress
import mimetypes
import os
import sys
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import content
import helpdata
import providers
import settings as settings_mod
import skillimport

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("design-system-ui")

ROOT = Path(__file__).resolve().parent
# Ausdrücklich freigegebene Dateien im Wurzelverzeichnis. Bewusst KEINE
# Muster wie "*.json": settings.json und imported-skills.json liegen daneben
# und dürfen nie ausgeliefert werden.
STATIC_FILES = {
    "index.html", "app.js", "styles.css", "llms.txt",
    # DkZ-Designsystem und neue Oberflächen
    "dkz.css", "dkz.js", "svgkit.js", "svgstudio.js", "svgstudio.css",
    "designbot.js", "designbot.css", "svgkit-safe.js",
    # aus Open Design übernommene Fähigkeiten
    "artifacts.js", "systems.js",
    "buildstudio.js", "buildstudio.css", "glfx.js",
}
# Windows liest Dateitypen aus der Registry, dort steht .js oft falsch
for _ext, _type in ((".js", "text/javascript"), (".css", "text/css"), (".svg", "image/svg+xml")):
    mimetypes.add_type(_type, _ext)
MEDIA_DIR = ROOT / "data" / "media"
MEDIA_NAME = __import__("re").compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.(mp4|webm|svg|png|mp3)$")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------- #
# Workflow execution                                                          #
# --------------------------------------------------------------------------- #
class WorkflowExecutor:
    """Executes a workflow node-by-node in dependency order."""

    def validate(self, wf: dict) -> list[str]:
        errors: list[str] = []
        nodes = wf.get("nodes", [])
        if not nodes:
            errors.append("Workflow must contain at least one node")
        if not any(str(n.get("type", "")).endswith("input") for n in nodes):
            errors.append("No input node found")
        if not any(str(n.get("type", "")).endswith("output") for n in nodes):
            errors.append("No output node found")
        return errors

    def _topo_order(self, wf: dict) -> list[dict]:
        """Return nodes in a stable topological order based on edges."""
        nodes = {n["id"]: n for n in wf.get("nodes", [])}
        indeg = {nid: 0 for nid in nodes}
        adj: dict[str, list[str]] = {nid: [] for nid in nodes}
        for e in wf.get("edges", []):
            src = e.get("from") or e.get("frm") or e.get("source")
            dst = e.get("to") or e.get("target")
            if src in nodes and dst in nodes:
                adj[src].append(dst)
                indeg[dst] += 1
        queue = [nid for nid, d in indeg.items() if d == 0]
        order: list[str] = []
        while queue:
            nid = queue.pop(0)
            order.append(nid)
            for nxt in adj[nid]:
                indeg[nxt] -= 1
                if indeg[nxt] == 0:
                    queue.append(nxt)
        # Append any nodes left out by cycles so nothing is silently dropped.
        for nid in nodes:
            if nid not in order:
                order.append(nid)
        return [nodes[nid] for nid in order]

    def execute(self, wf: dict) -> dict:
        wf_id = wf.get("id", "workflow")
        lines: list[str] = [
            "🚀 Workflow execution started",
            f"Workflow ID: {wf_id}",
            f"Nodes: {len(wf.get('nodes', []))}, Edges: {len(wf.get('edges', []))}",
        ]

        errors = self.validate(wf)
        if errors:
            lines += [f"❌ {e}" for e in errors]
            return {
                "status": "error",
                "output": "\n".join(lines),
                "results": {},
                "timestamp": now_iso(),
            }

        context: dict[str, dict] = {}
        for node in self._topo_order(wf):
            ntype = node.get("type", "")
            nid = node.get("id", "?")
            if ntype == "llm-node":
                model = node.get("params", {}).get("model", "gemma-4")
                temp = node.get("params", {}).get("temperature", 0.7)
                lines.append(f"🤖 {nid}: LLM ({model}, temp={temp})")
                context[nid] = {"type": "llm_output", "model": model,
                                "output": f"[mock output from {model}]"}
            elif ntype.endswith("input"):
                lines.append(f"📝 {nid}: {ntype}")
                context[nid] = {"type": "input", "value": ""}
            elif ntype.endswith("output"):
                lines.append(f"📤 {nid}: {ntype}")
                context[nid] = {"type": "output", "status": "ok"}
            elif ntype in ("transform", "filter"):
                icon = "⚡" if ntype == "transform" else "🔍"
                lines.append(f"{icon} {nid}: {ntype}")
                context[nid] = {"type": ntype, "status": "ok"}
            else:
                lines.append(f"⚠️ {nid}: unknown node type '{ntype}'")
                context[nid] = {"type": "unknown"}

        lines.append("✓ Workflow execution completed")
        return {
            "status": "success",
            "output": "\n".join(lines),
            "results": context,
            "timestamp": now_iso(),
        }


# --------------------------------------------------------------------------- #
# Gemma 4 12B evaluator — live via Ollama when reachable, heuristic fallback  #
# --------------------------------------------------------------------------- #
class GemmaEvaluator:
    """
    Scores a workflow's output.

    If an Ollama server is reachable (OLLAMA_URL, default localhost:11434) the
    configured Gemma model (GEMMA_MODEL, default "gemma:12b") writes the
    qualitative critique. Otherwise a deterministic heuristic produces the
    score and feedback, so the system always works — with or without a GPU.
    """

    MODEL = os.environ.get("GEMMA_MODEL", "gemma:12b")
    OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    TIMEOUT_S = float(os.environ.get("GEMMA_TIMEOUT", "60"))

    def infer(self, prompt: str) -> str | None:
        """Call Ollama /api/generate. Returns None when unreachable/failing."""
        import urllib.error
        import urllib.request

        try:
            req = urllib.request.Request(
                f"{self.OLLAMA_URL}/api/generate",
                data=json.dumps({"model": self.MODEL, "prompt": prompt,
                                 "stream": False}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=self.TIMEOUT_S) as resp:
                return json.loads(resp.read()).get("response")
        except (urllib.error.URLError, OSError, TimeoutError,
                json.JSONDecodeError) as exc:
            log.debug("Ollama unreachable (%s) — using heuristic evaluator", exc)
            return None

    def _critique_prompt(self, wf: dict, results: dict, score: int) -> str:
        return (
            "You are a strict workflow reviewer. Given this node-graph "
            "workflow and its execution results, write a concise critique "
            "(max 120 words): what works, what is missing, one concrete "
            "improvement.\n\n"
            f"Workflow JSON:\n{json.dumps(wf)[:4000]}\n\n"
            f"Execution results:\n{json.dumps(results)[:2000]}\n\n"
            f"Heuristic score: {score}/100."
        )

    def evaluate(self, wf: dict, results: dict) -> dict:
        nodes = wf.get("nodes", [])
        edges = wf.get("edges", [])
        score = 50
        if len(nodes) >= 3:
            score += 20
        if edges:
            score += 15
        if any(n.get("type") == "llm-node" for n in nodes):
            score += 15
        score = min(100, score)

        fb = [f"Workflow Evaluation Report ({self.MODEL})",
              f"Score: {score}/100", "",
              f"Structure: {len(nodes)} nodes, {len(edges)} connections", ""]
        fb.append("✓ Contains LLM node"
                  if any(n.get("type") == "llm-node" for n in nodes)
                  else "⚠️ Consider adding an LLM node for intelligent processing")
        fb.append("✓ Nodes are connected" if edges
                  else "⚠️ Nodes are disconnected")

        suggestions = []
        if not any(n.get("type") == "llm-node" for n in nodes):
            suggestions.append({"title": "Add LLM node",
                                "description": "Add AI-powered processing",
                                "action": "ADD_NODE(type='llm-node')"})
        if len(edges) < max(0, len(nodes) - 1):
            suggestions.append({"title": "Connect more nodes",
                                "description": "Create data flow between nodes",
                                "action": "CONNECT_NODES(fromId, toId)"})

        # Live model critique when Ollama is up; heuristic text otherwise.
        critique = self.infer(self._critique_prompt(wf, results, score))
        gemma_live = critique is not None
        if gemma_live:
            fb += ["", f"— {self.MODEL} critique —", critique.strip()]

        # `verdict` drives the iterate-or-finish loop.
        verdict = "done" if score >= 85 else "iterate"
        return {"score": score, "feedback": "\n".join(fb),
                "suggestions": suggestions, "verdict": verdict,
                "model": self.MODEL, "gemma_live": gemma_live,
                "timestamp": now_iso()}


# --------------------------------------------------------------------------- #
# Agent activity feed — powers the red "AI is working" glow and click flashes #
# --------------------------------------------------------------------------- #
class ActivityFeed:
    """
    Open protocol for making agent work visible to humans.

    Any agent (Playwright script, terminal agent, Claude/GPT/DeepSeek/opencode/
    pi) POSTs what it is doing; the UI polls and renders a red monitor-edge
    glow while an agent is active plus a flash on the element being acted on.
    """

    MAX_EVENTS = 200
    ACTIVE_WINDOW_S = 6.0  # glow stays on this long after the last event

    def __init__(self) -> None:
        self.events: list[dict] = []
        self._seq = 0

    def post(self, event: dict) -> dict:
        import time
        self._seq += 1
        entry = {
            "seq": self._seq,
            "actor": str(event.get("actor", "agent"))[:64],
            "action": str(event.get("action", "work"))[:64],
            "target": str(event.get("target", ""))[:256],   # CSS selector or node id
            "detail": str(event.get("detail", ""))[:512],
            "state": event.get("state", "working"),          # working | done | error
            "monotonic": time.monotonic(),
            "timestamp": now_iso(),
        }
        self.events.append(entry)
        self.events = self.events[-self.MAX_EVENTS:]
        return {"ok": True, "seq": entry["seq"]}

    def snapshot(self, since: int = 0) -> dict:
        import time
        now = time.monotonic()
        active = any(
            e["state"] == "working" and now - e["monotonic"] < self.ACTIVE_WINDOW_S
            for e in self.events[-20:]
        )
        fresh = [{k: v for k, v in e.items() if k != "monotonic"}
                 for e in self.events if e["seq"] > since]
        return {"active": active, "events": fresh[-50:],
                "latest_seq": self._seq}


# --------------------------------------------------------------------------- #
# Chat — routes to Ollama when live, helpful fallback otherwise               #
# --------------------------------------------------------------------------- #
class ChatService:
    """
    Nanobot — der ansässige Assistent dieser Oberfläche.

    Klein gehalten (daher "nano"): er beantwortet Fragen zum Builder, versteht
    die Präfix-Syntax und übersetzt sie in echte Aktionen, und er ist über das
    Agent-zu-Agent-Protokoll auch für andere Agenten ansprechbar. Für freie
    Konversation reicht er die Anfrage an den gewählten Provider durch —
    lokal via Ollama oder in die Cloud (OpenAI/GPT, OpenRouter, NVIDIA, HF).
    """

    NAME = os.environ.get("NANOBOT_NAME", "nanobot")
    ROLE = ("Assistent im Design System UI: hilft beim Bauen, Ausführen und "
            "Optimieren von Node-Workflows.")

    def card(self) -> dict:
        """Selbstauskunft — was dieser Bot ist und kann (für Mensch und Agent)."""
        return {
            "name": self.NAME,
            "role": self.ROLE,
            "kind": "nanobot",
            "speaks": ["de", "en"],
            "skills": [
                "workflow-design", "pattern-loading", "execution",
                "evaluation-explanation", "provider-routing",
            ],
            "prefixes": list(helpdata.PREFIXES),
            "endpoints": {
                "chat": "POST /api/chat",
                "a2a": "POST /api/a2a/message",
                "card": "GET /api/a2a/card",
            },
            "a2a_protocol": "design-system-ui/1",
        }

    def reply(self, message: str, history: list[dict],
              provider: str | None = None) -> dict:
        # --- prefix syntax: /command  #pattern  !provider  @node  ~skill ---
        msg = message.strip()
        if msg.startswith("#"):
            pat = msg[1:].split()[0]
            if pat in PATTERNS:
                return {"reply": f"Template '{pat}' geladen.", "action":
                        {"type": "load_pattern", "pattern": pat},
                        "model": "builtin", "live": True}
            return {"reply": f"Unbekanntes Pattern '{pat}'. Verfügbar: "
                             + ", ".join(PATTERNS), "model": "builtin",
                    "live": True}
        if msg.startswith("/"):
            cmd = msg[1:].split()[0].lower()
            known = {"execute", "validate", "clear", "iterate", "selftest"}
            if cmd in known:
                return {"reply": f"Kommando '{cmd}' ausgelöst.",
                        "action": {"type": "command", "command": cmd},
                        "model": "builtin", "live": True}
            return {"reply": f"Unbekanntes Kommando '/{cmd}'. Bekannt: "
                             + ", ".join(sorted(known)),
                    "model": "builtin", "live": True}
        if msg.startswith("!"):
            parts = msg[1:].split(maxsplit=1)
            prov, arg = parts[0], (parts[1] if len(parts) > 1 else "")
            if prov == "firecrawl" and arg:
                res = providers.scrape(arg)
                return {"reply": json.dumps(res)[:2000], "model": "firecrawl",
                        "live": res.get("ok", False)}
            if prov in ("pexels", "unsplash", "pixabay") and arg:
                res = providers.stock_search(prov, arg)
                return {"reply": json.dumps(res)[:2000], "model": prov,
                        "live": res.get("ok", False),
                        "action": {"type": "stock_results", "data": res}}
            return {"reply": f"Provider-Aufruf '!{prov}' braucht ein Argument, "
                             "z. B. !firecrawl https://example.com",
                    "model": "builtin", "live": True}

        # --- normal chat: chosen cloud provider, else local Ollama ---
        if provider and provider not in ("auto", "ollama"):
            res = providers.chat(provider, message, history)
            if res.get("ok"):
                return {"reply": res["reply"], "model": res.get("model", provider),
                        "provider": provider, "live": True}
            return {"reply": f"Provider '{provider}' nicht verfügbar: "
                             f"{res.get('error')}. {res.get('connect', '')}",
                    "model": provider, "live": False}

        prompt = ("You are the assistant inside a workflow-builder UI. "
                  "Help the user design, execute and iterate node workflows. "
                  "Be concise.\n\n")
        for turn in history[-6:]:
            prompt += f"{turn.get('role', 'user')}: {turn.get('content', '')}\n"
        prompt += f"user: {message}\nassistant:"
        answer = EVALUATOR.infer(prompt)
        if answer is not None:
            return {"reply": answer.strip(), "model": EVALUATOR.MODEL,
                    "live": True}
        return {"reply": ("(Offline-Assistent) Kein Modell verbunden. Kurzhilfe: "
                          "Template im Templates-Tab laden, Nodes mit Shift+Klick "
                          "verbinden, dann Execute — Gemma bewertet und schlägt "
                          "Iterationen vor. Präfixe: /execute, #rag-pipeline, "
                          "!firecrawl <url>. Für ein Live-Modell `ollama serve` "
                          "starten oder oben einen Cloud-Provider wählen."),
                "model": "heuristic", "live": False}


# --------------------------------------------------------------------------- #
# GitHub / repo integration — read-only inspection plus skill discovery       #
# --------------------------------------------------------------------------- #
class RepoService:
    """Fast repo integration: what branch are we on, which skills exist,
    and turn a skill into a workflow node. Read-only by design."""

    def _git(self, *args: str) -> str:
        import subprocess
        try:
            out = subprocess.run(["git", *args], cwd=str(ROOT),
                                 capture_output=True, text=True, timeout=10)
            return out.stdout.strip() or out.stderr.strip()
        except (OSError, subprocess.SubprocessError) as exc:
            return f"git unavailable: {exc}"

    def status(self) -> dict:
        return {
            "branch": self._git("rev-parse", "--abbrev-ref", "HEAD"),
            "last_commit": self._git("log", "-1", "--pretty=%h %s"),
            "dirty_files": [ln for ln in
                            self._git("status", "--porcelain").splitlines() if ln][:20],
            "remote": self._git("remote", "get-url", "origin"),
        }

    def skills(self) -> dict:
        """Discover sibling skills in the repo so they can feed workflows."""
        found = []
        skills_root = ROOT.parent.parent  # skills/<bucket>/<skill>
        if skills_root.is_dir():
            for bucket in sorted(p for p in skills_root.iterdir() if p.is_dir()):
                for skill in sorted(p for p in bucket.iterdir() if p.is_dir()):
                    md = skill / "SKILL.md"
                    if md.is_file():
                        desc = ""
                        for line in md.read_text(errors="replace").splitlines()[:12]:
                            if line.lower().startswith("description:"):
                                desc = line.split(":", 1)[1].strip()
                                break
                        found.append({"name": skill.name, "bucket": bucket.name,
                                      "description": desc[:200],
                                      "ref": f"~{skill.name}"})
        return {"skills": found, "count": len(found)}


# --------------------------------------------------------------------------- #
# Debug & stress testing                                                      #
# --------------------------------------------------------------------------- #
class DebugService:
    def selftest(self) -> dict:
        checks = []

        def check(name: str, fn):
            try:
                fn()
                checks.append({"name": name, "ok": True})
            except Exception as exc:  # noqa: BLE001 — report, never crash
                checks.append({"name": name, "ok": False, "error": str(exc)})

        sample = {"id": "selftest",
                  "nodes": [{"id": "in", "type": "text-input", "params": {}},
                            {"id": "llm", "type": "llm-node", "params": {}},
                            {"id": "out", "type": "text-output", "params": {}}],
                  "edges": [{"from": "in", "to": "llm"},
                            {"from": "llm", "to": "out"}]}

        check("executor runs a valid workflow",
              lambda: EXECUTOR.execute(sample)["status"] == "success" or
              (_ for _ in ()).throw(AssertionError("not success")))
        check("validator rejects an empty workflow",
              lambda: EXECUTOR.validate({"nodes": [], "edges": []}) or
              (_ for _ in ()).throw(AssertionError("no errors reported")))
        check("evaluator returns a verdict",
              lambda: EVALUATOR.evaluate(sample, {})["verdict"] in ("done", "iterate")
              or (_ for _ in ()).throw(AssertionError("bad verdict")))
        check("help registry loads", lambda: helpdata.all_help()["count"] > 0 or
              (_ for _ in ()).throw(AssertionError("no help topics")))
        check("provider registry loads", lambda: len(providers.status()) > 0 or
              (_ for _ in ()).throw(AssertionError("no providers")))
        check("activity feed accepts events",
              lambda: ACTIVITY.post({"actor": "selftest", "action": "probe"})["ok"])

        failed = [c for c in checks if not c["ok"]]
        return {"checks": checks, "passed": len(checks) - len(failed),
                "failed": len(failed),
                "ampel": "green" if not failed else "red",
                "timestamp": now_iso()}

    def stress(self, runs: int = 25) -> dict:
        import time
        runs = max(1, min(500, int(runs)))
        sample = {"id": "stress",
                  "nodes": [{"id": "in", "type": "text-input", "params": {}},
                            {"id": "llm", "type": "llm-node",
                             "params": {"model": "gemma-4"}},
                            {"id": "t", "type": "transform", "params": {}},
                            {"id": "out", "type": "text-output", "params": {}}],
                  "edges": [{"from": "in", "to": "llm"},
                            {"from": "llm", "to": "t"},
                            {"from": "t", "to": "out"}]}
        durations, errors = [], 0
        for _ in range(runs):
            t0 = time.perf_counter()
            try:
                res = EXECUTOR.execute(dict(sample))
                if res["status"] != "success":
                    errors += 1
            except Exception:  # noqa: BLE001
                errors += 1
            durations.append((time.perf_counter() - t0) * 1000)

        durations.sort()
        n = len(durations)
        return {
            "runs": runs, "errors": errors,
            "ms": {"min": round(durations[0], 3),
                   "avg": round(sum(durations) / n, 3),
                   "p95": round(durations[min(n - 1, int(n * 0.95))], 3),
                   "max": round(durations[-1], 3)},
            "throughput_per_s": round(1000 * n / max(0.001, sum(durations)), 1),
            "ampel": "green" if errors == 0 else ("yellow" if errors < runs * 0.1 else "red"),
            "timestamp": now_iso(),
        }


# --------------------------------------------------------------------------- #
# Stock providers — 1-click connect via API keys in the environment           #
# --------------------------------------------------------------------------- #
class StockProviders:
    """Image/video stock search. A provider is 'connected' once its API key
    env var is set — that is the whole 1-click setup."""

    PROVIDERS = {
        "pexels": {"env": "PEXELS_API_KEY",
                   "url": "https://api.pexels.com/v1/search?query={q}&per_page={n}",
                   "auth_header": "Authorization", "kind": "photos+videos"},
        "unsplash": {"env": "UNSPLASH_ACCESS_KEY",
                     "url": "https://api.unsplash.com/search/photos?query={q}&per_page={n}",
                     "auth_header": "Authorization", "auth_prefix": "Client-ID ",
                     "kind": "photos"},
        "pixabay": {"env": "PIXABAY_API_KEY",
                    "url": "https://pixabay.com/api/?key={key}&q={q}&per_page={n}",
                    "auth_header": None, "kind": "photos+videos"},
    }

    def status(self) -> dict:
        return {name: {"connected": bool(os.environ.get(cfg["env"])),
                       "env_var": cfg["env"], "kind": cfg["kind"]}
                for name, cfg in self.PROVIDERS.items()}

    def search(self, provider: str, query: str, per_page: int = 10) -> dict:
        import urllib.error
        import urllib.parse
        import urllib.request

        cfg = self.PROVIDERS.get(provider)
        if not cfg:
            return {"error": f"unknown provider '{provider}'",
                    "available": list(self.PROVIDERS)}
        key = os.environ.get(cfg["env"], "")
        if not key:
            return {"error": f"{provider} not connected",
                    "connect": f"set env var {cfg['env']} and restart — "
                               "that is the whole 1-click setup"}

        q = urllib.parse.quote(query)
        url = cfg["url"].format(q=q, n=per_page, key=key)
        headers = {}
        if cfg.get("auth_header"):
            headers[cfg["auth_header"]] = cfg.get("auth_prefix", "") + key
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                return {"provider": provider, "query": query,
                        "results": json.loads(resp.read())}
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            return {"error": f"{provider} request failed: {exc}"}


# --------------------------------------------------------------------------- #
# OpenCLAW — Agenten-Shell aus der Oberfläche heraus starten                   #
# --------------------------------------------------------------------------- #
# Schreibweise: OpenCLAW. Nicht "OpenCloud", nicht "opencloude", nicht Claude.
class OpenClawService:
    """
    Startet adapters/openclaw_runner.py auf Zuruf im Hintergrund, damit der
    Mensch im Design-Dashboard zusehen kann: der Runner meldet jeden Schritt
    über das Aktivitätsprotokoll, also leuchtet währenddessen der Monitorrand.

    Bewusst nur EIN Lauf gleichzeitig — die Shell ist on-demand, nicht resident.
    """

    def __init__(self) -> None:
        self.lock = __import__("threading").Lock()
        self.state: dict = {"running": False, "task": None, "started": None,
                            "finished": None, "result": None, "log": []}

    def status(self) -> dict:
        shell = os.environ.get("OPENCLAW_CMD", "").strip()
        binary = shell.split()[0] if shell else ""
        import shutil
        return {**self.state,
                "shell_configured": bool(shell),
                "shell_available": bool(binary and shutil.which(binary)),
                "shell_cmd": shell,
                "mode": "shell" if (binary and shutil.which(binary)) else "fallback",
                "hint": ("OPENCLAW_CMD zeigt auf die OpenCLAW-Shell; ohne sie "
                         "fährt der Runner die Schleife selbst")}

    def run(self, task: str, pattern: str | None = None) -> dict:
        import subprocess
        import threading

        with self.lock:
            if self.state["running"]:
                return {"ok": False, "error": "Es läuft bereits ein OpenCLAW-Auftrag",
                        "state": self.state}
            self.state = {"running": True, "task": task, "started": now_iso(),
                          "finished": None, "result": None, "log": []}

        def worker() -> None:
            cmd = [sys.executable, str(ROOT / "adapters" / "openclaw_runner.py")]
            if pattern:
                cmd += ["--pattern", pattern]
            if task:
                cmd.append(task)
            env = {**os.environ, "BASE_URL": f"http://127.0.0.1:{CURRENT_PORT}"}
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True,
                                      timeout=float(os.environ.get(
                                          "OPENCLAW_TIMEOUT", "300")),
                                      env=env, cwd=str(ROOT))
                out = proc.stdout.strip()
                result = None
                # Der Runner gibt am Ende ein JSON-Objekt aus.
                brace = out.rfind("\n{")
                candidate = out[brace + 1:] if brace >= 0 else out
                try:
                    result = json.loads(candidate)
                except json.JSONDecodeError:
                    result = {"raw": out[-2000:]}
                self.state.update({"result": result,
                                   "log": out.splitlines()[-40:],
                                   "stderr": proc.stderr[-1000:]})
            except subprocess.TimeoutExpired:
                self.state.update({"result": {"error": "Zeitüberschreitung"}})
            except (OSError, subprocess.SubprocessError) as exc:
                self.state.update({"result": {"error": str(exc)}})
            finally:
                self.state["running"] = False
                self.state["finished"] = now_iso()

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "started": True, "task": task}


# --------------------------------------------------------------------------- #
# Agent-zu-Agent: Agenten sprechen mit dem Nanobot und untereinander           #
# --------------------------------------------------------------------------- #
class A2AService:
    """
    Ein schlankes Agent-zu-Agent-Protokoll über HTTP.

    Ein Agent schickt eine Nachricht mit Absender, Empfänger und Absicht.
    Ist der Empfänger der Nanobot, antwortet dieser sofort. Ist es ein anderer
    Agent, wird die Nachricht in dessen Posteingang gelegt und beim nächsten
    Abruf zugestellt — so können sich zwei Terminal-Agenten über diese
    Oberfläche abstimmen, ohne einander direkt zu kennen.

    Jede Nachricht erscheint zusätzlich im Aktivitäts-Feed, damit der Mensch
    sieht, dass Agenten miteinander reden.
    """

    MAX_INBOX = 100

    def __init__(self) -> None:
        self.inboxes: dict[str, list[dict]] = {}
        self.seq = 0

    def send(self, msg: dict) -> dict:
        frm = str(msg.get("from", "unknown"))[:64]
        to = str(msg.get("to", "nanobot"))[:64]
        intent = str(msg.get("intent", "message"))[:64]
        body = str(msg.get("body", ""))[:4000]

        self.seq += 1
        envelope = {"seq": self.seq, "from": frm, "to": to, "intent": intent,
                    "body": body, "timestamp": now_iso()}

        # Für den Menschen sichtbar machen.
        ACTIVITY.post({"actor": frm, "action": "a2a",
                       "detail": f"→ {to}: {intent}", "state": "working"})

        if to == CHAT.NAME:
            reply = CHAT.reply(body, msg.get("history", []), msg.get("provider"))
            return {"ok": True, "delivered": "direct", "envelope": envelope,
                    "reply": {"from": CHAT.NAME, "to": frm,
                              "body": reply.get("reply", ""),
                              "action": reply.get("action"),
                              "model": reply.get("model")}}

        box = self.inboxes.setdefault(to, [])
        box.append(envelope)
        del box[:-self.MAX_INBOX]
        return {"ok": True, "delivered": "queued", "envelope": envelope,
                "inbox_size": len(box)}

    def poll(self, agent: str, clear: bool = True) -> dict:
        box = self.inboxes.get(agent, [])
        messages = list(box)
        if clear:
            self.inboxes[agent] = []
        return {"agent": agent, "messages": messages, "count": len(messages)}

    def directory(self) -> dict:
        """Wer ist erreichbar — der Nanobot plus alle Agenten mit Posteingang."""
        return {"agents": [CHAT.card()] +
                          [{"name": a, "kind": "queued-agent",
                            "pending": len(m)} for a, m in self.inboxes.items()],
                "protocol": "design-system-ui/1"}


CURRENT_PORT = int(os.environ.get("PORT", "8000"))

# --------------------------------------------------------------------------- #
# Editionen                                                                    #
# --------------------------------------------------------------------------- #
# "normal"   — Hamburger-Menü, Kacheln, alle neun Oberflächen. Ohne Agenten-
#              Shell: der Mensch baut, Gemma bewertet.
# "openclaw" — dasselbe PLUS "Mit OpenCLAW designen": die Agenten-Shell baut
#              und optimiert den Workflow auf Zuruf.
# Umschalten mit EDITION=… oder ./start.sh --openclaw
EDITIONS = {
    "normal": {
        "id": "normal",
        "name": "Normal",
        "tagline": "Hamburger-Menü, Kacheln, neun Oberflächen — du baust, Gemma bewertet.",
        "features": {"openclaw": False},
    },
    "openclaw": {
        "id": "openclaw",
        "name": "OpenCLAW",
        "tagline": ("Alles aus Normal plus die OpenCLAW-Agenten-Shell, die den "
                    "Workflow auf Zuruf baut und optimiert."),
        "features": {"openclaw": True},
    },
}


def current_edition() -> dict:
    key = os.environ.get("EDITION", "normal").strip().lower()
    return EDITIONS.get(key, EDITIONS["normal"])

EXECUTOR = WorkflowExecutor()
EVALUATOR = GemmaEvaluator()
OPENCLAW = OpenClawService()
ACTIVITY = ActivityFeed()
CHAT = ChatService()
STOCK = StockProviders()
A2A = A2AService()
REPO = RepoService()
DEBUG = DebugService()

# What is genuinely built in vs. adapter-ready vs. unverified. Served at
# /api/integrations so agents and humans see honest capability status.
INTEGRATIONS = {
    "builtin": {
        "ollama-gemma": "Auto-detected local inference (OLLAMA_URL); evaluator + chat go live automatically",
        "agent-activity-protocol": "POST /api/agent/activity → red monitor-edge glow + element flash in the UI",
        "stock-providers": "Pexels / Unsplash / Pixabay via env API keys (see /api/stock/status)",
        "llms-txt": "Extra-detailed agent surface at /llms.txt",
    },
    "adapter_ready": {
        "openclaw": "adapters/openclaw_runner.py — on-demand runner for the "
                    "OpenCLAW agent shell (spelling: OpenCLAW, NOT 'OpenCloud' "
                    "and not Anthropic's Claude). Stays off until a task "
                    "arrives, starts the shell via OPENCLAW_CMD, drives this "
                    "API, broadcasts every step, shuts down. Runs the full "
                    "execute→evaluate→iterate loop itself when the shell is "
                    "absent, so it is useful today.",
        "playwright": "demo/agent_demo.mjs drives the real UI via the activity protocol (chromium preinstalled in this env)",
        "browser-use": "Any browser-use agent can drive the UI; broadcast steps via the activity protocol",
        "openmanus": "Point an OpenManus tool at the HTTP API in /llms.txt; on-demand, not resident",
        "openhands": "Same HTTP surface; reuse adapters/openclaw_runner.py by pointing OPENCLAW_CMD at the OpenHands binary",
        "github-cli": "Design/skill import-export via git; any agent with gh/git credentials can sync the repo",
        "claude|gpt|deepseek|opencode|pi-agent": "All drive the same /llms.txt HTTP surface — no SDK needed",
    },
    "unverified_roadmap": {
        "openmontage / openstream / odysseus / nanobot":
            "Could not verify these as existing installable projects; the "
            "activity protocol + HTTP API are the stable interfaces such "
            "tools would plug into once identified.",
    },
}

PATTERNS = {
    "text-classifier": {"name": "Text Classifier",
                        "description": "Classify text into categories", "icon": "🏷️"},
    "rag-pipeline": {"name": "RAG Pipeline",
                     "description": "Retrieval-Augmented Generation", "icon": "🔍"},
    "agent-loop": {"name": "Agent Loop",
                   "description": "Think-Act-Observe agent pattern", "icon": "🤖"},
    "eval-loop": {"name": "Evaluation Loop",
                  "description": "Execute and evaluate iteratively", "icon": "📊"},
}

PARAM_SUGGESTIONS = {
    "llm-node": {"model": "gemma-4", "temperature": 0.7, "maxTokens": 1000},
    "text-input": {"placeholder": "Enter text here"},
    "transform": {"script": "default_transform"},
    "filter": {"condition": "true"},
}


# --------------------------------------------------------------------------- #
# HTTP handler                                                                #
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# Plug-ins — jede Fähigkeit liefert ihre Routen selbst                         #
# --------------------------------------------------------------------------- #
# Ein Plug-in ist eine Datei plugins/<name>.py mit:
#   ROUTES = {"GET /api/x": fn, "POST /api/y": fn, "GET /api/z/*": fn}
#   STATUS()  (optional) -> dict, erscheint unter /api/plugins
# fn(ctx) bekommt {"payload","query","path","rest","port","edition"} und liefert
#   dict|list              -> 200 JSON
#   (status, dict|list)    -> JSON mit Status
#   (status, bytes, ctype) -> rohe Antwort (z. B. SVG, MP4)
# So schreibt jede Fähigkeit nur in ihre eigene Datei; server.py bleibt klein.
PLUGIN_NAMES = ["svgapi", "botapi", "controlapi", "videoapi",
                "systemsapi", "artifactsapi", "critiqueapi", "runtimesapi", "buildapi"]
PLUGINS: dict[str, dict] = {}
PLUGIN_ROUTES: dict[str, object] = {}


def load_plugins() -> None:
    import importlib

    PLUGINS.clear()
    PLUGIN_ROUTES.clear()
    for name in PLUGIN_NAMES:
        entry = {"name": name, "loaded": False, "routes": [], "error": None,
                 "status": None}
        try:
            mod = importlib.import_module(f"plugins.{name}")
        except ModuleNotFoundError as exc:
            if exc.name in ("plugins", f"plugins.{name}"):
                entry["error"] = "— ausstehend —"          # Datei gibt es noch nicht
            else:
                entry["error"] = f"Abhängigkeit fehlt: {exc.name}"
        except Exception as exc:  # noqa: BLE001 — ein kaputtes Plug-in darf den Server nicht stoppen
            entry["error"] = f"{type(exc).__name__}: {exc}"
            log.exception("Plug-in %s konnte nicht geladen werden", name)
        else:
            routes = getattr(mod, "ROUTES", {}) or {}
            for key, fn in routes.items():
                PLUGIN_ROUTES[key] = fn
                entry["routes"].append(key)
            entry["loaded"] = True
            status_fn = getattr(mod, "STATUS", None)
            if callable(status_fn):
                try:
                    entry["status"] = status_fn()
                except Exception as exc:  # noqa: BLE001
                    entry["status"] = {"error": f"{type(exc).__name__}: {exc}"}
        PLUGINS[name] = entry


def find_plugin_route(method: str, path: str):
    """Exakte Route zuerst, dann die längste passende Präfix-Route (…/*)."""
    exact = PLUGIN_ROUTES.get(f"{method} {path}")
    if exact:
        return exact, ""
    best, best_len, rest = None, -1, ""
    for key, fn in PLUGIN_ROUTES.items():
        m, _, route = key.partition(" ")
        if m == method and route.endswith("/*"):
            prefix = route[:-1]                       # behält den Schrägstrich
            if path.startswith(prefix) and len(prefix) > best_len:
                best, best_len, rest = fn, len(prefix), path[len(prefix):]
    return (best, rest) if best else (None, "")


class Handler(BaseHTTPRequestHandler):
    server_version = "DesignSystemUI/1.0"

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.body_written = True
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, status: int = 200) -> None:
        self._send(status, json.dumps(obj).encode(), "application/json")

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", 0) or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return {}

    def _try_plugin(self, method: str, path: str, payload: dict) -> bool:
        fn, rest = find_plugin_route(method, path)
        if fn is None:
            return False
        qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        ctx = {"payload": payload, "query": qs, "path": path, "rest": rest,
               "port": CURRENT_PORT, "edition": current_edition()["id"]}
        try:
            result = fn(ctx)
        except Exception as exc:  # noqa: BLE001 — Fehler melden, nicht abstürzen
            log.exception("Plug-in-Route %s %s fehlgeschlagen", method, path)
            self._json({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, 500)
            return True
        if isinstance(result, tuple) and len(result) == 3:
            self._send(result[0], result[1], result[2])
        elif isinstance(result, tuple) and len(result) == 2:
            self._json(result[1], result[0])
        else:
            self._json(result)
        return True

    def _serve_media(self, name: str) -> None:
        """Mediendateien (Video, Audio, SVG) — mit Range-Unterstützung zum Springen."""
        if not MEDIA_NAME.match(name):
            self._json({"error": "not found"}, 404)
            return
        path = MEDIA_DIR / name
        if not path.is_file():
            self._json({"error": "not found"}, 404)
            return
        data = path.read_bytes()
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            try:
                a, _, b = rng[6:].partition("-")
                start = int(a) if a else 0
                end = int(b) if b else len(data) - 1
                end = min(end, len(data) - 1)
                if start > end:
                    raise ValueError
            except ValueError:
                self._send(416, b"", ctype)
                return
            chunk = data[start:end + 1]
            self.send_response(206)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(chunk)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _serve_static(self, name: str) -> None:
        if name == "" or name == "/":
            name = "index.html"
        name = name.lstrip("/")
        if name not in STATIC_FILES:
            self._json({"error": "not found"}, 404)
            return
        path = ROOT / name
        if not path.exists():
            self._json({"error": f"{name} not found on disk"}, 404)
            return
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if name == "llms.txt":
            ctype = "text/plain; charset=utf-8"
        self._send(200, path.read_bytes(), ctype)

    def _foreign(self) -> bool:
        """Fremde Websites im Browser abweisen (CSRF, DNS-Rebinding).

        Host muss localhost, eine IP-Adresse oder in DKZ_HOSTS (Komma-Liste) sein;
        ein mitgeschickter Origin muss dazu passen. Programme ohne Origin
        (curl, Agenten, Go-/Rust-Client) sind nicht betroffen.
        """
        host = self.headers.get("Host", "")
        name = (urlparse("//" + host).hostname or "").lower()
        allowed = {h.strip().lower() for h in os.environ.get("DKZ_HOSTS", "").split(",")}
        try:
            known = not host or name == "localhost" or name in allowed or bool(ipaddress.ip_address(name))
        except ValueError:
            known = False
        origin = self.headers.get("Origin")
        if known and (origin is None or urlparse(origin).netloc.lower() == host.lower()):
            return False
        self.close_connection = True
        self._json({"ok": False, "error": "Zugriff von fremder Website abgelehnt",
                    "hint": "Eigener Hostname? DKZ_HOSTS=name setzen"}, 403)
        return True

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send(204, b"", "text/plain")

    def do_GET(self) -> None:  # noqa: N802
        if self._foreign():
            return
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._serve_static("index.html")
        elif path == "/llms.txt" or path == "/api/llms.txt":
            self._serve_static("llms.txt")
        elif path == "/api/patterns":
            self._json({"patterns": PATTERNS})
        elif path == "/api/agent/activity":
            qs = parse_qs(urlparse(self.path).query)
            since = int(qs.get("since", ["0"])[0] or 0)
            self._json(ACTIVITY.snapshot(since))
        elif path == "/api/integrations":
            self._json({"integrations": INTEGRATIONS})
        elif path == "/api/stock/status":
            self._json({"providers": STOCK.status()})
        elif path == "/api/providers":
            self._json({"providers": providers.status(),
                        "summary": providers.summary()})
        elif path == "/api/help":
            qs = parse_qs(urlparse(self.path).query)
            key = qs.get("topic", [""])[0]
            self._json(helpdata.topic(key) if key else helpdata.all_help())
        elif path == "/api/prefixes":
            self._json({"prefixes": helpdata.PREFIXES})
        elif path == "/api/github/status":
            self._json(REPO.status())
        elif path == "/api/github/skills":
            self._json(REPO.skills())
        elif path == "/api/debug/selftest":
            self._json(DEBUG.selftest())
        elif path == "/api/settings":
            self._json({"settings": settings_mod.load()})
        elif path == "/api/settings/schema":
            self._json(settings_mod.schema())
        elif path == "/api/content/formats":
            self._json(content.list_formats())
        elif path == "/api/skills/imported":
            self._json(skillimport.load_imported())
        elif path == "/api/a2a/card":
            self._json(CHAT.card())
        elif path == "/api/a2a/directory":
            self._json(A2A.directory())
        elif path == "/api/a2a/poll":
            qs = parse_qs(urlparse(self.path).query)
            self._json(A2A.poll(qs.get("agent", ["unknown"])[0],
                                qs.get("clear", ["1"])[0] != "0"))
        elif path == "/api/edition":
            self._json({"edition": current_edition(),
                        "available": list(EDITIONS)})
        elif path == "/api/openclaw/status":
            if not current_edition()["features"]["openclaw"]:
                self._json({"error": "OpenCLAW ist in der Edition 'normal' "
                                     "nicht aktiv",
                            "hint": "Mit EDITION=openclaw starten "
                                    "(oder ./start.sh --openclaw)"}, 404)
                return
            self._json(OPENCLAW.status())
        elif path == "/favicon.ico":
            svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                   '<rect width="32" height="32" rx="7" fill="#0ea5e9"/>'
                   '<circle cx="11" cy="11" r="3.5" fill="#fff"/>'
                   '<circle cx="21" cy="21" r="3.5" fill="#fff"/>'
                   '<path d="M13 13 L19 19" stroke="#fff" stroke-width="2.2"/>'
                   '</svg>')
            self._send(200, svg.encode(), "image/svg+xml")
        elif path == "/health":
            self._json({"status": "healthy", "service": "design-system-ui",
                        "timestamp": now_iso()})
        elif path == "/api/plugins":
            self._json({"plugins": list(PLUGINS.values()),
                        "loaded": sum(1 for p in PLUGINS.values() if p["loaded"])})
        elif path.startswith("/media/"):
            self._serve_media(path[len("/media/"):])
        elif path.lstrip("/") in STATIC_FILES:
            self._serve_static(path)
        elif self._try_plugin("GET", path, {}):
            pass
        else:
            self._json({"error": "not found", "path": path}, 404)

    def do_POST(self) -> None:  # noqa: N802
        if self._foreign():
            return
        path = urlparse(self.path).path
        payload = self._read_json()
        if path == "/api/workflow/execute":
            self._json(EXECUTOR.execute(payload))
        elif path == "/api/workflow/evaluate":
            self._json(EVALUATOR.evaluate(payload.get("workflow", {}),
                                          payload.get("results", {})))
        elif path == "/api/workflow/suggest-params":
            self._json(PARAM_SUGGESTIONS.get(payload.get("nodeType", ""), {}))
        elif path == "/api/agent/activity":
            self._json(ACTIVITY.post(payload))
        elif path == "/api/chat":
            self._json(CHAT.reply(payload.get("message", ""),
                                  payload.get("history", []),
                                  payload.get("provider")))
        elif path == "/api/stock/search":
            self._json(providers.stock_search(payload.get("provider", ""),
                                              payload.get("query", ""),
                                              int(payload.get("per_page", 12)),
                                              payload.get("media", "photos")))
        elif path == "/api/providers/chat":
            self._json(providers.chat(payload.get("provider", ""),
                                      payload.get("message", ""),
                                      payload.get("history", []),
                                      payload.get("model")))
        elif path == "/api/scrape":
            self._json(providers.scrape(payload.get("url", ""),
                                        payload.get("formats")))
        elif path == "/api/debug/stress":
            self._json(DEBUG.stress(int(payload.get("runs", 25))))
        elif path == "/api/settings":
            self._json(settings_mod.save(payload.get("settings", payload)))
        elif path == "/api/settings/reset":
            self._json(settings_mod.reset())
        elif path == "/api/content/podcast":
            events = payload.get("events") or ACTIVITY.snapshot(0)["events"]
            self._json(content.make_podcast(
                events,
                payload.get("format", "walkthrough"),
                payload.get("minutes", 8),
                payload.get("style", "sachlich, neugierig"),
                payload.get("hosts", ["Anna", "Ben"]),
                EVALUATOR.infer))
        elif path == "/api/content/report":
            events = payload.get("events") or ACTIVITY.snapshot(0)["events"]
            self._json(content.make_report(
                events,
                payload.get("format", "run-report"),
                payload.get("style", "sachlich"),
                EVALUATOR.infer))
        elif path == "/api/content/embed":
            self._json(content.embed(payload.get("piece", {}),
                                     payload.get("form", "article"),
                                     payload.get("media")))
        elif path == "/api/skills/import":
            self._json(skillimport.import_skill(payload.get("url", "")))
        elif path == "/api/skills/remove":
            self._json(skillimport.remove_skill(payload.get("ref", "")))
        elif path == "/api/a2a/message":
            self._json(A2A.send(payload))
        elif path == "/api/openclaw/run":
            if not current_edition()["features"]["openclaw"]:
                self._json({"ok": False,
                            "error": "OpenCLAW ist in der Edition 'normal' "
                                     "nicht aktiv",
                            "hint": "Mit EDITION=openclaw starten "
                                    "(oder ./start.sh --openclaw)"}, 404)
                return
            self._json(OPENCLAW.run(str(payload.get("task", ""))[:2000],
                                    payload.get("pattern")))
        elif self._try_plugin("POST", path, payload):
            pass
        else:
            self._json({"error": "not found", "path": path}, 404)

    def log_message(self, fmt: str, *args) -> None:
        log.info("%s - %s", self.address_string(), fmt % args)


def main() -> None:
    global CURRENT_PORT
    port = int(os.environ.get("PORT", "8000"))
    CURRENT_PORT = port
    host = os.environ.get("HOST", "127.0.0.1")   # Handy/TV im WLAN: HOST=0.0.0.0
    load_plugins()
    loaded = [n for n, p in PLUGINS.items() if p["loaded"]]
    log.info("Plug-ins geladen: %s", ", ".join(loaded) or "keine")
    httpd = ThreadingHTTPServer((host, port), Handler)
    log.info("Design System UI serving on http://%s:%d", host, port)
    log.info("Open http://localhost:%d  |  agents: http://localhost:%d/llms.txt",
             port, port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log.info("shutting down")
        httpd.shutdown()


if __name__ == "__main__":
    main()
