"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown, Search, Trash2 } from "lucide-react";

export interface SelectOption {
  value: string;
  label: string;
}

interface SelectProps {
  value: string;
  onValueChange: (value: string) => void;
  options: SelectOption[];
  placeholder?: string;
  ariaLabel?: string;
  className?: string;
  size?: "sm" | "md";
  /** Shows a delete icon on every row. */
  onDelete?: (option: SelectOption) => void;
}

export function Select({
  value,
  onValueChange,
  options,
  placeholder = "Select...",
  ariaLabel,
  className = "",
  size = "sm",
  onDelete,
}: SelectProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [coords, setCoords] = useState<{ top: number; left: number; width: number; up: boolean }>({
    top: 0,
    left: 0,
    width: 220,
    up: false,
  });
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  const active = options.find((o) => o.value === value);
  const searchable = options.length > 8;
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter((o) => o.label.toLowerCase().includes(q));
  }, [options, query]);

  const updatePosition = () => {
    if (!triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const spaceBelow = window.innerHeight - rect.bottom;
    const spaceAbove = rect.top;
    const up = spaceBelow < 220 && spaceAbove > spaceBelow;
    setCoords({
      top: up ? rect.top - 4 : rect.bottom + 4,
      left: rect.left,
      width: Math.max(rect.width, 180),
      up,
    });
  };

  useEffect(() => {
    if (!open) return;
    updatePosition();
    const onDocClick = (e: MouseEvent) => {
      const target = e.target as Node;
      if (triggerRef.current?.contains(target) || menuRef.current?.contains(target)) return;
      setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("mousedown", onDocClick);
    window.addEventListener("keydown", onKey);
    window.addEventListener("resize", updatePosition);
    return () => {
      window.removeEventListener("mousedown", onDocClick);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", updatePosition);
    };
  }, [open]);

  const sizeCls = size === "sm" ? "h-9 px-3 text-[13px]" : "h-10 px-3 text-[14px]";

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        aria-label={ariaLabel}
        aria-expanded={open}
        onClick={() => {
          setQuery("");
          setOpen((v) => !v);
        }}
        className={`inline-flex items-center justify-between gap-2 rounded-[10px] border border-slate-200 bg-white font-medium text-slate-800 transition-colors hover:border-slate-300 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/15 cursor-pointer ${sizeCls} ${className}`}
      >
        <span className="truncate">{active ? active.label : placeholder}</span>
        <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-400" />
      </button>

      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={menuRef}
            style={{
              position: "fixed",
              left: coords.left,
              width: coords.width,
              top: coords.up ? undefined : coords.top,
              bottom: coords.up ? window.innerHeight - coords.top : undefined,
            }}
            className="z-[130] overflow-hidden rounded-xl border border-slate-200 bg-white shadow-[0_8px_24px_rgba(0,0,0,0.1)]"
          >
            {searchable && (
              <div className="flex items-center gap-1.5 border-b border-slate-100 px-2.5 py-1.5">
                <Search className="h-3.5 w-3.5 text-slate-400" />
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Filter..."
                  autoFocus
                  className="w-full text-[12px] text-slate-800 placeholder:text-slate-400 focus:outline-none"
                />
              </div>
            )}
            <div className="max-h-60 overflow-y-auto py-1">
              {filtered.map((opt) => {
                const selected = opt.value === value;
                return (
                  <div key={opt.value} className="flex items-center">
                  <button
                    type="button"
                    onClick={() => {
                      onValueChange(opt.value);
                      setOpen(false);
                    }}
                    className={`flex min-w-0 flex-1 items-center justify-between gap-2 px-3 py-2 text-left text-[13px] transition-colors cursor-pointer ${
                      selected
                        ? "bg-blue-50 font-medium text-blue-700"
                        : "text-slate-700 hover:bg-slate-50"
                    }`}
                  >
                    <span className="truncate">{opt.label}</span>
                    {selected && <Check className="h-3.5 w-3.5 shrink-0 text-blue-600" />}
                  </button>
                  {onDelete && (
                    <button
                      type="button" aria-label={`Delete ${opt.label}`} title="Delete"
                      onClick={() => {
                        setOpen(false);
                        onDelete(opt);
                      }}
                      className="mx-1 shrink-0 rounded-md p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600 cursor-pointer"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                  </div>
                );
              })}
              {filtered.length === 0 && (
                <div className="px-3 py-2 text-[12px] text-slate-400">No matches</div>
              )}
            </div>
          </div>,
          document.body
        )}
    </>
  );
}
