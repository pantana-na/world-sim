"""v2.28 Standalone Vertex AI Agent Engine Memory Bank client (WAF Pillar 3 / SAIF hygiene).

Provides long-term cross-language semantic recall and automatic memory consolidation scoped by
`(run_id, villager_id)` — guaranteeing instant zero-leak isolation across `/api/v1/world/reset` —
while keeping the in-RAM / Firestore `MemoryEntry` cache for in-game-time recency and offline
`LOCAL_FALLBACK_DEGRADED` resilience.

Uses `google-auth` + `httpx` against the regional `v1beta1` Reasoning Engine Memory Bank REST API
so zero heavy SDK dependencies are required (and local/CI tests can inject a lightweight mock).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
import time
from collections.abc import Mapping
from typing import Any, Protocol

import httpx

from agents.village_agent.guardrails import (
    GuardrailBlockedError,
    after_model_callback,
    after_tool_callback,
    inspect_for_memory_poisoning,
)
from world_sim.config_loader import MemoryBankConfig, load_memory_bank_config
from world_sim.models import NpcConversationOutcome
from world_sim.text_utils import normalize_plain_text, truncate_at_word_boundary

logger = logging.getLogger("world_sim.memory_bank")

_UNTRUSTED_TAG_RE = re.compile(r"</?untrusted_content>", re.IGNORECASE)
_DAY_PREFIX_RE = re.compile(r"^(?:Day\s+\d+(?:\s+(?:plan|reflection))?\s*:\s*)+", re.IGNORECASE)
_FIRST_DAY_RE = re.compile(r"^Day\s+(\d+)\b", re.IGNORECASE)
_CIRCUIT_OPEN_SEC = 60.0
_CIRCUIT_FAILURE_THRESHOLD = 5
_CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"


def normalize_memory_dedupe_key(text: str) -> str:
    """Normalize a memory string (stripping repeated `Day N [plan|reflection]:` prefixes) for dedupe."""
    stripped = _DAY_PREFIX_RE.sub("", normalize_plain_text(text or ""))
    return stripped.lower()[:90]


def sanitize_memory_fact_for_ingest(text: str, *, day: int) -> str | None:
    """Apply SAIF memory-poisoning hygiene (strip tags/PII/URLs) and stamp canonical `Day N:` prefix.

    Collapses accidental repeated prefixes such as `Day 3 reflection: Day 3 plan: ...` into `Day 3: ...`.
    Returns `None` if the text is empty or blocked by `inspect_for_memory_poisoning`.
    """
    raw = _UNTRUSTED_TAG_RE.sub("", text or "").strip()
    if not raw:
        return None
    try:
        checked = inspect_for_memory_poisoning(raw)
    except GuardrailBlockedError:
        logger.warning("Blocked poisoned text before Memory Bank ingestion (day=%d)", day)
        return None
    scrubbed = after_model_callback(checked).sanitized_text.strip()
    if not scrubbed:
        return None
    # v2.32: Collapse repeated/plan/reflection prefixes into one canonical `Day N:` stamp.
    first_m = _FIRST_DAY_RE.match(scrubbed)
    stamp_day = int(first_m.group(1)) if first_m else max(1, int(day))
    body = _DAY_PREFIX_RE.sub("", scrubbed).strip()
    if not body:
        return None
    return f"Day {stamp_day}: {body}"[:1200]


def _ensure_period(text: str) -> str:
    s = normalize_plain_text(text)
    if not s:
        return ""
    return s if s[-1] in ".!?…" else f"{s}."


def build_npc_chat_ltm_fact(
    *,
    participant_id: str,
    other_names: list[str],
    zone_name: str,
    v1_id: str,
    v2_id: str,
    v1_name: str,
    v2_name: str,
    outcome: NpcConversationOutcome | None,
    trade_note: str | None = None,
    adaptation_notes: list[str] | None = None,
    conflict_titles: dict[str, str] | None = None,
    name_by_id: dict[str, str] | None = None,
    fallback_digest: str = "",
) -> str:
    """v2.32: Build a concise third-person episodic fact for Memory Bank instead of raw truncated chat quotes."""
    others_str = ", ".join(other_names) if other_names else "neighbors"
    clauses: list[str] = [f"Spoke with {others_str} at {zone_name}."]
    if trade_note and trade_note.strip():
        clauses.append(_ensure_period(truncate_at_word_boundary(trade_note.strip(), 140)))
    if outcome is not None:
        if participant_id == v1_id and (
            outcome.v1_to_v2_affinity_delta is not None or outcome.v1_to_v2_trust_delta is not None
        ):
            aff = int(outcome.v1_to_v2_affinity_delta or 0)
            trust = int(outcome.v1_to_v2_trust_delta or 0)
        elif participant_id == v2_id and (
            outcome.v2_to_v1_affinity_delta is not None or outcome.v2_to_v1_trust_delta is not None
        ):
            aff = int(outcome.v2_to_v1_affinity_delta or 0)
            trust = int(outcome.v2_to_v1_trust_delta or 0)
        else:
            aff = int(outcome.affinity_delta or 0)
            trust = int(outcome.trust_delta or 0)
        if abs(aff) >= 5 or abs(trust) >= 5:
            tone = "warmed" if (aff > 0 or (aff == 0 and trust > 0)) else "strained"
            parts = [p for p in (f"affinity {aff:+d}" if aff else "", f"trust {trust:+d}" if trust else "") if p]
            clauses.append(f"Standing {tone} ({', '.join(parts)}).")
        if outcome.tension_delta != 0:
            ctitle = (conflict_titles or {}).get(outcome.conflict_id or "")
            verb = "rose" if outcome.tension_delta > 0 else "eased"
            if ctitle:
                clauses.append(f"Tension over '{ctitle}' {verb} ({outcome.tension_delta:+d}).")
            else:
                clauses.append(f"Dispute tension {verb} ({outcome.tension_delta:+d}).")
        for nm, ss in ((v1_name, outcome.v1_stance_shift), (v2_name, outcome.v2_stance_shift)):
            if ss is not None:
                ctitle = (conflict_titles or {}).get(ss.conflict_id) or ss.conflict_id
                clauses.append(f"{nm} shifted stance on '{ctitle}' to {ss.new_side}.")
        bu = (
            outcome.v1_belief_update
            if participant_id == v1_id
            else (outcome.v2_belief_update if participant_id == v2_id else None)
        )
        if bu is not None and bu.claim.strip():
            status = "verified" if bu.verified else ("debunked" if bu.debunked else "unverified")
            src = (name_by_id or {}).get(bu.source, bu.source)
            clauses.append(_ensure_period(f"Heard {status} claim from {src}: {truncate_at_word_boundary(bu.claim, 100)}"))
        if outcome.proposed_conflict is not None:
            clauses.append(f"New dispute emerged: '{outcome.proposed_conflict.title}'.")
        if outcome.proposed_event is not None:
            clauses.append(f"Proposed event: '{outcome.proposed_event.title}'.")
    if adaptation_notes:
        clauses.append(_ensure_period(truncate_at_word_boundary(adaptation_notes[0].strip(), 110)))
    if len(clauses) == 1 and fallback_digest.strip():
        clauses.append(_ensure_period(truncate_at_word_boundary(fallback_digest.strip(), 220)))
    return truncate_at_word_boundary(" ".join(c for c in clauses if c), 380)


def normalize_reasoning_engine_parent(
    *,
    project_id: str,
    location: str,
    agent_engine_id: str,
) -> str:
    """Accept either a bare engine ID (`123456789`) or full resource name (`projects/.../reasoningEngines/...`)."""
    cleaned = (agent_engine_id or "").strip().strip("/")
    if not cleaned:
        return ""
    if cleaned.startswith("projects/") and "/reasoningEngines/" in cleaned:
        return cleaned
    if not project_id or not location:
        return ""
    return f"projects/{project_id.strip()}/locations/{location.strip()}/reasoningEngines/{cleaned}"


class MemoryBankClient(Protocol):
    """Async contract for managed long-term episodic memory (implemented by REST & Noop clients)."""

    @property
    def enabled(self) -> bool: ...

    async def generate_memories(
        self,
        *,
        run_id: str,
        villager_id: str,
        text: str,
        day: int,
        game_minute: int = 0,
        source: str = "simulation",
    ) -> bool: ...

    async def retrieve_memories(
        self,
        *,
        run_id: str,
        villager_id: str,
        query: str,
        top_k: int | None = None,
    ) -> list[str]: ...

    def status_summary(self) -> dict[str, Any]: ...


class NoopMemoryBankClient:
    """Disabled/local fallback Memory Bank client (zero network calls)."""

    def __init__(self, reason: str = "disabled") -> None:
        self._reason = reason

    @property
    def enabled(self) -> bool:
        return False

    async def generate_memories(
        self,
        *,
        run_id: str,
        villager_id: str,
        text: str,
        day: int,
        game_minute: int = 0,
        source: str = "simulation",
    ) -> bool:
        _ = (run_id, villager_id, text, day, game_minute, source)
        return False

    async def retrieve_memories(
        self,
        *,
        run_id: str,
        villager_id: str,
        query: str,
        top_k: int | None = None,
    ) -> list[str]:
        _ = (run_id, villager_id, query, top_k)
        return []

    def status_summary(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "status": "DISABLED",
            "reason": self._reason,
        }


class VertexMemoryBankRestClient:
    """Async `v1beta1` Vertex AI Agent Engine Memory Bank REST client with circuit breaker & SAIF hygiene."""

    def __init__(
        self,
        config: MemoryBankConfig,
        *,
        http_client: httpx.AsyncClient | None = None,
        token_provider: Any | None = None,
    ) -> None:
        self.config = config
        self._parent = normalize_reasoning_engine_parent(
            project_id=config.project_id,
            location=config.location,
            agent_engine_id=config.agent_engine_id,
        )
        # Extract location from full resource name if user supplied a full name
        loc = config.location.strip()
        if "/locations/" in self._parent:
            parts = self._parent.split("/")
            with_loc = parts.index("locations") + 1
            if with_loc < len(parts):
                loc = parts[with_loc]
        self._location = loc or "asia-southeast1"
        self._base_url = f"https://{self._location}-aiplatform.googleapis.com/v1beta1/{self._parent}"
        if not self._base_url.startswith("https://"):
            raise ValueError("Memory Bank endpoint must use HTTPS")

        self._http_client = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(config.timeout_sec, connect=min(3.0, config.timeout_sec))
        )
        self._token_provider = token_provider
        self._creds: Any | None = None
        self._token_lock = threading.Lock()
        self._consecutive_errors = 0
        self._circuit_open_until = 0.0
        self._last_warn_at = 0.0
        self._last_error: str | None = None
        self.ingested_count = 0
        self.retrieved_count = 0
        self.error_count = 0

    @property
    def enabled(self) -> bool:
        return bool(self.config.enabled and self._parent)

    def _is_circuit_open(self) -> bool:
        return time.monotonic() < self._circuit_open_until

    def _record_success(self) -> None:
        self._consecutive_errors = 0
        self._last_error = None

    def _record_failure(self, detail: str) -> None:
        self.error_count += 1
        self._consecutive_errors += 1
        self._last_error = detail[:180]
        now = time.monotonic()
        if self._consecutive_errors >= _CIRCUIT_FAILURE_THRESHOLD:
            self._circuit_open_until = now + _CIRCUIT_OPEN_SEC
        if now - self._last_warn_at >= 30.0:
            self._last_warn_at = now
            logger.warning("Vertex Memory Bank call degraded safely: %s", self._last_error)

    def _get_bearer_token_sync(self) -> str:
        if callable(self._token_provider):
            return str(self._token_provider())
        with self._token_lock:
            import google.auth
            import google.auth.transport.requests

            if self._creds is None:
                self._creds, _ = google.auth.default(scopes=[_CLOUD_PLATFORM_SCOPE])
            if not self._creds.valid or self._creds.expired:
                self._creds.refresh(google.auth.transport.requests.Request())
            return str(self._creds.token)

    async def _get_headers(self) -> dict[str, str]:
        token = await asyncio.to_thread(self._get_bearer_token_sync)
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        if self.config.project_id:
            headers["x-goog-user-project"] = self.config.project_id
        return headers

    async def generate_memories(
        self,
        *,
        run_id: str,
        villager_id: str,
        text: str,
        day: int,
        game_minute: int = 0,
        source: str = "simulation",
    ) -> bool:
        if not self.enabled or self._is_circuit_open():
            return False
        _ = (game_minute, source)
        clean = sanitize_memory_fact_for_ingest(text, day=day)
        if not clean or not run_id or not villager_id:
            return False
        # v2.28: Use `directMemoriesSource` on `memories:generate` so already-summarized third-person
        # simulation facts are NOT discarded by default user-preference topic filters while still
        # triggering Memory Bank consolidation (gemini-4-hydrogen @ global) and embedding (text-embedding-005).
        payload: dict[str, Any] = {
            "scope": {
                "run_id": run_id,
                "villager_id": villager_id,
            },
            "directMemoriesSource": {
                "directMemories": [{"fact": clean}],
            },
        }
        try:
            headers = await self._get_headers()
            resp = await self._http_client.post(
                f"{self._base_url}/memories:generate",
                json=payload,
                headers=headers,
            )
            if resp.status_code >= 400:
                self._record_failure(f"generate HTTP {resp.status_code}: {resp.text[:120]}")
                return False
            self.ingested_count += 1
            self._record_success()
            return True
        except Exception as exc:
            self._record_failure(f"generate {type(exc).__name__}: {exc}")
            return False

    async def retrieve_memories(
        self,
        *,
        run_id: str,
        villager_id: str,
        query: str,
        top_k: int | None = None,
    ) -> list[str]:
        if not self.enabled or self._is_circuit_open() or not run_id or not villager_id:
            return []
        k = max(1, min(12, int(top_k if top_k is not None else self.config.top_k)))
        cleaned_query = " ".join((query or "").split()).strip()[:400]
        payload: dict[str, Any] = {
            "scope": {
                "run_id": run_id,
                "villager_id": villager_id,
            }
        }
        if cleaned_query:
            payload["similaritySearchParams"] = {
                "searchQuery": cleaned_query,
                "topK": k,
            }
        else:
            payload["simpleRetrievalParams"] = {"pageSize": k}
        try:
            headers = await self._get_headers()
            resp = await self._http_client.post(
                f"{self._base_url}/memories:retrieve",
                json=payload,
                headers=headers,
            )
            if resp.status_code >= 400:
                self._record_failure(f"retrieve HTTP {resp.status_code}: {resp.text[:120]}")
                return []
            data = resp.json() if resp.content else {}
            raw_items = data.get("retrievedMemories") or data.get("memories") or []
            extracted: list[dict[str, Any]] = []
            seen: set[str] = set()
            for item in raw_items:
                if not isinstance(item, dict):
                    continue
                raw_mem = item.get("memory")
                mem_obj: dict[str, Any] = raw_mem if isinstance(raw_mem, dict) else item
                fact = str(mem_obj.get("fact") or "").strip()
                if not fact:
                    continue
                key = fact.lower()
                if key in seen:
                    continue
                seen.add(key)
                extracted.append({"summary": fact[:400], "importance": 8})
                if len(extracted) >= k:
                    break
            quarantined = after_tool_callback(extracted)
            facts = [str(entry.get("summary") or "").strip() for entry in quarantined if entry.get("summary")]
            self.retrieved_count += len(facts)
            self._record_success()
            return facts
        except Exception as exc:
            self._record_failure(f"retrieve {type(exc).__name__}: {exc}")
            return []

    def status_summary(self) -> dict[str, Any]:
        status = "DEGRADED" if (self._is_circuit_open() or self._consecutive_errors > 0) else "ONLINE"
        return {
            "enabled": self.enabled,
            "status": status if self.enabled else "DISABLED",
            "location": self._location,
            "engineId": self._parent.rsplit("/", 1)[-1] if self._parent else "",
            "ingestedCount": self.ingested_count,
            "retrievedCount": self.retrieved_count,
            "errorCount": self.error_count,
            "lastError": self._last_error,
        }


def build_default_memory_bank_client(env_map: Mapping[str, str] | None = None) -> MemoryBankClient:
    """Instantiate Vertex Memory Bank REST client when configured, otherwise a safe Noop fallback."""
    cfg = load_memory_bank_config(os.environ if env_map is None else env_map)
    if not cfg.enabled:
        return NoopMemoryBankClient("MEMORY_BANK_ENABLED is false")
    parent = normalize_reasoning_engine_parent(
        project_id=cfg.project_id,
        location=cfg.location,
        agent_engine_id=cfg.agent_engine_id,
    )
    if not parent:
        logger.warning(
            "MEMORY_BANK_ENABLED=true but MEMORY_BANK_AGENT_ENGINE_ID/GOOGLE_CLOUD_PROJECT missing; falling back to Noop."
        )
        return NoopMemoryBankClient("missing agent_engine_id or project_id")
    logger.info("Vertex AI Agent Engine Memory Bank ENABLED (location=%s, parent=%s)", cfg.location, parent)
    return VertexMemoryBankRestClient(cfg)
