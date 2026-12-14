# FlytBase Drone Security Analyst Agent — Detailed Implementation Plan

> **Goal:** Deliver a reliable, experiment-backed, live-deployed Drone Security Analyst prototype, technical report, and 5–8 minute voiceover walkthrough within the 2-day assignment window.

---

## 1. Assignment Rubric Alignment

FlytBase evaluators **do not review code** — they evaluate the **live deployed app**, the **written report**, and the **5–8 minute voiceover video**:

| Criterion | Weight | How This Plan Wins It |
| :--- | :---: | :--- |
| **Experimentation & Innovation** | **30%** | Run & log 3 real ablations (1-FPS vs. OpenCV motion gatekeeper, CLIP/heuristic vs. VLM vs. hybrid, pure LLM vs. rules+LLM). |
| **Correctness & Model Performance** | **25%** | Schema-enforced VLM JSON detections + deterministic critical policy rules + actionable drone SOP recommendations. |
| **Reasoning & Scalability** | **25%** | Whole-video `EntityTrack` (repeat sightings, zone dwell loitering) + concrete edge-to-cloud scaling math for 100+ drones. |
| **Documentation & Process** | **20%** | C4 diagrams, Archify explainer, automated `pytest` evidence, exact prompt logs, and 20% video walkthrough of IDE/terminal workflow. |

---

## 2. Feature Specification

### Value to a Property Owner
A docked security drone patrols fixed property zones daily, turning raw video and telemetry into **instant threat alerts with actionable recommendations** and a **searchable, conversational frame memory** — eliminating manual footage scrubbing.

### Core Requirements
1. **Dual-Mode Ingestion (Video + Telemetry Fusion):** Process real MP4 patrol clips with synchronized telemetry JSON *and* live text-frame + telemetry scenario injection.
2. **Cross-Frame Reasoning & Hybrid Alerting:** Track recurring vehicles/people across the entire patrol (`"Blue Ford F150 entered twice today"`), compute zone dwell time (`"Person loitering at main gate, 00:01"`), and combine hard security rules with LLM action recommendations.
3. **Frame-by-Frame Hybrid Indexing & Q&A:** Index every keyframe by timestamp, zone, objects, and semantic embedding so operators can filter (`"show all truck events"`) or ask follow-up questions (`"What objects were in the video?"`) grounded in exact frame IDs.

---

## 3. C4 Architecture

### Level 1 — System Context
![C4 Context Diagram](diagrams/c4-context.svg)
- **Property Owner / Guard:** Views live dashboard, reviews logs/alerts, searches indexed frames, asks Q&A.
- **Docked Drone & Telemetry:** Emits video frames (real MP4 or simulated text frames) + telemetry (`timestamp_sec`, `zone`, `lat`, `lon`, `altitude_m`, `battery_pct`).
- **Drone Security Analyst System:** Core application performing gating, VLM analysis, temporal tracking, alerting, and indexing.
- **Vision & LLM Provider:** External multimodal model (`Gemini 2.5 Flash`) for frame understanding, summary, and tool-calling Q&A.
- **Security Dispatch / Webhook:** Target sink for `CRITICAL` alerts and SOP recommendations.

### Level 2 — Container Architecture
![C4 Containers Diagram](diagrams/c4-containers.svg)
- **Security Ops Workbench (React + Vite + Tailwind):** Built static SPA served by FastAPI.
- **FastAPI Orchestrator (`:8000`):** REST + SSE endpoints for replay, custom event injection, MP4 upload, search, and Q&A.
- **Agent & Vision Pipeline:** Python pipeline converting `FramePacket` streams into logs, entity tracks, and alerts.
- **Hybrid Frame & Event Store (SQLite FTS5 + Vector Index):** Single-file DB storing `missions`, `frame_events`, `frames_fts`, `entity_tracks`, `alert_incidents`, and embedding vectors.
- **Clip & Keyframe Storage:** Stores pre-loaded patrol clips, uploaded MP4s, and extracted JPEG thumbnails.

### Level 3 — Agent & Vision Pipeline Components
![C4 Components Diagram](diagrams/c4-components.svg)
1. **Dual-Mode Input Adapter:** Normalizes either decoded MP4 frames or simulated text+telemetry into uniform `FramePacket` objects.
2. **Keyframe Gatekeeper:** Computes OpenCV pixel-diff / histogram delta vs. last analyzed keyframe; skips static scenes unless telemetry zone changed.
3. **VLM Scene Analyzer:** Calls Gemini Flash with strict JSON schema `{ caption, objects: [{type, color, label, count}], activity }`.
4. **Temporal Entity Tracker:** Maintains cross-frame mission state (repeat vehicle counts, consecutive-frame loitering dwell per zone).
5. **Hybrid Policy & Alert Engine:** Evaluates deterministic rules (after-hours `00:00–05:00` person, loitering $\ge 3$ frames / $\ge 30\text{s}$, restricted altitude/zone) + LLM contextual severity & operator SOP recommendation.
6. **Hybrid Index Writer:** Inserts frame, telemetry, entities, FTS5 tokens, and text embedding into SQLite.
7. **Grounded Q&A & Summary Agent:** Uses tool-calling (`query_by_time`, `query_by_object`, `get_alerts`, `get_entity_history`) to synthesize the 1-sentence summary and answer follow-up questions with frame citations.

---

## 4. Tech Stack & Rationale

| Layer | Technology | Why Chosen | Alternative Rejected |
| :--- | :--- | :--- | :--- |
| **Backend** | Python 3.11+, FastAPI, Uvicorn, Pydantic v2 | Native async + SSE streaming, clean OpenAPI schemas, seamless OpenCV/ML interop | Flask (no async SSE), Node (weaker OpenCV/Python ML tooling) |
| **Vision / LLM** | `google-genai` (`Gemini 2.5 Flash`) + OpenCV | Fast multimodal inference, native structured JSON output, low cost, tool-calling | Pure BLIP/CLIP (weak complex scene reasoning), GPT-4o (higher latency/cost) |
| **Storage & Search** | SQLite + FTS5 + NumPy cosine embeddings | Zero external DB infrastructure, deterministic SQL time/zone filters + full-text + semantic search | Postgres+pgvector (overkill for single-container deploy; recommended in Scaling section) |
| **Frontend** | React, TypeScript, Vite, Tailwind CSS | Production-grade FlytBase-style workbench UX, crisp dark/light telemetry HUD | Streamlit (faster, but less polished layout control for live video/HUD/timeline) |
| **Deployment** | Single Docker container (Render / HF Spaces / Railway) | Zero CORS headaches, pre-cached sample DB baked in for 100% evaluator uptime | Split frontend/backend free tiers (risk of mismatched sleep/cold starts) |

---

## 5. Step-by-Step Build Roadmap & How Each Step Works

### Step 1 — Feature Spec, Data Contracts & Policy Rules (~1 hr)
- **What we build:** `schemas.py` (`TelemetryPacket`, `FramePacket`, `FrameAnalysis`, `AlertIncident`, `MissionSummary`) and `rules.py`.
- **How it works:** Defines the canonical event contract shared by both MP4 video mode and text-simulation mode, plus deterministic rule predicates (e.g., `is_night_window(0, 5)`, `loiter_dwell_frames >= 3`, `repeat_entity_threshold >= 2`).
- **What is needed:** Clear definition of property zones (`main_gate`, `garage`, `perimeter_north`, `loading_bay`) and alert severities (`INFO`, `WARN`, `CRITICAL`).

### Step 2 — Sample Datasets & Interactive Simulator Fixtures (~1.5 hrs)
- **What we build:** 2–3 curated patrol missions under `data/missions/`:
  1. `daytime_vehicle_patrol`: Real/synthetic aerial clip + telemetry showing a **Blue Ford F150** entering at `08:14` (Main Gate) and returning at `12:00` (Garage) -> tests cross-frame repeat counting.
  2. `midnight_gate_loiter`: Nighttime clip + telemetry showing a person lingering near **Main Gate** at `00:01`–`00:04` -> tests midnight loitering alert + SOP recommendation.
  3. `custom_simulator_sandbox`: Text-frame + telemetry stream presets matching the PDF examples so evaluators can inject events live in 1 click.
- **How it works:** Each mission bundles `video.mp4` (or frame sequence) + `telemetry.json` indexed by timestamp.
- **What is needed:** OpenCV + Pillow/FFmpeg (or sample royalty-free/synthetically rendered aerial surveillance clips).

### Step 3 — Core Pipeline: Keyframe Gatekeeper, VLM & Temporal Tracker (~3 hrs)
- **What we build:** `pipeline/sampler.py`, `pipeline/analyzer.py`, `pipeline/tracker.py`, `pipeline/alerts.py`.
- **How it works:**
  1. `sampler.py` reads video frames at 1 FPS, computes normalized grayscale frame diff + histogram delta against the last kept keyframe, and forwards only frames above threshold $\tau$ (or whenever `telemetry.zone` changes).
  2. `analyzer.py` sends kept keyframes (or text descriptions in simulator mode) to Gemini Flash with structured JSON output.
  3. `tracker.py` normalizes entity signatures (e.g., `blue ford f150` / `person`) across the mission timeline, increments `seen_count`, and tracks consecutive sightings in the same zone.
  4. `alerts.py` evaluates deterministic rules first, then asks the LLM for contextual severity justification and a concrete drone recommendation (e.g., *"Hold hover at 15m over Main Gate, activate spotlight, dispatch guard"*).
- **What is needed:** `GEMINI_API_KEY` in `.env`, `opencv-python-headless`, `google-genai`.

### Step 4 — Hybrid Frame Index & Tool-Calling Q&A Agent (~2 hrs)
- **What we build:** `index/store.py` and `agent/qa.py`.
- **How it works:**
  - `store.py` creates SQLite tables (`missions`, `frame_events`, `entity_tracks`, `alert_incidents`, `frame_embeddings`) and an `FTS5` virtual table (`frames_fts`) synced via triggers.
  - Queries route to exact SQL time filters (`start_sec..end_sec`), FTS5 keyword match (`"truck"`, `"Ford F150"`), or cosine similarity over frame embeddings for natural-language questions.
  - `qa.py` exposes 4 read-only Python tools to Gemini (`query_by_time`, `query_by_object`, `get_alerts`, `get_entity_summary`) and forces answers to cite exact `[Frame #id @ HH:MM]`.
- **What is needed:** Python standard-library `sqlite3` (FTS5 enabled) + `numpy`.

### Step 5 — Automated Tests & 3 Ablation Experiments (~2 hrs)
- **What we build:** `tests/test_pipeline.py` (`pytest`) + `experiments/run_benchmarks.py`.
- **Test cases:**
  - `test_truck_logged_correctly`: Verifies `"Blue Ford F150 spotted at garage, 12:00"` appears in logs and FTS5 query `"truck"` returns it.
  - `test_repeat_vehicle_tracking`: Verifies 2 sightings at `08:14` and `12:00` produce `seen_count == 2` across the full mission.
  - `test_alert_raised_at_midnight`: Verifies `person` at `main_gate` at `00:01` triggers `CRITICAL` alert + SOP recommendation.
  - `test_time_range_query`: Verifies querying `00:00–00:05` isolates midnight events only.
- **Experiments (for 30% Rubric Weight):**
  1. **Sampling Ablation:** Naive 1-FPS vs. fixed 2s interval vs. OpenCV motion gatekeeper (measure VLM calls, latency, cost, event recall).
  2. **Vision Pipeline Comparison:** Lightweight CLIP/heuristic tagger vs. direct VLM vs. Hybrid Gatekeeper+VLM.
  3. **Alerting Reliability:** Pure LLM prompt vs. Deterministic Rules + LLM Context Fusion on adversarial daytime/midnight edge cases.

### Step 6 — FastAPI Backend, React Dashboard & Pre-Cached Deployment (~3.5 hrs)
- **What we build:** `api/main.py` + `frontend/` React SPA + `Dockerfile`.
- **UI Panels:**
  1. **Mission Header & 1-Sentence AI Summary**
  2. **Video / Keyframe Player + Synchronized Drone Telemetry HUD** (zone, altitude, GPS, battery, timestamp)
  3. **Prioritized Alerts & Actionable Recommendations** + **Live Security Logs**
  4. **Searchable Frame-by-Frame Index** (filter by time window, object, zone, or semantic search)
  5. **Follow-up Q&A Agent Chat** + **Live Scenario Event Injector**
  6. **Experiments & Test Evidence View**
- **Reliability Guardrail:** Pre-populate SQLite with completed results for the built-in sample missions so the deployed dashboard works instantaneously even without live API spend; live VLM runs for Q&A, custom frame injection, and uploaded MP4s.

### Step 7 — Report & 5–8 Minute Voiceover Video (~2.5 hrs)
- **Written Report (PDF / Google Doc):** Embed exported Archify C4 diagrams, feature spec, architecture tradeoffs, experiment tables with measured metrics, test pass outputs, exact AI prompts used + iterations, scaling math for 100 drones, and next steps.
- **Video Walkthrough (5–8 min with voiceover):**
  - **~80% Demo (~5 min):** Mission playback, keyframe gating, cross-frame repeat vehicle detection, midnight loitering alert + recommendation, time/object frame search, 1-sentence summary, live follow-up Q&A, custom event injection, and scalability explanation.
  - **~20% Engineering Process (~1.5 min):** Show initial prompt, problem breakdown, Archify planning workflow, IDE/terminal, and `pytest` / benchmark runs.

---

## 6. Complete Prerequisites Checklist ("What Is Needed")

### Accounts & Credentials
- [ ] **Gemini API Key** (Google AI Studio) for `Gemini 2.5 Flash` + embeddings
- [ ] **Cloud Hosting Account** (Render, Hugging Face Spaces Docker, or Railway) for live 24/7 URL
- [ ] **GitHub Repository** (for version control & backup; note FlytBase asks for the deployed link, not the repo link)
- [ ] **Google Drive / Loom / YouTube** (for sharing the Report link and 5–8 min unlisted voiceover video)

### Local Tools & Dependencies
- [ ] **Python 3.11+**: `fastapi`, `uvicorn[standard]`, `pydantic`, `opencv-python-headless`, `google-genai`, `numpy`, `pillow`, `pytest`, `python-multipart`
- [ ] **Node.js 20+**: React, TypeScript, Vite, Tailwind CSS, Lucide Icons
- [ ] **Docker** (for local container parity before deploying)
- [ ] **Screen Recorder + Mic** (OBS / Loom / Xbox Game Bar) for the mandatory voiceover walkthrough
