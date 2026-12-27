"""v2.16 Property-Based Tests: Exact semi-open gold ledger accounting & M1 bounds across multi-season cycles."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.living_world import seed_villager_inventories
from world_sim.market_and_conflicts import (
    GOLD_SUPPLY_SOFT_CAP,
    GOLD_SUPPLY_SOFT_FLOOR,
    INITIAL_WORLD_GOLD,
    apply_daily_fiscal_policy_and_sinks,
    compute_total_money_supply,
    create_initial_market,
    execute_caravan_exports,
    execute_caravan_imports,
    recompute_market_prices,
    seed_villager_economy_and_wants,
    verify_gold_ledger_invariant,
)
from world_sim.models import WeatherState, WeatherType
from world_sim.roster import create_initial_villagers


@settings(max_examples=40)
@given(
    num_days=st.integers(min_value=5, max_value=40),
    policy=st.sampled_from([None, "FAIR_TRADE_REBATE", "ARTISAN_APPRENTICE_GRANT", "HARVEST_FESTIVAL_SPIRIT"]),
    extra_stock=st.integers(min_value=0, max_value=4),
)
def test_pbt_semi_open_gold_ledger_invariant_and_soft_bounds(
    num_days: int,
    policy: str | None,
    extra_stock: int,
) -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(vs)
    seed_villager_economy_and_wants(vs)
    mkt = create_initial_market(vs)
    player_gold = INITIAL_WORLD_GOLD - sum(v.gold for v in vs.values()) - mkt.treasury_gold

    weather = WeatherState(condition=WeatherType.SUNNY, temperatureC=22, description="Sunny")
    for day in range(1, num_days + 1):
        # Replenish artisan stock simulating ongoing production
        if extra_stock > 0 and day % 3 == 0:
            for v in vs.values():
                for iid in list(v.inventory.keys()):
                    v.inventory[iid] = min(10, v.inventory[iid] + extra_stock)
        recompute_market_prices(mkt, vs, weather, [], player_gold=player_gold)
        if ((day - 1) % 10) + 1 in (4, 8):
            execute_caravan_exports(market=mkt, villagers=vs, day=day, game_minute=720, player_gold=player_gold)
            execute_caravan_imports(market=mkt, villagers=vs, conflicts=[], relationships=[], day=day, game_minute=720, player_gold=player_gold)
        apply_daily_fiscal_policy_and_sinks(
            market=mkt,
            villagers=vs,
            day=day,
            steward_policy_code=policy,
            had_festival=(day % 7 == 0),
            player_gold=player_gold,
        )
        ok, actual, expected = verify_gold_ledger_invariant(vs, player_gold, mkt)
        assert ok, f"Day {day}: M1={actual} != expected={expected}"
        m1 = compute_total_money_supply(vs, player_gold, mkt)
        assert GOLD_SUPPLY_SOFT_FLOOR <= m1 <= GOLD_SUPPLY_SOFT_CAP
        assert mkt.treasury_gold >= 0
        assert all(v.gold >= 0 for v in vs.values())
