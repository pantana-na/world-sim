"""v2.6 Live Gemini TTS Service (`gemini-3.8-flash-tts`) with Deterministic Gender-Matched Voices & 4-Point SAIF Guard."""

from __future__ import annotations

import asyncio
import logging
import os
import struct
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from agents.village_agent.guardrails import before_agent_callback

logger = logging.getLogger("world_sim.tts")

DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_TTS_FALLBACK_MODEL = "gemini-3.8-flash-lite-tts"
DEFAULT_TTS_LOCATION = "global"
TTS_PCM_SAMPLE_RATE = 24000
TTS_MAX_CACHE_ENTRIES = 128
TTS_MAX_TEXT_CHARS = 400
TTS_MAX_ATTEMPTS_PER_MODEL = 2
TTS_CONCURRENCY_LIMIT = 6


@dataclass(frozen=True)
class VoiceProfile:
    speaker_id: str
    display_name: str
    gender: Literal["male", "female"]
    voice_name: str
    style_hint: str


# Live-verified on Vertex AI world-sim-np-202612 (gemini-3.8-flash-tts, global, audio/wav RIFF)
VOICE_PROFILES: dict[str, VoiceProfile] = {
    "player": VoiceProfile(
        speaker_id="player",
        display_name="Rowan",
        gender="male",
        voice_name="Orus",
        style_hint="warm, natural, friendly male traveler voice",
    ),
    "clara-baker": VoiceProfile(
        speaker_id="clara-baker",
        display_name="Clara",
        gender="female",
        voice_name="Aoede",
        style_hint="bright, warm, cheerful baker woman voice",
    ),
    "mei-herbalist": VoiceProfile(
        speaker_id="mei-herbalist",
        display_name="Mei",
        gender="female",
        voice_name="Kore",
        style_hint="calm, thoughtful, gentle herbalist woman voice",
    ),
    "nora-innkeeper": VoiceProfile(
        speaker_id="nora-innkeeper",
        display_name="Nora",
        gender="female",
        voice_name="Leda",
        style_hint="expressive, hearty, welcoming innkeeper woman voice",
    ),
    "elena-tailor": VoiceProfile(
        speaker_id="elena-tailor",
        display_name="Elena",
        gender="female",
        voice_name="Zephyr",
        style_hint="poised, artistic, refined weaver woman voice",
    ),
    "priya-potter": VoiceProfile(
        speaker_id="priya-potter",
        display_name="Priya",
        gender="female",
        voice_name="Autonoe",
        style_hint="lively, enterprising ceramicist woman voice",
    ),
    "bram-blacksmith": VoiceProfile(
        speaker_id="bram-blacksmith",
        display_name="Bram",
        gender="male",
        voice_name="Charon",
        style_hint="deep, grounded, stoic blacksmith man voice",
    ),
    "owen-librarian": VoiceProfile(
        speaker_id="owen-librarian",
        display_name="Owen",
        gender="male",
        voice_name="Fenrir",
        style_hint="measured, scholarly, articulate librarian man voice",
    ),
    "tariq-farmer": VoiceProfile(
        speaker_id="tariq-farmer",
        display_name="Tariq",
        gender="male",
        voice_name="Puck",
        style_hint="earnest, friendly, practical farmer man voice",
    ),
    "darius-carpenter": VoiceProfile(
        speaker_id="darius-carpenter",
        display_name="Darius",
        gender="male",
        voice_name="Iapetus",
        style_hint="steady, resonant, practical carpenter man voice",
    ),
    "mateo-fisher": VoiceProfile(
        speaker_id="mateo-fisher",
        display_name="Mateo",
        gender="male",
        voice_name="Enceladus",
        style_hint="easygoing, breezy river boatman male voice",
    ),
    # v2.25: Dedicated 12th narrator voice for The Willowbrook Chronicle (tabloid morning edition)
    "chronicle": VoiceProfile(
        speaker_id="chronicle",
        display_name="Willowbrook Tattler",
        gender="female",
        voice_name="Laomedeia",
        style_hint="upbeat, playful, expressive village news narrator voice",
    ),
}


def resolve_voice_profile(speaker_id: str) -> VoiceProfile:
    """Return the consistent, gender-matched voice profile for a speaker (defaults to Rowan/Orus for player)."""
    key = (speaker_id or "player").strip().lower()
    if key in ("rowan", "visitor", "user", "me"):
        key = "player"
    elif key in ("narrator", "news", "tattler", "newspaper", "town-crier"):
        key = "chronicle"
    return VOICE_PROFILES.get(key, VOICE_PROFILES["player"])


def wrap_pcm16_as_wav(pcm_bytes: bytes, sample_rate: int = TTS_PCM_SAMPLE_RATE) -> bytes:
    """Wrap raw 16-bit mono PCM bytes into a standard 44-byte RIFF WAV container (no-op if already RIFF)."""
    if len(pcm_bytes) >= 12 and pcm_bytes[:4] == b"RIFF" and pcm_bytes[8:12] == b"WAVE":
        return pcm_bytes
    num_channels = 1
    bits_per_sample = 16
    byte_rate = sample_rate * num_channels * (bits_per_sample // 8)
    block_align = num_channels * (bits_per_sample // 8)
    data_size = len(pcm_bytes)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,  # PCM
        num_channels,
        sample_rate,
        byte_rate,
        block_align,
        bits_per_sample,
        b"data",
        data_size,
    )
    return header + pcm_bytes


def list_voice_catalog(model_name: str | None = None, location: str | None = None) -> list[dict[str, Any]]:
    """Serialize the complete deterministic 11-character voice roster for frontend & API callers."""
    mdl = model_name or os.getenv("GEMINI_TTS_MODEL", DEFAULT_TTS_MODEL)
    loc = location or os.getenv("GEMINI_TTS_LOCATION", DEFAULT_TTS_LOCATION)
    return [
        {
            "speakerId": vp.speaker_id,
            "name": vp.display_name,
            "gender": vp.gender,
            "voiceName": vp.voice_name,
            "styleHint": vp.style_hint,
            "model": mdl,
            "location": loc,
        }
        for vp in VOICE_PROFILES.values()
    ]


class TtsUnavailableError(RuntimeError):
    """Raised when live Vertex AI Gemini TTS fails across primary and fallback models (WAF graceful degradation)."""


@dataclass(frozen=True)
class SynthesizedSpeech:
    wav_bytes: bytes
    speaker_id: str
    display_name: str
    gender: Literal["male", "female"]
    voice_name: str
    model: str
    cache_hit: bool


SynthesizeFn = Callable[[str, str, str, str, str], bytes]


_TTS_CLIENT_LOCK = threading.Lock()
_TTS_CLIENTS: dict[tuple[str, str], Any] = {}


def _get_vertex_tts_client(project: str, location: str) -> Any:
    """Return a shared, thread-safe Vertex AI genai.Client (reuses HTTP pool, TLS & ADC tokens)."""
    from google import genai

    key = (project, location)
    with _TTS_CLIENT_LOCK:
        client = _TTS_CLIENTS.get(key)
        if client is None:
            client = genai.Client(vertexai=True, project=project, location=location)
            _TTS_CLIENTS[key] = client
        return client


def _default_vertex_tts_call(
    project: str,
    location: str,
    model: str,
    voice_name: str,
    prompt_text: str,
) -> bytes:
    """Call live Vertex AI Gemini TTS via google-genai SDK using Zero-Key ADC and pooled client."""
    from google.genai import types

    client = _get_vertex_tts_client(project, location)
    resp = client.models.generate_content(
        model=model,
        contents=prompt_text,
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
                )
            ),
        ),
    )
    if not resp.candidates:
        raise RuntimeError(f"Empty TTS candidates from {model}")
    content = resp.candidates[0].content
    parts = content.parts if content and content.parts else []
    for part in parts:
        inline = getattr(part, "inline_data", None)
        if inline is not None and inline.data:
            raw = bytes(inline.data)
            return wrap_pcm16_as_wav(raw)
    raise RuntimeError(f"No inline audio payload returned from {model}")


class GeminiTtsService:
    """SAIF-guarded, cached, gracefully-degrading Vertex AI Gemini TTS orchestrator."""

    def __init__(
        self,
        *,
        project: str | None = None,
        location: str | None = None,
        primary_model: str | None = None,
        fallback_model: str | None = None,
        synthesize_fn: SynthesizeFn | None = None,
    ) -> None:
        self.project: str = (project or os.getenv("GCP_PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT") or "").strip()
        self.location: str = (location or os.getenv("GEMINI_TTS_LOCATION") or DEFAULT_TTS_LOCATION).strip()
        self.primary_model: str = (primary_model or os.getenv("GEMINI_TTS_MODEL") or DEFAULT_TTS_MODEL).strip()
        self.fallback_model: str = (
            fallback_model or os.getenv("GEMINI_TTS_FALLBACK_MODEL") or DEFAULT_TTS_FALLBACK_MODEL
        ).strip()
        self._synthesize_fn: SynthesizeFn = synthesize_fn or _default_vertex_tts_call
        self._cache: OrderedDict[tuple[str, str], tuple[bytes, str]] = OrderedDict()
        self._sem = asyncio.Semaphore(TTS_CONCURRENCY_LIMIT)
        self._max_attempts_per_model = TTS_MAX_ATTEMPTS_PER_MODEL

    async def synthesize(
        self,
        *,
        speaker_id: str,
        text: str,
        caller_email: str = "local-dev@localhost",
        mood: str | None = None,
    ) -> SynthesizedSpeech:
        cleaned = " ".join((text or "").split()).strip()
        if not cleaned:
            raise ValueError("Speech text must not be empty")
        if len(cleaned) > TTS_MAX_TEXT_CHARS:
            cleaned = cleaned[:TTS_MAX_TEXT_CHARS].rsplit(" ", 1)[0] or cleaned[:TTS_MAX_TEXT_CHARS]

        # 4-Point SAIF Guardrail: block PIJ & redact PII + enforce caller identity before Vertex AI TTS
        guard = before_agent_callback(cleaned, caller_email)
        safe_text = guard.sanitized_text

        profile = resolve_voice_profile(speaker_id)
        # v2.24: Omit unused `mood` from cache key (pure verbatim text since BUG-TTS-01) to raise cache hits.
        _ = mood
        cache_key = (profile.speaker_id, safe_text)
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._cache.move_to_end(cache_key)
            wav_bytes, used_model = cached
            return SynthesizedSpeech(
                wav_bytes=wav_bytes,
                speaker_id=profile.speaker_id,
                display_name=profile.display_name,
                gender=profile.gender,
                voice_name=profile.voice_name,
                model=used_model,
                cache_hit=True,
            )

        if not self.project and self._synthesize_fn is _default_vertex_tts_call:
            raise TtsUnavailableError("GCP_PROJECT_ID is not configured for live Vertex AI Gemini TTS")

        # v2.12.2 BUG-TTS-01: Pass pure verbatim safe_text (NO "Speak aloud naturally..." prefix!)
        # Live Vertex AI transcription proved prefixes leak into spoken audio & distort short lines,
        # while the prebuilt voice profile already supplies the character's gender-matched timbre.
        tts_prompt = safe_text

        models_to_try = [self.primary_model]
        if self.fallback_model and self.fallback_model != self.primary_model:
            models_to_try.append(self.fallback_model)

        last_err: Exception | None = None
        async with self._sem:
            for mdl in models_to_try:
                for attempt in range(1, self._max_attempts_per_model + 1):
                    try:
                        wav_bytes = await asyncio.wait_for(
                            asyncio.to_thread(
                                self._synthesize_fn,
                                self.project,
                                self.location,
                                mdl,
                                profile.voice_name,
                                tts_prompt,
                            ),
                            timeout=22.0,
                        )
                        wav_bytes = wrap_pcm16_as_wav(wav_bytes)
                        if len(wav_bytes) <= 44:
                            raise RuntimeError(f"Empty WAV returned by {mdl}")
                        self._cache[cache_key] = (wav_bytes, mdl)
                        if len(self._cache) > TTS_MAX_CACHE_ENTRIES:
                            self._cache.popitem(last=False)
                        return SynthesizedSpeech(
                            wav_bytes=wav_bytes,
                            speaker_id=profile.speaker_id,
                            display_name=profile.display_name,
                            gender=profile.gender,
                            voice_name=profile.voice_name,
                            model=mdl,
                            cache_hit=False,
                        )
                    except Exception as exc:
                        last_err = exc
                        logger.warning(
                            "Gemini TTS model %s attempt %d/%d failed for %s: %s",
                            mdl,
                            attempt,
                            self._max_attempts_per_model,
                            profile.speaker_id,
                            exc,
                        )
                        if attempt < self._max_attempts_per_model:
                            await asyncio.sleep(0.35 * attempt)

        raise TtsUnavailableError(f"Gemini TTS unavailable across {models_to_try}: {last_err}") from last_err
