# Drone Security Analyst

An agent that watches patrol video, logs what it sees, raises alerts and answers questions with links to the evidence.

**Live app:** https://drone-security-analyst-9pvp.onrender.com (free server: the first visit can take about a minute)

![Architecture](docs/diagrams/architecture.svg)

- **Burst analysis:** Gemini sees 6 frames in one call, with a list of objects already seen.
- **Object memory:** one van stays one van. Code checks the AI's matches.
- **Fixed alert rules:** fire, explosion, gas leak, weapon, break-in, person down, loitering, night intruder, returning vehicle, low battery, unsafe altitude.
- **Live results:** videos are processed in the background. Logs and alerts appear as they are found.
- **Questions:** answers come from read-only lookups and link to frames.
- **Works without an AI key:** samples, typed events, search and basic questions. Only new video analysis needs a key.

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
Copy-Item .env.example .env   # then add GEMINI_API_KEY (optional)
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

From `backend`:

```powershell
.\.venv\Scripts\python.exe -m experiments.verify           # all tests; saves the results shown on the Experiments page
.\.venv\Scripts\python.exe -m experiments.evaluate_vision  # compares three AI methods; needs a key and costs a few cents
```

Tests never call the AI. Run `experiments.verify` after every backend change, because the page hides results from older code.

## Deploy

On Render: **New → Blueprint**, choose this repository and enter `GEMINI_API_KEY`. `render.yaml` uses the free plan: it sleeps after 15 quiet minutes, and uploads are temporary. The file explains how to use a paid plan with a disk.

Any host that runs one container also works. Set `GEMINI_API_KEY` as a secret, and `GEMINI_RPM` to your plan's calls per minute. `GEMINI_DAILY_CALLS` and `MAX_STORED_UPLOADS` limit cost and disk use.

Serverless hosts such as Vercel are not suitable: their instances do not share files, so uploads disappear.

Run **one** instance: missions live in SQLite and local files. The demo has no login, so every visitor can see uploaded videos. Do not upload private footage.

## Credits

Sample video: [Intel sample-videos](https://github.com/intel-iot-devkit/sample-videos), CC BY 4.0. Details are in [CREDITS.md](backend/seed/car_park/CREDITS.md).
