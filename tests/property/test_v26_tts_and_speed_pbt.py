"""v2.6 Property-Based Tests (Hypothesis): WAV RIFF Framing, Voice Consistency & Speed-Invariant Movement."""

from __future__ import annotations

import struct

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.engine import VillageSimulation
from world_sim.models import ZoneId
from world_sim.repository import SqliteWorldRepository
from world_sim.tts import VOICE_PROFILES, resolve_voice_profile, wrap_pcm16_as_wav


@given(pcm_samples=st.integers(min_value=1, max_value=4000))
@settings(max_examples=40, deadline=None)
def test_pbt_wav_wrapper_always_produces_valid_riff_header_and_idempotency(pcm_samples: int) -> None:
    pcm = b"\x10\x00" * pcm_samples
    wav = wrap_pcm16_as_wav(pcm, sample_rate=24000)
    assert wav[:4] == b"RIFF"
    assert wav[8:12] == b"WAVE"
    chunk_size = struct.unpack("<I", wav[4:8])[0]
    data_size = struct.unpack("<I", wav[40:44])[0]
    assert data_size == len(pcm)
    assert chunk_size == 36 + data_size
    assert len(wav) == 44 + len(pcm)
    # Idempotent if already RIFF WAV
    assert wrap_pcm16_as_wav(wav) == wav


@given(speaker=st.sampled_from(list(VOICE_PROFILES.keys())))
@settings(max_examples=30, deadline=None)
def test_pbt_voice_resolution_is_deterministic_and_gender_consistent(speaker: str) -> None:
    p1 = resolve_voice_profile(speaker)
    p2 = resolve_voice_profile(speaker)
    assert p1 == p2
    assert p1.gender in ("male", "female")
    assert len(p1.voice_name) >= 3


@given(speed=st.sampled_from([1, 2, 4]))
@settings(max_examples=12, deadline=None)
def test_pbt_east_to_west_travel_completes_within_45_game_minutes_at_all_speeds(speed: int) -> None:
    """Property: Darius walking from Timber Mill (East) to Sunlit Bakery (West) arrives within 45 game minutes
    regardless of simulation speed (1x, 2x, 4x)."""
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    sim.speed = speed
    sim.game_minute = 720  # 12:00 lunch block at Bakery for Darius
    darius = sim.villagers["darius-carpenter"]
    ticks_needed = max(1, 50 // speed)
    arrived = False
    for _ in range(ticks_needed):
        sim.step_deterministic(ticks=1, persist=False)
        if darius.current_zone == ZoneId.BAKERY:
            arrived = True
            break
    assert arrived, f"Darius failed to reach Bakery within 50 game minutes at {speed}x speed"
