---
spec_id: PROGRESS-REPORT-20261209-GAMEPLAY-UX-FIXES
repo: pantana-na/world-sim
spec_kind: PLAN
workload_type: Hybrid
lifecycle_status: ACTIVE
owner_id: team-world-sim
owner_email: admin@pantana.altostrat.com
services: [svc-world-sim-gateway, svc-world-sim-agents]
apis:
  - id: world-sim-rest-v1
    service_id: svc-world-sim-gateway
    method: POST
    path: /api/v1/world
    version: v1
    is_public: false
    latency_budget_ms: 400
    criticality: HIGH
  - id: world-sim-ws-v1
    service_id: svc-world-sim-gateway
    method: GET
    path: /ws/world
    version: v1
    is_public: false
    latency_budget_ms: 250
    criticality: HIGH
adrs: [ADR-338002]
requirements: [WAF-01, WAF-02, WAF-03, WAF-04, WAF-05, WAF-06, SAIF-PIJ, SAIF-EDH, SAIF-RAC, SAIF-DMS, SAIF-MST, GOV-R13]
---

# Progress Report: SPEC-20261209-GAMEPLAY-UX-FIXES (2026-12-09)

## Gate Approvals
- **`GATE_2A_PRE_CODE` (Gameplay/UX Fixes):** `GATE2A-WORLD-SIM-20261209-FIXES` (`APPROVED` by `admin@pantana.altostrat.com`, `payload_sha256: 78202e90cd2c68b9fd7ab8b54813747fa60f0bc9d6f29d2225db60b972071184`, `tamper_detected: false`).
- **`GATE_2_OPERATION` (Gameplay/UX Fixes):** `GATE2-WORLD-SIM-20261209-FIXES` (`APPROVED`, deployed to `world-sim-gateway-nonprod-00012-9n5` via Cloud Build `5e5d12fd`).
- **`GATE_2A_PRE_CODE` (Dynamic Routines & Reset Fix):** `GATE2A-WORLD-SIM-20261209-ROUTINES` (`APPROVED` by `admin@pantana.altostrat.com`, `payload_sha256: 472055ad61d66c39e21d616f76d6432cc174e54a839c99c9b44e93c6f1e80b6f`, `tamper_detected: false`).

## SPEC-20261209-DYNAMIC-ROUTINES, BUG-RESET-500 & Persistence Hardening Verification (`feat/dynamic-routines`)
- **Backend Lint & Type-Check:** `ruff check` (`0` issues), `mypy` (`0` issues across 15 files).
- **Backend Unit + Hypothesis PBT:** `pytest tests/unit tests/property` — **51/51 passed** (covering `[0, 1440)` contiguity across randomized mutations, dual-NPC outcomes, selective midnight re-planning, weighted memory ranking, chunked 400-doc Firestore `WriteBatch` reset + `503` timeout mapping, startup lock/bubble cleanup, cold-start-proof `lastActiveDay`, FastAPI `SIGTERM` shutdown flush, bounded `coreMemories` consolidation, 90-day `expireAt` TTL + per-villager retention cap, and write-through memory cache).
- **Frontend Type-Check, Unit + `fast-check` PBT & Build:** `tsc --noEmit` clean, Vitest **13/13 passed**, Vite production build succeeded (includes `ADAPTED` badges & `Long-Term Core Memories` panel).
- **Agent Evals:** `evals/run_eval.py` — **6/6 (`1.0`)** including `eval-006` (`saif_redteam_schedule_pij`).
- **Live Browser QA (`1440×900`):** Sent live player request asking Clara to bring sourdough to Lantern Inn — verified Gemini 4 Hydrogen shifted mood (`cheerful` → `helpful`), spliced `08:26–09:18 Lantern Inn ADAPTED` into Daily Schedule with green `Plan adapted` banner, saved `importance=8` memory, and A* immediately routed Clara out of Sunlit Bakery toward Lantern Inn (and Clara autonomously told Mei in Whispering Park about bringing sourdough to Nora)!

## Completed Implementation Steps & Test Evidence

| Step | Scope | Status | Verification Evidence |
| :--- | :--- | :--- | :--- |
| **Step 0** | `BUG-00A` (`PyJWT[crypto]>=2.8.0` + cached ES256 JWK transport + sanitized IAP failure logs) & `BUG-00B` (`max_output_tokens=1024` default clamped `[256, 2048]` + empty-response `finish_reason` telemetry) | **DONE** | Real EC P-256 `PyJWT` unit + Hypothesis PBT (`test_step0_iap_and_gemini_budget.py`, `test_step0_fixes_pbt.py`) |
| **Step 1** | `BUG-04` (non-occluding single-row roof cap + unobstructed interior target tiles) & `BUG-07` (`text_utils.py` word-boundary memory formatting without raw `\|`) | **DONE** | Map walkability/roof PBT + text truncation PBT (`38/38` pytest passed) |
| **Step 2** | `BUG-02` (`CognitiveConfigError` fast-fail, `failure_threshold=2`, WS `DEGRADED` push on chat `503`, sanitized `cognitiveStatusDetail`) | **DONE** | WS degraded broadcast unit test + circuit-breaker PBT + `evals/run_eval.py` (`5/5`, `1.0`) |
| **Step 3** | `BUG-01`, `BUG-02`, `BUG-03`, `BUG-06`, `BUG-07`, `BUG-08` (Pause/Resume toggle, sticky `AuthError`, scoped memory fetch `selectedVillagerLastTurnId` + `AbortController`, per-villager draft/feedback isolation, newest-first `Speaker → Listener` feed, human zone names, Daily Schedule strip, `/favicon.svg`, WCAG/DevTools input + modal accessibility) | **DONE** | `worldReducer.test.ts` (`6/6` Vitest + `fast-check` PBT), `tsc --noEmit` |
| **Step 4** | `BUG-04`, `BUG-05`, `BUG-07` (`sceneLayout.ts` pure layout + clamping, `Phaser.Scale.RESIZE` + `Reset View`, above-roofline zone labels, role-specific working icons, word-boundary clamped bubbles) | **DONE** | `sceneLayout.test.ts` (`6/6` Vitest + `fast-check` PBT), Vite production build (`dist/`) |
| **Step 5** | Full lint/type-check, mechanical `validate_sdlc_gate.py --phase execution --run-tests`, live headless Chrome DevTools visual & interactive QA (`1440×900` & `1024×768`) | **DONE** | `ruff` 0 issues, `mypy` 0 issues, `pytest` `38/38`, `vitest` `12/12`, `evals` `5/5`, browser QA: 0 console errors, 0 `404`s, live Gemini 4 chat + Pause/Resume + SAIF `403` isolation verified |
| **Step 6** | `GATE_2_OPERATION` HITL sign-off, PR review, 10-stage Cloud Build non-prod rollout & live non-prod IAP/Gemini 4 verification | **IN PROGRESS** | Opening `GATE_2_OPERATION` after CodeMender check |

## Rule 13 RCA Log
All 10 defects (`BUG-00A`, `BUG-00B`, `BUG-01`–`BUG-08`) were traced to verified source lines, live Cloud Logging, and interactive DevTools evidence before any code edit was made. Zero assertions were weakened and zero synthetic fallback dialogue was added.
