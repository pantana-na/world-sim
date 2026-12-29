"""v2.30 unit & property-based tests: B1-B8 bug fixes, proportional guild pay, end-of-chain balance, and T1-T3 token opt."""

from __future__ import annotations

import json
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from agents.village_agent.agent import (
    ModelRuntimeConfig,
    VillageCognitiveClient,
    _dedupe_memory_lists,
    _format_world_context_block,
    parse_next_day_schedule_plan,
    parse_npc_conversation_script,
)
from world_sim.civic_dynamics import (
    classify_conflict_binding_policy,
    evaluate_trade_relationship_policy,
)
from world_sim.engine import VillageSimulation
from world_sim.living_world import CRAFT_INPUT_RECIPES, produce_villager_work_item, seed_villager_inventories
from world_sim.market_and_conflicts import (
    BASE_ITEM_PRICES,
    contribute_to_project,
    create_initial_market,
    maybe_npc_market_trade,
    recompute_market_prices,
    seed_villager_economy_and_wants,
    settle_villager_meal,
)
from world_sim.models import (
    ActivityType,
    CooperativeProject,
    VillageConflict,
    VillagerState,
    WeatherState,
    WeatherType,
    WorldContextBrief,
)
from world_sim.roster import create_initial_villagers


def _fresh() -> tuple[dict[str, VillagerState], Any]:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(vs)
    seed_villager_economy_and_wants(vs)
    mkt = create_initial_market(vs)
    return vs, mkt


def test_b1_b4_loan_dispute_not_village_wide_price_cap_and_shock_is_scoped() -> None:
    loan_c = VillageConflict(
        conflictId="c-loan",
        scope="EMERGENT",
        title="Overdue Loan Row: Bram & Priya",
        description="Bram demands repayment of an overdue 23g loan from Priya.",
        category="PRICING",
        sideALabel="Enforce Prompt Repayment",
        sideBLabel="Grant Hardship Grace",
        status="RESOLVED",
        winningSide="side_b",
        policyEffect="Majority passed 'Grant Hardship Grace' (5-4-1)",
        policyExpiresDay=60,
    )
    code, items, _ = classify_conflict_binding_policy(loan_c, "side_b", day=50)
    assert code == "COMPROMISE_MODERATE" and items == []

    # Even if a legacy resolved loan conflict already stored policyCode=PRICE_CAP with empty items, it must NOT clamp goods!
    legacy_loan = loan_c.model_copy(update={"policy_code": "PRICE_CAP", "policy_affected_items": []})
    ok, price, _ = evaluate_trade_relationship_policy(
        buyer_id="clara-baker",
        seller_id="bram-blacksmith",
        item_id="iron_hinges",
        base_unit_price=35,
        conflicts=[legacy_loan],
        relationships=[],
        day=52,
        base_item_price=BASE_ITEM_PRICES["iron_hinges"],
    )
    assert ok and price == 35

    # Named item PRICE_CAP still applies to that item only
    sourdough_cap = VillageConflict(
        conflictId="c-sd",
        scope="EMERGENT",
        title="Rosemary Sourdough Price-Spike Row",
        description="Cap sourdough prices",
        category="PRICING",
        sideALabel="Cap",
        sideBLabel="Free",
        status="RESOLVED",
        winningSide="side_a",
        policyCode="PRICE_CAP",
        policyEffect="Cap Rosemary Sourdough",
        policyAffectedItems=["rosemary_sourdough"],
        policyExpiresDay=60,
    )
    _, sd_price, _ = evaluate_trade_relationship_policy(
        buyer_id="bram-blacksmith",
        seller_id="clara-baker",
        item_id="rosemary_sourdough",
        base_unit_price=20,
        conflicts=[sourdough_cap],
        relationships=[],
        day=52,
        base_item_price=10,
    )
    assert sd_price == 12  # 1.20x base of 10

    # B4: OPEN_CONFLICT +25% shock only hits the disputed item, not unrelated items
    vs, mkt = _fresh()
    oc = VillageConflict(
        conflictId="c-oc",
        scope="EMERGENT",
        title="Rosemary Sourdough Price-Spike Row",
        description="Sourdough debate",
        category="PRICING",
        sideALabel="A",
        sideBLabel="B",
        status="ESCALATING",
        tension=95,
        isOpenConflict=True,
    )
    weather = WeatherState(condition=WeatherType.SUNNY, temperatureC=22, description="Sunny")
    recompute_market_prices(mkt, vs, weather, [], conflicts=[], player_gold=100)
    hinges_no_oc = mkt.prices["iron_hinges"].current_price
    sd_no_oc = mkt.prices["rosemary_sourdough"].current_price
    recompute_market_prices(mkt, vs, weather, [], conflicts=[oc], player_gold=100)
    assert mkt.prices["iron_hinges"].current_price == hinges_no_oc
    assert mkt.prices["rosemary_sourdough"].current_price > sd_no_oc


def test_b2_b3_non_producer_resale_guard_ping_pong_block_and_barter_cap() -> None:
    vs, mkt = _fresh()
    owen = vs["owen-librarian"]
    priya = vs["priya-potter"]
    for v in vs.values():
        v.inventory.clear()
        v.gold = 100
    # Priya holds only 2 oak_planks (not her signature, and it's her own input/repair item) -> blocked (needs >= 4)
    priya.inventory["oak_planks"] = 2
    owen.shop_condition = 30
    msg, _ = maybe_npc_market_trade(
        v1=priya, v2=owen, market=mkt, conflicts=[], relationships=[], day=5, game_minute=600
    )
    assert msg is None

    # With 4 oak_planks, resale succeeds once; immediate reverse resale Owen -> Priya within 24h is blocked
    priya.inventory["oak_planks"] = 4
    owen.inventory["oak_planks"] = 0
    msg2, _ = maybe_npc_market_trade(
        v1=priya, v2=owen, market=mkt, conflicts=[], relationships=[], day=5, game_minute=600
    )
    assert msg2 is not None and owen.inventory["oak_planks"] == 1
    owen.inventory["oak_planks"] = 5
    priya.inventory["oak_planks"] = 0
    priya.shop_condition = 30
    msg3, _ = maybe_npc_market_trade(
        v1=owen, v2=priya, market=mkt, conflicts=[], relationships=[], day=5, game_minute=720
    )
    assert msg3 is None

    # B3: Barter cap — Nora holds 3 glazed_lanterns (non-input durable for Nora) -> non-starving Priya skipped, starving allowed
    nora = vs["nora-innkeeper"]
    clara = vs["clara-baker"]
    nora.inventory = {"hearth_stew": 5, "glazed_lanterns": 3}
    clara.inventory = {}  # no alternate meal
    priya.inventory = {"glazed_lanterns": 5}
    priya.gold = 0
    priya.needs.hunger = 50
    res_skip = settle_villager_meal(
        villager=priya, villagers=vs, market=mkt, day=5, game_minute=780, relationships=[]
    )
    assert res_skip is not None and "scraps" in res_skip and nora.inventory["glazed_lanterns"] == 3

    priya.needs.hunger = 15  # starving -> barter allowed!
    res_starve = settle_villager_meal(
        villager=priya, villagers=vs, market=mkt, day=5, game_minute=800, relationships=[]
    )
    assert res_starve is not None and "bartered" in res_starve and nora.inventory["glazed_lanterns"] == 4


def test_rebalanced_recipes_and_proportional_guild_pay() -> None:
    # End-of-chain crafts now feed upstream recipes
    all_inputs = [i for rec in CRAFT_INPUT_RECIPES.values() for i in rec]
    assert all_inputs.count("starlight_almanac") >= 2
    assert all_inputs.count("glazed_lanterns") >= 3
    assert all_inputs.count("linen_cloaks") >= 2

    vs, mkt = _fresh()
    clara = vs["clara-baker"]
    clara.activity = ActivityType.WORKING
    clara.current_zone = clara.work_zone
    clara.inventory = {"rosemary_sourdough": 2, "wild_berries": 1, "glazed_lanterns": 5}
    meta: dict[str, Any] = {}
    produce_villager_work_item(clara, day=4, meta_out=meta)
    assert meta["consumedInput"] == "glazed_lanterns"  # picks highest-held input first!

    # Proportional guild completion pay when treasury >= 70 (16g pool)
    mkt.treasury_gold = 90
    proj = CooperativeProject(
        projectId="p-prop",
        title="Grand Bridge",
        description="Build",
        targetPoints=10,
        progressPoints=8,
        requiredItems=["oak_planks"],
        leadBuilderId="darius-carpenter",
        contributors=["Bram"],
        contributorPoints={"Bram": 6},
    )
    vs["darius-carpenter"].inventory["oak_planks"] = 3
    bram_before = vs["bram-blacksmith"].gold
    darius_before = vs["darius-carpenter"].gold
    new_g, _ = contribute_to_project(
        project=proj,
        contributor_id="darius-carpenter",
        contributor_gold=darius_before,
        contributor_inv=vs["darius-carpenter"].inventory,
        villagers=vs,
        relationships=[],
        active_events=[],
        bulletin_board=[],
        day=5,
        game_minute=600,
        item_id="oak_planks",
        market=mkt,
    )
    assert proj.status == "COMPLETED"
    # Bram 6 pts, Darius 2 pts -> 3:1 split of 16g pool -> Bram +12g, Darius +4g
    assert vs["bram-blacksmith"].gold - bram_before == 12
    assert vs["darius-carpenter"].gold - darius_before == 4
    assert new_g == darius_before + 4
    assert mkt.treasury_gold == 74


async def test_t1_t2_t3_script_dedupe_minimal_thinking_and_b8_live_chat_race(monkeypatch: Any) -> None:
    monkeypatch.delenv("THINKING_LEVEL_DIALOGUE", raising=False)
    monkeypatch.delenv("THINKING_LEVEL_PLANNER", raising=False)
    monkeypatch.delenv("THINKING_LEVEL_EVAL", raising=False)
    cfg = ModelRuntimeConfig.from_env()
    assert cfg.thinking_level == "MINIMAL"
    assert cfg.thinking_level_planner == "MINIMAL"
    assert cfg.thinking_level_eval == "LOW"
    assert cfg.timeout_sec == 18.0

    # B5: Memory dedupe strips 'Day N plan:' prefix
    core, rec = _dedupe_memory_lists(
        [{"summary": "Day 149: Yesterday's thin purse meant I needed to sell trout."}],
        [
            {"summary": "Day 150 plan: Yesterday's thin purse meant I needed to sell trout."},
            {"summary": "Chatted with Clara at Bakery."},
        ],
    )
    assert len(core) == 1 and len(rec) == 1 and "Clara" in rec[0]["summary"]

    # T2: Slim evaluate & planner blocks omit Anti-Repetition & Conversation Spark
    wctx = WorldContextBrief(
        weatherCondition="SUNNY",
        avoidTopics=["trout", "sourdough"],
        freshnessHook="Ask about berries",
        activeProjects=["Old Canopy (16/16 pts, COMPLETED)", "New Bridge (4/14 pts, ACTIVE)"],
    )
    ev_txt = _format_world_context_block(wctx, mode="evaluate")
    pl_txt = _format_world_context_block(wctx, mode="planner")
    assert "trout" not in ev_txt and "Ask about berries" not in ev_txt
    assert "Old Canopy" not in pl_txt and "New Bridge" in pl_txt

    # T2: Delta-only schedule plan accepted (overrides or empty blocks + reflection)
    delta_plan = parse_next_day_schedule_plan(json.dumps({"reflection": "Calm day.", "blocks": []}))
    assert delta_plan is not None and delta_plan.reflection == "Calm day." and delta_plan.blocks == []

    # T1 + B8: Engine uses single script call (3-5 natural turns) & does NOT clear a Live chat lock on finally
    seen_ops: list[str] = []

    def _fake_gen(_cfg: ModelRuntimeConfig, _sys: str, _usr: str) -> str:
        seen_ops.append(_cfg.thinking_level)
        if "Valid speakerIds" in _usr:
            return json.dumps(
                {
                    "turns": [
                        {"speakerId": "clara-baker", "text": "Morning Bram, hinges went up again."},
                        {"speakerId": "bram-blacksmith", "text": "Oak planks cost more too, Clara."},
                        {"speakerId": "clara-baker", "text": "Fair enough, let's settle at dusk."},
                    ]
                }
            )
        return json.dumps({"affinityDelta": 1})

    cog = VillageCognitiveClient(
        config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "MINIMAL", "p"),
        generate_fn=_fake_gen,
    )
    sim = VillageSimulation(cognitive_client=cog)

    # B6: Wealth ratio skipped when both < 25g
    sim.villagers["mateo-fisher"].gold = 3
    sim.villagers["priya-potter"].gold = 8
    ctx_poor = sim._build_world_context_locked(sim.villagers["mateo-fisher"], counterpart_id="priya-potter")
    assert "wealthier" not in (ctx_poor.relationship_summary or "")

    # Run 1-on-1 NPC chat -> 1 script call (3 turns) + 1 eval call = 2 calls total (not 5!)
    turns = await sim.run_npc_conversation("clara-baker", "bram-blacksmith")
    assert len(turns) == 3
    assert seen_ops == ["MINIMAL", "LOW"]

    # B8: Entry guard refuses to steal villager already in a Live chat
    sim.villagers["clara-baker"].active_conversation_id = "live-conv-123"
    stolen = await sim._run_multi_npc_conversation(["clara-baker", "bram-blacksmith"], turns=4)
    assert stolen == []
    assert sim.villagers["clara-baker"].active_conversation_id == "live-conv-123"
    sim.villagers["clara-baker"].active_conversation_id = None

    # B8: Mid-flight Live chat takeover — finally block must NOT clear the newer Live chat lock
    orig_fn = cog.generate_npc_conversation_script

    async def _takeover_script(**kwargs: Any) -> list[tuple[str, str]] | None:
        sim.villagers["clara-baker"].active_conversation_id = "live-midflight-999"
        return await orig_fn(**kwargs)

    monkeypatch.setattr(cog, "generate_npc_conversation_script", _takeover_script)
    await sim._run_multi_npc_conversation(["clara-baker", "bram-blacksmith"], turns=4)
    assert sim.villagers["clara-baker"].active_conversation_id == "live-midflight-999"
    assert sim.villagers["bram-blacksmith"].active_conversation_id is None
    sim.villagers["clara-baker"].active_conversation_id = None


@settings(max_examples=30)
@given(n_turns=st.integers(min_value=1, max_value=8))
def test_pbt_parse_npc_conversation_script_bounds(n_turns: int) -> None:
    vs = create_initial_villagers()[:2]
    payload = {
        "turns": [
            {"speakerId": vs[i % 2].id, "text": f"Hello neighbor, line number {i}."}
            for i in range(n_turns)
        ]
    }
    parsed = parse_npc_conversation_script(json.dumps(payload), vs, min_turns=3, max_turns=5)
    if n_turns < 3:
        assert parsed is None
    else:
        assert parsed is not None
        assert 3 <= len(parsed) <= 5
        assert all(parsed[i][0] != parsed[i + 1][0] for i in range(len(parsed) - 1))
