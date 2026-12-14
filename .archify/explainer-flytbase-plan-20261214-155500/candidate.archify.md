# FlytBase Drone Security Agent: Complete Build Plan

Build a dual-mode Drone Security Analyst prototype that pairs OpenCV keyframe filtering, VLM scene understanding, and deterministic security rules. A SQLite FTS5 plus vector frame index powers the live Next.js and FastAPI workbench.

- **Dual-mode ingestion**: Processes real MP4 patrol clips with synchronized telemetry and live text-telemetry scenario injection.
- **Cross-frame reasoning**: Tracks recurring entities across the whole video and measures zone loitering dwell time.
- **Evaluator-ready delivery**: Pre-caches mission indexes for instant loading while supporting live VLM Q&A and custom uploads.
- **Experiment-driven design**: Benchmarks frame gating, vision pipelines, and hybrid alerting to win the 30 percent innovation criterion.

@answer scope="FlytBase Hiring Assignment · 2-day build · Python + React"
@meta locale=en style=product

## How does the end-to-end build plan progress? {#build-plan}

@workflow id=build-workflow title="Seven-step implementation roadmap"
| lane prep | 1. Spec & Setup |
| lane core | 2. Pipeline & Index |
| lane prove | 3. Test & Benchmark |
| lane ship | 4. UI & Submit |
| spec | Define spec & rules | backend | prep |
| data | Prepare clips & sim | external | prep |
| pipeline | Build vision & tracker | backend | core |
| index | Build hybrid index | database | core |
| verify | Run tests & ablations | security | prove |
| dashboard | Build UI & deploy | frontend | ship |
| submit | Report & 7m video | external | ship |
| spec > data | | |
| data > pipeline | FramePacket schema | emphasis |
| pipeline > index | detections + alerts | emphasis |
| index > verify | pytest + metrics | |
| verify > dashboard | FastAPI + Next.js | emphasis |
| dashboard > submit | live URL | |

@steps id=build-steps
| step-spec | Define spec & rules | Write feature value, telemetry JSON schema, and deterministic alert thresholds like midnight perimeter rules. | build-workflow | spec |
| step-data | Prepare clips & sim | Curate two sample aerial or security MP4 clips with telemetry JSON and add simulator presets for edge cases. | build-workflow | data |
| step-pipeline | Build vision & tracker | Implement OpenCV motion keyframe gating, Gemini Flash JSON captioning, repeat entity tracking, and loitering dwell logic. | build-workflow | pipeline |
| step-index | Build hybrid index | Store frames, detections, alerts, and embeddings in SQLite FTS5 for sub-50 ms time, object, and semantic queries. | build-workflow | index |
| step-verify | Run tests & ablations | Execute pytest cases for truck logging and midnight alerts, then benchmark 1-FPS VLM against motion-gated VLM. | build-workflow | verify |
| step-dashboard | Build UI & deploy | Ship the Next.js TypeScript dashboard with telemetry HUD, one-sentence summary, searchable index, Q&A chat, and hosting. | build-workflow | dashboard |
| step-submit | Report & 7m video | Export diagrams into the PDF report and record a five-to-eight-minute voiceover covering demo and prompt workflow. | build-workflow | submit |

## How does the runtime pipeline process frames and questions? {#runtime-flow}

@sequence id=frame-to-alert title="Frame ingestion to alert and Q&A"
| actor drone | Drone / Simulator | external |
| actor gate | Keyframe Gate | messagebus |
| actor vlm | Gemini Flash VLM | cloud |
| actor tracker | Temporal Tracker | backend |
| actor store | SQLite FTS5 Index | database |
| actor ui | Operator UI | frontend |
| phase | Ingestion and vision extraction |
| drone | gate | Send video frame and telemetry JSON |
| gate | vlm | Forward keyframe on motion delta | emphasis |
| vlm | tracker | Return objects, color, and caption | return |
| phase | Context memory and policy alerting |
| tracker | store | Update entity counts, zone dwell, and persist alerts | emphasis |
| store | ui | Stream logs, alerts, and SOP via SSE | return |
| phase | Grounded follow-up Q&A |
| ui | store | Query time window or object tag |
| store | ui | Return cited frames and answer | return |

@steps id=runtime-steps
| rt-ingest | Drone / Simulator | Streams either decoded MP4 frames or simulated text events paired with timestamp, zone, coordinates, and altitude. | frame-to-alert | drone |
| rt-gate | Keyframe Gate | Compares consecutive frames via OpenCV pixel and histogram delta to skip static scenes before calling the VLM. | frame-to-alert | gate |
| rt-vlm | Gemini Flash VLM | Extracts structured JSON objects, activity tags, and a concise natural-language description for changed keyframes. | frame-to-alert | vlm |
| rt-track | Temporal Tracker | Accumulates repeat entity visits and consecutive-frame dwell duration, then runs hard rules plus LLM recommendations. | frame-to-alert | tracker |
| rt-store | SQLite FTS5 Index | Indexes captions, timestamps, telemetry zones, and embeddings so filters and Q&A tools return exact frame IDs. | frame-to-alert | store |

## What data model backs frame indexing? {#data-model}

@erd id=index-schema title="SQLite frame, entity, and alert schema"
| entity mission | Mission |
| entity frame_event | FrameEvent |
| entity entity_track | EntityTrack |
| entity alert_incident | AlertIncident |
| mission.id | text | pk |
| mission.title | text | |
| mission.one_line_summary | text | |
| frame_event.id | integer | pk |
| frame_event.mission_id | text | fk | mission.id |
| frame_event.timestamp_sec | integer | |
| frame_event.zone | text | |
| frame_event.caption | text | |
| entity_track.id | integer | pk |
| entity_track.mission_id | text | fk | mission.id |
| entity_track.label | text | |
| entity_track.seen_count | integer | |
| alert_incident.id | integer | pk |
| alert_incident.frame_id | integer | fk | frame_event.id |
| alert_incident.severity | text | |
| alert_incident.recommendation | text | |

@prose id=schema-notes
Every `FrameEvent` links to its parent `Mission` and stores raw telemetry (`zone`, coordinates, altitude) beside VLM captions and an FTS5 virtual table row. `EntityTrack` keeps whole-video counts across non-adjacent timestamps, while `AlertIncident` binds rule triggers and operator recommendations to the exact `frame_id`.

## Which tech stack fits a two-day deployment? {#tech-stack}

| Layer | Selected Choice | Why It Fits |
| --- | --- | --- |
| Backend API | `FastAPI` on Python 3.11+ {good:Fast async} | Typed Pydantic schemas, SSE streaming, and OpenCV compatibility in one runtime. |
| Vision & LLM | `Gemini 2.5 Flash` + OpenCV {good:Low cost} | Native multimodal video or image reasoning with structured JSON and tool-calling Q&A. |
| Indexing | `SQLite FTS5` + NumPy vectors {good:Zero ops} | Single-file persistence supporting SQL time ranges, keyword FTS, and cosine search. |
| Frontend UI | `Next.js` App Router (`TypeScript`) | Typed drone operations workbench with Tailwind CSS and clean SSE client hooks. |
| Hosting | Vercel + Render or FastAPI Docker {caution:Check sleep} | Deploy Next.js static/SSR cleanly with pre-cached missions for zero-downtime demos. |

| Decision | Baseline Option | Chosen Hybrid Approach |
| --- | --- | --- |
| Frame sampling | Analyze every 1-FPS frame | OpenCV motion gate skips static frames {good:Saves VLM calls} |
| Alert generation | Pure LLM prompt rules | Deterministic policy rules plus LLM SOP {good:No missed midnight alerts} |
| Demo resilience | Live API calls on every load | Pre-indexed cache plus live upload and Q&A {good:Zero quota crash} |

## What prerequisites and inputs are needed? {#prerequisites}

@facts id=needed-stack
| Runtime tools | Python 3.11+, Node 20+, Docker |
| Core Python libs | fastapi, uvicorn, opencv-python-headless, google-genai, pytest |
| AI credentials | Gemini API key (with fallback to cached sample missions) |
| Sample inputs | 2 patrol MP4 clips + telemetry JSON + text simulator scripts |
| Submission links | Live deployed URL + Drive PDF report + 5 to 8 min voiceover video |

- [ ] Provision a Gemini API key in `.env` and verify `google-genai` structured output locally.
- [ ] Prepare two short patrol MP4 clips with matching telemetry JSON (`timestamp`, `zone`, `lat`, `lon`, `altitude_m`).
- [ ] Write deterministic alert rules for after-hours entry (`00:00` to `05:00`), loitering dwell, and repeat vehicle sightings.
- [ ] Verify automated `pytest` assertions for truck logging, repeat count, midnight alert, and time-object index queries.
- [ ] Deploy the Docker container publicly and confirm zero login walls or cold-start errors.

## How do experiments and scaling justify the design? {#experiments-and-scale}

```mermaid title="Illustrative VLM calls per 10-minute patrol (estimated)"
xychart-beta
  x-axis ["1-FPS Naive", "2s Fixed Interval", "Motion Gate + Cache"]
  y-axis "VLM API Calls" 0 --> 650
  bar "API Calls" [600, 300, 110]
```

The numbers above are illustrative estimates for a 10-minute patrol clip with mostly static perimeter footage; we will measure exact frame counts and recall during Step 5 benchmarks. Filtering static frames cuts VLM calls before cloud inference and enables edge-to-cloud scaling across 100 docked drones using per-dock motion filtering, an async queue (`Kafka` or `SQS`), and `Postgres` plus `pgvector`.

@callout id=eval-reminder level=warning title="Rubric focus during build"
FlytBase does not review source code. Evaluators judge only the live deployed link, the PDF report, and the 5-to-8-minute voiceover video covering both the working demo and your AI prompt workflow.
