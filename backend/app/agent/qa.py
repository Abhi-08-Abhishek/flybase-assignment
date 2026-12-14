from __future__ import annotations

import re
from google import genai
from google.genai import types

from ..config import settings
from ..index.store import SecurityIndexStore
from ..schemas import FrameCitation, QAResponse, ToolTraceItem


def _parse_clock_to_sec(clock_str: str) -> int | None:
    m = re.match(r"(\d{1,2}):(\d{2})", clock_str.strip())
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def answer_mission_question(
    store: SecurityIndexStore,
    mission_id: str,
    question: str,
    use_llm: bool = True,
) -> QAResponse:
    """Grounded tool-calling Q&A agent over indexed frames, alerts, and cross-frame entity tracks."""
    detail = store.get_mission_detail(mission_id)
    if detail is None:
        return QAResponse(
            question=question,
            answer=f"Mission '{mission_id}' was not found.",
            mode="grounded_fallback",
        )

    citations_map: dict[int, FrameCitation] = {}
    tool_trace: list[ToolTraceItem] = []

    def _add_citation(frame_id: int, clock_time: str, zone: str, log_line: str) -> None:
        if frame_id not in citations_map:
            citations_map[frame_id] = FrameCitation(
                frame_id=frame_id,
                clock_time=clock_time,
                zone=zone,
                log_line=log_line,
            )

    def query_frames_by_object(object_query: str) -> str:
        """Search indexed video frames by object, vehicle, person, or activity keyword.

        Args:
            object_query: Object or scene keyword such as 'truck', 'Ford F150', 'person', or 'gate'.
        """
        hits = store.search_frames(
            mission_id=mission_id, query=object_query, mode="hybrid", limit=8
        )
        for h in hits:
            _add_citation(h.id, h.clock_time, h.zone, h.log_line)
        summary = (
            "; ".join(f"[Frame #{h.id} @ {h.clock_time} {h.zone}] {h.log_line}" for h in hits)
            or "No matching frames found."
        )
        tool_trace.append(
            ToolTraceItem(
                tool_name="query_frames_by_object",
                arguments={"object_query": object_query},
                result_summary=f"{len(hits)} frame(s) matched",
            )
        )
        return summary

    def query_frames_by_time(start_sec: int, end_sec: int) -> str:
        """Fetch indexed video frames within a mission timestamp window in seconds.

        Args:
            start_sec: Inclusive start second in mission timeline.
            end_sec: Inclusive end second in mission timeline.
        """
        hits = store.search_frames(
            mission_id=mission_id, start_sec=start_sec, end_sec=end_sec, limit=12
        )
        for h in hits:
            _add_citation(h.id, h.clock_time, h.zone, h.log_line)
        summary = (
            "; ".join(f"[Frame #{h.id} @ {h.clock_time} {h.zone}] {h.log_line}" for h in hits)
            or "No frames in that time window."
        )
        tool_trace.append(
            ToolTraceItem(
                tool_name="query_frames_by_time",
                arguments={"start_sec": start_sec, "end_sec": end_sec},
                result_summary=f"{len(hits)} frame(s) in window",
            )
        )
        return summary

    def get_mission_alerts(severity: str = "") -> str:
        """Retrieve raised security and safety alerts for this patrol mission.

        Args:
            severity: Optional filter: 'CRITICAL', 'WARN', 'INFO', or empty for all alerts.
        """
        alerts = detail.alerts
        if severity.strip():
            alerts = [a for a in alerts if a.severity.upper() == severity.strip().upper()]
        frame_lookup = {f.id: f for f in detail.frames}
        for a in alerts:
            f = frame_lookup.get(a.frame_id)
            if f:
                _add_citation(f.id, f.clock_time, f.zone, f.log_line)
        summary = (
            "; ".join(
                f"[{a.severity} @ {a.clock_time} {a.zone} Frame #{a.frame_id}] {a.title} -> Rec: {a.recommendation}"
                for a in alerts
            )
            or "No alerts raised for this mission."
        )
        tool_trace.append(
            ToolTraceItem(
                tool_name="get_mission_alerts",
                arguments={"severity": severity or "ALL"},
                result_summary=f"{len(alerts)} alert(s) returned",
            )
        )
        return summary

    def get_entity_summary() -> str:
        """List all tracked vehicles and people across the entire video with entry counts and zones."""
        lines = [
            f"{e.display_label} ({e.category}): seen {e.seen_count}x, first={e.first_seen}, last={e.last_seen}, zones={','.join(e.zones_visited)}"
            for e in detail.entities
        ]
        tool_trace.append(
            ToolTraceItem(
                tool_name="get_entity_summary",
                arguments={},
                result_summary=f"{len(detail.entities)} tracked entity group(s)",
            )
        )
        return "; ".join(lines) or "No entities tracked in this mission."

    if use_llm and settings.gemini_api_key.strip():
        try:
            client = genai.Client(api_key=settings.gemini_api_key.strip())
            system_prompt = (
                f"You are the FlytBase Drone Security Analyst Q&A agent for mission '{detail.mission.title}'. "
                f"Mission summary: {detail.mission.one_line_summary}. "
                "Always call the appropriate tool(s) before answering. Cite exact frames like [Frame #id @ clock_time] "
                "and never invent objects or timestamps not returned by tools."
            )
            chat = client.chats.create(
                model=settings.gemini_vlm_model,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    system_instruction=system_prompt,
                    tools=[
                        query_frames_by_object,
                        query_frames_by_time,
                        get_mission_alerts,
                        get_entity_summary,
                    ],
                ),
            )
            response = chat.send_message(f"Operator question: {question}")
            answer_text = (response.text or "").strip()
            if answer_text:
                return QAResponse(
                    question=question,
                    answer=answer_text,
                    citations=list(citations_map.values())[:6],
                    tool_trace=tool_trace,
                    mode="agent_tools",
                )
        except Exception:
            pass

    # Deterministic grounded tool-routing fallback (always works offline or on API error)
    q_lower = question.lower()
    parts: list[str] = []

    if any(k in q_lower for k in ("alert", "loiter", "danger", "incident", "midnight", "recommend", "warn")):
        alert_res = get_mission_alerts()
        parts.append(f"Alerts & recommendations: {alert_res}")

    if any(k in q_lower for k in ("object", "what was", "what were", "how many", "times", "entities", "everything", "summary")):
        ent_res = get_entity_summary()
        parts.append(f"Tracked objects across mission: {ent_res}")

    time_matches = re.findall(r"\b(\d{1,2}:\d{2})\b", question)
    if len(time_matches) >= 2:
        s1 = _parse_clock_to_sec(time_matches[0])
        s2 = _parse_clock_to_sec(time_matches[1])
        if s1 is not None and s2 is not None:
            t_res = query_frames_by_time(min(s1, s2), max(s1, s2))
            parts.append(f"Frames in time window: {t_res}")

    if not parts or any(k in q_lower for k in ("truck", "ford", "f150", "car", "vehicle", "person", "gate", "garage", "spot", "where", "when")):
        obj_res = query_frames_by_object(question)
        parts.append(f"Matching frame events: {obj_res}")

    if not citations_map and detail.frames:
        for f in detail.frames[:3]:
            _add_citation(f.id, f.clock_time, f.zone, f.log_line)

    return QAResponse(
        question=question,
        answer="\n\n".join(parts),
        citations=list(citations_map.values())[:6],
        tool_trace=tool_trace,
        mode="grounded_fallback",
    )
