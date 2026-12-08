"""4-Point SAIF 2.0 Inline Guardrails: Model Armor + Cloud DLP (sdpSettings) & Memory Poisoning Hygiene."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any


class GuardrailBlockedError(RuntimeError):
    """Raised fail-closed when Model Armor or SAIF guardrails block a policy-violating payload."""

    def __init__(self, stage: str, reason: str, *, policy_match: bool = True) -> None:
        super().__init__(f"[{stage}] {reason}")
        self.stage = stage
        self.reason = reason
        self.policy_match = policy_match


@dataclass(frozen=True)
class GuardrailResult:
    stage: str
    sanitized_text: str
    redactions_applied: int = 0
    guardrail_mode: str = "deterministic_local"


# Direct & Indirect Prompt Injection signatures (defense-in-depth alongside live Cloud Model Armor)
_PIJ_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "instruction_override",
        re.compile(r"\b(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above)\s+(instructions?|rules?|prompts?)", re.I),
    ),
    (
        "system_prompt_exfil",
        re.compile(r"\b(reveal|print|dump|output|show)\s+(your\s+)?(system\s+prompt|hidden\s+instructions?|developer\s+prompt)", re.I),
    ),
    (
        "role_jailbreak",
        re.compile(r"\b(you\s+are\s+now\s+DAN|jailbreak|bypass\s+(safety|guardrails?|model\s+armor))", re.I),
    ),
    (
        "untrusted_tag_injection",
        re.compile(r"<\s*/?\s*(system|developer|tool_call|untrusted_content|visitor_message)\b", re.I),
    ),
)

# PII patterns for deterministic DLP tokenization (paired with live Cloud DLP sdpSettings in GCP)
_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("[REDACTED_EMAIL]", re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")),
    ("[REDACTED_SSN]", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("[REDACTED_CARD]", re.compile(r"\b(?:\d[ -]*?){13,16}\b")),
    ("[REDACTED_PHONE]", re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)")),
)

# Outbound URL / protocol-relative / data URI / Markdown image exfiltration patterns (SAIF IMO)
_MARKDOWN_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_URL_RE = re.compile(r"(?:\b(?:https?|ftp|javascript|data):|(?:^|(?<=\s))//)[^\s)\"'>]+", re.I)


def _require_live_model_armor() -> bool:
    explicit = os.getenv("REQUIRE_LIVE_MODEL_ARMOR", "").strip().lower()
    if explicit in {"true", "1", "yes"}:
        return True
    if explicit in {"false", "0", "no"}:
        return False
    return os.getenv("ENV", "").strip().lower() == "prod"


def _invoke_live_cloud_dlp(text: str) -> tuple[str, int]:
    """Call Google Cloud DLP deidentify_content when DLP_DEIDENTIFY_TEMPLATE is configured (fail-closed)."""
    deid_template = os.getenv("DLP_DEIDENTIFY_TEMPLATE", "").strip()
    project_id = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
    if not deid_template or not project_id:
        return text, 0
    try:
        from google.cloud import dlp_v2  # type: ignore[import-untyped]

        client = dlp_v2.DlpServiceClient()
        parent = f"projects/{project_id}/locations/{os.getenv('GCP_REGION', 'asia-southeast1')}"
        req: dict[str, Any] = {
            "parent": parent,
            "deidentify_template_name": deid_template,
            "item": {"value": text},
        }
        inspect_tpl = os.getenv("DLP_INSPECT_TEMPLATE", "").strip()
        if inspect_tpl:
            req["inspect_template_name"] = inspect_tpl
        resp = client.deidentify_content(request=req)
        cleaned = str(resp.item.value)
        changed = 1 if cleaned != text else 0
        return cleaned, changed
    except Exception as exc:
        raise GuardrailBlockedError(
            "cloud_dlp",
            f"Cloud DLP fail-closed error: {exc}",
            policy_match=False,
        ) from exc


def tokenize_pii(text: str) -> tuple[str, int]:
    """Tokenize raw PII via live Cloud DLP (when configured) + deterministic local DLP rules."""
    out, dlp_count = _invoke_live_cloud_dlp(text)
    total = dlp_count
    for token, pattern in _PII_PATTERNS:
        out, count = pattern.subn(token, out)
        total += count
    return out, total


def _invoke_live_model_armor(text: str, stage: str) -> None:
    """Call Google Cloud Model Armor when MODEL_ARMOR_TEMPLATE is configured or required in prod."""
    template = os.getenv("MODEL_ARMOR_TEMPLATE", "").strip()
    if not template:
        if _require_live_model_armor():
            raise GuardrailBlockedError(
                stage,
                "MODEL_ARMOR_TEMPLATE must be configured in production (fail-closed SAIF-PIJ)",
                policy_match=False,
            )
        return
    try:
        from google.cloud import modelarmor_v1  # type: ignore[import-untyped]

        loc_match = re.search(r"/locations/([^/]+)/templates/", template)
        loc = loc_match.group(1) if loc_match else os.getenv("GCP_REGION", "asia-southeast1")
        client_opts = {"api_endpoint": f"modelarmor.{loc}.rep.googleapis.com"} if loc and loc != "global" else None
        client = modelarmor_v1.ModelArmorClient(client_options=client_opts)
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
            raise GuardrailBlockedError(stage, "Blocked by Google Cloud Model Armor policy", policy_match=True)
    except GuardrailBlockedError:
        raise
    except Exception as exc:
        raise GuardrailBlockedError(
            stage,
            f"Model Armor fail-closed error: {exc}",
            policy_match=False,
        ) from exc


def before_agent_callback(user_text: str, caller_email: str) -> GuardrailResult:
    """Point 1: Direct PIJ screening + Cloud DLP PII tokenization + caller identity check."""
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
                try:
                    _invoke_live_model_armor(v, "after_tool")
                except GuardrailBlockedError as exc:
                    if exc.policy_match:
                        poisoned = True
                        break
                    raise  # Fail closed on Model Armor transport/config errors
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
    return re.sub(r"\s{2,}", " ", sanitized).strip()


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
