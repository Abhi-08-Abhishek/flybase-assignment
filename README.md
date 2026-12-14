# FlytBase Drone Security Analyst Agent

Autonomous **Drone Security Analyst** workbench built with **Python (FastAPI + OpenCV + SQLite FTS5 + `google-genai`)** and **Next.js (App Router + TypeScript + Tailwind CSS)**.

---

## Key Capabilities

1. **Dual-Mode Ingestion (MP4 Video + Telemetry Simulator):**
   - Decodes drone patrol MP4 clips at 1 FPS, computes OpenCV motion/delta scores via a **Keyframe Gatekeeper** (cutting redundant VLM calls), and fuses synchronized telemetry (`timestamp`, `zone`, `lat/lon`, `altitude_m`, `battery_pct`).
   - Supports live **Inject Event** simulation and custom **MP4 Upload** directly from the UI.
2. **Whole-Video Cross-Frame Context & Hybrid Alerting:**
   - Tracks recurring entities across non-adjacent frames (e.g., *"Blue Ford F150 entered twice today: 08:14 at main_gate, 12:00 at garage"*).
   - Combines deterministic security rules (`ZONE_LOITERING`, `NIGHT_PERIMETER_PERSON`, `REPEAT_VEHICLE_REENTRY`, `ALTITUDE_ANOMALY`, `LOW_BATTERY_RTH`) with actionable drone SOP recommendations.
3. **Frame-by-Frame Hybrid Index (SQLite FTS5 + Vector RRF):**
   - Queries indexed frames by time range, object tag, property zone, FTS5 keyword BM25, semantic embeddings, or Reciprocal Rank Fusion (RRF).
4. **One-Sentence AI Summary & Tool-Calling Grounded Q&A:**
   - Exposes 4 read-only tools (`query_frames_by_object`, `query_frames_by_time`, `get_mission_alerts`, `get_entity_summary`) with clickable `[Frame #id]` citations and an expandable tool-call trace.
5. **Reproducible Experiments & Fleet Scalability Estimator (`/experiments`):**
   - Runs 3 measured ablations (Keyframe sampling, Vision pipeline comparison, Alerting policy evaluation) and models 1–200 drone fleet economics.

---

## Local Development

### 1. Backend (Python FastAPI)
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env   # Optional: add GEMINI_API_KEY for live VLM inference
uvicorn app.main:app --reload --port 8000
```

Run backend tests:
```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

### 2. Frontend (Next.js TypeScript)
```powershell
cd frontend
npm run dev
```
Open `http://localhost:3000`.

---

## Single-Container Production Deploy (Render / Railway / HF Spaces)

The root [Dockerfile](Dockerfile) builds the Next.js TypeScript app (`output: 'export'`) and mounts it inside FastAPI on one port (`8000` or `$PORT`), pre-seeding the sample missions and benchmarks at build time:

```bash
docker build -t flytbase-security-analyst .
docker run -p 8000:8000 -e GEMINI_API_KEY=your_key flytbase-security-analyst
```

---

## Architecture & Planning Docs (Archify)

- **Interactive Plan Explainer:** [`docs/flytbase-implementation-plan.html`](docs/flytbase-implementation-plan.html)
- **Full Technical Plan:** [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md)
- **C4 Level 1 — System Context:** [`docs/diagrams/c4-context.html`](docs/diagrams/c4-context.html) · ![C4 Context](docs/diagrams/c4-context.svg)
- **C4 Level 2 — Containers:** [`docs/diagrams/c4-containers.html`](docs/diagrams/c4-containers.html) · ![C4 Containers](docs/diagrams/c4-containers.svg)
- **C4 Level 3 — Components:** [`docs/diagrams/c4-components.html`](docs/diagrams/c4-components.html) · ![C4 Components](docs/diagrams/c4-components.svg)
