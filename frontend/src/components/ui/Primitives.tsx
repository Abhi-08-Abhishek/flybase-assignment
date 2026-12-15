"use client";

import React from "react";
import { Search, X } from "lucide-react";
import type { Severity } from "@/types/mission";

export const INPUT_CLS =
  "w-full rounded-[10px] border border-slate-200 bg-white text-slate-900 placeholder:text-slate-500 transition-colors hover:border-slate-300 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/15 disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-400";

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
        className={`${INPUT_CLS} h-9 pl-8 pr-7 text-[13px]`}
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

/** A drone from above, with its camera view below it. */
export function DroneMark() {
  return (
    <svg viewBox="0 0 28 28" className="h-7 w-7 text-blue-600" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
      <path d="M8 7l12 9M20 7L8 16" />
      <circle cx="6" cy="5.5" r="3" /><circle cx="22" cy="5.5" r="3" /><circle cx="6" cy="17.5" r="3" /><circle cx="22" cy="17.5" r="3" />
      <path d="M11 25h6" />
    </svg>
  );
}

/** A ring that fills clockwise, with the percentage in the middle. */
export function ProgressCircle({ percent }: { percent: number }) {
  return (
    <svg viewBox="0 0 56 56" className="h-14 w-14 shrink-0" role="img" aria-label={`${percent}% done`}>
      <circle cx="28" cy="28" r="24" fill="none" stroke="#dde7ff" strokeWidth="5" />
      <circle
        cx="28" cy="28" r="24" fill="none" stroke="#1f53e5" strokeWidth="5" pathLength={100}
        strokeDasharray={`${percent} 100`} transform="rotate(-90 28 28)" className="transition-[stroke-dasharray] duration-500"
      />
      <text x="28" y="32.5" textAnchor="middle" fontSize="13" fontWeight="600" fill="#1b2f72">{percent}%</text>
    </svg>
  );
}

const PILL_TONES: Record<string, string> = {
  CRITICAL: "bg-rose-50 text-rose-700",
  WARN: "bg-amber-50 text-amber-800",
  INFO: "bg-blue-50 text-blue-700",
  emerald: "bg-emerald-50 text-emerald-700",
  slate: "bg-slate-100 text-slate-700",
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
      className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-2 py-0.5 text-[12px] font-medium ${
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
  tone?: "secondary" | "rose";
  spin?: boolean;
  disabled?: boolean;
}) {
  const toneCls =
    tone === "rose"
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
      className={`rounded-lg bg-transparent p-2 transition-colors disabled:opacity-40 cursor-pointer ${toneCls}`}
    >
      <Icon className={`h-4 w-4 ${spin ? "animate-spin" : ""}`} />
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
      if (e.target !== e.currentTarget) return; // A button inside the row handles its own keys.
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        onActivate();
      }
    },
  };
}
