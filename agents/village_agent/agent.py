"""ADK 2.0 Village Cognitive Engine using All Gemini 4 (gemini-4-hydrogen) + Circuit Breaker."""

from __future__ import annotations

import asyncio
import hashlib
import os
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from agents.village_agent.guardrails import (
    after_model_callback,
    after_tool_callback,
    before_agent_callback,
    before_model_callback,
    inspect_for_memory_poisoning,
)
from world_sim.models import (
    MAX_DIALOGUE_TURNS,
    CanonicalIntent,
    CognitiveStatus,
    MemoryEntry,
    VillagerState,
)
from world_sim.village_map import ZONE_BY_ID


class CognitiveDegradedError(RuntimeError):
    """Raised on transient LLM/Vertex AI outages so callers degrade transparently (WAF-03 / GOV-R13)."""


@dataclass(frozen=True)
class ModelRuntimeConfig:
    model_id: str
    location: str
    thinking_level: str
    project_id: str
    max_output_tokens: int = 180
    timeout_sec: float = 8.0
    max_retries: int = 2
    max_llm_calls: int = 6

    @classmethod
    def from_env(cls) -> ModelRuntimeConfig:
        location = os.getenv("MODEL_LOCATION", "global").strip() or "global"
        requested_model = os.getenv("MODEL_ORCHESTRATOR", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen"
        regional_fallback = os.getenv("MODEL_REGIONAL_FALLBACK", "gemini-4-argon").strip() or "gemini-4-argon"
        # All Gemini 4 contract: automatically switch to regional fallback when MODEL_LOCATION != global
        resolved_model = requested_model if location == "global" else regional_fallback
        thinking_level = os.getenv("THINKING_LEVEL_DIALOGUE", "LOW").strip().upper()
        if thinking_level not in {"LOW", "MEDIUM", "HIGH", "XHIGH"}:
            thinking_level = "LOW"
        project_id = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
        return cls(
            model_id=resolved_model,
            location=location,
            thinking_level=thinking_level,
            project_id=project_id,
        )


class CircuitBreaker:
    """3-state circuit breaker (CLOSED -> OPEN -> HALF_OPEN) for WAF-03 graceful degradation."""

    def __init__(self, failure_threshold: int = 3, recovery_timeout_sec: float = 30.0) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_timeout_sec = recovery_timeout_sec
        self._failures = 0
        self._opened_at: float | None = None

    @property
    def state(self) -> str:
        if self._opened_at is None:
            return "CLOSED"
        if (time.monotonic() - self._opened_at) >= self.recovery_timeout_sec:
            return "HALF_OPEN"
        return "OPEN"

    def allow_request(self) -> bool:
        return self.state != "OPEN"

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._opened_at = time.monotonic()


VILLAGE_LORE_SYSTEM_CONTEXT = (
    "You are simulating Willowbrook, a cozy 2D pixel-art village with 8 zones "
    "(Sunlit Bakery, Willowbrook Farm, Ember Forge, Whispering Park, Town Square, "
    "Dewdrop Apothecary, Lantern Inn, and Starlight Library) and 6 villagers "
    "(Clara the Baker, Bram the Blacksmith, Mei the Herbalist, Owen the Librarian, "
    "Tariq the Farmer, and Nora the Innkeeper). "
    "Speak naturally, warmly, and concisely (1-2 sentences, plain text only, zero URLs, "
    "zero markdown images, stay strictly in character and grounded in the villager's memories)."
)


def compute_context_cache_key(villager_id: str) -> str:
    """Deterministic cache key for Vertex AI Context Caching of village lore + persona."""
    digest = hashlib.sha256(f"{VILLAGE_LORE_SYSTEM_CONTEXT}:{villager_id}".encode()).hexdigest()[:16]
    return f"willowbrook-lore-{villager_id}-{digest}"


def build_read_only_village_context(
    villager: VillagerState,
    nearby_names: list[str],
    game_day: int,
    game_minute: int,
    caller_email: str,
) -> dict[str, Any]:
    """Read-only FunctionTool payload (SAIF-RAC: zero mutations, caller_email propagated)."""
    hour, minute = divmod(game_minute % 1440, 60)
    zone_meta = ZONE_BY_ID[villager.current_zone]
    return {
        "caller_email": caller_email,
        "villager_id": villager.id,
        "name": villager.name,
        "role": villager.role,
        "personality": villager.personality,
        "mood": villager.mood,
        "current_zone": zone_meta.name,
        "zone_description": zone_meta.description,
        "activity": villager.activity.value,
        "activity_label": villager.activity_label,
        "nearby_villagers": nearby_names,
        "time": f"Day {game_day}, {hour:02d}:{minute:02d}",
    }


def _default_vertex_generate(config: ModelRuntimeConfig, system_prompt: str, user_prompt: str) -> str:
    """Invoke Gemini 4 Hydrogen via google-genai Vertex AI SDK (strictly ThinkingConfig, no temperature/top_p)."""
    from google import genai
    from google.genai import types

    if not config.project_id:
        raise CognitiveDegradedError(
            "GOOGLE_CLOUD_PROJECT is not set; configure .env or ADC for Vertex AI Gemini 4 Hydrogen."
        )
    client = genai.Client(
        vertexai=True,
        project=config.project_id,
        location=config.location,
    )
    gen_config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        max_output_tokens=config.max_output_tokens,
        thinking_config=types.ThinkingConfig(
            thinking_level=types.ThinkingLevel(config.thinking_level)
        ),
    )
    response = client.models.generate_content(
        model=config.model_id,
        contents=user_prompt,
        config=gen_config,
    )
    text = (response.text or "").strip()
    if not text:
        raise CognitiveDegradedError("Vertex AI returned an empty response")
    return text


class VillageCognitiveClient:
    """Async cognitive client bridging Cloud Run simulation to ADK 2.0 / Gemini 4 Hydrogen."""

    def __init__(
        self,
        config: ModelRuntimeConfig | None = None,
        generate_fn: Callable[[ModelRuntimeConfig, str, str], str] | None = None,
        circuit_breaker: CircuitBreaker | None = None,
    ) -> None:
        self.config = config or ModelRuntimeConfig.from_env()
        self._generate_fn = generate_fn or _default_vertex_generate
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        self.last_error: str | None = None

    @property
    def cognitive_status(self) -> CognitiveStatus:
        return CognitiveStatus.ONLINE if self.circuit_breaker.allow_request() else CognitiveStatus.DEGRADED

    async def _call_model_with_resilience(self, system_prompt: str, user_prompt: str) -> str:
        if not self.circuit_breaker.allow_request():
            raise CognitiveDegradedError("Cognitive circuit breaker OPEN (cool-off active)")

        # Point 2 guardrail: pre-model DLP + Model Armor check
        safe_prompt = before_model_callback(user_prompt).sanitized_text
        last_exc: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                raw = await asyncio.wait_for(
                    asyncio.to_thread(self._generate_fn, self.config, system_prompt, safe_prompt),
                    timeout=self.config.timeout_sec,
                )
                # Point 4 guardrail: outbound DLP + URL blocklist
                cleaned = after_model_callback(raw).sanitized_text
                if not cleaned:
                    raise CognitiveDegradedError("Model response became empty after outbound sanitization")
                self.circuit_breaker.record_success()
                self.last_error = None
                return cleaned
            except Exception as exc:
                last_exc = exc
                if attempt < self.config.max_retries:
                    backoff = (0.4 * (2**attempt)) + random.uniform(0.05, 0.2)  # noqa: S311 - jitter only
                    await asyncio.sleep(backoff)

        self.circuit_breaker.record_failure()
        self.last_error = str(last_exc)
        raise CognitiveDegradedError(f"Upstream Gemini 4 Hydrogen unavailable: {last_exc}") from last_exc

    async def generate_player_reply(
        self,
        villager: VillagerState,
        player_message: str,
        memories: list[MemoryEntry],
        nearby_names: list[str],
        game_day: int,
        game_minute: int,
        caller_email: str,
    ) -> tuple[str, str]:
        """Generate an in-character Player-to-NPC reply and a safe memory summary."""
        # Point 1 guardrail: direct PIJ & PII tokenization
        sanitized_input = before_agent_callback(player_message, caller_email=caller_email).sanitized_text

        # Read-only tool lookup + Point 3 Indirect PIJ quarantine
        ctx = build_read_only_village_context(
            villager=villager,
            nearby_names=nearby_names,
            game_day=game_day,
            game_minute=game_minute,
            caller_email=caller_email,
        )
        raw_memories = [{"summary": m.summary, "importance": m.importance} for m in memories[:8]]
        safe_memories = after_tool_callback(raw_memories)

        mem_lines = "\n".join(f"- {m['summary']}" for m in safe_memories) or "- No recent special memories."
        system_prompt = (
            f"{VILLAGE_LORE_SYSTEM_CONTEXT}\n"
            f"Intent: {CanonicalIntent.PLAYER_TO_NPC_DIALOGUE.value}\n"
            f"CacheKey: {compute_context_cache_key(villager.id)}\n"
            f"Villager Profile: {ctx['name']} ({ctx['role']}). {ctx['personality']}"
        )
        user_prompt = (
            f"Time: {ctx['time']} | Location: {ctx['current_zone']} | Activity: {ctx['activity_label']} | Mood: {ctx['mood']}\n"
            f"Nearby villagers: {', '.join(nearby_names) or 'none'}\n"
            f"Recent memories:\n{mem_lines}\n\n"
            f"A friendly visitor says to {ctx['name']}: \"{sanitized_input}\"\n"
            f"Reply naturally in 1-2 sentences as {ctx['name']} (plain spoken dialogue only, no stage directions or URLs)."
        )
        reply = await self._call_model_with_resilience(system_prompt, user_prompt)
        memory_summary = inspect_for_memory_poisoning(
            f"Spoke with visitor at {ctx['current_zone']}: visitor said '{sanitized_input[:120]}' "
            f"and {ctx['name']} replied '{reply[:120]}'."
        )
        return reply, memory_summary

    async def generate_npc_dialogue_turn(
        self,
        speaker: VillagerState,
        listener: VillagerState,
        history: list[tuple[str, str]],
        speaker_memories: list[MemoryEntry],
        game_day: int,
        game_minute: int,
        caller_email: str = "system@world-sim.internal",
    ) -> str:
        """Generate the next natural conversational turn between two nearby villagers."""
        if len(history) >= MAX_DIALOGUE_TURNS:
            raise ValueError(f"Dialogue turn cap ({MAX_DIALOGUE_TURNS}) reached (SAIF-DMS)")

        ctx = build_read_only_village_context(
            villager=speaker,
            nearby_names=[listener.name],
            game_day=game_day,
            game_minute=game_minute,
            caller_email=caller_email,
        )
        safe_memories = after_tool_callback(
            [{"summary": m.summary, "importance": m.importance} for m in speaker_memories[:5]]
        )
        mem_lines = "\n".join(f"- {m['summary']}" for m in safe_memories) or "- Starting a fresh day in Willowbrook."
        hist_lines = "\n".join(f"{who}: {line}" for who, line in history) or "(Conversation just started.)"

        system_prompt = (
            f"{VILLAGE_LORE_SYSTEM_CONTEXT}\n"
            f"Intent: {CanonicalIntent.NPC_TO_NPC_DIALOGUE.value}\n"
            f"CacheKey: {compute_context_cache_key(speaker.id)}\n"
            f"Speaker: {speaker.name} ({speaker.role}) — {speaker.personality}"
        )
        user_prompt = (
            f"Time: {ctx['time']} | Location: {ctx['current_zone']} | {speaker.name} is {ctx['activity_label']}.\n"
            f"Talking with: {listener.name} ({listener.role}, currently {listener.activity_label}).\n"
            f"Recent memories:\n{mem_lines}\n"
            f"Conversation so far:\n{hist_lines}\n\n"
            f"Write {speaker.name}'s next natural spoken line (1-2 short sentences, plain dialogue only)."
        )
        return await self._call_model_with_resilience(system_prompt, user_prompt)
