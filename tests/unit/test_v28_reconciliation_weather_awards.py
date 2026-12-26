"""v2.8 Unit Tests: Full 10-Shop Wholesale Suppliers, Weather-Driven Harvest & Storm Rush Yields,
Peace-Offering Reconciliation Quests + Festival Thaw, and Seasonal Craft Fair Champion Awards."""

from __future__ import annotations

from world_sim.living_world import produce_villager_work_item
from world_sim.market_and_conflicts import (
    create_initial_market,
    maybe_award_seasonal_craft_champion,
    maybe_spawn_reconciliation_quest_and_thaw,
    run_eatery_wholesale_orders,
)
from world_sim.models import (
    ActivityType,
    RelationshipEdge,
    WeatherType,
    WorldEvent,
    ZoneId,
)
from world_sim.roster import create_initial_villagers


def test_weather_driven_harvest_and_storm_rush_yields() -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    # Sunny bonus harvest for outdoor producer (Tariq) when stock <= 4
    tariq = villagers["tariq-farmer"]
    tariq.activity = ActivityType.WORKING
    tariq.current_zone = tariq.work_zone
    tariq.inventory["wild_berries"] = 3
    produce_villager_work_item(tariq, weather_condition=WeatherType.SUNNY)
    assert tariq.inventory["wild_berries"] == 5  # +1 base + 1 sunny bonus!

    # v2.29: Craft bonus for Bram requires his soft-required input (oak_planks), not weather alone
    bram = villagers["bram-blacksmith"]
    bram.activity = ActivityType.WORKING
    bram.current_zone = bram.work_zone
    bram.inventory["iron_hinges"] = 2
    bram.inventory["oak_planks"] = 1
    produce_villager_work_item(bram, weather_condition=WeatherType.THUNDERSTORM, day=3)
    assert bram.inventory["iron_hinges"] == 4  # +1 base + 1 input bonus!
    assert "oak_planks" not in bram.inventory


def test_dual_channel_wholesale_covers_bram_and_mei_and_prioritizes_storm_rush() -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    market = create_initial_market(villagers)
    villagers["clara-baker"].gold = 220
    villagers["nora-innkeeper"].gold = 220
    # v2.29: Any-producer wholesale routes iron_hinges -> Darius (not Nora) and chamomile_tea -> Elena (not Clara)
    for v in villagers.values():
        v.inventory.clear()
        v.gold = 120
    villagers["bram-blacksmith"].gold = 8
    villagers["bram-blacksmith"].inventory["iron_hinges"] = 7
    villagers["mei-herbalist"].gold = 10
    villagers["mei-herbalist"].inventory["chamomile_tea"] = 7
    rels = [
        RelationshipEdge(sourceId="bram-blacksmith", targetId="nora-innkeeper", affinity=-50, label="Rival", hostilityTier="HOSTILE"),
        RelationshipEdge(sourceId="clara-baker", targetId="mei-herbalist", affinity=-50, label="Rival", hostilityTier="HOSTILE"),
    ]
    before = sum(v.gold for v in villagers.values()) + market.treasury_gold
    notes = run_eatery_wholesale_orders(
        villagers=villagers,
        market=market,
        conflicts=[],
        relationships=rels,
        day=3,
        game_minute=720,
        weather_condition=WeatherType.THUNDERSTORM,
    )
    assert sum(v.gold for v in villagers.values()) + market.treasury_gold == before
    assert villagers["bram-blacksmith"].gold > 8  # Darius bought iron_hinges from Bram!
    assert villagers["mei-herbalist"].gold > 10  # Elena bought chamomile_tea from Mei!
    assert len(notes) >= 2


def test_reconciliation_quest_spawning_festival_thaw_and_seasonal_craft_champion() -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    market = create_initial_market(villagers)
    rels = [
        RelationshipEdge(
            sourceId="bram-blacksmith",
            targetId="nora-innkeeper",
            affinity=-46,
            label="Rival",
            hostilityTier="HOSTILE",
        )
    ]
    quests: list = []
    festival = [
        WorldEvent(
            eventId="evt-fest-d5",
            title="Harvest Lantern Festival",
            description="Village celebration",
            kind="FESTIVAL",
            zoneId=ZoneId.TOWN_SQUARE,
            day=5,
            startMinute=600,
            endMinute=840,
            active=True,
        )
    ]
    quest, thawed = maybe_spawn_reconciliation_quest_and_thaw(
        villagers=villagers,
        relationships=rels,
        conflicts=[],
        quests=quests,
        active_events=festival,
        day=5,
    )
    assert thawed == 1
    assert rels[0].affinity == -38  # Thawed +8 during festival!
    assert quest is not None
    assert "Broker Peace" in quest.title

    bulletins: list = []
    award = maybe_award_seasonal_craft_champion(
        villagers=villagers,
        market=market,
        bulletin_board=bulletins,
        day=10,
        game_minute=1100,
    )
    assert award is not None
    assert "Seasonal Craft Fair Champion (Day 10)" in award
    assert len(bulletins) == 1
    assert "Artisan of the Season" in bulletins[0].title
    # Idempotent on same day
    assert maybe_award_seasonal_craft_champion(
        villagers=villagers,
        market=market,
        bulletin_board=bulletins,
        day=10,
        game_minute=1140,
    ) is None
