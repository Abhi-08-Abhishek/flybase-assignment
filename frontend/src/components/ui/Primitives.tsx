"use client";

import React from "react";
import { Search, X } from "lucide-react";
import type { Severity } from "@/types/mission";

export const INPUT_CLS =
  "w-full rounded-md border border-slate-200 bg-white text-slate-900 placeholder:text-slate-400 shadow-2xs transition hover:border-slate-300 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/15 disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-400";

export function SearchInput({
  value,
  onChange,
  placeholder = "Search...",
  className = "",
}: {
  value: string;
  onChange: (val: string) => void;
  placeholder?: string;
  className?: string;
}) {
  return (
    <div className={`relative flex items-center ${className}`}>
      <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-slate-400" />
      <input
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className={`${INPUT_CLS} h-8 pl-8 pr-7 text-[12px]`}
      />
      {value && (
        <button
          type="button"
          onClick={() => onChange("")}
          aria-label="Clear search"
          className="absolute right-1.5 rounded-md p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      )}
    </div>
  );
}

const PILL_TONES: Record<string, string> = {
  CRITICAL: "border-rose-200 bg-rose-50/70 text-rose-700",
  WARN: "border-amber-200 bg-amber-50/70 text-amber-700",
  INFO: "border-blue-200 bg-blue-50/70 text-blue-700",
  emerald: "border-emerald-200 bg-emerald-50/70 text-emerald-700",
  slate: "border-slate-200 bg-white text-slate-700",
};

const DOT_TONES: Record<string, string> = {
  CRITICAL: "bg-rose-600",
  WARN: "bg-amber-500",
  INFO: "bg-blue-600",
  emerald: "bg-emerald-500",
  slate: "bg-slate-400",
};

export function StatusPill({
  label,
  tone = "slate",
  dot = true,
}: {
  label: string;
  tone?: Severity | "emerald" | "slate";
  dot?: boolean;
}) {
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-[10.5px] font-medium tabular-nums ${
        PILL_TONES[tone] ?? PILL_TONES.slate
      }`}
    >
      {dot && <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${DOT_TONES[tone] ?? DOT_TONES.slate}`} />}
      {label}
    </span>
  );
}

export function IconButton({
  icon: Icon,
  label,
  onClick,
  tone = "secondary",
  spin = false,
  disabled = false,
}: {
  icon: React.ComponentType<{ className?: string }>;
  label: string;
  onClick: () => void;
  tone?: "secondary" | "blue" | "rose";
  spin?: boolean;
  disabled?: boolean;
}) {
  const toneCls =
    tone === "blue"
      ? "text-slate-500 hover:bg-blue-50 hover:text-blue-700"
      : tone === "rose"
        ? "text-slate-500 hover:bg-rose-50 hover:text-rose-700"
        : "text-slate-500 hover:bg-slate-100 hover:text-slate-900";

  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      disabled={disabled}
      onClick={(e) => {
        e.stopPropagation();
        onClick();
      }}
      className={`rounded-md bg-transparent p-1.5 transition active:scale-[0.94] disabled:opacity-40 cursor-pointer ${toneCls}`}
    >
      <Icon className={`h-3.5 w-3.5 ${spin ? "animate-spin" : ""}`} />
    </button>
  );
}

export function clickableRowProps(onActivate: () => void) {
  return {
    role: "button" as const,
    tabIndex: 0,
    onClick: (e: React.MouseEvent) => {
      const target = e.target as HTMLElement;
      if (target.closest("a, button, input, select, textarea, label, [data-row-ignore]")) return;
      if (window.getSelection()?.toString()) return;
      onActivate();
    },
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        onActivate();
      }
    },
  };
}
