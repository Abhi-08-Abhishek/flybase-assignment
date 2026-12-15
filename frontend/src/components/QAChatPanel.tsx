"use client";

import React, { useEffect, useRef, useState } from "react";
import { ArrowUp, ChevronRight, RotateCw } from "lucide-react";
import { api } from "@/lib/api";
import type { EntityTrack, QAResponse } from "@/types/mission";

interface QAChatPanelProps {
  missionId: string;
  entities: EntityTrack[];
  onJumpToFrameId: (frameId: number) => void;
}

const FRAME_TAG = /\[Frame #(\d+)(?: @ ([^\]]+))?\]/g;

function FrameLink({ time, onClick }: { time: string; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} title="Show this frame" className="rounded-md bg-blue-50 px-1.5 py-0.5 text-[13px] font-medium text-blue-700 transition-colors hover:bg-blue-100">
      {time}
    </button>
  );
}

function Question({ text }: { text: string }) {
  return <p className="ml-10 w-fit max-w-full self-end rounded-2xl rounded-br-md bg-slate-900 px-3.5 py-2 text-[14px] leading-5 text-white break-words">{text}</p>;
}

function Answer({ item, onJump }: { item: QAResponse; onJump: (frameId: number) => void }) {
  const times = new Map(item.citations.map((c) => [c.frame_id, c.clock_time]));
  const linked = new Set<number>();
  const parts: React.ReactNode[] = [];
  let end = 0;
  for (const tag of item.answer.matchAll(FRAME_TAG)) {
    const id = Number(tag[1]);
    const time = times.get(id);
    if (!time) continue; // Only frames the answer is really based on become links.
    linked.add(id);
    parts.push(item.answer.slice(end, tag.index), <FrameLink key={tag.index} time={time} onClick={() => onJump(id)} />);
    end = tag.index + tag[0].length;
  }
  parts.push(item.answer.slice(end));
  const others = item.citations.filter((c) => !linked.has(c.frame_id));

  return (
    <div className="animate-enter space-y-2.5">
      <p className="whitespace-pre-line text-[14px] leading-[22px] text-slate-800 break-words">{parts}</p>
      {others.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-[13px] text-slate-500">
          {linked.size > 0 ? "Also looked at" : "Based on"}
          {others.map((c) => <FrameLink key={c.frame_id} time={c.clock_time} onClick={() => onJump(c.frame_id)} />)}
        </div>
      )}
      {item.tool_trace.length > 0 && (
        <details className="group text-[12px] text-slate-500">
          <summary className="inline-flex list-none items-center gap-1 rounded hover:text-slate-800">
            <ChevronRight className="h-3.5 w-3.5 transition-transform group-open:rotate-90" />
            How it was answered
          </summary>
          <ul className="mt-2 space-y-1.5 rounded-lg bg-slate-50 p-3 text-slate-600">
            {item.tool_trace.map((t, i) => (
              <li key={i} className="break-words">
                <span className="font-medium text-slate-900">{t.tool_name.replaceAll("_", " ")}</span>{" "}
                {Object.entries(t.arguments).map(([name, value]) => `${name}: ${String(value)}`).join(", ")}
                <span className="block text-slate-500">{t.result_summary}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** Shown from the moment a question is asked until its answer arrives. */
function Waiting() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return (
    <div role="status" className="flex animate-enter items-center gap-2.5 text-[14px] text-slate-600">
      <span className="flex gap-1" aria-hidden>
        {[0, 160, 320].map((delay) => <span key={delay} className="h-1.5 w-1.5 animate-wait rounded-full bg-blue-600" style={{ animationDelay: `${delay}ms` }} />)}
      </span>
      Looking through the patrol
      {seconds >= 3 && <span aria-hidden className="text-slate-400">{seconds} s</span>}
    </div>
  );
}

export function QAChatPanel({ missionId, entities, onJumpToFrameId }: QAChatPanelProps) {
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<QAResponse[]>([]);
  const [asked, setAsked] = useState(""); // The question without an answer yet.
  const [error, setError] = useState("");
  const listRef = useRef<HTMLDivElement>(null);
  const waiting = asked !== "" && !error;

  const vehicle = entities.find((e) => e.category === "vehicle");
  const used = new Set([asked, ...history.map((h) => h.question)]);
  const suggestions = [
    "What objects were in the video?",
    ...(vehicle ? [`How many times did the ${vehicle.display_label} enter?`] : []),
    "Were there any alerts?",
    "What should the guard do next?",
  ].filter((text) => !used.has(text));
  const started = history.length > 0 || asked !== "";

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" });
  }, [history.length, asked, error]);

  const ask = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || waiting) return;
    setAsked(trimmed);
    setError("");
    setQuestion("");
    try {
      const res = await api.askQuestion(missionId, trimmed, history.slice(-6).map(({ question: q, answer }) => ({ question: q, answer: answer.slice(0, 4000) })));
      setHistory((prev) => [...prev, res]);
      setAsked("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "The question could not be sent.");
    }
  };

  return (
    <section className="card flex h-full min-h-0 flex-col overflow-hidden" aria-label="Ask about this patrol">
      <div className="card-head">
        <h2 className="card-title">Ask about this patrol</h2>
      </div>

      <div ref={listRef} aria-live="polite" className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-5 py-3">
        {!started && (
          <p className="text-[14px] leading-[22px] text-slate-600">
            Ask about objects, times or alerts. Answers link to the frames they are based on.
          </p>
        )}
        {history.map((item, i) => (
          <React.Fragment key={i}>
            <Question text={item.question} />
            <Answer item={item} onJump={onJumpToFrameId} />
          </React.Fragment>
        ))}
        {asked && <Question text={asked} />}
        {waiting && <Waiting />}
        {error && (
          <div role="alert" className="flex animate-enter flex-wrap items-center justify-between gap-2 rounded-xl bg-rose-50 p-3 text-[13px] leading-5 text-rose-900">
            <span className="min-w-0 flex-1">{error}</span>
            <button type="button" onClick={() => void ask(asked)} className="btn btn-plain"><RotateCw className="h-4 w-4" />Try again</button>
          </div>
        )}
      </div>

      {suggestions.length > 0 && (
        <div className={`flex shrink-0 gap-2 px-5 pb-3 ${started ? "flex-wrap" : "flex-col"}`}>
          {suggestions.map((text) => (
            <button
              key={text} type="button" disabled={waiting} onClick={() => void ask(text)}
              className={`shrink-0 rounded-xl border border-slate-200 bg-white text-left font-medium text-slate-800 transition-[background-color,border-color,transform] duration-150 hover:border-blue-300 hover:bg-blue-50 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-45 ${started ? "whitespace-nowrap px-3 py-1.5 text-[13px]" : "px-3.5 py-2.5 text-[14px]"}`}
            >
              {text}
            </button>
          ))}
        </div>
      )}

      <form onSubmit={(e) => { e.preventDefault(); void ask(question); }} className="px-4 pb-4">
        <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 p-1.5 pl-3.5 transition-colors focus-within:border-blue-500 focus-within:bg-white">
          <input
            type="text" value={question} maxLength={2000} onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a question" aria-label="Question"
            className="h-8 min-w-0 flex-1 bg-transparent text-[14px] outline-none placeholder:text-slate-500"
          />
          <button type="submit" aria-label="Ask" disabled={waiting || !question.trim()} className="btn btn-primary !h-8 !w-8 !rounded-lg !p-0">
            <ArrowUp className="h-4 w-4" />
          </button>
        </div>
      </form>
    </section>
  );
}
