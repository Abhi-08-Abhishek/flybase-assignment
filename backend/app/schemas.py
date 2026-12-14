from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


Severity = Literal["INFO", "WARN", "CRITICAL"]
AnalyzerMode = Literal["vlm", "simulator", "cached", "heuristic"]
SearchMode = Literal["hybrid", "fts", "semantic"]


class TelemetryPacket(BaseModel):
    timestamp_sec: int = Field(..., ge=0)
    clock_time: str = Field(..., description="Property wall-clock HH:MM or HH:MM:SS")
    zone: str = Field(..., description="Property geofence zone id, e.g. main_gate, garage")
    lat: float = 18.5204
    lon: float = 73.8567
    altitude_m: float = 18.0
    battery_pct: int = Field(88, ge=0, le=100)
    drone_mode: str = "PATROL"


class DetectedObject(BaseModel):
    category: Literal["vehicle", "person", "animal", "package", "other"]
    color: str | None = None
    label: str = Field(..., description="Human-readable label, e.g. Blue Ford F150 or Person")
    count: int = Field(1, ge=1)
    confidence: float = Field(0.9, ge=0.0, le=1.0)

    def canonical_identity(self) -> tuple[str, str]:
        """Normalize object variants into a canonical tracking key and clean display label."""
        norm = " ".join(self.label.lower().strip().split())
        if self.category == "person":
            return "person:unidentified", "Person"
        if self.category == "vehicle":
            cleaned = norm.replace("pickup truck", "truck")
            return f"vehicle:{cleaned.replace(' ', '_')}", self.label.strip()
        return f"{self.category}:{norm.replace(' ', '_')}", self.label.strip()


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
    consecutive_zone_frames: int = 1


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


class MissionDetail(BaseModel):
    mission: MissionInfo
    frames: list[IndexedFrame]
    alerts: list[AlertIncident]
    entities: list[EntityTrack]


class InjectEventRequest(BaseModel):
    frame_description: str = Field(..., min_length=3, examples=["Blue truck spotted at garage"])
    clock_time: str = Field(..., examples=["12:00"])
    zone: str = Field(..., examples=["garage"])
    altitude_m: float = 16.0
    battery_pct: int = 84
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


class QARequest(BaseModel):
    question: str = Field(..., min_length=2)


class QAResponse(BaseModel):
    question: str
    answer: str
    citations: list[FrameCitation] = Field(default_factory=list)
    tool_trace: list[ToolTraceItem] = Field(default_factory=list)
    mode: Literal["agent_tools", "grounded_fallback"] = "grounded_fallback"


class ExperimentMetricRow(BaseModel):
    strategy: str
    frames_processed: int
    vlm_calls: int
    savings_pct: float
    avg_latency_ms: float
    event_recall_pct: float
    est_cost_per_drone_hour_usd: float


class AlertBenchmarkRow(BaseModel):
    strategy: str
    scenarios_tested: int
    precision_pct: float
    recall_pct: float
    false_positives: int
    missed_criticals: int


class ExperimentsPayload(BaseModel):
    generated_at: str
    sampling_ablation: list[ExperimentMetricRow]
    vision_comparison: list[ExperimentMetricRow]
    alerting_comparison: list[AlertBenchmarkRow]
    pytest_cases: list[dict[str, str]]
