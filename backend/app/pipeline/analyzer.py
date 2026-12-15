from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from .. import llm
from ..schemas import DetectedObject, FrameAnalysis, FramePacket, Hazard, PersonBehavior
from ..vocab import COLORS, OBJECT_WORDS, PERSON_WORDS, VEHICLE_WORDS, canonical_identity, content_terms, find_hazards, words


class _FrameReply(BaseModel):
    frame_number: int
    caption: str = Field(description="One specific sentence: who or what, where in the scene, doing what")
    objects: list[DetectedObject] = Field(default_factory=list)
    activity: str = Field(description="Short snake_case activity, e.g. vehicle_entering, people_walking, clear_patrol")
    person_behavior: PersonBehavior = "none"
    hazards: list[Hazard] = Field(default_factory=list)


class _BurstReply(BaseModel):
    frames: list[_FrameReply]


class _RawBurst(BaseModel):
    """Frames are validated one by one, so one bad entry does not lose the others."""
    frames: list[dict]


_BURST_PROMPT = """You are a drone security analyst. These images are consecutive frames of one patrol video, in time order.

Objects already known in this mission:
{memory}

Return one entry per frame, using its frame number.
- objects: every visible vehicle (bicycles too), person, animal and unattended package. Label vehicles by colour, make if readable, and type, e.g. "Blue Ford F150" or "White Van". Never put "parked" or "moving" in a label. Group people who look alike with count.
- track_ref: if an object is the same one as in the known list, copy its reference (e.g. V1). A vehicle with a different colour or type is a new object: use null. Never invent references.
- person_behavior: compare the frames before deciding. "moving" if people walk through, "stationary" if someone stays in place, "loitering" only if someone lingers or paces in one area without purpose across several frames, "none" if nobody is visible.
- hazards: only what is clearly visible. "intrusion" means climbing or forcing a fence, gate or door. Walking on a road or path is not intrusion.
- Count people separately in every frame, including small or partly hidden ones; do not copy the count from the previous frame.
- caption: be specific. Name clothing colours, positions and directions ("a man in a black coat crosses left towards the white van"), and say what changed since the previous frame. Avoid vague lines such as "people continue walking".
If you are unsure about an object, leave it out."""


def unavailable_analysis(packet: FramePacket, reason: str = "") -> FrameAnalysis:
    return FrameAnalysis(
        caption=f"Visual analysis unavailable{f' ({reason})' if reason else ''}; objects and activity are unknown.",
        activity="unknown",
        log_line=f"Visual analysis unavailable at {packet.telemetry.zone.replace('_', ' ')}, {packet.telemetry.clock_time}; verify the image manually.",
        analyzer_mode="unavailable",
    )


_NUMBERS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
_CLOTHING = {"shirt", "jacket", "coat", "hat", "hoodie", "cap", "vest", "trouser", "clothing", "uniform", "dress"}
_OTHER_OBJECTS = {"deer": "animal", "dog": "animal", "cat": "animal", "animal": "animal", "package": "package", "parcel": "package"}
_CATEGORY_ORDER = {"vehicle": 0, "person": 1, "animal": 2, "package": 3}


def _find_objects(text: str) -> list[DetectedObject]:
    """Read object nouns left to right; a colour or number belongs to the next noun within three words."""
    tokens = words(re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", text))
    found: dict[tuple[str, str], DetectedObject] = {}
    color: tuple[int, str] | None = None
    number: tuple[int, int] | None = None
    start = 0
    while start < len(tokens):
        token = tokens[start]
        end = start + 1
        if token in COLORS:
            color = (start, token.title())
        elif token in _NUMBERS or (token.isdigit() and 1 <= int(token) <= 50):
            number = (start, _NUMBERS.get(token) or int(token))
        elif token in _CLOTHING:
            color = None
        elif token in VEHICLE_WORDS or token == "vehicle" or token in PERSON_WORDS or token in _OTHER_OBJECTS:
            shade = None
            if token in VEHICLE_WORDS or token == "vehicle":
                while end < len(tokens) and tokens[end] in VEHICLE_WORDS:
                    end += 1
                run = tokens[start:end]
                category = "vehicle"
                base = "Ford F150" if "f150" in run else "SUV" if run[-1] == "suv" else run[-1].title()
                shade = color[1] if color and start - color[0] <= 3 else None
            else:
                category = "person" if token in PERSON_WORDS else _OTHER_OBJECTS[token]
                base = "Person" if category == "person" else token.title()
            label = f"{shade} {base}" if shade else base
            count = number[1] if number and start - number[0] <= 3 else 1
            repeated = start and tokens[start - 1] == "the" and not shade and any(o.category == category for o in found.values())
            if not repeated:
                if known := found.get((category, label)):
                    known.count += count
                else:
                    found[category, label] = DetectedObject(category=category, color=shade, label=label, count=count, confidence=0.93)
            color = number = None
        start = end
    return sorted(found.values(), key=lambda o: _CATEGORY_ORDER[o.category])


_HAZARD_NAMES = {"fire": "fire", "smoke": "smoke", "weapon": "weapon", "intrusion": "perimeter breach", "person_down": "person down", "explosion": "explosion", "gas_leak": "gas leak"}


def _describe(objects: list[DetectedObject]) -> str:
    names = [o.label if o.count == 1 else f"{o.count} {o.label}s" for o in objects if o.category != "person"]
    people = [o for o in objects if o.category == "person"]
    if people:
        total = sum(o.count for o in people)
        names.append(people[0].label if total == 1 else f"{total} people")
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def format_log_line(packet: FramePacket, objects: list[DetectedObject], behavior: PersonBehavior, hazards: list[Hazard]) -> str:
    """One fixed log format for text frames and real images."""
    where = f"at {packet.telemetry.zone.replace('_', ' ')}, {packet.telemetry.clock_time}."
    people = [o for o in objects if o.category == "person"]
    others = [o for o in objects if o.category != "person"]
    if hazards:
        found = " and ".join(_HAZARD_NAMES[h] for h in hazards)
        return f"{found[0].upper()}{found[1:]} detected {where}" + (f" Also visible: {_describe(objects)}." if objects else "")
    if behavior == "loitering" and people:
        return f"{_describe(people)} loitering {where}" + (f" Also visible: {_describe(others)}." if others else "")
    return f"{_describe(objects)} spotted {where}" if objects else f"Perimeter clear {where}"


_SEEN = r"\b(?:visible|present|seen|detected|in sight)\b"
_LISTED = VEHICLE_WORDS.keys() | PERSON_WORDS | OBJECT_WORDS | {"visible", "present", "seen", "detected", "and", "other"}
_CLEAR = r"\b(?:clear|empty|quiet|calm|normal|nothing|nobody|deserted|vacant|unchanged)\b"
_PLACE_WORDS = set("gate main garage fence perimeter area zone yard park parking lot loading bay dock property road entrance building north south east west night day evening morning activity".split())


def _positive_parts(text: str) -> list[str]:
    """Drop what the text says is absent: 'No people, vehicles or animals visible, fire at garage' keeps only the fire."""
    parts: list[str] = []
    for sentence in re.split(r"[.;!?]|\bbut\b|\bhowever\b", text.lower()):
        sentence = re.sub(r"^\s*frame\s+\d+\s*:\s*", "", sentence)
        in_negative_list = False
        for part in (p.strip() for p in sentence.split(",")):
            starts_negative = re.match(r"(?:no|without|neither|nothing|nobody)\b", part)
            continues = in_negative_list and (re.search(r"\bn?or\b", part) or set(words(part)) <= _LISTED)
            if starts_negative or continues:
                in_negative_list = not re.search(_SEEN, part)
                continue
            in_negative_list = False
            if re.search(r"\bnot\s+(?:visible|present|seen|detected)\b", part):
                continue
            # "man without helmet climbing": only the helmet is missing.
            part = re.sub(r"\b(?:without|with no)\s+\w+.*?(?=\b(?!burning)\w+ing\b|\b(?:at|in|on|near|by)\b|$)", "", part)
            parts.append(re.sub(r"\b(?:no|neither)\b.*$", "", part))
    return parts


def parse_text_heuristically(packet: FramePacket) -> FrameAnalysis:
    """Read an event that a user typed, with fixed word lists."""
    text = (packet.raw_text or "").strip()
    if not text:
        return unavailable_analysis(packet)
    positive_clauses = _positive_parts(text)
    lower = " ".join(positive_clauses)
    objects = _find_objects(" . ".join(positive_clauses))

    if ("loiter" in lower or "linger" in lower or "pacing" in lower) and not re.search(r"\b(?:not|never)\s+(?:loiter\w*|linger\w*|pacing)\b", lower):
        activity = "loitering"
    elif any(w in lower for w in ("leaving", "exiting", "departing")):
        activity = "leaving"
    elif "enter" in lower or "arriving" in lower or "pulling in" in lower:
        activity = "entering"
    elif objects:
        activity = "detected"
    else:
        activity = "clear_patrol"

    behavior: PersonBehavior = "none"
    if any(o.category == "person" for o in objects):
        moving = re.search(r"\b(?:walk|run|jog|cross|pass|enter|leav|exit|arriv|approach|cycl|mov)\w*", lower)
        behavior = "loitering" if activity == "loitering" else "moving" if moving else "stationary"

    hazards = find_hazards(lower, any(o.category == "person" for o in objects))
    if hazards:
        activity = "emergency"

    log_line = format_log_line(packet, objects, behavior, hazards)
    if not objects and not hazards and not re.search(_CLEAR, lower) and set(content_terms(lower)) - _PLACE_WORDS:
        # Never call a scene clear because the words are unknown.
        activity = "unknown"
        where = f"{packet.telemetry.zone.replace('_', ' ')}, {packet.telemetry.clock_time}"
        log_line = f'Unrecognised observation at {where}: "{text[:120]}".'
    return FrameAnalysis(
        caption=text,
        objects=objects,
        activity=activity,
        person_behavior=behavior,
        hazards=hazards,
        log_line=log_line,
        analyzer_mode="simulator",
    )


def _ask(contents: list[object], on_busy: Callable[[], bool] | None) -> types.GenerateContentResponse:
    """Call the model. While it is busy, `on_busy` waits and says whether to try again."""
    while True:
        try:
            return llm.generate(contents, types.GenerateContentConfig(
                temperature=0.1, response_mime_type="application/json",
                response_json_schema=_BurstReply.model_json_schema(), max_output_tokens=8192,
            ))
        except Exception as exc:
            if not (on_busy and llm.is_busy(exc) and on_busy()):
                raise


def analyze_burst(packets: list[FramePacket], memory: str, on_busy: Callable[[], bool] | None = None) -> dict[int, FrameAnalysis]:
    """Analyse consecutive keyframes in one model call, with the mission's known objects as context."""
    contents: list[object] = [_BURST_PROMPT.format(memory=memory)]
    readable = [p for p in packets if p.image_path and Path(p.image_path).exists()]
    for p in readable:
        t = p.telemetry
        altitude = "" if t.altitude_m is None else f", altitude {t.altitude_m:.0f} m"
        contents.append(f"Frame {p.frame_index}: time {t.clock_time}, zone {t.zone.replace('_', ' ')}{altitude}")
        contents.append(types.Part.from_bytes(data=Path(p.image_path).read_bytes(), mime_type="image/jpeg"))
    result: dict[int, FrameAnalysis] = {}
    reason = "image missing"
    if readable:
        reason = "no answer for this frame"
        try:
            response = _ask(contents, on_busy)
            by_number = {p.frame_index: p for p in readable}
            for raw in _RawBurst.model_validate_json(response.text or "").frames:
                try:
                    item = _FrameReply.model_validate(raw)
                except ValidationError as exc:
                    llm.describe_error(exc)
                    continue
                packet = by_number.pop(item.frame_number, None)
                if packet is None:
                    continue
                for obj in item.objects:
                    if obj.category == "vehicle":
                        obj.label = canonical_identity(obj)[1]
                result[packet.frame_index] = FrameAnalysis(
                    caption=item.caption, objects=item.objects, activity=item.activity,
                    person_behavior=item.person_behavior, hazards=item.hazards, analyzer_mode="vlm",
                    # "Loitering" needs measured time, so the rule decides it, not the AI's wording.
                    log_line=format_log_line(packet, item.objects, "stationary", item.hazards),
                )
        except Exception as exc:
            reason = llm.describe_error(exc)
    return {p.frame_index: result.get(p.frame_index) or unavailable_analysis(p, reason) for p in packets}
