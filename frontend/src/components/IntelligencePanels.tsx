"use client";

import React, { useEffect, useState } from "react";
import { Bike, Car, ChevronRight, Package, PawPrint, ShieldCheck, Trash2, User } from "lucide-react";
import { api } from "@/lib/api";
import { plain } from "@/lib/labels";
import type { AlertIncident, AlertRule, EntityTrack, IndexedFrame } from "@/types/mission";
import { clickableRowProps, StatusPill } from "./ui/Primitives";

interface FindingsProps {
  alerts: AlertIncident[];
  entities: EntityTrack[];
  processing: boolean;
  onJumpToFrameId: (frameId: number) => void;
  /** Not given while a video is being analysed. */
  onRemoveObject?: (entity: EntityTrack) => void;
  onRemoveAlert?: (alert: AlertIncident) => void;
}

const OBJECT_ICONS: Record<string, React.ComponentType<{ className?: string }>> = { person: User, animal: PawPrint, package: Package };
const iconOf = (e: EntityTrack) => OBJECT_ICONS[e.category] ?? (/bicycle|bike|cycle/i.test(e.display_label) ? Bike : e.category === "vehicle" ? Car : Package);

const amount = (e: EntityTrack) => e.category === "person"
  ? `Up to ${e.max_count} at once`
  : `${e.max_count > 1 ? `${e.max_count} at once, ` : ""}${e.seen_count} visit${e.seen_count === 1 ? "" : "s"}`;

function RemoveButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button type="button" aria-label={label} title="Delete" onClick={onClick} className="shrink-0 rounded-lg p-2 text-slate-400 transition-colors hover:bg-rose-50 hover:text-rose-600">
      <Trash2 className="h-4 w-4" />
    </button>
  );
}

function AlertRules() {
  const [rules, setRules] = useState<AlertRule[]>([]);
  useEffect(() => {
    api.rules().then(setRules).catch(() => setRules([]));
  }, []);
  if (rules.length === 0) return null;
  return (
    <details className="group border-t border-slate-100 px-5 py-3 text-[13px]">
      <summary className="inline-flex list-none items-center gap-1 rounded font-medium text-blue-700">
        <ChevronRight className="h-4 w-4 transition-transform group-open:rotate-90" />
        What raises an alert?
      </summary>
      <ul className="mt-3 space-y-2">
        {rules.map((rule) => (
          <li key={rule.text} className="flex items-start gap-3 leading-5 text-slate-700">
            <span className="w-[76px] shrink-0"><StatusPill label={plain(rule.severity)} tone={rule.severity} /></span>
            <span>{rule.text}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Beside the picture on large screens, with the same height, so both fit on the first screen. */
export function Findings({ alerts, entities, processing, onJumpToFrameId, onRemoveObject, onRemoveAlert }: FindingsProps) {
  return (
    <div className="min-w-0 lg:relative lg:min-h-[420px]">
      <div className="flex flex-col gap-5 lg:absolute lg:inset-0">
      <section className="card overflow-y-auto lg:max-h-[60%] lg:shrink-0">
        <div className="card-head">
          <h2 className="card-title">Alerts</h2>
          <span className="text-[13px] text-slate-500">{alerts.length}</span>
        </div>
        <div className="pb-2">
          {alerts.length === 0 ? (
            <p className="flex items-center gap-2 px-5 py-3 text-[14px] text-slate-600">
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
              {processing ? "No alerts so far" : "No alerts in this patrol"}
            </p>
          ) : (
            alerts.map((al, idx) => (
              <div key={`${al.id ?? idx}-${al.frame_id}`} {...clickableRowProps(() => onJumpToFrameId(al.frame_id))} className="flex items-start gap-2 px-5 py-3 transition-colors hover:bg-slate-50">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 text-[13px] text-slate-500">
                    <StatusPill label={plain(al.severity)} tone={al.severity} />
                    {plain(al.rule_id)}
                    <span>{al.clock_time}</span>
                  </div>
                  <p className="mt-1.5 text-[14px] leading-5 font-medium text-slate-900">{al.title}</p>
                  <p className="mt-1 text-[13px] leading-5 text-slate-600"><span className="font-medium text-slate-800">What to do:</span> {al.recommendation}</p>
                </div>
                {onRemoveAlert && al.id !== null && <RemoveButton label={`Delete alert ${al.title}`} onClick={() => onRemoveAlert(al)} />}
              </div>
            ))
          )}
        </div>
        <AlertRules />
      </section>

      <section className="card overflow-y-auto lg:min-h-0 lg:flex-1">
        <div className="card-head">
          <h2 className="card-title">Objects seen</h2>
          <span className="text-[13px] text-slate-500">{entities.length}</span>
        </div>
        <div className="pb-3">
          {entities.length === 0 ? (
            <p className="px-5 py-3 text-[14px] text-slate-600">{processing ? "Nothing found so far" : "No vehicles or people were found"}</p>
          ) : (
            entities.map((ent) => {
              const Icon = iconOf(ent);
              return (
                <div key={ent.canonical_key} className="flex items-center gap-3 px-5 py-2">
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-slate-100 text-slate-700"><Icon className="h-[18px] w-[18px]" /></span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[14px] leading-5 font-medium text-slate-900">{ent.display_label}</p>
                    <p className="text-[13px] leading-[18px] text-slate-500">{amount(ent)}, {ent.first_seen === ent.last_seen ? `at ${ent.first_seen}` : `${ent.first_seen} to ${ent.last_seen}`}</p>
                  </div>
                  {onRemoveObject && ent.ref && <RemoveButton label={`Delete object ${ent.display_label}`} onClick={() => onRemoveObject(ent)} />}
                </div>
              );
            })
          )}
        </div>
      </section>
      </div>
    </div>
  );
}

export function EventLog({ frames, activeFrameId, onJumpToFrameId }: {
  frames: IndexedFrame[];
  activeFrameId: number | null;
  onJumpToFrameId: (frameId: number) => void;
}) {
  const log = frames.filter((f) => f.analyzer_mode !== "cached");
  return (
    <section className="card overflow-hidden">
      <div className="card-head">
        <h2 className="card-title">Event log</h2>
        <span className="text-[13px] text-slate-500">Seconds with little change are left out</span>
      </div>
      <div className="max-h-[296px] overflow-y-auto px-3 pb-3">
        {log.length === 0 && <p className="px-2 py-2 text-[14px] text-slate-600">The log starts with the first results</p>}
        {log.map((f) => {
          const active = f.id === activeFrameId;
          const found = f.objects.length > 0 || f.hazards.length > 0;
          return (
            <div key={f.id} {...clickableRowProps(() => onJumpToFrameId(f.id))} className={`flex items-baseline gap-3 rounded-lg px-2 py-1.5 text-[14px] leading-5 transition-colors ${active ? "bg-blue-50" : "hover:bg-slate-50"}`}>
              <span className={`shrink-0 text-[13px] ${active ? "text-blue-700" : "text-slate-500"}`}>{f.clock_time}</span>
              <p className={`min-w-0 flex-1 ${found ? "font-medium text-slate-900" : "text-slate-600"}`}>{f.log_line}</p>
            </div>
          );
        })}
      </div>
    </section>
  );
}
