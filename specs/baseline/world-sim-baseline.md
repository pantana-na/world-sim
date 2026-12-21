---
spec_id: BASELINE-20261221-WORLD-SIM
repo: pantana-na/world-sim
spec_kind: BASELINE
workload_type: Hybrid
lifecycle_status: ACTIVE
owner_id: team-world-sim
owner_email: pantana@google.com
policy_source: LOCAL_FALLBACK_DEGRADED
as_of_timestamp: "2026-12-21T07:10:00Z"
services:
  - svc-world-sim-gateway
  - svc-world-sim-village-agent
apis:
  - id: api-world-sim-health
    service_id: svc-world-sim-gateway
    method: GET
    path: /health
    version: v1
    is_public: false
    latency_budget_ms: 50
    criticality: HIGH
  - id: api-world-sim-healthz
    service_id: svc-world-sim-gateway
    method: GET
    path: /healthz
    version: v1
    is_public: false
    latency_budget_ms: 250
    criticality: HIGH
  - id: api-world-sim-map
    service_id: svc-world-sim-gateway
    method: GET
    path: /api/v1/world/map
    version: v1
    is_public: false
    latency_budget_ms: 100
    criticality: MEDIUM
  - id: api-world-sim-state
    service_id: svc-world-sim-gateway
    method: GET
    path: /api/v1/world/state
    version: v1
    is_public: false
    latency_budget_ms: 150
    criticality: HIGH
  - id: api-world-sim-control
    service_id: svc-world-sim-gateway
    method: POST
    path: /api/v1/world/control
    version: v1
    is_public: false
    latency_budget_ms: 250
    criticality: MEDIUM
  - id: api-world-sim-reset
    service_id: svc-world-sim-gateway
    method: POST
    path: /api/v1/world/reset
    version: v1
    is_public: false
    latency_budget_ms: 2000
    criticality: HIGH
  - id: api-world-sim-memories
    service_id: svc-world-sim-gateway
    method: GET
    path: /api/v1/villagers/{villager_id}/memories
    version: v1
    is_public: false
    latency_budget_ms: 200
    criticality: MEDIUM
  - id: api-world-sim-chat
    service_id: svc-world-sim-gateway
    method: POST
    path: /api/v1/villagers/{villager_id}/chat
    version: v1
    is_public: false
    latency_budget_ms: 3000
    criticality: HIGH
  - id: api-world-sim-ws
    service_id: svc-world-sim-gateway
    method: GET
    path: /ws/world
    version: v1
    is_public: false
    latency_budget_ms: 100
    criticality: HIGH
calls_apis:
  - service_id: svc-world-sim-gateway
    api_id: api-world-sim-chat
    call_mode: SYNC_HTTP
    criticality: HIGH
depends_on:
  - source_service_id: svc-world-sim-gateway
    target_service_id: svc-world-sim-village-agent
    dependency_type: SYNC_RPC
adrs:
  - ADR-338002
  - ADR-630872
requirements:
  - WAF-01
  - WAF-02
  - WAF-03
  - WAF-04
  - WAF-05
  - WAF-06
  - SAIF-PIJ
  - SAIF-EDH
  - SAIF-RAC
  - SAIF-DMS
  - SAIF-MST
  - GOV-R13
---

# Re-Baselined System Specification: World-Sim (Willowbrook 2D AI Village Life Simulation)

## Document Control

| Field | Value |
| :--- | :--- |
| **Baseline ID** | `BASELINE-20261221-WORLD-SIM` |
| **Workload Type** | `Hybrid` |
| **Assessment Track** | `Track B: Modern Cloud-Native (Re-Baselined Post-v1.2)` |
| **Status** | `Verified Baseline` |
| **Author** | `Pantana (team-world-sim)` |
| **Date** | `2026-12-21` |
| **Version** | `2.0` |
| **Baseline Commit Anchor** | `ca87c11` (`main` — includes PR #1 initial sim, PR #2 CI hardening, PR #3 Spanner/prod metadata, PR #4 gameplay UX & P0 fixes, PR #5 dynamic routines & Cloud Run cold-start hardening) |
| **Unified Feature Spec** | `specs/features/SPEC-20261221-WORLD-SIM-UNIFIED.md` |
| **Companion Artifacts** | `docs/waf-saif-review_world-sim.md`, `docs/world-sim-architecture.md`, `docs/codemender-audit-20261207.md` |

---

## 1. Executive Summary & Problem Framing (As-Is)

### 1.1 Business Context, As-Is Purpose & Complete Live Game Features Inventory
- **Current System Purpose:** **World-Sim (Willowbrook)** is an interactive browser-based 2D AI Village Life Simulation running on **Google Cloud Run (`asia-southeast1`, `world-sim-np-516608`)** behind **Pattern 1B Direct Cloud Run IAP** with **Firestore Native** persistence (and SQLite local mode). Six autonomous villagers inhabit a procedural 32×24 pixel-art village across 8 named zones, walking along A* paths, conversing naturally via **Vertex AI Gemini 4 Hydrogen (`gemini-4-hydrogen`)**, dynamically shifting moods and adapting schedules in real time, and consolidating episodic memories across days.

#### Complete Live Game Features Inventory (`main @ ca87c11`)
1. **32×24 Procedural Pixel-Art Village & 8 Zones (`village_map.py`, `proceduralAssets.ts`, `VillageScene.ts`):**
   - Zones: *Sunlit Bakery* (`bakery`), *Ember Forge* (`forge`), *Dewdrop Apothecary* (`herbal_shop`), *Starlight Library* (`library`), *Willowbrook Farm* (`farm`), *Lantern Inn* (`inn`), *Town Square* (`town_square`), *Whispering Park* (`park`).
   - 4 depth-sorted Tiled-compatible layers (`ground`, `buildings`, `props`, `roofs`) where roof overhangs stay on non-walkable northern wall tiles (`roofs[y][x] == -1` on every walkable tile) and zone labels anchor above rooflines with zero door collision.
   - Dynamic day/night ambient lighting overlay (night tint `< 05:30` and `>= 21:00`, dawn/dusk transitions).
   - Responsive `Phaser.Scale.RESIZE` viewport with drag-to-pan, mouse-wheel zoom (`0.55×`–`2.0×`), and `Reset View` camera fit.
2. **6 Autonomous Villagers (`roster.py`):**
   - **Clara** (*Baker*, `clara-baker`, warm/cheerful, `#f59e0b`), **Bram** (*Blacksmith*, `bram-blacksmith`, stoic/pragmatic, `#ef4444`), **Mei** (*Herbalist*, `mei-herbalist`, observant botanist, `#10b981`), **Owen** (*Librarian*, `owen-librarian`, thoughtful historian, `#6366f1`), **Tariq** (*Farmer*, `tariq-farmer`, upbeat grower, `#84cc16`), **Nora** (*Innkeeper*, `nora-innkeeper`, hospitable organizer, `#a855f7`).
   - Each starts with a contiguous, non-overlapping 24-hour (`0..1440` min) daily schedule across `SLEEPING`, `WORKING`, `EATING`, `SOCIALIZING`, `REFLECTING`, and `IDLE` states, plus role-specific working icons (`🥖`, `🔨`, `🌿`, `📚`, `🌾`, `🍲`).
3. **Deterministic Simulation Loop & A* Pathfinding (`engine.py`):**
   - Non-blocking `0.5s` async tick loop advancing in-game time by `speed` minutes (`0` paused, `1×`, `2×`, `4×`).
   - A* shortest-path tile navigation on the 32×24 collision grid with smooth client-side sprite interpolation and interior-tile target selection.
   - Broadcasts `world_snapshot`, `world_tick`, and `dialogue_turn` over `WS /ws/world`.
4. **Autonomous NPC-to-NPC Conversations (`engine.py`, `agent.py`):**
   - Proximity trigger: Manhattan distance `<= 3`, both villagers awake, `120` in-game minute cooldown, max `2` concurrent conversations, max `6` turns, only while `cognitive_status == ONLINE`.
   - Floating speech bubbles dynamically positioned above sprites, word-boundary truncated, and clamped inside world bounds (flipping below near top edge).
5. **Player-to-NPC Chat & Per-Villager UX (`app.py`, `App.tsx`, `worldReducer.ts`):**
   - Authenticated player sends up to `400` chars (`POST /api/v1/villagers/{id}/chat`), protected by per-caller sliding-window rate limit (`10 req/min`), `X-Idempotency-Key`, and 4-point SAIF guardrails.
   - Per-villager isolated `chatDrafts` and `chatFeedbackById` maps (cleared on reset), newest-first `Speaker → Listener` conversation feed, human-readable zone names, and Daily Schedule inspector strip.
6. **Dynamic Moods, Same-Day Schedule Adaptation & Midnight Re-Planning (`schedule_planner.py`, `engine.py`, `agent.py`):**
   - Player chat returns structured `ConversationReaction` (`reply`, optional `mood`, optional `scheduleChange`) in a single Gemini 4 call.
   - Completed NPC-to-NPC conversations run a single dual-participant `evaluate_npc_conversation_outcome` call (`NpcConversationOutcome`).
   - `apply_same_day_schedule_mutation()` clamps start/end times (`15..240` min duration), splits overlapping blocks, marks `isAdapted=True` + `reason`, clears stale A* paths for immediate rerouting, and renders an amber **`Adapted`** pill + tooltip in the UI.
   - Midnight rollover (`Day N -> Day N+1`) selectively re-plans (`PLAN_DAILY_ROUTINE`) only villagers active on Day `N` (`lastActiveDay`), grounded in recency + importance weighted memories (`select_weighted_memories`) and normalized gap-free via `normalize_daily_schedule()`.
7. **Episodic + Core Memory Consolidation & Cloud Run Lifecycle (`repository.py`, `engine.py`, `app.py`):**
   - Per-villager memories (`OBSERVATION`, `CONVERSATION`, `REFLECTION`, importance `1..10`) stored in Firestore subcollections (`worlds/{world_id}/villagers/{villager_id}/memories`, zero composite indexes, `max 200/villager`, `expireAt` +90d) or local SQLite.
   - Write-through per-villager RAM cache (`40` entries) + scoped frontend memory fetches (`selectedVillagerLastTurnId` + `AbortController`) cutting Firestore reads by ~80%–90%.
   - Long-term `coreMemories` (`<= 10`) consolidated from midnight reflections so formative events persist past raw memory pruning.
   - Startup stale-conversation cleanup, `SIGTERM` snapshot flush (`flush_on_shutdown`), `_world_epoch` async task fencing, and chunked `400`-doc Firestore `WriteBatch` reset (`25s` timeout) behind an accessible human-confirmed Reset modal (`confirm=true`).
8. **Zero-Trust Security, Guardrails & Graceful Degradation (`security.py`, `guardrails.py`, `agent.py`):**
   - Pattern 1B Direct Cloud Run IAP (`--iap`, `--no-allow-unauthenticated`, zero `allUsers`) with cached ES256 `PyJWKClient` (`1h` lifespan) JWT verification.
   - 4-point inline Model Armor + Cloud DLP callbacks (`before_agent`, `before_model`, `after_tool`, `after_model`) + `inspect_for_memory_poisoning()`.
   - 3-state `CircuitBreaker` (`CLOSED -> OPEN -> HALF_OPEN`), `CognitiveConfigError` fast-fail (`< 50ms`), and transparent `503 UPSTREAM_UNAVAILABLE_DEGRADED` + WS broadcast while deterministic movement continues uninterrupted.

### 1.2 As-Is Operational Scope & `[AI-Agent Only]` Autonomy Boundaries
- **Automated Workflows:** 2 Hz tick loop, A* movement, proximity NPC conversations, same-day schedule adaptation, selective midnight re-planning, periodic snapshot save (every 30 subticks), and `SIGTERM` flush.
- **Human-Gated Operations:** Speed control (`Pause/Resume`, `1×`, `2×`, `4×`), Player chat, human-confirmed World Reset (`confirm=true` + `X-Idempotency-Key`), PR merges to `main`, and deployment promotions.
- **`[AI-Agent Only]` Observed Remaining Gaps (Targeted in `v1.3`):**
  1. `VillageCognitiveClient` still invokes `google.genai` directly inside Cloud Run (`build_adk_village_orchestrator()` unused at runtime); no `VillageAgentRuntime` adapter yet.
  2. `CanonicalIntent.OTHERS` is defined in `models.py` but not enforced by a classifier; `max_llm_calls = 6` in `ModelRuntimeConfig` is declared but not actively decremented per session.
  3. `guardrails.py` lacks Unicode NFKC / zero-width canonicalization (`SAIF-MEV`) and `<untrusted_content>` tag stripping.
  4. Plain-text Python logging (no OTel `traceparent` spans or DLP-safe JSON Cloud Logging); no Terraform Cloud Monitoring SLO/burn-rate alerts, Cloud DLP templates, or `google_firestore_field` TTL declarations.
  5. `evals/run_eval.py` runs 6 mixed rows in `village_eval.jsonl` rather than split `single_turn.jsonl` + `multi_turn.jsonl` with 4-point + `safety_v3 <= 0.05` gates.

### 1.3 Observed Baseline SLAs, Traffic & Quality Metrics
- **Operational Metrics:** Cloud Run `asia-southeast1` (`1 vCPU / 1 GiB RAM`, `min_instances = 0` nonprod / `1` prod, `max_instances = 3` nonprod / `10` prod); deterministic `/map` & `/state` `< 50ms` local; Firestore I/O bounded at `5.0s` (`25.0s` reset).
- **AI / Eval Baseline:** Vertex AI `timeout_sec = 8.0`, `max_retries = 2`, `max_output_tokens = 1024`, `asyncio.Semaphore(3)`, `CircuitBreaker(failure_threshold=2, recovery_timeout_sec=30.0)`; `evals/run_eval.py` passes `6/6` baseline cases.

---

## 2. "As-Is" System Architecture, Topology & Reverse-Engineered Contracts

### 2.1 "As-Is" Architecture Diagram
```mermaid
sequenceDiagram
    autonumber
    actor Player as Authenticated User (IAP)
    participant SPA as Phaser 3 + React 19 SPA
    participant GW as FastAPI Gateway (cloud_run)
    participant Eng as VillageSimulation + SchedulePlanner
    participant Guard as 4-Point Guardrails (guardrails.py)
    participant LLM as In-Process google.genai (Gemini 4 Hydrogen)
    participant DB as Firestore Native / SQLite

    Player->>SPA: Browser Interaction (HTTP + WS)
    SPA->>GW: GET/POST /api/v1/* + WS /ws/world (ES256 IAP JWT)
    GW->>GW: authenticate_headers (PyJWKClient 1h cache)
    GW->>Eng: handle_player_chat / step_async / reset_world_async
    Eng->>DB: Write-Through Cache + Firestore Subcollections / WriteBatch
    Eng->>Guard: before_agent -> before_model -> after_tool -> after_model
    Guard->>LLM: Direct Vertex AI Call (gemini-4-hydrogen, LOW thinking)
    LLM-->>Guard: Advisory JSON (Reaction / Outcome / NextDayPlan)
    Guard-->>Eng: Sanitized Output + Poison Check
    Eng->>Eng: Deterministic [0,1440) Schedule Splice + A* Reroute
    Eng-->>GW: WorldSnapshot / PlayerChatResponse
    GW-->>SPA: JSON + WS Broadcast
```

### 2.2 Tier / Component Inventory
| Tier / Layer | Component | Technology & Version | Source Path(s) | Key Responsibilities |
| :--- | :--- | :--- | :--- | :--- |
| **Presentation / UI** | Phaser 3 Canvas + React SPA | Phaser `3.88.2`, React `19.0`, Vite `6.1`, TS `5.7` | `frontend/src/App.tsx`, `VillageScene.ts`, `proceduralAssets.ts`, `sceneLayout.ts`, `worldReducer.ts` | Procedural pixel-art map & sprites, responsive camera, clamped speech bubbles, day/night tint, speed/pause toggle, villager inspector, Daily Schedule `Adapted` strip, scoped memory fetches, accessible Reset modal. |
| **Service / Engine** | FastAPI Gateway & Simulation Engine | Python `3.12`, FastAPI `>=0.115`, Pydantic v2, `PyJWT[crypto]` | `backend/world_sim/app.py`, `engine.py`, `schedule_planner.py`, `models.py`, `village_map.py`, `roster.py`, `security.py`, `config_loader.py`, `text_utils.py` | ES256 IAP auth, rate limiter, idempotency store, 2 Hz deterministic sim, A* pathfinding, `[0,1440)` interval splicing, weighted memory scoring, cold-start cleanup, SIGTERM flush. |
| **Persistence** | World Repository | SQLite (`local`) / Firestore Native (`nonprod`/`prod`) | `backend/world_sim/repository.py` | `world_snapshots`, `dialogue` (`expireAt` +90d), per-villager `memories` (`max 200`, `expireAt` +90d), chunked `WriteBatch` reset (`<= 400` docs/batch). |
| **`[AI-Agent Only]` Cognitive Layer** | Cognitive Client & Guardrails | `google-genai`, optional `google-adk`, `modelarmor`, `dlp` | `agents/village_agent/agent.py`, `guardrails.py`, `agents-cli-manifest.yaml` | `gemini-4-hydrogen` / `gemini-4-argon`, 4-point Model Armor/DLP callbacks, 3-state `CircuitBreaker`, structured reactions & midnight planner. *(Still coupled in-process; `v1.3` decouples via `VillageAgentRuntime`.)* |
| **CI/CD & IaC** | Cloud Build & Terraform | Terraform, Cloud Build SLSA L3 | `cloudbuild.yaml`, `Dockerfile`, `terraform/main.tf`, `terraform/variables.tf` | 10-stage pipeline (lint/mypy/pytest, frontend build/test, evals, CodeMender/Bandit SAST, digest-pinned Docker + CVE scan, HITL SHA-256 check, Cloud Run rollout + smoke + rollback, Speed-1 Spanner sync). |

### 2.3 Current Compute Runtime, Config Inventory & Model Usage
- **Compute:** Single-container Cloud Run v2 (`world-sim-gateway-nonprod`, project `world-sim-np-516608`, `asia-southeast1`, `1 vCPU / 1 GiB RAM`, non-root `USER 10001`), serving built `frontend/dist` + FastAPI/WS.
- **Model Usage:** `MODEL_ORCHESTRATOR=gemini-4-hydrogen` (`MODEL_LOCATION=global`, `ThinkingLevel.LOW`, `max_output_tokens=1024`), regional fallback `gemini-4-argon` (`asia-southeast1`).
- **Config Inventory:** Unified `.env.example` validated by `config_loader.py` enforcing strict `NONPROD_GCP_PROJECT != PROD_GCP_PROJECT` isolation and explicit IAP principal prefixes; toolkit sync & HITL URLs updated to `s67m77fo7a-as.a.run.app`.

### 2.4 Reverse-Engineered Data Contracts & Hidden Business Logic Matrix
- **Endpoints:** `GET /health`, `GET /healthz`, `GET /api/v1/world/map`, `GET /api/v1/world/state`, `GET /api/v1/villagers/{id}/memories`, `POST /api/v1/world/control`, `POST /api/v1/world/reset`, `POST /api/v1/villagers/{id}/chat`, `WS /ws/world`.
- **Hidden Business Logic Matrix:**
  | Logic ID | Source Location | Discovered Business Rule | Side Effects | Disposition |
  | :--- | :--- | :--- | :--- | :--- |
  | `BL-001` | `schedule_planner.py:L131-L153` | Same-day mutations clamp `start = max(cur_min, mutation.start_minute)` and `end = min(1440, mutation.end_minute, start + 240)`; rejected if `< 15` min. | Replaces `[start, end)` preserving `[0, 1440)` contiguity. | Preserve Invariant |
  | `BL-002` | `engine.py:L85-L95` | Startup load clears stale `active_conversation_id` / `speech_bubble` and reverts `SOCIALIZING` to active schedule block. | Prevents stuck conversations after revision restart. | Preserve Invariant |
  | `BL-003` | `engine.py:L350-L375` | NPC proximity chats trigger when Manhattan dist `<= 3`, both awake, cooldown `>= 120` min, active `< 2`, and `cognitive_status == ONLINE`. | Updates `last_conversation_minute`, spawns async dialogue task. | Preserve Invariant |
  | `BL-004` | `security.py:L68-L76` | Local dev bypass requires `K_SERVICE` unset, `ENV == "local"`, AND loopback host (`127.0.0.1`, `::1`, `localhost`, `testclient`). | Fail-closed `401` on all other hosts/envs. | Preserve Invariant (`WAF-02`) |
  | `BL-005` | `agent.py:L517-L527` | `GuardrailBlockedError` records circuit success (not an outage); `CognitiveConfigError` trips breaker open immediately. | Controls `ONLINE` vs `DEGRADED`. | Preserve Invariant (`WAF-03`) |
  | `BL-006` | `village_map.py` | Every walkable tile (`walkable[y][x] == True`) has `roofs[y][x] == -1`; south-row doors keep roof eaves flanking `x != door.x`. | Prevents sprite occlusion under roofs. | Preserve Invariant |
  | `BL-007` | `repository.py` | `clear_world()` deletes dialogue & memories in `400`-doc `WriteBatch` chunks using empty `select([])` projection under `25s` timeout. | Prevents `BUG-RESET-500` serial timeout. | Preserve Invariant (`WAF-03`) |
  | `BL-008` | `worldReducer.ts` | `TICK_RECEIVED` preserves active `AuthError`/`Error` banners instead of clearing them every `500ms`; `selectedVillagerLastTurnId` scopes memory fetches. | Prevents banner flicker and Firestore read storms. | Preserve Invariant (`WAF-04`) |

---

## 3. "As-Is" Security, Privacy & `[AI-Agent Only]` SAIF Gap Assessment

### 3.1 Input/Output Validation & Guardrails
- **Live:** Pydantic v2 bounds, SQLite `?` parameterization, CSP/security headers, 4-point Model Armor + Cloud DLP callbacks, `inspect_for_memory_poisoning`.
- **Gaps (`v1.3`):** Missing NFKC/zero-width normalization (`SAIF-MEV`), missing `<untrusted_content>` tag stripping, Cloud DLP templates not yet declared in Terraform.

### 3.2 Identity, Authorization & Execution Isolation
- **Live:** Pattern 1B Direct Cloud Run IAP (`--iap`), cached ES256 `PyJWKClient`, dedicated least-privilege SA, zero `allUsers`, non-root `USER 10001`.
- **Gaps (`v1.3`):** No formal `VillageAgentRuntime` OIDC transport boundary isolating Cloud Run from `agent_runtime`.

### 3.3 Network Perimeter, Secrets & Compliance
- **Live:** Zero hardcoded secrets, `.env` gitignored, `config_loader.py` nonprod/prod project isolation, SLSA L3 Cloud Build.
- **Gaps (`v1.3`):** Optional VPC-SC / CMEK variables, Cloud Monitoring SLO alerts, and Terraform Firestore TTL resources pending.

### 3.4 Governance (Rules 1–13), WAF 6-Pillar & `[AI-Agent Only]` SAIF Gap Matrix
| Governance Area | Current State ("As-Is") | Status | Target Remediation |
| :--- | :--- | :--- | :--- |
| **WAF 6 Pillars (`WAF-01`–`WAF-06`)** | Strong `WAF-02`–`WAF-05`; missing OTel JSON logs, Cloud Monitoring SLO alerts (`WAF-01`), and Terraform Firestore TTL (`WAF-06`). | `Partial` | `SPEC-20261221-WORLD-SIM-UNIFIED.md` `v1.3` Steps 1, 3, 6 |
| **SAST, SLSA L3 & CI/CD (`SAIF-MST`)** | 10-stage `cloudbuild.yaml` (`VERIFIED`, CVE scan, Bandit/CodeMender, rollback, Spanner sync); `71` Python + `13` Frontend tests green. | `Compliant` | Maintain & expand with `v1.3` tests |
| **Zero-Trust IAM & Unified `.env` (`WAF-02`)** | Pattern 1B Direct IAP + ES256 `PyJWKClient`, zero `allUsers`, strict `NONPROD`/`PROD` isolation. | `Compliant` | Preserve + add optional VPC-SC/CMEK vars (`v1.3`) |
| **Rule 13 & Graceful Degradation (`GOV-R13`)** | Transparent `503 UPSTREAM_UNAVAILABLE_DEGRADED` + WS broadcast; zero fake dialogue fallbacks. | `Compliant` | Preserve across all new runtime paths |
| **Dual-Runtime ADK 2.0, SAIF 2.0 & Split Evals (`SAIF-PIJ`, `SAIF-RAC`, `SAIF-DMS`)** | Inline `google.genai`, unenforced `OTHERS` & `max_llm_calls`, mixed 6-row eval dataset. | `Partial` | `SPEC-20261221-WORLD-SIM-UNIFIED.md` `v1.3` Steps 2 & 5 |

---

## 4. "As-Is" Resiliency, Reliability & State Integrity
- **Timeouts & Caps:** `5.0s` Firestore I/O, `25.0s` batched reset, `8.0s` Vertex AI (`2` retries), `asyncio.Semaphore(3)`, `10 req/min` rate limiter, `4096` byte WS cap, `MAX_DIALOGUE_TURNS = 6`; `max_llm_calls = 6` enforcement pending `v1.3`.
- **State Integrity:** `IdempotencyStore` (300s TTL, 5,000 cap), `_world_epoch` reset fence, startup cleanup, `SIGTERM` flush.
- **HA & Fallbacks:** Regional Firestore + multi-zone Cloud Run (`asia-southeast1`), 3-state `CircuitBreaker`, `CognitiveConfigError` fast-fail, `gemini-4-argon` regional fallback.

---

## 5. "As-Is" Observability, Characterization Safety Net & `[AI-Agent Only]` AgentOps
- **Probes & Logging:** `/health` + `/healthz` wired; plain-text Python logging (OTel + DLP-safe JSON logging queued in `v1.3`).
- **Complete Automated Verification Safety Net (`84` Tests + `6/6` Evals Passing):**
  - **Python Unit Tests (`tests/unit/`):** `test_baseline_characterization.py`, `test_step0_iap_and_gemini_budget.py`, `test_step1_models_map_repo.py`, `test_step2_cognitive_and_guardrails.py`, `test_step3_engine_api_ws.py`, `test_step6_config_and_iac.py`, `test_dynamic_routines.py`.
  - **Python Hypothesis PBT (`tests/property/`):** `test_baseline_pbt.py`, `test_step0_fixes_pbt.py`, `test_step1_pbt.py`, `test_step2_pbt.py`, `test_step3_pbt.py`, `test_step6_pbt.py`, `test_dynamic_routines_pbt.py`.
  - **Frontend Vitest + `fast-check` PBT (`frontend/src/`):** `state/worldReducer.test.ts`, `game/sceneLayout.test.ts`.
  - **Agent Evals (`evals/`):** `evals/run_eval.py` against `evals/datasets/village_eval.jsonl` (`6/6` pass; split `single_turn`/`multi_turn` queued in `v1.3`).

---

## 6. "As-Is" Performance, Caching & Cost / FinOps Baseline
- **Caching:** Write-through RAM `_memory_cache` (`40`/villager), `_recent_dialogue` (`40`), 1h `_IAP_JWK_TRANSPORT` JWK cache, `lru_cache` village map, scoped frontend memory polling.
- **FinOps & Sustainability:** Mandatory cost labels (`env`, `service`, `owner`, `cost_center`), `nonprod` scale-to-zero, selective midnight re-planning, `90d` `expireAt` stamped on Firestore records (database TTL IaC activation queued in `v1.3`).

---

## 7. Ambiguity Triage Log (`ask_question`) & Modernization ADRs
- **`AMB-01` (Consolidated Single Spec & Full Re-Baseline — 2026-12-21):** User requested merging all specs into one canonical spec (`SPEC-20261221-WORLD-SIM-UNIFIED.md`), re-baselining the app with all game features documented, restoring all 71 Python + 13 Frontend tests, preparing PR into `main`, cutting a fresh branch, and preparing non-prod deployment.
- **`AMB-02` (Zero-Trust Pattern 1B Preservation):** Retain Direct Cloud Run IAP (`--iap`) with cached ES256 `PyJWKClient` and compensating rate/CSP controls.
- **`AMB-03` (Stale Toolkit Cloud Run URLs):** Updated `_MIDDLEWARE_URL`, `_HITL_GATE_URL` (`cloudbuild.yaml`), and `NONPROD_MIDDLEWARE_SYNC_URL` (`.env.example`) from stale `ck6hhzxnia-as.a.run.app` to active `s67m77fo7a-as.a.run.app`.

---

## 8. "As-Is" Failure Mode & Effects Analysis (FMEA) & Migration Risks
| ID | Boundary | Failure Mode | Impact | Detection Signal | Mitigation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **FMEA-01** | `VillageCognitiveClient` $\rightarrow$ `VillageAgentRuntime` (`v1.3`) | Refactoring cognitive calls alters `PlayerChatResponse` or degraded semantics | Chat regression or unhandled `500` | `71` Python Unit/PBT + `13` Frontend tests | Keep full characterization + feature test suite green before/after refactor. |
| **FMEA-02** | Telemetry / Structured Logging (`v1.3`) | Raw user messages or headers logged | PII leakage (`SAIF-EDH`) | Hypothesis PBT log-sanitization invariants | Tokenize all log payloads; never log raw prompts or JWTs. |
| **FMEA-03** | Terraform Monitoring / DLP / TTL (`v1.3`) | Provider schema mismatch breaks plan/apply | IaC failure in Cloud Build | `terraform validate` + IaC unit tests | Toggleable feature flags with safe defaults (`enable_monitoring_alerts`, `enable_dlp_templates`, `enable_firestore_ttl`). |
