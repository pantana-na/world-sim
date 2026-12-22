"""v2.24 Deterministic Unit Tests: Interactive LLM priority lane, pooled TTS client & mood-agnostic cache."""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any

from agents.village_agent.agent import ModelRuntimeConfig, VillageCognitiveClient
from world_sim.roster import create_initial_villagers
from world_sim.tts import _TTS_CLIENTS, GeminiTtsService, _get_vertex_tts_client, wrap_pcm16_as_wav


def test_interactive_player_chat_bypasses_saturated_background_semaphore() -> None:
    bg_started = threading.Event()
    release_bg = threading.Event()
    bg_count = 0
    bg_lock = threading.Lock()
    events: list[dict[str, Any]] = []

    def fake_gen(_cfg: ModelRuntimeConfig, _sys: str, user: str) -> str:
        nonlocal bg_count
        if "BACKGROUND_JOB" in user:
            with bg_lock:
                bg_count += 1
                if bg_count >= 2:
                    bg_started.set()
            release_bg.wait(timeout=3.0)
            return "bg-done"
        return '{"reply": "Hello Rowan!", "mood": "content", "affinityDelta": 2, "trustDelta": 1}'

    cfg = ModelRuntimeConfig(
        model_id="gemini-4-hydrogen",
        location="global",
        thinking_level="LOW",
        project_id="test-proj",
        max_concurrent_requests=2,
        max_retries=0,
        timeout_sec=5.0,
    )
    client = VillageCognitiveClient(config=cfg, generate_fn=fake_gen, on_llm_call=events.append)
    nora = next(v for v in create_initial_villagers() if v.id == "nora-innkeeper")

    async def _run() -> float:
        # Saturate both background semaphore slots
        bg1 = asyncio.create_task(client._call_model_with_resilience("sys", "BACKGROUND_JOB 1", operation="plan_next_day_schedule"))
        bg2 = asyncio.create_task(client._call_model_with_resilience("sys", "BACKGROUND_JOB 2", operation="plan_next_day_schedule"))
        await asyncio.to_thread(bg_started.wait, 2.0)

        t0 = time.monotonic()
        _, reaction, _ = await client.generate_player_reaction(
            villager=nora,
            player_message="Hi Nora!",
            memories=[],
            nearby_names=[],
            game_day=1,
            game_minute=600,
            caller_email="admin@example.com",
        )
        elapsed = time.monotonic() - t0
        assert reaction.reply == "Hello Rowan!"
        release_bg.set()
        await asyncio.gather(bg1, bg2)
        return elapsed

    elapsed = asyncio.run(_run())
    # Must finish immediately without waiting for the blocked 3s background jobs!
    assert elapsed < 0.8
    player_ev = next(e for e in events if e["operation"] == "generate_player_reaction")
    assert player_ev["queueWaitMs"] < 200


def test_tts_cache_key_ignores_unused_mood_and_client_is_pooled(monkeypatch: Any) -> None:
    calls: list[str] = []

    def fake_synth(proj: str, loc: str, mdl: str, voice: str, text: str) -> bytes:
        calls.append(f"{voice}:{text}")
        return wrap_pcm16_as_wav(b"\x01\x02" * 100)

    svc = GeminiTtsService(project="test-proj", synthesize_fn=fake_synth)
    r1 = asyncio.run(svc.synthesize(speaker_id="nora-innkeeper", text="Welcome in!", mood="warm"))
    r2 = asyncio.run(svc.synthesize(speaker_id="nora-innkeeper", text="Welcome in!", mood="guarded"))
    assert r1.cache_hit is False
    assert r2.cache_hit is True
    assert len(calls) == 1

    # Different speaker with same text must still be a distinct cache entry
    r3 = asyncio.run(svc.synthesize(speaker_id="clara-baker", text="Welcome in!", mood="warm"))
    assert r3.cache_hit is False
    assert len(calls) == 2

    # Singleton genai.Client pooling
    created: list[tuple[str, str]] = []

    class _FakeClient:
        def __init__(self, *, vertexai: bool, project: str, location: str) -> None:
            assert vertexai is True
            created.append((project, location))

    import types as py_types
    fake_genai = py_types.SimpleNamespace(Client=_FakeClient)
    import sys
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    google_pkg = sys.modules.get("google")
    if google_pkg is not None:
        monkeypatch.setattr(google_pkg, "genai", fake_genai, raising=False)
    _TTS_CLIENTS.clear()
    try:
        c1 = _get_vertex_tts_client("proj-a", "global")
        c2 = _get_vertex_tts_client("proj-a", "global")
        c3 = _get_vertex_tts_client("proj-b", "global")
        assert c1 is c2
        assert c1 is not c3
        assert created == [("proj-a", "global"), ("proj-b", "global")]
    finally:
        _TTS_CLIENTS.clear()
