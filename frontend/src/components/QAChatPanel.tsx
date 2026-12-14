"use client";

import React, { useState } from "react";
import { Bot, ChevronDown, ChevronRight, Send, Wrench } from "lucide-react";
import { api } from "@/lib/api";
import type { QAResponse } from "@/types/mission";
import { useFeedback } from "./ui/FeedbackProvider";
import { INPUT_CLS, StatusPill } from "./ui/Primitives";

interface QAChatPanelProps {
  missionId: string;
  onJumpToFrameId: (frameId: number) => void;
}

const SUGGESTED_QUESTIONS = [
  "What objects were in the video?",
  "How many times did the Blue Ford F150 enter?",
  "Were any alerts raised at midnight?",
];

export function QAChatPanel({ missionId, onJumpToFrameId }: QAChatPanelProps) {
  const { alert } = useFeedback();
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<QAResponse[]>([]);
  const [loading, setLoading] = useState(false);
  const [expandedTrace, setExpandedTrace] = useState<Record<number, boolean>>({});

  const submitQuestion = async (qText: string) => {
    const trimmed = qText.trim();
    if (!trimmed || loading) return;
    setLoading(true);
    setQuestion("");
    try {
      const res = await api.askQuestion(missionId, trimmed);
      setHistory((prev) => [...prev, res]);
    } catch (err) {
      alert.error(err instanceof Error ? err.message : "Q&A request failed", "Agent Error");
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div className="flex items-center justify-between border-b border-slate-200 px-3.5 py-2.5">
        <div className="flex items-center gap-2">
          <Bot className="h-4 w-4 text-blue-600" />
          <h2 className="text-[13px] font-semibold text-slate-900">
            Grounded Q&A Agent
          </h2>
        </div>
        <StatusPill label="Tool-Calling" tone="emerald" />
      </div>

      {/* Quick Prompt Chips */}
      <div className="flex flex-wrap gap-1.5 border-b border-slate-100 bg-slate-50/60 px-3 py-2">
        {SUGGESTED_QUESTIONS.map((sq) => (
          <button
            key={sq}
            type="button"
            onClick={() => void submitQuestion(sq)}
            className="rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:border-blue-300 hover:bg-blue-50/50 cursor-pointer"
          >
            {sq}
          </button>
        ))}
      </div>

      {/* Conversation History */}
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3.5">
        {history.length === 0 ? (
          <div className="rounded-md border border-dashed border-slate-200 bg-slate-50/40 p-4 text-[12px] text-slate-500">
            Ask follow-up questions about tracked objects, time ranges, or alert recommendations. Every answer cites indexed frame IDs.
          </div>
        ) : (
          history.map((item, idx) => (
            <div key={idx} className="space-y-2 rounded-lg border border-slate-200 bg-slate-50/40 p-3">
              <div className="text-[12px] font-semibold text-slate-900">
                Q: {item.question}
              </div>
              <div className="whitespace-pre-line text-[12px] leading-relaxed text-slate-700">
                {item.answer}
              </div>

              {item.citations.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 pt-1">
                  <span className="text-[10.5px] font-medium uppercase tracking-wide text-slate-400">
                    Citations:
                  </span>
                  {item.citations.map((c) => (
                    <button
                      key={c.frame_id}
                      type="button"
                      onClick={() => onJumpToFrameId(c.frame_id)}
                      className="rounded-md border border-blue-200 bg-blue-50/70 px-2 py-0.5 font-mono text-[10.5px] font-medium text-blue-700 hover:bg-blue-100 cursor-pointer"
                    >
                      Frame #{c.frame_id} @ {c.clock_time}
                    </button>
                  ))}
                </div>
              )}

              {item.tool_trace.length > 0 && (
                <div className="pt-1">
                  <button
                    type="button"
                    onClick={() =>
                      setExpandedTrace((prev) => ({ ...prev, [idx]: !prev[idx] }))
                    }
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 hover:text-slate-800 cursor-pointer"
                  >
                    {expandedTrace[idx] ? (
                      <ChevronDown className="h-3.5 w-3.5" />
                    ) : (
                      <ChevronRight className="h-3.5 w-3.5" />
                    )}
                    <Wrench className="h-3 w-3" />
                    Agent Tool Trace ({item.tool_trace.length})
                  </button>
                  {expandedTrace[idx] && (
                    <div className="mt-1.5 space-y-1 rounded-md border border-slate-200 bg-white p-2 font-mono text-[10.5px] text-slate-600">
                      {item.tool_trace.map((t, ti) => (
                        <div key={ti}>
                          <span className="font-semibold text-slate-900">{t.tool_name}</span>(
                          {JSON.stringify(t.arguments)}) → {t.result_summary}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))
        )}
      </div>

      {/* Input Bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submitQuestion(question);
        }}
        className="flex items-center gap-2 border-t border-slate-200 p-2.5"
      >
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about objects, time windows, or alerts..."
          className={`${INPUT_CLS} h-8 flex-1 px-2.5 text-[12px]`}
        />
        <button
          type="submit"
          disabled={loading || !question.trim()}
          className="bg-primary-btn inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border px-3 text-[12px] font-medium disabled:opacity-50 cursor-pointer"
        >
          <Send className="h-3.5 w-3.5" />
          {loading ? "Thinking" : "Ask"}
        </button>
      </form>
    </section>
  );
}
