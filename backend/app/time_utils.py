"""Keep wall-clock values separate from mission-relative elapsed seconds."""


def clock_to_seconds(value: str) -> int:
    parts = [int(p) for p in value.split(":")]
    return parts[0] * 3600 + parts[1] * 60 + (parts[2] if len(parts) > 2 else 0)


def format_clock(seconds: int) -> str:
    seconds %= 86400
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def clock_in_window(value: str, start: str, end: str) -> bool:
    current, first, last = map(clock_to_seconds, (value, start, end))
    return first <= current <= last if first <= last else current >= first or current <= last
