"""Unit tests for SPEC-20261209-GAMEPLAY-UX-FIXES Steps 0–2:
- Real ES256 JWK cryptographic verification via PyJWT (BUG-00A)
- Gemini 4 Hydrogen output token budget & thinking headroom (BUG-00B)
- Non-occluding building roofs, interior target tiles & word-boundary memories (BUG-04, BUG-07)
- Fast-fail CognitiveConfigError & WebSocket DEGRADED broadcast on chat 503 (BUG-02)
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from agents.village_agent.agent import (
    CircuitBreaker,
    CognitiveConfigError,
    ModelRuntimeConfig,
    VillageCognitiveClient,
)
from world_sim.app import create_app
from world_sim.engine import VillageSimulation
from world_sim.models import CognitiveStatus, ZoneId
from world_sim.repository import SqliteWorldRepository
from world_sim.security import IAP_EXPECTED_ISSUER, _CachedJwkTransport, verify_iap_jwt
from world_sim.text_utils import format_conversation_memory, truncate_at_word_boundary
from world_sim.village_map import TILE_DOOR, ZONE_BY_ID, build_village_map


@dataclass
class _StubHttpResponse:
    status: int
    data: bytes


def _build_ec_keypair_and_jwk(kid: str = "test-ec-key-1") -> tuple[ec.EllipticCurvePrivateKey, dict]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = kid
    public_jwk["alg"] = "ES256"
    public_jwk["use"] = "sig"
    return private_key, {"keys": [public_jwk]}


def test_real_es256_iap_jwt_verification_and_jwk_caching() -> None:
    """BUG-00A regression guard: exercises real PyJWT ES256 JWK decoding without mocking verify_token."""
    private_key, jwk_set = _build_ec_keypair_and_jwk(kid="iap-key-2026")
    audience = "/projects/214780493554/locations/asia-southeast1/services/world-sim-gateway-nonprod"
    now = int(time.time())

    valid_token = jwt.encode(
        {
            "iss": IAP_EXPECTED_ISSUER,
            "aud": audience,
            "email": "admin@pantana.altostrat.com",
            "sub": "accounts.google.com:123456",
            "iat": now - 10,
            "exp": now + 600,
        },
        private_key,
        algorithm="ES256",
        headers={"kid": "iap-key-2026"},
    )

    fetch_count = 0

    def stub_inner(url: str, method: str = "GET", **_kwargs) -> _StubHttpResponse:
        nonlocal fetch_count
        fetch_count += 1
        return _StubHttpResponse(status=200, data=json.dumps(jwk_set).encode("utf-8"))

    transport = _CachedJwkTransport(ttl_sec=3600.0)
    transport._inner = stub_inner

    assert verify_iap_jwt(valid_token, audience, transport=transport) == "admin@pantana.altostrat.com"
    assert verify_iap_jwt(valid_token, audience, transport=transport) == "admin@pantana.altostrat.com"
    assert fetch_count == 1  # JWK Set cached cleanly across requests

    # Wrong audience rejected
    with pytest.raises((jwt.InvalidAudienceError, ValueError)):
        verify_iap_jwt(valid_token, "/projects/999/locations/asia-southeast1/services/other", transport=transport)

    # Wrong issuer rejected
    bad_iss = jwt.encode(
        {"iss": "https://accounts.google.com", "aud": audience, "email": "admin@pantana.altostrat.com", "exp": now + 600},
        private_key,
        algorithm="ES256",
        headers={"kid": "iap-key-2026"},
    )
    with pytest.raises(ValueError, match="Unexpected IAP JWT issuer"):
        verify_iap_jwt(bad_iss, audience, transport=transport)

    # Expired token rejected
    expired = jwt.encode(
        {"iss": IAP_EXPECTED_ISSUER, "aud": audience, "email": "admin@pantana.altostrat.com", "exp": now - 60},
        private_key,
        algorithm="ES256",
        headers={"kid": "iap-key-2026"},
    )
    with pytest.raises((jwt.ExpiredSignatureError, ValueError)):
        verify_iap_jwt(expired, audience, transport=transport)


def test_gemini_4_output_token_budget_default_and_clamping(monkeypatch) -> None:
    """BUG-00B regression guard: default 1024 tokens accommodates Gemini 4 LOW thinking headroom."""
    monkeypatch.delenv("MODEL_MAX_OUTPUT_TOKENS", raising=False)
    cfg = ModelRuntimeConfig.from_env()
    assert cfg.max_output_tokens == 1024

    monkeypatch.setenv("MODEL_MAX_OUTPUT_TOKENS", "50")
    assert ModelRuntimeConfig.from_env().max_output_tokens == 256

    monkeypatch.setenv("MODEL_MAX_OUTPUT_TOKENS", "9999")
    assert ModelRuntimeConfig.from_env().max_output_tokens == 4096

    monkeypatch.setenv("MODEL_MAX_OUTPUT_TOKENS", "not-an-int")
    assert ModelRuntimeConfig.from_env().max_output_tokens == 1024


def test_map_roofs_never_occlude_walkable_tiles_and_targets_avoid_doors() -> None:
    """BUG-04 regression guard: interior floor tiles have zero roof overhang and villagers avoid parking in doors."""
    vmap = build_village_map()
    roofs = vmap.layers["roofs"]
    ground = vmap.layers["ground"]

    for y in range(vmap.height):
        for x in range(vmap.width):
            if vmap.walkable[y][x]:
                assert roofs[y][x] == -1, f"Walkable tile ({x},{y}) occluded by roof tile {roofs[y][x]}"

    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    for zone_id in (ZoneId.BAKERY, ZoneId.FORGE, ZoneId.HERBAL_SHOP, ZoneId.INN, ZoneId.LIBRARY):
        z = ZONE_BY_ID[zone_id]
        for idx in range(6):
            target = sim._pick_zone_target_tile(zone_id, idx)
            assert vmap.walkable[target.y][target.x]
            assert roofs[target.y][target.x] == -1
            assert ground[target.y][target.x] != TILE_DOOR
            assert z.bounds["x"] <= target.x < z.bounds["x"] + z.bounds["width"]
            assert z.bounds["y"] <= target.y < z.bounds["y"] + z.bounds["height"]


def test_word_boundary_truncation_and_memory_formatting() -> None:
    """BUG-07 regression guard: no mid-word cuts or raw pipe separators in episodic memories."""
    sample = "Welcome in, Nora! You look like you could use a moment to rest and enjoy some warm stew."
    short = truncate_at_word_boundary(sample, 45)
    assert len(short) <= 45
    assert short.endswith("…")
    assert not short.endswith("ar…")

    mem = format_conversation_memory(
        "Lantern Inn",
        [
            ("Nora", "Welcome in, Clara! The herb stew is simmering nicely tonight."),
            ("Clara", "Smells wonderful! I brought a fresh rosemary sourdough loaf to share."),
        ],
    )
    assert "|" not in mem
    assert "Lantern Inn" in mem
    assert "Nora:" in mem and "Clara:" in mem


def test_missing_project_fast_fails_to_degraded_and_broadcasts_ws_update(monkeypatch) -> None:
    """BUG-02 regression guard: deterministic config failure fails fast on 1st call and pushes DEGRADED over WS."""
    monkeypatch.setenv("ENV", "local")
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.delenv("REQUIRE_LIVE_MODEL_ARMOR", raising=False)

    calls = 0

    def config_fail_gen(_cfg: ModelRuntimeConfig, _sys: str, _usr: str) -> str:
        nonlocal calls
        calls += 1
        raise CognitiveConfigError("GOOGLE_CLOUD_PROJECT is not set")

    cog = VillageCognitiveClient(
        config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "LOW", "", max_retries=2),
        generate_fn=config_fail_gen,
        circuit_breaker=CircuitBreaker(failure_threshold=2, recovery_timeout_sec=60.0),
    )
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"), cognitive_client=cog)
    app = create_app(simulation=sim, enable_background_loop=False)
    client = TestClient(app)

    with client.websocket_connect("/ws/world") as ws:
        init_msg = ws.receive_json()
        assert init_msg["snapshot"]["cognitiveStatus"] == "ONLINE"

        resp = client.post("/api/v1/villagers/clara-baker/chat", json={"message": "Hello Clara!"})
        assert resp.status_code == 503
        assert resp.json()["status"] == "UPSTREAM_UNAVAILABLE_DEGRADED"
        assert calls == 1  # Zero wasted retries on non-retryable config error
        assert cog.cognitive_status == CognitiveStatus.DEGRADED

        ws_update = ws.receive_json()
        assert ws_update["type"] == "world_tick"
        assert ws_update["snapshot"]["cognitiveStatus"] == "DEGRADED"
        assert ws_update["snapshot"]["cognitiveStatusDetail"]
