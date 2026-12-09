"""Property-Based Tests (Hypothesis) for SPEC-20261209-DYNAMIC-ROUTINES."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from agents.village_agent.agent import (
    parse_conversation_reaction,
    parse_npc_conversation_outcome,
)
from world_sim.models import (
    ActivityType,
    MemoryEntry,
    ScheduleBlock,
    ScheduleMutation,
    ZoneId,
)
from world_sim.roster import create_initial_villagers
from world_sim.schedule_planner import (
    MAX_CORE_MEMORIES,
    apply_same_day_schedule_mutation,
    consolidate_core_memories,
    normalize_daily_schedule,
    select_weighted_memories,
)

_NON_WALKING = [a for a in ActivityType if a != ActivityType.WALKING]
_BASELINE_SCHEDULES = [v.schedule for v in create_initial_villagers()]


def _assert_valid_24h_partition(blocks: list[ScheduleBlock]) -> None:
    assert blocks
    cursor = 0
    for b in blocks:
        assert b.start_minute == cursor
        assert b.end_minute > b.start_minute
        assert b.activity != ActivityType.WALKING
        cursor = b.end_minute
    assert cursor == 1440


@settings(max_examples=40, deadline=None)
@given(
    villager_idx=st.integers(min_value=0, max_value=len(_BASELINE_SCHEDULES) - 1),
    mutations=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=1420),
            st.integers(min_value=1, max_value=300),
            st.integers(min_value=0, max_value=1439),
            st.sampled_from(list(ZoneId)),
            st.sampled_from(list(ActivityType)),
        ),
        min_size=1,
        max_size=10,
    ),
)
def test_pbt_same_day_mutations_always_preserve_contiguous_24h_schedule(
    villager_idx: int,
    mutations: list[tuple[int, int, int, ZoneId, ActivityType]],
) -> None:
    sched = [b.model_copy(deep=True) for b in _BASELINE_SCHEDULES[villager_idx]]
    for start, dur, cur_min, zone, act in mutations:
        end = min(1440, start + dur)
        if end <= start:
            continue
        mut = ScheduleMutation(
            startMinute=start,
            endMinute=end,
            zoneId=zone,
            activity=act,
            description="Adapted activity",
            reason="Conversation plan",
        )
        sched, _ = apply_same_day_schedule_mutation(sched, mut, current_minute=cur_min)
        _assert_valid_24h_partition(sched)


@settings(max_examples=40, deadline=None)
@given(
    villager_idx=st.integers(min_value=0, max_value=len(_BASELINE_SCHEDULES) - 1),
    raw_blocks=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=1430),
            st.integers(min_value=5, max_value=400),
            st.sampled_from(list(ZoneId)),
            st.sampled_from(_NON_WALKING),
        ),
        min_size=0,
        max_size=12,
    ),
)
def test_pbt_normalize_daily_schedule_always_produces_valid_partition(
    villager_idx: int,
    raw_blocks: list[tuple[int, int, ZoneId, ActivityType]],
) -> None:
    baseline = _BASELINE_SCHEDULES[villager_idx]
    proposed = [
        ScheduleBlock(
            startMinute=s,
            endMinute=min(1440, s + d),
            zoneId=z,
            activity=a,
            description="Next-day planned activity",
        )
        for s, d, z, a in raw_blocks
        if min(1440, s + d) > s
    ]
    normalized = normalize_daily_schedule(proposed, baseline)
    _assert_valid_24h_partition(normalized)


@settings(max_examples=40, deadline=None)
@given(
    raw_text=st.text(min_size=0, max_size=300),
)
def test_pbt_structured_reaction_parsers_never_crash_or_leak_urls(raw_text: str) -> None:
    reaction = parse_conversation_reaction(raw_text)
    assert reaction.reply
    assert "https://" not in reaction.reply.lower()
    if reaction.schedule_change is not None:
        assert reaction.schedule_change.end_minute > reaction.schedule_change.start_minute
        assert reaction.schedule_change.activity != ActivityType.WALKING

    outcome = parse_npc_conversation_outcome(raw_text)
    for mut in (outcome.v1_schedule_change, outcome.v2_schedule_change):
        if mut is not None:
            assert mut.end_minute > mut.start_minute
            assert mut.activity != ActivityType.WALKING


@settings(max_examples=35)
@given(
    entries=st.lists(
        st.tuples(
            st.integers(min_value=1, max_value=20),
            st.integers(min_value=1, max_value=10),
            st.integers(min_value=1, max_value=5),
            st.integers(min_value=0, max_value=1439),
        ),
        min_size=0,
        max_size=25,
    ),
    limit=st.integers(min_value=1, max_value=10),
)
def test_pbt_select_weighted_memories_dedupes_and_respects_limit(
    entries: list[tuple[int, int, int, int]],
    limit: int,
) -> None:
    mems = [
        MemoryEntry(
            memoryId=f"m-{mid}",
            villagerId="clara-baker",
            summary=f"Memory #{mid}",
            importance=imp,
            gameDay=day,
            gameMinute=minute,
        )
        for mid, imp, day, minute in entries
    ]
    out = select_weighted_memories(mems, current_day=5, current_minute=720, limit=limit)
    assert len(out) <= limit
    assert len({m.memory_id for m in out}) == len(out)


@settings(max_examples=40)
@given(
    reflections=st.lists(st.text(min_size=0, max_size=260), min_size=1, max_size=20),
    cap=st.integers(min_value=1, max_value=MAX_CORE_MEMORIES),
)
def test_pbt_consolidate_core_memories_bounded_and_deduplicated(
    reflections: list[str],
    cap: int,
) -> None:
    core: list[str] = []
    for ref in reflections:
        core = consolidate_core_memories(core, ref, max_items=cap)
        assert len(core) <= cap
        assert len({c.lower() for c in core}) == len(core)
        assert all(len(c) <= 220 for c in core)

