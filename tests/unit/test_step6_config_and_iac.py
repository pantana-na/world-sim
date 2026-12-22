"""Step 6 Deterministic Unit Tests: Unified .env isolation, Zero-Trust IAM allowlist & Terraform syntax."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from world_sim.config_loader import (
    load_audit_log_config,
    load_reset_default_speed,
    load_unified_config,
    parse_env_file,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_env_example_parses_and_validates_cleanly() -> None:
    env_map = parse_env_file(REPO_ROOT / ".env.example")
    cfg = load_unified_config(env_map)
    assert cfg.gcp_region == "asia-southeast1"
    assert cfg.model_orchestrator == "gemini-4-hydrogen"
    assert cfg.nonprod.gcp_project != cfg.prod.gcp_project
    assert cfg.nonprod.min_instances == 1
    assert cfg.nonprod.max_instances == 1
    assert cfg.prod.min_instances >= 1
    audit_cfg = load_audit_log_config(env_map)
    assert audit_cfg.enabled is False
    assert audit_cfg.collection == "audit_runs"
    assert audit_cfg.retention_days == 30
    assert audit_cfg.include_prompts is True
    assert load_reset_default_speed(env_map) == 0


def test_config_rejects_nonprod_prod_collision_and_wildcard_iam() -> None:
    env_map = parse_env_file(REPO_ROOT / ".env.example")

    colliding = dict(env_map, PROD_GCP_PROJECT=env_map["NONPROD_GCP_PROJECT"])
    with pytest.raises(ValidationError, match="strictly isolated"):
        load_unified_config(colliding)

    bad_iam = dict(env_map, NONPROD_IAP_ALLOWED_PRINCIPALS="public-wildcard")
    with pytest.raises(ValidationError, match="must use explicit"):
        load_unified_config(bad_iam)
