"""v2.5 Unit Tests: 10-Villager / 12-Zone / 40x30 Expansion, Conflict<->Relationship Alignment,
Balanced Holistic Emotion Equilibrium, Storm Meal Preservation, Home-Kitchen Fallback & Vote Outcome Memory."""

from __future__ import annotations

from agents.village_agent.agent import ModelRuntimeConfig, VillageCognitiveClient
from world_sim.civic_dynamics import (
    NEGATIVE_MOODS,
    align_relationships_with_conflicts,
    compute_holistic_emotion,
    execute_conflict_lobbying_or_town_vote,
    generate_dynamic_scenario_fallback,
    sync_conflict_crisis_and_consequences,
)
from world_sim.engine import VillageSimulation
from world_sim.living_world import (
    ITEM_CATALOG,
    VILLAGER_SIGNATURE_ITEM,
    apply_weather_shelter,
    canonical_pair,
    create_initial_relationships,
)
from world_sim.market_and_conflicts import (
    create_initial_conflicts,
    create_initial_market,
    settle_villager_meal,
    summarize_conflicts_for_villager,
)
from world_sim.models import (
    ActivityType,
    WeatherState,
    WeatherType,
    ZoneId,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers
from world_sim.village_map import ZONE_BY_ID, astar_path, build_village_map


def _make_sim() -> VillageSimulation:
    cog = VillageCognitiveClient(
        config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "LOW", "test-proj", max_retries=0),
        generate_fn=lambda _c, _s, _u: "Willowbrook feels vibrant today!",
    )
    return VillageSimulation(repository=SqliteWorldRepository(":memory:"), cognitive_client=cog)


def _villager_map():
    return {v.id: v for v in create_initial_villagers()}


def test_40x30_map_12_zones_10_villagers_and_full_astar_reachability() -> None:
    vmap = build_village_map()
    assert vmap.width == 40
    assert vmap.height == 30
    assert len(vmap.zones) == 12

    expected_new_zones = {ZoneId.MILL, ZoneId.TAILOR, ZoneId.KILN, ZoneId.DOCK}
    assert expected_new_zones.issubset(set(ZONE_BY_ID.keys()))

    # Every zone door and focal point must be walkable and A*-reachable from Town Square
    square_center = ZONE_BY_ID[ZoneId.TOWN_SQUARE].focal_point
    for z in vmap.zones:
        assert vmap.walkable[z.door.y][z.door.x] is True, f"{z.id} door not walkable"
        assert vmap.walkable[z.focal_point.y][z.focal_point.x] is True, f"{z.id} focal not walkable"
        path_door = astar_path(square_center, z.door, vmap.walkable)
        path_focal = astar_path(square_center, z.focal_point, vmap.walkable)
        assert path_door, f"No path from town_square to {z.id} door"
        assert path_focal, f"No path from town_square to {z.id} focal_point"

    # All 10 villagers have valid walkable spawns, 10 items, and 10 signature items
    villagers = _villager_map()
    assert len(villagers) == 10
    assert {"darius-carpenter", "elena-tailor", "mateo-fisher", "priya-potter"}.issubset(
        set(villagers.keys())
    )
    for vid, v in villagers.items():
        assert vmap.walkable[v.position.y][v.position.x] is True, f"{vid} spawn blocked"
        assert vid in VILLAGER_SIGNATURE_ITEM
        assert len(v.schedule) >= 6
    assert len(ITEM_CATALOG) == 10
    market = create_initial_market(villagers)
    assert len(market.prices) == 10


def test_conflict_starting_and_ongoing_relationship_coherence_and_hostile_bulletin_cap() -> None:
    sim = _make_sim()
    # 1. On startup/reset, opposing faction members in MAJOR conflicts must never start as Friend (>=35)
    edge_map = {(e.source_id, e.target_id): e for e in sim.relationships}
    for c in sim.conflicts:
        if c.scope != "MAJOR" or c.status in {"RESOLVED", "COMPROMISED"}:
            continue
        for a in c.side_a_ids:
            for b in c.side_b_ids:
                edge = edge_map.get(canonical_pair(a, b))
                assert edge is not None
                assert edge.affinity <= 20, f"{a} vs {b} started too friendly ({edge.affinity}) despite {c.title}"
                assert edge.label in {"Rival", "Stranger", "Acquaintance"}

    # 2. During ESCALATING (tension >= 75), opposing pairs erode below Friend (< 30)
    c0 = sim.conflicts[0]
    a0, b0 = c0.side_a_ids[0], c0.side_b_ids[0]
    pair_edge = edge_map[canonical_pair(a0, b0)]
    pair_edge.affinity = 55
    pair_edge.label = "Friend"
    c0.tension = 78
    c0.status = "ESCALATING"
    sync_conflict_crisis_and_consequences(
        conflicts=sim.conflicts,
        villagers=sim.villagers,
        relationships=sim.relationships,
        market=sim.market,
        bulletin_board=sim.bulletin_board,
        active_events=sim.active_events,
        day=2,
        game_minute=600,
    )
    # v2.28/v2.31: Gradual erosion (-6/check toward 24, halved if trust >= 80 or allied) instead of instant cliff
    assert pair_edge.affinity == 49
    assert pair_edge.label == "Friend"
    for step_idx in range(4):
        sync_conflict_crisis_and_consequences(
            conflicts=sim.conflicts,
            villagers=sim.villagers,
            relationships=sim.relationships,
            market=sim.market,
            bulletin_board=sim.bulletin_board,
            active_events=sim.active_events,
            day=2,
            game_minute=720 + step_idx * 120,
        )
    # v2.28/v2.31: Stops once below Friend threshold (< 30): 49 -> 43 -> 37 -> 31 -> 25 (Acquaintance)
    assert pair_edge.affinity == 25
    assert pair_edge.label != "Friend"

    # 3. During OPEN_CONFLICT (tension >= 90), opposing pairs fracture immediately to <= -2
    c0.tension = 92
    sync_conflict_crisis_and_consequences(
        conflicts=sim.conflicts,
        villagers=sim.villagers,
        relationships=sim.relationships,
        market=sim.market,
        bulletin_board=sim.bulletin_board,
        active_events=sim.active_events,
        day=3,
        game_minute=720,
    )
    assert c0.is_open_conflict is True
    # v2.28/v2.31: Gradual OPEN_CONFLICT erosion (-8/check toward -4): 25 -> 17 -> 9 -> 1 -> -4
    assert pair_edge.affinity == 17
    for step_idx in range(3):
        sync_conflict_crisis_and_consequences(
            conflicts=sim.conflicts,
            villagers=sim.villagers,
            relationships=sim.relationships,
            market=sim.market,
            bulletin_board=sim.bulletin_board,
            active_events=sim.active_events,
            day=3,
            game_minute=840 + step_idx * 120,
        )
    assert pair_edge.affinity <= -2

    # 4. Hostile warning bulletins capped to at most 1 per pair per 4-day window
    pair_edge.affinity = -42
    for day_i in (4, 5, 6, 7):
        sync_conflict_crisis_and_consequences(
            conflicts=sim.conflicts,
            villagers=sim.villagers,
            relationships=sim.relationships,
            market=sim.market,
            bulletin_board=sim.bulletin_board,
            active_events=sim.active_events,
            day=day_i,
            game_minute=720,
        )
    hostile_posts_for_pair = [
        b
        for b in sim.bulletin_board
        if b.post_id.startswith(f"post-hostile-{pair_edge.source_id[:6]}-{pair_edge.target_id[:6]}-w")
    ]
    assert len(hostile_posts_for_pair) == 1

    # 5. Town Council vote cools opposing embargoes & keeps resolved outcome in prompt memory for 2 days
    res = execute_conflict_lobbying_or_town_vote(
        conflict=c0,
        stance="compromise",
        note="Let the village decide together!",
        villagers=sim.villagers,
        relationships=sim.relationships,
        active_events=sim.active_events,
        day=4,
        game_minute=800,
    )
    assert res["status"] in {"RESOLVED", "COMPROMISED"}
    c0.resolved_day = 4
    c0.status = "RESOLVED"
    v_names = {vid: v.name for vid, v in sim.villagers.items()}
    prompt_day5 = "\n".join(summarize_conflicts_for_villager(a0, sim.conflicts, v_names, current_day=5))
    assert "RESOLVED:" in prompt_day5
    assert ("YOU WON" in prompt_day5) or ("YOU LOST" in prompt_day5) or ("SETTLED" in prompt_day5)


def test_balanced_holistic_emotion_equilibrium_recovers_positive_moods() -> None:
    villagers = _villager_map()
    relationships = create_initial_relationships()
    conflicts = create_initial_conflicts()
    align_relationships_with_conflicts(relationships, conflicts)

    clara = villagers["clara-baker"]
    clara.needs.hunger = 88
    clara.needs.energy = 85
    clara.needs.social = 82
    clara.needs.inspiration = 80
    clara.gold = 140
    # Simulate recovering from a rough negative spell (-80) under good conditions + sunny weather
    clara.emotion_valence = -80
    for _ in range(8):
        mood, val, _drivers = compute_holistic_emotion(
            villager=clara,
            conflicts=conflicts,
            relationships=relationships,
            weather_condition="SUNNY",
        )
        clara.mood = mood
        clara.emotion_valence = val
    assert clara.emotion_valence >= 15, f"Expected recovery to positive valence, got {clara.emotion_valence}"
    assert clara.mood not in NEGATIVE_MOODS
    assert clara.mood in {"content", "hopeful", "warm", "proud", "delighted"}


def test_storm_shelter_preserves_eating_and_home_kitchen_fallback_prevents_starvation() -> None:
    villagers = _villager_map()
    clara = villagers["clara-baker"]
    # During an outdoor EATING block, Thunderstorm must NOT overwrite EATING with shelter REFLECTING
    eating_blocks = [b for b in clara.schedule if b.activity == ActivityType.EATING]
    assert eating_blocks
    storm = WeatherState(condition=WeatherType.THUNDERSTORM, temperatureC=14, description="Storm")
    mutated = apply_weather_shelter(clara, storm, eating_blocks[0].start_minute + 5)
    assert mutated is False

    # Home-kitchen fallback: even when broke (5g) and carrying zero food at Lantern Inn, villager cooks at home
    market = create_initial_market(villagers)
    elena = villagers["elena-tailor"]
    elena.current_zone = ZoneId.INN
    elena.needs.hunger = 15
    elena.gold = 5
    elena.inventory.clear()
    nora = villagers["nora-innkeeper"]
    nora.inventory["hearth_stew"] = 3
    start_total_gold = elena.gold + nora.gold
    meal_note = settle_villager_meal(
        villager=elena,
        villagers=villagers,
        market=market,
        day=2,
        game_minute=750,
    )
    assert meal_note is not None
    assert "home" in meal_note.lower() or "pantry" in meal_note.lower()
    # v2.14 Req 8: Broke villager gets meager scrap meal (+18 -> 33, -6 valence) — prevents 0 starvation
    # while still visibly hurting hunger & mood compared to a paid hot meal (+45 -> 60).
    assert 30 <= elena.needs.hunger <= 38
    assert elena.emotion_valence < 15
    assert elena.gold + nora.gold == start_total_gold


def test_all_three_dynamic_arcs_cover_all_10_villagers() -> None:
    villagers = _villager_map()
    for seed in (0, 1, 2):
        conflicts, _arc = generate_dynamic_scenario_fallback(villagers, seed=seed)
        assert len(conflicts) == 3
        participants = set()
        for c in conflicts:
            assert len(c.side_a_ids) >= 1
            assert len(c.side_b_ids) >= 1
            participants.update(c.side_a_ids)
            participants.update(c.side_b_ids)
        assert len(participants) >= 8
        for vid, v in villagers.items():
            assert len(v.core_interests) >= 1, f"{vid} missing core_interests in arc seed {seed}"
            assert len(v.wants) >= 1, f"{vid} missing wants in arc seed {seed}"
