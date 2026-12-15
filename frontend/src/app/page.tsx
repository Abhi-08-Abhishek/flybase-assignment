"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Plus, RotateCw, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { FrameIndexTable } from "@/components/FrameIndexTable";
import { EventLog, Findings } from "@/components/IntelligencePanels";
import { EventModal, UploadForm } from "@/components/PatrolForms";
import { QAChatPanel } from "@/components/QAChatPanel";
import { SiteMap } from "@/components/SiteMap";
import { VideoTelemetryHud } from "@/components/VideoTelemetryHud";
import { useFeedback } from "@/components/ui/FeedbackProvider";
import { DroneMark, IconButton, ProgressCircle, StatusPill } from "@/components/ui/Primitives";
import { Select } from "@/components/ui/Select";
import type {
  AlertIncident,
  EntityTrack,
  IndexedFrame,
  InjectEventResponse,
  MissionDetail,
  MissionInfo,
} from "@/types/mission";

/** Shown at once when a patrol is opened, until its data arrives. */
function PatrolSkeleton({ title }: { title: string }) {
  const block = "animate-pulse rounded-2xl bg-slate-200/70";
  return (
    <div role="status" aria-label={`Opening ${title}`} className="mx-auto grid max-w-[1560px] gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
      <div className="space-y-5">
        <p className="text-[18px] leading-6 font-medium text-slate-500">Opening {title}</p>
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(300px,35%)]">
          <div className="h-[420px] animate-pulse rounded-[20px] bg-slate-900/85 lg:h-[calc(100vh-220px)]" />
          <div className={`${block} h-40 lg:h-auto`} />
        </div>
      </div>
      <div className={`${block} hidden xl:block`} />
    </div>
  );
}

export default function SecurityWorkbenchPage() {
  const { alert, confirm } = useFeedback();
  const [missions, setMissions] = useState<MissionInfo[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [detail, setDetail] = useState<MissionDetail | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [vlmReady, setVlmReady] = useState<boolean | null>(null); // null: the server did not answer
  const [mediaTemporary, setMediaTemporary] = useState(false);
  const [limits, setLimits] = useState({max_upload_mb: 100, max_video_seconds: 600});
  const [streaming, setStreaming] = useState(false);
  const [offline, setOffline] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [opening, setOpening] = useState(""); // The patrol that is being fetched.
  const openingRef = useRef("");
  const [eventOpen, setEventOpen] = useState(false);
  const eventSourceRef = useRef<EventSource | null>(null);

  /** Back to the first screen, where a video is uploaded. */
  const showUpload = useCallback(() => {
    eventSourceRef.current?.close();
    setStreaming(false);
    openingRef.current = "";
    setOpening("");
    setSelectedId("");
    setDetail(null);
  }, []);

  const notifyIncident = useCallback((a: AlertIncident) => {
    if (a.severity === "CRITICAL") alert.error(a.title, `Critical alert at ${a.clock_time}`);
    else alert.warning(a.title, `Warning at ${a.clock_time}`);
  }, [alert]);

  const loadMission = useCallback(
    async (missionId: string) => {
      openingRef.current = missionId;
      setOpening(missionId); // Answer the click at once.
      setDetail(null);
      try {
        const d = await api.getMission(missionId);
        if (openingRef.current !== missionId) return; // Another patrol was chosen meanwhile.
        setDetail(d);
        setActiveIndex(0);
        setOpening("");
      } catch (err) {
        if (openingRef.current !== missionId) return;
        showUpload();
        alert.error(
          err instanceof Error ? err.message : "Failed to load mission",
          "Patrol not opened"
        );
      }
    },
    [alert, showUpload]
  );

  useEffect(() => {
    let active = true;
    (async () => {
      setLoading(true);
      try {
        const health = api.health().then((h) => {
          if (!active) return;
          setVlmReady(h.vlm_configured);
          setMediaTemporary(h.media_ephemeral);
          setLimits({ max_upload_mb: h.max_upload_mb, max_video_seconds: h.max_video_seconds });
        });
        const list = api.listMissions().then((found) => {
          if (!active) return;
          setMissions((prev) => [...prev.filter((p) => !found.some((m) => m.id === p.id)), ...found]);
          setLoading(false); // The status of the server may come later.
        });
        await Promise.all([health, list]);
      } catch (err) {
        if (active) {
          alert.error(
            err instanceof Error ? err.message : "Backend API unreachable",
            "Connection Error"
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
      eventSourceRef.current?.close();
    };
  }, [alert]);

  // While a video is being analysed, fetch new results until it is ready or failed.
  useEffect(() => {
    if (detail?.mission.status !== "processing") return;
    let active = true;
    const timer = window.setTimeout(async () => {
      try {
        const next = await api.getMission(detail.mission.id);
        if (!active) return;
        setOffline(false);
        const known = new Set(detail.alerts.map((a) => a.id));
        next.alerts.filter((a) => !known.has(a.id)).forEach(notifyIncident);
        if (next.mission.status === "ready") alert.success(next.mission.one_line_summary, "Analysis finished");
        // Follow the newest frame unless the operator went back to an earlier one.
        setActiveIndex((index) => index >= detail.frames.length - 1 ? Math.max(0, next.frames.length - 1) : index);
        setDetail(next);
        setMissions((prev) => prev.map((m) => (m.id === next.mission.id ? next.mission : m)));
      } catch (err) {
        if (!active) return;
        if (err instanceof Error && err.message === "Mission not found") {
          const list = await api.listMissions().catch(() => [] as MissionInfo[]);
          if (!active) return;
          setMissions(list);
          alert.error("This patrol is no longer on the server. It was deleted, or the server restarted.", "Patrol not found");
          showUpload();
        } else {
          setOffline(true);
          setDetail({ ...detail }); // Connection problem: try again after the next pause.
        }
      }
    }, 1500);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [detail, alert, showUpload, notifyIncident]);

  const handleSelectMission = async (id: string) => {
    eventSourceRef.current?.close();
    setStreaming(false);
    setSelectedId(id);
    await loadMission(id);
  };

  const handleJumpToFrameId = (frameId: number) => {
    if (!detail) return;
    const idx = detail.frames.findIndex((f) => f.id === frameId);
    if (idx >= 0) setActiveIndex(idx);
  };

  const handleStartStream = () => {
    if (!detail || streaming) return;
    eventSourceRef.current?.close();
    setStreaming(true);
    setActiveIndex(0);

    const es = new EventSource(api.streamUrl(detail.mission.id, 260));
    eventSourceRef.current = es;
    let frameCursor = 0;

    es.addEventListener("frame_event", (ev) => {
      const payload = JSON.parse((ev as MessageEvent).data) as {
        frame: IndexedFrame;
        alerts: AlertIncident[];
      };
      setActiveIndex(frameCursor);
      frameCursor += 1;
      payload.alerts.forEach(notifyIncident);
    });

    es.addEventListener("mission_complete", () => {
      setStreaming(false);
      es.close();
      alert.success("Replay finished.");
    });

    es.onerror = () => {
      setStreaming(false);
      es.close();
    };
  };

  const handleInjected = (res: InjectEventResponse, createdMission?: MissionDetail) => {
    if (createdMission) {
      const nextFrames = [res.frame];
      const nextAlerts = res.alerts;
      const updatedMission: MissionInfo = {
        ...createdMission.mission,
        total_frames: 1,
        keyframes_analyzed: 1,
        alert_count: nextAlerts.length,
        one_line_summary: res.one_line_summary,
      };
      setMissions((prev) => [updatedMission, ...prev]);
      setSelectedId(updatedMission.id);
      setDetail({
        mission: updatedMission,
        frames: nextFrames,
        alerts: nextAlerts,
        entities: res.entities,
      });
      setActiveIndex(0);
      return;
    }

    setDetail((prev) => {
      if (!prev) return prev;
      const nextFrames = [...prev.frames, res.frame];
      const nextAlerts = [...res.alerts, ...prev.alerts];
      setActiveIndex(nextFrames.length - 1);
      return {
        mission: {
          ...prev.mission,
          total_frames: nextFrames.length,
          keyframes_analyzed: prev.mission.keyframes_analyzed + 1,
          alert_count: nextAlerts.length,
          one_line_summary: res.one_line_summary,
        },
        frames: nextFrames,
        alerts: nextAlerts,
        entities: res.entities,
      };
    });
  };

  const handleDelete = async (id: string, title: string) => {
    const ok = await confirm({
      title: "Delete patrol",
      description: `Remove "${title}" with its video, log and alerts? This cannot be undone.`,
      confirmLabel: "Delete",
    });
    if (!ok) return;
    try {
      await api.deleteMission(id);
      setMissions((prev) => prev.filter((m) => m.id !== id));
      if (selectedId === id) showUpload();
      alert.success("Patrol deleted.");
    } catch (err) {
      alert.error(err instanceof Error ? err.message : "Delete failed", "Delete Error");
    }
  };

  const handleRemove = async (name: string, note: string, remove: () => Promise<MissionDetail>) => {
    const ok = await confirm({ title: `Delete "${name}"?`, description: `${note} This cannot be undone.`, confirmLabel: "Delete" });
    if (!ok) return;
    try {
      const next = await remove();
      setDetail(next);
      setMissions((prev) => prev.map((m) => (m.id === next.mission.id ? next.mission : m)));
      alert.success("Deleted.");
    } catch (err) {
      alert.error(err instanceof Error ? err.message : "Delete failed", "Not deleted");
    }
  };

  const handleRetry = async ({ mission, frames }: MissionDetail) => {
    if (frames.some((f) => f.analyzer_mode === "simulator") && !(await confirm({
      title: "Analyse the video again?",
      description: "The events you typed in this patrol are removed, because the patrol starts from the beginning.",
      confirmLabel: "Analyse again",
    }))) return;
    setRetrying(true);
    try {
      const next = await api.retryMission(mission.id);
      setDetail(next);
      setActiveIndex(0);
      setMissions((prev) => prev.map((m) => (m.id === next.mission.id ? next.mission : m)));
    } catch (err) {
      alert.error(err instanceof Error ? err.message : "Could not start", "Not started");
    } finally {
      setRetrying(false);
    }
  };

  const handleUploaded = (uploaded: MissionDetail) => {
    setMissions((prev) => [uploaded.mission, ...prev]);
    setSelectedId(uploaded.mission.id);
    setDetail(uploaded);
    setActiveIndex(0);
  };

  const closeEvent = useCallback(() => setEventOpen(false), []);
  const activeFrame = detail?.frames[activeIndex] ?? null;
  const progress = detail ? Math.min(100, Math.floor((100 * detail.frames.length) / Math.max(1, detail.mission.expected_frames))) : 0;

  return (
    <div className="flex min-h-screen flex-col md:h-screen md:overflow-hidden">
      <header className="z-30 flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 sm:px-6">
        <div className="flex items-center gap-3">
          <button type="button" onClick={showUpload} title="Start page" className="flex items-center gap-2.5 rounded-lg">
            <DroneMark />
            <h1 className="text-[16px] leading-6 font-semibold">Drone Security Analyst</h1>
          </button>
          {vlmReady !== null && <StatusPill label={vlmReady ? "AI vision on" : "AI vision not set up"} tone={vlmReady ? "emerald" : "WARN"} />}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {loading ? <span className="h-9 w-56 animate-pulse rounded-[10px] bg-slate-100" aria-label="Loading the patrols" role="status" /> : missions.length > 0 && (
            <div className="flex items-center">
              <Select
                ariaLabel="Open an earlier patrol"
                placeholder="Open an earlier patrol"
                value={selectedId}
                onValueChange={(v) => void handleSelectMission(v)}
                onDelete={(option) => void handleDelete(option.value, option.label)}
                options={missions.map((m) => ({ value: m.id, label: m.title }))}
                className="w-56"
              />
              {detail && <IconButton icon={Trash2} label="Delete this patrol" tone="rose" onClick={() => void handleDelete(detail.mission.id, detail.mission.title)} />}
            </div>
          )}
          <Link href="/experiments" prefetch={false} className="btn text-slate-700 hover:bg-slate-100">Experiments</Link>
          <button type="button" onClick={() => setEventOpen(true)} className="btn btn-plain">Simulate event</button>
          {(detail || opening) && <button type="button" onClick={showUpload} className="btn btn-primary"><Plus className="h-4 w-4" />New video</button>}
        </div>
      </header>

      <main className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-6">
        {opening ? (
          <PatrolSkeleton title={missions.find((m) => m.id === opening)?.title ?? "patrol"} />
        ) : !detail ? (
          <div className="mx-auto max-w-[1120px] lg:pt-4">
            <h2 className="text-[28px] leading-8 font-semibold">See what happened on a drone patrol</h2>
            <p className="mt-2 mb-6 max-w-2xl text-[16px] leading-6 text-slate-600">
              The AI watches the video, writes a log, raises alerts and answers your questions about it.
            </p>
            {vlmReady === false
              ? <p role="alert" className="rounded-xl bg-amber-50 px-4 py-3 text-[14px] leading-5 text-amber-900">AI vision is not set up on this server, so videos cannot be analysed. You can still use Simulate event.</p>
              : <UploadForm limits={limits} onUploaded={handleUploaded} />}
          </div>
        ) : (
          <div className="mx-auto grid max-w-[1560px] items-start gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
            <div className="flex min-w-0 flex-col gap-4">
              {detail.mission.status === "processing" && (
                <div role="status" className="flex items-center gap-4 rounded-2xl bg-blue-50 px-5 py-3 text-[15px] leading-5 font-medium text-blue-900">
                  <ProgressCircle percent={progress} />
                  {offline ? "The server does not answer. Trying again..."
                    : detail.mission.status_detail ? detail.mission.status_detail
                    : progress === 100 ? "All frames are checked. Writing the summary..."
                    : "Analysing the video. Logs and alerts appear as they are found."}
                </div>
              )}
              {detail.mission.status === "failed" && (
                <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-rose-50 px-5 py-3 text-[14px] leading-5 text-rose-900">
                  <p className="min-w-0 flex-1">
                    Analysis stopped: {detail.mission.status_detail}
                    {detail.frames.length < detail.mission.expected_frames && ` Results below cover only ${detail.frames.length} of ${detail.mission.expected_frames} frames.`}
                    {!detail.mission.video_url && " Please upload the video again."}
                  </p>
                  {detail.mission.video_url && (
                    <button type="button" disabled={retrying} onClick={() => void handleRetry(detail)} className="btn btn-plain">
                      <RotateCw className={`h-4 w-4 ${retrying ? "animate-spin" : ""}`} />
                      {retrying ? "Starting" : "Try again"}
                    </button>
                  )}
                </div>
              )}

              {detail.mission.status !== "processing" && (
                <section aria-label="Patrol summary">
                  <p className="text-[18px] leading-6 font-medium">{detail.mission.one_line_summary}</p>
                  <p className="mt-1 text-[13px] leading-5 text-slate-600">
                    {detail.mission.source_type === "simulator"
                      ? `${detail.frames.length} typed event${detail.frames.length === 1 ? "" : "s"}, checked by the alert rules without AI`
                      : `${detail.mission.total_frames} frames, ${detail.mission.keyframes_analyzed} chosen for the AI, ${detail.mission.vlm_savings_pct}% skipped because little changed`}
                    {mediaTemporary && detail.mission.source_type === "video" && ". The video is temporary on this server, the log and alerts are kept"}
                  </p>
                </section>
              )}

              <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(300px,35%)]">
              <VideoTelemetryHud
                key={`feed-${detail.mission.id}`}
                mission={detail.mission}
                frames={detail.frames}
                alerts={detail.alerts}
                activeIndex={activeIndex}
                onSelectIndex={setActiveIndex}
                onStartStream={handleStartStream}
                streaming={streaming}
                processing={detail.mission.status === "processing"}
              />

              <Findings
                alerts={detail.alerts}
                entities={detail.entities}
                processing={detail.mission.status === "processing"}
                onJumpToFrameId={handleJumpToFrameId}
                {...(detail.mission.status !== "processing" && {
                  onRemoveObject: (e: EntityTrack) => void handleRemove(e.display_label, "It is removed from the objects and from object search. The event log and alerts stay.", () => api.removeObject(detail.mission.id, e.ref)),
                  onRemoveAlert: (a: AlertIncident) => void handleRemove(a.title, "The event log stays.", () => api.removeAlert(detail.mission.id, a.id!)),
                })}
              />
              </div>

              <div className="grid items-start gap-5 lg:grid-cols-2">
                <EventLog frames={detail.frames} activeFrameId={activeFrame?.id ?? null} onJumpToFrameId={handleJumpToFrameId} />
                <SiteMap frames={detail.frames} alerts={detail.alerts} activeFrame={activeFrame} onJumpToFrameId={handleJumpToFrameId} />
              </div>

              <FrameIndexTable
                key={`search-${detail.mission.id}`}
                missionId={detail.mission.id}
                initialFrames={detail.frames}
                activeFrameId={activeFrame?.id ?? null}
                onSelectFrame={(row) => handleJumpToFrameId(row.id)}
              />
            </div>

            <aside className="h-[560px] min-w-0 xl:sticky xl:top-0 xl:h-[calc(100vh-110px)]">
              <QAChatPanel
                key={detail.mission.id}
                missionId={detail.mission.id}
                entities={detail.entities}
                onJumpToFrameId={handleJumpToFrameId}
              />
            </aside>
          </div>
        )}
      </main>

      {eventOpen && (
        <EventModal patrol={detail?.mission ?? null} onClose={closeEvent} onInjected={handleInjected} />
      )}
    </div>
  );
}
