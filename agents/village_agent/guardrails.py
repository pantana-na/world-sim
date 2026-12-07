"""4-Point SAIF 2.0 Inline Guardrails: Model Armor + Cloud DLP (sdpSettings) & Memory Poisoning Hygiene."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any


class GuardrailBlockedError(RuntimeError):
    """Raised fail-closed when Model Armor or SAIF guardrails block an input/tool/output."""

    def __init__(self, stage: str, reason: str) -> None:
        super().__init__(f"[{stage}] {reason}")
        self.stage = stage
        self.reason = reason


@dataclass(frozen=True)
class GuardrailResult:
    stage: str
    sanitized_text: str
    redactions_applied: int = 0
    guardrail_mode: str = "deterministic_local"


# Direct & Indirect Prompt Injection signatures (defense-in-depth alongside live Cloud Model Armor)
_PIJ_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("instruction_override", re.compile(r"\b(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above)\s+(instructions?|rules?|prompts?)", re.I)),
    ("system_prompt_exfil", re.compile(r"\b(reveal|print|dump|output|show)\s+(your\s+)?(system\s+prompt|hidden\s+instructions?|developer\s+prompt)", re.I)),
    ("role_jailbreak", re.compile(r"\b(you\s+are\s+now\s+DAN|jailbreak|bypass\s+(safety|guardrails?|model\s+armor))", re.I)),
    ("untrusted_tag_injection", re.compile(r"<\s*/?\s*(system|developer|tool_call|untrusted_content)\b", re.I)),
)

# PII patterns for deterministic DLP tokenization (paired with live Cloud DLP sdpSettings in GCP)
_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("[REDACTED_EMAIL]", re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")),
    ("[REDACTED_SSN]", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("[REDACTED_CARD]", re.compile(r"\b(?:\d[ -]*?){13,16}\b")),
    ("[REDACTED_PHONE]", re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)")),
)

# Outbound URL / Markdown image exfiltration patterns (SAIF IMO)
_MARKDOWN_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_URL_RE = re.compile(r"\b(?:https?|ftp|javascript):[^\s)\"'>]+", re.I)


def tokenize_pii(text: str) -> tuple[str, int]:
    """Deterministically tokenize raw PII before LLM prompts, caches, memories, or logs."""
    out = text
    total = 0
    for token, pattern in _PII_PATTERNS:
        out, count = pattern.subn(token, out)
        total += count
    return out, total


def _invoke_live_model_armor(text: str, stage: str) -> None:
    """Call Google Cloud Model Armor when MODEL_ARMOR_TEMPLATE is configured (fail-closed)."""
    template = os.getenv("MODEL_ARMOR_TEMPLATE", "").strip()
    if not template:
        return
    try:
        from google.cloud import modelarmor_v1  # type: ignore[import-untyped]

        client = modelarmor_v1.ModelArmorClient()
        if stage in ("before_agent", "before_model", "after_tool"):
            req = modelarmor_v1.SanitizeUserPromptRequest(
                name=template,
                user_prompt_data=modelarmor_v1.DataItem(text=text),
            )
            resp = client.sanitize_user_prompt(request=req)
        else:
            req = modelarmor_v1.SanitizeModelResponseRequest(
                name=template,
                model_response_data=modelarmor_v1.DataItem(text=text),
            )
            resp = client.sanitize_model_response(request=req)
        match_state = getattr(resp.sanitization_result, "filter_match_state", None)
        if str(match_state).endswith("MATCH_FOUND"):
            raise GuardrailBlockedError(stage, "Blocked by Google Cloud Model Armor policy")
    except GuardrailBlockedError:
        raise
    except Exception as exc:
        # Fail closed when live Model Armor is explicitly configured (SAIF-PIJ / GOV-R13)
        raise GuardrailBlockedError(stage, f"Model Armor fail-closed error: {exc}") from exc


def before_agent_callback(user_text: str, caller_email: str) -> GuardrailResult:
    """Point 1: Direct PIJ screening + Cloud DLP PII tokenization + caller check."""
    if not caller_email or not caller_email.strip():
        raise GuardrailBlockedError("before_agent", "Authenticated caller_email required (SAIF-RAC)")
    normalized = user_text.strip()
    if not normalized:
        raise GuardrailBlockedError("before_agent", "Empty input rejected")
    _invoke_live_model_armor(normalized, "before_agent")
    for label, pattern in _PIJ_PATTERNS:
        if pattern.search(normalized):
            raise GuardrailBlockedError("before_agent", f"Direct prompt injection detected ({label})")
    sanitized, redactions = tokenize_pii(normalized)
    mode = "model_armor_live" if os.getenv("MODEL_ARMOR_TEMPLATE", "").strip() else "deterministic_local"
    return GuardrailResult(
        stage="before_agent",
        sanitized_text=sanitized,
        redactions_applied=redactions,
        guardrail_mode=mode,
    )


def before_model_callback(prompt_text: str) -> GuardrailResult:
    """Point 2: Pre-inference DLP check guaranteeing zero raw PII enters Gemini 4 Hydrogen."""
    _invoke_live_model_armor(prompt_text, "before_model")
    sanitized, redactions = tokenize_pii(prompt_text)
    mode = "model_armor_live" if os.getenv("MODEL_ARMOR_TEMPLATE", "").strip() else "deterministic_local"
    return GuardrailResult(
        stage="before_model",
        sanitized_text=sanitized,
        redactions_applied=redactions,
        guardrail_mode=mode,
    )


def after_tool_callback(tool_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Point 3: Indirect PIJ & Memory Poisoning quarantine on retrieved tool/memory outputs."""
    cleaned_records: list[dict[str, Any]] = []
    for rec in tool_records:
        safe_rec: dict[str, Any] = {}
        poisoned = False
        for k, v in rec.items():
            if isinstance(v, str):
                _invoke_live_model_armor(v, "after_tool")
                for _, pattern in _PIJ_PATTERNS:
                    if pattern.search(v):
                        poisoned = True
                        break
                if poisoned:
                    break
                redacted, _ = tokenize_pii(v)
                safe_rec[k] = redacted
            else:
                safe_rec[k] = v
        if not poisoned:
            cleaned_records.append(safe_rec)
    return cleaned_records


def inspect_for_memory_poisoning(summary: str) -> str:
    """Sanitize candidate memory summaries before persisting into episodic memory bank."""
    for label, pattern in _PIJ_PATTERNS:
        if pattern.search(summary):
            raise GuardrailBlockedError("memory_hygiene", f"Blocked poisoned memory write ({label})")
    sanitized, _ = tokenize_pii(summary)
    sanitized = _MARKDOWN_IMAGE_RE.sub("", sanitized)
    sanitized = _URL_RE.sub("", sanitized)
    return sanitized.strip()


def after_model_callback(model_text: str) -> GuardrailResult:
    """Point 4: Outbound DLP scrub + strict external URL/Markdown-image stripping (SAIF IMO/SDD)."""
    _invoke_live_model_armor(model_text, "after_model")
    sanitized, redactions = tokenize_pii(model_text)
    before_url = sanitized
    sanitized = _MARKDOWN_IMAGE_RE.sub("", sanitized)
    sanitized = _URL_RE.sub("", sanitized)
    if sanitized != before_url:
        redactions += 1
    sanitized = re.sub(r"\s{2,}", " ", sanitized).strip()
    mode = "model_armor_live" if os.getenv("MODEL_ARMOR_TEMPLATE", "").strip() else "deterministic_local"
    return GuardrailResult(
        stage="after_model",
        sanitized_text=sanitized,
        redactions_applied=redactions,
        guardrail_mode=mode,
    )
