"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, CheckCircle2, CircleAlert, FlaskConical } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import { useFeedback } from "@/components/ui/FeedbackProvider";
import type { ExperimentsPayload } from "@/types/mission";

export default function ExperimentsPage() {
  const { alert } = useFeedback();
  const [data, setData] = useState<ExperimentsPayload | null>(null);
  const [error, setError] = useState("");
  const [droneCount, setDroneCount] = useState(25);
  useEffect(() => {
    let active = true;
    api.getExperiments().then((result) => {
      if (active) setData(result);
    }).catch((err) => {
      if (!active) return;
      const message = err instanceof Error ? err.message : "Unable to load measurements";
      setError(message);
      alert.error(message, "Benchmark Error");
    });
    return () => { active = false; };
  }, [alert]);

  const everySecond = data?.sampling_ablation[0];
  const used = data?.sampling_ablation.find((row) => row.strategy.includes("(used)"));
  const perMinute = (row?: { vlm_calls: number; frames_processed: number }) => row ? Math.ceil((droneCount * 60 * row.vlm_calls) / row.frames_processed) : 0;
  const perDay = (row?: { est_cost_per_drone_hour_usd: number }) => `$${((row?.est_cost_per_drone_hour_usd ?? 0) * droneCount * 8).toFixed(0)}`;
  const runs = data?.vision_runs?.runs ?? [];
  const memoryChangedNothing = runs.filter((run) => run.method === "burst").every((run) => runs.some((other) => other.clip === run.clip && other.method === "burst_memory" && other.distinct_vehicles === run.distinct_vehicles));
  const percent = (value: number | null | undefined) => value === null || value === undefined ? "n/a" : `${value}%`;
  const cell = "px-3 py-2 text-right font-mono";

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="flex flex-wrap items-center gap-4 border-b border-slate-200 bg-white px-5 py-3">
        <Link href="/" className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-3 py-2 text-[12px]"><ArrowLeft className="h-4 w-4" />Workbench</Link>
        <div><h1 className="text-[15px] font-semibold">Experiments</h1><p className="text-[12px] text-slate-500">What was tested, what it cost and where it fails</p></div>
      </header>
      <main className="mx-auto max-w-[1400px] space-y-5 p-5">
        {error ? <p role="alert" className="rounded-md border border-rose-200 bg-rose-50 p-4 text-sm">{error}</p> : !data ? <p className="p-6 text-sm text-slate-500">Running the measurements. This can take up to a minute…</p> : <>
          <section className="space-y-2 rounded-xl border border-blue-200 bg-blue-50 p-4 text-[12px] leading-relaxed">
            <h2 className="flex items-center gap-2 text-[14px] font-semibold"><FlaskConical className="h-4 w-4" />What was measured</h2>
            <p>{data.dataset_description}</p><p>{data.methodology}</p>
            <p className="text-slate-500">Measured at {new Date(data.generated_at).toLocaleString()}. </p>
          </section>
          {data.vision_runs && <section className="overflow-auto rounded-xl border border-slate-200 bg-white p-4">
            <h2 className="text-[14px] font-semibold">Three ways to show a video to the AI</h2>
            <p className="mt-1 max-w-3xl text-[12px] text-slate-600">Same analysed frames, same model ({data.vision_runs.model}), recorded {new Date(data.vision_runs.generated_at).toLocaleDateString()}. Showing 6 frames together needs far fewer calls. Object memory carries names from one call to the next{memoryChangedNothing ? ", but it did not change the vehicle count on these two short clips" : ""}.</p>
            <table className="mt-3 w-full text-left text-[12px]"><thead className="bg-slate-50 text-slate-500"><tr><th className="p-3">Clip and method</th><th className={cell}>AI calls</th><th className={cell}>Seconds per call</th><th className={cell}>Cost</th><th className={cell}>Frames lost</th><th className="px-3 py-2">Vehicles counted</th><th className={cell}>People count right</th><th className={cell}>Vehicle precision</th><th className={cell}>Vehicle recall</th></tr></thead><tbody>
              {data.vision_runs.runs.map((run) => <tr key={`${run.clip}-${run.method}`} className={`border-t ${run.method === "single" ? "border-slate-300" : "border-slate-100"}`}><td className="min-w-56 p-3"><p className="font-medium">{run.method_name}</p><p className="text-slate-500">{data.vision_runs?.clips[run.clip].name}</p></td><td className={cell}>{run.calls}</td><td className={cell}>{run.median_call_seconds}</td><td className={cell}>${run.usd.toFixed(4)}</td><td className={cell}>{run.keyframes_unavailable} of {run.keyframes}</td><td className="px-3 py-2"><span className="font-mono">{run.distinct_vehicles}</span> <span className="text-slate-500">{run.vehicle_groups.join(", ")}</span></td>
                {run.score ? <><td className={cell}>{percent(run.score.people_exact_pct)}</td><td className={cell}>{percent(run.score.vehicle_precision_pct)}</td><td className={cell}>{percent(run.score.vehicle_recall_pct)}</td></> : <td colSpan={3} className="px-3 py-2 text-right text-slate-500">Not scored: no human labels yet</td>}</tr>)}
            </tbody></table>
            <p className="mt-2 text-[12px] text-slate-500">Cost uses the measured tokens and a list price of ${data.vision_runs.usd_per_m_input.toFixed(2)} (input) and ${data.vision_runs.usd_per_m_output.toFixed(2)} (output) per million tokens.{data.vision_runs.runs.some((run) => run.score) && <> Scores compare with labels made by a person on {data.vision_runs.runs[0].keyframes} car park and {data.vision_runs.runs.find((run) => run.clip === "street")?.keyframes ?? 0} street frames.</>}</p>
            {data.vision_runs.runs.filter((run) => run.method === "burst_memory" && run.score?.worst_frames.length).map((run) => <div key={run.clip} className="mt-3 text-[12px]"><h3 className="font-semibold">Frames it got wrong: {data.vision_runs?.clips[run.clip].name}</h3><ul className="mt-1 list-disc pl-5">{run.score?.worst_frames.map((frame) => <li key={frame.frame_index}>Second {frame.frame_index}: expected {frame.expected_people} people and {frame.expected_vehicles.join(", ") || "no vehicles"}; found {frame.found_people} people and {frame.found_vehicles.join(", ") || "no vehicles"}.</li>)}</ul></div>)}
          </section>}
          <section className="grid gap-4 xl:grid-cols-12">
            <div className="min-w-0 rounded-xl border border-slate-200 bg-white p-4 xl:col-span-5">
              <h2 className="text-[14px] font-semibold">AI calls needed for the 54-second car park clip</h2>
              <div className="mt-4 h-64"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.sampling_ablation} layout="vertical" margin={{ left: 8, right: 36 }}><CartesianGrid horizontal={false} stroke="#e2e8f0" /><XAxis type="number" tick={{ fontSize: 12 }} /><YAxis type="category" dataKey="strategy" width={180} interval={0} tick={{ fontSize: 12 }} /><Tooltip /><Bar dataKey="vlm_calls" name="AI calls" fill="#2563eb" isAnimationActive={false} label={{ position: "right", fontSize: 12 }} /></BarChart></ResponsiveContainer></div>
            </div>
            <div className="min-w-0 overflow-auto rounded-xl border border-slate-200 bg-white p-4 xl:col-span-7">
              <h2 className="text-[14px] font-semibold">Which frames to send</h2>
              <p className="mt-1 text-[12px] text-slate-600">A larger gap is cheaper but can miss something that is visible for only a moment.</p>
              <table className="mt-3 w-full text-left text-[12px]"><thead className="bg-slate-50 text-slate-500"><tr><th className="p-3">Policy</th><th className={cell}>Frames</th><th className={cell}>Analysed</th><th className={cell}>AI calls</th><th className={cell}>Skipped</th><th className={cell}>Cost per drone-hour</th></tr></thead><tbody className="divide-y divide-slate-100">
                {data.sampling_ablation.map((row) => <tr key={row.strategy}><td className="p-3 font-medium">{row.strategy}</td><td className={cell}>{row.frames_processed}</td><td className={cell}>{row.keyframes}</td><td className={cell}>{row.vlm_calls}</td><td className={cell}>{row.savings_pct}%</td><td className={cell}>${row.est_cost_per_drone_hour_usd.toFixed(2)}</td></tr>)}
              </tbody></table>
              <p className="mt-2 text-[12px] text-slate-500">{data.sampling_ablation[0].evidence}</p>
            </div>
          </section>
          <section className="overflow-auto rounded-xl border border-slate-200 bg-white p-4">
            <h2 className="text-[14px] font-semibold">Alert rules: {data.scenario_results.length} written scenarios</h2>
            <p className="mt-1 text-[12px] text-slate-500">Text descriptions go through the same memory and rules as video. These scenarios were written together with the rules, so a perfect score shows the rules work as designed, not that the AI sees everything.</p>
            <table className="mt-3 w-full text-left text-[12px]"><thead className="bg-slate-50 text-slate-500"><tr><th className="p-3">Strategy</th><th className={cell}>Precision</th><th className={cell}>Recall</th><th className={cell}>False alerts</th><th className={cell}>Missed events</th><th className={cell}>Missed criticals</th></tr></thead><tbody>{data.alerting_comparison.map((row) => <tr key={row.strategy} className="border-t border-slate-100"><td className="p-3">{row.strategy}</td><td className={cell}>{row.precision_pct}%</td><td className={cell}>{row.recall_pct}%</td><td className={cell}>{row.false_positives}</td><td className={cell}>{row.missed_events}</td><td className={cell}>{row.missed_criticals}</td></tr>)}</tbody></table>
            <details className="mt-3 text-[12px]"><summary className="cursor-pointer font-medium text-blue-700">Show every scenario</summary><table className="mt-2 w-full text-left"><thead><tr><th className="p-2">Scenario</th><th className="p-2">Expected</th><th className="p-2">Observed</th><th className="p-2">Result</th></tr></thead><tbody>{data.scenario_results.map((row) => <tr key={row.scenario} className="border-t border-slate-100"><td className="p-2">{row.scenario}</td><td className="p-2">{row.expected_rules.join(", ") || "No alert"}</td><td className="p-2">{row.actual_rules.join(", ") || "No alert"}</td><td className="p-2">{row.passed ? "Pass" : "Fail"}</td></tr>)}</tbody></table></details>
          </section>
          <section className="rounded-xl border border-slate-200 bg-white p-4 text-[12px]">
            <h2 className="text-[14px] font-semibold">Scaling up</h2>
            <p className="mt-1 text-slate-600">Estimate: every drone flies 8 hours a day over a scene as busy as the car park clip. A busier scene costs more. This is arithmetic, not a load test.</p>
            <label className="mt-3 block">Drones: {droneCount}<input aria-label="Number of drones" type="range" min={1} max={200} value={droneCount} onChange={(event) => setDroneCount(Number(event.target.value))} className="mt-1 block w-full accent-blue-600" /></label>
            <div className="mt-4 grid gap-3 sm:grid-cols-4">{[
              ["AI calls per minute, every second", perMinute(everySecond).toLocaleString()],
              ["AI calls per minute, this system", perMinute(used).toLocaleString()],
              ["Cost per day, every second", perDay(everySecond)],
              ["Cost per day, this system", perDay(used)],
            ].map(([label, value]) => <div key={label} className="rounded-md bg-slate-50 p-3"><p className="text-slate-500">{label}</p><p className="mt-1 font-mono text-[16px] font-semibold">{value}</p></div>)}</div>
          </section>
          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <h2 className="text-[14px] font-semibold">Automated tests</h2>
            <p className="mt-1 text-[12px] text-slate-500">Results of the last recorded run for this exact version of the code.</p>
            {data.pytest_cases.length === 0 ? <p className="mt-3 text-[12px] text-amber-700">No recorded test run matches this version of the code.</p> : <><p className="mt-3 flex items-center gap-2 text-[14px] font-semibold">{data.pytest_cases.every((test) => test.status === "passed") ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <CircleAlert className="h-4 w-4 text-amber-600" />}{data.pytest_cases.filter((test) => test.status === "passed").length} of {data.pytest_cases.length} tests passed</p>
              <details className="mt-2 text-[12px]"><summary className="cursor-pointer font-medium text-blue-700">Show every test</summary><ul className="mt-2 columns-1 gap-6 lg:columns-2">{data.pytest_cases.map((test, index) => <li key={`${test.test}-${index}`} className="break-words py-0.5 font-mono">{test.status === "passed" ? "✓" : "✗"} {test.test}</li>)}</ul></details></>}
          </section>
        </>}
      </main>
    </div>
  );
}
