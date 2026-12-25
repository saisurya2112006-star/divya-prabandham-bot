from __future__ import annotations
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def next_slot(now: datetime, slots: list[str]) -> datetime:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if not slots:
        raise ValueError("at least one slot is required")
    candidates = []
    parsed = []
    for slot in slots:
        hour_text, minute_text = slot.split(":", 1)
        hour, minute = int(hour_text), int(minute_text)
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError(f"invalid daily slot: {slot}")
        parsed.append((hour, minute))
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate >= now:
            candidates.append(candidate)
    if candidates:
        return min(candidates)
    tomorrow = now.date() + timedelta(days=1)
    hour, minute = min(parsed)
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, hour, minute, tzinfo=now.tzinfo)


def split_text(text: str, limit: int = 1850) -> list[str]:
    if limit < 100:
        raise ValueError("limit must be at least 100 characters")
    text = str(text)
    if not text.strip():
        return []
    chunks: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < int(limit * 0.55):
            cut = text.rfind(" ", 0, limit)
        if cut < int(limit * 0.55):
            cut = limit
        else:
            # Include the delimiter in the preceding chunk so a split never
            # silently removes a newline or space from the source text.
            cut += 1
        chunks.append(text[:cut])
        text = text[cut:]
    if text:
        chunks.append(text)
    return chunks


def validate_config(config: dict) -> dict:
    """Validate and normalize the bot's non-secret runtime configuration."""
    if not isinstance(config, dict):
        raise ValueError("config.json must contain a JSON object")
    timezone_name = config.get("timezone", "Asia/Kolkata")
    if not isinstance(timezone_name, str) or not timezone_name.strip():
        raise ValueError("timezone must be a non-empty IANA timezone name")
    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"unknown timezone: {timezone_name}") from exc
    channel_id = config.get("channel_id")
    if not isinstance(channel_id, int) or isinstance(channel_id, bool) or channel_id <= 0:
        raise ValueError("channel_id must be a positive integer")
    slots = config.get("daily_post_times")
    if not isinstance(slots, list) or not slots:
        raise ValueError("daily_post_times must be a non-empty list")
    normalized = []
    for slot in slots:
        if not isinstance(slot, str):
            raise ValueError("every daily_post_times entry must be a string in HH:MM format")
        try:
            parsed = datetime.strptime(slot, "%H:%M")
        except ValueError as exc:
            raise ValueError(f"invalid daily post time: {slot!r}; expected HH:MM") from exc
        if parsed.strftime("%H:%M") != slot:
            raise ValueError(f"daily post time must use zero-padded HH:MM format: {slot!r}")
        normalized.append(slot)
    config = dict(config)
    config["timezone"] = timezone_name
    config["daily_post_times"] = sorted(set(normalized))
    return config


def migrate_state(raw_state: dict | None) -> dict:
    """Upgrade the original index-based state without resetting posting progress."""
    if raw_state is None:
        raw_state = {}
    if not isinstance(raw_state, dict):
        raise ValueError("state.json must contain a JSON object")
    state = dict(raw_state)
    if "last_posted_number" not in state:
        old_index = state.get("last_posted_index", -1)
        if not isinstance(old_index, int) or isinstance(old_index, bool):
            raise ValueError("legacy state last_posted_index must be an integer")
        state["last_posted_number"] = max(0, old_index + 1)
    if not isinstance(state["last_posted_number"], int) or isinstance(state["last_posted_number"], bool):
        raise ValueError("state.json last_posted_number must be an integer")
    if not 0 <= state["last_posted_number"] <= 4000:
        raise ValueError("state.json last_posted_number must be between 0 and 4000")
    slot = state.get("last_posted_slot", "")
    if not isinstance(slot, str):
        raise ValueError("state.json last_posted_slot must be a string")
    state["last_posted_slot"] = slot
    state["schema_version"] = 2
    return state
