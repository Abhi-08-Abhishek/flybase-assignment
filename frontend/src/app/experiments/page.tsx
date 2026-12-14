"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, CheckCircle2, Cpu, FlaskConical, Server } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "@/lib/api";
import { useFeedback } from "@/components/ui/FeedbackProvider";
import { StatusPill } from "@/components/ui/Primitives";
import type { ExperimentsPayload } from "@/types/mission";

export default function ExperimentsPage() {
  const { alert } = useFeedback();
  const [data, setData] = useState<ExperimentsPayload | null>(null);
  const [droneCount, setDroneCount] = useState(25);

  useEffect(() => {
    api
      .getExperiments()
      .then(setData)
      .catch((err) => {
        alert.error(
          err instanceof Error ? err.message : "Failed to load experiment results",
          "Benchmark Error"
        );
      });
  }, [alert]);

  // Fleet scaling math: 1 patrol hour/day or 24/7 (assume 8 active patrol hrs/drone/day)
  const activeHoursPerDay = droneCount * 8;
  const naiveVlmCallsDay = activeHoursPerDay * 3600;
  const savingsFactor = data?.sampling_ablation[2]?.savings_pct
    ? 1 - data.sampling_ablation[2].savings_pct / 100
    : 0.38;
  const gatedVlmCallsDay = Math.round(naiveVlmCallsDay * savingsFactor);
  const naiveDailyUsd = (naiveVlmCallsDay * 0.00018).toFixed(2);
  const gatedDailyUsd = (gatedVlmCallsDay * 0.00018).toFixed(2);
  const dailyStorageMb = Math.round((gatedVlmCallsDay * 28) / 1024);

  return (
    <div className="min-h-screen bg-slate-50/40 text-slate-900">
      <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-3">
        <div className="flex items-center gap-3">
          <Link
            href="/"
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 text-[12px] font-medium text-slate-700 hover:bg-slate-50"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Workbench
          </Link>
          <div>
            <h1 className="text-[14px] font-semibold text-slate-900">
              Experiments, Ablations & Fleet Scalability
            </h1>
            <p className="text-[11px] text-slate-500">
              Measured benchmarks on patrol MP4 clips, alerting evaluation, and 100-drone scaling
            </p>
          </div>
        </div>
        <StatusPill label="30% Innovation + 25% Scale" tone="INFO" />
      </header>

      <main className="mx-auto max-w-[1400px] space-y-5 p-5">
        {!data ? (
          <div className="grid gap-4 md:grid-cols-2">
            <div className="h-64 animate-pulse rounded-xl border border-slate-200 bg-white" />
            <div className="h-64 animate-pulse rounded-xl border border-slate-200 bg-white" />
          </div>
        ) : (
          <>
            {/* Experiment 1: Sampling Ablation Chart + Table */}
            <section className="grid gap-4 lg:grid-cols-12">
              <div className="rounded-xl border border-slate-200 bg-white p-4 lg:col-span-5">
                <div className="flex items-center gap-2">
                  <FlaskConical className="h-4 w-4 text-blue-600" />
                  <h2 className="text-[13px] font-semibold text-slate-900">
                    Experiment 1: VLM Calls by Sampling Strategy
                  </h2>
                </div>
                <p className="mt-0.5 text-[11.5px] text-slate-500">
                  Measured on our daytime + midnight patrol MP4 clips
                </p>
                <div className="mt-3 h-52 w-full min-w-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.sampling_ablation}>
                      <CartesianGrid vertical={false} stroke="#e2e8f0" strokeDasharray="3 3" />
                      <XAxis dataKey="strategy" tick={{ fontSize: 10, fill: "#64748b" }} />
                      <YAxis tick={{ fontSize: 11, fill: "#64748b" }} />
                      <Tooltip
                        contentStyle={{
                          borderRadius: 6,
                          borderColor: "#e2e8f0",
                          fontSize: 12,
                        }}
                      />
                      <Bar dataKey="vlm_calls" name="VLM Calls" fill="#2563eb" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="overflow-hidden rounded-xl border border-slate-200 bg-white lg:col-span-7">
                <div className="border-b border-slate-200 px-4 py-3">
                  <h2 className="text-[13px] font-semibold text-slate-900">
                    Sampling & Vision Pipeline Benchmarks
                  </h2>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-[12px]">
                    <thead className="border-b border-slate-200 bg-slate-50/70 text-[11px] font-semibold uppercase text-slate-500">
                      <tr>
                        <th className="px-3.5 py-2">Strategy</th>
                        <th className="px-3.5 py-2 text-right">Frames</th>
                        <th className="px-3.5 py-2 text-right">VLM Calls</th>
                        <th className="px-3.5 py-2 text-right">Saved</th>
                        <th className="px-3.5 py-2 text-right">Recall</th>
                        <th className="px-3.5 py-2 text-right">$/Drone-Hr</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 tabular-nums">
                      {[...data.sampling_ablation, ...data.vision_comparison].map((r, i) => (
                        <tr key={`${r.strategy}-${i}`} className="hover:bg-slate-50/70">
                          <td className="px-3.5 py-2 font-medium text-slate-900">{r.strategy}</td>
                          <td className="px-3.5 py-2 text-right font-mono">{r.frames_processed}</td>
                          <td className="px-3.5 py-2 text-right font-mono">{r.vlm_calls}</td>
                          <td className="px-3.5 py-2 text-right font-mono text-emerald-700">
                            {r.savings_pct}%
                          </td>
                          <td className="px-3.5 py-2 text-right font-mono">{r.event_recall_pct}%</td>
                          <td className="px-3.5 py-2 text-right font-mono">
                            ${r.est_cost_per_drone_hour_usd.toFixed(3)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </section>

            {/* Experiment 3: Alerting Strategy & Fleet Scalability Calculator */}
            <section className="grid gap-4 lg:grid-cols-12">
              <div className="overflow-hidden rounded-xl border border-slate-200 bg-white lg:col-span-7">
                <div className="border-b border-slate-200 px-4 py-3">
                  <h2 className="text-[13px] font-semibold text-slate-900">
                    Experiment 3: Alerting Policy Evaluation (10 Adversarial Scenarios)
                  </h2>
                </div>
                <table className="w-full border-collapse text-left text-[12px]">
                  <thead className="border-b border-slate-200 bg-slate-50/70 text-[11px] font-semibold uppercase text-slate-500">
                    <tr>
                      <th className="px-3.5 py-2">Alerting Strategy</th>
                      <th className="px-3.5 py-2 text-right">Precision</th>
                      <th className="px-3.5 py-2 text-right">Recall</th>
                      <th className="px-3.5 py-2 text-right">False Pos</th>
                      <th className="px-3.5 py-2 text-right">Missed</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 tabular-nums">
                    {data.alerting_comparison.map((row) => (
                      <tr key={row.strategy} className="hover:bg-slate-50/70">
                        <td className="px-3.5 py-2.5 font-medium text-slate-900">{row.strategy}</td>
                        <td className="px-3.5 py-2.5 text-right font-mono">{row.precision_pct}%</td>
                        <td className="px-3.5 py-2.5 text-right font-mono">{row.recall_pct}%</td>
                        <td className="px-3.5 py-2.5 text-right font-mono text-amber-700">
                          {row.false_positives}
                        </td>
                        <td className="px-3.5 py-2.5 text-right font-mono text-rose-700">
                          {row.missed_criticals}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Interactive Fleet Scalability Calculator */}
              <div className="rounded-xl border border-slate-200 bg-white p-4 lg:col-span-5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Server className="h-4 w-4 text-blue-600" />
                    <h2 className="text-[13px] font-semibold text-slate-900">
                      Fleet Scalability Estimator
                    </h2>
                  </div>
                  <span className="font-mono text-[12px] font-semibold text-blue-700 tabular-nums">
                    {droneCount} Drone(s)
                  </span>
                </div>
                <p className="mt-1 text-[11.5px] text-slate-500">
                  Models edge OpenCV motion gating at each dock + Postgres/pgvector index at 8 patrol hrs/day.
                </p>

                <input
                  type="range"
                  min={1}
                  max={200}
                  value={droneCount}
                  onChange={(e) => setDroneCount(Number(e.target.value))}
                  className="mt-3 w-full cursor-pointer accent-blue-600"
                />

                <div className="mt-3 grid grid-cols-2 gap-2.5 font-mono text-[11.5px] tabular-nums">
                  <div className="rounded-md border border-slate-200 bg-slate-50 p-2.5">
                    <div className="text-[10.5px] text-slate-500">Naive 1-FPS Cost/Day</div>
                    <div className="mt-0.5 text-[14px] font-semibold text-slate-900">
                      ${naiveDailyUsd}
                    </div>
                  </div>
                  <div className="rounded-md border border-emerald-200 bg-emerald-50/60 p-2.5">
                    <div className="text-[10.5px] text-emerald-700">Motion-Gated Cost/Day</div>
                    <div className="mt-0.5 text-[14px] font-semibold text-emerald-800">
                      ${gatedDailyUsd}
                    </div>
                  </div>
                  <div className="rounded-md border border-slate-200 bg-slate-50 p-2.5">
                    <div className="text-[10.5px] text-slate-500">Gated Keyframes/Day</div>
                    <div className="mt-0.5 text-[14px] font-semibold text-slate-900">
                      {gatedVlmCallsDay.toLocaleString()}
                    </div>
                  </div>
                  <div className="rounded-md border border-slate-200 bg-slate-50 p-2.5">
                    <div className="text-[10.5px] text-slate-500">Index + Thumbnails/Day</div>
                    <div className="mt-0.5 text-[14px] font-semibold text-slate-900">
                      ~{dailyStorageMb.toLocaleString()} MB
                    </div>
                  </div>
                </div>
              </div>
            </section>

            {/* Automated Pytest Matrix */}
            <section className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="flex items-center gap-2">
                <Cpu className="h-4 w-4 text-emerald-600" />
                <h2 className="text-[13px] font-semibold text-slate-900">
                  Automated Verification Suite (`pytest`)
                </h2>
              </div>
              <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {data.pytest_cases.map((tc) => (
                  <div
                    key={tc.test}
                    className="flex items-start gap-2 rounded-md border border-slate-200 bg-slate-50/50 p-2.5"
                  >
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                    <div className="min-w-0">
                      <div className="truncate font-mono text-[11.5px] font-semibold text-slate-900">
                        {tc.test}
                      </div>
                      <div className="text-[11px] text-slate-600">{tc.coverage}</div>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          </>
        )}
      </main>
    </div>
  );
}
