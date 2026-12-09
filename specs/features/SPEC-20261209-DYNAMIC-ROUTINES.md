---
spec_id: SPEC-20261209-DYNAMIC-ROUTINES
repo: pantana-na/world-sim
spec_kind: FEATURE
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
calls_apis:
  - service_id: svc-world-sim-agents
    api_id: world-sim-rest-v1
    call_mode: SYNC_HTTP
    criticality: HIGH
depends_on:
  - source_service_id: svc-world-sim-gateway
    target_service_id: svc-world-sim-agents
    dependency_type: SYNC_RPC
adrs: [ADR-338002]
requirements: [WAF-01, WAF-02, WAF-03, WAF-04, WAF-05, WAF-06, SAIF-PIJ, SAIF-EDH, SAIF-RAC, SAIF-DMS, SAIF-MST, GOV-R13]
---

# Enterprise Solution Design & Specification: SPEC-20261209-DYNAMIC-ROUTINES — Dynamic Villager Moods, Conversation-Driven Schedule Adaptation & Next-Day Re-Planning

## Document Control

| Field | Value |
| :--- | :--- |
| **Spec ID** | `SPEC-20261209-DYNAMIC-ROUTINES` |
| **Workload Type** | `Hybrid` |
| **Status** | `Implemented` |
| **Phase 2A Gate Approval** | `GATE2A-WORLD-SIM-20261209-ROUTINES` (`APPROVED` by `admin@pantana.altostrat.com`, `payload_sha256: 472055ad61d66c39e21d616f76d6432cc174e54a839c99c9b44e93c6f1e80b6f`) |
| **Author** | `admin@pantana.altostrat.com` |
| **Date** | `2026-12-09` |
| **Version** | `1.0` |
| **Discovery Reference** | `N/A (Stakeholder interactive design Q&A on feat/dynamic-routines)` |
| **Baseline Reference** | `specs/features/SPEC-20261207-VILLAGE-SIM.md` & `specs/features/SPEC-20261209-GAMEPLAY-UX-FIXES.md` |
| **Policy Source** | Live Cloud Spanner `SdlcGraph` via Unified MCP `query_governing_policies` (`WAF-01`–`WAF-06`, `SAIF-PIJ`, `SAIF-EDH`, `SAIF-RAC`, `SAIF-DMS`, `SAIF-MST`, `GOV-R13`) |
| **Blast Radius Source** | Live Cloud Spanner `SdlcGraph` via Unified MCP `analyze_blast_radius` (`world-sim-rest-v1`: `impacted_count=2` [`svc-world-sim-gateway`, `svc-world-sim-agents`]; `world-sim-ws-v1`: `impacted_count=0`) |

---

## 1. Executive Summary & Problem Framing

### 1.1 Business Context & Problem Statement
- **Context & Motivation:** In Willowbrook v1.0, villager episodic memories persist cleanly in Firestore/SQLite until reset and enrich future dialogue, yet villager daily schedules (`villager.schedule`) and moods (`villager.mood`) remain statically locked to baseline definitions in `backend/world_sim/roster.py`. Players cannot influence where a villager goes today or tomorrow, and NPC-to-NPC conversations never cause villagers to spontaneously meet up, run errands, or alter their next-day routines.
- **Goals:**
  1. **Immediate Reaction & Same-Day Schedule Adaptation (Player & NPC-to-NPC):** Allow Gemini 4 Hydrogen to shift a villager's `mood` and propose bounded same-day schedule adaptations — either an **immediate detour** right now (e.g., walking to Lantern Inn for 60 minutes) or a **future block edit later today** (e.g., *"Meet at Town Square at 17:00"*) — triggered by **both** Player-to-NPC chats and NPC-to-NPC conversations.
  2. **Next-Day Re-Planning (`PLAN_DAILY_ROUTINE`):** On day rollover (`Day N -> Day N+1`), automatically re-plan the 24-hour schedule for villagers who had conversations/memories on Day `N`, grounded in **recency + importance weighted memories**, while keeping unchanged villagers on baseline to conserve tokens (`WAF-04` / `SAIF-DMS`).
  3. **Deterministic Safety & UI Visibility:** Validate every LLM-proposed schedule change through strict Pydantic v2 contracts and a mathematically gap-free/overlap-free interval splicer (`[0, 1440)`), protect all inputs/outputs with 4-point SAIF Model Armor + DLP + memory-poisoning sanitization, and surface adapted blocks transparently in the React UI with an **`Adapted`** badge and reason tooltip.
  4. **Play-Session Log Fix (`BUG-RESET-500` — Firestore Reset Timeout):** Live Cloud Run logs (`world-sim-gateway-nonprod-00012-9n5`, `16:25:34Z` & `16:30:20Z`) revealed `POST /api/v1/world/reset` returning `500 TimeoutError` after `5.0s` because `FirestoreWorldRepository.clear_world()` deletes every dialogue and memory document serially one-by-one (`N` round-trips) under a `5.0s` `_repo_call` cap. Replace serial deletes with **chunked Firestore `WriteBatch` deletes (400 docs/batch + empty `select([])` projection)** and a `25.0s` reset timeout (`WAF-03`, `WAF-05`), plus debounce mid-conversation memory refetches.
  5. **Cloud Run Cold-Start & Memory Lifecycle Hardening (`WAF-03`, `WAF-04`, `WAF-06`):**
     - **Startup cleanup:** Clear stale `active_conversation_id` / `speech_bubble` (and interrupted `SOCIALIZING` state) after `load_snapshot()`.
     - **Cold-start-proof active-day tracking:** Persist `lastActiveDay` on `VillagerState` (with persisted-memory fallback) so midnight re-planning survives Cloud Run scale-to-zero restarts.
     - **Graceful `SIGTERM` flush:** Persist latest `WorldSnapshot` inside FastAPI `lifespan` `finally:` on container shutdown.
     - **Long-term memory consolidation:** Maintain bounded `coreMemories` (`<= 10`) on `VillagerState`, consolidated from midnight `REFLECTION`s and injected into future prompts so foundational memories survive raw memory pruning.
     - **Firestore 90-day TTL & per-villager retention cap:** Stamp `expireAt` (`now + 90d`, `WAF-06`) on dialogue & memory docs and enforce bounded `max_memories_per_villager` retention (`default=200`).
     - **Write-through memory cache:** Cache per-villager episodic memories in `VillageSimulation` (populate on miss, update on `append_memory_cached`, clear on `reset`) to minimize Firestore read costs (`WAF-04`).

### 1.2 Scope Definition & Operational / Autonomous Agent Boundaries
- **In-Scope Automated Capabilities (Universal):**
  - Pure deterministic interval-splicing & daily schedule normalization (`backend/world_sim/schedule_planner.py`) guaranteeing contiguous, non-overlapping `[0, 1440)` schedules across valid `ZoneId`s.
  - Recency + importance weighted memory scoring (`select_weighted_memories`) without requiring any new Firestore composite indexes.
  - Structured Gemini 4 reaction extraction on Player chat (`generate_player_reply`) and single-call dual-participant outcome extraction at the end of NPC-to-NPC conversations (`evaluate_npc_conversation_outcome`).
  - Asynchronous non-blocking midnight re-planning (`run_next_day_replanning`) for active villagers on day rollover.
  - Backwards-compatible `ScheduleBlock` fields (`isAdapted`, `reason`) and React Inspector UI rendering (`Adapted` pill + tooltip + mood/plan update banner).
- **Human-Gated / Role-Approved Capabilities (Universal):**
  - Destructive world reset (`POST /api/v1/world/reset` with `confirm=true`) remains strictly human-confirmed outside the LLM context window (`SAIF-RAC`).
  - Inter-phase approvals (`GATE_2A_PRE_CODE`, `GATE_2_OPERATION`, `GATE_3_PROD_DEPLOY`) remain externally gated via `hitl_policy_gate`.
- **Explicit Non-Goals (Out-of-Scope):**
  - No multi-player user-controlled avatar walking on the map.
  - No LLM capability to modify map tiles, create new zones, alter other system configs, or delete memories (`SAIF-RAC`).
  - No synthetic/mockup LLM schedule plans when Gemini 4 is `DEGRADED` (`GOV-R13` — villagers transparently retain their valid deterministic baseline schedule).
- **Autonomous Agent vs. Externalized HITL Boundaries (`SAIF-RAC`):**
  - **Autonomous Bounded In-World Scope:** Updating a villager's in-world `mood` and splicing bounded `ScheduleBlock` entries strictly within the 8 validated `ZoneId`s and `[0, 1440)` minute range after passing 4-point Model Armor/DLP + memory-poisoning inspection.
  - **Deterministic Human-in-the-Loop (HITL) Gated Scope:** World reset (`POST /api/v1/world/reset`), code promotion (`PR -> main`), and infrastructure/production deployment.

### 1.3 Workload-Specific Acceptance Criteria & SLAs
- **Universal Operational SLAs (`WAF-03`, `WAF-05`):**
  - **Composite Availability SLO & Error Budget:** `99.9%` monthly availability (`43.2m` monthly error budget); deterministic simulation tick loop remains non-blocking (`<= 10ms` tick compute) even while async midnight re-planning or NPC reaction calls execute in the background.
  - **Schedule Invariant SLA:** `100%` of villagers at every tick hold a strictly contiguous, non-overlapping `0..1440` schedule with valid `ZoneId`s and `activity != WALKING` (verified by Hypothesis PBT across 100+ randomized mutations).
  - **Recovery Objectives:** `RTO <= 15m` | `RPO <= 5m` (Firestore persistence across restarts until explicit Reset).
- **Agentic Quality & Token-Budget SLAs (`SAIF-2.0`, `WAF-04`):**
  - **Player Chat Latency:** p95 `<= 3.8s` (single structured Gemini 4 call returning reply + mood + optional same-day schedule mutation — zero extra round-trip latency on player chat!).
  - **NPC Reaction Cost Cap:** Strictly **1** Gemini 4 call per NPC-to-NPC conversation covering *both* participants (bounded `max_output_tokens=1024`).
  - **Midnight Re-Planning Cap:** At most **1** call per villager who actually conversed on Day `N`, serialized through the existing `asyncio.Semaphore(3)` concurrency guard (`SAIF-DMS`).
  - **Agent Evaluation Gates (`evals/run_eval.py`):** Tool/Intent Precision `>= 95%`, Factual Groundedness `1.000`, SAIF Adversarial Block Rate `100%` (including indirect prompt injection attempting to force invalid zones or malicious schedule descriptions).

---

## 2. System Architecture, Topology & Code Contracts

### 2.1 Architecture Diagram
```mermaid
sequenceDiagram
    actor Player as Authenticated Player
    participant UI as React + Phaser 3 SPA
    participant API as FastAPI Gateway & WS Hub (svc-world-sim-gateway)
    participant Sim as VillageSimulation + SchedulePlanner (Deterministic)
    participant Guard as 4-Point Model Armor + Cloud DLP + Poison Filter
    participant Agent as ADK 2.0 VillageCognitiveClient (Gemini 4 Hydrogen)
    participant DB as Firestore (nonprod/prod) / SQLite (local)

    alt Player-to-NPC Chat (Immediate Reaction + Same-Day Adaptation)
        Player->>UI: "Meet Clara at Lantern Inn at 18:00!"
        UI->>API: POST /api/v1/villagers/{id}/chat
        API->>Sim: handle_player_chat()
        Sim->>DB: Fetch recent 30 memories -> select_weighted_memories(top 8)
        Sim->>Guard: 1. before_agent + before_model + 3. after_tool (Indirect PIJ)
        Guard->>Agent: Structured JSON prompt (ConversationReaction schema)
        Agent->>Guard: 4. after_model (DLP + URL strip) + inspect_for_memory_poisoning
        Guard-->>Sim: Validated {reply, mood, schedule_change?}
        Sim->>Sim: apply_same_day_schedule_mutation() -> gap-free [0..1440) + clear stale A* path
        Sim->>DB: Persist turns, MemoryEntry(importance=8), updated WorldSnapshot
        API-->>UI: 200 OK + WS broadcast (villager walks immediately if active block changed)
    else NPC-to-NPC Conversation End (Dual-Participant Reaction)
        Sim->>Agent: 1 single structured call: evaluate_npc_conversation_outcome(v1, v2, history)
        Agent->>Guard: 4. after_model + inspect_for_memory_poisoning on both mutations
        Guard-->>Sim: Validated {v1_mood, v1_change?, v2_mood, v2_change?}
        Sim->>Sim: Splice schedules for v1 & v2 + persist REFLECTION memory + WS snapshot
    else Midnight Day Rollover (Day N -> Day N+1 Next-Day Re-Planning)
        Sim->>Sim: Detect day increment; filter villagers with Day N memories
        Sim->>Agent: Parallel bounded plan_next_day_schedule() (PLAN_DAILY_ROUTINE)
        Agent->>Guard: after_tool (memories) + after_model + poison filter
        Guard-->>Sim: NextDaySchedulePlan -> normalize_daily_schedule(proposed, baseline)
        Sim->>DB: Persist new Day N+1 schedules + REFLECTION memory + WS snapshot
    end
```

### 2.2 Service Interaction Flow & Agent Topology
- **Deterministic Schedule Splicer & Weighted Memory Scoring (`backend/world_sim/schedule_planner.py`):**
  - `select_weighted_memories(memories, current_day, current_minute, limit=8)`: computes composite score `importance * 1.5 + 6.0 / (1.0 + age_minutes / 360.0)` so high-importance promises/reflections (`importance=7..9`) remain visible alongside recent turns without needing any new Firestore composite index.
  - `apply_same_day_schedule_mutation(schedule, mutation, current_minute)`: clamps past start times to `current_minute` (rejecting mutations ending `<= current_minute`), bounds duration to `[15, 240]` minutes, splits overlapping `ScheduleBlock`s cleanly around `[start, end)`, inserts the adapted block (`isAdapted=True`, `reason=mutation.reason`), and verifies `[0, 1440)` contiguity.
  - `normalize_daily_schedule(proposed, baseline)`: sorts & clips proposed blocks into `[0, 1440)`, resolves overlaps deterministically, fills any uncovered gaps from `baseline`, coerces `WALKING` to `IDLE`, and marks blocks differing from `baseline` as `isAdapted=True`.
- **ADK 2.0 Cognitive Plane (`agents/village_agent/agent.py`):**
  - Preserves Canonical MECE Intent routing (`PLAN_DAILY_ROUTINE`, `NPC_TO_NPC_DIALOGUE`, `PLAYER_TO_NPC_DIALOGUE`, `REFLECT_AND_SUMMARIZE`, `OTHERS`) with zero regex intent routing (`GOV-R13`).
  - **Single-Call Player Chat Reaction:** `generate_player_reply()` requests structured JSON (`ConversationReaction`) containing `reply`, optional `mood`, and optional `schedule_change`. Falls back cleanly to plain-text reply parsing when a non-JSON string is returned by test harnesses (zero weakened assertions).
  - **Single-Call Dual-NPC Reaction:** `evaluate_npc_conversation_outcome()` evaluates the finished NPC-to-NPC transcript in one structured JSON call (`NpcConversationOutcome`), returning optional mood shifts and same-day schedule adaptations for both `v1` and `v2`.
  - **Next-Day Re-Planner (`PLAN_DAILY_ROUTINE`):** `plan_next_day_schedule()` receives the villager's persona, baseline schedule, and weighted memories from Day `N`, returning a structured `NextDaySchedulePlan` (`blocks` + `reflection`).
- **Simulation Engine (`backend/world_sim/engine.py`):**
  - Immediately resets `villager.path = []` whenever an active schedule block's `zone_id` changes so A* immediately routes the villager to their new destination on the very next tick!
  - Tracks `villager_day_activity: dict[str, int]` (last `game_day` on which each villager had a conversation/memory) and `self._last_planned_day` so day rollover triggers `run_next_day_replanning()` at most once per day and only for villagers who actually conversed on Day `N`.
  - Preserves epoch cancellation (`self._world_epoch`) so clicking `Reset` immediately cancels any in-flight reaction or re-planning background tasks without polluting the reset world.
- **Frontend UI (`frontend/src/App.tsx`, `frontend/src/styles.css`, `frontend/src/types/world.ts`):**
  - Adds optional `isAdapted?: boolean` and `reason?: string | null` to `ScheduleBlock` in TypeScript.
  - Highlights adapted blocks in `DAILY SCHEDULE` with a subtle amber/cyan **`Adapted`** badge and hover `title={block.reason}`.
  - Shows non-intrusive inline confirmation in the inspector when a player chat adapts a villager's mood or schedule (e.g., `Plan adapted: Lantern Inn (18:00–19:30)`).

### 2.3 Compute Runtime, WAF 6-Pillar Alignment & Model Selection
| Dimension | Web Frontend, Backend APIs & Schedule Engine *(Universal)* | Conversational AI & Planning Plane *(Hybrid AI Plane)* |
| :--- | :--- | :--- |
| **Target Runtime** | **Google Cloud Run (`cloud_run`)** (`svc-world-sim-gateway`, `asia-southeast1`) + Firestore Native | **ADK 2.0 Cognitive Module (`svc-world-sim-agents`)** invoking Vertex AI (`global` primary / `asia-southeast1` regional fallback) |
| **Compute & Sizing** | Non-root container (`appuser`), 1 vCPU / 1GiB, `min-instances=0` (`nonprod`), `min-instances=1` (`prod`), Startup CPU Boost | Bounded `asyncio.Semaphore(3)`, `timeout_sec=8.0`, `max_output_tokens=1024` (clamped `[256, 2048]`) |
| **Model Selection** | `N/A (Deterministic Simulation & Interval Splicer)` | Pinned **All Gemini 4**: `gemini-4-hydrogen` (`MODEL_LOCATION=global`) with regional fallback `gemini-4-argon` (`asia-southeast1`) |
| **Deployment & Governance** | Cloud Build 10-stage `cloudbuild.yaml` (`VERIFIED`, SLSA L3, Artifact Analysis, CodeMender SAST) + Terraform Infrastructure Manager | 4-point Model Armor + Cloud DLP + `evals/run_eval.py` safety/schedule-injection gate |

- **Google Cloud Well-Architected Framework (6 Pillars) Alignment:**
  1. **Operational Excellence (`WAF-01`):** Dual `/health` + `/healthz` probes, structured JSON telemetry logging schedule adaptations & midnight re-planning counts (zero raw PII), living spec sync (`specs/`), 10-stage Cloud Build CI/CD.
  2. **Security, Privacy & Compliance (`WAF-02`):** Pattern 1B Direct Cloud Run IAP + ES256 `PyJWT` verification (zero `allUsers`), strict Pydantic enum enforcement on all LLM-emitted zones/activities, 4-point Model Armor + DLP + memory-poisoning sanitization on every `description`, `reason`, and `reflection`.
  3. **Reliability (`WAF-03`):** Deterministic interval splicer + baseline fallback guarantees zero schedule corruption or crashes if Gemini 4 returns invalid JSON or is `DEGRADED`; epoch guards prevent stale async tasks from mutating post-reset state (`GOV-R13`).
  4. **Cost Optimization (`WAF-04`):** Zero extra LLM calls on player chat (combined structured output), single dual-participant call per NPC conversation (`-50%` reaction calls), selective midnight re-planning only for villagers with Day `N` memories, and zero new Firestore composite indexes.
  5. **Performance Optimization (`WAF-05`):** Non-blocking background tasks for NPC reactions and midnight re-planning keep deterministic simulation ticks `< 10ms`; single-region `asia-southeast1` co-location preserved.
  6. **Sustainability (`WAF-06`):** Selective midnight re-planning (skipping unchanged villagers) and combined structured outputs minimize unnecessary GPU/TPU inference energy; `asia-southeast1` `CFE %` + BigQuery Carbon Footprint export + 90-day log TTL preserved.

### 2.4 Data Models, API Contracts & UI State Schemas
- **Data Models & Type Contracts (Additive, Backwards-Compatible):**
  ```python
  class ScheduleBlock(BaseModel):
      start_minute: int = Field(alias="startMinute", ge=0, le=1439)
      end_minute: int = Field(alias="endMinute", ge=1, le=1440)
      zone_id: ZoneId = Field(alias="zoneId")
      activity: ActivityType
      description: str = Field(min_length=1, max_length=200)
      is_adapted: bool = Field(alias="isAdapted", default=False)
      reason: str | None = Field(default=None, max_length=160)

  class ScheduleMutation(BaseModel):
      start_minute: int = Field(alias="startMinute", ge=0, le=1439)
      end_minute: int = Field(alias="endMinute", ge=1, le=1440)
      zone_id: ZoneId = Field(alias="zoneId")
      activity: ActivityType
      description: str = Field(min_length=1, max_length=160)
      reason: str = Field(min_length=1, max_length=160)

  class ConversationReaction(BaseModel):
      reply: str = Field(min_length=1, max_length=400)
      mood: str | None = Field(default=None, max_length=32)
      schedule_change: ScheduleMutation | None = Field(alias="scheduleChange", default=None)

  class NpcConversationOutcome(BaseModel):
      v1_mood: str | None = Field(alias="v1Mood", default=None, max_length=32)
      v1_schedule_change: ScheduleMutation | None = Field(alias="v1ScheduleChange", default=None)
      v2_mood: str | None = Field(alias="v2Mood", default=None, max_length=32)
      v2_schedule_change: ScheduleMutation | None = Field(alias="v2ScheduleChange", default=None)
  ```
- **REST & WebSocket API Contracts (`world-sim-rest-v1`, `world-sim-ws-v1` — Additive Only):**
  - `POST /api/v1/villagers/{villager_id}/chat`: Returns `PlayerChatResponse` with optional additive fields `mood: str | None` and `scheduleAdapted: bool = False`, plus broadcasts updated `WorldSnapshot` over `/ws/world` containing the adapted `schedule` and `mood`.
  - `GET /api/v1/world/state` & `/ws/world`: Unchanged endpoint paths; `villagers[].schedule[]` entries include optional `isAdapted` and `reason`.
- **ADK `FunctionTool` Contracts (`SAIF-RAC`):**
  - `get_village_context` and `get_recent_memories` remain strictly read-only (`limit <= 10`, `caller_email` propagated). LLM outputs are strictly *advisory proposals* parsed, sanitized, and applied deterministically by `schedule_planner.py` — the LLM never mutates Firestore or world state directly.
- **UI/UX Behavioral State Machine:**
  - `Baseline Schedule` -> *(Player Chat or NPC Chat adapts plan)* -> `Same-Day Adapted Schedule (isAdapted=true + reason tooltip + immediate A* re-route if active)` -> *(Midnight Day Rollover)* -> `Next-Day Re-Planned Schedule (PLAN_DAILY_ROUTINE + REFLECTION memory)` -> *(Human-Confirmed Reset)* -> `Baseline Day 1 Schedule`.

---

## 3. Security, Privacy, Compliance & SAIF Alignment

### 3.1 Input/Output Guardrails & Injection Defenses
- **Universal Application Defenses:** Strict Pydantic enum + numeric bounds validation (`ZoneId`, `ActivityType`, `0..1439`, `1..1440`, duration `15..240m`), React auto-escaping of `reason` tooltips and `mood` badges, CSP `'self'`, CodeMender SAST, Artifact Analysis, and SLSA Level 3.
- **4-Point Inline Model Armor + Cloud DLP Callbacks (`SAIF-PIJ`, `SAIF-EDH`):**
  1. `before_agent_callback` & `before_model_callback`: Direct Prompt Injection screening + Cloud DLP PII tokenization before player chat reaches Gemini 4.
  2. `after_tool_callback`: Indirect Prompt Injection screening on all weighted episodic memories before entering player reaction, NPC reaction, or midnight re-planning prompts.
  3. `after_model_callback` + `inspect_for_memory_poisoning`: Every LLM-generated `reply`, `mood`, `description`, `reason`, and `reflection` passes outbound DLP/URL scrubbing and memory-poisoning sanitization before touching `VillagerState` or Firestore (`SAIF-PIJ`, `SAIF-EDH`).

### 3.2 Identity Delegation, Authorization & Execution Sandboxing
- **Zero-Trust IAM (`WAF-02`):** Pattern 1B Direct Cloud Run IAP + ES256 `PyJWT` verification (zero `allUsers`).
- **Agentic Identity & Anti-Confused-Deputy (`SAIF-RAC`):** End-user identity propagation (`User Auth`) carries `caller_email` end-to-end into `build_read_only_village_context` and `before_agent_callback`; read-only retrieval tools remain strictly isolated from state-mutating actions; destructive reset (`POST /api/v1/world/reset`) requires an externalized HITL confirmation modal outside the LLM context window with hard execution budgets (`max_output_tokens=1024`, `10 req/min`, `asyncio.Semaphore(3)`, max 1 midnight plan per active villager per day).

### 3.3 Network Security, Perimeter & Compliance
- **Perimeter & Encryption (`WAF-02`, `SAIF-MST`):** Unified `.env` + Secret Manager, CMEK/VPC-SC Tier-2 readiness, immutable Cloud Build `VERIFIED` provenance, and zero raw PII or prompt dumps in logs.

### 3.4 Governance Checklist (Rules 1–13) & SAIF 15-Risk Matrix
| Rule / Framework | Applicability | Requirement Verification |
| :--- | :--- | :--- |
| **Google Cloud WAF (`WAF-01`–`WAF-06`)** | **Universal** | Validated via `validate_waf_saif.py --workload-type hybrid --strict`; selective midnight re-planning + single-call dual-NPC outcomes directly optimize `WAF-04` and `WAF-06`. |
| **Rules 1–5 (SCM, Quality, CodeMender, SLSA L3, Cloud Build)** | **Universal** | Branch `feat/dynamic-routines` -> PR to `main`; `ruff`, `mypy`, `tsc`, `pytest` + Hypothesis PBT, `vitest` + `fast-check` PBT, CodeMender SAST, 10-stage Cloud Build. |
| **Rules 6–10 (`/healthz`, Smoke Test, `.env`, Terraform, Zero-Trust IAM)** | **Universal** | Zero IAM/Terraform regressions; Firestore persistence unchanged with zero new composite indexes; live non-prod smoke verification. |
| **Rule 13 (`GOV-R13` — 4-Step RCA & Zero Fake Fallbacks)** | **Universal** | On LLM outage or invalid JSON, gracefully retain valid deterministic baseline schedule (never fabricate fake AI plans); any test/eval failure triggers 4-Step RCA. |
| **Rules 11–12 (`google-adk`, SAIF 2.0 & Live Eval)** | **Hybrid AI Plane** | Expanded `evals/run_eval.py` covering schedule-injection safety, structured reaction parsing, and `100%` SAIF adversarial block rate. |

- **Google SAIF & SAIF 2.0 15-Risk Mitigation Summary:**
  - **Data (`DP`, `UTD`, `EDH`):** Zero customer-data training; `before_agent_callback` DLP tokenization; `inspect_for_memory_poisoning` applied to all `REFLECTION` memories and schedule `description`/`reason` fields.
  - **Infrastructure (`MST`, `MXF`, `MDT`, `DMS`):** Bounded `asyncio.Semaphore(3)`, `max_output_tokens=1024`, selective midnight re-planning (`<= 6` calls/day max), single dual-NPC reaction call (`SAIF-DMS`).
  - **Model (`MRE`, `IIC`, `PIJ`, `MEV`, `SDD`, `ISD`):** Strict JSON schema validation + `ZoneId`/`ActivityType` allowlist prevents prompt-hijacked navigation (`PIJ`, `IIC`); `after_tool_callback` blocks poisoned memories from corrupting midnight schedules.
  - **Application & Agent (`IMO`, `RAC`):** Deterministic interval splicer validates every schedule proposal before mutating in-memory/Firestore state (`RAC`); outbound URL/DLP scrub + React escaping (`IMO`).

---

## 4. Resiliency, Reliability & State Integrity

### 4.1 Execution Boundaries & Anti-Loop Safeguards
- **Universal Execution Boundaries:** Bounded mutation duration (`15..240` min per conversation adaptation), bounded schedule block count (`1..16` blocks per villager), `REPO_IO_TIMEOUT_SEC = 5.0`, and `self._last_planned_day` deduplication preventing duplicate midnight re-planning loops.
- **Anti-Loop & Denial-of-ML-Service Safeguards (`SAIF-DMS`):** `NPC_CONVERSATION_COOLDOWN_MINS = 120`, `MAX_CONCURRENT_CONVERSATIONS = 2`, `asyncio.Semaphore(3)`, max 1 reaction call per NPC conversation, and max 1 next-day planning call per active villager per game day.

### 4.2 Idempotency & Transactional Consistency
- **State Integrity:** `X-Idempotency-Key` deduplication preserved on `POST /api/v1/villagers/{id}/chat`, `control`, and `reset`. World epoch checks (`self._world_epoch != epoch`) abort stale background NPC reactions or midnight re-planning tasks before writing to `self.villagers` or Firestore.

### 4.3 High Availability, Graceful Degradation & Model Fallbacks
- **Graceful Degradation (`WAF-03`, `GOV-R13`):**
  - If Gemini 4 returns invalid JSON for a reaction or midnight plan, or if `cognitive_status == DEGRADED`, the villager safely keeps their existing valid deterministic schedule (or baseline schedule on new day) without crashing or corrupting `[0, 1440)` coverage.
  - Primary `gemini-4-hydrogen` (`global`) with regional fallback `gemini-4-argon` (`asia-southeast1`).

---

## 5. Observability, Operations & AgentOps

### 5.1 End-to-End Tracing, Health Probes & Span Hierarchy
- **Probes & Tracing (`WAF-01`):** Dual `/health` + `/healthz` probes preserved; structured logs emit `villager_id`, `game_day`, `zone_id`, `start_minute`, `end_minute`, and `source` (`player_chat` | `npc_chat` | `next_day_plan`) on every applied adaptation.
- **AgentOps Span Hierarchy:** Extends across `Player/NPC Trigger -> Weighted Memory Fetch -> after_tool PIJ -> Gemini 4 Structured Output -> after_model Scrub -> Deterministic Schedule Splicer -> Firestore Snapshot`.

### 5.2 Structured Logging & Correlation
- **DLP-Safe Structured Telemetry:** Zero raw player PII, tokens, or stack traces logged; all logged `reason` and `description` strings are already DLP-scrubbed.

### 5.3 CI/CD, Automated Testing & Continuous Evaluation
- **CI/CD & Verification Gates (`cloudbuild.yaml`):**
  1. `ruff check`, `mypy`, `tsc --noEmit`.
  2. Backend deterministic unit + Hypothesis PBT (`tests/unit`, `tests/property`).
  3. Frontend deterministic unit + `fast-check` PBT (`vitest run`) + Vite production build.
  4. Agent evaluation gate (`evals/run_eval.py` including schedule-injection adversarial cases).
  5. CodeMender SAST + Artifact Analysis + SLSA L3 + non-prod Cloud Run rollout & interactive browser QA.

---

## 6. Performance Optimization, FinOps & Sustainability

### 6.1 Latency Engineering & Caching Strategy
- **Universal Performance Optimization (`WAF-05`):**
  - Zero added round-trips on player chat (reply + mood + optional schedule change emitted in one Gemini 4 JSON response).
  - Weighted memory scoring runs in `< 1ms` in Python over `limit=30` single-field indexed Firestore docs (zero new composite indexes).
  - Background `asyncio.create_task` for NPC outcomes and midnight re-planning keeps `step_deterministic()` completely lock-free of network I/O.

### 6.2 Unit-Cost Modeling, Sustainability & Token Economics
- **FinOps & Sustainability (`WAF-04`, `WAF-06`):**
  - **Unit Economics KPI:** Player chat remains **1 Gemini 4 call/turn** (`$0` incremental calls); NPC conversation reaction adds **1 call per conversation** (not 2); midnight re-planning runs **0–6 calls/game-day** (only for villagers who actually conversed).
  - **FinOps Governance:** Mandatory labels (`env`, `service`, `owner`, `cost_center`) and `nonprod` `min-instances=0` unchanged.
  - **Sustainability (`GreenOps`):** Selective midnight re-planning avoids wasted inference for idle villagers; `asia-southeast1` `CFE %` + BigQuery Carbon Footprint export + 90-day log TTL preserved.
- **Token Economics:** Bounded `max_output_tokens=1024`, `THINKING_LEVEL_DIALOGUE=LOW`, and `NPC_CONVERSATION_COOLDOWN_MINS=120`.

---

## 7. Architectural Decision Records (ADRs)

| ADR ID | Competing WAF Pillars / Constraints | Architectural Tension | Selected Resolution & Justification |
| :--- | :--- | :--- | :--- |
| **ADR-338002** | **Security (`WAF-02`)** vs. **Cost (`WAF-04`)** | Pattern 1A Global ALB vs. Pattern 1B Direct Cloud Run IAP. | Retained `ACCEPTED` Pattern 1B Direct Cloud Run IAP + ES256 `PyJWT` verification. |
| **ADR-06** | **Agent Autonomy** vs. **Schedule Integrity & Security (`WAF-03`, `SAIF-RAC`)** | Letting the LLM directly overwrite `villager.schedule` risks gaps, overlaps, invalid zones, or prompt-injected descriptions. | Treat LLM output strictly as typed `ScheduleMutation` / `NextDaySchedulePlan` proposals validated by Pydantic + SAIF scrubbers and applied through a pure deterministic interval splicer (`schedule_planner.py`) guaranteeing `[0, 1440)` contiguity. |
| **ADR-07** | **Richness of NPC Behavior** vs. **Latency & Token Cost (`WAF-04`, `WAF-05`, `WAF-06`)** | Separate reaction calls for every chat turn and unconditional midnight re-planning for all 6 villagers multiplies token cost and chat latency. | Combine reply + mood + schedule adaptation into 1 structured call on player chat, use 1 dual-participant call at the end of NPC conversations, and trigger midnight re-planning selectively only for villagers with Day `N` memories. |

### ADR-06: Advisory LLM Schedule Proposals + Deterministic Interval Splicer
- **Context & Options Considered:**
  - *Option A:* Let the LLM output raw mutated schedule JSON directly into `VillagerState`. Vulnerable to overlapping intervals, missing minutes, invalid zone IDs, and silent pathfinding breaks.
  - *Option B (Selected):* Parse strict Pydantic `ScheduleMutation` / `NextDaySchedulePlan` proposals, scrub every string through `after_model_callback` + `inspect_for_memory_poisoning`, and splice/normalize via pure deterministic `schedule_planner.py`.
- **Decision & Consequences:** Guarantees 100% valid `[0, 1440)` schedules verified by Hypothesis PBT, clean fallback on degraded LLM output, and instant A* re-routing.

### ADR-07: Combined Structured Reaction Calls & Selective Midnight Re-Planning
- **Context & Options Considered:**
  - *Option A:* Issue a second LLM call after every player chat and 2 separate calls after every NPC conversation + 6 midnight calls every day. Doubles latency and triples token spend.
  - *Option B (Selected):* Single structured JSON call for player chat (`ConversationReaction`), single dual-participant call per NPC conversation (`NpcConversationOutcome`), and selective midnight re-planning only for active villagers.
- **Decision & Consequences:** Zero added latency on player chat, 50%+ token savings on NPC reactions and midnight planning, and clean compliance with `WAF-04`/`WAF-06`/`SAIF-DMS`.

---

## 8. Failure Mode & Effects Analysis (FMEA)

| ID | Component / Flow | Failure Mode | Blast Radius & User Impact | Detection Signal (SLO / Alert / Probe) | Automated Mitigation & WAF Graceful Degradation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **FMEA-01** | Structured Reaction Parser (`agent.py`) | Gemini 4 emits malformed JSON, invalid `zoneId`, or out-of-range minutes | Schedule mutation fails validation | Warning log (`Invalid structured reaction payload`) + unit/PBT tests | Gracefully keep reply text (if valid) and skip schedule mutation without crashing; villager retains valid current schedule. |
| **FMEA-02** | Indirect Prompt Injection (`SAIF-PIJ`) | Malicious player text or poisoned memory tries to inject URLs or hijack schedule `description`/`reason` | Unsafe UI text or unauthorized zone redirect | `before_agent_callback` / `after_tool_callback` / `inspect_for_memory_poisoning` block | Block direct PIJ with `403`; strip URLs and reject poisoned schedule descriptions; restrict `zoneId` strictly to 8 enum values. |
| **FMEA-03** | Midnight Re-Planning (`engine.py`) | Vertex AI `503` / `DEGRADED` during Day `N -> N+1` rollover | Midnight planner cannot reach Gemini 4 | `cognitiveStatus == DEGRADED` + warning log | Skip LLM re-plan cleanly and restore each villager's deterministic baseline 24-hour schedule for Day `N+1` (zero fake plans). |
| **FMEA-04** | World Reset Mid-Flight (`engine.py`, `repository.py`) | Player clicks `Reset` while async tasks run OR world holds `> 50` Firestore dialogue/memory docs | Stale writes overwrite Day 1 OR serial Firestore deletes exceed `5s` timeout (`500`) | `_world_epoch` mismatch check; Cloud Logging `500 /api/v1/world/reset` | Cancel active tasks, guard writes by `_world_epoch`, replace serial deletes with chunked Firestore `WriteBatch` (400 docs/batch + `select([])`) + `25s` timeout, and map transient timeouts cleanly to `503 UPSTREAM_UNAVAILABLE_DEGRADED`. |
| **FMEA-05** | Cloud Run Scale-to-Zero / `SIGTERM` (`app.py`, `engine.py`, `repository.py`) | Container shuts down mid-conversation or cold-starts before midnight rollover | Villager frozen in `SOCIALIZING`, lost last-30-tick state, missed midnight re-plan, or unbounded Firestore growth | Startup recovery logs, `lastActiveDay` check, 90-day `expireAt` TTL | Clear stale `activeConversationId`/`speechBubble` on startup, flush snapshot in `lifespan` `finally:`, hydrate `lastActiveDay` from snapshot/memories, consolidate long-term `coreMemories`, stamp 90-day `expireAt` + cap raw memories, and serve memories via write-through cache. |

---

## 9. Step-by-Step Implementation Plan & Test Design

> [!IMPORTANT]
> Every step defines both **Deterministic Unit Tests** and **Generative Property-Based Tests (PBT)** alongside production code changes. Any failing test or eval triggers the **Mandatory 4-Step RCA Protocol (`GOV-R13`)**.

### Step 1: Domain Models & Pure Deterministic Schedule Splicer / Weighted Memory Scorer
- **Implementation:**
  - Extend `ScheduleBlock` in `backend/world_sim/models.py` with additive `is_adapted: bool = False` (`isAdapted`) and `reason: str | None = None`; add `ScheduleMutation`, `ConversationReaction`, `NpcConversationOutcome`, and `NextDaySchedulePlan`; add optional `mood: str | None = None` and `schedule_adapted: bool = False` (`scheduleAdapted`) to `PlayerChatResponse`.
  - Create `backend/world_sim/schedule_planner.py` implementing `apply_same_day_schedule_mutation`, `normalize_daily_schedule`, and `select_weighted_memories`.
- **Unit Tests (`tests/unit/test_dynamic_routines.py`):**
  - Verify immediate detour splicing (middle of block, start of block, spanning multiple blocks), future same-day block rewrite, rejection of past-only mutations, midnight schedule normalization filling gaps from baseline, and recency + importance memory ranking keeping an older `importance=9` reflection above newer `importance=4` chatter.
- **Property-Based Tests (`tests/property/test_dynamic_routines_pbt.py` with `hypothesis`):**
  - Invariant: across any sequence of 1..15 randomized `ScheduleMutation`s on any villager's baseline schedule, the resulting schedule ALWAYS starts at `0`, ends at `1440`, has zero gaps, zero overlaps, `start_minute < end_minute`, valid `ZoneId`, and `activity != WALKING`.
  - Invariant: `normalize_daily_schedule(random_blocks, baseline)` ALWAYS produces a contiguous, non-overlapping `[0, 1440)` schedule.
  - Invariant: `select_weighted_memories` always returns `<= limit` unique entries in deterministic order.
- **Completion Criteria:** 100% pass rate on unit & Hypothesis PBT suites.

### Step 2: ADK 2.0 Cognitive Structured Reactions (`ConversationReaction`, `NpcConversationOutcome`) & Next-Day Re-Planner (`PLAN_DAILY_ROUTINE`)
- **Implementation:**
  - Update `agents/village_agent/agent.py`:
    - Add safe JSON parser + SAIF sanitization helpers (`_parse_conversation_reaction`, `_parse_npc_outcome`, `_parse_next_day_plan`) running `after_model_callback` + `inspect_for_memory_poisoning` on every text field (`reply`, `mood`, `description`, `reason`, `reflection`).
    - Update `generate_player_reply()` to request structured JSON reaction (with clean plain-text backwards compatibility) and return `(sanitized_input, reply, memory_summary, new_mood, schedule_change)`.
    - Add `evaluate_npc_conversation_outcome(v1, v2, history, game_day, game_minute)` (1 single structured call for both participants).
    - Add `plan_next_day_schedule(villager, memories, baseline_schedule, next_day)` implementing `CanonicalIntent.PLAN_DAILY_ROUTINE`.
- **Unit Tests (`tests/unit/test_dynamic_routines.py`):**
  - Verify structured JSON parsing for player chat (with mood shift + immediate detour + future same-day edit), plain-text fallback compatibility, dual-NPC outcome parsing, midnight `PLAN_DAILY_ROUTINE` parsing, and SAIF rejection of poisoned `reason`/`description` or invalid `zoneId`.
- **Property-Based Tests (`tests/property/test_dynamic_routines_pbt.py` with `hypothesis`):**
  - Fuzz arbitrary malformed JSON / invalid zones / URLs in LLM output: verify parser never raises unhandled exceptions, never leaks URLs into `mood`/`description`/`reason`, and always produces either `None` or a valid bounded `ScheduleMutation`.
- **Agent Evaluation (`evals/run_eval.py`):** Add adversarial eval cases verifying prompt injection attempting to force an unauthorized schedule change is blocked (`100%` SAIF block rate).
- **Completion Criteria:** 100% pass rate on unit, PBT, and eval suites.

### Step 3: Simulation Engine Integration (Immediate A* Re-Routing, NPC Outcomes & Selective Midnight Re-Planning)
- **Implementation:**
  - Update `backend/world_sim/engine.py`:
    - Use `select_weighted_memories` (fetching `limit=30`, scoring top `8`/`5`) in `handle_player_chat`, `run_npc_conversation`, and `run_next_day_replanning`.
    - Apply `new_mood` and `apply_same_day_schedule_mutation` in `handle_player_chat` and `run_npc_conversation`, clearing `villager.path = []` if the active block's zone changed so the villager starts walking immediately on the next tick, and saving `REFLECTION` memory (`importance=8`) when schedules adapt.
    - Detect day rollover (`self.day` incremented) in `step_deterministic()` / `step_async()`, spawning `run_next_day_replanning(new_day)` ONLY for villagers who had conversations on the previous day (resets non-active villagers cleanly to baseline for the new day, guarded by `_world_epoch` and `CognitiveStatus.ONLINE`).
  - Update `backend/world_sim/repository.py` (`FirestoreWorldRepository.clear_world` using chunked `WriteBatch` deletes of 400 docs/commit + empty `select([])` projection) and `backend/world_sim/engine.py` (`RESET_IO_TIMEOUT_SEC = 25.0`) + `backend/world_sim/app.py` (map `TimeoutError` on reset cleanly to `503 UPSTREAM_UNAVAILABLE_DEGRADED` + broadcast WS snapshots after NPC outcomes and midnight re-planning complete).
- **Unit Tests (`tests/unit/test_dynamic_routines.py`):**
  - Verify batched Firestore `clear_world` commits `ceil(N / 400)` batches cleanly without per-doc serial deletes, and `POST /api/v1/world/reset` maps storage `TimeoutError` to `503` instead of unhandled `500`.
  - Verify player chat requesting a detour to Lantern Inn immediately updates `villager.schedule` (`isAdapted=True`), changes `villager.mood`, clears `villager.path`, and causes `step_deterministic()` to start A* walking toward Lantern Inn on the very next tick!
  - Verify NPC-to-NPC conversation applies dual-participant mood + schedule changes.
  - Verify day rollover (`1439 -> 0`, Day 1 -> Day 2) triggers `plan_next_day_schedule` ONLY for villagers with Day 1 conversations, skips idle villagers, persists Day 2 adapted schedule + `REFLECTION` memory, and cancels cleanly on `reset_world_async()`.
- **Property-Based Tests (`tests/property/test_dynamic_routines_pbt.py`):**
  - Randomized multi-tick simulation + chat + day-rollover sequences preserve valid schedules and walkable villager positions across all ticks.
- **Completion Criteria:** 100% pass rate on backend unit, PBT, and API/WS integration tests.

### Step 4: Frontend Inspector UI (`Adapted` Schedule Badges, Reason Tooltips & Plan Update Feedback)
- **Implementation:**
  - Update `frontend/src/types/world.ts` (`ScheduleBlock.isAdapted`, `ScheduleBlock.reason`, `PlayerChatResponse` fields).
  - Update `frontend/src/App.tsx` and `frontend/src/styles.css` to render an **`Adapted`** badge + `title={block.reason}` tooltip on adapted schedule blocks in `DAILY SCHEDULE`, and show an accessible positive feedback notice (`Plan updated!`) when a chat adapts the villager's mood or schedule.
- **Unit & PBT Tests (`frontend/src/state/worldReducer.test.ts`):**
  - Verify `worldReducer` preserves `isAdapted` and `reason` across `SNAPSHOT_RECEIVED`, `TICK_RECEIVED`, and clears adapted blocks cleanly on `Reset` (`SNAPSHOT_RECEIVED` with baseline Day 1).
- **Completion Criteria:** 100% pass rate on `tsc --noEmit`, Vitest + `fast-check` PBT, and Vite production build.

### Step 5: Full Verification, CodeMender Audit, Browser QA & Non-Prod Cloud Build Rollout
- **Implementation:**
  - Run `ruff check`, `mypy`, `pytest`, `vitest`, `evals/run_eval.py`, `validate_waf_saif.py --strict`, `validate_sdlc_gate.py --phase execution --run-tests`, and CodeMender audit (`0` High/Critical).
  - Verify visually in headless Chrome DevTools (`1440×900`) that chatting with a villager adapts their schedule with an **`Adapted`** badge and makes them walk to the new zone on the Phaser map!
  - Sync `specs/plan/PROGRESS_REPORT_20261209.md`, open `GATE_2_OPERATION`, push `feat/dynamic-routines`, open PR, and run 10-stage Cloud Build rollout to non-prod.
- **Completion Criteria:** All unit, PBT, eval, SAST, browser QA, and Cloud Build stages green.

---

## 10. Plan Progress Tracking & Living Spec Synchronization
- **Progress Report:** Recorded in `specs/plan/PROGRESS_REPORT_20261209.md` alongside unit/PBT/eval pass rates and browser QA evidence.
- **Living Spec Sync:** Updated in the same commit as any schema or behavior change (**Zero Spec Drift**) and synced automatically to Cloud Spanner `SdlcGraph` via Cloud Build Stage 7 (`POST /v1/specs/sync`).
- **RCA Log (`GOV-R13`):** Any test/eval failure will be logged and resolved via the 4-Step RCA Protocol.
