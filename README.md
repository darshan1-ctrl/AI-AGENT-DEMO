# Campus Event & Fest Planner Agent — Team Nakshatra

An AI agent built for college students to plan multi-event campus fests and club workshop series under time, budget, headcount, and venue constraints.

## Problem Statement Summary

Given a user request (event types, attendee count, budget, and duration), the agent:
1. **Plans & Reasons:** Breaks down the request into explicit planning steps and flags constraints or missing details.
2. **Executes Tools:** Generates a day-by-day session schedule with time slots and buffer windows, estimates a budget allocation, builds a preparation checklist (venue, equipment, permissions, promotion), and exports the full plan to `outputs/`.
3. **Handles Edge Cases Gracefully:** Applies explicit default assumptions when budget, attendee count, or duration is missing or vague rather than failing or inventing exact quotes.

## Setup Steps

1. **Clone the repository and enter the project directory:**
   ```bash
   git clone https://github.com/darshan1-ctrl/AI-AGENT-DEMO.git
   cd AI-AGENT-DEMO