"""Validated unified `.env` configuration schema enforcing strict Non-Prod/Prod isolation and Zero-Trust IAM."""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, Field, field_validator, model_validator

_ALLOWED_IAM_PRINCIPAL_RE = re.compile(r"^(user|group|serviceAccount|domain):[^\s,]+$")
_VALID_GCP_PROJECT_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")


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
