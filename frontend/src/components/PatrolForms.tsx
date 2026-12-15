"use client";

import React, { useEffect, useState } from "react";
import { ChevronRight, LoaderCircle, Upload, X } from "lucide-react";
import carPark from "@/assets/car-park.jpg";
import { api } from "@/lib/api";
import type { InjectEventResponse, MissionDetail } from "@/types/mission";
import { useFeedback } from "./ui/FeedbackProvider";
import { INPUT_CLS } from "./ui/Primitives";
import { Select } from "./ui/Select";

const ZONE_OPTIONS = [
  { value: "main_gate", label: "Main gate" },
  { value: "garage", label: "Garage" },
  { value: "car_park", label: "Car park" },
  { value: "loading_bay", label: "Loading bay" },
  { value: "east_fence", label: "East fence" },
  { value: "perimeter_north", label: "North perimeter" },
];
const LABEL = "block text-[13px] leading-5 font-medium text-slate-700";
const FIELD = `${INPUT_CLS} mt-1 h-10 px-3 text-[14px] font-normal`;

interface Place {
  zone: string;
  clock: string;
  battery: string;
  altitude: string;
}
const EMPTY_PLACE: Place = { zone: "", clock: "", battery: "", altitude: "" };
/** The default video is on the server. It is analysed like any other video when the user starts it. */
const DEFAULT_TITLE = "Car park patrol";
const DEFAULT_PLACE: Place = { ...EMPTY_PLACE, zone: "car_park", clock: "17:40" };

/** Only the values the user filled in; the rest stays unknown. */
const knownTelemetry = ({ battery, altitude }: Place) => ({
  ...(battery.trim() ? { battery_pct: Number(battery) } : {}),
  ...(altitude.trim() ? { altitude_m: Number(altitude) } : {}),
});

function PlaceFields({ place, onChange, clockLabel, required }: { place: Place; onChange: (next: Place) => void; clockLabel: string; required: boolean }) {
  return (
    <div className="grid grid-cols-2 gap-x-3 gap-y-4">
      <div>
        <span className={`${LABEL} mb-1`}>Zone</span>
        <Select ariaLabel="Zone" placeholder="Choose a zone" value={place.zone} onValueChange={(zone) => onChange({ ...place, zone })} options={ZONE_OPTIONS} size="md" className="w-full" />
      </div>
      <label className={LABEL}>
        {clockLabel}
        <input type="time" required={required} value={place.clock} onChange={(e) => onChange({ ...place, clock: e.target.value })} className={FIELD} />
      </label>
      <label className={LABEL}>
        Battery % (optional)
        <input type="number" min={0} max={100} step={1} value={place.battery} onChange={(e) => onChange({ ...place, battery: e.target.value })} className={FIELD} />
      </label>
      <label className={LABEL}>
        Altitude m (optional)
        <input type="number" min={0} max={10000} step="any" value={place.altitude} onChange={(e) => onChange({ ...place, altitude: e.target.value })} className={FIELD} />
      </label>
    </div>
  );
}

interface UploadFormProps {
  limits: { max_upload_mb: number; max_video_seconds: number };
  onUploaded: (mission: MissionDetail) => void;
}

export function UploadForm({ limits, onUploaded }: UploadFormProps) {
  const { alert } = useFeedback();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState(DEFAULT_TITLE);
  const [place, setPlace] = useState(DEFAULT_PLACE);
  const [telemetryJson, setTelemetryJson] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [preview, setPreview] = useState("");
  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  const hasJson = telemetryJson.trim() !== "";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (file && file.size > limits.max_upload_mb * 1024 * 1024) {
      alert.warning(`Choose a file up to ${limits.max_upload_mb} MB.`);
      return;
    }
    if (!hasJson && !place.zone) {
      alert.warning("Choose the zone the video shows.");
      return;
    }
    setSubmitting(true);
    try {
      const form = new FormData();
      if (file) form.append("video", file);
      else form.append("use_default_video", "true");
      form.append("title", title);
      form.append("telemetry_json", hasJson ? telemetryJson : JSON.stringify([
        { timestamp_sec: 0, clock_time: place.clock, zone: place.zone, ...knownTelemetry(place) },
      ]));
      const detail = await api.uploadMission(form);
      onUploaded(detail);
    } catch (err) {
      alert.error(err instanceof Error ? err.message : "Upload failed", "Video not uploaded");
      setSubmitting(false);
    }
  };

  return (
    <form onSubmit={submit} className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_400px]">
      <div className="overflow-hidden rounded-[20px] bg-slate-950 text-white shadow-[0_8px_24px_rgba(0,0,0,0.12)]">
        <div className="aspect-video w-full lg:max-h-[max(220px,calc(100vh-290px))]">
          {file
            ? preview && <video key={preview} src={preview} controls muted className="h-full w-full object-contain" />
            : <img src={carPark.src} width={960} height={540} alt="A white car driving through a car park, seen from above" className="h-full w-full object-cover" />}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
          <div className="min-w-0 flex-1">
            <p className="truncate text-[15px] leading-5 font-semibold">{file ? file.name : "Default video: car park"}</p>
            <p className="mt-0.5 text-[13px] leading-5 text-[#a9a9b4]">{file ? `${(file.size / 1024 / 1024).toFixed(1)} MB` : "54 seconds, by Intel, CC BY 4.0"}</p>
          </div>
          <label className="btn bg-white text-slate-900 hover:bg-slate-200 focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-[#7ea6ff] cursor-pointer">
            <Upload className="h-4 w-4" />
            {file ? "Choose another video" : "Use your own video"}
            <input
              type="file" accept="video/mp4,video/*" className="sr-only"
              onChange={(e) => {
                const chosen = e.target.files?.[0];
                if (!chosen) return; // The file window was closed without a choice.
                setFile(chosen);
                setTitle(chosen.name.replace(/\.[^.]+$/, "").slice(0, 200));
                setPlace(EMPTY_PLACE);
              }}
            />
          </label>
        </div>
      </div>

      <div className="card space-y-4 p-5">
        <label className={LABEL}>
          Patrol name
          <input type="text" required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} className={FIELD} />
        </label>
        <PlaceFields place={place} onChange={setPlace} clockLabel="Start time" required={!hasJson} />
        <details className="group">
          <summary className="inline-flex list-none items-center gap-1 rounded text-[13px] font-medium text-slate-700">
            <ChevronRight className="h-4 w-4 transition-transform group-open:rotate-90" />
            Add drone telemetry as JSON (optional)
          </summary>
          <textarea
            aria-label="Drone telemetry JSON" value={telemetryJson} onChange={(e) => setTelemetryJson(e.target.value)} rows={3}
            placeholder={'[{"timestamp_sec":0,"clock_time":"12:00:00","zone":"garage"}]'}
            className={`${INPUT_CLS} mt-2 p-3 font-mono text-[12px]`}
          />
          <p className="mt-1 text-[13px] leading-5 text-slate-600">It is used in place of the zone, time, battery and altitude above.</p>
        </details>
        <button type="submit" disabled={submitting} className="btn btn-primary !h-11 w-full !text-[15px]">
          {submitting && <LoaderCircle className="h-4 w-4 animate-spin" />}
          {submitting ? (file ? "Uploading the video" : "Starting") : "Analyse video"}
        </button>
        <p className="text-[13px] leading-5 text-slate-600">
          Up to {limits.max_upload_mb} MB and {Math.round(limits.max_video_seconds / 60)} minutes. Everyone who opens this site can watch or delete your video, so do not upload private footage.
        </p>
      </div>
    </form>
  );
}

interface EventModalProps {
  /** The open patrol gets the event; without one, a new patrol is made. */
  patrol: { id: string; title: string } | null;
  onClose: () => void;
  onInjected: (res: InjectEventResponse, createdMission?: MissionDetail) => void;
}

export function EventModal({ patrol, onClose, onInjected }: EventModalProps) {
  const { alert } = useFeedback();
  const [description, setDescription] = useState("");
  const [place, setPlace] = useState(EMPTY_PLACE);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!place.zone) {
      alert.warning("Choose the zone where this happens.");
      return;
    }
    setSubmitting(true);
    let created: MissionDetail | undefined;
    try {
      if (!patrol) created = await api.createSimulator();
      const res = await api.injectEvent(patrol?.id ?? created!.mission.id, {
        frame_description: description, clock_time: place.clock, zone: place.zone, ...knownTelemetry(place),
      });
      alert.success(res.alerts.length ? `Event added. New alerts: ${res.alerts.length}.` : "Event added. No alert was needed.", "Event saved");
      onInjected(res, created);
      onClose();
    } catch (err) {
      if (created) void api.deleteMission(created.mission.id).catch(() => undefined); // Leave no empty patrol behind.
      alert.error(err instanceof Error ? err.message : "The event was not saved", "Event not saved");
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-950/40 p-4">
      <div role="dialog" aria-modal="true" aria-labelledby="event-title" className="max-h-full w-full max-w-lg animate-enter overflow-y-auto rounded-[20px] bg-white shadow-[0_8px_24px_rgba(0,0,0,0.16)]">
        <div className="flex items-center justify-between px-5 pt-4">
          <h2 id="event-title" className="text-[18px] leading-6 font-semibold">Simulate event</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900"><X className="h-4 w-4" /></button>
        </div>
        <form onSubmit={submit} className="space-y-4 p-5 pt-1">
          <p className="text-[14px] leading-5 text-slate-600">
            Type what the camera sees, to test the alerts without a video. {patrol ? `The event is added to "${patrol.title}".` : "A new patrol is made for it."}
          </p>
          <label className={LABEL}>
            What the camera sees
            <input type="text" required autoFocus maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="For example: blue truck entering the gate" className={FIELD} />
          </label>
          <PlaceFields place={place} onChange={setPlace} clockLabel="Time" required />
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={onClose} className="btn btn-plain">Cancel</button>
            <button type="submit" disabled={submitting} className="btn btn-primary">{submitting ? "Saving" : "Add event"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
