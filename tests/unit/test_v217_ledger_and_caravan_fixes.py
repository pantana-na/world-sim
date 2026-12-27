"""v2.17 Deterministic & Property-Based Tests: Guild bonus ledger fix, Caravan bulletin cap & stipend calibration."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.living_world import maybe_apply_need_detour, seed_villager_inventories
from world_sim.market_and_conflicts import (
    INITIAL_WORLD_GOLD,
    apply_daily_fiscal_policy_and_sinks,
    compute_total_money_supply,
    create_initial_market,
    maybe_spawn_traveling_caravan,
    maybe_villager_contribute_to_project,
    seed_villager_economy_and_wants,
    verify_gold_ledger_invariant,
)
from world_sim.models import (
    ActivityType,
    BulletinPost,
    CooperativeProject,
    ScheduleBlock,
    WorldEvent,
    ZoneId,
)
from world_sim.roster import create_initial_villagers


def test_bug_v216_01_guild_completion_bonus_conserves_exact_gold_for_finishing_contributor() -> None:
    # 1. Material contribution completion where finishing villager IS in lowest-3 contributors
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_economy_and_wants(vs)
    mkt = create_initial_market(vs)
    mkt.treasury_gold = 30  # >= 18g floor + 8g bonus (v2.28)
    player_gold = INITIAL_WORLD_GOLD - sum(v.gold for v in vs.values()) - mkt.treasury_gold

    elena = vs["elena-tailor"]
    elena.gold = 20
    mkt.total_external_exports_gold += 20 - 80  # adjust relative to initial seed below
    # Recompute exact baseline directly
    initial = compute_total_money_supply(vs, player_gold, mkt)
    mkt.total_external_exports_gold = 0
    mkt.total_external_sinks_gold = 0
    elena.inventory["linen_cloaks"] = 5
    elena.emotion_valence = 10
    proj = CooperativeProject(
        projectId="proj-mat",
        title="Test Canopy",
        description="Test",
        targetPoints=4,
        progressPoints=2,
        requiredItems=["linen_cloaks"],
        leadBuilderId="darius-carpenter",
        contributors=["Bram"],
    )
    msg = maybe_villager_contribute_to_project(
        projects=[proj],
        villagers=vs,
        relationships=[],
        active_events=[],
        bulletin_board=[],
        day=4,
        game_minute=720,
        market=mkt,
    )
    assert msg is not None and proj.status == "COMPLETED"
    assert elena.gold == 25  # v2.30 proportional bonus: Elena 2 pts vs Bram 1 pt of 8g pool -> +5g (not overwritten!)
    assert compute_total_money_supply(vs, player_gold, mkt) == initial

    # 2. Gold (15g) contribution completion where finishing villager IS in lowest-3 contributors
    mkt.treasury_gold = 30  # >= 18g floor + 8g bonus (v2.28)
    initial2 = compute_total_money_supply(vs, player_gold, mkt)
    for v in vs.values():
        v.inventory = {}
        v.gold = 200
    clara = vs["clara-baker"]
    clara.gold = 130  # Lowest contributor when contributing 15g -> eligible for +4g bonus!
    clara.emotion_valence = 10
    proj2 = CooperativeProject(
        projectId="proj-gold",
        title="Test Granary",
        description="Test",
        targetPoints=3,
        progressPoints=2,
        requiredItems=["iron_hinges"],
        leadBuilderId="darius-carpenter",
        contributors=["Owen"],
    )
    # Give Owen higher gold than Clara so Clara gets bonus
    vs["owen-librarian"].gold = 200
    initial2 = compute_total_money_supply(vs, player_gold, mkt)
    msg2 = maybe_villager_contribute_to_project(
        projects=[proj2],
        villagers=vs,
        relationships=[],
        active_events=[],
        bulletin_board=[],
        day=6,
        game_minute=720,
        market=mkt,
    )
    assert msg2 is not None and proj2.status == "COMPLETED"
    assert compute_total_money_supply(vs, player_gold, mkt) == initial2


def test_bug_v216_02_caravan_bulletin_respects_280_char_limit_with_full_exports() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(vs)
    seed_villager_economy_and_wants(vs)
    for v in vs.values():
        for iid in list(v.inventory.keys()):
            v.inventory[iid] = 8
    mkt = create_initial_market(vs)
    evts: list[WorldEvent] = []
    posts: list[BulletinPost] = []
    evt = maybe_spawn_traveling_caravan(
        market=mkt,
        active_events=evts,
        bulletin_board=posts,
        day=4,
        game_minute=720,
        villagers=vs,
        player_gold=INITIAL_WORLD_GOLD - sum(v.gold for v in vs.values()) - mkt.treasury_gold,
    )
    assert evt is not None
    assert len(posts) == 1
    assert len(posts[0].body) <= 280
    assert len(evt.description) <= 240
    assert mkt.treasury_gold >= 2  # 15% stall duty collected


def test_v217_energy_16_override_and_stipend_thresholds() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    priya = vs["priya-potter"]
    priya.activity = ActivityType.WORKING
    priya.needs.energy = 15
    priya.needs.hunger = 60
    priya.schedule = [
        ScheduleBlock(startMinute=0, endMinute=1440, zoneId=ZoneId.KILN, activity=ActivityType.WORKING, description="Kiln", isAdapted=True)
    ]
    detoured, _ = maybe_apply_need_detour(priya, 600)
    assert detoured is True

    # v2.29: Stipend preserves 18g Treasury reserve (fires at treasury >= 22g)
    seed_villager_economy_and_wants(vs)
    mkt = create_initial_market(vs)
    mkt.treasury_gold = 22
    vs["owen-librarian"].gold = 25
    res = apply_daily_fiscal_policy_and_sinks(
        market=mkt, villagers=vs, day=5, steward_policy_code="FAIR_TRADE_REBATE", player_gold=100
    )
    assert res["stipendsPaid"] == 4
    assert vs["owen-librarian"].gold == 29
    assert mkt.treasury_gold == 18


@settings(max_examples=30)
@given(
    treasury=st.integers(min_value=0, max_value=30),
    use_gold=st.booleans(),
)
def test_pbt_guild_completion_never_leaks_gold(treasury: int, use_gold: bool) -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(vs)
    seed_villager_economy_and_wants(vs)
    mkt = create_initial_market(vs)
    mkt.treasury_gold = treasury
    mkt.total_external_exports_gold = treasury
    player_gold = INITIAL_WORLD_GOLD - sum(v.gold for v in vs.values())
    for v in vs.values():
        v.emotion_valence = 10
        if use_gold:
            v.inventory = {}
            v.gold = 140
        else:
            v.inventory["iron_hinges"] = 5
    # Adjust baseline for custom wallets
    delta = compute_total_money_supply(vs, player_gold, mkt) - INITIAL_WORLD_GOLD
    mkt.total_external_exports_gold = max(0, delta)
    mkt.total_external_sinks_gold = max(0, -delta)
    proj = CooperativeProject(
        projectId="proj-pbt",
        title="PBT Bridge",
        description="Test",
        targetPoints=2,
        progressPoints=1,
        requiredItems=["iron_hinges"],
        leadBuilderId="darius-carpenter",
        contributors=["Clara"],
    )
    maybe_villager_contribute_to_project(
        projects=[proj],
        villagers=vs,
        relationships=[],
        active_events=[],
        bulletin_board=[],
        day=5,
        game_minute=720,
        market=mkt,
    )
    ok, actual, expected = verify_gold_ledger_invariant(vs, player_gold, mkt)
    assert ok, f"M1={actual} != expected={expected}"
