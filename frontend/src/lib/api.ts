import axios, { type AxiosRequestConfig } from "axios";
import type {
  AlertRule,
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

// Without a setting: the backend serves this page itself, except on the development port.
const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ??
  (typeof window !== "undefined" && window.location.port === "3005" ? "http://localhost:9005" : "");

const http = axios.create({
  baseURL: API_BASE,
});

export function mediaUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${API_BASE}${path}`;
}

function formatError(err: unknown): Error {
  if (axios.isAxiosError(err)) {
    const body = err.response?.data as { detail?: unknown } | undefined;
    if (body?.detail) {
      const detail = Array.isArray(body.detail)
        ? body.detail.map((item: { msg?: string }) => item.msg ?? "Invalid input").join("; ")
        : String(body.detail);
      return new Error(detail);
    }
    if (err.response) {
      return new Error(`Request failed (${err.response.status})`);
    }
  }
  return err instanceof Error ? err : new Error("Request failed");
}

async function request<T>(config: AxiosRequestConfig): Promise<T> {
  try {
    const res = await http.request<T>(config);
    return res.data;
  } catch (err) {
    throw formatError(err);
  }
}

export const api = {
  health: () =>
    request<{
      status: string;
      vlm_configured: boolean;
      vlm_model: string;
      embed_model: string;
      frames_waiting_for_vectors: number;
      missions_count: number;
      storage_mode: string;
      media_ephemeral: boolean;
      max_upload_mb: number;
      max_video_seconds: number;
    }>({ method: "GET", url: "/api/health" }),
  site: () => request<SiteZone[]>({ method: "GET", url: "/api/site" }),
  rules: () => request<AlertRule[]>({ method: "GET", url: "/api/rules" }),
  listMissions: () => request<MissionInfo[]>({ method: "GET", url: "/api/missions" }),
  getMission: (id: string) =>
    request<MissionDetail>({ method: "GET", url: `/api/missions/${encodeURIComponent(id)}` }),
  createSimulator: (title?: string) =>
    request<MissionDetail>({
      method: "POST",
      url: "/api/missions/simulator",
      params: title ? { title } : undefined,
    }),
  deleteMission: (id: string) =>
    request<{ status: string; mission_id: string }>({
      method: "DELETE",
      url: `/api/missions/${encodeURIComponent(id)}`,
    }),
  retryMission: (id: string) =>
    request<MissionDetail>({ method: "POST", url: `/api/missions/${encodeURIComponent(id)}/retry` }),
  removeAlert: (missionId: string, alertId: number) =>
    request<MissionDetail>({ method: "DELETE", url: `/api/missions/${encodeURIComponent(missionId)}/alerts/${alertId}` }),
  removeObject: (missionId: string, ref: string) =>
    request<MissionDetail>({ method: "DELETE", url: `/api/missions/${encodeURIComponent(missionId)}/objects/${encodeURIComponent(ref)}` }),
  injectEvent: (missionId: string, body: InjectEventRequest) =>
    request<InjectEventResponse>({
      method: "POST",
      url: `/api/missions/${encodeURIComponent(missionId)}/inject`,
      data: body,
    }),
  uploadMission: (formData: FormData) =>
    request<MissionDetail>({
      method: "POST",
      url: "/api/missions/upload",
      data: formData,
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
  ) =>
    request<SearchResponse>({
      method: "GET",
      url: `/api/missions/${encodeURIComponent(missionId)}/search`,
      params: {
        ...(params.q ? { q: params.q } : {}),
        ...(params.object_tag ? { object_tag: params.object_tag } : {}),
        ...(params.zone ? { zone: params.zone } : {}),
        ...(params.from_clock ? { from_clock: params.from_clock } : {}),
        ...(params.to_clock ? { to_clock: params.to_clock } : {}),
        ...(params.mode ? { mode: params.mode } : {}),
      },
    }),
  askQuestion: (missionId: string, question: string, history: { question: string; answer: string }[]) =>
    request<QAResponse>({
      method: "POST",
      url: `/api/missions/${encodeURIComponent(missionId)}/qa`,
      data: { question, history },
    }),
  getExperiments: () => request<ExperimentsPayload>({ method: "GET", url: "/api/experiments" }),
  streamUrl: (missionId: string, delayMs: number) =>
    `${API_BASE}/api/missions/${encodeURIComponent(missionId)}/stream?delay_ms=${delayMs}`,
};
