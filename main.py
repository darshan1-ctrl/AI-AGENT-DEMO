from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

from agent import run_agent

OUTPUTS_DIR = Path("outputs")

TEST_CASES: dict[str, dict[str, str]] = {
    "1": {
        "name": "Easy — Single-Focus Workshop",
        "query": (
            "We are planning a 1-day Python and Git workshop for 50 students "
            "with a ₹5,000 budget. Make a schedule, prep checklist, and budget split."
        ),
    },
    "2": {
        "name": "Multi-Step — 2-Day Coding & AI Fest (Sample Prompt)",
        "query": (
            "We are planning a 2-day coding and AI workshop fest for 120 students "
            "with a ₹15,000 budget. Create a schedule, prep checklist, and budget split, "
            "and save it to a file."
        ),
    },
    "3": {
        "name": "Edge Case — Missing Budget, Headcount & Days",
        "query": (
            "Help us plan an open-source and design club hackathon fest on campus. "
            "We haven't locked down the exact dates or money yet."
        ),
    },
}


def _slugify(text: str, max_len: int = 36) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", text.strip().lower()).strip("_")
    return (cleaned[:max_len] or "run").strip("_")


def _print_banner() -> None:
    print("\n" + "=" * 72)
    print("  CAMPUS EVENT & FEST PLANNER AGENT — TEAM NAKSHATRA")
    print("=" * 72)


def _print_menu() -> None:
    _print_banner()
    print("\nSelect a test case or enter your own request:\n")
    for key, case in TEST_CASES.items():
        print(f"  [{key}] {case['name']}")
        print(f"      \"{case['query']}\"\n")
    print("  [C] Custom query (type your own event planning prompt)")
    print("  [Q] Quit\n")


def _extract_logs_and_output(result: Any) -> tuple[list[str], str, dict[str, Any]]:
    """Normalize return values from run_agent(user_query) into logs, final output, and raw metadata."""
    logs: list[str] = []
    final_output = ""
    extra: dict[str, Any] = {}

    if isinstance(result, dict):
        raw_logs = result.get("logs") or result.get("steps") or result.get("intermediate_steps") or []
        if isinstance(raw_logs, list):
            for idx, item in enumerate(raw_logs, start=1):
                if isinstance(item, str):
                    logs.append(item)
                elif isinstance(item, dict):
                    step_label = item.get("step") or item.get("tool") or f"Step {idx}"
                    detail = item.get("detail") or item.get("message") or item.get("output") or ""
                    logs.append(f"{step_label}: {detail}".strip(": "))
                else:
                    logs.append(str(item))

        for key in ("output", "final_output", "plan", "response", "result"):
            if key in result and result[key] is not None:
                final_output = str(result[key])
                break

        if not final_output:
            final_output = json.dumps(result, indent=2, ensure_ascii=False, default=str)

        extra = {k: v for k, v in result.items() if k not in {"logs", "steps", "intermediate_steps", "output", "final_output"}}
    elif isinstance(result, tuple) and len(result) == 2:
        first, second = result
        if isinstance(first, list):
            logs = [str(x) for x in first]
            final_output = str(second)
        elif isinstance(second, list):
            final_output = str(first)
            logs = [str(x) for x in second]
        else:
            final_output = f"{first}\n\n{second}"
    else:
        final_output = "" if result is None else str(result)

    return logs, final_output, extra


def _save_run_proof(
    mode_label: str,
    query: str,
    logs: list[str],
    final_output: str,
    elapsed_seconds: float,
    status: str,
    error_detail: str | None = None,
    extra: dict[str, Any] | None = None,
) -> Path:
    """Save a timestamped run log + output artifact inside outputs/ for judge verification."""
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    file_path = OUTPUTS_DIR / f"run_{stamp}_{_slugify(mode_label)}.md"

    lines: list[str] = [
        "# Campus Event & Fest Planner Agent — Execution Record",
        "",
        f"- **Team:** Nakshatra",
        f"- **Timestamp:** {datetime.now().isoformat(timespec='seconds')}",
        f"- **Mode:** {mode_label}",
        f"- **Status:** {status}",
        f"- **Execution Time:** {elapsed_seconds:.2f}s",
        "",
        "## User Query",
        "",
        "```text",
        query,
        "```",
        "",
        "## Agent Step-by-Step Logs",
        "",
    ]

    if logs:
        for i, entry in enumerate(logs, start=1):
            lines.append(f"{i}. {entry}")
    else:
        lines.append("_No discrete step logs returned by `run_agent`; see final output below._")

    lines.extend(["", "## Final Output", ""])
    if final_output.strip():
        lines.append(final_output.strip())
    else:
        lines.append("_No final output text produced._")

    if error_detail:
        lines.extend(["", "## Error Details", "", "```text", error_detail.strip(), "```"])

    if extra:
        lines.extend(
            [
                "",
                "## Additional Agent Metadata",
                "",
                "```json",
                json.dumps(extra, indent=2, ensure_ascii=False, default=str),
                "```",
            ]
        )

    file_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return file_path


def _display_results(
    mode_label: str,
    query: str,
    logs: list[str],
    final_output: str,
    elapsed_seconds: float,
    saved_path: Path,
) -> None:
    print("\n" + "-" * 72)
    print(f"  RUN COMPLETE | Mode: {mode_label} | Time: {elapsed_seconds:.2f}s")
    print("-" * 72)
    print(f"Query: {query}\n")

    print("### Step-by-Step Agent Logs")
    if logs:
        for idx, entry in enumerate(logs, start=1):
            print(f"  [{idx}] {entry}")
    else:
        print("  (No structured step logs returned by run_agent.)")

    print("\n### Final Output")
    print("-" * 72)
    print(final_output.strip() if final_output.strip() else "(Empty response)")
    print("-" * 72)
    print(f"Proof saved to: {saved_path}\n")


def execute_query(mode_label: str, user_query: str) -> None:
    query = user_query.strip()
    if not query:
        print("\n[Warning] Empty query ignored. Please enter a non-empty prompt.\n")
        return

    print(f"\nRunning agent for [{mode_label}]...\n")
    start_time = time.perf_counter()
    logs: list[str] = []
    final_output = ""
    extra: dict[str, Any] = {}

    try:
        raw_result = run_agent(query)
        elapsed = time.perf_counter() - start_time
        logs, final_output, extra = _extract_logs_and_output(raw_result)
        saved_path = _save_run_proof(
            mode_label=mode_label,
            query=query,
            logs=logs,
            final_output=final_output,
            elapsed_seconds=elapsed,
            status="SUCCESS",
            extra=extra or None,
        )
        _display_results(mode_label, query, logs, final_output, elapsed, saved_path)

    except KeyboardInterrupt:
        elapsed = time.perf_counter() - start_time
        err_msg = "Execution interrupted by user (KeyboardInterrupt)."
        saved_path = _save_run_proof(
            mode_label=mode_label,
            query=query,
            logs=logs,
            final_output=final_output,
            elapsed_seconds=elapsed,
            status="INTERRUPTED",
            error_detail=err_msg,
        )
        print(f"\n[Interrupted] {err_msg} Partial record saved to: {saved_path}\n")

    except Exception as exc:
        elapsed = time.perf_counter() - start_time
        tb_text = traceback.format_exc()
        friendly_msg = (
            f"{type(exc).__name__}: {exc}\n"
            "Check that `agent.py` defines `run_agent(user_query: str)`, "
            "dependencies in `requirements.txt` are installed, and `.env` has valid API keys."
        )
        saved_path = _save_run_proof(
            mode_label=mode_label,
            query=query,
            logs=logs,
            final_output=final_output,
            elapsed_seconds=elapsed,
            status="ERROR",
            error_detail=f"{friendly_msg}\n\nTraceback:\n{tb_text}",
        )
        print("\n" + "!" * 72)
        print("  AGENT EXECUTION ERROR (HANDLED SAFELY)")
        print("!" * 72)
        print(friendly_msg)
        print(f"Elapsed time: {elapsed:.2f}s")
        print(f"Diagnostic run log saved to: {saved_path}\n")


def main() -> None:
    if not os.environ.get("OPENAI_API_KEY"):
        env_file = Path(".env")
        if not env_file.exists():
            print(
                "[Note] No `.env` file or `OPENAI_API_KEY` detected in environment yet. "
                "If your agent requires an API key, add it to `.env` before running."
            )

    while True:
        _print_menu()
        try:
            choice = input("Enter choice (1, 2, 3, C, or Q): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting runner. Good luck to Team Nakshatra!")
            sys.exit(0)

        upper = choice.upper()
        if choice in TEST_CASES:
            case = TEST_CASES[choice]
            execute_query(case["name"], case["query"])
        elif upper == "C":
            try:
                custom_query = input("\nEnter your custom event planning query:\n> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nCancelled custom query input.\n")
                continue
            execute_query("Custom Query", custom_query)
        elif upper == "Q":
            print("\nExiting runner. Good luck to Team Nakshatra!")
            break
        else:
            print(f"\n[Invalid choice] '{choice}' is not recognized. Press 1, 2, 3, C, or Q.\n")


if __name__ == "__main__":
    main()