"""v2.2 Money-Based Market Economy & 2-Tier (CORE/MAJOR + EMERGENT) Conflicts and Personal Wants Engine."""

from __future__ import annotations

import uuid
from typing import Any

from world_sim.living_world import (
    ITEM_BY_ID,
    ITEM_CATALOG,
    MAX_VILLAGER_ITEM_STOCK,
    VILLAGER_SIGNATURE_ITEM,
    adjust_directed_relationship,
    adjust_relationship,
    apply_valence_boost,
    clamp_need,
    friendly_entity_name,
    get_directed_affinity,
    lookup_directed_affinity,
    lookup_directed_trust,
    reveal_directed_grudge,
    truncate_clean,
)
from world_sim.models import (
    AlliancePact,
    BulletinPost,
    CommunityLoan,
    ConflictProposal,
    CooperativeProject,
    GoalUpdate,
    HarvestFairResult,
    MarketPriceEntry,
    MarketState,
    PlayerAvatarState,
    RelationshipEdge,
    StanceShift,
    TradeTransaction,
    VillageConflict,
    VillageQuest,
    VillagerState,
    VillagerWant,
    WeatherState,
    WeatherType,
    WorldEvent,
    ZoneId,
)


def award_craft_xp(villager: VillagerState, delta_xp: int = 1) -> str:
    """v2.12 BUG-V212-01 / v2.25: Calibrated mastery curve (JOURNEYMAN>=8, MASTER>=20, GRANDMASTER>=40) + seasonal XP."""
    if delta_xp > 0:
        villager.craft_xp = max(0, villager.craft_xp + delta_xp)
        villager.season_craft_xp = max(0, villager.season_craft_xp + delta_xp)
    xp = villager.craft_xp
    if xp >= 40:
        villager.craft_mastery_tier = "GRANDMASTER"
    elif xp >= 20:
        villager.craft_mastery_tier = "MASTER"
    elif xp >= 8:
        villager.craft_mastery_tier = "JOURNEYMAN"
    else:
        villager.craft_mastery_tier = "APPRENTICE"
    return villager.craft_mastery_tier

BASE_ITEM_PRICES: dict[str, int] = {
    "wild_berries": 8,
    "rosemary_sourdough": 10,
    "river_trout": 11,
    "chamomile_tea": 12,
    "hearth_stew": 14,
    "oak_planks": 16,
    "starlight_almanac": 18,
    "glazed_lanterns": 18,
    "linen_cloaks": 20,
    "iron_hinges": 22,
}

STARTING_VILLAGER_GOLD: dict[str, int] = {
    "clara-baker": 95,
    "bram-blacksmith": 110,
    "mei-herbalist": 85,
    "owen-librarian": 90,
    "tariq-farmer": 80,
    "nora-innkeeper": 105,
    "darius-carpenter": 95,
    "elena-tailor": 90,
    "mateo-fisher": 85,
    "priya-potter": 90,
}

CORE_INTERESTS_BY_VILLAGER: dict[str, list[str]] = {
    "clara-baker": [
        "Grow Sunlit Bakery revenue through lively Town Square commerce",
        "Secure reliable, affordable Wild Meadow Berries for honey tarts",
    ],
    "bram-blacksmith": [
        "Protect skilled craftsmanship pricing for Forged Iron Hinges",
        "Keep Ember Forge operating efficiently on independent hours",
    ],
    "mei-herbalist": [
        "Preserve Whispering Park's quiet air and wild flora from smoke & crowds",
        "Sustain Dewdrop Apothecary through herbal tea trade",
    ],
    "owen-librarian": [
        "Protect quiet reading hours and historical heritage at Starlight Library",
        "Ensure village disputes and rumors are settled with verified facts",
    ],
    "tariq-farmer": [
        "Earn fair harvest profit margins for Wild Meadow Berries",
        "Keep farm tools and gates repaired without paying inflated forge prices",
    ],
    "nora-innkeeper": [
        "Keep Lantern Inn bustling with evening markets and hearty hearth stew",
        "Maintain steady pantry supplies of berries and bread at fair prices",
    ],
    "darius-carpenter": [
        "Secure sustainable timber supply and fair contracts for bridge & stall carpentry",
        "Expand Timber Mill output with sturdy iron fittings and river access",
    ],
    "elena-tailor": [
        "Champion bustling Town Square artisan fairs for woven linen cloaks",
        "Source vibrant botanical herbs and clay lanterns for Loom House displays",
    ],
    "mateo-fisher": [
        "Keep Willow Creek clear of mill sawdust and kiln runoff to protect trout runs",
        "Earn steady coin supplying fresh smoked river trout to village kitchens",
    ],
    "priya-potter": [
        "Expand evening lantern festivals showcasing Clay Kiln stoneware",
        "Keep river clay harvesting free of steep creekside fees",
    ],
}


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def seed_villager_economy_and_wants(villagers: dict[str, VillagerState], day: int = 1) -> None:
    """Initialize starting coin wallets, persistent `CORE` interests, and initial `CORE` objectives."""
    core_wants: dict[str, list[VillagerWant]] = {
        "clara-baker": [
            VillagerWant(
                wantId="want-core-clara-wealth",
                tier="CORE",
                title="Save 135g to expand Sunlit Bakery's ovens",
                category="WEALTH",
                targetGold=135,
                priority=4,
                satisfaction=65,
                createdDay=day,
            ),
            VillagerWant(
                wantId="want-core-clara-supply",
                tier="CORE",
                title="Keep fresh Wild Meadow Berries stocked for tarts",
                category="SUPPLY",
                targetItemId="wild_berries",
                priority=4,
                satisfaction=55,
                createdDay=day,
            ),
        ],
        "bram-blacksmith": [
            VillagerWant(
                wantId="want-core-bram-wealth",
                tier="CORE",
                title="Save 150g by holding firm on ironwork value",
                category="WEALTH",
                targetGold=150,
                priority=4,
                satisfaction=70,
                createdDay=day,
            ),
            VillagerWant(
                wantId="want-core-bram-craft",
                tier="CORE",
                title="Keep Ember Forge stocked with Forged Iron Hinges",
                category="CRAFT",
                targetItemId="iron_hinges",
                priority=3,
                satisfaction=75,
                createdDay=day,
            ),
        ],
        "mei-herbalist": [
            VillagerWant(
                wantId="want-core-mei-peace",
                tier="CORE",
                title="Keep Whispering Park quiet and free of forge soot",
                category="PEACE",
                priority=5,
                satisfaction=55,
                createdDay=day,
            ),
            VillagerWant(
                wantId="want-core-mei-wealth",
                tier="CORE",
                title="Save 120g for rare botanical seeds & drying racks",
                category="WEALTH",
                targetGold=120,
                priority=3,
                satisfaction=65,
                createdDay=day,
            ),
        ],
        "owen-librarian": [
            VillagerWant(
                wantId="want-core-owen-peace",
                tier="CORE",
                title="Preserve quiet study hours and Willowbrook heritage",
                category="PEACE",
                priority=5,
                satisfaction=60,
                createdDay=day,
            ),
            VillagerWant(
                wantId="want-core-owen-wealth",
                tier="CORE",
                title="Save 125g to bind new Starlight Almanacs",
                category="WEALTH",
                targetGold=125,
                priority=3,
                satisfaction=68,
                createdDay=day,
            ),
        ],
        "tariq-farmer": [
            VillagerWant(
                wantId="want-core-tariq-wealth",
                tier="CORE",
                title="Save 130g from strong berry harvest sales",
                category="WEALTH",
                targetGold=130,
                priority=4,
                satisfaction=60,
                createdDay=day,
            ),
            VillagerWant(
                wantId="want-core-tariq-supply",
                tier="CORE",
                title="Acquire sturdy Iron Hinges for farm gates at a fair price",
                category="SUPPLY",
                targetItemId="iron_hinges",
                priority=4,
                satisfaction=45,
                createdDay=day,
            ),
        ],
        "nora-innkeeper": [
            VillagerWant(
                wantId="want-core-nora-wealth",
                tier="CORE",
                title="Save 145g through busy Lantern Inn dining nights",
                category="WEALTH",
                targetGold=145,
                priority=4,
                satisfaction=68,
                createdDay=day,
            ),
            VillagerWant(
                wantId="want-core-nora-supply",
                tier="CORE",
                title="Keep Inn pantry stocked with berries & sourdough",
                category="SUPPLY",
                targetItemId="wild_berries",
                priority=4,
                satisfaction=55,
                createdDay=day,
            ),
        ],
        "darius-carpenter": [
            VillagerWant(
                wantId="want-core-darius-wealth",
                tier="CORE",
                title="Save 150g to expand Timber Mill planing benches",
                category="WEALTH",
                targetGold=150,
                priority=4,
                satisfaction=62,
                createdDay=day,
            ),
            VillagerWant(
                wantId="want-core-darius-supply",
                tier="CORE",
                title="Keep Seasoned Oak Planks stocked for village repairs",
                category="CRAFT",
                targetItemId="oak_planks",
                priority=3,
                satisfaction=68,
                createdDay=day,
            ),
        ],
        "elena-tailor": [
            VillagerWant(
                wantId="want-core-elena-wealth",
                tier="CORE",
                title="Save 140g for fine silk-linen loom upgrades",
                category="WEALTH",
                targetGold=140,
                priority=4,
                satisfaction=64,
                createdDay=day,
            ),
            VillagerWant(
                wantId="want-core-elena-supply",
                tier="CORE",
                title="Keep Loom House stocked with Woven Linen Cloaks",
                category="CRAFT",
                targetItemId="linen_cloaks",
                priority=3,
                satisfaction=65,
                createdDay=day,
            ),
        ],
        "mateo-fisher": [
            VillagerWant(
                wantId="want-core-mateo-wealth",
                tier="CORE",
                title="Save 135g to build a cedar river skiff",
                category="WEALTH",
                targetGold=135,
                priority=4,
                satisfaction=60,
                createdDay=day,
            ),
            VillagerWant(
                wantId="want-core-mateo-peace",
                tier="CORE",
                title="Keep Willow Creek waters clean and rich with trout",
                category="PEACE",
                priority=4,
                satisfaction=62,
                createdDay=day,
            ),
        ],
        "priya-potter": [
            VillagerWant(
                wantId="want-core-priya-wealth",
                tier="CORE",
                title="Save 140g for a double-chamber glaze kiln",
                category="WEALTH",
                targetGold=140,
                priority=4,
                satisfaction=63,
                createdDay=day,
            ),
            VillagerWant(
                wantId="want-core-priya-supply",
                tier="CORE",
                title="Keep Clay Kiln stocked with Glazed Clay Lanterns",
                category="CRAFT",
                targetItemId="glazed_lanterns",
                priority=3,
                satisfaction=66,
                createdDay=day,
            ),
        ],
    }
    for vid, v in villagers.items():
        if v.gold == 80 and vid in STARTING_VILLAGER_GOLD:
            v.gold = STARTING_VILLAGER_GOLD[vid]
        if not v.core_interests and vid in CORE_INTERESTS_BY_VILLAGER:
            v.core_interests = list(CORE_INTERESTS_BY_VILLAGER[vid])
        if not v.wants and vid in core_wants:
            v.wants = [w.model_copy(deep=True) for w in core_wants[vid]]


INITIAL_TREASURY_GOLD = 20
INITIAL_WORLD_GOLD = 1045  # 925g villagers + 100g Rowan + 20g starting Village Treasury
GOLD_SUPPLY_SOFT_FLOOR = 800
GOLD_SUPPLY_SOFT_CAP = 2200
_CARAVAN_EXPORT_ITEMS: tuple[str, ...] = (
    "iron_hinges",
    "linen_cloaks",
    "glazed_lanterns",
    "oak_planks",
    "starlight_almanac",
    "chamomile_tea",
    "river_trout",
)


def compute_total_money_supply(
    villagers: dict[str, VillagerState],
    player_gold: int,
    market: MarketState,
) -> int:
    """Return total M1 gold: all villager wallets + Rowan + Village Treasury."""
    return sum(v.gold for v in villagers.values()) + max(0, int(player_gold)) + market.treasury_gold


def verify_gold_ledger_invariant(
    villagers: dict[str, VillagerState],
    player_gold: int,
    market: MarketState,
    *,
    initial_gold: int = INITIAL_WORLD_GOLD,
) -> tuple[bool, int, int]:
    """Return (matches, actual_m1, expected_m1) checking exact semi-open gold conservation."""
    actual = compute_total_money_supply(villagers, player_gold, market)
    expected = initial_gold + market.total_external_exports_gold - market.total_external_sinks_gold
    return actual == expected, actual, expected


def create_initial_market(villagers: dict[str, VillagerState]) -> MarketState:
    prices: dict[str, MarketPriceEntry] = {}
    for spec in ITEM_CATALOG:
        base = BASE_ITEM_PRICES.get(spec.item_id, 10)
        supply = sum(v.inventory.get(spec.item_id, 0) for v in villagers.values())
        prices[spec.item_id] = MarketPriceEntry(
            itemId=spec.item_id,
            basePrice=base,
            currentPrice=base,
            minPrice=max(2, round(base * 0.5)),
            maxPrice=max(base + 4, round(base * 2.5)),
            villageSupply=supply,
            recentDemand=0,
            trend="STABLE",
        )
    return MarketState(
        prices=prices,
        tradeLedger=[],
        totalVolumeGold=0,
        inflationIndex=1.0,
        treasuryGold=INITIAL_TREASURY_GOLD,
        totalExternalExportsGold=0,
        totalExternalSinksGold=0,
        totalMoneySupplyGold=INITIAL_WORLD_GOLD,
    )


def recompute_market_prices(
    market: MarketState,
    villagers: dict[str, VillagerState],
    weather: WeatherState,
    active_events: list[WorldEvent],
    conflicts: list[VillageConflict] | None = None,
    steward_policy_code: str | None = None,
    player_gold: int = 100,
) -> None:
    """Deterministically recompute dynamic supply-and-demand quotes clamped to [minPrice, maxPrice]."""
    has_active_festival = any(e.active and e.kind in ("FESTIVAL", "MERCHANT") for e in active_events)
    is_stormy = weather.condition in (WeatherType.RAIN, WeatherType.THUNDERSTORM)
    open_conflicts = [
        c for c in (conflicts or []) if c.status == "ESCALATING" and c.tension >= 90
    ]
    # v2.16: Gentle monetary coupling (1.00x at 1,025g baseline, 0.85x..1.30x across bounded M1 band).
    m1 = compute_total_money_supply(villagers, player_gold, market)
    market.total_money_supply_gold = m1
    monetary_mult = max(0.85, min(1.30, 1.0 + ((m1 - INITIAL_WORLD_GOLD) / float(INITIAL_WORLD_GOLD)) * 0.20))

    ratios: list[float] = []
    for spec in ITEM_CATALOG:
        iid = spec.item_id
        entry = market.prices.get(iid)
        base = BASE_ITEM_PRICES.get(iid, 10)
        if entry is None:
            entry = MarketPriceEntry(
                itemId=iid,
                basePrice=base,
                currentPrice=base,
                minPrice=max(2, round(base * 0.5)),
                maxPrice=max(base + 4, round(base * 2.5)),
            )
            market.prices[iid] = entry

        supply = sum(v.inventory.get(iid, 0) for v in villagers.values())
        prev_price = entry.current_price
        entry.village_supply = supply

        # Scarcity factor: ideal village stock around ~6 units; scarce (<4) drives price up, glut (>14) drives down
        mult = 1.0
        if supply <= 2:
            mult += 0.45
        elif supply <= 4:
            mult += 0.22
        elif supply >= 16:
            mult -= 0.25
        elif supply >= 11:
            mult -= 0.12

        # Demand pressure from recent transactions
        mult += min(0.45, entry.recent_demand * 0.08)

        # Weather & event shocks
        if is_stormy and iid in ("chamomile_tea", "hearth_stew", "wild_berries"):
            mult += 0.18
        if has_active_festival and iid in ("rosemary_sourdough", "hearth_stew", "chamomile_tea"):
            mult += 0.15
        # v2.4 OPEN_CONFLICT (+25% Crisis Supply Shock on disputed goods!)
        for oc in open_conflicts:
            if oc.category in ("PRICING", "RESOURCE"):
                low_title = f"{oc.title} {oc.description}".lower()
                if spec.name.lower() in low_title or iid.replace("_", " ") in low_title or oc.category == "PRICING":
                    mult += 0.25
                    break

        # v2.12 BUG-V211-01: Active Steward FAIR_TRADE_REBATE gently moderates market inflation (-5%)!
        if steward_policy_code == "FAIR_TRADE_REBATE":
            mult *= 0.95

        mult *= monetary_mult
        raw_price = int(round(entry.base_price * mult))
        new_price = max(entry.min_price, min(entry.max_price, raw_price))
        entry.current_price = new_price
        if new_price > prev_price:
            entry.trend = "RISING"
        elif new_price < prev_price:
            entry.trend = "FALLING"
        else:
            entry.trend = "STABLE"
        ratios.append(new_price / entry.base_price)

    if ratios:
        market.inflation_index = round(max(0.5, min(2.5, sum(ratios) / len(ratios))), 2)


def decay_market_demand(market: MarketState) -> None:
    """Gentle daily decay on rolling demand counters at midnight so prices normalize over time."""
    for entry in market.prices.values():
        entry.recent_demand = max(0, entry.recent_demand // 2)


def execute_coin_trade(
    *,
    market: MarketState,
    buyer_id: str,
    buyer_gold: int,
    buyer_inv: dict[str, int],
    seller_id: str,
    seller_gold: int,
    seller_inv: dict[str, int],
    item_id: str,
    quantity: int,
    day: int,
    game_minute: int,
    kind: str,
    note: str | None = None,
    unit_price_override: int | None = None,
    enforce_buyer_stock_cap: bool = False,
) -> tuple[int, int, TradeTransaction]:
    """Execute a strictly conserved coin-for-goods transaction (`gold >= 0`, `inventory >= 0`)."""
    if item_id not in ITEM_BY_ID:
        raise ValueError(f"Unknown itemId: {item_id}")
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    avail = seller_inv.get(item_id, 0)
    if avail < quantity:
        raise ValueError(f"Seller only has {avail} {ITEM_BY_ID[item_id].name}")
    if enforce_buyer_stock_cap and (buyer_inv.get(item_id, 0) + quantity) > MAX_VILLAGER_ITEM_STOCK:
        raise ValueError("Buyer inventory stock cap reached")

    price_entry = market.prices.get(item_id)
    unit_price = unit_price_override or (
        price_entry.current_price if price_entry is not None else BASE_ITEM_PRICES.get(item_id, 10)
    )
    total_gold = unit_price * quantity
    if buyer_gold < total_gold:
        raise ValueError(f"Insufficient gold: need {total_gold}g, have {buyer_gold}g")

    # Mutate stock & balances atomically (strict conservation!)
    seller_inv[item_id] = avail - quantity
    if seller_inv[item_id] <= 0:
        del seller_inv[item_id]
    buyer_inv[item_id] = buyer_inv.get(item_id, 0) + quantity

    new_buyer_gold = buyer_gold - total_gold
    new_seller_gold = seller_gold + total_gold

    if price_entry is not None:
        price_entry.recent_demand = min(20, price_entry.recent_demand + quantity)

    tx = TradeTransaction(
        txId=_new_id("tx"),
        day=day,
        gameMinute=game_minute,
        buyerId=buyer_id,
        sellerId=seller_id,
        itemId=item_id,
        quantity=quantity,
        unitPrice=unit_price,
        totalGold=total_gold,
        kind=kind,  # type: ignore[arg-type]
        note=note[:180] if note else None,
    )
    market.trade_ledger = [*market.trade_ledger, tx][-40:]
    market.total_volume_gold += total_gold
    return new_buyer_gold, new_seller_gold, tx


MAX_SECONDARY_STOCK = 3
DISCRETIONARY_CASH_RESERVE = 35
FOOD_ITEM_IDS: frozenset[str] = frozenset({"hearth_stew", "rosemary_sourdough", "wild_berries", "river_trout"})


def maybe_npc_market_trade(
    *,
    v1: VillagerState,
    v2: VillagerState,
    market: MarketState,
    conflicts: list[VillageConflict],
    relationships: list[RelationshipEdge],
    day: int,
    game_minute: int,
    alliances: list[AlliancePact] | None = None,
    steward_policy_code: str | None = None,
    champion_ids: set[str] | None = None,
) -> tuple[str | None, bool]:
    """Attempt a real money-based NPC-to-NPC purchase; returns (narrative_note, had_price_friction).

    v2.3 realism rules:
    - Sellers prioritize their signature craft item first (so Nora's Hearth Stew & Owen's Almanacs move!).
    - Buyers cap secondary (non-signature) goods at `MAX_SECONDARY_STOCK` (3) and keep a 35g discretionary
      cash-reserve floor (waived for food when hungry `<= 45`), preventing cash-drain hoarding spirals.
    """
    champs = champion_ids or set()
    pair_order = sorted(((v1, v2), (v2, v1)), key=lambda pair: 0 if pair[0].id in champs else 1)
    for seller, buyer in pair_order:
        from world_sim.civic_dynamics import evaluate_trade_relationship_policy, has_active_policy

        sig_item = VILLAGER_SIGNATURE_ITEM.get(seller.id)
        offered_items = sorted(
            list(seller.inventory.items()),
            key=lambda kv: (0 if kv[0] == sig_item else 1, -kv[1]),
        )
        for item_id, qty in offered_items:
            if qty < 2:
                continue
            spec = ITEM_BY_ID.get(item_id)
            if spec is None or buyer.id not in spec.preferred_by:
                continue
            buyer_sig = VILLAGER_SIGNATURE_ITEM.get(buyer.id)
            # v2.6: Allow Lantern Inn (Nora) to buy kitchen ingredients (berries, trout, bread) up to pantry cap 6
            # when holding surplus cash (>= 110g) so 10-villager dinner revenue circulates back to food producers!
            is_inn_pantry_restock = (
                buyer.id == "nora-innkeeper"
                and buyer.gold >= 110
                and item_id in ("wild_berries", "river_trout", "rosemary_sourdough")
            )
            stock_cap = (
                MAX_VILLAGER_ITEM_STOCK
                if item_id == buyer_sig
                else (6 if is_inn_pantry_restock else MAX_SECONDARY_STOCK)
            )
            if buyer.inventory.get(item_id, 0) >= stock_cap:
                continue
            price_entry = market.prices.get(item_id)
            raw_unit_price = price_entry.current_price if price_entry else BASE_ITEM_PRICES.get(item_id, 10)
            base_price = price_entry.base_price if price_entry else BASE_ITEM_PRICES.get(item_id, 10)

            allowed, unit_price, policy_reason = evaluate_trade_relationship_policy(
                buyer_id=buyer.id,
                seller_id=seller.id,
                item_id=item_id,
                base_unit_price=raw_unit_price,
                conflicts=conflicts,
                relationships=relationships,
                is_player_trade=False,
                alliances=alliances,
                day=day,
            )
            if not allowed:
                # v2.21: Overt trade boycott/embargo reveals seller's hostility and stings buyer -> seller!
                reveal_directed_grudge(relationships, seller.id, buyer.id)
                adjust_directed_relationship(
                    relationships,
                    buyer.id,
                    seller.id,
                    delta_affinity=-3,
                    delta_trust=-2,
                    gossip=f"{seller.name} refused to trade {spec.name} with me",
                    count_interaction=False,
                )
                buyer.emotion_valence = max(-100, buyer.emotion_valence - 4)
                return policy_reason or f"{seller.name} boycotted {buyer.name}.", True

            # v2.10: Coalition allies get -10% solidarity discount; Master/Grandmaster artisans earn +1g/+2g premium!
            is_coalition_ally = any(
                buyer.id in p.member_ids and seller.id in p.member_ids for p in (alliances or [])
            )
            if is_coalition_ally:
                unit_price = max(2, int(round(unit_price * 0.90)))
            elif seller.craft_mastery_tier == "GRANDMASTER":
                unit_price = min(unit_price + 2, int(round(base_price * 2.5)))
            elif seller.craft_mastery_tier == "MASTER":
                unit_price = min(unit_price + 1, int(round(base_price * 2.5)))
            # v2.26 (1A): Active Harvest Fair / Artisan Champion gets +1g seasonal prestige on signature non-ally sales
            if not is_coalition_ally and item_id == sig_item and seller.id in champs:
                unit_price = min(unit_price + 1, int(round(base_price * 2.5)))

            # Cash-reserve discipline: protect 35g floor on discretionary goods unless hungry & buying food
            is_urgent_food = item_id in FOOD_ITEM_IDS and buyer.needs.hunger <= 45
            if buyer.gold < unit_price:
                note = f"{buyer.name} wanted {spec.name} from {seller.name} ({unit_price}g) but lacked coins ({buyer.gold}g)."
                return note, True
            if not is_urgent_food and (buyer.gold - unit_price) < DISCRETIONARY_CASH_RESERVE:
                continue
            if unit_price >= int(base_price * 1.55) and buyer.gold < unit_price * 3:
                # Walk away over high price -> buyer resents seller (asymmetric, v2.15)!
                adjust_directed_relationship(
                    relationships,
                    buyer.id,
                    seller.id,
                    delta_affinity=-5,
                    delta_trust=-3,
                    gossip=f"Felt {seller.name}'s {spec.name} price ({unit_price}g) was too steep",
                )
                peace_active = has_active_policy(conflicts, "PEACE_ACCORD_TRUCE", day)
                for c in conflicts:
                    if c.category in ("PRICING", "RESOURCE") and (
                        buyer.id in c.side_a_ids or buyer.id in c.side_b_ids
                    ):
                        apply_conflict_tension_delta(c, delta=6, day=day, peace_truce_active=peace_active)
                note = f"{buyer.name} balked at {seller.name}'s steep {unit_price}g price for {spec.name}."
                return note, True

            new_b_gold, new_s_gold, _tx = execute_coin_trade(
                market=market,
                buyer_id=buyer.id,
                buyer_gold=buyer.gold,
                buyer_inv=buyer.inventory,
                seller_id=seller.id,
                seller_gold=seller.gold,
                seller_inv=seller.inventory,
                item_id=item_id,
                quantity=1,
                day=day,
                game_minute=game_minute,
                kind="NPC_TRADE",
                unit_price_override=unit_price,
                note=f"{buyer.name} bought {spec.name} from {seller.name}",
                enforce_buyer_stock_cap=True,
            )
            buyer.gold = new_b_gold
            seller.gold = new_s_gold
            # v2.26 (5A): Active STALL_TOLL_SHARE collects 1g stall fee to Village Treasury (exact M1 conservation)
            if unit_price >= 14 and seller.gold >= 1 and has_active_policy(conflicts, "STALL_TOLL_SHARE", day):
                seller.gold -= 1
                market.treasury_gold += 1
            award_craft_xp(seller, 2 if steward_policy_code == "ARTISAN_APPRENTICE_GRANT" else 1)

            # v2.14/v2.26: Scarce-item purchase escalates matching dynamic PRICING/RESOURCE conflict
            # (dampened to +2 on RESOURCE conflicts when SHARED_RESOURCE_QUOTA is active)
            if seller.inventory.get(item_id, 0) <= 2:
                quota_active = has_active_policy(conflicts, "SHARED_RESOURCE_QUOTA", day)
                peace_active = has_active_policy(conflicts, "PEACE_ACCORD_TRUCE", day)
                for c in conflicts:
                    if c.status not in ("ACTIVE", "ESCALATING"):
                        continue
                    if c.category in ("PRICING", "RESOURCE"):
                        low_text = f"{c.title} {c.description}".lower()
                        relevant = (
                            spec.name.lower() in low_text
                            or item_id.replace("_", " ") in low_text
                            or seller.id in c.side_a_ids
                            or seller.id in c.side_b_ids
                        )
                        if relevant:
                            scarce_delta = 2 if (quota_active and c.category == "RESOURCE") else 4
                            apply_conflict_tension_delta(c, delta=scarce_delta, day=day, peace_truce_active=peace_active)
                            break
            return f"{buyer.name} paid {seller.name} {unit_price}g for {spec.name}.", False
    return None, False


def consume_villager_daily_items(villager: VillagerState) -> str | None:
    """Organically consume or use 1 carried secondary consumable/craft input so stock circulates."""
    sig = VILLAGER_SIGNATURE_ITEM.get(villager.id)
    # 1. Drink Chamomile Tea while reflecting/tired for real energy + inspiration boost
    if sig != "chamomile_tea" and villager.inventory.get("chamomile_tea", 0) > 0 and (
        villager.needs.energy <= 75 or villager.inventory["chamomile_tea"] >= 2
    ):
        villager.inventory["chamomile_tea"] -= 1
        if villager.inventory["chamomile_tea"] <= 0:
            del villager.inventory["chamomile_tea"]
        villager.needs.energy = clamp_need(villager.needs.energy + 10)
        villager.needs.inspiration = clamp_need(villager.needs.inspiration + 5)
        return f"{villager.name} brewed a soothing cup of Chamomile Tea."

    # 2. Craft input usage: Clara/Nora bake/simmer Wild Meadow Berries into signature goods
    if villager.id in ("clara-baker", "nora-innkeeper") and villager.inventory.get("wild_berries", 0) > 0:
        villager.inventory["wild_berries"] -= 1
        if villager.inventory["wild_berries"] <= 0:
            del villager.inventory["wild_berries"]
        if sig and villager.inventory.get(sig, 0) < MAX_VILLAGER_ITEM_STOCK:
            villager.inventory[sig] = villager.inventory.get(sig, 0) + 1
        villager.needs.inspiration = clamp_need(villager.needs.inspiration + 6)
        return f"{villager.name} used Wild Meadow Berries in fresh kitchen batches."

    # 3. Hardware maintenance: Tariq/Nora install carried Forged Iron Hinges on gates/doors
    if sig != "iron_hinges" and villager.inventory.get("iron_hinges", 0) >= 2:
        villager.inventory["iron_hinges"] -= 1
        if villager.inventory["iron_hinges"] <= 0:
            del villager.inventory["iron_hinges"]
        villager.needs.inspiration = clamp_need(villager.needs.inspiration + 5)
        return f"{villager.name} installed Forged Iron Hinges around their shop."

    # 3b. v2.25 BUG-V224-05: Wear/use consumption for surplus durable goods (oak planks, glazed lanterns, linen cloaks)
    # so village inventory doesn't inflate indefinitely and starve carpenters, potters, and weavers of demand.
    for dur_id, verb, need_field, boost in (
        ("oak_planks", "repaired shelving and shutters with spare Seasoned Oak Planks.", "inspiration", 4),
        ("glazed_lanterns", "hung a fresh Glazed Lantern and retired a cracked one.", "inspiration", 4),
        ("linen_cloaks", "replaced a worn cloak with a fresh Woven Linen Cloak.", "energy", 4),
    ):
        if sig != dur_id and villager.inventory.get(dur_id, 0) >= 2:
            villager.inventory[dur_id] -= 1
            if villager.inventory[dur_id] <= 0:
                del villager.inventory[dur_id]
            setattr(villager.needs, need_field, clamp_need(getattr(villager.needs, need_field) + boost))
            return f"{villager.name} {verb}"

    # 4. Reading surplus Starlight Almanacs (>1 copy) boosts inspiration & shares/retires worn copy
    if sig != "starlight_almanac" and villager.inventory.get("starlight_almanac", 0) >= 2:
        villager.inventory["starlight_almanac"] -= 1
        if villager.inventory["starlight_almanac"] <= 0:
            del villager.inventory["starlight_almanac"]
        villager.needs.inspiration = clamp_need(villager.needs.inspiration + 6)
        return f"{villager.name} studied a Starlight Almanac and lent a copy to neighbors."

    # 5. Snack on carried secondary food if moderately hungry
    for food_id in ("hearth_stew", "rosemary_sourdough", "wild_berries"):
        if food_id != sig and villager.inventory.get(food_id, 0) >= 2 and villager.needs.hunger <= 70:
            villager.inventory[food_id] -= 1
            if villager.inventory[food_id] <= 0:
                del villager.inventory[food_id]
            villager.needs.hunger = clamp_need(villager.needs.hunger + 24)
            return f"{villager.name} enjoyed {ITEM_BY_ID[food_id].name} between shifts."
    return None


def settle_villager_meal(
    *,
    villager: VillagerState,
    villagers: dict[str, VillagerState],
    market: MarketState,
    day: int,
    game_minute: int,
    steward_policy_code: str | None = None,
    relationships: list[RelationshipEdge] | None = None,
) -> str | None:
    """When EATING at Bakery or Inn, buy hot evening Inn stew or bakery loaf, or eat carried stock.

    v2.14: Respects hostile embargoes (<= -35) on meal service and reduces unpaid scrap meals to +18 hunger
    (with -6 valence) so poverty visibly drives hunger & emotional distress instead of free full meals.
    """
    _ = steward_policy_code

    def _is_hostile(host_id_chk: str, guest_id_chk: str) -> bool:
        """v2.15: Check host -> guest directed affinity so unilateral meal embargoes apply."""
        if not relationships or host_id_chk == guest_id_chk:
            return False
        return lookup_directed_affinity(relationships, host_id_chk, guest_id_chk) <= -35

    prefer_hot_inn_dinner = (
        (villager.current_zone.value == "inn" or game_minute >= 1020)
        and villager.id != "nora-innkeeper"
    )
    if prefer_hot_inn_dinner:
        nora = villagers.get("nora-innkeeper")
        if nora is not None and not _is_hostile(nora.id, villager.id) and nora.inventory.get("hearth_stew", 0) > 0:
            price_entry = market.prices.get("hearth_stew")
            stew_price = price_entry.current_price if price_entry else BASE_ITEM_PRICES["hearth_stew"]
            if villager.gold >= stew_price + 10:
                new_b_gold, new_s_gold, _tx = execute_coin_trade(
                    market=market,
                    buyer_id=villager.id,
                    buyer_gold=villager.gold,
                    buyer_inv=villager.inventory,
                    seller_id=nora.id,
                    seller_gold=nora.gold,
                    seller_inv=nora.inventory,
                    item_id="hearth_stew",
                    quantity=1,
                    day=day,
                    game_minute=game_minute,
                    kind="MEAL",
                    note=f"{villager.name} dined on Lantern Hearth Stew at Lantern Inn",
                )
                villager.gold = new_b_gold
                nora.gold = new_s_gold
                award_craft_xp(nora, 1)
                if villager.inventory.get("hearth_stew", 0) > 0:
                    villager.inventory["hearth_stew"] -= 1
                    if villager.inventory["hearth_stew"] <= 0:
                        del villager.inventory["hearth_stew"]
                villager.needs.hunger = clamp_need(villager.needs.hunger + 48)
                return f"{villager.name} paid {nora.name} {stew_price}g for a hot Lantern Hearth Stew."

    # Option 1: eat food already carried in own inventory
    for food_id in ("hearth_stew", "river_trout", "rosemary_sourdough", "wild_berries"):
        if villager.inventory.get(food_id, 0) > 0:
            villager.inventory[food_id] -= 1
            if villager.inventory[food_id] <= 0:
                del villager.inventory[food_id]
            villager.needs.hunger = clamp_need(villager.needs.hunger + 44)
            return f"{villager.name} ate {ITEM_BY_ID[food_id].name} from stock."

    # Option 2: buy a fresh meal from Nora (Inn) or Clara (Bakery), falling back to alternate eatery if hostile
    candidates = (
        [("clara-baker", "rosemary_sourdough"), ("nora-innkeeper", "hearth_stew")]
        if villager.current_zone.value == "bakery"
        else [("nora-innkeeper", "hearth_stew"), ("clara-baker", "rosemary_sourdough")]
    )
    host_id, meal_id = candidates[0]
    host = villagers.get(host_id)
    if host is not None and host.id != villager.id and _is_hostile(host.id, villager.id):
        if relationships is not None:
            # v2.21: Overt meal refusal reveals host's hostility and stings guest -> host!
            reveal_directed_grudge(relationships, host.id, villager.id)
            adjust_directed_relationship(
                relationships,
                villager.id,
                host.id,
                delta_affinity=-4,
                delta_trust=-3,
                gossip=f"{host.name} refused to serve me a meal",
                count_interaction=False,
            )
        alt_id, alt_meal = candidates[1]
        alt_host = villagers.get(alt_id)
        if alt_host is not None and alt_host.id != villager.id and not _is_hostile(alt_host.id, villager.id):
            host_id, meal_id, host = alt_id, alt_meal, alt_host
        elif alt_host is not None and alt_host.id != villager.id and _is_hostile(alt_host.id, villager.id):
            if relationships is not None:
                reveal_directed_grudge(relationships, alt_host.id, villager.id)
                adjust_directed_relationship(
                    relationships,
                    villager.id,
                    alt_host.id,
                    delta_affinity=-4,
                    delta_trust=-3,
                    gossip=f"{alt_host.name} also refused to serve me a meal",
                    count_interaction=False,
                )
            villager.needs.hunger = clamp_need(villager.needs.hunger + 16)
            villager.emotion_valence = max(-100, villager.emotion_valence - 8)
            villager.emotion_drivers = [
                "Refused meal service (hostile embargo)",
                *[d for d in villager.emotion_drivers if "Refused meal" not in d],
            ][:4]
            return f"{villager.name} was refused service due to hostile embargoes and scraped together a meager meal."
        else:
            villager.needs.hunger = clamp_need(villager.needs.hunger + 16)
            villager.emotion_valence = max(-100, villager.emotion_valence - 8)
            villager.emotion_drivers = [
                "Refused meal service (hostile embargo)",
                *[d for d in villager.emotion_drivers if "Refused meal" not in d],
            ][:4]
            return (
                f"{villager.name} was refused service by {host.name} due to a hostile embargo "
                "and scraped together a meager meal."
            )
    if host is None or host.id == villager.id:
        villager.needs.hunger = clamp_need(villager.needs.hunger + 38)
        return None
    if host.inventory.get(meal_id, 0) <= 0:
        villager.needs.hunger = clamp_need(villager.needs.hunger + 34)
        return f"{villager.name} prepared a simple pantry meal at home."
    price_entry = market.prices.get(meal_id)
    meal_price = price_entry.current_price if price_entry else BASE_ITEM_PRICES.get(meal_id, 10)
    if villager.gold < meal_price:
        # v2.7/v2.28 BUG-V227-04: Craft-for-meal barter swap. Block if EITHER direction is HOSTILE (<= -35)
        # unless the villager is genuinely starving (hunger <= 15); otherwise try alternate eatery or meager scraps.
        either_hostile = _is_hostile(host.id, villager.id) or _is_hostile(villager.id, host.id)
        barter_host = host
        barter_meal_id = meal_id
        if either_hostile and villager.needs.hunger > 15:
            alt_id, alt_meal = candidates[1] if host.id == candidates[0][0] else candidates[0]
            alt_host = villagers.get(alt_id)
            if (
                alt_host is not None
                and alt_host.id != villager.id
                and not (_is_hostile(alt_host.id, villager.id) or _is_hostile(villager.id, alt_host.id))
            ):
                barter_host, barter_meal_id = alt_host, alt_meal
            else:
                villager.needs.hunger = clamp_need(villager.needs.hunger + 16)
                villager.emotion_valence = max(-100, villager.emotion_valence - 6)
                villager.emotion_drivers = [
                    "Refused meal service (hostile embargo)",
                    *[d for d in villager.emotion_drivers if "Refused meal" not in d],
                ][:4]
                return (
                    f"{villager.name} refused to barter with hostile {host.name} and ate meager scraps at home."
                )
        sig = VILLAGER_SIGNATURE_ITEM.get(villager.id)
        if sig and sig != barter_meal_id and villager.inventory.get(sig, 0) >= 2 and barter_host.inventory.get(barter_meal_id, 0) >= 1:
            villager.inventory[sig] -= 1
            barter_host.inventory[barter_meal_id] -= 1
            if barter_host.inventory[barter_meal_id] <= 0:
                del barter_host.inventory[barter_meal_id]
            barter_host.inventory[sig] = min(MAX_VILLAGER_ITEM_STOCK, barter_host.inventory.get(sig, 0) + 1)
            barter_tx = TradeTransaction(
                txId=_new_id("tx"),
                day=day,
                gameMinute=game_minute,
                buyerId=villager.id,
                sellerId=barter_host.id,
                itemId=barter_meal_id,
                quantity=1,
                unitPrice=0,
                totalGold=0,
                kind="BARTER",
                note=f"{villager.name} bartered 1x {ITEM_BY_ID[sig].name} for a hot meal from {barter_host.name}",
            )
            market.trade_ledger.append(barter_tx)
            if len(market.trade_ledger) > 40:
                del market.trade_ledger[:-40]
            villager.needs.hunger = clamp_need(villager.needs.hunger + 44)
            villager.reputation = clamp_need(villager.reputation + 1)
            barter_host.reputation = clamp_need(barter_host.reputation + 1)
            return f"{villager.name} bartered 1x {ITEM_BY_ID[sig].name} with {barter_host.name} for a hot meal."
        # v2.14 BUG-V213-06: Broke villager gets only a meager scrap/foraged meal (+18, -6 valence)
        villager.needs.hunger = clamp_need(villager.needs.hunger + 18)
        villager.emotion_valence = max(-100, villager.emotion_valence - 6)
        villager.emotion_drivers = [
            f"Could not afford {ITEM_BY_ID[meal_id].name} ({villager.gold}g)",
            *[d for d in villager.emotion_drivers if "Could not afford" not in d],
        ][:4]
        return f"{villager.name} could not afford {ITEM_BY_ID[meal_id].name} ({meal_price}g) and ate meager scraps from the home pantry."

    new_b_gold, new_s_gold, _tx = execute_coin_trade(
        market=market,
        buyer_id=villager.id,
        buyer_gold=villager.gold,
        buyer_inv=villager.inventory,
        seller_id=host.id,
        seller_gold=host.gold,
        seller_inv=host.inventory,
        item_id=meal_id,
        quantity=1,
        day=day,
        game_minute=game_minute,
        kind="MEAL",
        note=f"{villager.name} bought a meal from {host.name}",
    )
    villager.gold = new_b_gold
    host.gold = new_s_gold
    award_craft_xp(host, 1)
    # Immediately consume the purchased meal
    if villager.inventory.get(meal_id, 0) > 0:
        villager.inventory[meal_id] -= 1
        if villager.inventory[meal_id] <= 0:
            del villager.inventory[meal_id]
    villager.needs.hunger = clamp_need(villager.needs.hunger + 45)
    return f"{villager.name} paid {host.name} {meal_price}g for a hot {ITEM_BY_ID[meal_id].name}."


def evaluate_villager_wants(
    villager: VillagerState,
    conflicts: list[VillageConflict],
    day: int,
) -> None:
    """Update `CORE` & `EMERGENT` wants dynamically: auto-graduate wealth milestones & spawn low-cash goals."""
    for want in villager.wants:
        if want.target_gold is not None and want.target_gold > 0:
            ratio = min(100, int((villager.gold / want.target_gold) * 100))
            want.satisfaction = clamp_need(ratio)
            if villager.gold >= want.target_gold:
                if want.tier == "CORE":
                    # Graduate persistent CORE milestone to next realistic tier!
                    next_target = want.target_gold + 50
                    want.target_gold = next_target
                    want.title = f"Grow savings to {next_target}g for {villager.role.lower()} expansion"
                    want.status = "ACTIVE"
                    want.satisfaction = clamp_need(int((villager.gold / next_target) * 100))
                    villager.needs.inspiration = clamp_need(villager.needs.inspiration + 12)
                else:
                    want.status = "SATISFIED"
                    want.satisfaction = 100
                    villager.needs.inspiration = clamp_need(villager.needs.inspiration + 8)
            elif ratio < 35:
                want.status = "FRUSTRATED"
            else:
                want.status = "ACTIVE"
        elif want.target_item_id is not None:
            qty = villager.inventory.get(want.target_item_id, 0)
            want.satisfaction = clamp_need(min(100, qty * 30))
            if qty >= 2:
                want.status = "SATISFIED" if want.tier == "EMERGENT" else "ACTIVE"
            elif qty == 0:
                want.status = "FRUSTRATED"
            else:
                want.status = "ACTIVE"
        elif want.category == "PEACE":
            # Tied to tension on conflicts involving this villager
            relevant = [
                c.tension
                for c in conflicts
                if c.status in ("ACTIVE", "ESCALATING")
                and (villager.id in c.side_a_ids or villager.id in c.side_b_ids)
            ]
            avg_t = sum(relevant) / len(relevant) if relevant else 20.0
            want.satisfaction = clamp_need(int(100 - avg_t))
            want.status = "FRUSTRATED" if avg_t >= 65 else "ACTIVE"

    # Prune satisfied EMERGENT wants cleanly so recovered villagers don't keep stale low-cash alerts
    villager.wants = [
        w for w in villager.wants if not (w.tier == "EMERGENT" and w.status == "SATISFIED")
    ]

    # Deterministic EMERGENT trigger: low cash (< 40g) spawns urgent earning goal
    emergent_active = [w for w in villager.wants if w.tier == "EMERGENT" and w.status != "SATISFIED"]
    has_cash_goal = any("Raise cash" in w.title and w.status != "SATISFIED" for w in villager.wants)
    if villager.gold < 40 and not has_cash_goal and len(emergent_active) < 2:
        villager.wants = [
            *villager.wants,
            VillagerWant(
                wantId=_new_id("want-em"),
                tier="EMERGENT",
                title="Raise cash reserves back above 60g via market sales",
                category="WEALTH",
                targetGold=60,
                priority=5,
                satisfaction=clamp_need(int((villager.gold / 60) * 100)),
                status="FRUSTRATED",
                createdDay=day,
            ),
        ][-6:]


def apply_goal_update(villager: VillagerState, update: GoalUpdate | None, day: int) -> None:
    """Apply a bounded Gemini 4 `EMERGENT` goal update (never overwrites `CORE` anchors)."""
    if update is None:
        return
    norm = " ".join(update.title.lower().split())
    for existing in villager.wants:
        if existing.tier == "EMERGENT" and (
            norm in existing.title.lower() or existing.title.lower() in norm
        ):
            existing.status = update.status
            existing.satisfaction = clamp_need(update.satisfaction)
            return

    core_wants = [w for w in villager.wants if w.tier == "CORE"]
    emergent_wants = [w for w in villager.wants if w.tier == "EMERGENT" and w.status != "SATISFIED"]
    new_want = VillagerWant(
        wantId=_new_id("want-em"),
        tier="EMERGENT",
        title=update.title[:120],
        category=update.category,
        priority=3,
        satisfaction=clamp_need(update.satisfaction),
        status=update.status,
        createdDay=day,
    )
    # Keep all CORE anchors + up to 2 active EMERGENT goals
    villager.wants = [*core_wants[:3], *emergent_wants[-1:], new_want][:6]


def create_initial_conflicts() -> list[VillageConflict]:
    """Seed the 3 persistent `MAJOR` structural village tensions (Tier 1)."""
    return [
        VillageConflict(
            conflictId="conflict-major-zoning",
            scope="MAJOR",
            title="Town Square Expansion vs. Quiet Park Heritage",
            description=(
                "Clara and Nora want bustling evening markets and extended Town Square stalls, "
                "while Owen and Mei want quiet reading hours and Whispering Park protected from commercial noise."
            ),
            category="ZONING",
            sideALabel="Expand Market Hours",
            sideBLabel="Preserve Quiet Heritage",
            sideAIds=["clara-baker", "nora-innkeeper"],
            sideBIds=["owen-librarian", "mei-herbalist"],
            tension=48,
            status="ACTIVE",
            createdDay=1,
        ),
        VillageConflict(
            conflictId="conflict-major-berries",
            scope="MAJOR",
            title="Wild Meadow Berry Supply Competition",
            description=(
                "Clara (honey tarts) and Nora (hearth stew) compete for Tariq's limited berry harvest, "
                "bidding up prices and pressuring Tariq for exclusive morning deliveries."
            ),
            category="RESOURCE",
            sideALabel="Bakery Priority Supply",
            sideBLabel="Inn Priority Supply",
            sideAIds=["clara-baker"],
            sideBIds=["nora-innkeeper"],
            tension=42,
            status="ACTIVE",
            createdDay=1,
        ),
        VillageConflict(
            conflictId="conflict-major-forge",
            scope="MAJOR",
            title="Forge Soot & Ironwork Pricing Dispute",
            description=(
                "Bram defends premium pricing and early forging hours for durable iron hinges, "
                "clashing with Mei over soot drifting toward her herbs and Tariq over farm tool costs."
            ),
            category="PRICING",
            sideALabel="Craftsman Pricing & Hours",
            sideBLabel="Lower Costs & Clean Air",
            sideAIds=["bram-blacksmith"],
            sideBIds=["mei-herbalist", "tariq-farmer"],
            tension=50,
            status="ACTIVE",
            createdDay=1,
        ),
    ]


def apply_conflict_tension_delta(
    conflict: VillageConflict,
    *,
    delta: int,
    day: int,
    note: str | None = None,
    peace_truce_active: bool = False,
) -> None:
    """Update conflict tension (0..100) and transition lifecycle state deterministically with v2.16 truce hysteresis."""
    clamped_delta = max(-20, min(20, int(delta)))
    # v2.27 BUG-V226-05: Active PEACE_ACCORD_TRUCE dampens village-wide tension growth (-1 when delta > 2)
    if peace_truce_active and clamped_delta > 2:
        clamped_delta -= 1
    prev_status = conflict.status
    # v2.16 BUG-V215-03: Resolved/compromised conflicts ignore minor drift unless a major flare-up (delta >= 12) hits.
    if prev_status == "RESOLVED" and clamped_delta < 12:
        return
    truce_days = 6 if conflict.policy_code in ("PEACE_ACCORD_TRUCE", "COMPROMISE_MODERATE") else 4
    if (
        prev_status == "COMPROMISED"
        and clamped_delta > 0
        and clamped_delta < 12
        and conflict.resolved_day is not None
        and (day - conflict.resolved_day) < truce_days
    ):
        return
    conflict.tension = max(0, min(100, conflict.tension + clamped_delta))
    if note:
        conflict.resolution_note = note[:200]
    if conflict.tension <= 15:
        conflict.status = "RESOLVED" if conflict.scope == "EMERGENT" else "COMPROMISED"
        conflict.crisis_level = "NORMAL"
        conflict.is_open_conflict = False
        conflict.resolved_day = day
    elif conflict.tension <= 30 or (prev_status == "COMPROMISED" and conflict.tension < 45):
        conflict.status = "COMPROMISED"
        conflict.crisis_level = "NORMAL"
        conflict.is_open_conflict = False
        conflict.resolved_day = conflict.resolved_day or day
    elif conflict.tension >= 90:
        conflict.status = "ESCALATING"
        conflict.crisis_level = "OPEN_CONFLICT"
        conflict.is_open_conflict = True
        conflict.resolved_day = None
    elif conflict.tension >= 75:
        conflict.status = "ESCALATING"
        conflict.crisis_level = "ESCALATING"
        conflict.is_open_conflict = False
        conflict.resolved_day = None
    else:
        conflict.status = "ACTIVE"
        conflict.crisis_level = "TENSE" if conflict.tension >= 55 else "NORMAL"
        conflict.is_open_conflict = False
        conflict.resolved_day = None


def apply_stance_shift(
    conflicts: list[VillageConflict],
    villager_id: str,
    shift: StanceShift | None,
) -> bool:
    """Allow a villager to shift sides or move to neutral on an active conflict."""
    if shift is None:
        return False
    target = next((c for c in conflicts if c.conflict_id == shift.conflict_id), None)
    if target is None:
        return False
    target.side_a_ids = [vid for vid in target.side_a_ids if vid != villager_id]
    target.side_b_ids = [vid for vid in target.side_b_ids if vid != villager_id]
    if shift.new_side == "side_a":
        target.side_a_ids.append(villager_id)
    elif shift.new_side == "side_b":
        target.side_b_ids.append(villager_id)
    target.resolution_note = f"{friendly_entity_name(villager_id)} shifted stance: {shift.reason}"[:200]
    return True


def create_emergent_conflict(
    *,
    conflicts: list[VillageConflict],
    proposer_id: str,
    proposal: ConflictProposal | None,
    day: int,
    valid_villager_ids: set[str],
    emergent_created_today: int,
) -> VillageConflict | None:
    """Create a bounded `EMERGENT` conflict (`<= 1/day`, max `2` active emergent disputes)."""
    if proposal is None or emergent_created_today >= 1:
        return None
    if proposal.other_villager_id not in valid_villager_ids or proposal.other_villager_id == proposer_id:
        return None
    active_emergent = [
        c for c in conflicts if c.scope == "EMERGENT" and c.status in ("ACTIVE", "ESCALATING")
    ]
    if len(active_emergent) >= 2:
        return None
    created = VillageConflict(
        conflictId=_new_id("conflict-em"),
        scope="EMERGENT",
        title=proposal.title[:100],
        description=proposal.description[:240],
        category=proposal.category,
        sideALabel=proposal.side_a_label[:64],
        sideBLabel=proposal.side_b_label[:64],
        sideAIds=[proposer_id],
        sideBIds=[proposal.other_villager_id],
        tension=55,
        status="ACTIVE",
        createdDay=day,
    )
    conflicts.append(created)
    return created


def archive_stale_emergent_conflicts(conflicts: list[VillageConflict], current_day: int) -> list[VillageConflict]:
    """Keep ALL `MAJOR` civic conflicts permanently (BUG-V212-02) and archive resolved `EMERGENT` disputes after 2 days."""
    majors: list[VillageConflict] = []
    emergents: list[VillageConflict] = []
    for c in conflicts:
        if c.scope == "MAJOR":
            majors.append(c)
        elif c.status == "RESOLVED" and c.resolved_day is not None and (current_day - c.resolved_day) >= 2:
            continue
        else:
            emergents.append(c)
    return [*majors, *emergents[-3:]]


def summarize_market_for_prompt(market: MarketState) -> str:
    """v2.19: Compact market pulse including producer first names so villagers never misattribute goods."""
    producer_by_item = {iid: friendly_entity_name(vid) for vid, iid in VILLAGER_SIGNATURE_ITEM.items()}
    parts: list[str] = []
    for iid, entry in market.prices.items():
        if iid not in ITEM_BY_ID:
            continue
        maker = producer_by_item.get(iid)
        maker_tag = f"({maker})" if maker else ""
        trend_tag = f"{entry.trend.lower()}," if entry.trend in ("RISING", "FALLING") else ""
        parts.append(f"{ITEM_BY_ID[iid].name}{maker_tag}={entry.current_price}g({trend_tag}sup={entry.village_supply})")
    return "; ".join(parts[:10])


def summarize_conflicts_for_villager(
    villager_id: str,
    conflicts: list[VillageConflict],
    villager_names: dict[str, str],
    current_day: int | None = None,
) -> list[str]:
    # v2.28 B6: Sort OPEN_CONFLICT -> ESCALATING -> ACTIVE -> COMPROMISED -> RESOLVED (involving villager first)
    # BEFORE slicing to [:5] so recently RESOLVED votes never push active disputes out of the prompt!
    def _priority(c: VillageConflict) -> tuple[int, int, int, str]:
        if c.status == "RESOLVED":
            tier = 4
        elif c.status == "COMPROMISED":
            tier = 3
        elif c.is_open_conflict:
            tier = 0
        elif c.status == "ESCALATING":
            tier = 1
        else:
            tier = 2
        involved = 0 if (villager_id in c.side_a_ids or villager_id in c.side_b_ids) else 1
        return (tier, involved, -int(c.tension), c.conflict_id)

    lines: list[str] = []
    for c in sorted(conflicts, key=_priority):
        if c.status == "RESOLVED":
            # v2.5: Keep recently resolved votes (<= 2 days) with explicit YOU WON / YOU LOST tag!
            if current_day is not None and c.resolved_day is not None and (current_day - c.resolved_day) <= 2:
                my_side = "side_a" if villager_id in c.side_a_ids else ("side_b" if villager_id in c.side_b_ids else "neutral")
                outcome_tag = (
                    "YOU WON THE VOTE"
                    if (c.winning_side and my_side == c.winning_side)
                    else ("YOU LOST THE VOTE" if (c.winning_side in ("side_a", "side_b") and my_side in ("side_a", "side_b")) else "SETTLED")
                )
                lines.append(
                    f"[{c.conflict_id} | RESOLVED: {outcome_tag}] {c.title} — Policy: {c.policy_effect or 'Adopted'}"
                )
            continue
        if villager_id in c.side_a_ids:
            stance = f"YOUR SIDE ({c.side_a_label}) vs {', '.join(friendly_entity_name(x, villager_names) for x in c.side_b_ids)} ({c.side_b_label})"
        elif villager_id in c.side_b_ids:
            stance = f"YOUR SIDE ({c.side_b_label}) vs {', '.join(friendly_entity_name(x, villager_names) for x in c.side_a_ids)} ({c.side_a_label})"
        else:
            stance = f"Neutral observer ({c.side_a_label} vs {c.side_b_label})"
        crisis_tag = "OPEN_CONFLICT CRISIS!" if c.is_open_conflict else c.status
        policy_tag = f" | Policy: {c.policy_effect}" if c.policy_effect else ""
        lines.append(
            f"[{c.conflict_id} | {c.scope} | {crisis_tag} tension={c.tension}/100] {c.title} — {stance}{policy_tag}"
        )
    return lines[:5]


def apply_player_mediation(
    *,
    conflict: VillageConflict,
    stance: str,
    note: str,
    relationships: list[RelationshipEdge],
    villagers: dict[str, VillagerState],
    day: int,
) -> dict[str, object]:
    """Apply player mediation (`compromise`, `side_a`, or `side_b`), updating tension, moods, and bonds."""
    if stance == "compromise":
        apply_conflict_tension_delta(conflict, delta=-20, day=day, note=f"Compromise mediated: {note}")
        for vid in [*conflict.side_a_ids, *conflict.side_b_ids]:
            if vid in villagers:
                villagers[vid].mood = "receptive"
                adjust_relationship(
                    relationships, "player", vid, delta_affinity=8, delta_trust=6, gossip=f"Mediated {conflict.title}"
                )
        for a in conflict.side_a_ids:
            for b in conflict.side_b_ids:
                adjust_relationship(
                    relationships, a, b, delta_affinity=10, delta_trust=8, gossip=f"Compromise on {conflict.title}"
                )
    elif stance == "side_a":
        apply_conflict_tension_delta(conflict, delta=12, day=day, note=f"Rowan backed {conflict.side_a_label}: {note}")
        for vid in conflict.side_a_ids:
            if vid in villagers:
                villagers[vid].mood = "vindicated"
                adjust_relationship(relationships, "player", vid, delta_affinity=10, delta_trust=5)
        for vid in conflict.side_b_ids:
            if vid in villagers:
                villagers[vid].mood = "frustrated"
                adjust_relationship(relationships, "player", vid, delta_affinity=-10, delta_trust=-6)
    else:
        apply_conflict_tension_delta(conflict, delta=12, day=day, note=f"Rowan backed {conflict.side_b_label}: {note}")
        for vid in conflict.side_b_ids:
            if vid in villagers:
                villagers[vid].mood = "vindicated"
                adjust_relationship(relationships, "player", vid, delta_affinity=10, delta_trust=5)
        for vid in conflict.side_a_ids:
            if vid in villagers:
                villagers[vid].mood = "frustrated"
                adjust_relationship(relationships, "player", vid, delta_affinity=-10, delta_trust=-6)

    return {
        "conflict": conflict.model_dump(mode="json", by_alias=True),
        "stance": stance,
        "tension": conflict.tension,
        "status": conflict.status,
    }


def ensure_player_gold(avatar: PlayerAvatarState) -> None:
    if avatar.gold < 0:
        avatar.gold = 0


def compute_opposing_faction_friction(
    *,
    v1_id: str,
    v2_id: str,
    conflicts: list[VillageConflict],
    tension_delta: int = 0,
) -> tuple[int, int, str | None]:
    """Return realistic negative (affinity_delta, trust_delta, note) when opposing-faction villagers clash."""
    if tension_delta < 0:
        # Speakers actively de-escalated the conflict — do not add factional drag
        return 0, 0, None
    worst_conflict: VillageConflict | None = None
    for c in conflicts:
        if c.status not in ("ACTIVE", "ESCALATING") or c.tension < 55:
            continue
        opposing = (v1_id in c.side_a_ids and v2_id in c.side_b_ids) or (
            v1_id in c.side_b_ids and v2_id in c.side_a_ids
        )
        if opposing and (worst_conflict is None or c.tension > worst_conflict.tension):
            worst_conflict = c
    if worst_conflict is None:
        return 0, 0, None
    if worst_conflict.tension >= 75:
        return -6, -4, f"Clashed over {worst_conflict.title} (tension {worst_conflict.tension})"
    return -2, -1, f"Tense debate over {worst_conflict.title}"


def maybe_spawn_emergent_world_conflict(
    *,
    villagers: dict[str, VillagerState],
    market: MarketState,
    conflicts: list[VillageConflict],
    day: int,
    emergent_created_today: int,
    loans: list[CommunityLoan] | None = None,
) -> VillageConflict | None:
    """Deterministically spawn bounded `EMERGENT` economic disputes (`<=1/day`, max 3 active) from live shocks."""
    if emergent_created_today >= 1:
        return None
    active_emergent = [
        c for c in conflicts if c.scope == "EMERGENT" and c.status in ("ACTIVE", "ESCALATING")
    ]
    if len(active_emergent) >= 3:
        return None
    existing_titles = {c.title.lower() for c in conflicts}
    # v2.6 BUG-V25-02: Deduplicate active emergent conflicts by participant-pair overlap!
    active_em_pairs: set[frozenset[str]] = set()
    for c in active_emergent:
        for a in c.side_a_ids:
            for b in c.side_b_ids:
                if a != b:
                    active_em_pairs.add(frozenset((a, b)))
    valid_ids = set(villagers.keys())
    producer_by_item = {iid: vid for vid, iid in VILLAGER_SIGNATURE_ITEM.items()}

    # Trigger A: Live market price spike >= 1.45x base pricing out a preferred buyer
    for iid, entry in market.prices.items():
        if entry.current_price < round(entry.base_price * 1.45):
            continue
        producer_id = producer_by_item.get(iid)
        spec = ITEM_BY_ID.get(iid)
        if not producer_id or spec is None or producer_id not in villagers:
            continue
        title = f"{spec.name} Price-Spike Row"
        if title.lower() in existing_titles:
            continue
        pinched = [
            villagers[vid]
            for vid in spec.preferred_by
            if vid in villagers
            and vid != producer_id
            and villagers[vid].gold < 65
            and frozenset((vid, producer_id)) not in active_em_pairs
        ]
        if pinched:
            buyer = min(pinched, key=lambda x: x.gold)
            proposal = ConflictProposal(
                title=title,
                description=(
                    f"{buyer.name} challenges {villagers[producer_id].name}'s steep {entry.current_price}g price "
                    f"for {spec.name} (up from {entry.base_price}g base)."
                ),
                category="PRICING",
                sideALabel=f"Fair {spec.name} Cap",
                sideBLabel="Market-Rate Craft",
                otherVillagerId=producer_id,
            )
            return create_emergent_conflict(
                conflicts=conflicts,
                proposer_id=buyer.id,
                proposal=proposal,
                day=day,
                valid_villager_ids=valid_ids,
                emergent_created_today=emergent_created_today,
            )

    # Trigger B: Wealth-gap dispute (richest >= 140g & poorest <= 40g, or ratio >= 3.5x with poorest <= 45g)
    if len(villagers) >= 2:
        richest = max(villagers.values(), key=lambda x: x.gold)
        poorest = min(villagers.values(), key=lambda x: x.gold)
        gap_ratio = richest.gold / max(1, poorest.gold)
        gap_title = "Village Fair-Trade & Credit Dispute"
        if (
            richest.id != poorest.id
            and ((richest.gold >= 140 and poorest.gold <= 40) or (gap_ratio >= 3.5 and poorest.gold <= 45))
            and gap_title.lower() not in existing_titles
            and frozenset((richest.id, poorest.id)) not in active_em_pairs
        ):
            proposal = ConflictProposal(
                title=gap_title,
                description=(
                    f"{poorest.name} ({poorest.gold}g) questions whether {richest.name}'s strong coin reserves "
                    f"({richest.gold}g, {gap_ratio:.1f}x gap) are squeezing smaller shops out of Town Square trade."
                ),
                category="RESOURCE",
                sideALabel="Fair-Trade Relief",
                sideBLabel="Open Market Earnings",
                otherVillagerId=richest.id,
            )
            return create_emergent_conflict(
                conflicts=conflicts,
                proposer_id=poorest.id,
                proposal=proposal,
                day=day,
                valid_villager_ids=valid_ids,
                emergent_created_today=emergent_created_today,
            )

    # Trigger C: Overdue debt dispute when an active loan stays unpaid >= 3 days
    for ln in loans or []:
        if ln.status != "ACTIVE" or (day - ln.issued_day) < 3:
            continue
        lender = villagers.get(ln.lender_id)
        borrower = villagers.get(ln.borrower_id)
        if not lender or not borrower or frozenset((lender.id, borrower.id)) in active_em_pairs:
            continue
        debt_title = f"Overdue Loan Row: {lender.name} & {borrower.name}"
        if debt_title.lower() in existing_titles:
            continue
        owed = ln.amount_gold + ln.interest_gold
        proposal = ConflictProposal(
            title=debt_title,
            description=(
                f"{lender.name} demands repayment of an overdue {owed}g loan from {borrower.name} "
                f"(issued Day {ln.issued_day}), while {borrower.name} asks for grace."
            ),
            category="PRICING",
            sideALabel="Enforce Prompt Repayment",
            sideBLabel="Grant Hardship Grace",
            otherVillagerId=borrower.id,
        )
        return create_emergent_conflict(
            conflicts=conflicts,
            proposer_id=lender.id,
            proposal=proposal,
            day=day,
            valid_villager_ids=valid_ids,
            emergent_created_today=emergent_created_today,
        )
    return None


def maybe_evaluate_organic_stance_shift(
    *,
    villager: VillagerState,
    conflicts: list[VillageConflict],
    relationships: list[RelationshipEdge],
) -> bool:
    """Allow neutral villagers to take sides on escalating disputes (or soften stance when tension cools)."""
    def _aff(other_id: str) -> int:
        a, b = (villager.id, other_id) if villager.id <= other_id else (other_id, villager.id)
        for edge in relationships:
            if edge.source_id == a and edge.target_id == b:
                return edge.affinity
        return 15

    for c in conflicts:
        if c.status not in ("ACTIVE", "ESCALATING"):
            continue
        in_a = villager.id in c.side_a_ids
        in_b = villager.id in c.side_b_ids
        if not in_a and not in_b and c.tension >= 78:
            avg_a = sum(_aff(x) for x in c.side_a_ids) / max(1, len(c.side_a_ids))
            avg_b = sum(_aff(x) for x in c.side_b_ids) / max(1, len(c.side_b_ids))
            # Join a side when clearly aligned by friendship (>= 20pt affinity spread) or low-cash pricing squeeze
            if c.category == "PRICING" and villager.gold < 45:
                from world_sim.civic_dynamics import infer_price_relief_side

                relief_side = infer_price_relief_side(c)
                relief_roster = c.side_a_ids if relief_side == "side_a" else c.side_b_ids
                if len(relief_roster) < 3:
                    return apply_stance_shift(
                        conflicts,
                        villager.id,
                        StanceShift(
                            conflictId=c.conflict_id,
                            newSide=relief_side,
                            reason=f"Feeling squeezed at {villager.gold}g and backing fairer prices",
                        ),
                    )
            if avg_a - avg_b >= 20 and avg_a >= 50 and len(c.side_a_ids) < 3:
                return apply_stance_shift(
                    conflicts,
                    villager.id,
                    StanceShift(
                        conflictId=c.conflict_id,
                        newSide="side_a",
                        reason=f"Stepped in to back close allies on {c.side_a_label}",
                    ),
                )
            if avg_b - avg_a >= 20 and avg_b >= 50 and len(c.side_b_ids) < 3:
                return apply_stance_shift(
                    conflicts,
                    villager.id,
                    StanceShift(
                        conflictId=c.conflict_id,
                        newSide="side_b",
                        reason=f"Stepped in to back close allies on {c.side_b_label}",
                    ),
                )
    return False


# =============================================================================
# v2.7: Bakery & Inn Wholesale Artisan Restock + Organic Villager Town Notices
# =============================================================================

_EATERY_SUPPLIERS: dict[str, tuple[str, ...]] = {
    "clara-baker": (
        "tariq-farmer",
        "bram-blacksmith",
        "darius-carpenter",
        "elena-tailor",
        "mei-herbalist",
        "priya-potter",
    ),
    "nora-innkeeper": (
        "mateo-fisher",
        "bram-blacksmith",
        "mei-herbalist",
        "owen-librarian",
        "tariq-farmer",
        "priya-potter",
        "elena-tailor",
    ),
}

_STORM_RUSH_ITEMS: frozenset[str] = frozenset(
    {"iron_hinges", "oak_planks", "linen_cloaks", "glazed_lanterns", "chamomile_tea"}
)


def run_eatery_wholesale_orders(
    *,
    villagers: dict[str, VillagerState],
    market: MarketState,
    conflicts: list[VillageConflict],
    relationships: list[RelationshipEdge],
    day: int,
    game_minute: int,
    weather_condition: WeatherType | None = None,
    steward_policy_code: str | None = None,
    alliances: list[AlliancePact] | None = None,
    champion_ids: set[str] | None = None,
) -> list[str]:
    """v2.8: Recycle surplus Bakery/Inn meal revenue (>= 130g) into all 8 artisan shops + Storm Rush priority!"""
    from world_sim.civic_dynamics import evaluate_trade_relationship_policy

    champs = champion_ids or set()

    is_storm = weather_condition in (WeatherType.RAIN, WeatherType.THUNDERSTORM)
    notes: list[str] = []
    for buyer_id, supplier_ids in _EATERY_SUPPLIERS.items():
        buyer = villagers.get(buyer_id)
        if buyer is None or buyer.gold < 130:
            continue
        eligible: list[VillagerState] = []
        for sid in supplier_ids:
            sup = villagers.get(sid)
            sig = VILLAGER_SIGNATURE_ITEM.get(sid)
            if sup is None or not sig or sup.inventory.get(sig, 0) < 2:
                continue
            eligible.append(sup)
        # v2.14/v2.16/v2.22/v2.23: Composite score blends directed (affinity + trust), a +15 storm-rush
        # bonus (soft instead of a hard outer tier so rainy spells don't funnel every order to 1 vendor),
        # and a 3-day recency/rotation penalty (-25 per recent order, capped at -100).
        recent_orders_by_sup: dict[str, int] = {}
        for tx in market.trade_ledger:
            if tx.kind == "WHOLESALE" and tx.buyer_id == buyer.id and (day - 2) <= tx.day <= day:
                recent_orders_by_sup[tx.seller_id] = recent_orders_by_sup.get(tx.seller_id, 0) + 1

        def _sup_rel_score(
            sid: str,
            bid: str = buyer.id,
            rec: dict[str, int] = recent_orders_by_sup,
        ) -> int:
            base_score = lookup_directed_affinity(relationships, bid, sid) + lookup_directed_trust(relationships, bid, sid)
            storm_bonus = 15 if (is_storm and VILLAGER_SIGNATURE_ITEM.get(sid, "") in _STORM_RUSH_ITEMS) else 0
            return base_score + storm_bonus - min(100, rec.get(sid, 0) * 25)

        # v2.27 REAL-V226-01: Enforce max 1 wholesale order per (buyer, supplier) per day AND a hard
        # 2-day skip when other eligible suppliers exist so one friend (e.g. Priya) cannot hoard >50% of wholesale.
        ordered_today = {
            tx.seller_id
            for tx in market.trade_ledger
            if tx.kind == "WHOLESALE" and tx.buyer_id == buyer.id and tx.day == day
        }
        ordered_recent_2d = {
            tx.seller_id
            for tx in market.trade_ledger
            if tx.kind == "WHOLESALE" and tx.buyer_id == buyer.id and (day - 2) <= tx.day < day
        }
        def _supplier_sort_key(s: VillagerState) -> tuple[int, int, int, int, int, str]:
            return (
                -_sup_rel_score(s.id),
                -s.inventory.get(VILLAGER_SIGNATURE_ITEM.get(s.id, ""), 0),
                market.prices[VILLAGER_SIGNATURE_ITEM[s.id]].current_price
                if VILLAGER_SIGNATURE_ITEM.get(s.id, "") in market.prices
                else BASE_ITEM_PRICES.get(VILLAGER_SIGNATURE_ITEM.get(s.id, ""), 12),
                0 if s.id in champs else 1,
                -s.craft_xp,
                s.id,
            )

        fresh_eligible = sorted(
            (s for s in eligible if s.id not in ordered_today and s.id not in ordered_recent_2d),
            key=_supplier_sort_key,
        )
        recent_eligible = sorted(
            (s for s in eligible if s.id not in ordered_today and s.id in ordered_recent_2d),
            key=_supplier_sort_key,
        )
        candidate_queue = [*fresh_eligible, *recent_eligible]

        orders_placed = 0
        # v2.28 REAL-V227-01: Allow up to 1 pragmatic wholesale order/day to a non-hostile rival (aff > -35)
        # with lower cash (< 80g) when only blocked by a rival trust<25 boycott, preventing permanent
        # 2-supplier wholesale monopolies when an eatery gets into rivalries with 6/8 artisans.
        rival_pragmatic_used = any(
            tx.kind == "WHOLESALE"
            and tx.buyer_id == buyer.id
            and tx.day == day
            and lookup_directed_affinity(relationships, tx.seller_id, buyer.id) <= -10
            for tx in market.trade_ledger
        )
        for sup in candidate_queue:
            if buyer.gold < 110 or orders_placed >= 2:
                break
            if sup.id in ordered_today:
                continue
            sig = VILLAGER_SIGNATURE_ITEM[sup.id]
            spec = ITEM_BY_ID[sig]
            price_entry = market.prices.get(sig)
            raw_price = price_entry.current_price if price_entry else BASE_ITEM_PRICES.get(sig, 12)
            allowed, unit_price, reason = evaluate_trade_relationship_policy(
                buyer_id=buyer.id,
                seller_id=sup.id,
                item_id=sig,
                base_unit_price=raw_price,
                conflicts=conflicts,
                relationships=relationships,
                is_player_trade=False,
                alliances=alliances,
                day=day,
            )
            used_pragmatic = False
            if (
                not allowed
                and not rival_pragmatic_used
                and sup.gold < 80
                and reason
                and reason.startswith("Trade Boycott:")
                and lookup_directed_affinity(relationships, sup.id, buyer.id) > -35
                and lookup_directed_affinity(relationships, buyer.id, sup.id) > -35
            ):
                allowed = True
                unit_price = max(1, int(round(raw_price * 1.20)))
                used_pragmatic = True
            if not allowed or buyer.gold < unit_price:
                continue
            new_b_gold, new_s_gold, _tx = execute_coin_trade(
                market=market,
                buyer_id=buyer.id,
                buyer_gold=buyer.gold,
                buyer_inv=buyer.inventory,
                seller_id=sup.id,
                seller_gold=sup.gold,
                seller_inv=sup.inventory,
                item_id=sig,
                quantity=1,
                day=day,
                game_minute=game_minute,
                kind="WHOLESALE",
                unit_price_override=unit_price,
                note=f"{buyer.name} placed wholesale supply order for {spec.name} from {sup.name}",
            )
            buyer.gold = new_b_gold
            sup.gold = new_s_gold
            # Consume kitchen/upkeep supply into shop operations so pantry never overflows stock cap
            if buyer.inventory.get(sig, 0) > 3:
                buyer.inventory[sig] -= 1
            buyer.reputation = clamp_need(buyer.reputation + 1)
            sup.reputation = clamp_need(sup.reputation + 1)
            award_craft_xp(sup, 2 if steward_policy_code == "ARTISAN_APPRENTICE_GRANT" else 1)
            ordered_today.add(sup.id)
            orders_placed += 1
            if used_pragmatic:
                rival_pragmatic_used = True
            notes.append(f"{buyer.name} ordered {spec.name} from {sup.name} ({unit_price}g).")
    return notes


def maybe_post_villager_town_notice(
    *,
    villagers: dict[str, VillagerState],
    market: MarketState,
    conflicts: list[VillageConflict],
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int,
) -> BulletinPost | None:
    """v2.7: Allow villagers to organically post trade ads & civic reactions (capped <= 2/day village-wide)."""
    organic_today = sum(
        1 for p in bulletin_board if p.day == day and p.post_id.startswith("post-villager-")
    )
    if organic_today >= 2:
        return None

    # 1. Recently resolved Town Council Vote civic reaction notice
    for c in conflicts:
        if c.status in ("RESOLVED", "COMPROMISED") and c.resolved_day == day and c.policy_effect:
            post_id = f"post-villager-vote-{c.conflict_id[-6:]}-d{day}"
            if any(p.post_id == post_id for p in bulletin_board):
                continue
            author_id = (c.side_a_ids[0] if c.winning_side == "side_a" and c.side_a_ids else (
                c.side_b_ids[0] if c.winning_side == "side_b" and c.side_b_ids else (
                    c.side_a_ids[0] if c.side_a_ids else None
                )
            ))
            author = villagers.get(author_id or "")
            if author is None:
                continue
            post = BulletinPost(
                postId=post_id,
                author=f"{author.name} ({author.role})",
                title=truncate_clean(f"Civic Update: {c.title}", 80),
                body=truncate_clean(
                    f"The Village Council has spoken: {c.policy_effect}. Let us keep Willowbrook thriving together.",
                    280,
                ),
                zoneId=ZoneId.TOWN_SQUARE,
                day=day,
                gameMinute=game_minute,
                readBy=[author.id],
            )
            bulletin_board.append(post)
            if len(bulletin_board) > 20:
                del bulletin_board[:-20]
            return post

    # 2. Artisan Shop Trade Ad when holding abundant signature stock (>= 7) and low cash (<= 55g)
    candidates = [
        v
        for v in villagers.values()
        if v.gold <= 55 and v.inventory.get(VILLAGER_SIGNATURE_ITEM.get(v.id, ""), 0) >= 7
    ]
    candidates.sort(key=lambda v: v.gold)
    for v in candidates:
        sig = VILLAGER_SIGNATURE_ITEM.get(v.id)
        if not sig or sig not in ITEM_BY_ID:
            continue
        post_id = f"post-villager-ad-{v.id[:6]}-d{day}"
        if any(p.post_id == post_id for p in bulletin_board):
            continue
        spec = ITEM_BY_ID[sig]
        price_entry = market.prices.get(sig)
        price = price_entry.current_price if price_entry else BASE_ITEM_PRICES.get(sig, 12)
        post = BulletinPost(
            postId=post_id,
            author=f"{v.name} ({v.role})",
            title=f"Shop Special: Fresh {spec.name} ({price}g)",
            body=(
                f"Plenty of fresh {spec.name} ready today ({v.inventory.get(sig, 0)} in stock at {price}g). "
                f"Stop by or barter fair craft goods!"
            ),
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            gameMinute=game_minute,
            readBy=[v.id],
        )
        bulletin_board.append(post)
        if len(bulletin_board) > 20:
            del bulletin_board[:-20]
        return post
    return None


def maybe_spawn_reconciliation_quest_and_thaw(
    *,
    villagers: dict[str, VillagerState],
    relationships: list[RelationshipEdge],
    conflicts: list[VillageConflict],
    quests: list[VillageQuest],
    active_events: list[WorldEvent],
    day: int,
) -> tuple[VillageQuest | None, int]:
    """v2.8: Spawn bounded Peace-Offering Reconciliation Quests for HOSTILE pairs & festival thaw after vote."""
    has_active_festival = any(e.active and e.kind in ("FESTIVAL", "MERCHANT") for e in active_events)
    active_opposing: set[frozenset[str]] = set()
    for c in conflicts:
        if c.status in ("ACTIVE", "ESCALATING"):
            for a in c.side_a_ids:
                for b in c.side_b_ids:
                    if a != b:
                        active_opposing.add(frozenset((a, b)))

    thawed = 0
    if has_active_festival:
        # v2.27 REAL-V226-03: Directed festival thaw — soften each hostile direction (<= -35) independently
        # so asymmetric grudges (e.g. tariq->bram -80 while avg=-34) still thaw during festivals.
        for edge in relationships:
            if frozenset((edge.source_id, edge.target_id)) in active_opposing:
                continue
            fwd_hostile = get_directed_affinity(edge, edge.source_id, edge.target_id) <= -35
            rev_hostile = get_directed_affinity(edge, edge.target_id, edge.source_id) <= -35
            if not fwd_hostile and not rev_hostile:
                continue
            if fwd_hostile:
                adjust_directed_relationship(
                    relationships,
                    edge.source_id,
                    edge.target_id,
                    delta_affinity=8,
                    delta_trust=2,
                    gossip="Shared festival fellowship softened old grudges",
                    count_interaction=False,
                )
            if rev_hostile:
                adjust_directed_relationship(
                    relationships,
                    edge.target_id,
                    edge.source_id,
                    delta_affinity=8,
                    delta_trust=2,
                    gossip="Shared festival fellowship softened old grudges",
                    count_interaction=False,
                )
            thawed += 1

    # v2.26 REAL-V225-04: Rotate stale OPEN Broker Peace quests (>= 8 days old or pair no longer hostile)
    hostile_pairs: set[frozenset[str]] = {
        frozenset((e.source_id, e.target_id)) for e in relationships if e.affinity <= -35
    }
    quests[:] = [
        q
        for q in quests
        if not (
            q.quest_id.startswith("quest-peace-")
            and q.status == "OPEN"
            and (
                (day - q.created_day) >= 8
                or frozenset((q.giver_id, q.target_villager_id)) not in hostile_pairs
            )
        )
    ]

    active_recon = [
        q for q in quests if q.status in ("OPEN", "ACTIVE") and q.quest_id.startswith("quest-peace-")
    ]
    if len(active_recon) >= 2:
        return None, thawed

    for edge in relationships:
        if edge.affinity > -35:
            continue
        if edge.source_id not in villagers or edge.target_id not in villagers:
            continue
        qid = f"quest-peace-{edge.source_id[:5]}-{edge.target_id[:5]}"
        if any(q.quest_id == qid for q in quests):
            continue
        va = villagers[edge.source_id]
        vb = villagers[edge.target_id]
        reward_item = VILLAGER_SIGNATURE_ITEM.get(va.id, "chamomile_tea")
        quest = VillageQuest(
            questId=qid,
            title=f"Broker Peace: {va.name} & {vb.name}",
            description=(
                f"Tensions hit an embargo between {va.name} and {vb.name} ({edge.affinity}). "
                f"Deliver Calming Chamomile Tea to {vb.name} to mend their rift and restore village trade!"
            ),
            giverId=va.id,
            targetVillagerId=vb.id,
            requiredItemId="chamomile_tea",
            rewardItemId=reward_item,
            status="OPEN",
            createdDay=day,
        )
        quests.append(quest)
        if len(quests) > 12:
            del quests[:-12]
        return quest, thawed
    return None, thawed


def maybe_award_seasonal_craft_champion(
    *,
    villagers: dict[str, VillagerState],
    market: MarketState,
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int,
    winner_out: dict[str, str] | None = None,
    recent_winners: list[str] | None = None,
) -> str | None:
    """v2.8/v2.13: On Day 5 & Day 10 of every 10-day season, celebrate Willowbrook's Artisan of the Season."""
    # v2.28 REAL-V227-02: 10-day cadence (D10, D20, D30...) matching one full season.
    season_day = ((day - 1) % 10) + 1
    if season_day != 10 or not villagers:
        return None
    post_id = f"post-champion-d{day}"
    if any(p.post_id == post_id for p in bulletin_board):
        return None

    # v2.23 BUG-V222-02: Exclude routine MEAL sales (Innkeeper competes for Culinary Champion at Harvest Fair),
    # weight craft_xp * 3, and apply a -40 repeat-winner penalty to the immediately prior champion.
    craft_sales_by_seller: dict[str, int] = {}
    for tx in market.trade_ledger:
        if tx.seller_id in villagers and tx.kind != "MEAL":
            craft_sales_by_seller[tx.seller_id] = craft_sales_by_seller.get(tx.seller_id, 0) + 1

    # v2.27 BUG-V226-02: Compute consecutive streak from persisted `recent_winners` (bulletin_board[-20:]
    # scrolls off every ~3 days, which previously wiped streak penalties to 0!). Fall back to bulletin scan if omitted.
    streak_by_id: dict[str, int] = {}
    streak_by_name: dict[str, int] = {}
    if recent_winners:
        last_id = recent_winners[-1]
        streak = 0
        for wid in reversed(recent_winners):
            if wid == last_id:
                streak += 1
            else:
                break
        if streak > 0:
            streak_by_id[last_id] = streak
    else:
        prev_champ_posts = sorted(
            (p for p in bulletin_board if p.post_id.startswith("post-champion-d") and p.day < day),
            key=lambda p: p.day,
            reverse=True,
        )
        if prev_champ_posts:
            prefix = "Artisan of the Season: "
            prev_name = ""
            for idx, p in enumerate(prev_champ_posts):
                if prefix not in p.title:
                    break
                nm = p.title.split(prefix, 1)[1].rstrip("!").strip()
                if idx == 0:
                    prev_name = nm
                    streak_by_name[nm] = 1
                elif nm == prev_name:
                    streak_by_name[nm] = streak_by_name.get(nm, 0) + 1
                else:
                    break

    # v2.25/v2.27/v2.28: Score per-season craft XP, cap wealth bonus at 30 so runaway gold doesn't lock
    # the trophy, and apply cumulative recent-win penalty (-30 per win in history + -20 immediately prior).
    use_season_xp = any(v.season_craft_xp > 0 for v in villagers.values())
    recent_list = list(recent_winners or [])
    last_winner_id = recent_list[-1] if recent_list else None

    def _artisan_penalty(v: VillagerState) -> int:
        if recent_list:
            cnt = recent_list.count(v.id)
            return cnt * 30 + (20 if v.id == last_winner_id else 0)
        return 40 * streak_by_id.get(v.id, streak_by_name.get(v.name, 0))

    winner = max(
        villagers.values(),
        key=lambda v: (
            craft_sales_by_seller.get(v.id, 0) * 12
            + (v.season_craft_xp if use_season_xp else v.craft_xp) * 3
            + v.reputation
            + min(30, v.gold // 10)
            - _artisan_penalty(v),
            v.id,
        ),
    )
    # v2.27 REAL-V226-02: Cap civic award reputation bonus at 85
    if winner.reputation < 85:
        winner.reputation = min(85, winner.reputation + 15)
    if winner_out is not None:
        winner_out["id"] = winner.id
        winner_out["name"] = winner.name
    apply_valence_boost(winner, 25, floor=45)
    if winner.needs.hunger > 18 and winner.needs.energy > 18 and winner.emotion_valence >= 10:
        winner.mood = "proud"
    prize_note = ""
    # v2.28 REAL-V227-02: Preserve the 18g Treasury floor across civic award payouts.
    avail_treasury = max(0, market.treasury_gold - 18)
    artisan_prize = 10 if avail_treasury >= 10 else (5 if avail_treasury >= 5 else 0)
    if artisan_prize > 0:
        market.treasury_gold -= artisan_prize
        winner.gold += artisan_prize
        prize_note = f" (awarded {artisan_prize}g from Village Treasury)"
    summary = (
        f"Seasonal Craft Fair Champion (Day {day}): {winner.name} ({winner.role}) "
        f"honored for outstanding craft & trade (reputation {winner.reputation}/100){prize_note}!"
    )
    bulletin_board.append(
        BulletinPost(
            postId=post_id,
            author="Willowbrook Civic Council",
            title=truncate_clean(f"🏆 Artisan of the Season: {winner.name}!", 80),
            body=truncate_clean(summary, 280),
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            gameMinute=game_minute,
            readBy=[winner.id],
        )
    )
    if len(bulletin_board) > 20:
        del bulletin_board[:-20]
    return summary


# =============================================================================
# v2.9: Cooperative Village Guild Projects (Exact Coin Conservation + Civic Buffs)
# =============================================================================


def create_initial_projects() -> list[CooperativeProject]:
    """Seed v2.10 paced multi-day cooperative village landmark builds (targetPoints=14..16)."""
    return [
        CooperativeProject(
            projectId="proj-creek-bridge",
            title="Willow Creek Footbridge Restoration",
            description=(
                "Pool Seasoned Oak Planks, Forged Iron Hinges, or construction wages with Darius & Bram "
                "to rebuild the scenic Willow Creek footbridge."
            ),
            targetPoints=14,
            progressPoints=0,
            requiredItems=["oak_planks", "iron_hinges"],
            leadBuilderId="darius-carpenter",
            contributors=[],
            status="ACTIVE",
            rewardBuff="Village Dedication Festival, +4 reputation & +10 grudge thaw",
        ),
        CooperativeProject(
            projectId="proj-square-canopy",
            title="Starlight Square Lantern Canopy",
            description=(
                "Pool Glazed Clay Lanterns, Woven Linen Cloaks, or artisan wages with Priya & Elena "
                "to string a weatherproof lantern canopy across Town Square."
            ),
            targetPoints=16,
            progressPoints=0,
            requiredItems=["glazed_lanterns", "linen_cloaks"],
            leadBuilderId="priya-potter",
            contributors=[],
            status="ACTIVE",
            rewardBuff="Evening Square Festival, +4 reputation & +10 grudge thaw",
        ),
    ]


_FOLLOWUP_GUILD_PROJECTS: tuple[dict[str, Any], ...] = (
    {
        "projectId": "proj-starlight-observatory",
        "title": "Starlight Library Observatory Dome",
        "description": (
            "Pool Starlight Almanacs, Seasoned Oak Planks, or construction wages with Owen & Darius "
            "to raise a timber-framed stargazing dome above Starlight Library."
        ),
        "targetPoints": 14,
        "requiredItems": ["starlight_almanac", "oak_planks"],
        "leadBuilderId": "owen-librarian",
        "rewardBuff": "Celestial Festival, +4 reputation & +10 grudge thaw",
    },
    {
        "projectId": "proj-harvest-granary",
        "title": "Willowbrook Harvest Granary Annex",
        "description": (
            "Pool Wild Meadow Berries, Forged Iron Hinges, or wages with Tariq & Clara "
            "to build a dry winter granary protecting village harvests from autumn gales."
        ),
        "targetPoints": 14,
        "requiredItems": ["wild_berries", "iron_hinges"],
        "leadBuilderId": "tariq-farmer",
        "rewardBuff": "Harvest Dedication Feast, +4 reputation & +10 grudge thaw",
    },
)


def maybe_spawn_followup_guild_project(
    *,
    projects: list[CooperativeProject],
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int,
) -> CooperativeProject | None:
    """v2.10/v2.13: Auto-spawn seasonal Guild Projects (repeating 4/season past Day 10, rolling cap 8)."""
    if any(p.status == "ACTIVE" for p in projects):
        return None
    season_num = ((day - 1) // 10) + 1
    existing_ids = {p.project_id for p in projects}
    if season_num == 1:
        if len(projects) >= 4:
            return None
        candidates: list[dict[str, Any]] = [dict(spec) for spec in _FOLLOWUP_GUILD_PROJECTS]
        suffix = ""
    else:
        base_templates = [
            {
                "projectId": p.project_id,
                "title": f"{p.title} (Season {season_num})",
                "description": p.description,
                "targetPoints": p.target_points,
                "requiredItems": list(p.required_items),
                "leadBuilderId": p.lead_builder_id,
                "rewardBuff": p.reward_buff,
            }
            for p in create_initial_projects()
        ]
        followup_templates = [
            {
                **dict(spec),
                "title": f"{spec['title']} (Season {season_num})",
            }
            for spec in _FOLLOWUP_GUILD_PROJECTS
        ]
        candidates = [*base_templates, *followup_templates]
        suffix = f"-s{season_num}"
    for spec in candidates:
        base_pid = str(spec["projectId"])
        pid = f"{base_pid}{suffix}" if suffix else base_pid
        if pid in existing_ids:
            continue
        created = CooperativeProject(
            projectId=pid,
            title=str(spec["title"]),
            description=str(spec["description"]),
            targetPoints=int(spec["targetPoints"]),
            progressPoints=0,
            requiredItems=list(spec["requiredItems"]),
            leadBuilderId=str(spec["leadBuilderId"]),
            contributors=[],
            status="ACTIVE",
            rewardBuff=str(spec.get("rewardBuff", "Dedication Festival, +4 reputation & +10 grudge thaw")),
        )
        projects.append(created)
        if len(projects) > 8:
            del projects[:-8]
        bulletin_board.append(
            BulletinPost(
                postId=f"post-newproj-{base_pid[-6:]}-d{day}",
                author="Willowbrook Guild Council",
                title=truncate_clean(f"🏗️ New Guild Project: {created.title}", 80),
                body=truncate_clean(
                    f"With earlier landmarks complete, the Guild proposes {created.title} ({created.target_points} pts). Contribute materials or 15g wages!",
                    280,
                ),
                zoneId=ZoneId.TOWN_SQUARE,
                day=day,
                gameMinute=game_minute,
                readBy=[],
            )
        )
        if len(bulletin_board) > 20:
            del bulletin_board[:-20]
        return created
    return None


def contribute_to_project(
    *,
    project: CooperativeProject,
    contributor_id: str,
    contributor_gold: int,
    contributor_inv: dict[str, int],
    villagers: dict[str, VillagerState],
    relationships: list[RelationshipEdge],
    active_events: list[WorldEvent],
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int,
    item_id: str | None = None,
    gold_amount: int = 0,
    market: MarketState | None = None,
) -> tuple[int, dict[str, object]]:
    """Apply a material or wage contribution to a CooperativeProject with strict gold conservation."""
    if project.status == "COMPLETED":
        raise ValueError(f"Project '{project.title}' is already completed")

    points_added = 0
    new_gold = contributor_gold
    desc_parts: list[str] = []

    if item_id:
        if item_id not in project.required_items:
            raise ValueError(f"{item_id} is not needed for {project.title} (needs {project.required_items})")
        if contributor_inv.get(item_id, 0) <= 0:
            raise ValueError(f"Insufficient {ITEM_BY_ID[item_id].name} to contribute")
        contributor_inv[item_id] -= 1
        if contributor_inv[item_id] <= 0:
            del contributor_inv[item_id]
        points_added += 2
        desc_parts.append(f"1x {ITEM_BY_ID[item_id].name}")

    if gold_amount > 0:
        if new_gold < gold_amount:
            raise ValueError(f"Insufficient gold ({new_gold}g < {gold_amount}g)")
        # v2.11 BUG-V210-03: Split construction wages between lead builder & lowest-gold helper (exact coin conservation!)
        lead = villagers.get(project.lead_builder_id)
        if lead is not None and lead.id != contributor_id:
            new_gold -= gold_amount
            helpers = sorted(
                [v for v in villagers.values() if v.id not in (contributor_id, lead.id)],
                key=lambda x: x.gold,
            )
            if helpers and gold_amount >= 2:
                lead_share = (gold_amount + 1) // 2
                helper_share = gold_amount - lead_share
                lead.gold += lead_share
                helpers[0].gold += helper_share
                desc_parts.append(f"{lead_share}g wages to {lead.name} & {helper_share}g to {helpers[0].name}")
            else:
                lead.gold += gold_amount
                desc_parts.append(f"{gold_amount}g builder wages to {lead.name}")
            points_added += max(1, gold_amount // 15)
        else:
            raise ValueError("Lead builder must contribute craft materials rather than paying themselves")

    if points_added <= 0:
        raise ValueError("Provide either a required itemId or positive goldAmount")

    project.progress_points = min(project.target_points, project.progress_points + points_added)
    cname = friendly_entity_name(contributor_id, {vid: v.name for vid, v in villagers.items()})
    if cname not in project.contributors:
        project.contributors.append(cname)
    if contributor_id in villagers:
        villagers[contributor_id].reputation = clamp_need(villagers[contributor_id].reputation + 3)
        award_craft_xp(villagers[contributor_id], 2)
    if project.lead_builder_id in villagers:
        award_craft_xp(villagers[project.lead_builder_id], 1)

    just_completed = False
    if project.progress_points >= project.target_points:
        just_completed = True
        project.status = "COMPLETED"
        project.completed_day = day
        # Dedication Festival + bounded village-wide reputation (+4), mood (+10) & grudge thaw!
        active_events.append(
            WorldEvent(
                eventId=_new_id(f"evt-proj-d{day}"),
                title=truncate_clean(f"Grand Opening: {project.title}", 100),
                description=truncate_clean(
                    f"Willowbrook celebrates completing {project.title} thanks to {', '.join(project.contributors[:5])}!",
                    240,
                ),
                kind="FESTIVAL",
                zoneId=ZoneId.TOWN_SQUARE,
                day=day,
                startMinute=game_minute,
                endMinute=min(1440, game_minute + 90),
                createdBy="village-guild",
                active=True,
            )
        )
        bulletin_board.append(
            BulletinPost(
                postId=f"post-project-{project.project_id[-6:]}-d{day}",
                author="Willowbrook Guild Council",
                title=truncate_clean(f"🏗️ Landmark Completed: {project.title}!", 80),
                body=truncate_clean(
                    f"Contributors ({', '.join(project.contributors[:6])}) completed {project.title}! {project.reward_buff}.",
                    280,
                ),
                zoneId=ZoneId.TOWN_SQUARE,
                day=day,
                gameMinute=game_minute,
                readBy=[],
            )
        )
        if len(bulletin_board) > 20:
            del bulletin_board[:-20]
        for v in villagers.values():
            v.reputation = clamp_need(v.reputation + 4)
            apply_valence_boost(v, 8)
            if v.needs.hunger > 20 and v.needs.energy > 20 and v.emotion_valence >= 10 and v.name in project.contributors:
                v.mood = "proud"
        if market is not None and market.treasury_gold >= 22:
            contrib_vs = [v for v in villagers.values() if v.name in project.contributors]
            contrib_vs.sort(key=lambda x: (x.gold, x.id))
            # v2.23/v2.28 REAL-V227-02: Cap completion bonus at 2 lowest-gold contributors (8g max) AND keep 18g Treasury floor.
            for cv in contrib_vs[:2]:
                if market.treasury_gold < 22:
                    break
                market.treasury_gold -= 4
                cv.gold += 4
                if cv.id == contributor_id:
                    # v2.17 BUG-V216-01: Keep returned new_gold in sync so callers writing `v.gold = new_g` don't erase the +4g bonus!
                    new_gold += 4
        # v2.11 BUG-V210-01: Scope grudge thaw (+4) to contributors so genuine rivalries endure realistically!
        contributor_ids = {v.id for v in villagers.values() if v.name in project.contributors}
        if "Rowan" in project.contributors:
            contributor_ids.add("player")
        for edge in relationships:
            if edge.affinity < 0 and (edge.source_id in contributor_ids or edge.target_id in contributor_ids):
                adjust_relationship(
                    relationships,
                    edge.source_id,
                    edge.target_id,
                    delta_affinity=4,
                    delta_trust=3,
                    gossip=f"Shared guild pride completing {project.title}",
                )

    return new_gold, {
        "project": project.model_dump(mode="json", by_alias=True),
        "pointsAdded": points_added,
        "summary": f"{cname} contributed {' & '.join(desc_parts)} to {project.title}.",
        "completed": just_completed,
    }


PROJECT_NPC_CONTRIB_COOLDOWN_MINS = 180


def maybe_villager_contribute_to_project(
    *,
    projects: list[CooperativeProject],
    villagers: dict[str, VillagerState],
    relationships: list[RelationshipEdge],
    active_events: list[WorldEvent],
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int,
    market: MarketState | None = None,
) -> str | None:
    """Allow hopeful villagers with surplus materials or cash (>= 125g) to organically build village landmarks (paced 180m cooldown)."""
    if game_minute < 480 or game_minute > 1200:
        return None
    active = [p for p in projects if p.status == "ACTIVE"]
    if not active:
        return None
    proj = active[0]
    now_total = (day - 1) * 1440 + game_minute
    if (now_total - proj.last_npc_contrib_minute) < PROJECT_NPC_CONTRIB_COOLDOWN_MINS:
        return None
    # Prefer material contribution first from a villager holding >= 4 of a required item
    for v in villagers.values():
        if v.emotion_valence < 0:
            continue
        for req_item in proj.required_items:
            if v.inventory.get(req_item, 0) >= 4:
                new_g, info = contribute_to_project(
                    project=proj,
                    contributor_id=v.id,
                    contributor_gold=v.gold,
                    contributor_inv=v.inventory,
                    villagers=villagers,
                    relationships=relationships,
                    active_events=active_events,
                    bulletin_board=bulletin_board,
                    day=day,
                    game_minute=game_minute,
                    item_id=req_item,
                    market=market,
                )
                v.gold = new_g
                proj.last_npc_contrib_minute = now_total
                return str(info["summary"])
    # Otherwise, a flush villager (>= 125g, not the lead builder) funds 15g in construction wages!
    flush = sorted(
        [v for v in villagers.values() if v.gold >= 125 and v.id != proj.lead_builder_id and v.emotion_valence >= 0],
        key=lambda x: -x.gold,
    )
    if flush:
        donor = flush[0]
        new_g, info = contribute_to_project(
            project=proj,
            contributor_id=donor.id,
            contributor_gold=donor.gold,
            contributor_inv=donor.inventory,
            villagers=villagers,
            relationships=relationships,
            active_events=active_events,
            bulletin_board=bulletin_board,
            day=day,
            game_minute=game_minute,
            gold_amount=15,
            market=market,
        )
        donor.gold = new_g
        proj.last_npc_contrib_minute = now_total
        return str(info["summary"])
    return None


def execute_caravan_exports(
    *,
    market: MarketState,
    villagers: dict[str, VillagerState],
    day: int,
    game_minute: int,
    player_gold: int = 100,
) -> tuple[int, int, list[str]]:
    """v2.16: Day 4 & Day 8 Traveling Caravan real external export faucet (strictly bounded by soft M1 cap).

    Buys surplus signature/artisan goods (leaving >= 2 local units), minting external gold into
    `totalExternalExportsGold`, depositing 15% stall duty (min 2g when gross >= 10g) into
    `treasuryGold`, and paying the remaining 85% to sellers.
    Returns `(gross_exported_gold, treasury_duty_gold, notes)`.
    """
    m1 = compute_total_money_supply(villagers, player_gold, market)
    if m1 >= GOLD_SUPPLY_SOFT_CAP:
        return 0, 0, []
    if m1 < 950:
        budget = 75
    elif m1 <= 1650:
        budget = 60
    elif m1 < 2000:
        budget = 35
    else:
        budget = 15
    budget = min(budget, GOLD_SUPPLY_SOFT_CAP - m1)

    gross_total = 0
    duty_total = 0
    notes: list[str] = []
    # v2.26 REAL-V225-01: Prioritize villagers with zero recent non-meal sales (and lowest seasonal XP)
    # so embargoed artisans stuck with unsold stock can still clear goods to the outside caravan.
    recent_sellers = {
        tx.seller_id
        for tx in market.trade_ledger
        if tx.kind != "MEAL" and tx.day >= max(1, day - 6)
    }
    sellers = sorted(
        villagers.values(),
        key=lambda v: (
            1 if v.id in recent_sellers else 0,
            v.season_craft_xp,
            -v.inventory.get(VILLAGER_SIGNATURE_ITEM.get(v.id, ""), 0),
            (day * 17 + len(v.id)) % 13,
            v.id,
        ),
    )
    for seller in sellers:
        if budget <= 0:
            break
        sig = VILLAGER_SIGNATURE_ITEM.get(seller.id)
        if not sig or sig not in _CARAVAN_EXPORT_ITEMS:
            continue
        qty_held = seller.inventory.get(sig, 0)
        if qty_held < 3:
            continue
        entry = market.prices.get(sig)
        unit_price = entry.current_price if entry else BASE_ITEM_PRICES.get(sig, 14)
        if seller.craft_mastery_tier == "GRANDMASTER":
            unit_price += 2
        elif seller.craft_mastery_tier == "MASTER":
            unit_price += 1
        if unit_price > budget:
            continue
        max_sell = min(2, qty_held - 2, budget // unit_price)
        if max_sell <= 0:
            continue
        gross = unit_price * max_sell
        # v2.17: 15% stall duty (min 2g when gross >= 10) keeps Village Treasury funded for prizes & Steward stipends.
        duty = max(2, (gross * 15) // 100) if gross >= 10 else 0
        net = gross - duty
        seller.inventory[sig] -= max_sell
        seller.gold += net
        market.treasury_gold += duty
        market.total_external_exports_gold += gross
        market.total_volume_gold += gross
        award_craft_xp(seller, max_sell)
        tx = TradeTransaction(
            txId=_new_id("tx-exp"),
            day=day,
            gameMinute=game_minute,
            buyerId="traveling-caravan",
            sellerId=seller.id,
            itemId=sig,
            quantity=max_sell,
            unitPrice=unit_price,
            totalGold=gross,
            kind="EXPORT",
            note=f"Caravan exported {max_sell}x {ITEM_BY_ID[sig].name} from {seller.name} ({net}g + {duty}g duty)",
        )
        market.trade_ledger = [*market.trade_ledger, tx][-40:]
        gross_total += gross
        duty_total += duty
        budget -= gross
        notes.append(f"{seller.name} {max_sell}× {ITEM_BY_ID[sig].name} ({gross}g)")

    market.total_money_supply_gold = compute_total_money_supply(villagers, player_gold, market)
    return gross_total, duty_total, notes


def maybe_spawn_traveling_caravan(
    *,
    market: MarketState,
    active_events: list[WorldEvent],
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int,
    villagers: dict[str, VillagerState] | None = None,
    player_gold: int = 100,
) -> WorldEvent | None:
    """v2.11/v2.13/v2.16: Spawn Traveling Merchant Caravan on Day 4 & Day 8 + settle bounded external exports."""
    season_day = ((day - 1) % 10) + 1
    if season_day not in (4, 8) or game_minute < 660 or game_minute > 960:
        return None
    caravan_id = f"evt-caravan-d{day}"
    if any(e.event_id == caravan_id for e in active_events):
        return None
    export_note = ""
    if villagers:
        gross, duty, exp_notes = execute_caravan_exports(
            market=market,
            villagers=villagers,
            day=day,
            game_minute=game_minute,
            player_gold=player_gold,
        )
        if gross > 0:
            export_note = f" Bought {gross}g exports ({duty}g duty): {', '.join(exp_notes[:3])}."
    evt = WorldEvent(
        eventId=caravan_id,
        title="🐪 Silk & Spice Traveling Merchant Caravan",
        description=truncate_clean(
            "Regional caravan traders set up wagons in Town Square, bidding on handmade lanterns, cloaks, ironwork, and trout!"
            + export_note,
            240,
        ),
        kind="MERCHANT",
        zoneId=ZoneId.TOWN_SQUARE,
        day=day,
        startMinute=game_minute,
        endMinute=min(1440, game_minute + 120),
        createdBy="traveling-caravan",
        active=True,
    )
    active_events.append(evt)
    for iid in ("glazed_lanterns", "linen_cloaks", "iron_hinges", "river_trout", "oak_planks"):
        entry = market.prices.get(iid)
        if entry is not None:
            entry.recent_demand = min(20, entry.recent_demand + 2)
    bulletin_board.append(
        BulletinPost(
            postId=f"post-caravan-d{day}",
            author="Caravan Master Zahra's Guild",
            title=truncate_clean(f"🐪 Day {day} Traveling Caravan Arrives!", 80),
            body=truncate_clean(
                "Out-of-town merchants are bidding for Willowbrook lanterns, cloaks, planks & ironwork in Town Square!"
                + export_note,
                280,
            ),
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            gameMinute=game_minute,
            readBy=[],
        )
    )
    if len(bulletin_board) > 20:
        del bulletin_board[:-20]
    return evt


# =============================================================================
# v2.12: Day 7 Harvest Fair Contest, Villager Celebration Days & Community Micro-Loans
# =============================================================================

_CULINARY_ROSTER: frozenset[str] = frozenset(
    {"clara-baker", "nora-innkeeper", "tariq-farmer", "mateo-fisher", "mei-herbalist"}
)
_ARTISAN_ROSTER: frozenset[str] = frozenset(
    {"bram-blacksmith", "darius-carpenter", "elena-tailor", "priya-potter", "owen-librarian"}
)


def run_seasonal_harvest_fair(
    *,
    villagers: dict[str, VillagerState],
    active_events: list[WorldEvent],
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int,
    market: MarketState | None = None,
    recent_culinary: list[str] | None = None,
    recent_artisan: list[str] | None = None,
) -> HarvestFairResult:
    """v2.12/v2.25/v2.27: Crown Day 7 Harvest Fair Culinary & Artisan Champions with persisted repeat penalties."""
    use_season_xp = any(v.season_craft_xp > 0 for v in villagers.values())
    prev_fair_posts = sorted(
        (p for p in bulletin_board if p.post_id.startswith("post-harvest-fair-d") and p.day < day),
        key=lambda p: p.day,
        reverse=True,
    )
    prev_fair_title = prev_fair_posts[0].title if prev_fair_posts else ""

    def _trailing_streak(history: list[str] | None, vid: str) -> int:
        if not history or history[-1] != vid:
            return 0
        cnt = 0
        for h in reversed(history):
            if h == vid:
                cnt += 1
            else:
                break
        return cnt

    def _score(v: VillagerState, history: list[str] | None) -> tuple[int, int, str]:
        xp_val = v.season_craft_xp if use_season_xp else v.craft_xp
        streak = _trailing_streak(history, v.id)
        if streak > 0:
            repeat_pen = 30 * streak
        elif not history and prev_fair_title and v.name in prev_fair_title:
            repeat_pen = 30
        else:
            repeat_pen = 0
        return (xp_val * 2 + v.reputation + sum(v.inventory.values()) * 3 - repeat_pen, v.gold, v.id)

    culinary_pool = [v for v in villagers.values() if v.id in _CULINARY_ROSTER] or list(villagers.values())
    artisan_pool = [v for v in villagers.values() if v.id in _ARTISAN_ROSTER] or list(villagers.values())
    cul_champ = max(culinary_pool, key=lambda v: _score(v, recent_culinary))
    art_champ = max(artisan_pool, key=lambda v: _score(v, recent_artisan))

    prize_each = 0
    if market is not None:
        # v2.28 REAL-V227-02: Preserve 18g Treasury floor across Harvest Fair payouts.
        avail_fair = max(0, market.treasury_gold - 18)
        if avail_fair >= 16:
            prize_each = 8
        elif avail_fair >= 8:
            prize_each = 4
    for champ in (cul_champ, art_champ):
        # v2.27 REAL-V226-02: Cap civic award reputation bonus at 85
        if champ.reputation < 85:
            champ.reputation = min(85, champ.reputation + 6)
        apply_valence_boost(champ, 18)
        if champ.needs.hunger > 20 and champ.needs.energy > 20 and champ.emotion_valence >= 10:
            champ.mood = "proud"
        if prize_each > 0 and market is not None and market.treasury_gold >= prize_each:
            market.treasury_gold -= prize_each
            champ.gold += prize_each

    summary = (
        f"Day {day} Harvest Fair crowned {cul_champ.name} (Culinary Champion) & "
        f"{art_champ.name} (Artisan Champion) with blue ribbons!"
    )
    active_events.append(
        WorldEvent(
            eventId=f"evt-harvest-fair-d{day}",
            title="🏅 Willowbrook Seasonal Harvest Fair & Craft Contest",
            description=truncate_clean(summary, 240),
            kind="FESTIVAL",
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            startMinute=game_minute,
            endMinute=min(1440, game_minute + 120),
            createdBy="village-guild",
            active=True,
        )
    )
    bulletin_board.append(
        BulletinPost(
            postId=f"post-harvest-fair-d{day}",
            author="Willowbrook Harvest Fair Judges",
            title=truncate_clean(f"🏅 Harvest Fair Champions: {cul_champ.name} & {art_champ.name}!", 80),
            body=truncate_clean(f"{summary} Neighbors celebrate the finest craftwork & cooking of the season!", 280),
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            gameMinute=game_minute,
            readBy=[],
        )
    )
    if len(bulletin_board) > 20:
        del bulletin_board[:-20]
    return HarvestFairResult(
        day=day,
        culinaryChampionId=cul_champ.id,
        culinaryChampionName=cul_champ.name,
        artisanChampionId=art_champ.id,
        artisanChampionName=art_champ.name,
        summary=summary,
    )


_CELEBRATION_DAY_BY_VILLAGER: dict[int, str] = {
    1: "priya-potter",
    2: "clara-baker",
    3: "bram-blacksmith",
    4: "mei-herbalist",
    5: "owen-librarian",
    6: "tariq-farmer",
    7: "nora-innkeeper",
    8: "darius-carpenter",
    9: "elena-tailor",
    10: "mateo-fisher",
}


def maybe_celebrate_villager_birthday(
    *,
    villagers: dict[str, VillagerState],
    relationships: list[RelationshipEdge],
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int,
) -> str | None:
    """v2.12 FEAT-V212-2: Organic friend-to-friend birthday/appreciation gift once per day."""
    if game_minute < 540 or game_minute > 1140:
        return None
    post_id = f"post-bday-d{day}"
    if any(p.post_id == post_id for p in bulletin_board):
        return None
    day_slot = ((day - 1) % 10) + 1
    celebrant_id = _CELEBRATION_DAY_BY_VILLAGER.get(day_slot)
    celebrant = villagers.get(celebrant_id or "")
    if celebrant is None:
        return None

    # Find warmest friend holding >= 2 of their signature craft item to gift!
    best_giver: VillagerState | None = None
    best_aff = 15
    for edge in relationships:
        if celebrant.id not in (edge.source_id, edge.target_id):
            continue
        other_id = edge.target_id if edge.source_id == celebrant.id else edge.source_id
        other = villagers.get(other_id)
        if other is None:
            continue
        sig = VILLAGER_SIGNATURE_ITEM.get(other.id)
        giver_aff = lookup_directed_affinity(relationships, other.id, celebrant.id)
        if sig and other.inventory.get(sig, 0) >= 2 and giver_aff > best_aff:
            best_aff = giver_aff
            best_giver = other
    if best_giver is None:
        return None

    gift_item = VILLAGER_SIGNATURE_ITEM[best_giver.id]
    best_giver.inventory[gift_item] -= 1
    celebrant.inventory[gift_item] = min(MAX_VILLAGER_ITEM_STOCK, celebrant.inventory.get(gift_item, 0) + 1)
    adjust_relationship(
        relationships,
        best_giver.id,
        celebrant.id,
        delta_affinity=10,
        delta_trust=2,
        gossip=f"Gifted {ITEM_BY_ID[gift_item].name} for {celebrant.name}'s Celebration Day!",
    )
    apply_valence_boost(celebrant, 14)
    if celebrant.needs.hunger > 20 and celebrant.needs.energy > 20 and celebrant.emotion_valence >= 10:
        celebrant.mood = "delighted"
    msg = f"{best_giver.name} gifted {ITEM_BY_ID[gift_item].name} to {celebrant.name} on their Celebration Day!"
    bulletin_board.append(
        BulletinPost(
            postId=post_id,
            author=f"{best_giver.name} ({best_giver.role})",
            title=truncate_clean(f"🎂 Happy Celebration Day, {celebrant.name}!", 80),
            body=truncate_clean(f"{msg} Wishing you warm hearths and thriving craft across Willowbrook!", 280),
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            gameMinute=game_minute,
            readBy=[best_giver.id, celebrant.id],
        )
    )
    if len(bulletin_board) > 20:
        del bulletin_board[:-20]
    return msg


def maybe_issue_or_repay_community_loan(
    *,
    villagers: dict[str, VillagerState],
    relationships: list[RelationshipEdge],
    loans: list[CommunityLoan],
    day: int,
) -> str | None:
    """v2.12 FEAT-V212-3: Cooperative 20g zero-interest neighbor micro-loans preserving exact 1,025g conservation."""
    # 1. Auto-repay active loans once borrower recovers >= 85g! (Late fee +3g if overdue >= 3 days.)
    for loan in loans:
        if loan.status != "ACTIVE":
            continue
        borrower = villagers.get(loan.borrower_id)
        lender = villagers.get(loan.lender_id)
        age_days = max(0, day - loan.issued_day)
        if age_days >= 3 and loan.interest_gold == 0:
            loan.interest_gold = 3
        repay_total = loan.amount_gold + loan.interest_gold
        # v2.27 BUG-V226-03: Lower repayment threshold from 85g -> max(50, repay_total + 25) so recovered
        # borrowers actually repay instead of sitting on 60-80g and defaulting on Day 10.
        if borrower and lender and borrower.gold >= max(50, repay_total + 25) and borrower.gold >= repay_total:
            borrower.gold -= repay_total
            lender.gold += repay_total
            loan.status = "REPAID"
            loan.repaid_day = day
            adjust_relationship(
                relationships,
                lender.id,
                borrower.id,
                delta_affinity=6,
                delta_trust=10 if loan.interest_gold == 0 else 8,
                gossip=f"Repaid {repay_total}g community loan in full",
            )
            borrower.reputation = clamp_need(borrower.reputation + 4)
            lender.reputation = clamp_need(lender.reputation + 2)
            fee_note = f" (incl. {loan.interest_gold}g late fee)" if loan.interest_gold > 0 else ""
            repay_note = f"{borrower.name} repaid {repay_total}g{fee_note} community loan to {lender.name}."
            borrower.known_gossip = [*borrower.known_gossip, repay_note][-8:]
            lender.known_gossip = [*lender.known_gossip, repay_note][-8:]
            return repay_note
        if borrower and lender and age_days >= 10:
            # v2.25 BUG-V224-05: Settle chronically overdue loans (>= 10 days) via partial recovery (preserving 15g food reserve)
            # and DEFAULTED status so lenders aren't stuck waiting forever and coin conservation remains exact.
            recovered = min(repay_total, max(0, borrower.gold - 15))
            borrower.gold -= recovered
            lender.gold += recovered
            loan.status = "DEFAULTED"
            loan.repaid_day = day
            adjust_directed_relationship(
                relationships,
                lender.id,
                borrower.id,
                delta_affinity=-14,
                delta_trust=-18,
                gossip=f"Defaulted on {repay_total}g loan after {age_days} days (recovered {recovered}g)",
            )
            adjust_directed_relationship(
                relationships,
                borrower.id,
                lender.id,
                delta_affinity=-4,
                delta_trust=-2,
                count_interaction=False,
            )
            borrower.reputation = max(0, borrower.reputation - 8)
            borrower.emotion_valence = max(-100, borrower.emotion_valence - 14)
            lender.emotion_valence = max(-100, lender.emotion_valence - 12)
            default_note = (
                f"Loan default: {borrower.name} defaulted on {repay_total}g owed to {lender.name} "
                f"after {age_days} days ({recovered}g recovered)."
            )
            borrower.known_gossip = [*borrower.known_gossip, default_note][-8:]
            lender.known_gossip = [*lender.known_gossip, default_note][-8:]
            return default_note
        if borrower and lender and age_days >= 3 and loan.overdue_warned_day != day:
            loan.overdue_warned_day = day
            # v2.15: Asymmetric overdue debt strain — lender loses far more trust than borrower resents reminder.
            adjust_directed_relationship(
                relationships,
                lender.id,
                borrower.id,
                delta_affinity=-5,
                delta_trust=-6,
                gossip=f"Overdue {repay_total}g loan ({age_days} days unpaid)",
            )
            adjust_directed_relationship(
                relationships,
                borrower.id,
                lender.id,
                delta_affinity=-2,
                delta_trust=-1,
                count_interaction=False,
            )
            borrower.emotion_valence = max(-100, borrower.emotion_valence - 6)
            lender.emotion_valence = max(-100, lender.emotion_valence - 5)
            overdue_note = f"Overdue debt: {borrower.name} still owes {lender.name} {repay_total}g (day {age_days})."
            borrower.known_gossip = [*borrower.known_gossip, overdue_note][-8:]
            lender.known_gossip = [*lender.known_gossip, overdue_note][-8:]
            return overdue_note

    # 2. Issue bounded (<= 2 active) 20g neighbor aid loan when someone dips < 35g & a friend holds >= 115g!
    active_loans = [ln for ln in loans if ln.status == "ACTIVE"]
    if len(active_loans) >= 2:
        return None
    active_borrowers = {ln.borrower_id for ln in active_loans}
    needy = sorted(
        [v for v in villagers.values() if v.gold < 35 and v.id not in active_borrowers],
        key=lambda x: x.gold,
    )
    if not needy:
        return None
    borrower = needy[0]
    lenders = sorted(
        [v for v in villagers.values() if v.id != borrower.id and v.gold >= 115],
        key=lambda x: (-lookup_directed_affinity(relationships, x.id, borrower.id), -x.gold, x.id),
    )
    for lender in lenders:
        # v2.27 BUG-V226-03: 15-day lender cooldown after a borrower defaults (no same-day re-lending!)
        recently_defaulted = any(
            ln.status == "DEFAULTED"
            and ln.lender_id == lender.id
            and ln.borrower_id == borrower.id
            and (day - (ln.repaid_day or ln.issued_day)) < 15
            for ln in loans
        )
        if recently_defaulted:
            continue
        aff = lookup_directed_affinity(relationships, lender.id, borrower.id)
        trust = lookup_directed_trust(relationships, lender.id, borrower.id)
        # v2.28 REAL-V227-01: Allow pragmatic loans from non-hostile neighbors (aff >= -10, trust >= 25),
        # not only Friends (aff >= 20, trust >= 40), so loans don't dry up completely after Day 7.
        if aff >= -10 and trust >= 25:
            amount = 20
            lender.gold -= amount
            borrower.gold += amount
            loans.append(
                CommunityLoan(
                    loanId=_new_id(f"loan-d{day}"),
                    lenderId=lender.id,
                    borrowerId=borrower.id,
                    amountGold=amount,
                    issuedDay=day,
                    status="ACTIVE",
                )
            )
            if len(loans) > 10:
                del loans[:-10]
            adjust_relationship(
                relationships,
                lender.id,
                borrower.id,
                delta_affinity=8,
                delta_trust=8,
                gossip=f"Extended a {amount}g zero-interest community loan to {borrower.name}",
            )
            lender.reputation = clamp_need(lender.reputation + 3)
            loan_note = f"{lender.name} extended a {amount}g zero-interest community loan to {borrower.name}."
            borrower.known_gossip = [*borrower.known_gossip, loan_note][-8:]
            lender.known_gossip = [*lender.known_gossip, loan_note][-8:]
            return loan_note
    return None


# v2.22: Balanced 10-villager upkeep cycle (every villager pays 4g/day & receives 4g/day = 0g/d structural drift)
# so wealth accumulation reflects trade, craft, exports, storms, loans, and conflicts rather than fixed wiring.
_UPKEEP_SUPPLIER_MAP: dict[str, tuple[str, str]] = {
    "clara-baker": ("darius-carpenter", "oven firewood"),
    "darius-carpenter": ("bram-blacksmith", "saw-blade honing"),
    "bram-blacksmith": ("tariq-farmer", "charcoal & straw"),
    "tariq-farmer": ("elena-tailor", "harvest sacks & twine"),
    "elena-tailor": ("mei-herbalist", "botanical dye roots"),
    "mei-herbalist": ("priya-potter", "clay tincture jars"),
    "priya-potter": ("owen-librarian", "glaze ledgers & parchment"),
    "owen-librarian": ("nora-innkeeper", "reading-room tallow & tea"),
    "nora-innkeeper": ("mateo-fisher", "river salt & fish broth"),
    "mateo-fisher": ("clara-baker", "dawn-watch sourdough rations"),
}


def apply_daily_upkeep_and_shocks(
    *,
    villagers: dict[str, VillagerState],
    weather_condition: WeatherType,
    day: int,
    bulletin_board: list[BulletinPost],
) -> list[str]:
    """v2.14 Req 8: Closed-loop daily shop upkeep (4g) & storm-damage repairs (10g) preserving exact gold sum."""
    notes: list[str] = []
    fee = 4
    for vid in sorted(villagers.keys()):
        v = villagers[vid]
        pair = _UPKEEP_SUPPLIER_MAP.get(vid)
        if not pair:
            continue
        sup_id, label = pair
        sup = villagers.get(sup_id)
        if sup is None or sup.id == v.id:
            continue
        if v.gold >= 25:
            v.gold -= fee
            sup.gold += fee
            notes.append(f"{v.name} paid {sup.name} {fee}g for daily {label}.")
        else:
            v.reputation = clamp_need(v.reputation - 2)
            v.emotion_valence = max(-100, v.emotion_valence - 5)
            v.emotion_drivers = [
                f"Missed {fee}g upkeep ({label})",
                *[d for d in v.emotion_drivers if "Missed" not in d],
            ][:4]
            notes.append(f"{v.name} could not afford {fee}g upkeep ({label}).")

    if weather_condition == WeatherType.THUNDERSTORM:
        darius = villagers.get("darius-carpenter")
        bram = villagers.get("bram-blacksmith")
        if darius and bram:
            targets = sorted(
                (v for v in villagers.values() if v.id not in ("darius-carpenter", "bram-blacksmith") and v.gold >= 30),
                key=lambda x: ((day * 31 + sum(ord(ch) for ch in x.id)) % 97, x.id),
            )
            repaired_names: list[str] = []
            for victim in targets[:2]:
                victim.gold -= 10
                darius.gold += 5
                bram.gold += 5
                victim.emotion_valence = max(-100, victim.emotion_valence - 8)
                repaired_names.append(victim.name)
                notes.append(f"Storm damage cost {victim.name} 10g (5g to Darius, 5g to Bram).")
            if repaired_names:
                bulletin_board.append(
                    BulletinPost(
                        postId=f"post-storm-repair-d{day}",
                        author="Willowbrook Weather Watch",
                        title=truncate_clean(f"⛈️ Storm Damage Repairs (Day {day})", 80),
                        body=truncate_clean(
                            f"Heavy gales damaged shutters for {', '.join(repaired_names)}; each paid 10g to Darius & Bram for urgent repairs.",
                            280,
                        ),
                        zoneId=ZoneId.TOWN_SQUARE,
                        day=day,
                        gameMinute=0,
                        readBy=[],
                    )
                )
                if len(bulletin_board) > 20:
                    del bulletin_board[:-20]
    return notes


def apply_daily_fiscal_policy_and_sinks(
    *,
    market: MarketState,
    villagers: dict[str, VillagerState],
    day: int,
    steward_policy_code: str | None = None,
    had_festival: bool = False,
    player_gold: int = 100,
) -> dict[str, Any]:
    """v2.16/v2.18: Daily progressive levy -> Village Treasury, Steward stipends, and bounded external import/road sinks.

    Strictly preserves `sum(villagers) + player_gold + treasury == initial + exports - sinks` and anchors M1 in
    roughly `[800g, 2200g]`.
    """
    _ = day
    levy_collected = 0
    stipends_paid = 0
    stipend_recipients: list[str] = []
    for vid in sorted(villagers.keys()):
        v = villagers[vid]
        # v2.27/v2.28 REAL-V227-01: Steeper upper progressive wealth levy brackets so runaway monopolies contribute fairly
        if v.gold >= 1000:
            tax = 24
        elif v.gold >= 800:
            tax = 16
        elif v.gold >= 600:
            tax = 10
        elif v.gold >= 350:
            tax = 6
        elif v.gold >= 220:
            tax = 4
        elif v.gold >= 130:
            tax = 2
        else:
            continue
        v.gold -= tax
        market.treasury_gold += tax
        levy_collected += tax

    if steward_policy_code == "FAIR_TRADE_REBATE" and market.treasury_gold >= 12:
        needy = sorted((v for v in villagers.values() if v.gold < 40), key=lambda x: (x.gold, x.id))
        if needy:
            grant = 4
            market.treasury_gold -= grant
            needy[0].gold += grant
            stipends_paid += grant
            stipend_recipients.append(f"{needy[0].name} (+{grant}g)")
            note = f"Received a {grant}g Steward hardship stipend from the Village Treasury."
            needy[0].known_gossip = [*needy[0].known_gossip, note][-8:]
    elif steward_policy_code == "ARTISAN_APPRENTICE_GRANT" and market.treasury_gold >= 12:
        apprentices = sorted((v for v in villagers.values() if v.craft_xp < 20), key=lambda x: (x.craft_xp, x.gold, x.id))
        if apprentices:
            grant = 4
            market.treasury_gold -= grant
            apprentices[0].gold += grant
            stipends_paid += grant
            stipend_recipients.append(f"{apprentices[0].name} (+{grant}g)")
            note = f"Received a {grant}g Artisan Apprentice Grant from the Village Treasury."
            apprentices[0].known_gossip = [*apprentices[0].known_gossip, note][-8:]
    elif steward_policy_code == "HARVEST_FESTIVAL_SPIRIT" and had_festival and market.treasury_gold >= 10:
        modest = sorted((v for v in villagers.values() if v.gold < 60), key=lambda x: (x.gold, x.id))
        for mv in modest[:2]:
            if market.treasury_gold < 3:
                break
            market.treasury_gold -= 3
            mv.gold += 3
            stipends_paid += 3
            stipend_recipients.append(f"{mv.name} (+3g)")
            note = "Received a 3g Festival Spirit stipend from the Village Treasury."
            mv.known_gossip = [*mv.known_gossip, note][-8:]

    m1 = compute_total_money_supply(villagers, player_gold, market)
    external_sink = 0
    if m1 > 900:
        if m1 <= 1150:
            target_sink = 3
        elif m1 <= 1500:
            target_sink = 6
        elif m1 <= 1850:
            target_sink = 12
        elif m1 <= 2100:
            target_sink = 22
        else:
            target_sink = 35
        target_sink = min(target_sink, max(0, m1 - GOLD_SUPPLY_SOFT_FLOOR))
        # v2.27 BUG-V226-04: ALWAYS preserve an 18g civic award reserve in the Treasury (even when M1 > 1,400g)
        # so Harvest Fair (16g), Steward stipends (12g), and Artisan (10g) prizes don't starve; spill excess onto
        # wealthy villagers (>= 250g first, then >= 180g) when M1 > 1,400g.
        available_treasury = max(0, market.treasury_gold - 18)
        from_treasury = min(available_treasury, target_sink)
        market.treasury_gold -= from_treasury
        external_sink += from_treasury
        shortfall = target_sink - from_treasury
        if shortfall > 0 and m1 > 1400:
            ultra_wealthy = sorted((v for v in villagers.values() if v.gold >= 250), key=lambda x: (-x.gold, x.id))
            for wv in ultra_wealthy:
                if shortfall <= 0:
                    break
                take = min(12, shortfall, wv.gold - 200)
                if take > 0:
                    wv.gold -= take
                    external_sink += take
                    shortfall -= take
            if shortfall > 0:
                wealthy = sorted(
                    (v for v in villagers.values() if 180 <= v.gold < 250), key=lambda x: (-x.gold, x.id)
                )
                for wv in wealthy:
                    if shortfall <= 0:
                        break
                    take = min(6, shortfall, wv.gold - 150)
                    if take > 0:
                        wv.gold -= take
                        external_sink += take
                        shortfall -= take
        market.total_external_sinks_gold += external_sink

    new_m1 = compute_total_money_supply(villagers, player_gold, market)
    market.total_money_supply_gold = new_m1
    return {
        "levyCollected": levy_collected,
        "stipendsPaid": stipends_paid,
        "stipendRecipients": stipend_recipients,
        "externalSink": external_sink,
        "moneySupply": new_m1,
    }
