"""v2.1 Generative Property-Based Tests (Hypothesis): Needs Balance, Clamping, Economy & Sandbox Slugs."""

from __future__ import annotations

import json

from hypothesis import given, settings
from hypothesis import strategies as st

from agents.village_agent.agent import parse_conversation_reaction, parse_npc_conversation_outcome
from world_sim.living_world import (
    MAX_VILLAGER_ITEM_STOCK,
    SLEEP_HUNGER_FLOOR,
    apply_weather_shelter,
    maybe_trade_between_villagers,
    produce_villager_work_item,
    tick_villager_needs,
)
from world_sim.models import ActivityType, WeatherState, WeatherType
from world_sim.roster import create_initial_villagers


@settings(max_examples=40)
@given(
    initial_hunger=st.integers(min_value=SLEEP_HUNGER_FLOOR, max_value=100),
    ticks=st.integers(min_value=1, max_value=60),
    speed=st.sampled_from([1, 2, 4]),
)
def test_pbt_sleep_never_drains_hunger_below_floor(initial_hunger: int, ticks: int, speed: int) -> None:
    v = create_initial_villagers()[0]
    v.activity = ActivityType.SLEEPING
    v.needs.hunger = initial_hunger
    for _ in range(ticks):
        tick_villager_needs(v, speed)
    assert v.needs.hunger >= SLEEP_HUNGER_FLOOR
    assert 0 <= v.needs.energy <= 100


@settings(max_examples=40)
@given(
    cur_min=st.integers(min_value=360, max_value=1380),
    cond=st.sampled_from([WeatherType.RAIN, WeatherType.THUNDERSTORM]),
)
def test_pbt_weather_shelter_never_creates_sub_15m_slivers(cur_min: int, cond: WeatherType) -> None:
    v = create_initial_villagers()[0]
    apply_weather_shelter(v, WeatherState(condition=cond), cur_min)
    assert v.schedule[0].start_minute == 0
    assert v.schedule[-1].end_minute == 1440
    for blk in v.schedule:
        assert (blk.end_minute - blk.start_minute) >= 15


@settings(max_examples=40)
@given(
    aff=st.integers(min_value=-500, max_value=500),
    trust=st.integers(min_value=-500, max_value=500),
    conf=st.floats(min_value=-10.0, max_value=10.0, allow_nan=False, allow_infinity=False),
)
def test_pbt_attitude_and_belief_parsers_always_clamp_safely(aff: int, trust: int, conf: float) -> None:
    raw = json.dumps(
        {
            "reply": "Interesting rumor about the village square.",
            "affinityDelta": aff,
            "trustDelta": trust,
            "beliefUpdate": {
                "claim": "Bram forged a golden bell",
                "source": "player",
                "confidence": conf,
                "verified": False,
                "debunked": False,
            },
        }
    )
    parsed = parse_conversation_reaction(raw)
    assert -15 <= parsed.affinity_delta <= 15
    assert -10 <= parsed.trust_delta <= 10
    assert parsed.belief_update is not None
    assert 0.0 <= parsed.belief_update.confidence <= 1.0

    npc_raw = json.dumps({"affinityDelta": aff, "trustDelta": trust})
    npc_parsed = parse_npc_conversation_outcome(npc_raw)
    assert -15 <= npc_parsed.affinity_delta <= 15
    assert -10 <= npc_parsed.trust_delta <= 10


@settings(max_examples=40)
@given(
    work_ticks=st.integers(min_value=1, max_value=25),
    trade_rounds=st.integers(min_value=1, max_value=12),
)
def test_pbt_production_and_trading_preserve_non_negative_bounded_inventory(
    work_ticks: int,
    trade_rounds: int,
) -> None:
    roster = {v.id: v for v in create_initial_villagers()}
    tariq = roster["tariq-farmer"]
    clara = roster["clara-baker"]
    tariq.inventory = {"wild_berries": 2}
    clara.inventory = {"rosemary_sourdough": 2}
    tariq.activity = ActivityType.WORKING
    tariq.current_zone = tariq.work_zone
    clara.activity = ActivityType.WORKING
    clara.current_zone = clara.work_zone

    for _ in range(work_ticks):
        produce_villager_work_item(tariq)
        produce_villager_work_item(clara)
    for _ in range(trade_rounds):
        maybe_trade_between_villagers(tariq, clara)

    for v in (tariq, clara):
        for qty in v.inventory.values():
            assert 0 <= qty <= MAX_VILLAGER_ITEM_STOCK
