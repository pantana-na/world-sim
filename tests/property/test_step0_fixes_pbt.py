"""Property-Based Tests (Hypothesis) for SPEC-20261209-GAMEPLAY-UX-FIXES Steps 0–2."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from hypothesis import given, settings
from hypothesis import strategies as st

from agents.village_agent.agent import (
    MAX_OUTPUT_TOKENS,
    MIN_OUTPUT_TOKENS,
    CircuitBreaker,
    ModelRuntimeConfig,
)
from world_sim.engine import VillageSimulation
from world_sim.models import ZoneId
from world_sim.repository import SqliteWorldRepository
from world_sim.security import IAP_EXPECTED_ISSUER, _CachedJwkTransport, verify_iap_jwt
from world_sim.text_utils import truncate_at_word_boundary
from world_sim.village_map import build_village_map

_EC_PRIV = ec.generate_private_key(ec.SECP256R1())
_EC_JWK = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(_EC_PRIV.public_key()))
_EC_JWK.update({"kid": "pbt-ec-1", "alg": "ES256", "use": "sig"})
_JWK_PAYLOAD = json.dumps({"keys": [_EC_JWK]}).encode("utf-8")


@dataclass
class _Resp:
    status: int
    data: bytes


def _make_transport() -> _CachedJwkTransport:
    t = _CachedJwkTransport(ttl_sec=3600.0)
    t._inner = lambda _url, method="GET", **_kw: _Resp(status=200, data=_JWK_PAYLOAD)
    return t


@settings(max_examples=25, deadline=None)
@given(
    aud=st.text(min_size=1, max_size=40),
    iss=st.text(min_size=0, max_size=40),
    email=st.text(min_size=0, max_size=30),
)
def test_pbt_iap_es256_strict_claim_enforcement(aud: str, iss: str, email: str) -> None:
    expected_aud = "/projects/214780493554/locations/asia-southeast1/services/world-sim-gateway-nonprod"
    now = int(time.time())
    token = jwt.encode(
        {"iss": iss, "aud": aud, "email": email, "exp": now + 300},
        _EC_PRIV,
        algorithm="ES256",
        headers={"kid": "pbt-ec-1"},
    )
    transport = _make_transport()
    should_pass = aud == expected_aud and iss == IAP_EXPECTED_ISSUER and bool(email.strip())
    if should_pass:
        assert verify_iap_jwt(token, expected_aud, transport=transport) == email.strip()
    else:
        with pytest.raises((jwt.PyJWTError, ValueError)):
            verify_iap_jwt(token, expected_aud, transport=transport)


@settings(max_examples=35)
@given(raw_budget=st.integers(min_value=-5000, max_value=50000))
def test_pbt_max_output_tokens_always_clamped(raw_budget: int) -> None:
    import os

    prev = os.environ.get("MODEL_MAX_OUTPUT_TOKENS")
    try:
        os.environ["MODEL_MAX_OUTPUT_TOKENS"] = str(raw_budget)
        cfg = ModelRuntimeConfig.from_env()
        assert MIN_OUTPUT_TOKENS <= cfg.max_output_tokens <= MAX_OUTPUT_TOKENS
    finally:
        if prev is None:
            os.environ.pop("MODEL_MAX_OUTPUT_TOKENS", None)
        else:
            os.environ["MODEL_MAX_OUTPUT_TOKENS"] = prev


@settings(max_examples=40)
@given(
    zone_id=st.sampled_from(list(ZoneId)),
    villager_index=st.integers(min_value=0, max_value=100),
)
def test_pbt_zone_target_tiles_always_walkable_and_unoccluded(zone_id: ZoneId, villager_index: int) -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    vmap = build_village_map()
    target = sim._pick_zone_target_tile(zone_id, villager_index)
    assert vmap.walkable[target.y][target.x]
    assert vmap.layers["roofs"][target.y][target.x] == -1


@settings(max_examples=50)
@given(text=st.text(min_size=0, max_size=400), max_len=st.integers(min_value=12, max_value=160))
def test_pbt_truncate_at_word_boundary_invariants(text: str, max_len: int) -> None:
    out = truncate_at_word_boundary(text, max_len)
    assert len(out) <= max_len
    assert all(ord(ch) >= 32 and ord(ch) != 127 for ch in out)


@settings(max_examples=35)
@given(
    events=st.lists(
        st.sampled_from(["transient_fail", "config_fail", "success"]),
        min_size=1,
        max_size=25,
    )
)
def test_pbt_circuit_breaker_config_fail_and_recovery(events: list[str]) -> None:
    cb = CircuitBreaker(failure_threshold=2, recovery_timeout_sec=60.0)
    for ev in events:
        if ev == "transient_fail":
            cb.record_failure()
        elif ev == "config_fail":
            cb.trip_open()
            assert not cb.is_healthy()
        elif ev == "success":
            cb.record_success()
            assert cb.is_healthy()
