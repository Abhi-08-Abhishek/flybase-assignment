export type Severity = "INFO" | "WARN" | "CRITICAL";
export type SearchMode = "hybrid" | "fts" | "semantic";

export interface DetectedObject {
  category: "vehicle" | "person" | "animal" | "package" | "other";
  color: string | null;
  label: string;
  count: number;
  confidence: number;
  track_ref: string | null;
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
  hazards: string[];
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
  ref: string;
  max_count: number;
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
  is_demo: boolean;
  status: "processing" | "ready" | "failed";
  status_detail: string;
  expected_frames: number;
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

export interface SiteZone {
  id: string;
  label: string;
  lat: number;
  lon: number;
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
  fallback_reason: string | null;
}

export interface ExperimentMetricRow {
  strategy: string;
  frames_processed: number;
  keyframes: number;
  vlm_calls: number;
  savings_pct: floatOrNum;
  avg_latency_ms: floatOrNum;
  event_recall_pct: floatOrNum | null;
  est_cost_per_drone_hour_usd: floatOrNum;
  evidence: string;
}

type floatOrNum = number;

export interface AlertBenchmarkRow {
  strategy: string;
  scenarios_tested: number;
  precision_pct: number;
  recall_pct: number;
  false_positives: number;
  missed_criticals: number;
  missed_events: number;
}

export interface VisionRun {
  clip: string;
  method: string;
  method_name: string;
  keyframes: number;
  calls: number;
  median_call_seconds: number | null;
  input_tokens: number;
  output_tokens: number;
  usd: number;
  keyframes_unavailable: number;
  distinct_vehicles: number;
  vehicle_groups: string[];
  score: null | {
    frames_scored: number;
    people_exact_pct: number | null;
    people_mean_error: number | null;
    vehicle_precision_pct: number | null;
    vehicle_recall_pct: number | null;
    distinct_vehicle_error: number;
    worst_frames: Array<{ frame_index: number; expected_people: number; found_people: number; expected_vehicles: string[]; found_vehicles: string[] }>;
  };
}

export interface VisionRuns {
  model: string;
  generated_at: string;
  usd_per_m_input: number;
  usd_per_m_output: number;
  clips: Record<string, { name: string; source: string }>;
  runs: VisionRun[];
}

export interface ExperimentsPayload {
  generated_at: string;
  sampling_ablation: ExperimentMetricRow[];
  vision_comparison: ExperimentMetricRow[];
  alerting_comparison: AlertBenchmarkRow[];
  pytest_cases: Array<{ test: string; status: string; coverage: string }>;
  dataset_description: string;
  methodology: string;
  vision_runs: VisionRuns | null;
  scenario_results: Array<{scenario: string; expected_rules: string[]; actual_rules: string[]; passed: boolean}>;
}
