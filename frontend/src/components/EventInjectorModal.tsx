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
  limits: { max_upload_mb: number; max_video_seconds: number };
}

const ZONE_OPTIONS = [
  { value: "main_gate", label: "Main gate" },
  { value: "garage", label: "Garage" },
  { value: "car_park", label: "Car park" },
  { value: "loading_bay", label: "Loading bay" },
  { value: "east_fence", label: "East fence" },
  { value: "perimeter_north", label: "North perimeter" },
];

const PRESETS = [
  { name: "Truck at garage, 12:00", desc: "Blue Ford F150 spotted at garage", clock: "12:00", zone: "garage", battery: "80" },
  { name: "Normal delivery, 14:00", desc: "White van entering the gate", clock: "14:00", zone: "main_gate", battery: "76" },
  { name: "Fire at garage, 15:10", desc: "Smoke and fire at garage", clock: "15:10", zone: "garage", battery: "70" },
  { name: "Fence climbing, 23:30", desc: "Three people climbing the fence", clock: "23:30", zone: "east_fence", battery: "64" },
  { name: "Loitering, 00:01", desc: "Person loitering near main gate", clock: "00:01", zone: "main_gate", battery: "58" },
  { name: "Low battery, 00:10", desc: "Empty perimeter", clock: "00:10", zone: "loading_bay", battery: "12" },
];

export function EventInjectorModal({
  open,
  mode,
  missionId,
  onClose,
  onInjected,
  onUploaded,
  limits,
}: EventInjectorModalProps) {
  const { alert } = useFeedback();
  const [tab, setTab] = useState<"inject" | "upload">(mode);
  const [desc, setDesc] = useState("Person loitering near main gate");
  const [clock, setClock] = useState("00:05");
  const [zone, setZone] = useState("main_gate");
  const [altitude, setAltitude] = useState("15");
  const [battery, setBattery] = useState("72");
  const [uploadTitle, setUploadTitle] = useState("My patrol video");
  const [file, setFile] = useState<File | null>(null);
  const [startClock, setStartClock] = useState("12:00");
  const [videoZone, setVideoZone] = useState("main_gate");
  const [telemetryJson, setTelemetryJson] = useState("");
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
        altitude_m: altitude.trim() ? Number(altitude) : 16,
        battery_pct: battery.trim() ? Number(battery) : 85,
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
    if (file.size > limits.max_upload_mb * 1024 * 1024) {
      alert.warning(`Choose a file up to ${limits.max_upload_mb} MB.`);
      return;
    }
    setSubmitting(true);
    try {
      const fd = new FormData();
      fd.append("video", file);
      fd.append("title", uploadTitle);
      fd.append("telemetry_json", telemetryJson.trim() || JSON.stringify([
        { timestamp_sec: 0, clock_time: startClock, zone: videoZone, drone_mode: "SIMULATED" },
      ]));
      const detail = await api.uploadMission(fd);
      onUploaded(detail);
      alert.success(
        `${detail.mission.expected_frames} frames will be analysed. Results appear as they are ready.`,
        "Analysis started"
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
              Simulate event
            </button>
            <button
              type="button"
              onClick={() => setTab("upload")}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] font-medium cursor-pointer ${
                tab === "upload" ? "bg-blue-50 text-blue-700" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              <Upload className="h-3.5 w-3.5" />
              Upload video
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
              {PRESETS.map((preset) => (
                <button
                  key={preset.name}
                  type="button"
                  onClick={() => {
                    setDesc(preset.desc);
                    setClock(preset.clock);
                    setZone(preset.zone);
                    setBattery(preset.battery);
                  }}
                  className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[12px] font-medium text-slate-700 hover:bg-slate-100 cursor-pointer"
                >
                  {preset.name}
                </button>
              ))}
            </div>

            <div>
              <label className="mb-1 block text-[12px] font-medium text-slate-700">
                What the camera sees
              </label>
              <input
                type="text"
                required
                value={desc}
                onChange={(e) => setDesc(e.target.value)}
                className={`${INPUT_CLS} h-9 px-3 text-[13px]`}
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-[12px] font-medium text-slate-700">
                  Clock time
                </label>
                <input
                  type="time"
                  required
                  value={clock}
                  onChange={(e) => setClock(e.target.value)}
                  className={`${INPUT_CLS} h-9 px-3 font-mono text-[12px]`}
                />
              </div>
              <div>
                <label className="mb-1 block text-[12px] font-medium text-slate-700">
                  Zone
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
                <label className="mb-1 block text-[12px] font-medium text-slate-700">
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
                <label className="mb-1 block text-[12px] font-medium text-slate-700">
                  Battery (%)
                </label>
                <input
                  type="number"
                  min={0}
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
                {submitting ? "Processing..." : "Analyse frame"}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={submitUpload} className="space-y-3 p-4">
            <div>
              <label className="mb-1 block text-[12px] font-medium text-slate-700">
                Title
              </label>
              <input
                type="text"
                required
                value={uploadTitle}
                onChange={(e) => setUploadTitle(e.target.value)}
                className={`${INPUT_CLS} h-9 px-3 text-[13px]`}
              />
            </div>
            <div>
              <label className="mb-1 block text-[12px] font-medium text-slate-700">
                Video file
              </label>
              <input
                type="file"
                accept="video/mp4,video/*"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="w-full rounded-md border border-slate-200 p-2 text-[12px] text-slate-700"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <span className="mb-1 block text-[12px] font-medium text-slate-700">Zone</span>
                <Select ariaLabel="Zone of the video" value={videoZone} onValueChange={setVideoZone} options={ZONE_OPTIONS} size="md" className="w-full" />
              </div>
              <label className="block text-[12px] font-medium text-slate-700">
                Start time
                <input type="time" required value={startClock} onChange={(e) => setStartClock(e.target.value)} className={`${INPUT_CLS} mt-1 h-9 px-3 text-[14px]`} />
              </label>
            </div>
            <p className="text-[12px] text-slate-600">Up to {limits.max_upload_mb} MB and {Math.round(limits.max_video_seconds / 60)} minutes. One frame per second is checked. If the AI cannot analyse a frame, it is shown as unavailable.</p>
            <p className="text-[12px] font-medium text-amber-800">Everyone who uses this demo can watch or delete your video. Do not upload private footage.</p>
            <label className="block text-[12px] font-medium text-slate-700">
              Drone telemetry (optional JSON, replaces the zone and time above)
              <textarea value={telemetryJson} onChange={(e) => setTelemetryJson(e.target.value)} rows={3}
                placeholder={'[{"timestamp_sec":0,"clock_time":"12:00:00","zone":"garage"}]'}
                className={`${INPUT_CLS} mt-1 w-full p-2 font-mono text-[12px]`} />
            </label>
            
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
                {submitting ? "Uploading..." : "Analyse video"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
