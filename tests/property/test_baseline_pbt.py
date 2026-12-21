"""Phase 2 Step 2.0 Generative Property-Based Tests (Hypothesis) locking in baseline invariants."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from agents.village_agent.guardrails import after_model_callback, tokenize_pii
from world_sim.config_loader import load_unified_config
from world_sim.models import ActivityType, ScheduleMutation, ZoneId
from world_sim.roster import create_initial_villagers
from world_sim.schedule_planner import apply_same_day_schedule_mutation
from world_sim.security import SlidingWindowRateLimiter
from world_sim.village_map import all_walkable_coords, astar_path, build_village_map

_ZONES = list(ZoneId)
_NON_WALKING_ACTIVITIES = [a for a in ActivityType if a != ActivityType.WALKING]
_CLARA_BASE = create_initial_villagers()[0].schedule
_VMAP = build_village_map()
_WALKABLE_TILES = all_walkable_coords(_VMAP.walkable)


@settings(max_examples=40)
@given(
    cur_min=st.integers(min_value=0, max_value=1439),
    start_min=st.integers(min_value=0, max_value=1439),
    duration=st.integers(min_value=1, max_value=300),
    zone=st.sampled_from(_ZONES),
    activity=st.sampled_from(_NON_WALKING_ACTIVITIES),
)
def test_pbt_schedule_mutation_preserves_full_day_contiguity(
    cur_min: int,
    start_min: int,
    duration: int,
    zone: ZoneId,
    activity: ActivityType,
) -> None:
    end_min = min(1440, start_min + duration)
    if end_min <= start_min:
        return
    mut = ScheduleMutation(
        startMinute=start_min,
        endMinute=end_min,
        zoneId=zone,
        activity=activity,
        description="Adapted activity",
        reason="Conversation inspired change",
    )
    result, _applied = apply_same_day_schedule_mutation(_CLARA_BASE, mut, cur_min)
    assert result[0].start_minute == 0
    assert result[-1].end_minute == 1440
    for prev, nxt in zip(result, result[1:], strict=False):
        assert prev.end_minute == nxt.start_minute
        assert prev.end_minute > prev.start_minute


@settings(max_examples=30)
@given(
    a_idx=st.integers(min_value=0, max_value=len(_WALKABLE_TILES) - 1),
    b_idx=st.integers(min_value=0, max_value=len(_WALKABLE_TILES) - 1),
)
def test_pbt_astar_paths_are_walkable_and_4_neighbor_adjacent(a_idx: int, b_idx: int) -> None:
    start = _WALKABLE_TILES[a_idx]
    goal = _WALKABLE_TILES[b_idx]
    path = astar_path(start, goal, _VMAP.walkable)
    assert path, f"Expected connected village map path between {start} and {goal}"
    assert path[0] == start
    assert path[-1] == goal
    for step in path:
        assert _VMAP.walkable[step.y][step.x] is True
    for p1, p2 in zip(path, path[1:], strict=False):
        assert abs(p1.x - p2.x) + abs(p1.y - p2.y) == 1


@settings(max_examples=40)
@given(
    local_part=st.from_regex(r"[a-z]{3,8}", fullmatch=True),
    domain=st.from_regex(r"[a-z]{3,8}", fullmatch=True),
    ssn_a=st.integers(min_value=100, max_value=999),
    ssn_b=st.integers(min_value=10, max_value=99),
    ssn_c=st.integers(min_value=1000, max_value=9999),
)
def test_pbt_pii_never_survives_dlp_tokenization(
    local_part: str,
    domain: str,
    ssn_a: int,
    ssn_b: int,
    ssn_c: int,
) -> None:
    email = f"{local_part}@{domain}.invalid"
    ssn = f"{ssn_a}-{ssn_b}-{ssn_c}"
    cleaned, count = tokenize_pii(f"Reach {email} with SSN {ssn}")
    assert email not in cleaned
    assert ssn not in cleaned
    assert count >= 2


@settings(max_examples=30)
@given(
    host=st.from_regex(r"[a-z]{3,10}\.(invalid|example|test)", fullmatch=True),
    path=st.from_regex(r"[a-z0-9/]{1,12}", fullmatch=True),
)
def test_pbt_outbound_urls_and_markdown_images_stripped(host: str, path: str) -> None:
    url = f"https://{host}/{path}"
    payload = f"Hello neighbor ![img]({url}) visit {url}"
    cleaned = after_model_callback(payload).sanitized_text
    assert host not in cleaned
    assert "https://" not in cleaned
    assert "![" not in cleaned


@settings(max_examples=30)
@given(
    limit=st.integers(min_value=1, max_value=15),
    attempts=st.integers(min_value=1, max_value=30),
)
def test_pbt_rate_limiter_never_exceeds_window_cap(limit: int, attempts: int) -> None:
    rl = SlidingWindowRateLimiter(max_requests=limit, window_sec=60.0)
    allowed = sum(1 for i in range(attempts) if rl.check_and_record("user@example.com", now=1000.0 + i * 0.1))
    assert allowed == min(limit, attempts)


@settings(max_examples=25)
@given(
    proj=st.from_regex(r"[a-z][a-z0-9-]{5,18}[a-z0-9]", fullmatch=True),
    bad_principal=st.sampled_from(["anonymous", "public", "unprefixed@example.com", "user:", ""]),
)
def test_pbt_config_loader_enforces_isolation_and_zero_trust(proj: str, bad_principal: str) -> None:
    same_env = {
        "NONPROD_GCP_PROJECT": proj,
        "NONPROD_CLOUD_RUN_SERVICE": "svc-nonprod",
        "NONPROD_IAP_ALLOWED_PRINCIPALS": "user:a@example.com",
        "PROD_GCP_PROJECT": proj,
        "PROD_CLOUD_RUN_SERVICE": "svc-prod",
        "PROD_IAP_ALLOWED_PRINCIPALS": "group:b@example.com",
    }
    try:
        load_unified_config(same_env)
        raise AssertionError("Expected ValueError for colliding nonprod/prod project")
    except ValueError:
        pass

    bad_env = dict(same_env)
    bad_env["PROD_GCP_PROJECT"] = f"{proj[:18]}-p"
    bad_env["NONPROD_IAP_ALLOWED_PRINCIPALS"] = bad_principal
    try:
        load_unified_config(bad_env)
        raise AssertionError(f"Expected ValueError for bad principal {bad_principal!r}")
    except ValueError:
        pass
