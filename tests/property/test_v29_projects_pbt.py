"""v2.9 Property-Based Tests (Hypothesis): Strict Gold Conservation on Cooperative Guild Project Contributions."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.market_and_conflicts import contribute_to_project, create_initial_projects
from world_sim.roster import create_initial_villagers


@given(
    start_gold=st.integers(min_value=15, max_value=120),
    wage=st.integers(min_value=15, max_value=60),
)
@settings(max_examples=35, deadline=None)
def test_pbt_project_wage_contributions_strictly_conserve_total_village_gold(
    start_gold: int,
    wage: int,
) -> None:
    actual_wage = min(start_gold, wage)
    villagers = {v.id: v for v in create_initial_villagers()}
    projects = create_initial_projects()
    proj = projects[0]
    total_before = start_gold + sum(v.gold for v in villagers.values())

    new_gold, _res = contribute_to_project(
        project=proj,
        contributor_id="player",
        contributor_gold=start_gold,
        contributor_inv={},
        villagers=villagers,
        relationships=[],
        active_events=[],
        bulletin_board=[],
        day=2,
        game_minute=600,
        gold_amount=actual_wage,
    )
    total_after = new_gold + sum(v.gold for v in villagers.values())
    assert total_before == total_after
    assert new_gold >= 0
    assert 0 <= proj.progress_points <= proj.target_points
