"""v2.20 Deterministic Unit Tests: Directed emotion/avoidance consistency, long-post truncation & startup resilience."""

from __future__ import annotations

from typing import Any

from world_sim.civic_dynamics import (
    compute_emotion_objective_behavior_detour,
    compute_holistic_emotion,
    execute_conflict_lobbying_or_town_vote,
)
from world_sim.engine import VillageSimulation
from world_sim.living_world import adjust_directed_relationship
from world_sim.models import (
    ActivityType,
    BeliefUpdate,
    RelationshipEdge,
    ScheduleBlock,
    VillageConflict,
    WorldEvent,
    ZoneId,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def test_one_sided_hostility_only_affects_the_hostile_villagers_emotion_and_avoidance() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    bram = vs["bram-blacksmith"]
    owen = vs["owen-librarian"]
    for v in (bram, owen):
        v.needs.energy = 85
        v.needs.hunger = 85
        v.needs.social = 75
        v.needs.inspiration = 75
        v.emotion_valence = 0
        v.current_zone = ZoneId.TOWN_SQUARE
        v.activity = ActivityType.SOCIALIZING
        v.schedule = [
            ScheduleBlock(startMinute=0, endMinute=1440, zoneId=ZoneId.TOWN_SQUARE, activity=ActivityType.SOCIALIZING, description="Square")
        ]

    # Bram secretly hates Owen (-48), while Owen still feels warmly toward Bram (+25)
    rels: list[RelationshipEdge] = [
        RelationshipEdge(sourceId="bram-blacksmith", targetId="owen-librarian", affinity=25, trust=40)
    ]
    adjust_directed_relationship(rels, "bram-blacksmith", "owen-librarian", delta_affinity=-73, delta_trust=-20)

    _mb, _vb, db = compute_holistic_emotion(
        villager=bram, conflicts=[], relationships=rels, nearby_villager_ids=["owen-librarian"]
    )
    _mo, _vo, do = compute_holistic_emotion(
        villager=owen, conflicts=[], relationships=rels, nearby_villager_ids=["bram-blacksmith"]
    )
    assert any("Hostile enemy nearby (Owen)" in d for d in db)
    assert not any("Hostile" in d or "Rival" in d for d in do)

    # Bram retreats from Owen; oblivious Owen does NOT flee Bram!
    bram_fled, _ = compute_emotion_objective_behavior_detour(
        villager=bram, conflicts=[], relationships=rels, same_zone_villagers=[owen], cur_min=600
    )
    owen_fled, _ = compute_emotion_objective_behavior_detour(
        villager=owen, conflicts=[], relationships=rels, same_zone_villagers=[bram], cur_min=600
    )
    assert bram_fled is True
    assert owen_fled is False


def test_long_llm_titles_and_unresolved_factcheck_sources_never_raise_validation_error() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    long_title = "Very Long Bespoke Dynamic Conflict Title About Willowbrook Creek Tolls And Market Stalls"
    c = VillageConflict(
        conflictId="c-long",
        scope="MAJOR",
        title=long_title,
        description="Long test conflict",
        category="PRICING",
        sideALabel="Side Alpha Extremely Verbose Label For Testing Maximum Bounds",
        sideBLabel="Side Beta Extremely Verbose Label For Testing Maximum Bounds",
        sideAIds=["clara-baker", "bram-blacksmith"],
        sideBIds=["nora-innkeeper", "tariq-farmer"],
        tension=80,
        status="ESCALATING",
        policyEffect="X" * 160,
    )
    evts: list[WorldEvent] = []
    execute_conflict_lobbying_or_town_vote(
        conflict=c,
        stance="compromise",
        note="Testing long title & policy truncation",
        relationships=sim.relationships,
        villagers=sim.villagers,
        active_events=evts,
        day=3,
        game_minute=720,
    )
    assert evts and len(evts[-1].title) <= 100 and len(evts[-1].description) <= 240

    # Fact-check with unresolved 64-char source string must not crash BulletinPost title (max 80)
    clara = sim.villagers["clara-baker"]
    long_src = "wandering_merchant_from_faraway_northern_valley_caravan_guild"
    sim._apply_belief_update_locked(
        clara,
        BeliefUpdate(claim="Salt doubled in price", source=long_src, confidence=0.6, verified=False, debunked=False),
        long_src,
        4,
    )
    sim._apply_belief_update_locked(
        clara,
        BeliefUpdate(claim="Salt doubled in price", source="nora-innkeeper", confidence=1.0, verified=False, debunked=True),
        "nora-innkeeper",
        4,
    )
    fc = next(p for p in sim.bulletin_board if p.post_id.startswith("post-factcheck-"))
    assert len(fc.title) <= 80 and len(fc.body) <= 280


def test_startup_survives_transient_list_recent_dialogue_failure(monkeypatch: Any) -> None:
    repo = SqliteWorldRepository(":memory:")
    sim1 = VillageSimulation(repository=repo)
    sim1.day = 4
    sim1.speed = 0
    repo.save_snapshot(sim1.get_snapshot(for_save=True))

    def _boom(*_a: Any, **_kw: Any) -> Any:
        raise TimeoutError("simulated startup dialogue timeout")

    monkeypatch.setattr(repo, "list_recent_dialogue", _boom)
    sim2 = VillageSimulation(repository=repo)
    assert sim2.day == 4 and sim2.speed == 0
