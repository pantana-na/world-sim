"""Word-boundary text formatting utilities for dialogue bubbles and episodic memory summaries."""

from __future__ import annotations

import re

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_plain_text(text: str) -> str:
    """Strip control characters and collapse repeated whitespace cleanly."""
    cleaned = _CONTROL_CHARS_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def truncate_at_word_boundary(text: str, max_len: int) -> str:
    """Truncate text cleanly at the last word boundary without mid-word cuts."""
    if max_len <= 0:
        return ""
    cleaned = normalize_plain_text(text)
    if len(cleaned) <= max_len:
        return cleaned
    if max_len <= 3:
        return cleaned[:max_len]

    budget = max_len - 1  # reserve 1 char for unicode ellipsis
    prefix = cleaned[:budget]
    last_space = prefix.rfind(" ")
    if last_space >= max(1, int(budget * 0.4)):
        prefix = prefix[:last_space]
    prefix = prefix.rstrip(" ,;:-—|")
    if not prefix:
        prefix = cleaned[:budget]
    return f"{prefix}…"


def format_conversation_memory(
    zone_name: str,
    turns: list[tuple[str, str]],
    max_len: int = 440,
) -> str:
    """Format multi-turn NPC dialogue into a readable, word-boundary episodic memory summary."""
    if not turns:
        return truncate_at_word_boundary(f"Shared a quiet moment at {zone_name}.", max_len)
    per_turn_budget = max(48, min(110, (max_len - 40) // max(1, len(turns))))
    parts = [
        f'{normalize_plain_text(speaker)}: "{truncate_at_word_boundary(line, per_turn_budget)}"'
        for speaker, line in turns
    ]
    joined = f"Chatted at {normalize_plain_text(zone_name)} — " + " · ".join(parts)
    return truncate_at_word_boundary(joined, max_len)
