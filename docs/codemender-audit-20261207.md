# CodeMender & Static SAST Security Audit Report (`world-sim`, 2026-12-07)

## Audit Metadata
- **Repository:** `pantana-na/world-sim`
- **Specification:** [`specs/features/SPEC-20261207-VILLAGE-SIM.md`](../specs/features/SPEC-20261207-VILLAGE-SIM.md)
- **SAST Mode:** `SAST_MODE=FALLBACK_STATIC` (Ruff Bandit `--select S`, Mypy strict types, TypeScript strict `tsc --noEmit`, Terraform IAM allowlist checks, plus live Cloud Spanner `SecurityComplianceImpactView` query via MCP `run_codemender_audit`)
- **Open High / Critical Findings:** **0** (`GATE_2_OPERATION` & `GATE_3_PROD_DEPLOY` clear)

## Check Matrix

| Security Gate | Tool / Verification | Findings | Status |
| :--- | :--- | :---: | :---: |
| **Python SAST (Bandit `S`-rules)** | `.venv/bin/ruff check backend/ agents/ tests/` (`select = [..., "S"]`) | 0 | **PASS** |
| **Static Type Safety (Python)** | `.venv/bin/mypy backend/ agents/` (13 source files) | 0 | **PASS** |
| **Static Type Safety (TypeScript)** | `npm run typecheck` (`tsc --noEmit --strict`) | 0 | **PASS** |
| **SAIF 2.0 4-Point Guardrails** | `pytest` Unit + Hypothesis PBT (`test_step2_*`: PIJ, Indirect PIJ, DLP PII, URL scrub, turn caps) | 0 | **PASS** |
| **Zero-Trust Pattern 1B IAP & IAM** | `test_iap_auth_fails_closed_on_cloud_run` + `test_step6_pbt` IAM allowlist + `terraform/variables.tf` validation | 0 | **PASS** |
| **Container Runtime Hardening** | `Dockerfile` multi-stage non-root `USER 10001`, zero embedded secrets | 0 | **PASS** |
| **WAF 6-Pillar & SAIF 2.0 Compliance** | `validate_waf_saif.py --workload-type hybrid --strict` | 0 | **PASS (10/10)** |
| **Spanner Security Findings Store** | MCP `run_codemender_audit` → `SecurityComplianceImpactView` (`min_severity=HIGH`) | 0 | **PASS** |
