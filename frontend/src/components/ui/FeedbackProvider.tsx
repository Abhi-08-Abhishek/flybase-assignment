"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, CheckCircle2, X, XCircle } from "lucide-react";

type ToastTone = "emerald" | "rose" | "amber";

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
  confirmLabel: string;
}

interface FeedbackContextValue {
  alert: {
    success: (message: string, title?: string) => void;
    error: (message: string, title?: string) => void;
    warning: (message: string, title?: string) => void;
  };
  confirm: (opts: ConfirmOptions) => Promise<boolean>;
}

const FeedbackContext = createContext<FeedbackContextValue | null>(null);

export function useFeedback(): FeedbackContextValue {
  const ctx = useContext(FeedbackContext);
  if (!ctx) throw new Error("useFeedback must be used within FeedbackProvider");
  return ctx;
}

const TONE_META: Record<ToastTone, { iconBg: string; icon: React.ComponentType<{ className?: string }> }> = {
  emerald: { iconBg: "bg-emerald-50 text-emerald-700", icon: CheckCircle2 },
  rose: { iconBg: "bg-rose-50 text-rose-700", icon: XCircle },
  amber: { iconBg: "bg-amber-50 text-amber-700", icon: AlertTriangle },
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
          <>
          <div className="pointer-events-none fixed bottom-4 left-4 z-[120] flex w-[380px] max-w-[calc(100vw-2rem)] flex-col gap-2.5">
            {toasts.map((toast) => {
              const meta = TONE_META[toast.tone];
              const Icon = meta.icon;
              return (
                <div
                  key={toast.id}
                  className="pointer-events-auto flex w-full animate-enter overflow-hidden rounded-xl border border-slate-200 bg-white shadow-[0_8px_24px_rgba(0,0,0,0.1)]"
                  role="status"
                >
                  <div className="flex flex-1 items-start gap-2.5 p-3">
                    <div className={`rounded-lg p-1.5 ${meta.iconBg}`}>
                      <Icon className="h-4 w-4" />
                    </div>
                    <div className="min-w-0 flex-1">
                      {toast.title && (
                        <p className="text-[14px] leading-5 font-semibold text-slate-900">{toast.title}</p>
                      )}
                      <p className="text-[13px] leading-5 text-slate-600">{toast.message}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => dismiss(toast.id)}
                      aria-label="Dismiss notification"
                      className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              );
            })}

          </div>
          {pendingConfirm && (
            <div className="fixed inset-0 z-[115] flex items-center justify-center bg-slate-950/40 p-4">
              <div role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" className="w-full max-w-sm animate-enter rounded-2xl bg-white p-5 shadow-[0_8px_24px_rgba(0,0,0,0.16)]">
                <p id="confirm-title" className="text-[16px] leading-6 font-semibold break-words">{pendingConfirm.opts.title}</p>
                <p className="mt-1 text-[14px] leading-5 text-slate-600 break-words">{pendingConfirm.opts.description}</p>
                <div className="mt-5 flex justify-end gap-2">
                  <button type="button" className="btn btn-plain" onClick={() => { pendingConfirm.resolve(false); setPendingConfirm(null); }}>Cancel</button>
                  <button type="button" autoFocus className="btn bg-rose-600 text-white hover:bg-rose-700" onClick={() => { pendingConfirm.resolve(true); setPendingConfirm(null); }}>{pendingConfirm.opts.confirmLabel}</button>
                </div>
              </div>
            </div>
          )}
          </>,
          document.body
        )}
    </FeedbackContext.Provider>
  );
}
