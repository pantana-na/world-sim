"""v2.33 unit tests: supply-aware unmetDemand damping, Broker Peace pair mending, and Caravan landmark completion."""

from __future__ import annotations

import asyncio

from world_sim.engine import VillageSimulation
from world_sim.living_world import adjust_relationship, canonical_pair, seed_villager_inventories
from world_sim.market_and_conflicts import (
    create_initial_market,
    create_initial_projects,
    maybe_spawn_traveling_caravan,
    recompute_market_prices,
    seed_villager_economy_and_wants,
    verify_gold_ledger_invariant,
)
from world_sim.models import (
    BulletinPost,
    RelationshipEdge,
    VillageQuest,
    WeatherState,
    WeatherType,
    WorldEvent,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def _set_supply(vs: dict, item_id: str, total: int) -> None:
    for v in vs.values():
        v.inventory.pop(item_id, None)
    vlist = list(vs.values())
    rem = total
    idx = 0
    while rem > 0:
        v = vlist[idx % len(vlist)]
        add = min(4, rem)
        v.inventory[item_id] = v.inventory.get(item_id, 0) + add
        rem -= add
        idx += 1


def test_supply_aware_unmet_demand_damping() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(vs)
    seed_villager_economy_and_wants(vs)
    mkt = create_initial_market(vs)
    weather = WeatherState(condition=WeatherType.SUNNY, temperatureC=22, description="Sunny")
    entry = mkt.prices["iron_hinges"]
    entry.recent_demand = 0
    entry.unmet_demand = 10  # hits 0.50 cap before supply damping

    # Neutral supply (6): full 1.0x unmetDemand pressure -> 22 * 1.50 = 33 (adjusted for M1=1045 -> ~30)
    _set_supply(vs, "iron_hinges", 6)
    recompute_market_prices(mkt, vs, weather, [], player_gold=100)
    p_low = entry.current_price

    # Ample supply (12): halved unmetDemand (+0.25) + glut (-0.12) = 1.13x
    _set_supply(vs, "iron_hinges", 12)
    recompute_market_prices(mkt, vs, weather, [], player_gold=100)
    p_mid = entry.current_price

    # Abundant supply (18): zero unmetDemand (0.0) + glut (-0.25) = 0.75x (matches unmet_demand=0 exactly!)
    _set_supply(vs, "iron_hinges", 18)
    recompute_market_prices(mkt, vs, weather, [], player_gold=100)
    p_high_unmet = entry.current_price

    entry.unmet_demand = 0
    recompute_market_prices(mkt, vs, weather, [], player_gold=100)
    p_high_zero = entry.current_price

    assert p_low > p_mid > p_high_unmet
    assert p_high_unmet == p_high_zero


def test_caravan_landmark_import_finalizes_completed_project() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(vs)
    seed_villager_economy_and_wants(vs)
    # Give villagers low gold so only the Treasury landmark import fires
    for v in vs.values():
        v.gold = 90
    mkt = create_initial_market(vs)
    mkt.treasury_gold = 80
    player_gold = 1045 - sum(v.gold for v in vs.values()) - mkt.treasury_gold
    projs = create_initial_projects()
    proj = projs[0]
    proj.progress_points = proj.target_points - 2  # 12/14 -> +2 from landmark import finishes it!
    proj.contributors = ["Clara", "Bram"]
    proj.contributor_points = {"Clara": 8, "Bram": 4}
    clara_rep_before = vs["clara-baker"].reputation
    rels = [RelationshipEdge(sourceId="clara-baker", targetId="tariq-farmer", affinity=-20, trust=30, label="Rival")]
    events: list[WorldEvent] = []
    board: list[BulletinPost] = []

    evt = maybe_spawn_traveling_caravan(
        market=mkt,
        active_events=events,
        bulletin_board=board,
        day=4,
        game_minute=720,
        villagers=vs,
        player_gold=player_gold,
        conflicts=[],
        relationships=rels,
        projects=projs,
    )
    assert evt is not None
    assert proj.status == "COMPLETED"
    assert proj.completed_day == 4
    assert proj.progress_points == proj.target_points
    assert any("Grand Opening" in e.title for e in events)
    assert any("Landmark Completed" in b.title for b in board)
    assert vs["clara-baker"].reputation == min(100, clara_rep_before + 4)
    assert mkt.treasury_gold >= 18
    assert rels[0].affinity > -20  # contributor grudge thaw fired
    ok, actual, expected = verify_gold_ledger_invariant(vs, player_gold, mkt)
    assert ok, f"M1={actual} != {expected}"


def test_broker_peace_quest_directly_mends_estranged_pair() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    s, t = canonical_pair("bram-blacksmith", "clara-baker")
    edge = next((r for r in sim.relationships if r.source_id == s and r.target_id == t), None)
    if edge is None:
        edge = adjust_relationship(sim.relationships, s, t, delta_affinity=0, delta_trust=0)
    edge.affinity = -42
    edge.trust = 15
    edge.forward_affinity = -42
    edge.reverse_affinity = -42
    edge.forward_grudge_hidden = True
    edge.label = "Hostile"
    edge.hostility_tier = "HOSTILE"
    adjust_relationship(sim.relationships, "player", "clara-baker", delta_affinity=0, delta_trust=0)

    bram_val_before = sim.villagers["bram-blacksmith"].emotion_valence
    rep_before = sim.player_avatar.reputation
    pq = VillageQuest(
        questId="quest-peace-bram--clara",
        title="Broker Peace: Bram & Clara",
        description="Deliver tea to mend their rift.",
        giverId="bram-blacksmith",
        targetVillagerId="clara-baker",
        requiredItemId="chamomile_tea",
        rewardItemId="iron_hinges",
        status="OPEN",
        createdDay=1,
    )
    sim.quests.append(pq)
    sim.player_avatar.inventory["chamomile_tea"] = 1

    res = asyncio.run(sim.complete_quest_async(pq.quest_id))
    assert pq.status == "COMPLETED"
    assert edge.affinity == -24  # -42 + 18 -> lifted out of HOSTILE embargo
    assert edge.trust == 25      # 15 + 10
    assert edge.hostility_tier == "RIVAL"
    assert edge.forward_grudge_hidden is False
    assert sim.villagers["bram-blacksmith"].emotion_valence >= bram_val_before
    assert sim.player_avatar.reputation == min(100, rep_before + 6)
    assert res["mendedPair"]["affinity"] == -24
    assert any("mend my rift with Clara" in g for g in sim.villagers["bram-blacksmith"].known_gossip)
