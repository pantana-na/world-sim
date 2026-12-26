"""Validated unified `.env` configuration schema enforcing strict Non-Prod/Prod isolation and Zero-Trust IAM."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

_ALLOWED_IAM_PRINCIPAL_RE = re.compile(r"^(user|group|serviceAccount|domain):[^\s,]+$")
_VALID_GCP_PROJECT_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
_VALID_COLLECTION_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]{1,62}$")


class AuditLogConfig(BaseModel):
    """Configuration for toggleable persistent detailed audit logging (Firestore / SQLite)."""

    enabled: bool = False
    collection: str = Field(default="audit_runs")
    retention_days: int = Field(default=30, ge=0, le=3650)
    include_prompts: bool = True
    snapshot_interval_minutes: int = Field(default=60, ge=0, le=1440)
    max_prompt_chars: int = Field(default=16000, ge=500, le=100000)

    @field_validator("collection")
    @classmethod
    def _validate_collection(cls, v: str) -> str:
        cleaned = v.strip()
        if not _VALID_COLLECTION_RE.match(cleaned) or cleaned == "worlds":
            raise ValueError(
                f"Invalid DETAILED_AUDIT_LOG_COLLECTION {v!r}: must be alphanumeric/_/- and distinct from 'worlds'"
            )
        return cleaned


class MemoryBankConfig(BaseModel):
    """v2.28 Configuration for standalone Vertex AI Agent Engine Memory Bank (long-term recall)."""

    enabled: bool = False
    project_id: str = ""
    location: str = Field(default="asia-southeast1")
    agent_engine_id: str = ""
    timeout_sec: float = Field(default=4.0, ge=0.5, le=15.0)
    top_k: int = Field(default=5, ge=1, le=12)
    min_importance_for_ingest: int = Field(default=8, ge=1, le=10)


class EnvironmentBlock(BaseModel):
    gcp_project: str
    cloud_run_service: str = Field(min_length=3, max_length=63)
    min_instances: int = Field(ge=0, le=20)
    max_instances: int = Field(ge=1, le=50)
    iap_allowed_principals: list[str] = Field(min_length=1)

    @field_validator("gcp_project")
    @classmethod
    def _validate_project(cls, v: str) -> str:
        if not _VALID_GCP_PROJECT_RE.match(v):
            raise ValueError(f"Invalid GCP project ID format: {v!r}")
        return v

    @field_validator("iap_allowed_principals")
    @classmethod
    def _validate_principals_allowlist(cls, principals: list[str]) -> list[str]:
        cleaned: list[str] = []
        for p in principals:
            item = p.strip()
            if not _ALLOWED_IAM_PRINCIPAL_RE.match(item):
                raise ValueError(
                    f"Principal {item!r} rejected: must use explicit user:, group:, serviceAccount:, or domain: prefix"
                )
            cleaned.append(item)
        return cleaned

    @model_validator(mode="after")
    def _validate_scaling(self) -> EnvironmentBlock:
        if self.max_instances < self.min_instances:
            raise ValueError("max_instances must be >= min_instances")
        return self


class UnifiedDeploymentConfig(BaseModel):
    gcp_region: str = "asia-southeast1"
    model_location: str = "global"
    model_orchestrator: str = "gemini-4-hydrogen"
    nonprod: EnvironmentBlock
    prod: EnvironmentBlock

    @model_validator(mode="after")
    def _enforce_namespace_isolation(self) -> UnifiedDeploymentConfig:
        if self.nonprod.gcp_project == self.prod.gcp_project:
            raise ValueError("NONPROD_GCP_PROJECT and PROD_GCP_PROJECT must be strictly isolated")
        if self.nonprod.cloud_run_service == self.prod.cloud_run_service:
            raise ValueError("NONPROD and PROD Cloud Run service names must not collide")
        return self


def parse_env_file(path: Path) -> dict[str, str]:
    """Safely parse KEY=VALUE lines without executing shell commands (no raw `source`)."""
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def parse_bool_env(raw: str | None, default: bool = False) -> bool:
    if raw is None:
        return default
    cleaned = raw.strip().lower()
    if cleaned in ("1", "true", "yes", "on"):
        return True
    if cleaned in ("0", "false", "no", "off", ""):
        return False
    return default


def load_audit_log_config(env_map: Mapping[str, str]) -> AuditLogConfig:
    """Parse detailed audit logging parameters from `.env` or `os.environ`."""
    def _int_val(key: str, default: int) -> int:
        raw = env_map.get(key, "").strip()
        if not raw:
            return default
        try:
            return int(raw)
        except ValueError:
            return default

    return AuditLogConfig(
        enabled=parse_bool_env(env_map.get("DETAILED_AUDIT_LOG_ENABLED"), default=False),
        collection=env_map.get("DETAILED_AUDIT_LOG_COLLECTION", "audit_runs").strip() or "audit_runs",
        retention_days=max(0, min(3650, _int_val("DETAILED_AUDIT_LOG_RETENTION_DAYS", 30))),
        include_prompts=parse_bool_env(env_map.get("DETAILED_AUDIT_LOG_INCLUDE_PROMPTS"), default=True),
        snapshot_interval_minutes=max(0, min(1440, _int_val("DETAILED_AUDIT_LOG_SNAPSHOT_INTERVAL_MINUTES", 60))),
        max_prompt_chars=max(500, min(100000, _int_val("DETAILED_AUDIT_LOG_MAX_PROMPT_CHARS", 16000))),
    )


def load_memory_bank_config(env_map: Mapping[str, str]) -> MemoryBankConfig:
    """Parse Vertex AI Agent Engine Memory Bank parameters from `.env` or `os.environ`."""
    def _int_val(key: str, default: int) -> int:
        raw = env_map.get(key, "").strip()
        if not raw:
            return default
        try:
            return int(raw)
        except ValueError:
            return default

    def _float_val(key: str, default: float) -> float:
        raw = env_map.get(key, "").strip()
        if not raw:
            return default
        try:
            return float(raw)
        except ValueError:
            return default

    project = (
        env_map.get("MEMORY_BANK_PROJECT", "").strip()
        or env_map.get("GOOGLE_CLOUD_PROJECT", "").strip()
    )
    location = (
        env_map.get("MEMORY_BANK_LOCATION", "").strip()
        or env_map.get("GCP_REGION", "").strip()
        or "asia-southeast1"
    )
    engine_id = env_map.get("MEMORY_BANK_AGENT_ENGINE_ID", "").strip()
    return MemoryBankConfig(
        enabled=parse_bool_env(env_map.get("MEMORY_BANK_ENABLED"), default=False),
        project_id=project,
        location=location,
        agent_engine_id=engine_id,
        timeout_sec=max(0.5, min(15.0, _float_val("MEMORY_BANK_TIMEOUT_SEC", 4.0))),
        top_k=max(1, min(12, _int_val("MEMORY_BANK_TOP_K", 5))),
        min_importance_for_ingest=max(1, min(10, _int_val("MEMORY_BANK_MIN_IMPORTANCE", 8))),
    )


def load_reset_default_speed(env_map: Mapping[str, str]) -> Literal[0, 1, 2, 4]:
    """Return validated simulation speed applied after `/api/v1/world/reset` (default 0 = paused)."""
    raw = env_map.get("RESET_DEFAULT_SPEED", "0").strip()
    if raw == "1":
        return 1
    if raw == "2":
        return 2
    if raw == "4":
        return 4
    return 0


def load_unified_config(env_map: dict[str, str]) -> UnifiedDeploymentConfig:
    """Validate unified deployment config from parsed `.env` key-value map."""
    return UnifiedDeploymentConfig(
        gcp_region=env_map.get("GCP_REGION", "asia-southeast1"),
        model_location=env_map.get("MODEL_LOCATION", "global"),
        model_orchestrator=env_map.get("MODEL_ORCHESTRATOR", "gemini-4-hydrogen"),
        nonprod=EnvironmentBlock(
            gcp_project=env_map["NONPROD_GCP_PROJECT"],
            cloud_run_service=env_map["NONPROD_CLOUD_RUN_SERVICE"],
            min_instances=int(env_map.get("NONPROD_MIN_INSTANCES", "0")),
            max_instances=int(env_map.get("NONPROD_MAX_INSTANCES", "3")),
            iap_allowed_principals=[
                p for p in env_map.get("NONPROD_IAP_ALLOWED_PRINCIPALS", "").split(",") if p.strip()
            ],
        ),
        prod=EnvironmentBlock(
            gcp_project=env_map["PROD_GCP_PROJECT"],
            cloud_run_service=env_map["PROD_CLOUD_RUN_SERVICE"],
            min_instances=int(env_map.get("PROD_MIN_INSTANCES", "1")),
            max_instances=int(env_map.get("PROD_MAX_INSTANCES", "10")),
            iap_allowed_principals=[
                p for p in env_map.get("PROD_IAP_ALLOWED_PRINCIPALS", "").split(",") if p.strip()
            ],
        ),
    )
