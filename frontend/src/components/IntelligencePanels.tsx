"use client";

import React from "react";
import { AlertTriangle, Car, FileText, ShieldAlert, User } from "lucide-react";
import { plain } from "@/lib/labels";
import type { AlertIncident, EntityTrack, IndexedFrame } from "@/types/mission";
import { clickableRowProps, StatusPill } from "./ui/Primitives";

interface IntelligencePanelsProps {
  alerts: AlertIncident[];
  entities: EntityTrack[];
  frames: IndexedFrame[];
  activeFrameId: number | null;
  onJumpToFrameId: (frameId: number) => void;
}

export function IntelligencePanels({
  alerts,
  entities,
  frames,
  activeFrameId,
  onJumpToFrameId,
}: IntelligencePanelsProps) {
  return (
    <div className="flex min-h-0 flex-col gap-3">
      {/* Cross-Frame Entity Memory */}
      <section className="rounded-xl border border-slate-200 bg-white">
        <div className="flex items-center justify-between border-b border-slate-200 px-3.5 py-2">
          <h2 className="text-[13px] font-semibold text-slate-900">
            Objects seen
          </h2>
          <span className="font-mono text-[12px] text-slate-500 tabular-nums">
            {entities.length} {entities.length === 1 ? "group" : "groups"}
          </span>
        </div>
        <div className="flex flex-wrap gap-2 p-3">
          {entities.length === 0 ? (
            <p className="text-[12px] text-slate-400">No vehicles or people tracked yet.</p>
          ) : (
            entities.map((ent) => (
              <div
                key={ent.canonical_key}
                className="flex items-center gap-2 rounded-md border border-slate-200 bg-slate-50/70 px-2.5 py-1.5 text-[12px]"
              >
                {ent.category === "vehicle" ? (
                  <Car className="h-3.5 w-3.5 text-blue-600" />
                ) : (
                  <User className="h-3.5 w-3.5 text-amber-600" />
                )}
                <span className="font-semibold text-slate-900">{ent.display_label}</span>
                <span className="rounded-md border border-slate-200 bg-white px-1.5 py-0.5 font-mono text-[12px] text-slate-700 tabular-nums">
                  {ent.category === "person" ? `up to ${ent.max_count} at once` : `${ent.max_count > 1 ? `${ent.max_count} at once, ` : ""}${ent.seen_count} visit${ent.seen_count === 1 ? "" : "s"}`}
                </span>
                <span className="font-mono text-[12px] text-slate-500 tabular-nums">
                  {ent.first_seen}–{ent.last_seen}
                </span>
              </div>
            ))
          )}
        </div>
      </section>

      {/* Alerts & Drone Recommendations */}
      <section className="flex min-h-0 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="flex items-center justify-between border-b border-slate-200 px-3.5 py-2">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-rose-600" />
            <h2 className="text-[13px] font-semibold text-slate-900">
              Alerts
            </h2>
          </div>
          <span className="font-mono text-[12px] text-slate-500 tabular-nums">
            {alerts.length}
          </span>
        </div>
        <div className="max-h-72 divide-y divide-slate-100 overflow-y-auto">
          {alerts.length === 0 ? (
            <div className="px-3.5 py-4 text-[12px] text-slate-500">
              No alerts in this mission.
            </div>
          ) : (
            alerts.map((al, idx) => (
              <div
                key={`${al.id ?? idx}-${al.frame_id}`}
                {...clickableRowProps(() => onJumpToFrameId(al.frame_id))}
                className="vs-row-hover cursor-pointer px-3.5 py-2.5 transition"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <StatusPill label={plain(al.severity)} tone={al.severity} />
                    <span className="text-[12px] font-medium text-slate-600">
                      {plain(al.rule_id)}
                    </span>
                  </div>
                  <span className="font-mono text-[12px] text-slate-500 tabular-nums">
                    Frame #{al.frame_id} · {al.clock_time}
                  </span>
                </div>
                <p className="mt-1 text-[13px] font-semibold text-slate-900">{al.title}</p>
                <p className="mt-0.5 flex items-start gap-1.5 text-[12px] text-slate-600">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-500" />
                  <span>
                    <strong className="font-medium text-slate-700">Recommended action:</strong>{" "}
                    {al.recommendation}
                  </span>
                </p>
              </div>
            ))
          )}
        </div>
      </section>

      {/* Real-time Security Logs */}
      <section className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="flex items-center justify-between border-b border-slate-200 px-3.5 py-2">
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-slate-600" />
            <h2 className="text-[13px] font-semibold text-slate-900">Event log</h2>
          </div>
          <span className="font-mono text-[12px] text-slate-500 tabular-nums">
            Frames with little change are left out
          </span>
        </div>
        <div className="max-h-72 divide-y divide-slate-100 overflow-y-auto">
          {frames.filter((f) => f.analyzer_mode !== "cached").map((f) => {
            const active = f.id === activeFrameId;
            return (
              <div
                key={f.id}
                {...clickableRowProps(() => onJumpToFrameId(f.id))}
                className={`vs-row-hover flex cursor-pointer items-center justify-between gap-2 px-3.5 py-2 text-[12px] ${
                  active ? "bg-blue-50/70" : ""
                }`}
              >
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-slate-800">{f.log_line}</p>
                </div>
                <span className="shrink-0 font-mono text-[12px] text-slate-500 tabular-nums">
                  #{f.id} · {f.clock_time}
                </span>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
