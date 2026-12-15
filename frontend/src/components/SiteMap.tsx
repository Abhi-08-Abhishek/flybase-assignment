"use client";

import React, { useEffect, useState } from "react";
import { Map as MapIcon } from "lucide-react";
import { api } from "@/lib/api";
import type { AlertIncident, IndexedFrame, SiteZone } from "@/types/mission";

const WIDTH = 480;
const HEIGHT = 250;
const PIN_COLORS = { CRITICAL: "#e11d48", WARN: "#d97706", INFO: "#2563eb" };

interface SiteMapProps {
  frames: IndexedFrame[];
  alerts: AlertIncident[];
  activeFrame: IndexedFrame | null;
  onJumpToFrameId: (frameId: number) => void;
}

/** Simple property plan: zones, the drone's path and where each alert happened. */
export function SiteMap({ frames, alerts, activeFrame, onJumpToFrameId }: SiteMapProps) {
  const [zones, setZones] = useState<SiteZone[]>([]);
  useEffect(() => {
    let active = true;
    api.site().then((list) => { if (active) setZones(list); }).catch(() => undefined); // The map is optional.
    return () => { active = false; };
  }, []);
  if (zones.length === 0) return null;

  const lats = zones.map((z) => z.lat), lons = zones.map((z) => z.lon);
  const [south, north, west, east] = [Math.min(...lats), Math.max(...lats), Math.min(...lons), Math.max(...lons)];
  const place = (p: { lat: number; lon: number }) => ({
    x: 60 + ((p.lon - west) / (east - west)) * (WIDTH - 120),
    y: 45 + ((north - p.lat) / (north - south)) * (HEIGHT - 90),
  });
  const onMap = (p: { lat: number; lon: number }) =>
    p.lat >= south - 0.001 && p.lat <= north + 0.001 && p.lon >= west - 0.001 && p.lon <= east + 0.001;
  // Frames without a known zone or with GPS outside this property are left off the map.
  const located = (f: IndexedFrame) => f.zone !== "unassigned" && onMap(f);
  const path = frames.filter(located).map(place).filter((p, i, all) => i === 0 || p.x !== all[i - 1].x || p.y !== all[i - 1].y);
  const byId = new Map(frames.map((f) => [f.id, f]));
  const perPlace: Record<string, number> = {};
  const pins = alerts.flatMap((alert) => {
    const frame = byId.get(alert.frame_id);
    if (!frame || !located(frame)) return [];
    const spot = place(frame);
    const index = (perPlace[`${spot.x},${spot.y}`] = (perPlace[`${spot.x},${spot.y}`] ?? -1) + 1);
    return [{ alert, x: spot.x - 27 + (index % 4) * 18, y: spot.y + 27 + Math.floor(index / 4) * 17 }];
  });
  const spot = activeFrame && located(activeFrame) ? place(activeFrame) : null;
  const drone = spot && { x: spot.x, y: spot.y - 27 }; // Above the zone, so its name stays readable.

  return (
    <section className="rounded-xl border border-slate-200 bg-white">
      <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-3.5 py-2">
        <h2 className="flex items-center gap-2 text-[14px] font-semibold text-slate-900">
          <MapIcon className="h-4 w-4 text-blue-600" />
          Property map
        </h2>
        <span className="text-[12px] text-slate-500">Simulated site. Select a pin to open its frame.</span>
      </div>
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="block w-full" role="group" aria-label="Property map with drone position and alerts">
        <rect x="8" y="8" width={WIDTH - 16} height={HEIGHT - 16} rx="6" fill="#f8fafc" stroke="#94a3b8" strokeDasharray="7 4" />
        {path.length > 1 && <polyline points={path.map((p) => `${p.x},${p.y}`).join(" ")} fill="none" stroke="#2563eb" strokeWidth="1.5" strokeDasharray="4 3" />}
        {zones.map((zone) => {
          const { x, y } = place(zone);
          const current = activeFrame?.zone === zone.id;
          return (
            <g key={zone.id}>
              <rect x={x - 46} y={y - 17} width="92" height="34" rx="4" fill={current ? "#dbeafe" : "#ffffff"} stroke={current ? "#2563eb" : "#cbd5e1"} />
              <text x={x} y={y + 4} textAnchor="middle" fontSize="12" fill="#334155">{zone.label}</text>
            </g>
          );
        })}
        {pins.map(({ alert, x, y }) => (
          <g
            key={alert.id ?? `${alert.frame_id}-${alert.rule_id}`} role="button" tabIndex={0} className="cursor-pointer"
            aria-label={`${alert.severity}: ${alert.title}`}
            onClick={() => onJumpToFrameId(alert.frame_id)}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onJumpToFrameId(alert.frame_id); } }}
          >
            <title>{alert.title}</title>
            <circle cx={x} cy={y} r="7" fill={PIN_COLORS[alert.severity]} />
            <text x={x} y={y + 4} textAnchor="middle" fontSize="11" fontWeight="700" fill="#fff">!</text>
          </g>
        ))}
        {drone && (
          <g aria-label="Drone position">
            <circle cx={drone.x} cy={drone.y} r="11" fill="#2563eb" fillOpacity="0.18" />
            <path d={`M ${drone.x} ${drone.y - 8} L ${drone.x + 6} ${drone.y + 6} L ${drone.x} ${drone.y + 3} L ${drone.x - 6} ${drone.y + 6} Z`} fill="#1d4ed8" />
          </g>
        )}
      </svg>
    </section>
  );
}
