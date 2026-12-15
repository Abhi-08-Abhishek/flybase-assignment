import type {
  ExperimentsPayload,
  InjectEventRequest,
  InjectEventResponse,
  MissionDetail,
  MissionInfo,
  QAResponse,
  SearchMode,
  SearchResponse,
  SiteZone,
} from "@/types/mission";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ??
  (typeof window !== "undefined" && window.location.port === "3005"
    ? "http://localhost:9005"
    : "");

export function mediaUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${API_BASE}${path}`;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = Array.isArray(body.detail)
        ? body.detail.map((item: {msg?: string}) => item.msg ?? "Invalid input").join("; ")
        : String(body.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () =>
    apiFetch<{ status: string; vlm_configured: boolean; vlm_model: string; missions_count: number; storage_mode: string; max_upload_mb: number; max_video_seconds: number }>(
      "/api/health"
    ),
  site: () => apiFetch<SiteZone[]>("/api/site"),
  listMissions: () => apiFetch<MissionInfo[]>("/api/missions"),
  getMission: (id: string) => apiFetch<MissionDetail>(`/api/missions/${encodeURIComponent(id)}`),
  createSimulator: (title?: string) =>
    apiFetch<MissionDetail>(
      `/api/missions/simulator${title ? `?title=${encodeURIComponent(title)}` : ""}`,
      { method: "POST" }
    ),
  deleteMission: (id: string) =>
    apiFetch<{ status: string; mission_id: string }>(`/api/missions/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
  injectEvent: (missionId: string, body: InjectEventRequest) =>
    apiFetch<InjectEventResponse>(`/api/missions/${encodeURIComponent(missionId)}/inject`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  uploadMission: (formData: FormData) =>
    apiFetch<MissionDetail>("/api/missions/upload", {
      method: "POST",
      body: formData,
    }),
  searchFrames: (
    missionId: string,
    params: {
      q?: string;
      object_tag?: string;
      zone?: string;
      from_clock?: string;
      to_clock?: string;
      mode?: SearchMode;
    }
  ) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set("q", params.q);
    if (params.object_tag) qs.set("object_tag", params.object_tag);
    if (params.zone) qs.set("zone", params.zone);
    if (params.from_clock) qs.set("from_clock", params.from_clock);
    if (params.to_clock) qs.set("to_clock", params.to_clock);
    if (params.mode) qs.set("mode", params.mode);
    return apiFetch<SearchResponse>(
      `/api/missions/${encodeURIComponent(missionId)}/search?${qs.toString()}`
    );
  },
  askQuestion: (missionId: string, question: string, history: { question: string; answer: string }[]) =>
    apiFetch<QAResponse>(`/api/missions/${encodeURIComponent(missionId)}/qa`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history }),
    }),
  getExperiments: () => apiFetch<ExperimentsPayload>("/api/experiments"),
  streamUrl: (missionId: string, delayMs = 200) =>
    `${API_BASE}/api/missions/${encodeURIComponent(missionId)}/stream?delay_ms=${delayMs}`,
};
