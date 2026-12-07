"""Step 2 Generative Property-Based Tests (Hypothesis): DLP email/phone/SSN redaction, URL stripping & turn caps."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from agents.village_agent.agent import ModelRuntimeConfig, VillageCognitiveClient
from agents.village_agent.guardrails import after_model_callback, tokenize_pii
from world_sim.models import MAX_DIALOGUE_TURNS
from world_sim.roster import create_initial_villagers


@given(
    local_part=st.from_regex(r"[a-z]{3,10}", fullmatch=True),
    domain=st.from_regex(r"[a-z]{3,8}\.(com|org|net)", fullmatch=True),
    prefix=st.text(alphabet=st.characters(whitelist_categories=("L", "Z")), max_size=30),
)
@settings(max_examples=60)
def test_pbt_zero_raw_email_survives_dlp_tokenizer(local_part, domain, prefix) -> None:
    email = f"{local_part}@{domain}"
    sanitized, count = tokenize_pii(f"{prefix} {email} thanks")
    assert email not in sanitized
    assert count >= 1


@given(
    area=st.integers(min_value=200, max_value=999),
    mid=st.integers(min_value=200, max_value=999),
    last=st.integers(min_value=1000, max_value=9999),
    ssn_a=st.integers(min_value=100, max_value=899),
    ssn_b=st.integers(min_value=10, max_value=99),
    ssn_c=st.integers(min_value=1000, max_value=9999),
)
@settings(max_examples=60)
def test_pbt_zero_raw_phone_or_ssn_survives_dlp_tokenizer(area, mid, last, ssn_a, ssn_b, ssn_c) -> None:
    phone = f"{area}-{mid}-{last}"
    ssn = f"{ssn_a}-{ssn_b}-{ssn_c}"
    sanitized, count = tokenize_pii(f"Call {phone} or check {ssn}")
    assert phone not in sanitized
    assert ssn not in sanitized
    assert count >= 2


@given(
    host=st.from_regex(r"[a-z]{3,10}\.(com|io|dev)", fullmatch=True),
    path=st.from_regex(r"[a-z0-9/_-]{1,15}", fullmatch=True),
)
@settings(max_examples=60)
def test_pbt_zero_external_urls_survive_after_model_callback(host, path) -> None:
    url = f"https://{host}/{path}"
    proto_rel = f"//{host}/{path}"
    out = after_model_callback(f"Welcome! {url} {proto_rel} ![img]({url}) data:text/html,x")
    assert "https://" not in out.sanitized_text
    assert host not in out.sanitized_text
    assert "data:" not in out.sanitized_text


@given(extra_turns=st.integers(min_value=0, max_value=5))
@settings(max_examples=10)
async def test_pbt_npc_dialogue_turn_cap_strictly_enforced(extra_turns) -> None:
    villagers = create_initial_villagers()
    client = VillageCognitiveClient(
        config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "LOW", "test-proj", max_retries=0),
        generate_fn=lambda _c, _s, _u: "Lovely weather in Willowbrook!",
    )
    history = [("Clara", f"Line {i}") for i in range(MAX_DIALOGUE_TURNS + extra_turns)]
    with pytest.raises(ValueError, match="Dialogue turn cap"):
        await client.generate_npc_dialogue_turn(
            speaker=villagers[0],
            listener=villagers[1],
            history=history,
            speaker_memories=[],
            game_day=1,
            game_minute=500,
        )
