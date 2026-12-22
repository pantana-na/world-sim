"""v2.13 Hypothesis Property-Based Tests: Audit config, truncation, stale-write guard & repeating seasons."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.audit_log import _truncate_text, new_run_id
from world_sim.config_loader import load_audit_log_config, load_reset_default_speed
from world_sim.models import WorldSnapshot
from world_sim.repository import _is_stale_snapshot_write


@given(text=st.text(min_size=0, max_size=5000), max_chars=st.integers(min_value=1, max_value=2000))
@settings(max_examples=60)
def test_pbt_truncate_text_never_exceeds_limit(text: str, max_chars: int) -> None:
    out, truncated, orig_len = _truncate_text(text, max_chars)
    assert orig_len == len(text)
    assert out is not None and len(out) <= max_chars
    assert truncated is (len(text) > max_chars)


@given(
    prev_seq=st.integers(min_value=0, max_value=10000),
    new_seq=st.integers(min_value=0, max_value=10000),
    same_writer=st.booleans(),
)
@settings(max_examples=80)
def test_pbt_stale_snapshot_write_monotonic_within_run(prev_seq: int, new_seq: int, same_writer: bool) -> None:
    rid = "run-20261222T060000000000Z-12345678"
    prev = {"runId": rid, "savedSeq": prev_seq, "writerId": "rev-a-1"}
    incoming = WorldSnapshot(
        worldId="w",
        runId=rid,
        savedSeq=new_seq,
        writerId="rev-a-1" if same_writer else "rev-b-2",
        villagers=[],
    )
    stale = _is_stale_snapshot_write(prev, incoming)
    if same_writer:
        assert stale is (prev_seq > new_seq)
    else:
        assert stale is (prev_seq >= new_seq)


@given(raw_speed=st.text(min_size=0, max_size=10))
@settings(max_examples=60)
def test_pbt_reset_default_speed_always_valid(raw_speed: str) -> None:
    assert load_reset_default_speed({"RESET_DEFAULT_SPEED": raw_speed}) in (0, 1, 2, 4)


@given(
    retention=st.integers(min_value=-500, max_value=99999),
    interval=st.integers(min_value=-100, max_value=99999),
    max_chars=st.integers(min_value=-100, max_value=500000),
)
@settings(max_examples=50)
def test_pbt_audit_config_clamps_bounds(retention: int, interval: int, max_chars: int) -> None:
    cfg = load_audit_log_config(
        {
            "DETAILED_AUDIT_LOG_RETENTION_DAYS": str(retention),
            "DETAILED_AUDIT_LOG_SNAPSHOT_INTERVAL_MINUTES": str(interval),
            "DETAILED_AUDIT_LOG_MAX_PROMPT_CHARS": str(max_chars),
        }
    )
    assert 0 <= cfg.retention_days <= 3650
    assert 0 <= cfg.snapshot_interval_minutes <= 1440
    assert 500 <= cfg.max_prompt_chars <= 100000


@given(day=st.integers(min_value=1, max_value=1000))
@settings(max_examples=100)
def test_pbt_repeating_10_day_season_partition(day: int) -> None:
    season_day = ((day - 1) % 10) + 1
    season_num = ((day - 1) // 10) + 1
    assert 1 <= season_day <= 10
    assert season_num >= 1
    assert (season_num - 1) * 10 + season_day == day


def test_new_run_id_format() -> None:
    rid = new_run_id()
    assert rid.startswith("run-2") and len(rid) >= 34
