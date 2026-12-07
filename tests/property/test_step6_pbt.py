"""Step 6 Generative Property-Based Tests (Hypothesis): Environment namespace isolation & IAM allowlist."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from world_sim.config_loader import EnvironmentBlock, UnifiedDeploymentConfig

_PROJECT_ST = st.from_regex(r"[a-z][a-z0-9-]{5,18}[a-z0-9]", fullmatch=True)


@given(project=_PROJECT_ST)
@settings(max_examples=40)
def test_pbt_nonprod_and_prod_can_never_share_project(project: str) -> None:
    block = EnvironmentBlock(
        gcp_project=project,
        cloud_run_service="world-sim-nonprod",
        min_instances=0,
        max_instances=3,
        iap_allowed_principals=["user:dev@example.com"],
    )
    prod_block = EnvironmentBlock(
        gcp_project=project,
        cloud_run_service="world-sim-prod",
        min_instances=1,
        max_instances=5,
        iap_allowed_principals=["group:players@example.com"],
    )
    with pytest.raises(ValidationError):
        UnifiedDeploymentConfig(nonprod=block, prod=prod_block)


@given(
    bad_principal=st.text(min_size=1, max_size=30).filter(
        lambda s: not s.strip().startswith(("user:", "group:", "serviceAccount:", "domain:"))
    )
)
@settings(max_examples=50)
def test_pbt_iam_allowlist_rejects_untyped_or_wildcard_principals(bad_principal: str) -> None:
    with pytest.raises(ValidationError):
        EnvironmentBlock(
            gcp_project="world-sim-nonprod-001",
            cloud_run_service="world-sim-nonprod",
            min_instances=0,
            max_instances=3,
            iap_allowed_principals=[bad_principal],
        )
