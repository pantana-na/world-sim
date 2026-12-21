"""v2.8 Property-Based Tests (Hypothesis): Weather Yield Stock Bounds & Reconciliation Thaw Bounds."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.living_world import MAX_VILLAGER_ITEM_STOCK, produce_villager_work_item
from world_sim.models import ActivityType, WeatherType
from world_sim.roster import create_initial_villagers


@given(
    start_qty=st.integers(min_value=0, max_value=MAX_VILLAGER_ITEM_STOCK),
    weather=st.sampled_from(list(WeatherType)),
)
@settings(max_examples=40, deadline=None)
def test_pbt_weather_production_never_exceeds_max_stock_cap(start_qty: int, weather: WeatherType) -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    for vid in ("tariq-farmer", "bram-blacksmith", "mateo-fisher", "priya-potter"):
        v = villagers[vid]
        v.activity = ActivityType.WORKING
        v.current_zone = v.work_zone
        from world_sim.living_world import VILLAGER_SIGNATURE_ITEM

        sig = VILLAGER_SIGNATURE_ITEM[vid]
        v.inventory[sig] = start_qty
        produce_villager_work_item(v, weather_condition=weather)
        assert start_qty <= v.inventory[sig] <= MAX_VILLAGER_ITEM_STOCK
