"""v2.21 Deterministic Unit Tests: Overt snub reverse sting & secret-grudge prompt visibility."""

from __future__ import annotations

from world_sim.civic_dynamics import sync_conflict_crisis_and_consequences
from world_sim.engine import VillageSimulation
from world_sim.living_world import (
    adjust_directed_relationship,
    adjust_relationship,
    get_directed_affinity,
    get_directed_trust,
    lookup_directed_affinity,
    reveal_directed_grudge,
)
from world_sim.market_and_conflicts import (
    create_initial_market,
    maybe_npc_market_trade,
    settle_villager_meal,
)
from world_sim.models import BulletinPost, MarketState, RelationshipEdge, ZoneId
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def test_secret_grudge_hidden_from_targets_prompt_until_revealed() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    priya = sim.villagers["priya-potter"]
    darius = sim.villagers["darius-carpenter"]

    # Seed neutral mutual edge, then give Priya a secret grudge from third-party gossip (-30)
    adjust_relationship(sim.relationships, priya.id, darius.id, delta_affinity=0, delta_trust=0)
    adjust_directed_relationship(
        sim.relationships, priya.id, darius.id, delta_affinity=-30, delta_trust=-10, secret=True
    )
    edge = sim._find_relationship_edge(priya.id, darius.id)
    assert edge is not None
    assert edge.reverse_grudge_hidden is True  # priya-potter > darius-carpenter

    # Darius MUST NOT mind-read Priya's secret grudge!
    darius_brief = sim._build_world_context_locked(darius, counterpart_id=priya.id)
    assert darius_brief.relationship_summary is not None
    assert "one-sided" not in darius_brief.relationship_summary
    assert "Priya's view of you" not in darius_brief.relationship_summary

    # Priya, meanwhile, still knows Darius thinks warmly of her!
    priya_brief = sim._build_world_context_locked(priya, counterpart_id=darius.id)
    assert priya_brief.relationship_summary is not None
    assert "one-sided" in priya_brief.relationship_summary

    # Once revealed (e.g. overt snub), Darius now sees it!
    reveal_directed_grudge(sim.relationships, priya.id, darius.id)
    darius_brief_after = sim._build_world_context_locked(darius, counterpart_id=priya.id)
    assert darius_brief_after.relationship_summary is not None
    assert "one-sided" in darius_brief_after.relationship_summary


def test_overt_trade_boycott_meal_refusal_and_public_embargo_sting_target() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    mkt = create_initial_market(vs)

    # 1. Trade boycott: Bram secretly dislikes Tariq (-20, trust 20); Tariq is indifferent (+15, trust 30)
    bram = vs["bram-blacksmith"]
    tariq = vs["tariq-farmer"]
    bram.inventory = {"iron_hinges": 4}
    tariq.inventory = {}
    tariq.gold = 100
    tariq.emotion_valence = 0
    rels: list[RelationshipEdge] = [
        RelationshipEdge(sourceId="bram-blacksmith", targetId="tariq-farmer", affinity=15, trust=30)
    ]
    adjust_directed_relationship(rels, bram.id, tariq.id, delta_affinity=-35, delta_trust=-10, secret=True)
    assert rels[0].forward_grudge_hidden is True

    note, friction = maybe_npc_market_trade(
        v1=bram, v2=tariq, market=mkt, conflicts=[], relationships=rels, day=2, game_minute=600
    )
    assert friction is True and note is not None and "Boycott" in note
    assert rels[0].forward_grudge_hidden is False  # Revealed!
    assert get_directed_affinity(rels[0], tariq.id, bram.id) == 12  # 15 - 3
    assert get_directed_trust(rels[0], tariq.id, bram.id) == 28  # 30 - 2
    assert tariq.emotion_valence == -4

    # 2. Meal refusal: Nora is secretly hostile to Priya (-40); Priya is warm (+20, trust 40)
    nora = vs["nora-innkeeper"]
    priya = vs["priya-potter"]
    clara = vs["clara-baker"]
    priya.current_zone = ZoneId.INN
    priya.inventory = {}
    priya.gold = 60
    priya.needs.hunger = 30
    nora.inventory["hearth_stew"] = 5
    clara.inventory["rosemary_sourdough"] = 5
    meal_rels = [
        RelationshipEdge(sourceId="nora-innkeeper", targetId="priya-potter", affinity=20, trust=40)
    ]
    adjust_directed_relationship(meal_rels, nora.id, priya.id, delta_affinity=-60, delta_trust=-20, secret=True)
    settle_villager_meal(villager=priya, villagers=vs, market=mkt, day=3, game_minute=1100, relationships=meal_rels)
    assert meal_rels[0].forward_grudge_hidden is False  # Revealed!
    assert get_directed_affinity(meal_rels[0], priya.id, nora.id) == 16  # 20 - 4
    assert get_directed_trust(meal_rels[0], priya.id, nora.id) == 37  # 40 - 3

    # 3. Public embargo bulletin: Elena is hostile to Owen (-42); Owen starts at +20, trust 40
    elena = vs["elena-tailor"]
    owen = vs["owen-librarian"]
    owen.emotion_valence = 0
    emb_rels = [RelationshipEdge(sourceId="elena-tailor", targetId="owen-librarian", affinity=20, trust=40)]
    adjust_directed_relationship(emb_rels, elena.id, owen.id, delta_affinity=-62, delta_trust=-20, secret=True)
    posts: list[BulletinPost] = []
    sync_conflict_crisis_and_consequences(
        conflicts=[], relationships=emb_rels, market=MarketState(), villagers=vs, active_events=[], bulletin_board=posts, day=4, game_minute=720
    )
    assert any("Embargo Against Owen" in p.title for p in posts)
    assert emb_rels[0].forward_grudge_hidden is False  # Revealed!
    assert lookup_directed_affinity(emb_rels, owen.id, elena.id) == 15  # 20 - 5
    assert get_directed_trust(emb_rels[0], owen.id, elena.id) == 37  # 40 - 3
    assert owen.emotion_valence == -5
    assert any("embargo warning against me" in g for g in owen.known_gossip)


def test_open_rivalry_is_not_rehidden_by_subsequent_secret_gossip() -> None:
    edges = [RelationshipEdge(sourceId="bram-blacksmith", targetId="clara-baker", affinity=-20, trust=20)]
    # Already openly rival (-20, hidden=False); hearing more gossip doesn't magically make Clara forget!
    adjust_directed_relationship(edges, "bram-blacksmith", "clara-baker", delta_affinity=-4, delta_trust=-2, secret=True)
    assert edges[0].forward_grudge_hidden is False
