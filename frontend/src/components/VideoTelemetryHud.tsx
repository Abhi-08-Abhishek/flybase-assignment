"use client";

import React, { useState } from "react";
import {
  Activity,
  Battery,
  ChevronLeft,
  ChevronRight,
  Compass,
  Film,
  Image as ImageIcon,
  MapPin,
  Play,
  Radio,
} from "lucide-react";
import { mediaUrl } from "@/lib/api";
import type { IndexedFrame, MissionInfo } from "@/types/mission";
import { IconButton, StatusPill } from "./ui/Primitives";

interface VideoTelemetryHudProps {
  mission: MissionInfo;
  frames: IndexedFrame[];
  activeIndex: number;
  onSelectIndex: (idx: number) => void;
  onStartStream: () => void;
  streaming: boolean;
}

export function VideoTelemetryHud({
  mission,
  frames,
  activeIndex,
  onSelectIndex,
  onStartStream,
  streaming,
}: VideoTelemetryHudProps) {
  const [viewMode, setViewMode] = useState<"frame" | "video">("frame");
  const activeFrame = frames[activeIndex] ?? frames[0] ?? null;
  const imgSrc = mediaUrl(activeFrame?.image_url);
  const videoSrc = mediaUrl(mission.video_url);

  return (
    <section className="flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-3.5 py-2.5">
        <div className="flex items-center gap-2">
          <Radio className="h-4 w-4 text-blue-600" />
          <h2 className="text-[13px] font-semibold text-slate-900">
            Drone Feed & Telemetry HUD
          </h2>
          {activeFrame && (
            <StatusPill
              label={activeFrame.is_keyframe ? "KEYFRAME" : "STATIC SKIPPED"}
              tone={activeFrame.is_keyframe ? "INFO" : "slate"}
            />
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {videoSrc && (
            <div className="inline-flex rounded-md border border-slate-200 bg-slate-50 p-0.5">
              <button
                type="button"
                onClick={() => setViewMode("frame")}
                className={`inline-flex items-center gap-1 rounded-[5px] px-2 py-0.5 text-[11px] font-medium cursor-pointer ${
                  viewMode === "frame" ? "bg-white text-slate-900 shadow-2xs" : "text-slate-500"
                }`}
              >
                <ImageIcon className="h-3 w-3" />
                Frame
              </button>
              <button
                type="button"
                onClick={() => setViewMode("video")}
                className={`inline-flex items-center gap-1 rounded-[5px] px-2 py-0.5 text-[11px] font-medium cursor-pointer ${
                  viewMode === "video" ? "bg-white text-slate-900 shadow-2xs" : "text-slate-500"
                }`}
              >
                <Film className="h-3 w-3" />
                MP4
              </button>
            </div>
          )}
          <button
            type="button"
            onClick={onStartStream}
            disabled={streaming}
            className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border border-slate-200 bg-white px-2.5 py-1 text-[11.5px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
          >
            <Play className="h-3 w-3 text-blue-600" />
            {streaming ? "Streaming..." : "Live SSE Replay"}
          </button>
        </div>
      </div>

      {/* Visual Viewport */}
      <div className="relative flex aspect-video w-full items-center justify-center bg-slate-950 overflow-hidden">
        {viewMode === "video" && videoSrc ? (
          <video key={videoSrc} src={videoSrc} controls className="h-full w-full object-contain" />
        ) : imgSrc ? (
          <img
            src={imgSrc}
            alt={activeFrame?.caption ?? "Drone keyframe"}
            className="h-full w-full object-contain"
          />
        ) : (
          <div className="flex h-full w-full flex-col items-center justify-center gap-2 bg-slate-900 px-6 text-center">
            <div className="rounded-md border border-slate-700 bg-slate-800/80 px-3 py-1 font-mono text-[11px] text-blue-300">
              SIMULATED TELEMETRY FRAME #{activeFrame ? activeFrame.id : "-"}
            </div>
            <p className="max-w-md text-[13px] font-medium text-slate-100">
              {activeFrame?.caption ?? "No frames in mission."}
            </p>
            <p className="font-mono text-[11px] text-slate-400">
              {activeFrame?.log_line}
            </p>
          </div>
        )}

        {activeFrame && (
          <div className="pointer-events-none absolute bottom-2 left-2 right-2 flex flex-wrap items-center justify-between gap-2 rounded-md border border-white/15 bg-slate-950/80 px-2.5 py-1.5 text-[11px] text-slate-100 backdrop-blur-xs">
            <span className="font-mono tabular-nums">
              Frame #{activeFrame.id} · {activeFrame.clock_time} ({activeFrame.timestamp_sec}s)
            </span>
            <span className="font-mono text-emerald-300 tabular-nums">
              Δ Motion {(activeFrame.motion_score * 100).toFixed(1)}%
            </span>
          </div>
        )}
      </div>

      {/* Synchronized Telemetry Readout */}
      {activeFrame && (
        <div className="grid grid-cols-2 gap-px border-t border-slate-200 bg-slate-200 sm:grid-cols-4">
          <div className="bg-white px-3 py-2">
            <div className="flex items-center gap-1 text-[10.5px] font-medium text-slate-500">
              <MapPin className="h-3 w-3 text-blue-600" />
              Zone
            </div>
            <div className="mt-0.5 truncate font-mono text-[12px] font-semibold text-slate-900">
              {activeFrame.zone}
            </div>
          </div>
          <div className="bg-white px-3 py-2">
            <div className="flex items-center gap-1 text-[10.5px] font-medium text-slate-500">
              <Compass className="h-3 w-3 text-blue-600" />
              Altitude / GPS
            </div>
            <div className="mt-0.5 truncate font-mono text-[12px] font-semibold text-slate-900 tabular-nums">
              {activeFrame.altitude_m.toFixed(1)}m · {activeFrame.lat.toFixed(3)},{activeFrame.lon.toFixed(3)}
            </div>
          </div>
          <div className="bg-white px-3 py-2">
            <div className="flex items-center gap-1 text-[10.5px] font-medium text-slate-500">
              <Battery className="h-3 w-3 text-emerald-600" />
              Battery / Mode
            </div>
            <div className="mt-0.5 truncate font-mono text-[12px] font-semibold text-slate-900 tabular-nums">
              {activeFrame.battery_pct}% · {activeFrame.drone_mode}
            </div>
          </div>
          <div className="bg-white px-3 py-2">
            <div className="flex items-center gap-1 text-[10.5px] font-medium text-slate-500">
              <Activity className="h-3 w-3 text-amber-600" />
              Analyzer
            </div>
            <div className="mt-0.5 truncate font-mono text-[12px] font-semibold text-slate-900">
              {activeFrame.analyzer_mode} · {activeFrame.activity}
            </div>
          </div>
        </div>
      )}

      {/* Frame Scrubber */}
      {frames.length > 0 && (
        <div className="flex items-center gap-2 border-t border-slate-200 bg-slate-50/60 px-3 py-2">
          <IconButton
            icon={ChevronLeft}
            label="Previous frame"
            disabled={activeIndex <= 0}
            onClick={() => onSelectIndex(Math.max(0, activeIndex - 1))}
          />
          <input
            type="range"
            min={0}
            max={Math.max(0, frames.length - 1)}
            value={activeIndex}
            onChange={(e) => onSelectIndex(Number(e.target.value))}
            aria-label="Frame timeline scrubber"
            className="h-1.5 flex-1 cursor-pointer accent-blue-600"
          />
          <IconButton
            icon={ChevronRight}
            label="Next frame"
            disabled={activeIndex >= frames.length - 1}
            onClick={() => onSelectIndex(Math.min(frames.length - 1, activeIndex + 1))}
          />
          <span className="font-mono text-[11px] text-slate-500 tabular-nums">
            {activeIndex + 1}/{frames.length}
          </span>
        </div>
      )}
    </section>
  );
}
