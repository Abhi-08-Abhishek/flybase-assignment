from __future__ import annotations

import json
import re
from pathlib import Path
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from ..config import settings
from ..schemas import DetectedObject, FrameAnalysis, FramePacket


class _VLMFrameSchema(BaseModel):
    caption: str = Field(..., description="Concise 1-sentence scene description.")
    objects: list[DetectedObject] = Field(default_factory=list)
    activity: str = Field(..., description="Short snake_case or phrase activity e.g. vehicle_entering, loitering, clear_patrol")
    log_line: str = Field(..., description="Concise log entry e.g. 'Blue Ford F150 spotted at garage, 12:00.'")


_COLOR_WORDS = ("blue", "white", "black", "red", "silver", "gray", "grey", "green", "dark")
_VEHICLE_WORDS = ("ford f150", "f150", "truck", "pickup", "sedan", "suv", "van", "car", "vehicle")
_PERSON_WORDS = ("person", "man", "woman", "intruder", "pedestrian", "guard", "individual", "someone")


def _extract_client() -> genai.Client | None:
    if not settings.gemini_api_key.strip():
        return None
    return genai.Client(api_key=settings.gemini_api_key.strip())


def parse_text_heuristically(packet: FramePacket) -> FrameAnalysis:
    """Deterministic fallback parser for simulated text frames or offline resilience."""
    text = (packet.raw_text or "").strip()
    lower = text.lower()
    zone_human = packet.telemetry.zone.replace("_", " ")
    objects: list[DetectedObject] = []

    color = next((c.title() for c in _COLOR_WORDS if re.search(rf"\b{c}\b", lower)), None)

    for vw in _VEHICLE_WORDS:
        if vw in lower:
            if "f150" in lower:
                base = "Ford F150"
            elif vw in ("car", "vehicle"):
                base = "Vehicle"
            else:
                base = vw.title()
            label = f"{color} {base}".strip() if color else base
            objects.append(
                DetectedObject(category="vehicle", color=color, label=label, count=1, confidence=0.94)
            )
            break

    if any(re.search(rf"\b{pw}\b", lower) for pw in _PERSON_WORDS):
        objects.append(
            DetectedObject(category="person", color=color, label="Person", count=1, confidence=0.93)
        )

    if "loiter" in lower or "linger" in lower or "pacing" in lower:
        activity = "loitering"
    elif "enter" in lower or "arriving" in lower or "pulling in" in lower:
        activity = "entering"
    elif objects:
        activity = "detected"
    else:
        activity = "clear_patrol"

    if objects:
        lead = objects[0].label
        verb = "loitering" if activity == "loitering" else "spotted"
        log_line = f"{lead} {verb} at {zone_human}, {packet.telemetry.clock_time}."
    else:
        log_line = f"Perimeter clear at {zone_human}, {packet.telemetry.clock_time}."

    caption = text if text else log_line
    return FrameAnalysis(
        caption=caption,
        objects=objects,
        activity=activity,
        log_line=log_line,
        analyzer_mode="simulator" if packet.raw_text else "heuristic",
    )


def analyze_frame_packet(
    packet: FramePacket,
    client: genai.Client | None = None,
    use_vlm: bool = True,
) -> FrameAnalysis:
    """Analyze a video keyframe or text frame using Gemini Flash when available, with safe fallback."""
    if not use_vlm:
        return parse_text_heuristically(packet)

    active_client = client or _extract_client()
    if active_client is None:
        return parse_text_heuristically(packet)

    zone_human = packet.telemetry.zone.replace("_", " ")
    prompt = (
        f"You are an aerial drone security vision analyst.\n"
        f"Telemetry: time={packet.telemetry.clock_time}, zone={zone_human}, "
        f"altitude={packet.telemetry.altitude_m:.1f}m, mode={packet.telemetry.drone_mode}.\n"
        "Identify all vehicles, people, animals, or unattended packages visible in the frame, "
        "describe the scene objectively in 1 sentence, and produce a concise log_line formatted like "
        "'<Object> <action> at <zone>, <time>.'."
    )

    contents: list[object] = [prompt]
    if packet.image_path and Path(packet.image_path).exists():
        img_bytes = Path(packet.image_path).read_bytes()
        contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))
    elif packet.raw_text:
        contents.append(f"Simulated frame observation: {packet.raw_text}")
    else:
        return parse_text_heuristically(packet)

    try:
        response = active_client.models.generate_content(
            model=settings.gemini_vlm_model,
            contents=contents,
            config=types.GenerateContentConfig(
                temperature=0.1,
                response_mime_type="application/json",
                response_json_schema=_VLMFrameSchema.model_json_schema(),
            ),
        )
        parsed = _VLMFrameSchema.model_validate(json.loads(response.text))
        return FrameAnalysis(
            caption=parsed.caption,
            objects=parsed.objects,
            activity=parsed.activity,
            log_line=parsed.log_line,
            analyzer_mode="vlm",
        )
    except Exception:
        return parse_text_heuristically(packet)
