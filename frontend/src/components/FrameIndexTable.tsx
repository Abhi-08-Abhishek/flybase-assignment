"use client";

import React, { useEffect, useState } from "react";
import { Database, RefreshCw } from "lucide-react";
import { api, mediaUrl } from "@/lib/api";
import type { IndexedFrame, SearchMode } from "@/types/mission";
import { useFeedback } from "./ui/FeedbackProvider";
import { clickableRowProps, IconButton, INPUT_CLS, SearchInput, StatusPill } from "./ui/Primitives";
import { Select } from "./ui/Select";

interface FrameIndexTableProps {
  missionId: string;
  initialFrames: IndexedFrame[];
  activeFrameId: number | null;
  onSelectFrame: (frame: IndexedFrame) => void;
}

export function FrameIndexTable({
  missionId,
  initialFrames,
  activeFrameId,
  onSelectFrame,
}: FrameIndexTableProps) {
  const { alert } = useFeedback();
  const [query, setQuery] = useState("");
  const [zone, setZone] = useState("");
  const [mode, setMode] = useState<SearchMode>("hybrid");
  const [fromClock, setFromClock] = useState("");
  const [toClock, setToClock] = useState("");
  const [rows, setRows] = useState<IndexedFrame[]>(initialFrames);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    // New frames arrive during analysis; do not replace results the operator searched for.
    if (!query.trim() && !zone && !fromClock && !toClock) setRows(initialFrames);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialFrames, missionId]);

  const runSearch = async (nextQuery = query, nextZone = zone, nextMode = mode) => {
    setLoading(true);
    try {
      const res = await api.searchFrames(missionId, {
        q: nextQuery.trim() || undefined,
        zone: nextZone || undefined,
        mode: nextMode,
        from_clock: fromClock || undefined,
        to_clock: toClock || undefined,
      });
      setRows(res.results);
    } catch (err) {
      alert.error(err instanceof Error ? err.message : "Search failed", "Search error");
    } finally {
      setLoading(false);
    }
  };

  const zones = Array.from(new Set(initialFrames.map((f) => f.zone)));
  const zoneOptions = [
    { value: "", label: "All zones" },
    ...zones.map((z) => ({ value: z, label: z.replaceAll("_", " ") })),
  ];

  const modeOptions = [
    { value: "hybrid", label: "Best match" },
    { value: "fts", label: "Exact words" },
    { value: "semantic", label: "Similar wording" },
  ];

  return (
    <section className="flex min-h-0 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2.5 border-b border-slate-200 px-3.5 py-2.5">
        <div className="flex items-center gap-2">
          <Database className="h-4 w-4 text-blue-600" />
          <h2 className="text-[14px] font-semibold text-slate-900">
            Frame search
          </h2>
          <span className="font-mono text-[12px] text-slate-500 tabular-nums">
            {rows.length} / {initialFrames.length} frames
          </span>
        </div>

        <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); void runSearch(); }}>
          <SearchInput
            value={query}
            onChange={(v) => {
              setQuery(v);
              if (!v.trim() && !zone && !fromClock && !toClock) {
                setRows(initialFrames);
              }
            }}
            placeholder="Search, e.g. blue truck"
            className="w-64"
          />
          <Select
            ariaLabel="Filter by zone"
            value={zone}
            onValueChange={(v) => {
              setZone(v);
              void runSearch(query, v, mode);
            }}
            options={zoneOptions}
            className="w-36"
          />
          <Select
            ariaLabel="Search mode"
            value={mode}
            onValueChange={(v) => {
              const m = v as SearchMode;
              setMode(m);
              void runSearch(query, zone, m);
            }}
            options={modeOptions}
            className="w-44"
          />
          <label className="flex items-center gap-1.5 text-[12px] text-slate-500">From<input
            type="time"
            value={fromClock}
            onChange={(e) => setFromClock(e.target.value)}
            aria-label="From clock time"
            className={`${INPUT_CLS} h-8 px-2 font-mono text-[12px] tabular-nums`}
          /></label>
          <label className="flex items-center gap-1.5 text-[12px] text-slate-500">to<input
            type="time"
            value={toClock}
            onChange={(e) => setToClock(e.target.value)}
            aria-label="To clock time"
            className={`${INPUT_CLS} h-8 px-2 font-mono text-[12px] tabular-nums`}
          /></label>
          <button
            type="submit"
            className="bg-primary-btn inline-flex h-8 shrink-0 items-center rounded-md border px-3 text-[12px] font-medium cursor-pointer"
          >
            Search
          </button>
          <IconButton
            icon={RefreshCw}
            label="Clear filters"
            spin={loading}
            onClick={() => {
              setQuery("");
              setZone("");
              setFromClock("");
              setToClock("");
              setRows(initialFrames);
            }}
          />
        </form>
      </div>

      {/* Sticky Header Scrollable Table */}
      <div className="max-h-72 overflow-auto">
        <table className="w-full border-collapse text-left text-[12px]">
          <thead className="sticky top-0 z-10 border-b border-slate-200 bg-white/95 text-[12px] font-semibold uppercase tracking-wide text-slate-500 backdrop-blur-xs">
            <tr>
              <th className="px-3 py-2">Frame</th>
              <th className="px-3 py-2">Time</th>
              <th className="px-3 py-2">Zone</th>
              <th className="px-3 py-2">Preview</th>
              <th className="px-3 py-2">Objects</th>
              <th className="px-3 py-2">What was seen</th>
              <th className="px-3 py-2 text-right">Motion</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-6 text-center text-[12px] text-slate-400">
                  No frames match this search.
                </td>
              </tr>
            ) : (
              rows.map((row) => {
                const thumb = mediaUrl(row.image_url);
                const selected = row.id === activeFrameId;
                return (
                  <tr
                    key={row.id}
                    {...clickableRowProps(() => onSelectFrame(row))}
                    className={`vs-row-hover cursor-pointer transition ${
                      selected ? "bg-blue-50/70" : ""
                    }`}
                  >
                    <td className="px-3 py-2 font-mono text-[12px] font-semibold text-slate-900 tabular-nums">
                      #{row.id}
                    </td>
                    <td className="px-3 py-2 font-mono text-[12px] text-slate-600 tabular-nums">
                      {row.clock_time} ({row.timestamp_sec}s)
                    </td>
                    <td className="px-3 py-2 font-mono text-[12px] text-slate-700">
                      {row.zone.replaceAll("_", " ")}
                    </td>
                    <td className="px-3 py-2">
                      {thumb ? (
                        <img
                          src={thumb}
                          alt={`Frame ${row.id}`}
                          className="h-9 w-16 rounded-md border border-slate-200 object-cover"
                        />
                      ) : (
                        <span className="inline-block rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[12px] text-slate-500">
                          SIM
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex flex-wrap gap-1">
                        {row.objects.length === 0 ? (
                          <span className="text-[12px] text-slate-400">{row.analyzer_mode === "unavailable" ? "unknown" : "none"}</span>
                        ) : (
                          row.objects.map((o, i) => (
                            <StatusPill
                              key={`${o.label}-${i}`}
                              label={o.count > 1 ? `${o.count} × ${o.label}` : o.label}
                              tone={o.category === "person" ? "WARN" : "INFO"}
                              dot={false}
                            />
                          ))
                        )}
                      </div>
                    </td>
                    <td className="max-w-md px-3 py-2 text-slate-700">
                      <p className="truncate font-medium text-slate-900">{row.log_line}</p>
                      <p className="truncate text-[12px] text-slate-500">{row.caption}</p>
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[12px] text-slate-600 tabular-nums">
                      {(row.motion_score * 100).toFixed(1)}%
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
