# Drone Security Analyst

An agent that watches patrol video, logs what it sees, raises alerts and answers questions with links to the evidence.

**Live app:** https://drone-security-analyst-9pvp.onrender.com (free server: the first visit can take about a minute)

![Architecture](docs/diagrams/architecture.svg)

- **Burst analysis:** Gemini sees 6 frames in one call, with a list of objects already seen.
- **Object memory:** one van stays one van. Code checks the AI's matches.
- **Fixed alert rules:** fire, explosion, gas leak, weapon, break-in, person down, loitering, night intruder, returning vehicle, low battery, unsafe altitude.
- **Live results:** videos are processed in the background. Logs and alerts appear as they are found.
- **Hybrid evidence index & Q&A:** Mission data, FTS (`GIN tsvector`), alerts, and object tracks live in **PostgreSQL** (`DATABASE_URL`); `768`-dim `gemini-embedding-001` frame embeddings live in **Pinecone Serverless**; MP4/JPEG media stays on disk (`MISSIONS_DIR`). Questions run Gemini tool calling over hybrid PostgreSQL + Pinecone retrieval with `[Frame #id]` verification (or deterministic FTS lookups offline).
- **Works offline without VLM calls:** Samples, typed events, PostgreSQL FTS search, and grounded fallback Q&A work without AI calls; live video captioning, embeddings, and AI Q&A use Gemini.

Read the [feature spec](docs/FEATURE_SPEC.md) and the [report](docs/SUBMISSION_REPORT.md), which has the measurements and limits.

## Run it

Needs Python 3.11+ and Node.js 22+. In PowerShell, from the project folder:

```powershell
cd frontend
npm ci
$env:NEXT_OUTPUT_EXPORT='1'
npm run build
cd ../backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
Copy-Item .env.example .env   # then set GEMINI_API_KEY, DATABASE_URL, PINECONE_API_KEY, PINECONE_INDEX_NAME
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 9005
```

Open http://localhost:9005. To work on the interface, run `npm run dev` in `frontend` and open http://localhost:3005.

With Docker: create `backend/.env` first, then run `docker compose up --build`.

## Telemetry

Paste this with a video upload to set the zone and time through the flight. `altitude_m`, `battery_pct` and GPS are optional.

```json
[
  {"timestamp_sec": 0, "clock_time": "23:40:00", "zone": "main_gate", "altitude_m": 18, "battery_pct": 88},
  {"timestamp_sec": 15, "clock_time": "23:40:15", "zone": "garage", "altitude_m": 18, "battery_pct": 86}
]
```

## Test and measure

From `backend` (requires `DATABASE_URL` pointing to PostgreSQL; unit tests use an isolated `test_suite` schema and never touch production data or call Gemini/Pinecone):

```powershell
.\.venv\Scripts\python.exe -m experiments.verify           # runs all tests and refreshes results shown on Experiments
.\.venv\Scripts\python.exe -m experiments.evaluate_vision  # compares three AI methods; needs a key and costs a few cents
```

Run `experiments.verify` after every backend change, because the Experiments page hides verification results from older code hashes.

## Deploy

On Render: **New → Blueprint**, choose this repository and set `GEMINI_API_KEY`, `DATABASE_URL`, and `PINECONE_API_KEY` (`PINECONE_INDEX_NAME` defaults to `flytbase-drone-frames`). `render.yaml` uses the free web plan: it sleeps after 15 quiet minutes, and uploaded MP4/JPEG files in `/tmp/drone/missions` are temporary while metadata and vectors live in PostgreSQL + Pinecone (`gemini-embedding-001`, 768-dim).

Any host that runs one container also works. Set `GEMINI_API_KEY`, `DATABASE_URL`, and `PINECONE_API_KEY` as secrets, and `GEMINI_RPM` to your plan's calls per minute. `GEMINI_DAILY_CALLS` and `MAX_STORED_UPLOADS` limit cost and disk use.

Serverless hosts such as Vercel are not suitable: their instances do not share media folders or keep background analysis threads alive.

Run **one** instance while media files are stored locally under `MISSIONS_DIR`. The demo has no login, so every visitor can see uploaded videos. Do not upload private footage.

## Credits

Sample video: [Intel sample-videos](https://github.com/intel-iot-devkit/sample-videos), CC BY 4.0. Details are in [CREDITS.md](backend/seed/car_park/CREDITS.md).
