"""v2.11 Property-Based Tests (Hypothesis): Split Wage Conservation, Steward Vote Totality & Mastery Curve."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.civic_dynamics import run_village_steward_election
from world_sim.engine import VillageSimulation
from world_sim.market_and_conflicts import award_craft_xp, contribute_to_project
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


@settings(max_examples=25)
@given(wage=st.integers(min_value=1, max_value=60))
def test_pbt_split_project_wages_strictly_conserve_gold(wage: int) -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    total_before = sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values())
    new_gold, _ = contribute_to_project(
        project=sim.projects[0],
        contributor_id="player",
        contributor_gold=sim.player_avatar.gold,
        contributor_inv=sim.player_avatar.inventory,
        villagers=sim.villagers,
        relationships=sim.relationships,
        active_events=sim.active_events,
        bulletin_board=sim.bulletin_board,
        day=2,
        game_minute=600,
        gold_amount=wage,
    )
    sim.player_avatar.gold = new_gold
    assert sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values()) == total_before
    assert all(v.gold >= 0 for v in sim.villagers.values())


@settings(max_examples=20)
@given(
    reps=st.lists(st.integers(min_value=10, max_value=100), min_size=10, max_size=10),
    endorse_idx=st.integers(min_value=-1, max_value=9),
)
def test_pbt_steward_election_always_tallies_all_villagers(reps: list[int], endorse_idx: int) -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    vlist = list(sim.villagers.values())
    for v, r in zip(vlist, reps, strict=True):
        v.reputation = r
    endorsed = vlist[endorse_idx].id if endorse_idx >= 0 else None
    term = run_village_steward_election(
        villagers=sim.villagers,
        relationships=sim.relationships,
        alliances=sim.alliances,
        active_events=sim.active_events,
        bulletin_board=sim.bulletin_board,
        day=5,
        game_minute=720,
        endorsed_candidate_id=endorsed,
    )
    assert sum(term.vote_tallies.values()) == len(sim.villagers)
    assert term.steward_id in sim.villagers


@settings(max_examples=40)
@given(xp=st.integers(min_value=0, max_value=60))
def test_pbt_mastery_thresholds_exact(xp: int) -> None:
    v = create_initial_villagers()[0]
    v.craft_xp = 0
    tier = award_craft_xp(v, xp)
    if xp >= 28:
        assert tier == "GRANDMASTER"
    elif xp >= 16:
        assert tier == "MASTER"
    elif xp >= 6:
        assert tier == "JOURNEYMAN"
    else:
        assert tier == "APPRENTICE"
