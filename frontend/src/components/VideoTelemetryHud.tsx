"use client";

import React, { memo, useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Play } from "lucide-react";
import { mediaUrl } from "@/lib/api";
import { plain } from "@/lib/labels";
import type { AlertIncident, IndexedFrame, MissionInfo } from "@/types/mission";

interface VideoTelemetryHudProps {
  mission: MissionInfo;
  frames: IndexedFrame[];
  alerts: AlertIncident[];
  activeIndex: number;
  onSelectIndex: (idx: number) => void;
  onStartStream: () => void;
  streaming: boolean;
  processing: boolean;
}

/** The range input's thumb is 16px wide, so its centre travels from 8px to 100% - 8px. */
const spot = (index: number, count: number) => `calc(8px + (100% - 16px) * ${count > 1 ? index / (count - 1) : 0})`;

const TICKS = {
  critical: { color: "bg-[#ff5c6c]", height: "h-7", label: "Critical alert" },
  warning: { color: "bg-[#ffb13d]", height: "h-7", label: "Warning" },
  seen: { color: "bg-[#7ea6ff]", height: "h-5", label: "Something seen" },
  clear: { color: "bg-[#71717d]", height: "h-5", label: "Nothing seen" },
  skipped: { color: "bg-[#44444e]", height: "h-2", label: "Skipped, little change" },
  unknown: { color: "bg-[#44444e]", height: "h-5", label: "Not analysed" },
} as const;
type Tick = keyof typeof TICKS;

/** The whole patrol at a glance: one mark for every second of video. */
const PatrolStrip = memo(function PatrolStrip({ frames, alerts }: { frames: IndexedFrame[]; alerts: AlertIncident[] }) {
  const worst = new Map<number, Tick>();
  for (const a of alerts) if (worst.get(a.frame_id) !== "critical") worst.set(a.frame_id, a.severity === "CRITICAL" ? "critical" : "warning");
  const kinds = frames.map((f): Tick => worst.get(f.id)
    ?? (f.analyzer_mode === "unavailable" ? "unknown" : !f.is_keyframe ? "skipped" : f.objects.length || f.hazards.length ? "seen" : "clear"));
  const present = (Object.keys(TICKS) as Tick[]).filter((kind) => kinds.includes(kind));
  const width = frames.length > 240 ? "w-px" : frames.length > 120 ? "w-0.5" : "w-1";
  return (
    <>
      <div aria-hidden className="absolute inset-x-0 top-1 h-7">
        {kinds.map((kind, i) => (
          <span key={frames[i].id} className={`absolute bottom-0 -translate-x-1/2 rounded-full ${width} ${TICKS[kind].height} ${TICKS[kind].color}`} style={{ left: spot(i, frames.length) }} />
        ))}
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 px-2 pt-11 text-[12px] text-[#a9a9b4]">
        {present.map((kind) => (
          <li key={kind} className="flex items-center gap-1.5"><span className={`h-2 w-2 rounded-full ${TICKS[kind].color}`} />{TICKS[kind].label}</li>
        ))}
      </ul>
    </>
  );
});

const DARK_BUTTON = "inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-lg px-2.5 text-[13px] font-medium text-[#d6d6de] transition-colors hover:bg-white/10 hover:text-white disabled:pointer-events-none disabled:opacity-35";

export function VideoTelemetryHud({
  mission,
  frames,
  alerts,
  activeIndex,
  onSelectIndex,
  onStartStream,
  streaming,
  processing,
}: VideoTelemetryHudProps) {
  const [viewMode, setViewMode] = useState<"frame" | "video">("frame");
  const activeFrame = frames[activeIndex] ?? frames[0] ?? null;
  const imgSrc = mediaUrl(activeFrame?.image_url);
  const videoSrc = mediaUrl(mission.video_url);
  const videoRef = useRef<HTMLVideoElement>(null);
  const playbackSelection = useRef<number | null>(null);
  useEffect(() => {
    if (playbackSelection.current === activeIndex) {
      playbackSelection.current = null;
      return;
    }
    if (videoRef.current && activeFrame) videoRef.current.currentTime = activeFrame.timestamp_sec;
  }, [activeIndex, activeFrame, viewMode]);

  // Fetch the next pictures early, so stepping and replay do not flicker.
  useEffect(() => {
    for (const next of frames.slice(activeIndex + 1, activeIndex + 4)) {
      const src = mediaUrl(next.image_url);
      if (src) new Image().src = src;
    }
  }, [frames, activeIndex]);

  const facts = activeFrame ? [
    ["Zone", activeFrame.zone.replaceAll("_", " ")],
    ...(activeFrame.battery_pct === null ? [] : [["Battery", `${activeFrame.battery_pct}%`]]),
    ...(activeFrame.altitude_m === null ? [] : [["Altitude", `${activeFrame.altitude_m.toFixed(0)} m`]]),
    ...(activeFrame.lat === null || activeFrame.lon === null ? [] : [["Position", `${activeFrame.lat.toFixed(4)}, ${activeFrame.lon.toFixed(4)}`]]),
    ...(activeFrame.analyzer_mode === "simulator" ? [] : [["Movement", `${(activeFrame.motion_score * 100).toFixed(1)}%`]]),
    ["Looked at by", plain(activeFrame.analyzer_mode)],
  ] : [];

  return (
    <section aria-label="Drone feed" className="overflow-hidden rounded-[20px] bg-slate-950 text-white shadow-[0_8px_24px_rgba(0,0,0,0.12)]">
      <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-2">
        <h2 className="text-[15px] font-semibold">Drone feed</h2>
        <div className="flex items-center gap-1">
          {videoSrc && (
            <div className="mr-1 flex rounded-[10px] bg-white/8 p-1">
              {(["frame", "video"] as const).map((mode) => (
                <button
                  key={mode} type="button" aria-pressed={viewMode === mode} onClick={() => setViewMode(mode)}
                  className={`h-6 rounded-md px-2.5 text-[13px] font-medium transition-colors ${viewMode === mode ? "bg-white text-slate-900" : "text-[#b9b9c4] hover:text-white"}`}
                >
                  {mode === "frame" ? "Frames" : "Video"}
                </button>
              ))}
            </div>
          )}
          <button type="button" onClick={onStartStream} disabled={streaming || processing} className={DARK_BUTTON}>
            <Play className="h-4 w-4" />
            {streaming ? "Replaying" : "Replay patrol"}
          </button>
        </div>
      </div>

      <div className="flex aspect-video w-full items-center justify-center overflow-hidden lg:max-h-[max(220px,calc(100vh-430px))]">
        {viewMode === "video" && videoSrc ? (
          <video
            ref={videoRef} key={videoSrc} src={videoSrc} controls className="h-full w-full object-contain"
            onLoadedMetadata={() => { if (videoRef.current && activeFrame) videoRef.current.currentTime = activeFrame.timestamp_sec; }}
            onTimeUpdate={() => {
              const time = videoRef.current?.currentTime ?? 0;
              let low = 0, high = frames.length - 1, index = 0;
              while (low <= high) {
                const middle = (low + high) >> 1;
                if (frames[middle].timestamp_sec <= time) { index = middle; low = middle + 1; }
                else high = middle - 1;
              }
              if (index !== activeIndex) { playbackSelection.current = index; onSelectIndex(index); }
            }}
          />
        ) : !activeFrame && videoSrc ? (
          <video src={videoSrc} autoPlay muted loop playsInline aria-label="The uploaded video" className="h-full w-full object-contain" />
        ) : imgSrc ? (
          <img src={imgSrc} alt={activeFrame?.caption ?? "Drone picture"} className="h-full w-full object-contain" />
        ) : (
          <div className="flex max-w-md flex-col items-center gap-2 px-6 text-center">
            <p className="text-[18px] leading-6 font-medium">{activeFrame?.caption ?? "The first pictures appear here in a moment"}</p>
            {activeFrame && <p className="text-[13px] text-[#a9a9b4]">{activeFrame.analyzer_mode === "simulator" ? "Typed event, no image" : "The image is no longer stored"}</p>}
          </div>
        )}
      </div>

      {activeFrame && (
          <div className="flex items-start gap-2 px-3 pt-4">
            <button type="button" aria-label="Previous frame" disabled={activeIndex <= 0} onClick={() => onSelectIndex(activeIndex - 1)} className={`${DARK_BUTTON} !px-1.5`}><ChevronLeft className="h-5 w-5" /></button>
            <div className="relative mb-2 min-w-0 flex-1">
              <PatrolStrip frames={frames} alerts={alerts} />
              <input
                type="range" min={0} max={Math.max(0, frames.length - 1)} value={activeIndex}
                onChange={(e) => onSelectIndex(Number(e.target.value))}
                aria-label="Patrol timeline" aria-valuetext={`${activeFrame.clock_time}, frame ${activeIndex + 1} of ${frames.length}`}
                className="peer absolute inset-x-0 top-0 h-9 w-full cursor-pointer opacity-0"
              />
              <span aria-hidden className="pointer-events-none absolute -top-1 h-10 w-0.5 -translate-x-1/2 rounded-full bg-white before:absolute before:-top-1 before:left-1/2 before:h-2.5 before:w-2.5 before:-translate-x-1/2 before:rounded-full before:bg-white peer-focus-visible:outline-2 peer-focus-visible:outline-offset-4 peer-focus-visible:outline-[#7ea6ff]" style={{ left: spot(activeIndex, frames.length) }} />
            </div>
            <button type="button" aria-label="Next frame" disabled={activeIndex >= frames.length - 1} onClick={() => onSelectIndex(activeIndex + 1)} className={`${DARK_BUTTON} !px-1.5`}><ChevronRight className="h-5 w-5" /></button>
          </div>
      )}
      {activeFrame ? (
        <div className="px-5 pt-2 pb-4">
          <div className="flex flex-wrap items-end justify-between gap-x-5 gap-y-2">
            <p className="text-[24px] leading-7 font-medium">{activeFrame.clock_time}</p>
            <dl className="flex flex-wrap gap-x-5 gap-y-2">
              {facts.map(([name, value]) => (
                <div key={name}>
                  <dt className="text-[12px] leading-4 text-[#a9a9b4]">{name}</dt>
                  <dd className="text-[14px] leading-5 font-medium first-letter:uppercase">{value}</dd>
                </div>
              ))}
            </dl>
          </div>
          {(imgSrc || viewMode === "video") && (
            <p className="mt-2 line-clamp-2 min-h-10 text-[14px] leading-5 text-[#d6d6de]">
              {activeFrame.analyzer_mode === "cached" ? "Little change since: " : ""}{activeFrame.caption}
            </p>
          )}
        </div>
      ) : processing && (
        <p className="px-5 py-4 text-[14px] leading-5 text-[#d6d6de]">The AI is looking at the first pictures. This takes a few seconds.</p>
      )}
    </section>
  );
}
