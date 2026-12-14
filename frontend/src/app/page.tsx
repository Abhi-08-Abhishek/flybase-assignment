"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  BarChart3,
  Cpu,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  Zap,
} from "lucide-react";
import { api } from "@/lib/api";
import { EventInjectorModal } from "@/components/EventInjectorModal";
import { FrameIndexTable } from "@/components/FrameIndexTable";
import { IntelligencePanels } from "@/components/IntelligencePanels";
import { QAChatPanel } from "@/components/QAChatPanel";
import { VideoTelemetryHud } from "@/components/VideoTelemetryHud";
import { useFeedback } from "@/components/ui/FeedbackProvider";
import { IconButton, StatusPill } from "@/components/ui/Primitives";
import { Select } from "@/components/ui/Select";
import type {
  AlertIncident,
  IndexedFrame,
  InjectEventResponse,
  MissionDetail,
  MissionInfo,
} from "@/types/mission";

export default function SecurityWorkbenchPage() {
  const { alert, confirm } = useFeedback();
  const [missions, setMissions] = useState<MissionInfo[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [detail, setDetail] = useState<MissionDetail | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [vlmReady, setVlmReady] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [modalMode, setModalMode] = useState<"inject" | "upload">("inject");
  const eventSourceRef = useRef<EventSource | null>(null);

  const loadMission = useCallback(
    async (missionId: string) => {
      try {
        const d = await api.getMission(missionId);
        setDetail(d);
        setActiveIndex(0);
      } catch (err) {
        alert.error(
          err instanceof Error ? err.message : "Failed to load mission",
          "Load Error"
        );
      }
    },
    [alert]
  );

  useEffect(() => {
    let active = true;
    (async () => {
      setLoading(true);
      try {
        const [health, list] = await Promise.all([api.health(), api.listMissions()]);
        if (!active) return;
        setVlmReady(health.vlm_configured);
        setMissions(list);
        if (list.length > 0) {
          setSelectedId(list[0].id);
          const d = await api.getMission(list[0].id);
          if (active) setDetail(d);
        }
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
      for (const a of payload.alerts) {
        if (a.severity === "CRITICAL") {
          alert.error(a.title, `CRITICAL · ${a.clock_time}`);
        } else {
          alert.warning(a.title, `${a.severity} · ${a.clock_time}`);
        }
      }
    });

    es.addEventListener("mission_complete", () => {
      setStreaming(false);
      es.close();
      alert.success("Live SSE patrol stream replay completed.");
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

  const handleDeleteCurrent = async () => {
    if (!detail) return;
    const ok = await confirm({
      title: "Delete Patrol Mission",
      description: `Remove "${detail.mission.title}" and its indexed frames from the workspace?`,
      confirmLabel: "Delete Mission",
      tone: "rose",
    });
    if (!ok) return;
    try {
      await api.deleteMission(detail.mission.id);
      const remaining = missions.filter((m) => m.id !== detail.mission.id);
      setMissions(remaining);
      if (remaining.length > 0) {
        setSelectedId(remaining[0].id);
        await loadMission(remaining[0].id);
      } else {
        setSelectedId("");
        setDetail(null);
      }
      alert.success("Mission removed.");
    } catch (err) {
      alert.error(err instanceof Error ? err.message : "Delete failed", "Delete Error");
    }
  };

  const handleUploaded = (uploaded: MissionDetail) => {
    setMissions((prev) => [uploaded.mission, ...prev]);
    setSelectedId(uploaded.mission.id);
    setDetail(uploaded);
    setActiveIndex(0);
  };

  const activeFrame = detail?.frames[activeIndex] ?? null;

  return (
    <div className="flex min-h-screen flex-col bg-slate-50/40 text-slate-900 md:h-screen md:overflow-hidden">
      {/* Top Workbench Header */}
      <header className="sticky top-0 z-30 flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-2.5 sm:px-5">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-md border border-blue-200 bg-blue-50 text-blue-700">
            <ShieldCheck className="h-4 w-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-[14px] font-semibold tracking-tight text-slate-900">
                FlytBase Drone Security Analyst
              </h1>
              <StatusPill
                label={vlmReady ? "Gemini VLM Live" : "Cached + Simulator Mode"}
                tone={vlmReady ? "emerald" : "INFO"}
              />
            </div>
            <p className="text-[11px] text-slate-500">
              Autonomous video telemetry reasoning, hybrid FTS5+vector frame indexing & grounded Q&A
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {missions.length > 0 && (
            <div className="flex items-center gap-1">
              <Select
                ariaLabel="Select patrol mission"
                value={selectedId}
                onValueChange={(v) => void handleSelectMission(v)}
                options={missions.map((m) => ({ value: m.id, label: m.title }))}
                className="w-64"
              />
              <IconButton
                icon={Trash2}
                label="Delete selected mission"
                tone="rose"
                onClick={() => void handleDeleteCurrent()}
              />
            </div>
          )}

          <button
            type="button"
            onClick={() => {
              setModalMode("inject");
              setModalOpen(true);
            }}
            className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 text-[12px] font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <Zap className="h-3.5 w-3.5 text-amber-500" />
            Inject Event
          </button>

          <button
            type="button"
            onClick={() => {
              setModalMode("upload");
              setModalOpen(true);
            }}
            className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 text-[12px] font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <Upload className="h-3.5 w-3.5 text-blue-600" />
            Upload MP4
          </button>

          <Link
            href="/experiments"
            className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 text-[12px] font-medium text-slate-700 hover:bg-slate-50"
          >
            <BarChart3 className="h-3.5 w-3.5 text-blue-600" />
            Experiments & Scale
          </Link>
        </div>
      </header>

      {/* Main Scrollable Workbench */}
      <main className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
        {loading ? (
          <div className="grid gap-4 lg:grid-cols-12">
            <div className="h-80 animate-pulse rounded-xl border border-slate-200 bg-white lg:col-span-5" />
            <div className="h-80 animate-pulse rounded-xl border border-slate-200 bg-white lg:col-span-4" />
            <div className="h-80 animate-pulse rounded-xl border border-slate-200 bg-white lg:col-span-3" />
          </div>
        ) : !detail ? (
          <div className="mx-auto mt-10 max-w-xl rounded-xl border border-slate-200 bg-white p-8 text-center">
            <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-md border border-blue-200 bg-blue-50 text-blue-700">
              <Upload className="h-5 w-5" />
            </div>
            <h2 className="mt-4 text-[15px] font-semibold text-slate-900">
              No Drone Patrol Missions Indexed Yet
            </h2>
            <p className="mt-1.5 text-[12.5px] leading-relaxed text-slate-600">
              Upload a drone patrol MP4 video to run OpenCV keyframe gating, Gemini VLM analysis,
              cross-frame entity tracking, and hybrid FTS5 indexing — or start a live simulator event.
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
              <button
                type="button"
                onClick={() => {
                  setModalMode("upload");
                  setModalOpen(true);
                }}
                className="bg-primary-btn inline-flex h-9 items-center gap-2 rounded-md border px-4 text-[12.5px] font-medium cursor-pointer"
              >
                <Upload className="h-4 w-4" />
                Upload Patrol MP4
              </button>
              <button
                type="button"
                onClick={() => {
                  setModalMode("inject");
                  setModalOpen(true);
                }}
                className="inline-flex h-9 items-center gap-2 rounded-md border border-slate-200 bg-white px-4 text-[12.5px] font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
              >
                <Zap className="h-4 w-4 text-amber-500" />
                Inject Simulated Frame
              </button>
            </div>
          </div>
        ) : (
          <div className="mx-auto flex max-w-[1600px] flex-col gap-4">
            {/* One-Sentence AI Summary Banner + Compression Metrics */}
            <section className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3">
              <div className="flex min-w-0 flex-1 items-start gap-2.5">
                <div className="mt-0.5 rounded-md border border-blue-200 bg-blue-50 p-1.5 text-blue-700">
                  <Sparkles className="h-4 w-4" />
                </div>
                <div className="min-w-0">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    One-Sentence AI Video Summary
                  </div>
                  <p className="mt-0.5 text-[13px] font-medium text-slate-900">
                    {detail.mission.one_line_summary}
                  </p>
                </div>
              </div>

              <div className="flex shrink-0 flex-wrap items-center gap-2 font-mono text-[11px] tabular-nums">
                <span className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-slate-700">
                  Frames: <strong>{detail.mission.total_frames}</strong>
                </span>
                <span className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-slate-700">
                  Keyframes: <strong>{detail.mission.keyframes_analyzed}</strong>
                </span>
                <span className="inline-flex items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50/70 px-2.5 py-1 text-emerald-700">
                  <Cpu className="h-3.5 w-3.5" />
                  VLM Saved: <strong>{detail.mission.vlm_savings_pct}%</strong>
                </span>
              </div>
            </section>

            {/* Primary 3-Column Operations Grid */}
            <div className="grid gap-4 lg:grid-cols-12">
              <div className="lg:col-span-5">
                <VideoTelemetryHud
                  mission={detail.mission}
                  frames={detail.frames}
                  activeIndex={activeIndex}
                  onSelectIndex={setActiveIndex}
                  onStartStream={handleStartStream}
                  streaming={streaming}
                />
              </div>

              <div className="lg:col-span-4">
                <IntelligencePanels
                  alerts={detail.alerts}
                  entities={detail.entities}
                  frames={detail.frames}
                  activeFrameId={activeFrame?.id ?? null}
                  onJumpToFrameId={handleJumpToFrameId}
                />
              </div>

              <div className="flex min-h-[420px] flex-col lg:col-span-3">
                <QAChatPanel
                  missionId={detail.mission.id}
                  onJumpToFrameId={handleJumpToFrameId}
                />
              </div>
            </div>

            {/* Frame-by-Frame Hybrid Index */}
            <FrameIndexTable
              missionId={detail.mission.id}
              initialFrames={detail.frames}
              activeFrameId={activeFrame?.id ?? null}
              onSelectFrame={(row) => handleJumpToFrameId(row.id)}
            />
          </div>
        )}
      </main>

      <EventInjectorModal
        open={modalOpen}
        mode={modalMode}
        missionId={detail?.mission.id ?? null}
        onClose={() => setModalOpen(false)}
        onInjected={handleInjected}
        onUploaded={handleUploaded}
      />
    </div>
  );
}
