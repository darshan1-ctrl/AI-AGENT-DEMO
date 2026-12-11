# Campus Event & Fest Planner Agent — Team Nakshatra

An AI agent built for college students planning multi-event campus fests and club workshop series under real-world time, budget, headcount, and venue constraints.

## Problem Statement Summary

Given a user request (event types, expected attendee count, budget, or number of days), the agent:
1. **Plans & Reasons:** Breaks the request into explicit planning steps and flags constraints or missing details.
2. **Executes Tools:** Builds a day-by-day schedule with time slots and buffer windows, estimates a budget allocation, creates a preparation checklist (venue, equipment, permissions, promotion), and exports the complete plan to `outputs/`.
3. **Handles Edge Cases Gracefully:** Applies clear default assumptions when budget, headcount, or number of days is missing or vague instead of crashing or inventing exact quotes.

## Agent Architecture

Our agent (`agent.py`) follows a structured four-stage loop backed by dedicated tools (`tools.py`) and an interactive runner (`main.py`):

```text
User Query
    │
    ▼
1. Planning ──► Breaks the request into explicit steps & spots missing/vague inputs
    │
    ▼
2. Reasoning ──► Checks budget, headcount, and day constraints; sets safe defaults if needed
    │
    ▼
3. Tool Execution ──► Calls scheduling, budget, checklist, and file-export tools in tools.py
    │
    ▼
4. Verification ──► Confirms schedule fits time/buffers, spend stays within budget, and output file exists