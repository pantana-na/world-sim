"""Pure deterministic schedule interval splicer, next-day normalizer & weighted memory scorer."""

from __future__ import annotations

from world_sim.models import ActivityType, MemoryEntry, ScheduleBlock, ScheduleMutation, ZoneId
from world_sim.text_utils import truncate_at_word_boundary

MIN_MUTATION_DURATION_MIN = 15
MAX_MUTATION_DURATION_MIN = 240
MINUTES_PER_DAY = 1440
MAX_CORE_MEMORIES = 10


def consolidate_core_memories(
    existing: list[str],
    new_reflection: str,
    max_items: int = MAX_CORE_MEMORIES,
) -> list[str]:
    """Append a bounded, deduplicated long-term reflection into `core_memories`."""
    cleaned = truncate_at_word_boundary(new_reflection, 220)
    if not cleaned or max_items <= 0:
        return list(existing[: max(0, max_items)])
    seen = {cleaned.lower()}
    merged = [cleaned]
    for item in existing:
        norm = truncate_at_word_boundary(item, 220)
        key = norm.lower()
        if norm and key not in seen:
            seen.add(key)
            merged.append(norm)
    return merged[:max_items]


def select_weighted_memories(
    memories: list[MemoryEntry],
    current_day: int,
    current_minute: int,
    limit: int = 8,
) -> list[MemoryEntry]:
    """Select top-K memories combining importance and recency without requiring new DB indexes."""
    if limit <= 0 or not memories:
        return []
    now_total = max(0, (current_day - 1) * MINUTES_PER_DAY + (current_minute % MINUTES_PER_DAY))
    unique: dict[str, MemoryEntry] = {}
    for mem in memories:
        if mem.memory_id not in unique:
            unique[mem.memory_id] = mem

    def _score(mem: MemoryEntry) -> tuple[float, int]:
        mem_total = max(0, (mem.game_day - 1) * MINUTES_PER_DAY + (mem.game_minute % MINUTES_PER_DAY))
        age_mins = max(0, now_total - mem_total)
        recency_bonus = 6.0 / (1.0 + (age_mins / 360.0))
        importance_score = mem.importance * 1.5
        return (importance_score + recency_bonus, mem_total)

    ranked = sorted(unique.values(), key=_score, reverse=True)
    return ranked[:limit]


def _coerce_non_walking(activity: ActivityType) -> ActivityType:
    return ActivityType.IDLE if activity == ActivityType.WALKING else activity


def _slot_key(block: ScheduleBlock) -> tuple[ZoneId, ActivityType, str, bool, str | None]:
    return (
        block.zone_id,
        _coerce_non_walking(block.activity),
        block.description,
        block.is_adapted,
        block.reason,
    )


def _timeline_to_blocks(
    timeline: list[tuple[ZoneId, ActivityType, str, bool, str | None]],
) -> list[ScheduleBlock]:
    blocks: list[ScheduleBlock] = []
    start = 0
    cur = timeline[0]
    for minute in range(1, MINUTES_PER_DAY):
        if timeline[minute] != cur:
            blocks.append(
                ScheduleBlock(
                    startMinute=start,
                    endMinute=minute,
                    zoneId=cur[0],
                    activity=cur[1],
                    description=cur[2],
                    isAdapted=cur[3],
                    reason=cur[4],
                )
            )
            start = minute
            cur = timeline[minute]
    blocks.append(
        ScheduleBlock(
            startMinute=start,
            endMinute=MINUTES_PER_DAY,
            zoneId=cur[0],
            activity=cur[1],
            description=cur[2],
            isAdapted=cur[3],
            reason=cur[4],
        )
    )
    return blocks


def _fill_baseline_timeline(
    baseline: list[ScheduleBlock],
) -> list[tuple[ZoneId, ActivityType, str, bool, str | None]]:
    fallback: tuple[ZoneId, ActivityType, str, bool, str | None] = (
        ZoneId.TOWN_SQUARE,
        ActivityType.IDLE,
        "Relaxing in Willowbrook",
        False,
        None,
    )
    timeline: list[tuple[ZoneId, ActivityType, str, bool, str | None]] = [
        fallback for _ in range(MINUTES_PER_DAY)
    ]
    for b in sorted(baseline, key=lambda item: (item.start_minute, item.end_minute)):
        s = max(0, min(MINUTES_PER_DAY - 1, b.start_minute))
        e = max(s + 1, min(MINUTES_PER_DAY, b.end_minute))
        val = _slot_key(b)
        for m in range(s, e):
            timeline[m] = val
    return timeline


def apply_same_day_schedule_mutation(
    schedule: list[ScheduleBlock],
    mutation: ScheduleMutation,
    current_minute: int,
    *,
    absorb_leading_sliver: bool = False,
) -> tuple[list[ScheduleBlock], bool]:
    """Splice a validated same-day adaptation into `schedule`, preserving strict [0, 1440) contiguity."""
    cur_min = max(0, min(MINUTES_PER_DAY - 1, current_minute))
    start = max(cur_min, mutation.start_minute)
    end = min(MINUTES_PER_DAY, mutation.end_minute, start + MAX_MUTATION_DURATION_MIN)
    if (end - start) < MIN_MUTATION_DURATION_MIN:
        return schedule, False

    if absorb_leading_sliver:
        for blk in schedule:
            if blk.start_minute < start < blk.end_minute and (start - blk.start_minute) < MIN_MUTATION_DURATION_MIN:
                start = blk.start_minute
                break
        for blk in schedule:
            if blk.start_minute < end < blk.end_minute and (blk.end_minute - end) < MIN_MUTATION_DURATION_MIN:
                end = min(MINUTES_PER_DAY, blk.end_minute)
                break

    timeline = _fill_baseline_timeline(schedule)
    adapted_val = (
        mutation.zone_id,
        _coerce_non_walking(mutation.activity),
        mutation.description.strip(),
        True,
        mutation.reason.strip(),
    )
    for m in range(start, end):
        timeline[m] = adapted_val
    return _timeline_to_blocks(timeline), True


def normalize_daily_schedule(
    proposed: list[ScheduleBlock],
    baseline: list[ScheduleBlock],
    default_reason: str = "Re-planned for the new day based on yesterday's conversations",
) -> list[ScheduleBlock]:
    """Normalize an LLM-proposed next-day schedule onto [0, 1440), filling any gaps from `baseline`."""
    base_timeline = _fill_baseline_timeline(baseline)
    timeline = list(base_timeline)

    for b in sorted(proposed, key=lambda item: (item.start_minute, item.end_minute)):
        s = max(0, min(MINUTES_PER_DAY - 1, b.start_minute))
        e = max(s + 1, min(MINUTES_PER_DAY, b.end_minute))
        act = _coerce_non_walking(b.activity)
        for m in range(s, e):
            base_zone, base_act = base_timeline[m][0], base_timeline[m][1]
            changed = (b.zone_id != base_zone) or (act != base_act)
            reason = b.reason or (default_reason if changed else None)
            timeline[m] = (b.zone_id, act, b.description.strip(), changed or b.is_adapted, reason)

    return _timeline_to_blocks(timeline)
