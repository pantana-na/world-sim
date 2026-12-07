# CodeMender & Static SAST Security Audit Report (`world-sim`, 2026-12-07)

## Audit Metadata
- **Repository:** `pantana-na/world-sim` (PR #1: `feat/world-sim-initial-pr` → `main`)
- **Specification:** [`specs/features/SPEC-20261207-VILLAGE-SIM.md`](../specs/features/SPEC-20261207-VILLAGE-SIM.md)
- **Live Non-Prod Revision:** `world-sim-gateway-nonprod-00002-4gm` (`world-sim-np-516608`, `asia-southeast1`, `sha256:8ac793ae1fbefcc8bb77ef6f410599528a42f80b4333ad834b4a6ffb80aff5e8`)
- **SAST Mode:** `SAST_MODE=FALLBACK_STATIC` (Ruff Bandit `--select S`, Mypy strict types, TypeScript strict `tsc --noEmit`, Terraform IAM allowlist + declarative IAP checks, independent `pr-reviewer` audit, plus live Cloud Spanner `SecurityComplianceImpactView` query via MCP `run_codemender_audit`)
- **Open High / Critical Findings:** **0** (`GATE_2_OPERATION` verified & PR #1 re-review verdict `APPROVE_WITH_NITS`)

## Check Matrix

| Security Gate | Tool / Verification | Findings | Status |
| :--- | :--- | :---: | :---: |
| **Python SAST (Bandit `S`-rules)** | `.venv/bin/ruff check backend/ agents/ evals/ tests/` (`select = [..., "S"]`) | 0 | **PASS** |
| **Static Type Safety (Python)** | `.venv/bin/mypy backend/ agents/ evals/` (14 source files) | 0 | **PASS** |
| **Static Type Safety (TypeScript)** | `npm run typecheck` (`tsc --noEmit --strict`) | 0 | **PASS** |
| **SAIF 2.0 4-Point Guardrails & DLP** | `pytest` Unit + Hypothesis PBT (`test_step2_*`: PIJ, Indirect PIJ per-record quarantine, Cloud DLP email/phone/SSN redaction, `https://`/`//`/`data:` URL scrub, `HALF_OPEN` probe release) + `evals/run_eval.py` (5/5) | 0 | **PASS** |
| **Zero-Trust Pattern 1B IAP & Headers** | `verify_iap_jwt` (`public_key-jwk` + `iss == "https://cloud.google.com/iap"`), fail-closed unset `ENV` + loopback + `K_SERVICE`, WS `1008`, CSP/security headers, declarative Terraform `iap_enabled = true` + `roles/iap.httpsResourceAccessor` | 0 | **PASS** |
| **Supply Chain & Container Hardening** | SHA-256 pinned `node:22-slim` & `python:3.12-slim` in `Dockerfile` + `cloudbuild.yaml`, reproducible `npm ci` against public `registry.npmjs.org`, non-root `USER 10001`, `ENV=prod` | 0 | **PASS** |
| **WAF 6-Pillar & SAIF 2.0 Compliance** | `validate_waf_saif.py --workload-type hybrid --strict` | 0 | **PASS (10/10)** |
| **Spanner Security Findings Store** | MCP `run_codemender_audit` (`gemini-4-neon` + `model_armor_live`) → `SecurityComplianceImpactView` | 0 | **PASS** |
| **Independent PR #1 Code Review** | Independent read-only `pr-reviewer` subagent (`REQUEST_CHANGES` → all F-01–F-15 + R-01/R-02/R-04 fixed → `APPROVE_WITH_NITS`) | 0 blockers | **PASS** |
