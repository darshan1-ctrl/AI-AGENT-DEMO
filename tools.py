"""Campus Event & Fest Planner Agent tools.

Three self-contained, dependency-light tool functions:

1. build_schedule   - day-by-day session schedule with time slots + buffers
2. estimate_budget  - resource/budget split + preparation checklist
3. export_plan      - writes the full plan into outputs/

Each function has type hints, a docstring stating when to call it,
try/except handling (never crashes on bad input), and returns a clear
string/JSON result.
"""

from __future__ import annotations

import json
import os
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Union


# ---------------------------------------------------------------------------
# Default assumptions (used when inputs are missing or vague).
# ---------------------------------------------------------------------------

DEFAULT_DAYS = 2
DEFAULT_ATTENDEES = 100
DEFAULT_BUDGET_INR = 10000.0


def _coerce_int(value: Optional[Union[int, float, str]], default: int) -> int:
    """Best-effort int coercion; returns default on any failure."""
    try:
        if value is None or value == "":
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def _coerce_float(value: Optional[Union[int, float, str]], default: float) -> float:
    """Best-effort float coercion; returns default on any failure."""
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _today_iso() -> str:
    return date.today().isoformat()


# ---------------------------------------------------------------------------
# Tool 1: build_schedule
# ---------------------------------------------------------------------------

def build_schedule(
    event_type: str = "workshop",
    attendee_count: Optional[Union[int, float, str]] = None,
    days: Optional[Union[int, float, str]] = None,
    start_date: Optional[str] = None,
) -> str:
    """Build a day-by-day event/session schedule with time slots and buffers.

    When to call:
        Use this after the request's scope is known (event type, expected
        headcount, number of days). It produces the timetable portion of the
        plan. Call before estimate_budget so the schedule can inform costing.

    Args:
        event_type: Kind of event (e.g. "coding workshop", "AI fest").
        attendee_count: Expected number of attendees. Defaults to 100.
        days: Number of event days. Defaults to 2.
        start_date: ISO date string (YYYY-MM-DD). Defaults to today.

    Returns:
        A JSON string describing the full schedule: per-day date, sessions
        with time slots, titles, durations, and buffer windows between them.
        On error returns a JSON string with an "error" key.
    """
    try:
        n_days = _coerce_int(days, DEFAULT_DAYS)
        if n_days < 1:
            n_days = DEFAULT_DAYS
        attendees = _coerce_int(attendee_count, DEFAULT_ATTENDEES)
        if attendees < 1:
            attendees = DEFAULT_ATTENDEES

        if start_date:
            try:
                start = date.fromisoformat(start_date)
            except ValueError:
                start = date.today()
        else:
            start = date.today()

        # Standard daily template (9:00 -> 17:00 with lunch + buffers).
        daily_template: List[Dict[str, Any]] = [
            {
                "time": "09:00 - 09:30",
                "session": "Registration & welcome",
                "duration_min": 30,
                "buffer_after_min": 15,
            },
            {
                "time": "09:45 - 11:15",
                "session": f"Session 1: {event_type} fundamentals",
                "duration_min": 90,
                "buffer_after_min": 15,
            },
            {
                "time": "11:30 - 12:30",
                "session": "Hands-on lab / breakout activity",
                "duration_min": 60,
                "buffer_after_min": 60,  # lunch buffer
            },
            {
                "time": "13:30 - 14:45",
                "session": f"Session 2: applied {event_type}",
                "duration_min": 75,
                "buffer_after_min": 15,
            },
            {
                "time": "15:00 - 16:00",
                "session": "Project work / mini-hack",
                "duration_min": 60,
                "buffer_after_min": 15,
            },
            {
                "time": "16:15 - 17:00",
                "session": "Showcase, feedback & wrap-up",
                "duration_min": 45,
                "buffer_after_min": 0,
            },
        ]

        schedule: Dict[str, Any] = {
            "event_type": event_type,
            "attendee_count": attendees,
            "days": n_days,
            "assumptions": {
                "daily_hours": "09:00 - 17:00",
                "note": "Buffer windows included between every session.",
            },
            "days_schedule": [],
        }

        for i in range(n_days):
            current_day = start + timedelta(days=i)
            day_entry: Dict[str, Any] = {
                "day": i + 1,
                "date": current_day.isoformat(),
                "sessions": [],
            }
            for slot in daily_template:
                day_entry["sessions"].append(
                    {
                        "time": slot["time"],
                        "session": slot["session"],
                        "duration_min": slot["duration_min"],
                        "buffer_after_min": slot["buffer_after_min"],
                    }
                )
            schedule["days_schedule"].append(day_entry)

        return json.dumps(schedule, indent=2, ensure_ascii=False)

    except Exception as exc:  # pragma: no cover - defensive catch-all
        return json.dumps(
            {
                "error": f"Failed to build schedule: {type(exc).__name__}: {exc}",
                "event_type": event_type,
            },
            indent=2,
            ensure_ascii=False,
        )


# ---------------------------------------------------------------------------
# Tool 2: estimate_budget
# ---------------------------------------------------------------------------

def estimate_budget(
    attendee_count: Optional[Union[int, float, str]] = None,
    budget: Optional[Union[int, float, str]] = None,
    days: Optional[Union[int, float, str]] = None,
    event_type: str = "workshop",
) -> str:
    """Estimate resource/budget allocation and create a preparation checklist.

    When to call:
        Use this once attendee count, budget, and days are known (or can be
        assumed). Produces a category-wise INR split and a prep checklist
        covering venue, equipment, permissions, and promotion.

    Args:
        attendee_count: Expected number of attendees. Defaults to 100.
        budget: Total budget in INR. Defaults to 10000.
        days: Number of event days. Defaults to 2.
        event_type: Kind of event (e.g. "coding workshop", "AI fest").

    Returns:
        A JSON string with: total_budget_inr, per_day_budget_inr,
        category_split (list of category/amount/percent/notes),
        assumptions (defaults applied), and prep_checklist (list of items
        with category and priority). On error returns a JSON string with an
        "error" key.
    """
    try:
        attendees = _coerce_int(attendee_count, DEFAULT_ATTENDEES)
        if attendees < 1:
            attendees = DEFAULT_ATTENDEES
        total_budget = _coerce_float(budget, DEFAULT_BUDGET_INR)
        if total_budget <= 0:
            total_budget = DEFAULT_BUDGET_INR
        n_days = _coerce_int(days, DEFAULT_DAYS)
        if n_days < 1:
            n_days = DEFAULT_DAYS

        # Category-wise split (percent of total budget).
        category_split = [
            {
                "category": "Venue & utilities",
                "percent": 25,
                "notes": "Classroom / hall booking for all days.",
            },
            {
                "category": "Equipment & AV",
                "percent": 25,
                "notes": "Projector, mic, extension boards, spare cables.",
            },
            {
                "category": "Refreshments",
                "percent": 20,
                "notes": f"Tea/snacks + water for {attendees} attendees across {n_days} days.",
            },
            {
                "category": "Promotion & materials",
                "percent": 15,
                "notes": "Posters, digital promos, printed schedules, badges.",
            },
            {
                "category": "Permissions & misc",
                "percent": 10,
                "notes": "College approvals, security, contingency buffer.",
            },
            {
                "category": "Contingency",
                "percent": 5,
                "notes": "Last-minute supplies or price changes.",
            },
        ]

        split_with_amounts: List[Dict[str, Any]] = []
        for item in category_split:
            amount = round(total_budget * item["percent"] / 100, 2)
            split_with_amounts.append(
                {
                    "category": item["category"],
                    "amount_inr": amount,
                    "percent": item["percent"],
                    "notes": item["notes"],
                }
            )

        per_day_budget = round(total_budget / n_days, 2)

        prep_checklist: List[Dict[str, str]] = [
            {
                "item": "Book venue / classroom for all event days",
                "category": "Venue",
                "priority": "High",
            },
            {
                "item": "Arrange projector, speakers, mic & extension boards",
                "category": "Equipment",
                "priority": "High",
            },
            {
                "item": "Obtain college / hostel permissions & NOC",
                "category": "Permissions",
                "priority": "High",
            },
            {
                "item": "Set up registration form & collect headcount",
                "category": "Promotion",
                "priority": "High",
            },
            {
                "item": "Design & share posters / social-media promos",
                "category": "Promotion",
                "priority": "Medium",
            },
            {
                "item": "Order refreshments (tea, snacks, water)",
                "category": "Refreshments",
                "priority": "Medium",
            },
            {
                "item": "Print schedules, badges, and signage",
                "category": "Materials",
                "priority": "Medium",
            },
            {
                "item": "Assign volunteers for registration & desk support",
                "category": "Staffing",
                "priority": "Medium",
            },
            {
                "item": "Day-0 setup walkthrough & AV test",
                "category": "Equipment",
                "priority": "High",
            },
        ]

        result: Dict[str, Any] = {
            "event_type": event_type,
            "attendee_count": attendees,
            "days": n_days,
            "total_budget_inr": total_budget,
            "per_day_budget_inr": per_day_budget,
            "currency": "INR",
            "assumptions": {
                "attendees_default": attendees == DEFAULT_ATTENDEES,
                "budget_default": total_budget == DEFAULT_BUDGET_INR,
                "days_default": n_days == DEFAULT_DAYS,
                "note": "Missing/vague inputs replaced with defaults; amounts are estimates, not quotes.",
            },
            "category_split": split_with_amounts,
            "prep_checklist": prep_checklist,
        }

        return json.dumps(result, indent=2, ensure_ascii=False)

    except Exception as exc:  # pragma: no cover - defensive catch-all
        return json.dumps(
            {
                "error": f"Failed to estimate budget: {type(exc).__name__}: {exc}",
                "event_type": event_type,
            },
            indent=2,
            ensure_ascii=False,
        )


# ---------------------------------------------------------------------------
# Tool 3: export_plan
# ---------------------------------------------------------------------------

def export_plan(
    schedule_json: str,
    budget_json: str,
    output_dir: str = "outputs",
    filename: Optional[str] = None,
) -> str:
    """Export the complete plan into a clean file inside outputs/.

    When to call:
        Use this as the final step after build_schedule and estimate_budget
        have both returned successfully. It combines the two JSON results
        into one readable plan file.

    Args:
        schedule_json: JSON string from build_schedule.
        budget_json: JSON string from estimate_budget.
        output_dir: Directory to write into (created if missing).
        filename: Output filename. Defaults to event_plan_<YYYYMMDD>.txt.

    Returns:
        A plain-string message confirming the absolute file path written,
        or an error message if writing failed. Never raises.
    """
    try:
        # Parse inputs gracefully; fall back to raw text if not valid JSON.
        try:
            schedule = json.loads(schedule_json)
        except (json.JSONDecodeError, TypeError):
            schedule = {"raw_schedule": schedule_json}

        try:
            budget = json.loads(budget_json)
        except (json.JSONDecodeError, TypeError):
            budget = {"raw_budget": budget_json}

        if not filename:
            filename = f"event_plan_{date.today().strftime('%Y%m%d')}.txt"

        os.makedirs(output_dir, exist_ok=True)
        filepath = os.path.join(output_dir, filename)

        lines: List[str] = []
        lines.append("=" * 70)
        lines.append("CAMPUS EVENT & FEST PLAN")
        lines.append("=" * 70)
        lines.append("")
        lines.append("SECTION 1 - SCHEDULE")
        lines.append("-" * 70)
        lines.append(json.dumps(schedule, indent=2, ensure_ascii=False))
        lines.append("")
        lines.append("SECTION 2 - BUDGET & PREP CHECKLIST")
        lines.append("-" * 70)
        lines.append(json.dumps(budget, indent=2, ensure_ascii=False))
        lines.append("")
        lines.append("=" * 70)
        lines.append("End of plan.")
        lines.append("=" * 70)

        content = "\n".join(lines) + "\n"

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

        abs_path = os.path.abspath(filepath)
        return (
            f"Plan exported successfully to: {abs_path}\n"
            f"File: {filename}\n"
            f"Sections: schedule, budget & prep checklist."
        )

    except Exception as exc:  # pragma: no cover - defensive catch-all
        return f"Failed to export plan: {type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------
# Self-test block
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=== Tool 1: build_schedule ===")
    sched = build_schedule(
        event_type="coding and AI workshop",
        attendee_count=120,
        days=2,
        start_date="2026-12-14",
    )
    print(sched)
    print()

    print("=== Tool 2: estimate_budget ===")
    budg = estimate_budget(
        attendee_count=120,
        budget=15000,
        days=2,
        event_type="coding and AI workshop",
    )
    print(budg)
    print()

    print("=== Tool 3: export_plan ===")
    result = export_plan(sched, budg, output_dir="outputs", filename="fest_plan.txt")
    print(result)
    print()

    print("=== Edge case: missing/vague inputs ===")
    edge = build_schedule(event_type="fest", attendee_count=None, days=None)
    print(edge[:500])
    print("...(truncated)")
    print()
    edge_budg = estimate_budget(attendee_count="vague", budget=None, days=None)
    print(edge_budg[:500])
    print("...(truncated)")
