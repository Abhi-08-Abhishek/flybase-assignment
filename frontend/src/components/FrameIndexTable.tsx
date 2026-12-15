"use client";

import React, { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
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
    <section className="card flex min-h-0 flex-col overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-4 pb-3">
        <div className="flex items-center gap-2">
          <h2 className="card-title">
            Frame search
          </h2>
          <span className="text-[13px] text-slate-500">
            {rows.length === initialFrames.length ? `${rows.length} frames` : `${rows.length} of ${initialFrames.length} frames`}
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
            className="w-56"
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
            className="w-36"
          />
          <label className="flex items-center gap-1.5 text-[13px] text-slate-500">From<input
            type="time"
            value={fromClock}
            onChange={(e) => setFromClock(e.target.value)}
            aria-label="From clock time"
            className={`${INPUT_CLS} h-9 px-2.5 text-[13px]`}
          /></label>
          <label className="flex items-center gap-1.5 text-[13px] text-slate-500">to<input
            type="time"
            value={toClock}
            onChange={(e) => setToClock(e.target.value)}
            aria-label="To clock time"
            className={`${INPUT_CLS} h-9 px-2.5 text-[13px]`}
          /></label>
          <button
            type="submit"
            className="btn btn-primary"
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
        <table className="w-full border-collapse text-left text-[13px]">
          <thead className="sticky top-0 z-10 bg-slate-50 text-[13px] text-slate-500">
            <tr>
              <th className="px-3 py-2 font-medium first:pl-5 last:pr-5">Frame</th>
              <th className="px-3 py-2 font-medium first:pl-5 last:pr-5">Time</th>
              <th className="px-3 py-2 font-medium first:pl-5 last:pr-5">Zone</th>
              <th className="px-3 py-2 font-medium first:pl-5 last:pr-5">Preview</th>
              <th className="px-3 py-2 font-medium first:pl-5 last:pr-5">Objects</th>
              <th className="px-3 py-2 font-medium first:pl-5 last:pr-5">What was seen</th>
              <th className="px-3 py-2 font-medium first:pl-5 last:pr-5 text-right">Movement</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-6 text-center text-[13px] text-slate-400">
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
                    className={`transition-colors ${
                      selected ? "bg-blue-50" : "hover:bg-slate-50"
                    }`}
                  >
                    <td className="px-3 py-2 first:pl-5 last:pr-5 text-[13px] font-semibold text-slate-900">
                      #{row.id}
                    </td>
                    <td className="px-3 py-2 first:pl-5 last:pr-5 text-[13px] text-slate-600">
                      {row.clock_time}
                    </td>
                    <td className="px-3 py-2 first:pl-5 last:pr-5 text-[13px] whitespace-nowrap text-slate-700 first-letter:uppercase">
                      {row.zone.replaceAll("_", " ")}
                    </td>
                    <td className="px-3 py-2 first:pl-5 last:pr-5">
                      {thumb ? (
                        <img
                          src={thumb}
                          alt={`Frame ${row.id}`}
                          loading="lazy"
                          decoding="async"
                          className="h-9 w-16 rounded-md bg-slate-100 object-cover"
                        />
                      ) : (
                        <span className="text-[13px] text-slate-500">
                          {row.analyzer_mode === "simulator" ? "Typed" : "Not stored"}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 first:pl-5 last:pr-5">
                      <div className="flex flex-wrap gap-1">
                        {row.objects.length === 0 ? (
                          <span className="text-[13px] text-slate-400">{row.analyzer_mode === "unavailable" ? "unknown" : "none"}</span>
                        ) : (
                          row.objects.map((o, i) => (
                            <StatusPill
                              key={`${o.label}-${i}`}
                              label={o.count > 1 ? `${o.count} × ${o.label}` : o.label}
                              tone="slate"
                              dot={false}
                            />
                          ))
                        )}
                      </div>
                    </td>
                    <td className="max-w-md min-w-56 px-3 sm:w-full sm:max-w-0 py-2 text-slate-700">
                      <p className="truncate font-medium text-slate-900">{row.log_line}</p>
                      <p className="truncate text-[13px] text-slate-500">{row.caption}</p>
                    </td>
                    <td className="px-3 py-2 first:pl-5 last:pr-5 text-right text-[13px] text-slate-600">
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
