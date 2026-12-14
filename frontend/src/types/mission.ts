export type Severity = "INFO" | "WARN" | "CRITICAL";
export type SearchMode = "hybrid" | "fts" | "semantic";

export interface DetectedObject {
  category: "vehicle" | "person" | "animal" | "package" | "other";
  color: string | null;
  label: string;
  count: number;
  confidence: number;
}

export interface IndexedFrame {
  id: number;
  mission_id: string;
  frame_index: number;
  timestamp_sec: number;
  clock_time: string;
  zone: string;
  lat: number;
  lon: number;
  altitude_m: number;
  battery_pct: number;
  drone_mode: string;
  caption: string;
  log_line: string;
  activity: string;
  objects: DetectedObject[];
  image_url: string | null;
  motion_score: number;
  is_keyframe: boolean;
  analyzer_mode: string;
  score: number | null;
}

export interface EntityTrack {
  id: number | null;
  mission_id: string;
  canonical_key: string;
  display_label: string;
  category: string;
  seen_count: number;
  first_seen: string;
  last_seen: string;
  zones_visited: string[];
  consecutive_zone_frames: number;
}

export interface AlertIncident {
  id: number | null;
  mission_id: string;
  frame_id: number;
  clock_time: string;
  zone: string;
  severity: Severity;
  rule_id: string;
  title: string;
  recommendation: string;
}

export interface MissionInfo {
  id: string;
  title: string;
  source_type: "video" | "simulator" | "hybrid";
  one_line_summary: string;
  video_url: string | null;
  total_frames: number;
  keyframes_analyzed: number;
  vlm_savings_pct: number;
  alert_count: number;
  created_at: string;
}

export interface MissionDetail {
  mission: MissionInfo;
  frames: IndexedFrame[];
  alerts: AlertIncident[];
  entities: EntityTrack[];
}

export interface InjectEventRequest {
  frame_description: string;
  clock_time: string;
  zone: string;
  altitude_m: number;
  battery_pct: number;
  drone_mode: string;
}

export interface InjectEventResponse {
  frame: IndexedFrame;
  alerts: AlertIncident[];
  entities: EntityTrack[];
  one_line_summary: string;
}

export interface SearchResponse {
  query: string;
  mode: SearchMode;
  total: number;
  results: IndexedFrame[];
}

export interface FrameCitation {
  frame_id: number;
  clock_time: string;
  zone: string;
  log_line: string;
}

export interface ToolTraceItem {
  tool_name: string;
  arguments: Record<string, unknown>;
  result_summary: string;
}

export interface QAResponse {
  question: string;
  answer: string;
  citations: FrameCitation[];
  tool_trace: ToolTraceItem[];
  mode: "agent_tools" | "grounded_fallback";
}

export interface ExperimentMetricRow {
  strategy: string;
  frames_processed: number;
  vlm_calls: number;
  savings_pct: floatOrNum;
  avg_latency_ms: floatOrNum;
  event_recall_pct: floatOrNum;
  est_cost_per_drone_hour_usd: floatOrNum;
}

type floatOrNum = number;

export interface AlertBenchmarkRow {
  strategy: string;
  scenarios_tested: number;
  precision_pct: number;
  recall_pct: number;
  false_positives: number;
  missed_criticals: number;
}

export interface ExperimentsPayload {
  generated_at: string;
  sampling_ablation: ExperimentMetricRow[];
  vision_comparison: ExperimentMetricRow[];
  alerting_comparison: AlertBenchmarkRow[];
  pytest_cases: Array<{ test: string; status: string; coverage: string }>;
}
