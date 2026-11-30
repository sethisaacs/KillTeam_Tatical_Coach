# Kill Team Tactical Coach (AI Agent)

A cross-platform (Windows/Linux) AI tactical assistant for **Warhammer 40,000: Kill Team**. Built as a hands-on learning project using Python, deterministic 2D spatial math, and LLM reasoning.

## Core Objectives
- **Activation & Scoring Advisor:** Evaluates unactivated operatives to identify optimal plays for scoring **Crit Ops** and **Tac Ops**.
- **Risk vs. Reward Engine:** Calculates enemy threat/danger zones and expected damage to weigh Victory Point (VP) gains against the likelihood of losing an operative.
- **Rules Grounding:** Uses structured JSON datasets parsed from official Games Workshop faction rules and map packs to prevent rule hallucinations.

## Initial Prototype Scope (v0.1)
- **Factions:** Canoptek Circle & Murderwing
- **Killzones:** Volkus & Tomb World (WIP)
- **Interface:** Terminal/CLI prototype -> Interactive 2D Web Map Board (and/or Discord Bot)

## Project Structure
- `data/raw_pdfs/` - Official Warhammer Community PDFs (excluded from version control).
- `data/teams/` - Parsed JSON files containing operative stats, weapons, actions, ploys, and equipment.
- `data/ops/` - Crit Op and Tac Op scoring conditions.
- `data/maps/` - 2D coordinate definitions for terrain, vantage points, hatchways, and objectives.
- `src/` - Python backend for PDF parsing, threat-zone geometry, and AI coaching prompts.

## Local Setup (Windows & Linux)
1. Clone the repository:
   ```bash
   git clone https://github.com/sethisaacs/KillTeam_Tatical_Coach.git
   cd killteam-tactical-coach
