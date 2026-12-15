"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Check, ChevronRight, X } from "lucide-react";
import { api } from "@/lib/api";
import { plain } from "@/lib/labels";
import { DroneMark, StatusPill } from "@/components/ui/Primitives";
import type { ExperimentMetricRow, ExperimentsPayload, VisionRun } from "@/types/mission";

const usd = (value: number, digits = 2) => `$${value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
const percent = (value: number | null) => value === null ? "n/a" : `${value}%`;

const isUsed = (row: ExperimentMetricRow) => row.strategy.includes("(used)");
/** "Motion gate, 2 s gap (used)" in everyday words. */
const policyName = (strategy: string) => {
  const gap = strategy.match(/^Motion gate, (\d+) s gap/)?.[1];
  return gap ? `Only when something moves, at most every ${gap === "1" ? "second" : `${gap} seconds`}` : strategy;
};
const STRATEGY_NAMES: Record<string, string> = {
  "Any detected object (baseline)": "Alert on every object",
  "Implemented text-to-alert pipeline": "The rules of this app",
};

function Section({ title, intro, children }: { title: string; intro: React.ReactNode; children: React.ReactNode }) {
  return (
    <section>
      <h2 className="text-[22px] leading-7 font-semibold">{title}</h2>
      <p className="mt-1.5 max-w-3xl text-[15px] leading-6 text-slate-600">{intro}</p>
      <div className="mt-5">{children}</div>
    </section>
  );
}

function More({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <details className="group text-[14px]">
      <summary className="inline-flex list-none items-center gap-1 rounded font-medium text-blue-700">
        <ChevronRight className="h-4 w-4 transition-transform group-open:rotate-90" />
        {label}
      </summary>
      <div className="mt-3">{children}</div>
    </details>
  );
}

/** One block for every AI call, so the difference can be seen and not only read. */
function CallBlocks({ rows }: { rows: ExperimentMetricRow[] }) {
  return (
    <div className="rounded-[20px] bg-slate-950 px-5 py-2 text-white shadow-[0_8px_24px_rgba(0,0,0,0.12)] sm:px-6">
      {rows.map((row) => {
        const used = isUsed(row);
        return (
          <div key={row.strategy} className="grid gap-x-6 gap-y-3 border-b border-white/10 py-4 last:border-0 md:grid-cols-[230px_minmax(0,1fr)_auto] md:items-center">
            <div>
              <p className={`text-[14px] leading-5 ${used ? "font-semibold text-white" : "text-[#d6d6de]"}`}>{policyName(row.strategy)}</p>
              {used && <p className="mt-0.5 text-[13px] leading-5 text-[#9dbbff]">Used in this app</p>}
            </div>
            <div className="flex flex-wrap gap-1" role="img" aria-label={`${row.vlm_calls} AI calls`}>
              {Array.from({ length: row.vlm_calls }, (_, i) => <span key={i} className={`h-5 w-2 rounded-[3px] ${used ? "bg-[#7ea6ff]" : "bg-[#5a5a66]"}`} />)}
            </div>
            <dl className="grid grid-cols-3 gap-5 md:w-[290px] md:text-right">
              {[
                ["AI calls", row.vlm_calls],
                ["Frames sent", `${row.keyframes} of ${row.frames_processed}`],
                ["Per drone-hour", usd(row.est_cost_per_drone_hour_usd)],
              ].map(([name, value]) => (
                <div key={name}><dt className="text-[12px] leading-4 text-[#a9a9b4]">{name}</dt><dd className="mt-0.5 text-[15px] leading-5 font-medium">{value}</dd></div>
              ))}
            </dl>
          </div>
        );
      })}
    </div>
  );
}

function ClipCard({ name, runs }: { name: string; runs: VisionRun[] }) {
  return (
    <div className="card p-5">
      <h3 className="text-[16px] leading-6 font-semibold">{name}</h3>
      <p className="text-[13px] leading-5 text-slate-500">The same {runs[0].keyframes} frames for each way</p>
      <ul className="mt-3 divide-y divide-slate-100">
        {runs.map((run) => (
          <li key={run.method} className="py-4 last:pb-0">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <p className="text-[15px] leading-5 font-medium">{run.method_name}</p>
              {run.method === "burst_memory" && <span className="text-[13px] font-medium text-blue-700">Used in this app</span>}
            </div>
            <dl className="mt-2.5 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
              {[
                ["AI calls", run.calls],
                ["Time per call", run.median_call_seconds === null ? "n/a" : `${run.median_call_seconds} s`],
                ["Cost", usd(run.usd, 4)],
                ["Frames lost", run.keyframes_unavailable],
                ...(run.score ? [
                  ["People count right", percent(run.score.people_exact_pct)],
                  ["Vehicle precision", percent(run.score.vehicle_precision_pct)],
                  ["Vehicle recall", percent(run.score.vehicle_recall_pct)],
                ] : []),
              ].map(([label, value]) => (
                <div key={label}><dt className="text-[12px] leading-4 text-slate-500">{label}</dt><dd className="mt-0.5 text-[15px] leading-5 font-medium">{value}</dd></div>
              ))}
            </dl>
            <p className="mt-2.5 text-[13px] leading-5 text-slate-600">
              <span className="font-medium text-slate-900">{run.distinct_vehicles} vehicles:</span> {run.vehicle_groups.join(", ") || "none"}
            </p>
            {run.method === "burst_memory" && run.score && run.score.worst_frames.length > 0 && (
              <div className="mt-3">
                <More label="Frames it got wrong">
                  <ul className="space-y-1.5 text-[13px] leading-5 text-slate-600">
                    {run.score.worst_frames.map((f) => (
                      <li key={f.frame_index}>Second {f.frame_index}: expected {f.expected_people} people and {f.expected_vehicles.join(", ") || "no vehicles"}, found {f.found_people} people and {f.found_vehicles.join(", ") || "no vehicles"}</li>
                    ))}
                  </ul>
                </More>
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Fleet({ everySecond, used }: { everySecond: ExperimentMetricRow; used: ExperimentMetricRow }) {
  const [drones, setDrones] = useState(25);
  const perMinute = (row: ExperimentMetricRow) => Math.ceil((drones * 60 * row.vlm_calls) / row.frames_processed).toLocaleString("en-US");
  const perDay = (row: ExperimentMetricRow) => usd(row.est_cost_per_drone_hour_usd * drones * 8, 0);
  return (
    <div className="card grid gap-x-10 gap-y-6 p-5 sm:p-6 lg:grid-cols-[300px_minmax(0,1fr)] lg:items-center">
      <label className="block">
        <span className="flex items-baseline justify-between text-[15px] font-medium">Drones<span className="text-[28px] leading-8 font-semibold">{drones}</span></span>
        <input type="range" min={1} max={200} value={drones} onChange={(e) => setDrones(Number(e.target.value))} className="mt-3 block w-full cursor-pointer accent-blue-600" />
      </label>
      <dl className="grid gap-4 sm:grid-cols-2">
        {([["Cost per day", perDay], ["AI calls per minute", perMinute]] as const).map(([label, value]) => (
          <div key={label} className="rounded-xl bg-slate-50 p-4">
            <dt className="text-[13px] leading-5 text-slate-600">{label}</dt>
            <dd className="mt-1 text-[28px] leading-8 font-semibold">{value(used)}</dd>
            <dd className="mt-1 text-[13px] leading-5 text-slate-600">instead of {value(everySecond)} when every second is sent alone</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function Results({ data }: { data: ExperimentsPayload }) {
  const everySecond = data.sampling_ablation[0];
  const used = data.sampling_ablation.find(isUsed) ?? everySecond;
  const [baseline, rules] = data.alerting_comparison;
  const vision = data.vision_runs;
  const runs = vision?.runs ?? [];
  const scored = runs.some((run) => run.score);
  const memoryChangedNothing = runs.filter((run) => run.method === "burst").every((run) => runs.some((other) => other.clip === run.clip && other.method === "burst_memory" && other.distinct_vehicles === run.distinct_vehicles));
  const passed = data.pytest_cases.filter((test) => test.status === "passed").length;
  const allPassed = passed === data.pytest_cases.length;

  return (
    <div className="space-y-14">
      <div>
        <h1 className="text-[28px] leading-9 font-semibold">What was tested, and what it showed</h1>
        <p className="mt-2 max-w-3xl text-[16px] leading-6 text-slate-600">{data.dataset_description}</p>
        <dl className="mt-7 grid gap-x-8 gap-y-6 sm:grid-cols-3">
          {[
            [`${used.vlm_calls} AI calls`, `for ${used.frames_processed} seconds of video, instead of ${everySecond.vlm_calls}`],
            [`${usd(used.est_cost_per_drone_hour_usd)} per drone-hour`, `instead of ${usd(everySecond.est_cost_per_drone_hour_usd)} when every second is sent alone`],
            ...(rules && baseline ? [[`${rules.missed_events} missed events`, `in ${rules.scenarios_tested} written situations. Alerting on every object missed ${baseline.missed_events}`]] : []),
          ].map(([figure, note]) => (
            <div key={figure} className="border-t-2 border-slate-900 pt-3">
              <dt className="text-[24px] leading-8 font-semibold">{figure}</dt>
              <dd className="mt-0.5 text-[14px] leading-5 text-slate-600">{note}</dd>
            </div>
          ))}
        </dl>
      </div>

      <Section
        title="Which seconds of the video should the AI see?"
        intro={`Each block is one AI call for the same ${used.frames_processed}-second car park video. Waiting longer between pictures is cheaper, but can miss something that is visible for only a moment.`}
      >
        <CallBlocks rows={data.sampling_ablation} />
        <p className="mt-3 text-[13px] leading-5 text-slate-500">{everySecond.evidence}</p>
      </Section>

      {vision && (
        <Section
          title="One picture at a time, or six together?"
          intro={`Six pictures in one call need far fewer calls. Object memory carries names from one call to the next${memoryChangedNothing ? ", but it did not change the vehicle count on these two short videos" : ""}.`}
        >
          <div className="grid items-start gap-5 lg:grid-cols-2">
            {Object.entries(vision.clips).map(([id, clip]) => {
              const own = runs.filter((run) => run.clip === id);
              return own.length > 0 && <ClipCard key={id} name={clip.name} runs={own} />;
            })}
          </div>
          {!scored && <p className="mt-4 rounded-xl bg-amber-50 px-4 py-3 text-[14px] leading-5 text-amber-900">Accuracy is not scored yet, because no person has labelled these frames. The vehicle lists show what the AI reported.</p>}
          <p className="mt-3 text-[13px] leading-5 text-slate-500">
            Model {vision.model}, recorded on {new Date(vision.generated_at).toLocaleDateString()}. Cost uses the measured tokens and a list price of {usd(vision.usd_per_m_input)} (input) and {usd(vision.usd_per_m_output)} (output) per million tokens.
            {scored && ` Scores compare with labels made by a person on ${runs.find((run) => run.clip === "car_park")?.keyframes ?? 0} car park and ${runs.find((run) => run.clip === "street")?.keyframes ?? 0} street frames.`}
          </p>
        </Section>
      )}

      <Section
        title="Do the right events raise an alert?"
        intro={`${data.scenario_results.length} situations were typed in and went through the same memory and rules as video. They were written together with the rules, so a perfect score shows the rules work as designed, not that the AI sees everything.`}
      >
        <div className="card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[14px]">
              <thead className="bg-slate-50 text-[13px] text-slate-500">
                <tr>{["Way to alert", "False alerts", "Missed events", "Missed critical events", "Precision", "Recall"].map((name, i) => <th key={name} className={`px-5 py-3 font-medium ${i ? "text-right" : ""}`}>{name}</th>)}</tr>
              </thead>
              <tbody>
                {data.alerting_comparison.map((row) => (
                  <tr key={row.strategy} className="border-t border-slate-100">
                    <td className="px-5 py-3.5 font-medium">{STRATEGY_NAMES[row.strategy] ?? row.strategy}</td>
                    {[row.false_positives, row.missed_events, row.missed_criticals].map((count, i) => <td key={i} className={`px-5 py-3.5 text-right font-medium ${count ? "text-rose-700" : "text-emerald-700"}`}>{count}</td>)}
                    <td className="px-5 py-3.5 text-right">{row.precision_pct}%</td>
                    <td className="px-5 py-3.5 text-right">{row.recall_pct}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="border-t border-slate-100 px-5 py-4">
            <More label={`Show all ${data.scenario_results.length} situations`}>
              <ul className="grid gap-x-8 lg:grid-cols-2">
                {data.scenario_results.map((row) => (
                  <li key={row.scenario} className="flex items-start gap-2.5 border-b border-slate-100 py-2.5 leading-5">
                    {row.passed ? <Check aria-label="Pass" className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" /> : <X aria-label="Fail" className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />}
                    <span className="min-w-0 flex-1 first-letter:uppercase">{row.scenario}</span>
                    <span className="max-w-[50%] text-right text-slate-600">
                      {row.expected_rules.map(plain).join(", ") || "No alert"}
                      {!row.passed && <span className="block text-rose-700">Got: {row.actual_rules.map(plain).join(", ") || "No alert"}</span>}
                    </span>
                  </li>
                ))}
              </ul>
            </More>
          </div>
        </div>
      </Section>

      <Section
        title="What would more drones cost?"
        intro="An estimate: every drone flies 8 hours a day over a scene as busy as the car park video. A busier scene costs more. This is arithmetic, not a load test."
      >
        <Fleet everySecond={everySecond} used={used} />
      </Section>

      <Section title="Is the code tested?" intro="Results of the last recorded run for this exact version of the code.">
        <div className="card p-5">
          {data.pytest_cases.length === 0 ? (
            <p className="text-[14px] text-amber-800">No recorded test run matches this version of the code.</p>
          ) : (
            <>
              <div className="mb-3 flex flex-wrap items-center gap-3">
                <p className="text-[20px] leading-7 font-semibold">{passed} of {data.pytest_cases.length} tests passed</p>
                <StatusPill label={allPassed ? "All passed" : "Some failed"} tone={allPassed ? "emerald" : "CRITICAL"} />
              </div>
              <More label="Show every test">
                <ul className="gap-8 text-[13px] lg:columns-2">
                  {data.pytest_cases.map((test, i) => (
                    <li key={`${test.test}-${i}`} className="flex items-start gap-2 py-1 leading-5 break-words text-slate-700">
                      {test.status === "passed" ? <Check aria-label="Passed" className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" /> : <X aria-label="Failed" className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />}
                      <span className="min-w-0">{test.test.replace(/^.*::/, "").replace(/^test_/, "").replaceAll("_", " ")}</span>
                    </li>
                  ))}
                </ul>
              </More>
            </>
          )}
        </div>
      </Section>

      <Section title="How it was measured" intro={data.methodology}>
        <p className="text-[13px] leading-5 text-slate-500">Measured on {new Date(data.generated_at).toLocaleString()}</p>
      </Section>
    </div>
  );
}

export default function ExperimentsPage() {
  const [data, setData] = useState<ExperimentsPayload | null>(null);
  const [error, setError] = useState("");
  const load = () => {
    setError("");
    api.getExperiments().then(setData).catch((err) => setError(err instanceof Error ? err.message : "The measurements could not be loaded."));
  };
  useEffect(load, []);

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 sm:px-6">
        <Link href="/" className="flex items-center gap-2.5 rounded-lg text-[16px] leading-6 font-semibold"><DroneMark />Drone Security Analyst</Link>
        <Link href="/" className="btn btn-plain"><ArrowLeft className="h-4 w-4" />Dashboard</Link>
      </header>
      <main className="mx-auto max-w-[1120px] px-4 pt-8 pb-16 sm:px-6 sm:pt-10">
        {data ? <Results data={data} /> : error ? (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-rose-50 px-5 py-4 text-[14px] text-rose-900">
            {error}
            <button type="button" onClick={load} className="btn btn-plain">Try again</button>
          </div>
        ) : (
          <div role="status" aria-label="Loading the measurements" className="animate-pulse space-y-6">
            <div className="h-9 w-2/3 rounded-xl bg-slate-200/70" />
            <div className="grid gap-8 sm:grid-cols-3">{[0, 1, 2].map((i) => <div key={i} className="h-20 rounded-xl bg-slate-200/70" />)}</div>
            <div className="h-80 rounded-[20px] bg-slate-200/70" />
          </div>
        )}
      </main>
    </div>
  );
}
