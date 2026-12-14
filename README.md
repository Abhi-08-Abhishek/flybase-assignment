# FlytBase Hiring Assignment — Drone Security Analyst Agent

> **Planning & Architecture Documentation Pack** generated with [Archify](https://github.com/tt-a1i/archify) (`archify` + `archify-pr`).

## Overview

This repository contains the architecture, C4 diagrams, tech stack rationale, step-by-step build roadmap, and prerequisites for the **FlytBase Agentic AI Engineer** prototype: an autonomous Drone Security Analyst Agent that ingests drone video frames + telemetry, maintains cross-frame context, raises security alerts with actionable recommendations, and indexes every frame for instant search and follow-up Q&A.

## Interactive Diagrams & Plan (Archify)

- **One-Page Interactive Plan Explainer:** [`docs/flytbase-implementation-plan.html`](docs/flytbase-implementation-plan.html) *(download/open locally in any browser — self-contained offline HTML)*
- **C4 Level 1 — System Context:** [`docs/diagrams/c4-context.html`](docs/diagrams/c4-context.html) *(click the system node to drill into Level 2 & Level 3)*
- **C4 Level 2 — Container Architecture:** [`docs/diagrams/c4-containers.html`](docs/diagrams/c4-containers.html)
- **C4 Level 3 — Agent & Vision Components:** [`docs/diagrams/c4-components.html`](docs/diagrams/c4-components.html)
- **Full Technical Plan Document:** [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md)

## C4 Architecture Preview

### Level 1: System Context
![C4 Context Diagram](docs/diagrams/c4-context.svg)

### Level 2: Containers
![C4 Containers Diagram](docs/diagrams/c4-containers.svg)

### Level 3: Agent & Vision Pipeline Components
![C4 Components Diagram](docs/diagrams/c4-components.svg)

## Quick Stack Summary

| Layer | Choice | Role |
| :--- | :--- | :--- |
| **Backend** | Python 3.11+ · FastAPI · Uvicorn | REST + SSE event streaming, pipeline orchestration, tool-calling Q&A |
| **Vision & Sampling** | OpenCV (`opencv-python-headless`) | Motion / histogram delta keyframe gatekeeper (~75% fewer VLM calls) |
| **AI Reasoning** | Gemini 2.5 Flash (`google-genai`) | Structured JSON frame descriptions, 1-sentence summary, grounded Q&A |
| **Frame Index** | SQLite FTS5 + NumPy embeddings | Sub-50ms time-range, object keyword, and semantic queries |
| **Frontend** | Next.js (App Router) · TypeScript · Tailwind | Drone Ops Workbench (telemetry HUD, logs, alerts, frame search, Q&A) |
| **Packaging** | FastAPI Docker + Next.js (`output: 'export'` or Vercel) | Serves pre-cached mission DB + live API with zero cold-start failures |

## Repository Structure

```text
.
├── README.md
├── .gitignore
├── .archify/                         # Archify JSON & Explainer markdown sources
└── docs/
    ├── IMPLEMENTATION_PLAN.md        # Full step-by-step build & engineering plan
    ├── flytbase-implementation-plan.html
    └── diagrams/
        ├── c4-context.html / .svg
        ├── c4-containers.html / .svg
        └── c4-components.html / .svg
```
