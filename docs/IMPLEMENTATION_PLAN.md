# FlytBase Drone Security Analyst Agent — Detailed Implementation Plan (Python + Next.js TS)

> **Stack:** Python 3.11+ (`FastAPI` + `OpenCV` + `SQLite FTS5` + `google-genai` + `pytest`) & **Next.js App Router (`TypeScript` + `Tailwind CSS`)**
> **Architecture Visuals:** [C4 Context](diagrams/c4-context.html) · [C4 Containers](diagrams/c4-containers.html) · [C4 Components](diagrams/c4-components.html) · [Interactive Explainer](flytbase-implementation-plan.html)

---

## 1. Assignment Rubric Alignment

FlytBase evaluators **do not review source code** — they judge only the **live deployed app**, the **written report**, and the **5–8 minute voiceover video**:

| Criterion | Weight | How This Build Wins It |
| :--- | :---: | :--- |
| **Experimentation & Innovation** | **30%** | Benchmark 3 real ablations with logged metrics: (1) 1-FPS vs. OpenCV motion gatekeeper, (2) heuristic/CLIP vs. VLM vs. hybrid, (3) pure LLM alerting vs. deterministic rules + LLM context. |
| **Correctness & Model Performance** | **25%** | Schema-enforced VLM JSON descriptions + deterministic critical policy rules + actionable drone SOP recommendations. |
| **Reasoning & Scalability** | **25%** | Whole-video `EntityTrack` (repeat sightings like *"Blue Ford F150 entered twice"*, zone dwell loitering) + concrete scaling math for 100 docked drones. |
| **Documentation & Process** | **20%** | C4 diagrams, `pytest` proof, exact AI prompts used, and a 5–8 min video (~80% live demo, ~20% IDE/prompt workflow). |

---

## 2. Monorepo Folder Structure

```text
flybase-assign/
├── backend/
│   ├── pyproject.toml                 # Python 3.11+ deps (fastapi, uvicorn, opencv, google-genai, numpy, pytest)
│   ├── .env.example                   # GEMINI_API_KEY, VLM_MODEL, DB_PATH, CORS_ORIGINS
│   ├── app/
│   │   ├── main.py                    # FastAPI app, CORS, static media mount, optional Next static export mount
│   │   ├── config.py                  # Pydantic BaseSettings & runtime thresholds
│   │   ├── schemas.py                 # Canonical Pydantic v2 contracts (shared with TS types)
│   │   ├── rules.py                   # Deterministic security policies (midnight, loiter dwell, repeat vehicle)
│   │   ├── pipeline/
│   │   │   ├── sampler.py             # OpenCV MP4 reader + pixel/histogram delta Keyframe Gatekeeper
│   │   │   ├── analyzer.py            # Dual-mode VLM (Gemini 2.5 Flash JSON) + Text-Frame Simulator parser
│   │   │   ├── tracker.py             # Cross-frame entity normalization, entry counting, dwell-time state
│   │   │   ├── alerts.py              # Deterministic rules + LLM severity & SOP recommendation generator
│   │   │   └── runner.py              # End-to-end mission runner emitting SSE events + 1-sentence summary
│   │   ├── index/
│   │   │   └── store.py               # SQLite + FTS5 + NumPy embedding cosine search
│   │   ├── agent/
│   │   │   └── qa.py                  # Tool-calling Q&A agent grounded in frame index
│   │   └── seed.py                    # Pre-seeds 2-3 realistic patrol missions + cached results on startup
│   ├── data/
│   │   └── missions/                  # Sample MP4 clips + synchronized telemetry JSON + extracted thumbnails
│   ├── experiments/
│   │   └── run_benchmarks.py          # Runs 3 ablations and saves results JSON for UI + Report
│   └── tests/
│       ├── test_rules_and_tracker.py  # Unit tests: repeat truck count, midnight gate alert, loitering dwell
│       ├── test_index_search.py       # FTS5 object query, time range filter, semantic vector query
│       └── test_api_endpoints.py      # FastAPI TestClient: replay, inject event, search, Q&A
│
├── frontend/                          # Next.js (App Router) + TypeScript + Tailwind CSS
│   ├── package.json
│   ├── next.config.ts                 # Configured for static export (`output: 'export'`) or standalone + API env
│   ├── tsconfig.json
│   └── src/
│       ├── types/
│       │   └── mission.ts             # TypeScript interfaces strictly mirroring backend schemas.py
│       ├── lib/
│       │   └── api.ts                 # Typed REST client + EventSource SSE stream helper
│       ├── app/
│       │   ├── layout.tsx             # Workbench shell, studio light/dark tokens, top nav, Feedback toaster
│       │   ├── page.tsx               # Main Drone Security Ops Workbench
│       │   └── experiments/
│       │       └── page.tsx           # Ablation Benchmarks & Automated Test Evidence view
│       └── components/
│           ├── MissionBar.tsx         # Mission selector, MP4 upload modal, Live Simulator Event Injector
│           ├── SummaryBanner.tsx      # One-sentence AI video summary + quick entity counters
│           ├── VideoTelemetryHud.tsx  # Frame/MP4 player synced with live Telemetry HUD (zone, alt, GPS, battery)
│           ├── AlertsPanel.tsx        # Prioritized CRITICAL/WARN/INFO alerts + drone SOP recommendations
│           ├── LogsPanel.tsx          # Real-time streaming security logs ("Blue Ford F150 spotted at garage, 12:00")
│           ├── FrameIndexTable.tsx    # Searchable frame-by-frame index (time range, object tag, zone, semantic)
│           └── QAChatPanel.tsx        # Follow-up Q&A agent chat with clickable [Frame #id] citations
│
├── docs/                              # Archify C4 diagrams (.html + .svg), Explainer, and Implementation Plan
├── Dockerfile                         # Single-container production build (Next.js static export + FastAPI Uvicorn)
└── docker-compose.yml                 # Local 2-service dev option if desired
```

---

## 3. Backend Implementation Plan (`backend/` — Python + FastAPI)

### 3.1 Canonical Data Contracts (`app/schemas.py`)
Every module, database row, API response, and Next.js TypeScript type shares these structures:
- `TelemetryPacket`: `timestamp_sec: int`, `clock_time: str` (e.g. `"00:01"` or `"12:00"`), `zone: str` (`"main_gate" | "garage" | "perimeter_north" | "loading_bay"`), `lat: float`, `lon: float`, `altitude_m: float`, `battery_pct: int`, `drone_mode: str`.
- `FramePacket`: `frame_id: int`, `mission_id: str`, `telemetry: TelemetryPacket`, `image_path: str | None`, `raw_text: str | None`, `motion_score: float`, `is_keyframe: bool`.
- `DetectedObject`: `category: str` (`"vehicle" | "person" | "animal" | "package" | "other"`), `color: str | None`, `label: str` (e.g. `"Blue Ford F150"`), `count: int`, `confidence: float`.
- `FrameAnalysis`: `caption: str`, `objects: list[DetectedObject]`, `activity: str`, `log_line: str` (e.g. `"Blue Ford F150 spotted at garage, 12:00."`), `analyzer_mode: str` (`"vlm" | "simulator" | "cached"`).
- `AlertIncident`: `id: int`, `mission_id: str`, `frame_id: int`, `clock_time: str`, `zone: str`, `severity: Literal["INFO", "WARN", "CRITICAL"]`, `rule_id: str`, `title: str`, `recommendation: str`.
- `EntityTrack`: `canonical_key: str` (`"vehicle:blue_ford_f150"`), `display_label: str`, `seen_count: int`, `first_seen: str`, `last_seen: str`, `zones_visited: list[str]`.

### 3.2 Hybrid Indexing Schema (`app/index/store.py` — SQLite + FTS5 + Embeddings)
Uses standard-library `sqlite3` with FTS5 virtual tables and lightweight embedding blobs (`float32` via `numpy` for cosine similarity):
1. `missions` (`id TEXT PK`, `title TEXT`, `source_type TEXT`, `one_line_summary TEXT`, `created_at TEXT`)
2. `frame_events` (`id INTEGER PK`, `mission_id TEXT FK`, `frame_index INT`, `timestamp_sec INT`, `clock_time TEXT`, `zone TEXT`, `altitude_m REAL`, `lat REAL`, `lon REAL`, `caption TEXT`, `log_line TEXT`, `objects_json TEXT`, `image_url TEXT`, `motion_score REAL`, `is_keyframe INT`)
3. `frames_fts` (`VIRTUAL TABLE USING fts5(caption, log_line, objects_text, zone, content='frame_events', content_rowid='id')`)
4. `entity_tracks` (`id INTEGER PK`, `mission_id TEXT FK`, `canonical_key TEXT`, `display_label TEXT`, `seen_count INT`, `first_seen TEXT`, `last_seen TEXT`, `zones_json TEXT`)
5. `alert_incidents` (`id INTEGER PK`, `mission_id TEXT FK`, `frame_id INT FK`, `clock_time TEXT`, `zone TEXT`, `severity TEXT`, `rule_id TEXT`, `title TEXT`, `recommendation TEXT`)
6. `frame_embeddings` (`frame_id INTEGER PK FK`, `vector BLOB`)

**Query capabilities supported:**
- **Time range:** `WHERE mission_id = ? AND timestamp_sec BETWEEN ? AND ?`
- **Object / keyword:** `JOIN frames_fts ON frames_fts.rowid = frame_events.id WHERE frames_fts MATCH ?` (e.g. `"truck OR F150"`)
- **Semantic natural language:** Cosine similarity against `frame_embeddings` (using `gemini-embedding-001` or fast deterministic TF-IDF/hashed fallback when offline).

### 3.3 Core Pipeline Flow (`app/pipeline/`)
1. **Keyframe Gatekeeper (`sampler.py`):**
   - Decodes MP4 at 1 FPS with `cv2.VideoCapture`.
   - Computes normalized grayscale pixel delta + HSV histogram delta against the previous *kept* keyframe.
   - Keeps frame if `delta >= MOTION_THRESHOLD` **or** `telemetry.zone != prev_zone` **or** `heartbeat_sec >= 10`.
   - Saves JPEG thumbnail to `data/missions/<mission_id>/frames/` and records exact `skipped_count` for benchmark reporting.
2. **Dual-Mode Scene Analyzer (`analyzer.py`):**
   - **Image mode:** Sends kept keyframe + telemetry prompt to `Gemini 2.5 Flash` (`google-genai` SDK with `response_schema=FrameAnalysis`).
   - **Text-simulator mode:** Parses incoming text descriptions (`"Frame 1: blue truck at gate"`) via Gemini Flash (or deterministic regex fallback if offline) into identical `FrameAnalysis` JSON.
3. **Temporal Entity Tracker (`tracker.py`):**
   - Normalizes labels (`"blue truck"`, `"Blue Ford F150"` $\to$ canonical entity key), tracks repeat sightings across non-adjacent timestamps, and computes consecutive-frame dwell time in the same `zone`.
4. **Hybrid Policy & Alert Engine (`rules.py` + `alerts.py`):**
   - **Hard deterministic rules (never missed):**
     - `NIGHT_PERIMETER_PERSON`: `person` detected between `00:00` and `05:00` in gate/perimeter zones $\to$ `CRITICAL`.
     - `ZONE_LOITERING`: `person` remains in same zone $\ge 3$ consecutive keyframes (or $\ge 30\text{s}$) $\to$ `CRITICAL` (`"Person loitering at main gate, 00:01."`).
     - `REPEAT_VEHICLE_ENTRY`: same vehicle seen $\ge 2$ times in patrol $\to$ `WARN` (`"Blue Ford F150 entered twice today"`).
     - `ALTITUDE_ANOMALY`: `telemetry.altitude_m < 5` or `> 120` during active patrol $\to$ `WARN`.
   - **LLM Contextual SOP:** Enriches each triggered alert with a concise, drone-aware recommendation (e.g., *"Hold drone at 15m over Main Gate, enable spotlight, and notify night guard."*).
5. **Grounded Q&A & 1-Sentence Summary (`agent/qa.py`):**
   - Exposes 4 typed read-only tools: `query_frames_by_time`, `query_frames_by_object`, `get_mission_alerts`, `get_entity_summary`.
   - Returns `{ answer: str, citations: list[FrameCitation], tools_used: list[str] }`.

### 3.4 FastAPI Endpoints (`app/main.py`)
| Method & Path | Purpose |
| :--- | :--- |
| `GET /api/health` | Health check + active analyzer mode (`live_vlm` vs `cached_fallback`) |
| `GET /api/missions` | List all pre-loaded, uploaded, and simulated missions |
| `GET /api/missions/{id}` | Full mission snapshot (summary, frames, logs, alerts, entity tracks) |
| `POST /api/missions/upload` | Upload MP4 + telemetry JSON and run the pipeline |
| `POST /api/missions/{id}/inject` | Inject a live simulated frame + telemetry packet (for instant demo testing) |
| `GET /api/missions/{id}/stream` | **SSE endpoint** streaming frame-by-frame logs, telemetry, and alerts in real time |
| `GET /api/missions/{id}/search` | Hybrid search (`q`, `object`, `zone`, `start_sec`, `end_sec`, `mode=fts\|semantic\|hybrid`) |
| `POST /api/missions/{id}/qa` | Ask follow-up question (`"What objects were in the video?"`) |
| `GET /api/experiments` | Returns measured benchmark metrics (3 ablations) & `pytest` verification summary |

---

## 4. Frontend Implementation Plan (`frontend/` — Next.js App Router + TypeScript)

### 4.1 Frontend Setup & Styling Architecture
- **Framework:** `Next.js 15` (App Router, `src/` directory, TypeScript strict mode) + `Tailwind CSS` + `lucide-react`.
- **Design System (`studio-ui-kit` principles):**
  - Clean light/studio operational workbench palette (`#FFFFFF` surfaces, `#F8FAFC` rails, `#0F172A` crisp slate typography, `1px` hairline borders, `rounded-md` corners — no bloated `rounded-full` badges).
  - Viewport-locked workbench layout on desktop with independent scrollable panels (sticky-header `FrameIndexTable`, whole-row clickability to jump the video/HUD to that frame, icon-only action buttons, and bottom-right toast alerts for newly triggered security incidents).

### 4.2 Pages & Component Responsibilities
1. **`/` (`src/app/page.tsx` — Security Ops Workbench):**
   - **Top Toolbar (`MissionBar`):** Mission switcher dropdown (`Daytime Vehicle Patrol`, `Midnight Gate Loiter`, `Custom Simulator`), **Upload MP4** button, **Inject Event** button (pre-filled quick buttons for *"Blue Ford F150 @ Garage 12:00"* and *"Person loitering @ Main Gate 00:01"*), and link to `/experiments`.
   - **Summary Strip (`SummaryBanner`):** Displays the **one-sentence AI mission summary** plus compact counters (`Frames Processed`, `VLM Calls Saved %`, `Entities Tracked`, `Active Alerts`).
   - **Left Column — Visual & Telemetry (`VideoTelemetryHud`):**
     - Plays MP4 or steps through keyframe thumbnails with frame scrubber.
     - Overlays synchronized Telemetry HUD (`Clock`, `Zone`, `GPS`, `Altitude m`, `Battery %`, `Motion Delta`).
   - **Center Column — Intelligence Feed (`AlertsPanel` + `LogsPanel`):**
     - **Alerts & Recommendations:** Severity badge (`CRITICAL` / `WARN` / `INFO`), trigger rule badge, timestamp/zone, and highlighted **Recommended Drone Action**.
     - **Security Logs:** Timestamped log stream (`"Blue Ford F150 spotted at garage, 12:00."`); clicking any log jumps the player to that frame.
   - **Bottom / Full-Width — Frame-by-Frame Index (`FrameIndexTable`):**
     - Search bar + filters: **Object tag** (`truck`, `person`), **Zone**, **Time range** (`00:00`–`00:05`), and **Search Mode** (`Keyword FTS5` vs. `Semantic`).
     - Sticky-header table showing `Frame #`, `Time`, `Zone`, `Thumbnail`, `Caption`, `Detected Objects`, `Key Status`; clicking a row seeks the player and highlights the frame.
   - **Right Drawer / Panel — Grounded Q&A Agent (`QAChatPanel`):**
     - Suggested prompt chips (*"What objects were in the video?"*, *"How many times did the blue truck enter?"*, *"Summarize midnight alerts"*).
     - Streams/renders grounded answers with clickable `[Frame #id]` citation chips that jump directly to the cited frame.
2. **`/experiments` (`src/app/experiments/page.tsx` — Experiments & Verification):**
   - Displays measured charts & comparison tables for the 3 ablation benchmarks (supporting the **30% Experimentation** rubric).
   - Shows the live `pytest` verification matrix (`truck logged correctly`, `repeat vehicle count`, `alert raised at midnight`, `time-range query`).

### 4.3 Typed API Client & Next.js Config (`frontend/src/lib/api.ts`)
- Define `API_BASE = process.env.NEXT_PUBLIC_API_URL ?? ""` (empty string when served from FastAPI static export at same origin; `http://localhost:8000` during `next dev`).
- Use native browser `EventSource(`${API_BASE}/api/missions/${id}/stream`)` for zero-buffering real-time alert/log streaming.
- Configure `next.config.ts` with `images: { unoptimized: true }` and optional `output: 'export'` so the exact same Next.js codebase can deploy either:
  - **Mode A (Single Container — Recommended for FlytBase Review):** `next build` exports static assets to `frontend/out/`, mounted by FastAPI on one container (`Render` / `Hugging Face Spaces`) — **zero CORS, single URL, single sleep cycle**.
  - **Mode B (Split Hosting):** `frontend/` on **Vercel** + `backend/` on **Render / Railway**, connected via `NEXT_PUBLIC_API_URL`.

---

## 5. Phased Execution Order & Verification Gates

| Phase | Scope | Verification Gate |
| :--- | :--- | :--- |
| **Phase 1: Backend Core** | Scaffold `backend/`, `schemas.py`, `rules.py`, `sampler.py`, `analyzer.py`, `tracker.py`, `alerts.py`. | `pytest tests/test_rules_and_tracker.py` passes (repeat truck & midnight loiter). |
| **Phase 2: Index & Q&A** | Build `index/store.py` (SQLite FTS5 + embeddings), `agent/qa.py`, `seed.py` with 2-3 sample missions. | `pytest tests/test_index_search.py` passes (time range + object + semantic queries). |
| **Phase 3: FastAPI & SSE** | Wire `main.py` REST + SSE endpoints and `test_api_endpoints.py`. | All `pytest` suites pass; `uvicorn` `/api/health` and `/api/missions` verified via `curl`/HTTP. |
| **Phase 4: Experiments** | Run `experiments/run_benchmarks.py` across sample clips and capture latency/cost/recall CSV & JSON. | Benchmark JSON saved and verified with real non-zero timings and frame counts. |
| **Phase 5: Next.js TS UI** | Scaffold `frontend/` (`npx create-next-app`), build all 6 workbench components + `/experiments` page. | `npx tsc --noEmit` + `npm run build` pass with 0 errors; UI verified in headless browser via `chrome-devtools-mcp`. |
| **Phase 6: Deploy & Submit** | Build `Dockerfile`, deploy live URL, verify cached + live flows, export Report PDF, record 5–8m voiceover video. | Live URL loads `< 3s` with no login; all 3 assignment links tested in incognito window. |

---

## 6. Prerequisites Needed Before Phase 1 Starts

1. **Python 3.14 (installed)** + virtual environment (`backend/.venv`) with `fastapi`, `uvicorn[standard]`, `opencv-python-headless`, `google-genai`, `numpy`, `pillow`, `pydantic-settings`, `pytest`, `httpx`, `python-multipart`.
2. **Node.js v24 (installed)** for `frontend/` Next.js + TypeScript build.
3. **LLM / VLM API Key:** A `GEMINI_API_KEY` (or OpenAI key if preferred) in `backend/.env` for live frame analysis & Q&A (pre-cached sample missions will also work if quota is exhausted).
4. **Hosting Target:** Render, Hugging Face Spaces (Docker), or Vercel + Render for the final public URL.
