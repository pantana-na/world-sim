"""v2.15 Property-Based Tests: Directed relationship symmetry, clamping & average invariants."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.living_world import (
    adjust_directed_relationship,
    adjust_relationship,
    get_directed_affinity,
    get_directed_trust,
    hostility_tier_for_affinity,
)
from world_sim.models import RelationshipEdge


@settings(max_examples=80)
@given(
    ops=st.lists(
        st.tuples(
            st.sampled_from(["fwd", "rev", "sym"]),
            st.integers(min_value=-40, max_value=40),
            st.integers(min_value=-30, max_value=30),
        ),
        min_size=1,
        max_size=25,
    )
)
def test_directed_relationship_bounds_and_average_invariant(ops: list[tuple[str, int, int]]) -> None:
    edges: list[RelationshipEdge] = []
    a, b = "bram-blacksmith", "clara-baker"
    for kind, da, dt in ops:
        if kind == "fwd":
            before_rev_a = get_directed_affinity(edges[0], b, a) if edges else 15
            before_rev_t = get_directed_trust(edges[0], b, a) if edges else 30
            edge = adjust_directed_relationship(edges, a, b, delta_affinity=da, delta_trust=dt)
            assert get_directed_affinity(edge, b, a) == before_rev_a
            assert get_directed_trust(edge, b, a) == before_rev_t
        elif kind == "rev":
            before_fwd_a = get_directed_affinity(edges[0], a, b) if edges else 15
            before_fwd_t = get_directed_trust(edges[0], a, b) if edges else 30
            edge = adjust_directed_relationship(edges, b, a, delta_affinity=da, delta_trust=dt)
            assert get_directed_affinity(edge, a, b) == before_fwd_a
            assert get_directed_trust(edge, a, b) == before_fwd_t
        else:
            edge = adjust_relationship(edges, a, b, delta_affinity=da, delta_trust=dt)

        assert len(edges) == 1
        fwd_a = get_directed_affinity(edge, a, b)
        rev_a = get_directed_affinity(edge, b, a)
        fwd_t = get_directed_trust(edge, a, b)
        rev_t = get_directed_trust(edge, b, a)
        assert -100 <= fwd_a <= 100 and -100 <= rev_a <= 100
        assert 0 <= fwd_t <= 100 and 0 <= rev_t <= 100
        assert edge.affinity == int(round((fwd_a + rev_a) / 2))
        assert edge.trust == int(round((fwd_t + rev_t) / 2))
        assert edge.hostility_tier == hostility_tier_for_affinity(edge.affinity)
