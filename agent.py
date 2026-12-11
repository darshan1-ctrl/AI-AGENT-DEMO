"""Campus Event & Fest Planner Agent.

A true AI agent for college students planning multi-event campus fests or club
workshop series under time, budget, and venue constraints.

The agent:
  1. Plans & reasons step-by-step before acting ([PLAN], [REASONING] logs)
  2. Executes tools from tools.py: build_schedule, estimate_budget, export_plan
  3. Logs every stage visibly for judges:
     [PLAN] -> [REASONING] -> [TOOL CALL] -> [TOOL OUTPUT] -> [FINAL ANSWER]
  4. Guards against infinite loops with a max-iteration cap (default 6 steps)
  5. Exposes a clean run_agent(user_query: str) -> dict for main.py to import

Optional: uses the Anthropic API (ANTHROPIC_API_KEY in .env) for LLM-based
planning/reasoning. Falls back to deterministic rule-based reasoning when the
API key or the `anthropic` package is unavailable, so the agent never crashes
on missing credentials. Missing/vague budget, headcount, or days are replaced
with clearly-stated default assumptions instead of fabricated quotes.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Optional dependencies (degraded gracefully when unavailable)
# ---------------------------------------------------------------------------

try:
    from dotenv import load_dotenv  # type: ignore
    _DOTENV_AVAILABLE = True
except Exception:  # pragma: no cover - dependency may be missing
    _DOTENV_AVAILABLE = False

try:
    import anthropic  # type: ignore
    _ANTHROPIC_AVAILABLE = True
except Exception:  # pragma: no cover - dependency may be missing
    _ANTHROPIC_AVAILABLE = False

# ---------------------------------------------------------------------------
# Tool imports (tools.py lives alongside this file)
# ---------------------------------------------------------------------------

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from tools import build_schedule, estimate_budget, export_plan  # type: ignore


MAX_STEPS = int(os.getenv("AGENT_MAX_STEPS", "6"))

TOOL_REGISTRY: Dict[str, Callable[..., str]] = {
    "build_schedule": build_schedule,
    "estimate_budget": estimate_budget,
    "export_plan": export_plan,
}


# ---------------------------------------------------------------------------
# Environment loading
# ---------------------------------------------------------------------------

def _load_env() -> None:
    """Load API credentials from .env using python-dotenv (with manual fallback)."""
    env_path = os.path.join(_HERE, ".env")
    if _DOTENV_AVAILABLE:
        load_dotenv(dotenv_path=env_path, override=False)
    else:
        # Manual .env parser fallback (no external dependency required).
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as f:
                for raw in f:
                    line = raw.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, _, value = line.partition("=")
                    key = key.strip()
                    value = value.strip().strip('"').strip("'")
                    if key and key not in os.environ:
                        os.environ[key] = value


# ---------------------------------------------------------------------------
# Staged logging (judge-visible console output)
# ---------------------------------------------------------------------------

class _Logger:
    """Collects and prints staged agent logs."""

    def __init__(self) -> None:
        self.entries: List[Dict[str, str]] = []

    def log(self, stage: str, message: str) -> None:
        entry = {"stage": stage, "message": message}
        self.entries.append(entry)
        # Windows consoles (cp1252) cannot encode symbols like ₹; replace rather
        # than crash so the agent never dies on a log line.
        safe = message.encode("ascii", errors="replace").decode("ascii")
        print(f"[{stage}] {safe}")

    def plan(self, message: str) -> None:
        self.log("PLAN", message)

    def reasoning(self, message: str) -> None:
        self.log("REASONING", message)

    def tool_call(self, message: str) -> None:
        self.log("TOOL CALL", message)

    def tool_output(self, message: str) -> None:
        self.log("TOOL OUTPUT", message)

    def final_answer(self, message: str) -> None:
        self.log("FINAL ANSWER", message)


# ---------------------------------------------------------------------------
# Entity extraction (rule-based fallback, no LLM required)
# ---------------------------------------------------------------------------

_NUMBER_RE = re.compile(r"(\d[\d,]*)")
_CURRENCY_RE = re.compile(
    r"₹\s*(\d[\d,]*)|rs\.?\s*(\d[\d,]*)|inr\s*(\d[\d,]*)|(\d[\d,]*)\s*rupees?",
    re.IGNORECASE,
)


def _extract_int(text: str, keywords: Tuple[str, ...], default: int) -> int:
    """Find the first integer appearing near any of the given keywords."""
    lowered = text.lower()
    for kw in keywords:
        idx = lowered.find(kw)
        if idx == -1:
            continue
        window = lowered[max(0, idx - 40): idx + 60]
        m = _NUMBER_RE.search(window)
        if m:
            try:
                return int(m.group(1).replace(",", ""))
            except ValueError:
                pass
    return default


def _extract_budget(text: str) -> Optional[float]:
    lowered = text.lower()
    m = _CURRENCY_RE.search(lowered)
    if m:
        for group in m.groups():
            if group:
                try:
                    return float(group.replace(",", ""))
                except ValueError:
                    pass
    for kw in ("budget of", "budget:", "budget is", "total budget"):
        idx = lowered.find(kw)
        if idx != -1:
            window = lowered[idx: idx + 40]
            nm = _NUMBER_RE.search(window)
            if nm:
                try:
                    return float(nm.group(1).replace(",", ""))
                except ValueError:
                    pass
    return None


def _extract_event_type(text: str) -> str:
    lowered = text.lower()
    candidates = [
        ("coding and ai workshop", "coding and ai workshop"),
        ("ai workshop", "ai workshop"),
        ("coding workshop", "coding workshop"),
        ("club workshop", "club workshop"),
        ("workshop", "workshop"),
        ("hackathon", "hackathon"),
        ("seminar", "seminar"),
        ("conference", "conference"),
        ("fest", "fest"),
        ("festival", "fest"),
    ]
    for kw, label in candidates:
        if kw in lowered:
            return label
    return "workshop"


def _extract_days(text: str, default: int) -> int:
    lowered = text.lower()
    m = re.search(r"(\d+)\s*-?\s*day", lowered)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            pass
    return default


def _extract_attendees(text: str, default: int) -> int:
    return _extract_int(text, ("student", "attendee", "participant", "people"), default)


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------

class CampusEventPlannerAgent:
    def __init__(self, max_steps: int = MAX_STEPS) -> None:
        _load_env()
        self.max_steps = max_steps
        self.steps = 0
        self.logger = _Logger()
        self.tool_results: List[Dict[str, Any]] = []
        self.plan_steps: List[str] = []
        self.final_answer: Optional[str] = None
        self._llm_client = None
        self._init_llm()

    # -- LLM setup ---------------------------------------------------------

    def _init_llm(self) -> None:
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if _ANTHROPIC_AVAILABLE and api_key:
            try:
                self._llm_client = anthropic.Anthropic(api_key=api_key)
            except Exception:
                self._llm_client = None

    def _llm_complete(self, system: str, user: str) -> Optional[str]:
        if not self._llm_client:
            return None
        try:
            resp = self._llm_client.messages.create(
                model=os.getenv("ANTHROPIC_MODEL", "claude-3-haiku-20240307"),
                max_tokens=700,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
            if resp.content:
                return resp.content[0].text
        except Exception:
            pass
        return None

    # -- Planning (step 1, always before tool calls) -----------------------

    def _make_plan(self, user_query: str, entities: Dict[str, Any]) -> List[str]:
        """Generate a short step-by-step plan (LLM preferred, rule-based fallback)."""
        prompt = (
            "You are a campus event planner agent. Given the user request and extracted "
            "entities, produce a short numbered step-by-step plan (3-5 steps) of what "
            "tools to call and in what order. Use exactly these tool names: "
            "build_schedule, estimate_budget, export_plan. Keep it concise.\n\n"
            f"USER REQUEST: {user_query}\n"
            f"ENTITIES: {json.dumps(entities, ensure_ascii=False)}\n"
        )
        system = "You are a helpful planning assistant. Output only the numbered plan, nothing else."
        text = self._llm_complete(system, prompt)
        if text:
            steps = [
                line.strip()
                for line in text.splitlines()
                if line.strip() and line.strip()[0].isdigit()
            ]
            if steps:
                return steps[:6]
        # Rule-based fallback plan.
        steps: List[str] = []
        steps.append(
            "Call build_schedule with event_type, attendee_count, and days to build a "
            "day-by-day schedule with time slots and buffer windows."
        )
        steps.append(
            "Call estimate_budget with attendee_count, budget, days, and event_type to "
            "estimate costs and build a preparation checklist."
        )
        steps.append(
            "Call export_plan with the schedule and budget results to save the complete "
            "plan into outputs/."
        )
        return steps

    # -- Reasoning + tool execution (one iteration) ------------------------

    def _reason_and_act(self, user_query: str, entities: Dict[str, Any]) -> bool:
        """Single agent iteration. Returns True when the plan is complete."""
        self.steps += 1
        if self.steps > self.max_steps:
            self.logger.reasoning(f"Max steps ({self.max_steps}) reached. Stopping.")
            return True

        have_schedule = any(r["tool"] == "build_schedule" for r in self.tool_results)
        have_budget = any(r["tool"] == "estimate_budget" for r in self.tool_results)
        have_export = any(r["tool"] == "export_plan" for r in self.tool_results)

        if not have_schedule:
            self.logger.reasoning(
                "Schedule not yet built. Next: call build_schedule with "
                f"event_type={entities.get('event_type')}, "
                f"attendee_count={entities.get('attendee_count')}, days={entities.get('days')}."
            )
            self._call_tool("build_schedule", {
                "event_type": entities.get("event_type", "workshop"),
                "attendee_count": entities.get("attendee_count"),
                "days": entities.get("days"),
            })
            return False

        if not have_budget:
            self.logger.reasoning(
                "Schedule built. Next: call estimate_budget with attendee_count, budget, "
                f"days={entities.get('days')}, event_type={entities.get('event_type')}."
            )
            self._call_tool("estimate_budget", {
                "attendee_count": entities.get("attendee_count"),
                "budget": entities.get("budget"),
                "days": entities.get("days"),
                "event_type": entities.get("event_type", "workshop"),
            })
            return False

        if not have_export:
            self.logger.reasoning(
                "Schedule and budget ready. Next: call export_plan to save the complete "
                "plan into outputs/."
            )
            sched_result = next(r["output"] for r in self.tool_results if r["tool"] == "build_schedule")
            budg_result = next(r["output"] for r in self.tool_results if r["tool"] == "estimate_budget")
            self._call_tool("export_plan", {
                "schedule_json": sched_result,
                "budget_json": budg_result,
            })
            return False

        self.logger.reasoning("All required tools have been called. Plan is complete.")
        return True

    def _call_tool(self, name: str, args: Dict[str, Any]) -> None:
        self.logger.tool_call(f"{name}({json.dumps(args, ensure_ascii=False)})")
        try:
            fn = TOOL_REGISTRY[name]
            output = fn(**args)
        except Exception as exc:  # pragma: no cover - defensive catch-all
            output = json.dumps(
                {"error": f"Agent tool call failed: {type(exc).__name__}: {exc}"},
                ensure_ascii=False,
            )
        summary = output[:400] + ("...(truncated)" if len(output) > 400 else "")
        self.logger.tool_output(summary)
        self.tool_results.append({"tool": name, "args": args, "output": output})

    # -- Final answer ------------------------------------------------------

    def _build_final_answer(self, user_query: str, entities: Dict[str, Any]) -> str:
        budg = next((r for r in self.tool_results if r["tool"] == "estimate_budget"), None)
        expo = next((r for r in self.tool_results if r["tool"] == "export_plan"), None)

        lines: List[str] = []
        lines.append("CAMPUS EVENT & FEST PLAN - AGENT RESULT")
        lines.append("=" * 60)
        lines.append("")
        lines.append(f"User request: {user_query}")
        lines.append(f"Entities extracted: {json.dumps(entities, ensure_ascii=False)}")
        lines.append("")
        if budg and "error" not in budg["output"]:
            try:
                bj = json.loads(budg["output"])
                lines.append(f"Total budget: ₹{bj.get('total_budget_inr')} (per day: ₹{bj.get('per_day_budget_inr')})")
                lines.append(f"Attendees: {bj.get('attendee_count')} | Days: {bj.get('days')}")
                if bj.get("assumptions"):
                    lines.append(f"Assumptions: {bj['assumptions'].get('note', '')}")
            except Exception:
                pass
        lines.append("")
        if expo:
            lines.append(expo["output"])
        else:
            lines.append("Plan was not exported (incomplete or max steps reached).")
        lines.append("")
        lines.append("Tools called: " + ", ".join(r["tool"] for r in self.tool_results))
        lines.append(f"Steps taken: {self.steps} / {self.max_steps}")
        return "\n".join(lines)

    # -- Public API --------------------------------------------------------

    def run(self, user_query: str) -> Dict[str, Any]:
        """Execute the agent on a user query. Returns a result dict."""
        self.logger.plan("Analyzing user request and extracting entities...")
        entities = {
            "event_type": _extract_event_type(user_query),
            "attendee_count": _extract_attendees(user_query, 100),
            "days": _extract_days(user_query, 2),
            "budget": _extract_budget(user_query),
        }
        self.logger.plan(f"Extracted entities: {json.dumps(entities, ensure_ascii=False)}")

        missing = []
        lowered = user_query.lower()
        if entities["budget"] is None and ("budget" not in lowered or "₹" not in user_query):
            missing.append("budget")
        self.logger.reasoning(
            f"Event: {entities['event_type']}, attendees: {entities['attendee_count']}, "
            f"days: {entities['days']}, budget: {entities['budget']}. "
            + ("Missing inputs: " + ", ".join(missing) if missing else "All key inputs present.")
            + (" Defaults will be applied for anything missing." if missing else "")
        )

        self.plan_steps = self._make_plan(user_query, entities)
        self.logger.plan("Step-by-step plan:")
        for i, step in enumerate(self.plan_steps, 1):
            self.logger.plan(f"  {i}. {step}")

        self.logger.reasoning("Executing plan step by step...")
        done = False
        while not done and self.steps < self.max_steps:
            done = self._reason_and_act(user_query, entities)

        self.final_answer = self._build_final_answer(user_query, entities)
        self.logger.final_answer(self.final_answer)

        return {
            "final_answer": self.final_answer,
            "entities": entities,
            "plan": self.plan_steps,
            "steps_taken": self.steps,
            "max_steps": self.max_steps,
            "logs": self.logger.entries,
            "tool_results": self.tool_results,
        }


# ---------------------------------------------------------------------------
# Public entry point for main.py
# ---------------------------------------------------------------------------

def run_agent(user_query: str) -> Dict[str, Any]:
    """Clean entry point for main.py.

    Args:
        user_query: The user's event planning request (free text).

    Returns:
        A dict with final_answer, entities, plan, steps_taken, max_steps,
        logs, and tool_results.
    """
    agent = CampusEventPlannerAgent()
    return agent.run(user_query)


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    sample = (
        "We are planning a 2-day coding and AI workshop fest for 120 students "
        "with a ₹15,000 budget. Create a schedule, prep checklist, and budget "
        "split, and save it to a file."
    )
    result = run_agent(sample)
    print("\n" + "=" * 60)
    print("FINAL ANSWER SUMMARY")
    print("=" * 60)
    print(result["final_answer"].encode("ascii", errors="replace").decode("ascii"))
