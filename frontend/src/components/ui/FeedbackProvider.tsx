"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react";

type ToastTone = "emerald" | "rose" | "amber" | "blue";

interface ToastItem {
  id: string;
  title?: string;
  message: string;
  tone: ToastTone;
  durationMs: number;
}

interface ConfirmOptions {
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "rose" | "amber" | "primary";
}

interface FeedbackContextValue {
  alert: {
    success: (message: string, title?: string) => void;
    error: (message: string, title?: string) => void;
    warning: (message: string, title?: string) => void;
    info: (message: string, title?: string) => void;
  };
  confirm: (opts: ConfirmOptions) => Promise<boolean>;
}

const FeedbackContext = createContext<FeedbackContextValue | null>(null);

export function useFeedback(): FeedbackContextValue {
  const ctx = useContext(FeedbackContext);
  if (!ctx) throw new Error("useFeedback must be used within FeedbackProvider");
  return ctx;
}

const TONE_META: Record<ToastTone, { bar: string; iconBg: string; icon: React.ComponentType<{ className?: string }> }> = {
  emerald: { bar: "bg-emerald-500", iconBg: "border-emerald-200 bg-emerald-50 text-emerald-700", icon: CheckCircle2 },
  rose: { bar: "bg-rose-600", iconBg: "border-rose-200 bg-rose-50 text-rose-700", icon: XCircle },
  amber: { bar: "bg-amber-500", iconBg: "border-amber-200 bg-amber-50 text-amber-700", icon: AlertTriangle },
  blue: { bar: "bg-blue-600", iconBg: "border-blue-200 bg-blue-50 text-blue-700", icon: Info },
};

export function FeedbackProvider({ children }: { children: React.ReactNode }) {
  const [mounted, setMounted] = useState(false);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [pendingConfirm, setPendingConfirm] = useState<{
    opts: ConfirmOptions;
    resolve: (ok: boolean) => void;
  } | null>(null);

  useEffect(() => {
    setMounted(true);
  }, []);

  const dismiss = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const pushToast = useCallback((tone: ToastTone, message: string, title?: string) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    const durationMs = tone === "rose" ? 6000 : 4200;
    setToasts((prev) => [...prev.slice(-3), { id, title, message, tone, durationMs }]);
    window.setTimeout(() => dismiss(id), durationMs);
  }, [dismiss]);

  const confirm = useCallback((opts: ConfirmOptions) => {
    return new Promise<boolean>((resolve) => {
      setPendingConfirm({ opts, resolve });
    });
  }, []);

  useEffect(() => {
    if (!pendingConfirm) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        pendingConfirm.resolve(false);
        setPendingConfirm(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pendingConfirm]);

  const feedbackAlert = useMemo<FeedbackContextValue["alert"]>(() => ({
    success: (m, t) => pushToast("emerald", m, t),
    error: (m, t) => pushToast("rose", m, t),
    warning: (m, t) => pushToast("amber", m, t),
    info: (m, t) => pushToast("blue", m, t),
  }), [pushToast]);
  const value = useMemo<FeedbackContextValue>(() => ({
    alert: feedbackAlert,
    confirm,
  }), [feedbackAlert, confirm]);

  return (
    <FeedbackContext.Provider value={value}>
      {children}
      {mounted &&
        createPortal(
          <div className="pointer-events-none fixed bottom-4 right-4 z-[120] flex w-[380px] max-w-[calc(100vw-2rem)] flex-col items-end gap-2.5">
            {toasts.map((toast) => {
              const meta = TONE_META[toast.tone];
              const Icon = meta.icon;
              return (
                <div
                  key={toast.id}
                  className="pointer-events-auto relative flex w-full overflow-hidden rounded-md border border-slate-200 bg-white shadow-2xl animate-slide-in-right"
                  role="status"
                >
                  <div className={`w-1 shrink-0 ${meta.bar}`} />
                  <div className="flex flex-1 items-start gap-2.5 p-3">
                    <div className={`mt-0.5 rounded-md border p-1 ${meta.iconBg}`}>
                      <Icon className="h-3.5 w-3.5" />
                    </div>
                    <div className="min-w-0 flex-1">
                      {toast.title && (
                        <p className="text-[12px] font-semibold text-slate-900">{toast.title}</p>
                      )}
                      <p className="text-[12px] leading-snug text-slate-600">{toast.message}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => dismiss(toast.id)}
                      aria-label="Dismiss notification"
                      className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}

            {pendingConfirm && (
              <div
                className="pointer-events-auto relative flex w-full overflow-hidden rounded-md border border-slate-200 bg-white shadow-2xl animate-slide-in-right"
                role="alertdialog"
                aria-modal="false"
              >
                <div
                  className={`w-1 shrink-0 ${
                    pendingConfirm.opts.tone === "rose"
                      ? "bg-rose-600"
                      : pendingConfirm.opts.tone === "amber"
                        ? "bg-amber-500"
                        : "bg-blue-600"
                  }`}
                />
                <div className="flex-1 p-3.5">
                  <p className="text-[13px] font-semibold text-slate-900">
                    {pendingConfirm.opts.title}
                  </p>
                  <p className="mt-1 text-[12px] leading-snug text-slate-600">
                    {pendingConfirm.opts.description}
                  </p>
                  <div className="mt-3 flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        pendingConfirm.resolve(false);
                        setPendingConfirm(null);
                      }}
                      className="rounded-md border border-slate-200 bg-white px-2.5 py-1 text-[12px] font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
                    >
                      {pendingConfirm.opts.cancelLabel ?? "Cancel"}
                    </button>
                    <button
                      type="button"
                      autoFocus
                      onClick={() => {
                        pendingConfirm.resolve(true);
                        setPendingConfirm(null);
                      }}
                      className={`rounded-md border px-2.5 py-1 text-[12px] font-medium text-white cursor-pointer ${
                        pendingConfirm.opts.tone === "rose"
                          ? "border-rose-600 bg-rose-600 hover:bg-rose-700"
                          : "border-blue-600 bg-blue-600 hover:bg-blue-700"
                      }`}
                    >
                      {pendingConfirm.opts.confirmLabel ?? "Confirm"}
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>,
          document.body
        )}
    </FeedbackContext.Provider>
  );
}
