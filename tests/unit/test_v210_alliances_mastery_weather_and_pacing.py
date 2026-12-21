"""v2.10 Unit Tests: Paced Multi-Stage Guild Projects, Reputation Equilibrium, Festival-Safe Hunger Detours,
Village Coalitions/Alliances, Multi-Day Weather Fronts & Villager Craft Mastery Tiers."""

from __future__ import annotations

from world_sim.civic_dynamics import (
    apply_daily_reputation_equilibrium,
    execute_conflict_lobbying_or_town_vote,
    maybe_form_village_alliances,
)
from world_sim.engine import VillageSimulation
from world_sim.living_world import (
    adjust_relationship,
    compute_weather_transition,
    maybe_apply_need_detour,
    tick_villager_needs,
)
from world_sim.market_and_conflicts import (
    award_craft_xp,
    maybe_npc_market_trade,
    maybe_spawn_followup_guild_project,
    maybe_villager_contribute_to_project,
)
from world_sim.models import (
    ActivityType,
    AlliancePact,
    ScheduleBlock,
    VillageConflict,
    WeatherType,
    ZoneId,
)
from world_sim.repository import SqliteWorldRepository


def test_guild_project_180m_pacing_and_followup_project_spawn() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    bridge = sim.projects[0]
    assert bridge.target_points == 14
    sim.villagers["darius-carpenter"].inventory["oak_planks"] = 8
    sim.villagers["darius-carpenter"].emotion_valence = 25

    # First contribution succeeds; immediate repeat within <180m is throttled (BUG-V29-01)!
    res1 = maybe_villager_contribute_to_project(
        projects=sim.projects,
        villagers=sim.villagers,
        relationships=sim.relationships,
        active_events=sim.active_events,
        bulletin_board=sim.bulletin_board,
        day=1,
        game_minute=600,
    )
    assert res1 is not None
    assert bridge.progress_points == 2

    res_throttled = maybe_villager_contribute_to_project(
        projects=sim.projects,
        villagers=sim.villagers,
        relationships=sim.relationships,
        active_events=sim.active_events,
        bulletin_board=sim.bulletin_board,
        day=1,
        game_minute=720,  # Only 120m elapsed < 180m cooldown
    )
    assert res_throttled is None
    assert bridge.progress_points == 2

    # Completing all active projects auto-spawns Stage 2 seasonal Guild Project (capped <= 4)
    for p in sim.projects:
        p.status = "COMPLETED"
        p.progress_points = p.target_points
    spawned = maybe_spawn_followup_guild_project(
        projects=sim.projects,
        bulletin_board=sim.bulletin_board,
        day=4,
        game_minute=600,
    )
    assert spawned is not None
    assert spawned.project_id == "proj-starlight-observatory"
    assert len(sim.projects) == 3


def test_emergency_hunger_overrides_adapted_festival_and_syncs_mood() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    bram = sim.villagers["bram-blacksmith"]
    bram.mood = "hopeful"
    bram.needs.hunger = 19
    bram.activity = ActivityType.SOCIALIZING
    bram.schedule = [
        ScheduleBlock(
            startMinute=0,
            endMinute=1440,
            zoneId=ZoneId.TOWN_SQUARE,
            activity=ActivityType.SOCIALIZING,
            description="Grand Opening Festival",
            isAdapted=True,
        )
    ]
    # BUG-V29-03: Immediate physiological mood sync prevents hungry-yet-positive lag!
    tick_villager_needs(bram, 1)
    assert bram.mood == "hungry"

    # Emergency hunger (<= 22) overrides even adapted Festival block!
    detoured, reason = maybe_apply_need_detour(bram, cur_min=1080, total_minute=2520)
    assert detoured is True
    assert reason is not None
    assert any(b.activity == ActivityType.EATING and b.start_minute == 1080 for b in bram.schedule)


def test_reputation_equilibrium_prevents_ceiling_saturation() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    for v in sim.villagers.values():
        v.reputation = 95
    adjust_relationship(sim.relationships, "bram-blacksmith", "owen-librarian", delta_affinity=-90, delta_trust=-40)
    apply_daily_reputation_equilibrium(sim.villagers, sim.relationships)
    assert sim.villagers["clara-baker"].reputation == 93
    assert sim.villagers["bram-blacksmith"].reputation < 93  # Extra hostile embargo drag


def test_coalition_alliance_formation_vote_coordination_and_ally_discount() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    # Make Clara, Tariq, and Mateo warm allies sharing a cause
    adjust_relationship(sim.relationships, "clara-baker", "tariq-farmer", delta_affinity=30, delta_trust=20)
    adjust_relationship(sim.relationships, "clara-baker", "mateo-fisher", delta_affinity=55, delta_trust=40)
    adjust_relationship(sim.relationships, "tariq-farmer", "mateo-fisher", delta_affinity=55, delta_trust=40)

    pact = maybe_form_village_alliances(
        villagers=sim.villagers,
        relationships=sim.relationships,
        conflicts=sim.conflicts,
        projects=sim.projects,
        alliances=sim.alliances,
        bulletin_board=sim.bulletin_board,
        day=3,
        game_minute=720,
    )
    assert pact is not None
    assert len(pact.member_ids) >= 2
    assert any("Coalition Formed" in b.title for b in sim.bulletin_board)

    # Neutral coalition ally stands with their coalition partner in a Town Council Vote!
    custom_pact = AlliancePact(
        allianceId="ally-test",
        name="Test Craft Compact",
        memberIds=["clara-baker", "mateo-fisher"],
        formedDay=3,
        sharedCause="United bakery & dock trade",
        discountPct=10,
    )
    conflict = VillageConflict(
        conflictId="c-test-ally",
        scope="MAJOR",
        title="Square Hours Test",
        description="Test coalition vote coordination.",
        category="ZONING",
        sideALabel="Extended Evening Hours",
        sideBLabel="Early Curfew",
        sideAIds=["clara-baker"],
        sideBIds=["owen-librarian"],
        tension=70,
        status="ACTIVE",
        createdDay=3,
    )
    res = execute_conflict_lobbying_or_town_vote(
        conflict=conflict,
        stance="compromise",
        note="Testing coalition vote",
        relationships=sim.relationships,
        villagers=sim.villagers,
        active_events=sim.active_events,
        day=3,
        game_minute=900,
        alliances=[custom_pact],
    )
    assert res["votesByVillager"]["mateo-fisher"].startswith("SIDE_A:")

    # Craft Mastery Tiers + Alliance trade discount + WorldContextBrief grounding
    clara = sim.villagers["clara-baker"]
    nora = sim.villagers["nora-innkeeper"]
    clara.gold = 90
    nora.gold = 90
    clara.inventory = {"rosemary_sourdough": 5}
    nora.inventory = {}
    trade_pact = AlliancePact(
        allianceId="ally-trade",
        name="Bakery & Hearth Pact",
        memberIds=["clara-baker", "nora-innkeeper"],
        formedDay=3,
        sharedCause="Shared culinary supply",
        discountPct=10,
    )
    assert award_craft_xp(clara, 16) == "MASTER"
    total_before = clara.gold + nora.gold
    note, _ = maybe_npc_market_trade(
        v1=clara,
        v2=nora,
        market=sim.market,
        conflicts=[],
        relationships=sim.relationships,
        day=3,
        game_minute=900,
        alliances=[trade_pact],
    )
    assert note is not None
    assert clara.gold + nora.gold == total_before
    assert clara.craft_xp >= 17

    sim.alliances = [custom_pact]
    ctx = sim._build_world_context_locked(clara, counterpart_id="mateo-fisher")
    assert ctx.alliance_summary is not None and "Test Craft Compact" in ctx.alliance_summary
    assert ctx.craft_mastery_summary is not None and "Master Artisan" in ctx.craft_mastery_summary


def test_multiday_weather_fronts_preserve_balanced_climate() -> None:
    d2 = compute_weather_transition(2, 720)
    d3 = compute_weather_transition(3, 720)
    assert d2.front_name == "Golden Harvest Sunburst"
    assert d3.front_name == "Golden Harvest Sunburst"
    assert d2.front_days_remaining == 2 and d3.front_days_remaining == 1

    d8 = compute_weather_transition(8, 720)
    assert d8.front_name == "Autumn Gale Front"
    assert d8.condition in (WeatherType.RAIN, WeatherType.THUNDERSTORM)

    pleasant = sum(
        1
        for d in range(1, 11)
        if compute_weather_transition(d, 720).condition in (WeatherType.SUNNY, WeatherType.BREEZY)
    )
    assert pleasant >= 5
