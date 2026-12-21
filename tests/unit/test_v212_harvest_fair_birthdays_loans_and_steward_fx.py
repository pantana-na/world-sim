"""v2.12 Unit Tests: Active Steward Policies & Meal Craft XP, Day 7 Harvest Fair Champions,
Villager Celebration Days & Organic Gifts, and Cooperative Zero-Interest Community Micro-Loans."""

from __future__ import annotations

from world_sim.engine import VillageSimulation
from world_sim.living_world import adjust_relationship
from world_sim.market_and_conflicts import (
    maybe_celebrate_villager_birthday,
    maybe_issue_or_repay_community_loan,
    recompute_market_prices,
    run_seasonal_harvest_fair,
    settle_villager_meal,
)
from world_sim.models import ZoneId
from world_sim.repository import SqliteWorldRepository


def test_meal_craft_xp_and_active_steward_policies() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    clara = sim.villagers["clara-baker"]
    owen = sim.villagers["owen-librarian"]
    clara.craft_xp = 0
    clara.inventory["rosemary_sourdough"] = 4
    owen.inventory = {}
    owen.gold = 90
    owen.current_zone = ZoneId.BAKERY

    # BUG-V211-01 & BUG-V212-01: MEAL sales award +1 base XP (no Steward doubling on routine meals!)
    settle_villager_meal(
        villager=owen,
        villagers=sim.villagers,
        market=sim.market,
        day=6,
        game_minute=720,
        steward_policy_code="ARTISAN_APPRENTICE_GRANT",
    )
    assert clara.craft_xp == 1

    # FAIR_TRADE_REBATE moderates market prices cleanly within [minPrice, maxPrice]
    recompute_market_prices(sim.market, sim.villagers, sim.weather, sim.active_events)
    normal_sum = sum(p.current_price for p in sim.market.prices.values())
    recompute_market_prices(
        sim.market,
        sim.villagers,
        sim.weather,
        sim.active_events,
        steward_policy_code="FAIR_TRADE_REBATE",
    )
    rebate_sum = sum(p.current_price for p in sim.market.prices.values())
    assert rebate_sum <= normal_sum


def test_day7_harvest_fair_birthdays_and_community_loans() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    # 1. Day 7 Harvest Fair crowns Culinary & Artisan Champions
    sim.villagers["clara-baker"].craft_xp = 22
    sim.villagers["bram-blacksmith"].craft_xp = 25
    fair = run_seasonal_harvest_fair(
        villagers=sim.villagers,
        active_events=sim.active_events,
        bulletin_board=sim.bulletin_board,
        day=7,
        game_minute=840,
    )
    assert fair.culinary_champion_id == "clara-baker"
    assert fair.artisan_champion_id == "bram-blacksmith"
    assert any("Harvest Fair" in e.title for e in sim.active_events)
    assert any("Harvest Fair Champions" in b.title for b in sim.bulletin_board)

    # 2. Villager Celebration Day (Day 2 = Clara) triggers organic friend gift & Town Board wish
    sim.villagers["tariq-farmer"].inventory["wild_berries"] = 4
    bday_msg = maybe_celebrate_villager_birthday(
        villagers=sim.villagers,
        relationships=sim.relationships,
        bulletin_board=sim.bulletin_board,
        day=2,
        game_minute=600,
    )
    assert bday_msg is not None and "Clara" in bday_msg
    assert any("Happy Celebration Day, Clara!" in b.title for b in sim.bulletin_board)
    # Second call on same day is idempotent (<= 1 per day)
    assert (
        maybe_celebrate_villager_birthday(
            villagers=sim.villagers,
            relationships=sim.relationships,
            bulletin_board=sim.bulletin_board,
            day=2,
            game_minute=720,
        )
        is None
    )

    # 3. Community Micro-Loans issue 20g when borrower < 35g & lender >= 115g, and auto-repay at >= 85g!
    owen = sim.villagers["owen-librarian"]
    mei = sim.villagers["mei-herbalist"]
    owen.gold = 20
    mei.gold = 130
    adjust_relationship(sim.relationships, "owen-librarian", "mei-herbalist", delta_affinity=30, delta_trust=20)
    total_before = sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values())

    issue_msg = maybe_issue_or_repay_community_loan(
        villagers=sim.villagers,
        relationships=sim.relationships,
        loans=sim.community_loans,
        day=4,
    )
    assert issue_msg is not None and "community loan" in issue_msg
    assert len(sim.community_loans) == 1 and sim.community_loans[0].status == "ACTIVE"
    assert owen.gold == 40
    assert any("community loan" in g for g in owen.known_gossip)
    assert any("community loan" in g for g in mei.known_gossip)
    assert sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values()) == total_before

    # Auto-repay once Owen earns >= 85g
    owen.gold = 95
    total_before_repay = sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values())
    repay_msg = maybe_issue_or_repay_community_loan(
        villagers=sim.villagers,
        relationships=sim.relationships,
        loans=sim.community_loans,
        day=6,
    )
    assert repay_msg is not None and "repaid" in repay_msg
    assert sim.community_loans[0].status == "REPAID"
    assert any("repaid" in g for g in mei.known_gossip)
    assert owen.gold == 75
    assert sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values()) == total_before_repay


def test_bug_v212_02_archive_never_evicts_major_conflicts() -> None:
    from world_sim.market_and_conflicts import archive_stale_emergent_conflicts
    from world_sim.models import VillageConflict

    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    assert len([c for c in sim.conflicts if c.scope == "MAJOR"]) == 3
    for i in range(5):
        sim.conflicts.append(
            VillageConflict(
                conflictId=f"em-extra-{i}",
                scope="EMERGENT",
                title=f"Emergent Row {i}",
                description="Test emergent row.",
                category="PRICING",
                sideALabel="A",
                sideBLabel="B",
                sideAIds=["clara-baker"],
                sideBIds=["bram-blacksmith"],
                tension=55,
                status="ACTIVE",
                createdDay=5,
            )
        )
    archived = archive_stale_emergent_conflicts(sim.conflicts, current_day=8)
    majors = [c for c in archived if c.scope == "MAJOR"]
    emergents = [c for c in archived if c.scope == "EMERGENT"]
    assert len(majors) == 3
    assert len(emergents) == 3


def test_bug_tts_01_pure_verbatim_text_sent_without_instruction_prefix() -> None:
    import asyncio

    from world_sim.tts import GeminiTtsService, wrap_pcm16_as_wav

    captured_prompts: list[str] = []

    def fake_synth(_proj: str, _loc: str, _mdl: str, _voice: str, prompt: str) -> bytes:
        captured_prompts.append(prompt)
        return wrap_pcm16_as_wav(b"\x00\x01" * 100)

    svc = GeminiTtsService(project="test-proj", synthesize_fn=fake_synth)
    speech = asyncio.run(
        svc.synthesize(
            speaker_id="player",
            text="Good morning Clara, how is the bread baking?",
            mood="warm",
        )
    )
    assert speech.voice_name == "Orus"
    assert len(captured_prompts) == 1
    assert captured_prompts[0] == "Good morning Clara, how is the bread baking?"
    assert "speak aloud" not in captured_prompts[0].lower()
    assert "warm tone" not in captured_prompts[0].lower()


def test_bug_v2121_01_active_loan_pinned_in_world_context_and_v2121_02_sleep_hunger_floor() -> None:
    from world_sim.models import ActivityType, CommunityLoan

    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    tariq = sim.villagers["tariq-farmer"]
    tariq.known_gossip = [f"Unrelated village rumor {i}" for i in range(8)]
    sim.community_loans = [
        CommunityLoan(
            loanId="loan-pin-1",
            lenderId="bram-blacksmith",
            borrowerId="tariq-farmer",
            amountGold=20,
            issuedDay=3,
            status="ACTIVE",
        )
    ]
    ctx = sim._build_world_context_locked(tariq, counterpart_id="player")
    assert any("20g zero-interest community loan from Bram" in g for g in ctx.known_gossip)

    # BUG-V2121-02: Entering SLEEPING at hunger=0 gets midnight-snack floor so nobody sleeps all night at 0
    bram = sim.villagers["bram-blacksmith"]
    bram.activity = ActivityType.SLEEPING
    bram.needs.hunger = 0
    sim.game_minute = 60  # 01:00 AM sleeping
    sim.step_deterministic(ticks=1, persist=False)
    assert bram.needs.hunger >= 25


def test_bug_tts_01_pure_verbatim_text_sent_without_instruction_prefix() -> None:
    import asyncio
    from world_sim.tts import GeminiTtsService, wrap_pcm16_as_wav

    captured_prompts: list[str] = []

    def fake_synth(_proj: str, _loc: str, _mdl: str, _voice: str, prompt: str) -> bytes:
        captured_prompts.append(prompt)
        return wrap_pcm16_as_wav(b"\x00\x01" * 100)

    svc = GeminiTtsService(project="test-proj", synthesize_fn=fake_synth)
    speech = asyncio.run(
        svc.synthesize(
            speaker_id="player",
            text="Good morning Clara, how is the bread baking?",
            mood="warm",
        )
    )
    assert speech.voice_name == "Orus"
    assert len(captured_prompts) == 1
    assert captured_prompts[0] == "Good morning Clara, how is the bread baking?"
    assert "speak aloud" not in captured_prompts[0].lower()
    assert "warm tone" not in captured_prompts[0].lower()


def test_bug_v2121_01_active_loan_pinned_in_world_context_and_v2121_02_sleep_hunger_floor() -> None:
    from world_sim.models import ActivityType, CommunityLoan

    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    tariq = sim.villagers["tariq-farmer"]
    tariq.known_gossip = [f"Unrelated village rumor {i}" for i in range(8)]
    sim.community_loans = [
        CommunityLoan(
            loanId="loan-pin-1",
            lenderId="bram-blacksmith",
            borrowerId="tariq-farmer",
            amountGold=20,
            issuedDay=3,
            status="ACTIVE",
        )
    ]
    ctx = sim._build_world_context_locked(tariq, counterpart_id="player")
    assert any("20g zero-interest community loan from Bram" in g for g in ctx.known_gossip)

    # BUG-V2121-02: Entering SLEEPING at hunger=0 gets midnight-snack floor so nobody sleeps all night at 0
    bram = sim.villagers["bram-blacksmith"]
    bram.activity = ActivityType.SLEEPING
    bram.needs.hunger = 0
    sim.game_minute = 60  # 01:00 AM sleeping
    sim.step_deterministic(ticks=1, persist=False)
    assert bram.needs.hunger >= 25
