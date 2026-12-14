"use client";

import React, { useState } from "react";
import { Upload, X, Zap } from "lucide-react";
import { api } from "@/lib/api";
import type { InjectEventResponse, MissionDetail } from "@/types/mission";
import { useFeedback } from "./ui/FeedbackProvider";
import { INPUT_CLS } from "./ui/Primitives";
import { Select } from "./ui/Select";

interface EventInjectorModalProps {
  open: boolean;
  mode: "inject" | "upload";
  missionId: string | null;
  onClose: () => void;
  onInjected: (res: InjectEventResponse, createdMission?: MissionDetail) => void;
  onUploaded: (mission: MissionDetail) => void;
}

const ZONE_OPTIONS = [
  { value: "main_gate", label: "main_gate" },
  { value: "garage", label: "garage" },
  { value: "perimeter_north", label: "perimeter_north" },
  { value: "loading_bay", label: "loading_bay" },
  { value: "east_fence", label: "east_fence" },
];

export function EventInjectorModal({
  open,
  mode,
  missionId,
  onClose,
  onInjected,
  onUploaded,
}: EventInjectorModalProps) {
  const { alert } = useFeedback();
  const [tab, setTab] = useState<"inject" | "upload">(mode);
  const [desc, setDesc] = useState("Person loitering near main gate");
  const [clock, setClock] = useState("00:05");
  const [zone, setZone] = useState("main_gate");
  const [altitude, setAltitude] = useState("15");
  const [battery, setBattery] = useState("72");
  const [uploadTitle, setUploadTitle] = useState("Custom Drone Patrol MP4");
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);

  React.useEffect(() => {
    setTab(mode);
  }, [mode]);

  if (!open) return null;

  const submitInject = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      let targetId = missionId;
      let createdMission: MissionDetail | undefined;
      if (!targetId) {
        createdMission = await api.createSimulator();
        targetId = createdMission.mission.id;
      }
      const res = await api.injectEvent(targetId, {
        frame_description: desc,
        clock_time: clock,
        zone,
        altitude_m: Number(altitude) || 16,
        battery_pct: Number(battery) || 85,
        drone_mode: "SIMULATOR",
      });
      onInjected(res, createdMission);
      alert.success(
        res.alerts.length > 0
          ? `Injected frame & raised ${res.alerts.length} alert(s).`
          : "Frame analyzed and indexed.",
        "Event Processed"
      );
      onClose();
    } catch (err) {
      alert.error(err instanceof Error ? err.message : "Injection failed", "Simulator Error");
    } finally {
      setSubmitting(false);
    }
  };

  const submitUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      alert.warning("Please select an MP4 video file first.");
      return;
    }
    setSubmitting(true);
    try {
      const fd = new FormData();
      fd.append("video", file);
      fd.append("title", uploadTitle);
      const detail = await api.uploadMission(fd);
      onUploaded(detail);
      alert.success(
        `Processed ${detail.mission.total_frames} frames (${detail.mission.vlm_savings_pct}% VLM calls saved).`,
        "Video Indexed"
      );
      onClose();
    } catch (err) {
      alert.error(err instanceof Error ? err.message : "Upload failed", "Video Error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-950/35 p-4 backdrop-blur-xs">
      <div className="w-full max-w-lg overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setTab("inject")}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] font-medium cursor-pointer ${
                tab === "inject" ? "bg-blue-50 text-blue-700" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              <Zap className="h-3.5 w-3.5" />
              Inject Telemetry + Frame
            </button>
            <button
              type="button"
              onClick={() => setTab("upload")}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] font-medium cursor-pointer ${
                tab === "upload" ? "bg-blue-50 text-blue-700" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              <Upload className="h-3.5 w-3.5" />
              Upload Patrol MP4
            </button>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {tab === "inject" ? (
          <form onSubmit={submitInject} className="space-y-3 p-4">
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => {
                  setDesc("Blue Ford F150 spotted at garage");
                  setClock("12:00");
                  setZone("garage");
                  setAltitude("18");
                }}
                className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100 cursor-pointer"
              >
                Preset: Blue Ford F150 @ 12:00
              </button>
              <button
                type="button"
                onClick={() => {
                  setDesc("Person loitering near main gate");
                  setClock("00:01");
                  setZone("main_gate");
                  setAltitude("15");
                }}
                className="rounded-md border border-rose-200 bg-rose-50/70 px-2 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-100 cursor-pointer"
              >
                Preset: Midnight Loiter @ 00:01
              </button>
            </div>

            <div>
              <label className="mb-1 block text-[11.5px] font-medium text-slate-700">
                Simulated Frame Description
              </label>
              <input
                type="text"
                required
                value={desc}
                onChange={(e) => setDesc(e.target.value)}
                className={`${INPUT_CLS} h-9 px-3 text-[12.5px]`}
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-[11.5px] font-medium text-slate-700">
                  Clock Time (HH:MM)
                </label>
                <input
                  type="text"
                  required
                  value={clock}
                  onChange={(e) => setClock(e.target.value)}
                  className={`${INPUT_CLS} h-9 px-3 font-mono text-[12px]`}
                />
              </div>
              <div>
                <label className="mb-1 block text-[11.5px] font-medium text-slate-700">
                  Property Zone
                </label>
                <Select
                  value={zone}
                  onValueChange={setZone}
                  options={ZONE_OPTIONS}
                  size="md"
                  className="w-full"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-[11.5px] font-medium text-slate-700">
                  Altitude (m)
                </label>
                <input
                  type="number"
                  value={altitude}
                  onChange={(e) => setAltitude(e.target.value)}
                  className={`${INPUT_CLS} h-9 px-3 font-mono text-[12px]`}
                />
              </div>
              <div>
                <label className="mb-1 block text-[11.5px] font-medium text-slate-700">
                  Battery (%)
                </label>
                <input
                  type="number"
                  min={1}
                  max={100}
                  value={battery}
                  onChange={(e) => setBattery(e.target.value)}
                  className={`${INPUT_CLS} h-9 px-3 font-mono text-[12px]`}
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-md border border-slate-200 bg-white px-3 py-1.5 text-[12px] font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="bg-primary-btn rounded-md border px-3.5 py-1.5 text-[12px] font-medium disabled:opacity-50 cursor-pointer"
              >
                {submitting ? "Processing..." : "Run Agent on Frame"}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={submitUpload} className="space-y-3 p-4">
            <div>
              <label className="mb-1 block text-[11.5px] font-medium text-slate-700">
                Mission Title
              </label>
              <input
                type="text"
                required
                value={uploadTitle}
                onChange={(e) => setUploadTitle(e.target.value)}
                className={`${INPUT_CLS} h-9 px-3 text-[12.5px]`}
              />
            </div>
            <div>
              <label className="mb-1 block text-[11.5px] font-medium text-slate-700">
                MP4 Patrol Video
              </label>
              <input
                type="file"
                accept="video/mp4,video/*"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="w-full rounded-md border border-slate-200 p-2 text-[12px] text-slate-700"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-md border border-slate-200 bg-white px-3 py-1.5 text-[12px] font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="bg-primary-btn rounded-md border px-3.5 py-1.5 text-[12px] font-medium disabled:opacity-50 cursor-pointer"
              >
                {submitting ? "Analyzing Video..." : "Sample & Index Video"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
