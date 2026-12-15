from __future__ import annotations

from typing import Annotated, Any, Literal
from pydantic import BaseModel, Field, StringConstraints, model_validator

from .site import ZONES


Severity = Literal["INFO", "WARN", "CRITICAL"]
AnalyzerMode = Literal["vlm", "simulator", "cached", "heuristic", "unavailable"]
Hazard = Literal["fire", "smoke", "weapon", "intrusion", "person_down", "explosion", "gas_leak"]
PersonBehavior = Literal["none", "moving", "stationary", "loitering"]
SearchMode = Literal["hybrid", "fts", "semantic"]
ClockTime = Annotated[str, StringConstraints(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$")]
ZoneName = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=80)]


class TelemetryPacket(BaseModel):
    timestamp_sec: int = Field(..., ge=0)
    clock_time: ClockTime = Field(..., description="Property wall-clock HH:MM or HH:MM:SS")
    zone: ZoneName = Field(..., description="Property geofence zone id, e.g. main_gate, garage")
    lat: float = Field(18.5204, ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(73.8567, ge=-180, le=180, allow_inf_nan=False)
    altitude_m: float = Field(18.0, ge=0, le=10000, allow_inf_nan=False)
    battery_pct: int = Field(88, ge=0, le=100)
    drone_mode: str = "PATROL"

    @model_validator(mode="after")
    def _position_from_zone(self) -> "TelemetryPacket":
        """Without GPS, place the drone at its zone."""
        if not {"lat", "lon"} & self.model_fields_set and (zone := ZONES.get(self.zone)):
            self.lat, self.lon = zone.lat, zone.lon
        return self


class DetectedObject(BaseModel):
    category: Literal["vehicle", "person", "animal", "package", "other"]
    color: str | None = None
    label: str = Field(..., description="Human-readable label, e.g. Blue Ford F150 or Person")
    count: int = Field(1, ge=1)
    confidence: float = Field(0.9, ge=0.0, le=1.0)
    track_ref: str | None = Field(None, description="Reference of an already known object, e.g. V1")


class BoundingBox(BaseModel):
    x: float
    y: float
    w: float
    h: float
    label: str


class FrameAnalysis(BaseModel):
    caption: str
    objects: list[DetectedObject] = Field(default_factory=list)
    activity: str = "monitoring"
    person_behavior: PersonBehavior = "none"
    hazards: list[Hazard] = Field(default_factory=list)
    log_line: str = ""
    analyzer_mode: AnalyzerMode = "heuristic"


class FramePacket(BaseModel):
    frame_index: int = Field(..., ge=0)
    mission_id: str
    telemetry: TelemetryPacket
    image_path: str | None = None
    image_url: str | None = None
    raw_text: str | None = None
    motion_score: float = 0.0
    is_keyframe: bool = True
    motion_boxes: list[BoundingBox] = Field(default_factory=list)


class IndexedFrame(BaseModel):
    id: int
    mission_id: str
    frame_index: int
    timestamp_sec: int
    clock_time: str
    zone: str
    lat: float
    lon: float
    altitude_m: float
    battery_pct: int
    drone_mode: str
    caption: str
    log_line: str
    activity: str
    objects: list[DetectedObject]
    hazards: list[Hazard] = Field(default_factory=list)
    image_url: str | None = None
    motion_score: float = 0.0
    is_keyframe: bool = True
    analyzer_mode: str = "cached"
    score: float | None = None


class EntityTrack(BaseModel):
    id: int | None = None
    mission_id: str
    canonical_key: str
    display_label: str
    category: str
    seen_count: int
    first_seen: str
    last_seen: str
    zones_visited: list[str]
    ref: str = ""
    max_count: int = 1


class AlertIncident(BaseModel):
    id: int | None = None
    mission_id: str
    frame_id: int
    clock_time: str
    zone: str
    severity: Severity
    rule_id: str
    title: str
    recommendation: str
    subject: str = Field("", exclude=True, description="What the incident is about; used only to avoid repeats")


class MissionInfo(BaseModel):
    id: str
    title: str
    source_type: Literal["video", "simulator", "hybrid"]
    one_line_summary: str
    video_url: str | None = None
    total_frames: int = 0
    keyframes_analyzed: int = 0
    vlm_savings_pct: float = 0.0
    alert_count: int = 0
    created_at: str
    is_demo: bool = False
    status: Literal["processing", "ready", "failed"] = "ready"
    status_detail: str = ""
    expected_frames: int = 0


class MissionDetail(BaseModel):
    mission: MissionInfo
    frames: list[IndexedFrame]
    alerts: list[AlertIncident]
    entities: list[EntityTrack]


class InjectEventRequest(BaseModel):
    frame_description: str = Field(..., min_length=3, max_length=2000, examples=["Blue truck spotted at garage"])
    clock_time: ClockTime = Field(..., examples=["12:00"])
    zone: ZoneName = Field(..., examples=["garage"])
    altitude_m: float = Field(16.0, ge=0, le=10000, allow_inf_nan=False)
    battery_pct: int = Field(84, ge=0, le=100)
    drone_mode: str = "PATROL"


class InjectEventResponse(BaseModel):
    frame: IndexedFrame
    alerts: list[AlertIncident]
    entities: list[EntityTrack]
    one_line_summary: str


class SearchResponse(BaseModel):
    query: str
    mode: SearchMode
    total: int
    results: list[IndexedFrame]


class FrameCitation(BaseModel):
    frame_id: int
    clock_time: str
    zone: str
    log_line: str


class ToolTraceItem(BaseModel):
    tool_name: str
    arguments: dict[str, Any]
    result_summary: str


class QATurn(BaseModel):
    question: str = Field(..., max_length=2000)
    answer: str = Field(..., max_length=8000)


class QARequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    history: list[QATurn] = Field(default_factory=list, max_length=50)


class QAResponse(BaseModel):
    question: str
    answer: str
    citations: list[FrameCitation] = Field(default_factory=list)
    tool_trace: list[ToolTraceItem] = Field(default_factory=list)
    mode: Literal["agent_tools", "grounded_fallback"] = "grounded_fallback"
    fallback_reason: str | None = None


class ExperimentMetricRow(BaseModel):
    strategy: str
    frames_processed: int
    keyframes: int
    vlm_calls: int
    savings_pct: float
    avg_latency_ms: float
    event_recall_pct: float | None = None
    est_cost_per_drone_hour_usd: float
    evidence: str


class AlertBenchmarkRow(BaseModel):
    strategy: str
    scenarios_tested: int
    precision_pct: float
    recall_pct: float
    false_positives: int
    missed_criticals: int
    missed_events: int = 0


class ExperimentsPayload(BaseModel):
    generated_at: str
    sampling_ablation: list[ExperimentMetricRow]
    vision_comparison: list[ExperimentMetricRow]
    alerting_comparison: list[AlertBenchmarkRow]
    pytest_cases: list[dict[str, str]]
    dataset_description: str = ""
    methodology: str = ""
    vision_runs: dict[str, Any] | None = None
    scenario_results: list[dict[str, Any]] = Field(default_factory=list)
