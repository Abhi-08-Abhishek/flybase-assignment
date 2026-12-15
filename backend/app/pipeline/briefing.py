"""End-of-mission briefing: one sentence and one recommended action per alert, in a single AI call."""
from __future__ import annotations

from dataclasses import dataclass, field

from google.genai import types
from pydantic import BaseModel, Field

from .. import llm
from ..schemas import AlertIncident, EntityTrack, IndexedFrame


@dataclass
class Briefing:
    summary: str
    recommendations: dict[int, str] = field(default_factory=dict)  # position in the alert list -> action


class _Action(BaseModel):
    alert_number: int
    action: str = Field(description="One concrete instruction for the guard or drone operator, at most 30 words")


class _BriefingReply(BaseModel):
    summary: str = Field(description="Exactly one sentence, at most 45 words")
    recommendations: list[_Action] = Field(default_factory=list)


def _join(parts: list[str]) -> str:
    return " and ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 else "".join(parts)


def factual_summary(title: str, frames: list[IndexedFrame], entities: list[EntityTrack], alerts: list[AlertIncident]) -> str:
    """One sentence built only from stored facts; used without AI and as the AI's ground truth."""
    if not frames:
        return f"{title}: no frames recorded yet."
    seen = []
    for e in sorted(entities, key=lambda e: e.category == "person"):
        if e.category == "person":
            seen.append(f"up to {e.max_count} {'person' if e.max_count == 1 else 'people'} at a time")
        else:
            name = f"{e.max_count} {e.display_label}s" if e.max_count > 1 else e.display_label
            seen.append(f"{name} ({e.seen_count} visits)" if e.seen_count > 1 else name)
    if len(seen) > 5:
        seen = [*seen[:4], f"{len(seen) - 4} more object groups"]
    zones = _join(sorted({f.zone.replace("_", " ") for f in frames}))
    critical = sum(a.severity == "CRITICAL" for a in alerts)
    raised = f"raising {len(alerts)} alert{'s' if len(alerts) != 1 else ''} ({critical} critical)" if alerts else "with no alerts"
    unknown = sum(f.analyzer_mode == "unavailable" for f in frames)
    gap = f"; visual analysis was unavailable on {unknown} of them" if unknown else ""
    return f"Over {len(frames)} frame{'s' if len(frames) != 1 else ''} at {zones}{gap}, the drone saw {_join(seen) or 'no confirmed objects'}, {raised}."


def build_briefing(title: str, frames: list[IndexedFrame], entities: list[EntityTrack], alerts: list[AlertIncident]) -> Briefing:
    """AI may word the summary and actions. It cannot change severities or remove alerts."""
    facts = factual_summary(title, frames, entities, alerts)
    if not frames or llm.get_client() is None:
        return Briefing(facts)
    # Merge repeated scenes so late events are never cut off.
    events: dict[str, list] = {}
    for f in (f for f in frames if f.analyzer_mode != "cached"):
        key = f"{f.zone}: {f.activity}: {', '.join(sorted({o.label for o in f.objects}))}"
        event = events.setdefault(key, [f.clock_time, f.clock_time, 0, f.caption])
        event[1], event[2] = f.clock_time, event[2] + 1
    timeline = "\n".join(f"- {first} to {last} ({count} looks) {key}. {caption}" for key, (first, last, count, caption) in events.items())
    numbered = "\n".join(f"{n}. [{a.severity}] {a.title} Standard action: {a.recommendation}" for n, a in enumerate(alerts, 1)) or "None"
    try:
        response = llm.generate(
            "You brief a property owner after a drone patrol. Use only the facts below.\n"
            "summary: one natural sentence saying what people and vehicles did, where, and then any alert. Name every vehicle in the facts. Say what happened, not that the drone recorded it.\n"
            + ("Also say that some frames are without visual analysis.\n" if any(f.analyzer_mode == "unavailable" for f in frames) else "") +
            "recommendations: for each numbered alert, adapt the standard action to what was actually seen (who, where, when).\n\n"
            f"Mission: {title}\nFacts: {facts}\nTimeline:\n{timeline}\nAlerts:\n{numbered}",
            types.GenerateContentConfig(
                temperature=0.2, max_output_tokens=4096, response_mime_type="application/json",
                response_json_schema=_BriefingReply.model_json_schema(),
            ),
        )
        reply = _BriefingReply.model_validate_json(response.text or "")
    except Exception as exc:
        llm.describe_error(exc)
        return Briefing(facts)
    summary = " ".join(reply.summary.split())
    if len(summary) < 15:
        return Briefing(facts)
    actions = {r.alert_number - 1: " ".join(r.action.split())[:300] for r in reply.recommendations if 1 <= r.alert_number <= len(alerts)}
    return Briefing(summary, {index: text for index, text in actions.items() if len(text) >= 10})
