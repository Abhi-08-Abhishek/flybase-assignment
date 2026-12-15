"use client";

import React, { useEffect, useState } from "react";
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
    x: 76 + ((p.lon - west) / (east - west)) * (WIDTH - 152),
    y: 45 + ((north - p.lat) / (north - south)) * (HEIGHT - 90),
  });
  const onMap = (p: { lat: number; lon: number }) =>
    p.lat >= south - 0.001 && p.lat <= north + 0.001 && p.lon >= west - 0.001 && p.lon <= east + 0.001;
  // GPS when it was given and lies on this plan, otherwise the zone. Frames without a known zone are left off the map.
  const spotOf = (f: IndexedFrame) => {
    const gps = f.lat !== null && f.lon !== null ? { lat: f.lat, lon: f.lon } : null;
    const at = gps && onMap(gps) ? gps : zones.find((z) => z.id === f.zone);
    return at ? place(at) : null;
  };
  const path = frames.flatMap((f) => spotOf(f) ?? []).filter((p, i, all) => i === 0 || p.x !== all[i - 1].x || p.y !== all[i - 1].y);
  const byId = new Map(frames.map((f) => [f.id, f]));
  const perPlace: Record<string, number> = {};
  const pins = alerts.flatMap((alert) => {
    const frame = byId.get(alert.frame_id);
    const spot = frame && spotOf(frame);
    if (!spot) return [];
    const index = (perPlace[`${spot.x},${spot.y}`] = (perPlace[`${spot.x},${spot.y}`] ?? -1) + 1);
    return [{ alert, x: spot.x - 27 + (index % 4) * 18, y: spot.y + 27 + Math.floor(index / 4) * 17 }];
  });
  const spot = activeFrame && spotOf(activeFrame);
  const drone = spot && { x: spot.x, y: spot.y - 27 }; // Above the zone, so its name stays readable.

  return (
    <section className="card overflow-hidden">
      <div className="card-head">
        <h2 className="card-title">Property map</h2>
        <span className="text-[13px] text-slate-500">Example plan, select a pin to open its frame</span>
      </div>
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="block w-full" role="group" aria-label="Property map with drone position and alerts">
        <rect x="12" y="8" width={WIDTH - 24} height={HEIGHT - 20} rx="12" fill="#f0f0f2" />
        {path.length > 1 && <polyline points={path.map((p) => `${p.x},${p.y}`).join(" ")} fill="none" stroke="#1f53e5" strokeWidth="2" strokeLinecap="round" strokeDasharray="1 6" />}
        {zones.map((zone) => {
          const { x, y } = place(zone);
          const current = activeFrame?.zone === zone.id;
          return (
            <g key={zone.id}>
              <rect x={x - 54} y={y - 17} width="108" height="34" rx="8" fill={current ? "#1f53e5" : "#ffffff"} />
              <text x={x} y={y + 4} textAnchor="middle" fontSize="12.5" fontWeight="500" fill={current ? "#ffffff" : "#3b3b44"}>{zone.label}</text>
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
            <circle cx={drone.x} cy={drone.y} r="11" fill="#1f53e5" fillOpacity="0.16" />
            <path d={`M ${drone.x} ${drone.y - 8} L ${drone.x + 6} ${drone.y + 6} L ${drone.x} ${drone.y + 3} L ${drone.x - 6} ${drone.y + 6} Z`} fill="#1a45c2" />
          </g>
        )}
      </svg>
    </section>
  );
}
