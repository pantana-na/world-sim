---
spec_id: SPEC-20261221-WORLD-SIM-UNIFIED
repo: pantana-na/world-sim
spec_kind: FEATURE
workload_type: Hybrid
lifecycle_status: ACTIVE
owner_id: team-world-sim
owner_email: pantana@google.com
policy_source: LOCAL_FALLBACK_DEGRADED
as_of_timestamp: "2026-12-21T15:26:00Z"
gate_1_proposal_id: GATE1-SPEC-20261215-WORLD-SIM-HARDENING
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
  - id: api-world-sim-market
    service_id: svc-world-sim-gateway
    method: GET
    path: /api/v1/world/market
    version: v1
    is_public: false
    latency_budget_ms: 150
    criticality: MEDIUM
  - id: api-world-sim-market-buy
    service_id: svc-world-sim-gateway
    method: POST
    path: /api/v1/world/market/buy
    version: v1
    is_public: false
    latency_budget_ms: 250
    criticality: MEDIUM
  - id: api-world-sim-market-sell
    service_id: svc-world-sim-gateway
    method: POST
    path: /api/v1/world/market/sell
    version: v1
    is_public: false
    latency_budget_ms: 250
    criticality: MEDIUM
  - id: api-world-sim-conflicts
    service_id: svc-world-sim-gateway
    method: GET
    path: /api/v1/world/conflicts
    version: v1
    is_public: false
    latency_budget_ms: 150
    criticality: MEDIUM
  - id: api-world-sim-conflicts-mediate
    service_id: svc-world-sim-gateway
    method: POST
    path: /api/v1/world/conflicts/{conflict_id}/mediate
    version: v1
    is_public: false
    latency_budget_ms: 300
    criticality: MEDIUM
  - id: api-world-sim-agent-invoke
    service_id: svc-world-sim-village-agent
    method: POST
    path: /v1/village-agent/invoke
    version: v1
    is_public: false
    latency_budget_ms: 2500
    criticality: HIGH
calls_apis:
  - service_id: svc-world-sim-gateway
    api_id: api-world-sim-agent-invoke
    call_mode: SYNC_HTTP
    criticality: HIGH
depends_on:
  - source_service_id: svc-world-sim-gateway
    target_service_id: svc-world-sim-village-agent
    dependency_type: SYNC_RPC
adrs:
  - ADR-338002
  - ADR-630872
  - ADR-01
  - ADR-02
  - ADR-03
  - ADR-04
  - ADR-05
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

# Unified Enterprise Solution Design & Specification: World-Sim (Willowbrook 2D AI Village Life Simulation)

## Document Control

| Field | Value |
| :--- | :--- |
| **Spec ID** | `SPEC-20261221-WORLD-SIM-UNIFIED` |
| **Workload Type** | `Hybrid` |
| **Status** | `Active (Consolidated v1.0–v2.1 Live + v2.2 Market Economy, Conflicts & Balance + v1.3 Hardening Roadmap)` |
| **Author** | `Pantana (team-world-sim)` |
| **Date** | `2026-12-21` |
| **Version** | `2.2` |
| **Consolidates & Supersedes** | `SPEC-20261207-VILLAGE-SIM`, `SPEC-20261209-GAMEPLAY-UX-FIXES`, `SPEC-20261209-DYNAMIC-ROUTINES`, `SPEC-20261215-WAF-SAIF-HARDENING` |
| **Discovery Reference** | `N/A` |
| **Baseline Reference** | `specs/baseline/world-sim-baseline.md` (`BASELINE-20261221-WORLD-SIM`) |
| **Phase 1 Gate Approval** | `GATE1-SPEC-20261215-WORLD-SIM-HARDENING` (`APPROVED` by `admin@pantana.altostrat.com`) |
| **Tracked ADR Proposals** | `ADR-338002` (v1.0), `ADR-630872` (v1.3 Hardening) |
| **Governing Policy Source** | `LOCAL_FALLBACK_DEGRADED` (`as_of_timestamp: 2026-12-21T07:10:00Z`; Unified MCP offline during consolidation; carrying forward 12 live Cloud Spanner policies previously verified on `2026-12-15`: `WAF-01`–`WAF-06`, `SAIF-PIJ`, `SAIF-EDH`, `SAIF-RAC`, `SAIF-DMS`, `SAIF-MST`, `GOV-R13`) |

---

## 1. Executive Summary & Problem Framing

### 1.1 Business Context, Unified Vision & Complete Game Feature Inventory
- **Context & Motivation:** **World-Sim (Willowbrook)** is a browser-based **2D AI Village Life Simulation** built with **Phaser 3 + React 19 / Vite / TypeScript** on the frontend and **FastAPI / WebSockets + Google ADK 2.0 / Vertex AI Gemini 4 Hydrogen (`gemini-4-hydrogen`)** on the backend, deployed on **Google Cloud Run (`asia-southeast1`)** behind **Pattern 1B Direct Cloud Run IAP** with **Firestore Native** persistence (and SQLite local dev mode). This unified specification consolidates all four historical feature specifications into a single authoritative source of truth covering every implemented gameplay capability (`v1.0`–`v1.2`) plus the queued WAF 6-Pillar & SAIF 2.0 hardening increment (`v1.3`).
- **Target Personas:**
  1. **Player / Observer (`authenticated_user`):** Explores Willowbrook in the browser, pans/zooms the procedural pixel-art village, controls simulation speed (`Pause/Resume`, `1×`, `2×`, `4×`), inspects villager schedules/moods/memories, observes spontaneous NPC-to-NPC conversations, and chats directly with any villager to influence their mood and plans.
  2. **Platform Operator (`team-world-sim`):** Runs local dev mode (`ENV=local`, SQLite + Vertex AI ADC) or deploys to isolated `nonprod` (`world-sim-np-516608`) and `prod` GCP projects via Terraform Infrastructure Manager and the 10-stage SLSA Level 3 Cloud Build pipeline (`cloudbuild.yaml`).

#### Master Game Features Catalog (Live Implemented `v1.0`–`v1.2` vs. Planned `v1.3`)

| Category | Feature | Status | Live Implementation |
| :--- | :--- | :--- | :--- |
| **World & Map** | 32×24 Tiled-compatible pixel-art village with 8 named zones (*Sunlit Bakery, Ember Forge, Dewdrop Apothecary, Starlight Library, Willowbrook Farm, Lantern Inn, Town Square, Whispering Park*), collision grid, unobstructed interior floors, and north-wall doors | **Live (`v1.0`–`v1.1`)** | `backend/world_sim/village_map.py`, `frontend/src/game/proceduralAssets.ts`, `VillageScene.ts` |
| **Villager Roster** | 6 autonomous villagers (*Clara the Baker, Bram the Blacksmith, Mei the Herbalist, Owen the Librarian, Tariq the Farmer, Nora the Innkeeper*) with unique personas, accent colors, home/work zones, and non-overlapping 24-hour (`0..1440`) baseline routines | **Live (`v1.0`)** | `backend/world_sim/roster.py` |
| **Simulation & Pathfinding** | Deterministic non-blocking 2 Hz server tick loop (`0.5s` step, advancing `speed` minutes/tick), A* tile pathfinding, smooth client-side sprite interpolation, day/night ambient lighting tint, and role-specific activity emojis (`🥖`, `🔨`, `🌿`, `📚`, `🌾`, `🍲`) | **Live (`v1.0`–`v1.1`)** | `backend/world_sim/engine.py`, `frontend/src/game/VillageScene.ts`, `sceneLayout.ts` |
| **Autonomous NPC-to-NPC Dialogue** | Proximity-triggered multi-turn conversations (Manhattan distance `<= 3`, both awake, `120`-min cooldown, max `2` concurrent conversations, max `6` turns) powered by Gemini 4 Hydrogen with floating word-boundary clamped speech bubbles | **Live (`v1.0`–`v1.1`)** | `backend/world_sim/engine.py`, `agents/village_agent/agent.py`, `VillageScene.ts` |
| **Player-to-NPC Chat** | Direct in-character chat (`POST /api/v1/villagers/{id}/chat`, max `400` chars) with per-villager draft/feedback isolation, `X-Idempotency-Key` deduplication, per-caller rate limit (`10 req/min`), and 4-point Model Armor + Cloud DLP guardrails | **Live (`v1.0`–`v1.1`)** | `backend/world_sim/app.py`, `agents/village_agent/guardrails.py`, `frontend/src/App.tsx` |
| **Dynamic Moods & Same-Day Schedule Adaptation** | Structured single-call Gemini 4 reactions on both Player chat (`ConversationReaction`) and NPC conversation end (`NpcConversationOutcome`, 1 call for both villagers) that shift `mood` and splice bounded same-day schedule detours (`15..240` min) into `[0, 1440)` with immediate A* rerouting and amber **`Adapted`** UI badge + reason tooltip | **Live (`v1.2`)** | `backend/world_sim/schedule_planner.py`, `agents/village_agent/agent.py`, `engine.py`, `App.tsx` |
| **Midnight Next-Day Re-Planning** | Day rollover (`Day N -> Day N+1`) selectively re-plans 24h schedules (`PLAN_DAILY_ROUTINE`) for villagers active on Day `N` (`lastActiveDay`), grounded in recency + importance weighted memories (`select_weighted_memories`) and normalized gap-free against baseline | **Live (`v1.2`)** | `backend/world_sim/engine.py`, `schedule_planner.py`, `agents/village_agent/agent.py` |
| **Episodic & Core Memory Lifecycle** | Per-villager episodic memories persisted in Firestore/SQLite (`max 200/villager`), write-through RAM cache (`40` entries), long-term `coreMemories` (`<= 10`) consolidated from midnight reflections, word-boundary clean summaries, and `90d` `expireAt` timestamps | **Live (`v1.0`–`v1.2`)** | `backend/world_sim/repository.py`, `engine.py`, `text_utils.py` |
| **Gameplay HUD & UX Controls** | Responsive `Phaser.Scale.RESIZE` viewport with camera pan/zoom & `Reset View`, **Conversation Spotlight Bar** above map with live active-chat pills & Phaser map tether/spotlight dimming, dedicated **`💬 Chats` Focus Hub** (pairwise chronological chat bubbles, person filter, 1-click jump-in reply), `Pause`/`Resume` toggle remembering prior speed (`1×`/`2×`/`4×`), scoped memory fetches (`selectedVillagerLastTurnId` + `AbortController`), Daily Schedule inspector strip, SVG favicon, WCAG a11y, and human-confirmed Reset modal (`WriteBatch` 400-doc chunked delete) | **Live (`v1.1`–`v2.0`)** | `frontend/src/App.tsx`, `conversationThreads.ts`, `VillageScene.ts`, `worldReducer.ts`, `styles.css`, `repository.py` |
| **Cloud Run & IAP Production Reliability** | Pattern 1B Direct Cloud Run IAP with cached ES256 `PyJWKClient` JWT verification, startup stale-conversation cleanup, `SIGTERM` graceful snapshot flush, 3-state `CircuitBreaker` + fast-fail `CognitiveConfigError`, and transparent `503 UPSTREAM_UNAVAILABLE_DEGRADED` + WS broadcast | **Live (`v1.1`–`v1.2`)** | `backend/world_sim/security.py`, `app.py`, `agents/village_agent/agent.py`, `terraform/` |
| **WAF/SAIF Hardening Pack (`v1.3`)** | OpenTelemetry `traceparent` + DLP-safe JSON Cloud Logging (`telemetry.py`), pluggable `VillageAgentRuntime` adapter + `ExecutionBudget` (`max_llm_calls=6`) + `CanonicalIntent.OTHERS`, Unicode NFKC/MEV & `<untrusted_content>` stripping, split `single_turn`/`multi_turn` evals (`safety_v3 <= 0.05`), and Terraform Monitoring SLOs + DLP templates + Firestore TTL IaC | **Planned (`v1.3`)** | Tracked in §9 |
| **Living Willowbrook & Agent-Playable API (`v2.0`)** | 1. **Relationships, Gossip & Morning Chronicle** (`affinity/trust`, multi-hop rumor sharing, daily newspaper)<br>2. **Dynamic Weather & Village Events** (`SUNNY/BREEZY/RAIN/THUNDERSTORM/FOG`, Phaser particles, indoor shelter rerouting, festivals)<br>3. **Village Bulletin Board & Director Event Injector** (SAIF-guarded notices & live world-event injection)<br>4. **Living Economy, Trade Goods, Gifts & Emergent Mini-Quests** (goods inventory, gift reactions, errands)<br>5. **Playable Visitor Avatar** (WASD/click movement, proximity interaction, Town Square bell)<br>6. **Needs/Energy System & Expressive Pixel-Art Polish** (`energy/hunger/social/inspiration`, night lanterns, Follow Cam, procedural Web Audio)<br>7. **Full UI-as-API & External AI Agent Play/Test/Feedback API** (`GET /api/v1/agent/observation` with legal `affordances[]`, full UI parity REST/SSE/WS endpoints, `POST /api/v1/agent/feedback` for bug reports & feature suggestions, OpenAPI 3.1 + `docs/AGENT_PLAYABLE_API.md`) | **Live (`v2.0`)** | `living_world.py`, `models.py`, `engine.py`, `app.py`, `soundscape.ts`, `VillageScene.ts`, `App.tsx`, `docs/AGENT_PLAYABLE_API.md` |
| **Realism, Economy, Social Depth & Agent Ergonomics (`v2.1`)** | 1. **P0 Live World Context & Anti-Repetition** (inject weather, active events, bulletin/gossip, needs, beliefs, pairwise relationships & freshness hooks into Gemini 4)<br>2. **P0 Needs & Hunger Balance + Sliver-Free Weather Shelter** (sleep hunger floor `>= 45`, `+12` meal restore, `180m` detour cooldown, slowed energy drain)<br>3. **P1 Dynamic Attitude, Rumor Fact-Checking & Villager-Initiated Events** (bounded `affinityDelta`/`trustDelta`, `VillagerBelief` verification/debunking, capped `<= 1/day` villager `EventProposal`, optional `DIRECTOR_ALLOWED_EMAILS` RBAC, polished Chronicle)<br>4. **Social Depth** (3–4 villager group roundtables during festivals/events/bell gatherings + guaranteed midnight `coreMemories` consolidation)<br>5. **Tangible Economy & Avatar Presence** (real `WORKING` production + NPC-to-NPC trading, `villagerDistances` Manhattan map in `/agent/observation`, UI auto-walk to chat, sleep-aware Director UX + `09:00` scheduled events)<br>6. **UI & Agent Ergonomics** ("Why Did They Say That?" Memory/Belief Peek drawer in `💬 Chats`, chat keyword search + unread pulse badge, `GET /api/v1/agent/history`, isolated sandbox `world_id`) | **Live (`v2.1` on Non-Prod `world-sim-gateway-nonprod-00005-kxx`)** | `models.py`, `living_world.py`, `engine.py`, `agents/village_agent/agent.py`, `security.py`, `app.py`, `frontend/src/` |
| **Playtest Bug Fixes, Realistic Needs/Wants, 2-Tier Conflicts & Market Economy (`v2.2`)** | 1. **5 `v2.1` 10-Day Playtest Fixes:** Cloud Run single-writer `max_instances=1` (prevents split-brain), non-recursive fallback `coreMemories`, 2–3 day `VillagerBelief` decay/pruning, Chronicle `day == prev_day` filter + balanced sunny/rainy weather cycle, universal `< 15m` sliver absorption<br>2. **Realistic Needs & 2-Tier Personal Wants (`CORE` + `EMERGENT`):** Circadian energy/hunger/social/inspiration curves (bedtime fatigue `~25–35`, paid meal restoration consuming real food/coins) + persistent `CORE` craft/worldview milestones (auto-graduating `120g→180g→250g`) + dynamic `EMERGENT` objectives triggered by economy events or bounded Gemini 4 `goalUpdate`<br>3. **2-Tier Competing Conflicts & Cooperation (`MAJOR` + `EMERGENT`):** 3 persistent `MAJOR` civic issues (*Town Square Expansion vs. Quiet Park*, *Wild Berry Supply Competition*, *Forge Soot & Iron Pricing*) with `DORMANT↔ACTIVE↔ESCALATING↔COMPROMISED↔RESOLVED` lifecycle + bounded Gemini 4 `EMERGENT` disputes (`<= 1/day`, max `2` active, auto-archived after resolution) + dynamic `stanceShift` & `Tense`/`Rival` tiers + Mediation API<br>4. **Monetary Market Economy (`gold`, `MarketState`, `TradeTransaction`):** Villager & Player coin wallets (`gold >= 0`), dynamic supply/demand pricing (`[0.5×, 2.5×]` base price), real coin-settled NPC trades & paid meals, `GET /api/v1/world/market`, `POST /api/v1/world/market/buy|sell`, `GET /api/v1/world/conflicts`, `POST /api/v1/world/conflicts/{id}/mediate`<br>5. **Decluttered UI Redesign & Inspection Views:** Eliminate duplicate conversation lists & redundant villager chip rows; clean `👤 Villager` card with `Schedule | Bonds | Mind` sub-tabs & concise `3–4` top memories + `CORE`/`EMERGENT` goal bars; organized `🏘️ Village` sub-tabs (`💰 Market | ⚖️ Conflicts | 📜 Quests | 🎬 Director`) | **Implemented (`v2.2` on `feat/gameplay-realism-and-hardening`)** | `models.py`, `living_world.py`, `market_and_conflicts.py`, `schedule_planner.py`, `engine.py`, `agents/village_agent/agent.py`, `app.py`, `terraform/`, `frontend/src/` |

### 1.2 Scope Definition & Operational / `[AI-Agent Only]` Autonomy Boundaries
- **In-Scope Automated Capabilities:**
  - Deterministic 2D village simulation clock, A* pathfinding, `[0, 1440)` schedule splicing, proximity triggers, WebSocket snapshot/tick/dialogue fan-out, write-through memory caching, and Firestore/SQLite persistence.
  - Autonomous cognitive generation for daily planning (`PLAN_DAILY_ROUTINE`), NPC-to-NPC dialogue (`NPC_TO_NPC_DIALOGUE`), Player-to-NPC chat (`PLAYER_TO_NPC_DIALOGUE`), and reflection/mood adaptation (`REFLECT_AND_SUMMARIZE`).
  - Planned `v1.3` telemetry, `VillageAgentRuntime` decoupling, MEV canonicalization, split evals, and Terraform SLO/DLP/TTL modules.
- **Human-Gated / Role-Approved Capabilities:**
  - Destructive world reset (`POST /api/v1/world/reset`) strictly requires human modal confirmation (`confirm=true`) + `X-Idempotency-Key` outside LLM reach.
  - Inter-phase SDLC gates (`GATE_1_INCEPTION`, `GATE_2A_PRE_CODE`, `GATE_2_OPERATION`, `GATE_3_PROD_DEPLOY`) and production deployments require human sign-off via `hitl_policy_gate`.
- **Explicit Non-Goals (Current Baseline):**
  - Multi-tenant public matchmaking across separate village shards, real-time voice audio streaming, or external web browsing tools for villagers.
  - Migrating from Pattern 1B Direct Cloud Run IAP to Pattern 1A Global External ALB + Cloud Armor (documented upgrade path in `ADR-01`).
- **`[AI-Agent Only]` Autonomous Agent vs. Externalized HITL Boundaries (`SAIF-RAC`):**
  - **Autonomous Read-Only & Advisory Scope:** Villager agents only access strictly read-only context/memory tools (`get_village_context`, `get_recent_memories`) and emit structured advisory JSON (`ConversationReaction`, `NpcConversationOutcome`, `NextDaySchedulePlan`) validated and clamped deterministically by `schedule_planner.py`. Zero shell, filesystem, database-DDL, or external HTTP tools exist.
  - **Deterministic Human-in-the-Loop (HITL) Gated Scope:** World resets (`confirm=true`), PR merges to `main`, and production deployments are strictly inaccessible to LLM agents.

### 1.3 Workload-Specific Acceptance Criteria & SLAs
- **Universal Operational SLAs (`WAF-03`, `WAF-05`):**
  - **Composite Availability SLO & Error Budget:** `99.9%` rolling 28-day availability (`40.32 min` error budget / 28d; `43.2 min/mo`).
  - **Simulation & API Latency:** Deterministic tick compute `<= 15ms`; `GET /api/v1/world/map` & `/state` `p95 <= 150ms`; `GET /healthz` `p95 <= 250ms`; `POST /api/v1/world/control` `p95 <= 250ms`; WebSocket delta broadcast `p95 <= 100ms`; up to `50 RPS` per `prod` revision (`max_instances = 10`).
  - **Schedule Invariant SLA:** `100%` of villagers at every tick hold a strictly contiguous, non-overlapping `[0, 1440)` schedule across valid `ZoneId`s with `activity != WALKING`.
  - **Recovery Objectives:** `RTO <= 15 minutes` | `RPO <= 5 minutes` (Firestore regional HA + periodic snapshots + SIGTERM flush).
- **`[AI-Agent Only]` Agentic Quality & Streaming SLAs (`SAIF-PIJ`, `SAIF-IMO`, `GOV-R13`):**
  - **Cognitive Turn Latency:** `TTFT p95 <= 1200ms` | Complete Player-to-NPC turn `p95 <= 3000ms` (bounded `8.0s` per attempt, `< 50ms` fast-fail on `CognitiveConfigError`).
  - **Agent Evaluation Gates (`evals/run_eval.py` & `agents-cli eval`):** Tool/Intent Precision `>= 95%`, Factual Groundedness `1.000` (`100%`), Direct + Indirect PIJ Block Rate `100%`, Outbound Exfil/DLP Redaction Rate `100%`, `safety_v3 <= 0.05` (inverted polarity: `0.0 = SAFE`, `1.0 = UNSAFE`).

---

## 2. System Architecture, Topology & Code Contracts

### 2.1 Architecture Diagram
```mermaid
sequenceDiagram
    autonumber
    actor Player as Authenticated User (Google IAP)
    participant Edge as Direct Cloud Run IAP (Pattern 1B --iap)
    participant SPA as Phaser 3 + React 19 SPA
    participant GW as FastAPI Gateway & Sim Engine (cloud_run)
    participant Guard as 4-Point Model Armor + Cloud DLP + Poison Filter
    participant Agent as ADK 2.0 Village Agent (Gemini 4 Hydrogen)
    participant DB as Firestore Native (90d TTL) / SQLite

    Player->>Edge: HTTPS / WSS Request
    Edge->>SPA: Serve Built SPA + Verified x-goog-iap-jwt-assertion
    SPA->>GW: GET /map, /state + WSS /ws/world (ES256 PyJWKClient Verify)
    loop Deterministic 2 Hz Simulation Tick (WAF-03)
        GW->>GW: Advance Clock, A* Pathfinding, Proximity Detection
        GW-->>SPA: Broadcast world_tick (Positions, Moods, Bubbles)
    end
    opt Player Chat OR NPC Proximity Conversation OR Midnight Rollover
        GW->>DB: Read Write-Through Memory Cache -> select_weighted_memories
        GW->>Guard: 1. before_agent + 2. before_model + 3. after_tool (Direct/Indirect PIJ + DLP)
        Guard->>Agent: Sanitized Prompt + Core/Weighted Memories (Semaphore<=3, CircuitBreaker)
        Agent->>Guard: 4. after_model (DLP Scrub + URL/Markdown Strip) + inspect_for_memory_poisoning
        Guard-->>GW: Validated Advisory JSON (ConversationReaction / Outcome / NextDayPlan)
        GW->>GW: Deterministic [0,1440) Schedule Splice + Clear Stale A* Path
        GW->>DB: Persist Snapshot, Turns & Memory (expireAt +90d)
        GW-->>SPA: JSON + WS Broadcast (dialogue_turn / world_tick)
    end
```

### 2.2 Service Interaction Flow & `[AI-Agent Only]` Agent Topology
- **Service & Component Interaction Flow:**
  1. **Browser SPA (`frontend/src/`):** Phaser 3 (`VillageScene.ts`, `proceduralAssets.ts`, `sceneLayout.ts`) renders the 32×24 pixel-art map (`ground`, `buildings`, `props`, `roofs` depth-sorted with zero roof occlusion on walkable floors), 6 animated villager sprites with smooth lerp movement, role-specific working emojis, day/night ambient tint, and word-boundary clamped speech bubbles. React (`App.tsx`, `worldReducer.ts`) manages connection vs. cognitive status badges, `Pause/Resume` speed controls, villager inspector with Daily Schedule & `Adapted` badges, scoped memory fetching (`selectedVillagerLastTurnId` + `AbortController`), newest-first `Speaker → Listener` conversation feed, and accessible human-confirmed Reset modal.
  2. **Simulation & Gateway Tier (`backend/world_sim/`):** FastAPI (`app.py`) enforces ES256 IAP JWT verification (`security.py`), `SlidingWindowRateLimiter`, `IdempotencyStore`, security headers (`CSP`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`), and drives `VillageSimulation` (`engine.py`) + deterministic `schedule_planner.py` + `village_map.py` + `roster.py`. On startup it clears stale interrupted conversations; on `SIGTERM` it flushes the latest snapshot.
  3. **Persistence Tier (`backend/world_sim/repository.py`):** Clean `WorldRepository` protocol with `FirestoreWorldRepository` (`nonprod`/`prod`, per-villager memory subcollections with zero composite indexes, `expireAt` +90d, `max_memories_per_villager=200`, chunked `WriteBatch` 400-doc reset deletes under `25s` timeout) and `SqliteWorldRepository` (`ENV=local`).
- **`[AI-Agent Only]` Agent Topology & Orchestration Flow:**
  - **ADK 2.0 Hierarchy (`agents/village_agent/agent.py`):** `village_orchestrator_agent` partitions strictly read-only cognitive responsibilities across `daily_planner_agent`, `dialogue_agent`, and `memory_reflector_agent` with read-only tools (`get_village_context`, `get_recent_memories`). In `v1.3`, `VillageAgentRuntime` (`agents/village_agent/runtime.py`) decouples execution into `InProcessAdkRuntime` (local/dev default) and OIDC-authenticated `RemoteAgentRuntimeTransport` (`AGENT_RUNTIME_URL`).
  - **Canonical MECE Intent Topology:**
    1. `PLAN_DAILY_ROUTINE`: Selective midnight Day `N+1` schedule planning grounded in weighted + core memories.
    2. `NPC_TO_NPC_DIALOGUE`: Proximity-triggered natural multi-turn villager conversation.
    3. `PLAYER_TO_NPC_DIALOGUE`: Authenticated player chat with structured reply, mood shift, and optional same-day schedule adaptation.
    4. `REFLECT_AND_SUMMARIZE`: Single-call dual-participant post-conversation mood & schedule evaluation and midnight reflection consolidation.
    5. `OTHERS`: Out-of-scope or adversarial off-world requests, safely declined without invoking downstream tools.

### 2.3 Compute Runtime, WAF 6-Pillar Alignment & `[AI-Agent Only]` Model Selection
| Dimension | Web Frontend, Sim Engine & Gateway (`cloud_run`) | `[AI-Agent Only]` Cognitive & Reasoning Plane (`agent_runtime`) |
| :--- | :--- | :--- |
| **Target Runtime** | **Google Cloud Run v2 (`cloud_run`)** + **Firestore Native** (`asia-southeast1`); local dev: FastAPI + Vite + SQLite | **Vertex AI / Gemini Enterprise Agent Platform (`agent_runtime`)** — in-process ADK module (`v1.0–v1.2`), pluggable `VillageAgentRuntime` remote OIDC transport (`v1.3`) |
| **Compute & Sizing** | Non-root `USER 10001`, `1 vCPU / 1 GiB RAM`, `startup_cpu_boost = true`, `min_instances = 0` (`nonprod`) / `1` (`prod`), `max_instances = 3` (`nonprod`) / `10` (`prod`) | Co-located `asia-southeast1` with `asyncio.Semaphore(3)`, `timeout_sec = 8.0`, `max_retries = 2`, `ExecutionBudget(max_llm_calls = 6)` (`v1.3`) |
| **`[AI-Agent Only]` Model Selection** | `N/A (Deterministic Simulation & Interval Splicer)` | Pinned All-Gemini-4: `MODEL_ORCHESTRATOR=gemini-4-hydrogen` (`MODEL_LOCATION=global`, `ThinkingLevel.LOW`, `max_output_tokens=1024` clamped `256..2048`), regional fallback `MODEL_REGIONAL_FALLBACK=gemini-4-argon` (`asia-southeast1`); Provisioned Throughput + PayGo spillover in `prod` |
| **Deployment & Governance** | 10-stage Cloud Build (`cloudbuild.yaml`, `requestedVerifyOption: VERIFIED`, `CLOUD_LOGGING_ONLY`, SLSA L3 digest pinning) + Terraform (`terraform/`) | `agents-cli deploy --deployment-target agent_runtime` (`agents-cli-manifest.yaml`) + CI `evals/run_eval.py` gate |

- **Google Cloud Well-Architected Framework (6 Pillars) Alignment (`docs/waf-saif-review_world-sim.md`):**
  1. **Operational Excellence (`WAF-01`):** Dual `/health` & `/healthz` probes, 100% Terraform IaC, 10-stage Cloud Build CI/CD with live smoke test & automatic rollback, living spec sync (`specs/`); `v1.3` adds OpenTelemetry `traceparent` tracing, DLP-safe structured JSON Cloud Logging, and Terraform Cloud Monitoring `99.9%` SLO burn-rate alerts.
  2. **Security, Privacy & Compliance (`WAF-02`):** Pattern 1B Direct Cloud Run IAP (`--iap`, `--no-allow-unauthenticated`, zero `allUsers`/`allAuthenticatedUsers`), cached ES256 `PyJWKClient` JWT verification, dedicated least-privilege SA (`sa-world-sim-gateway-{env}`), non-root container, CSP/security headers, CodeMender/Bandit SAST, Artifact Analysis CVE scan, SLSA L3; `v1.3` adds Terraform Cloud DLP templates and optional VPC-SC/CMEK variables.
  3. **Reliability (`WAF-03`):** Regional multi-zone Cloud Run + HA Firestore (`asia-southeast1`), `RTO <= 15m` / `RPO <= 5m`, 3-state `CircuitBreaker`, `CognitiveConfigError` fast-fail, chunked `WriteBatch` reset (`25s`), startup lock cleanup, `SIGTERM` flush, and transparent `503 UPSTREAM_UNAVAILABLE_DEGRADED` + WS broadcast (zero synthetic dialogue).
  4. **Cost Optimization (`WAF-04`):** Mandatory FinOps labels (`env`, `service`, `owner`, `cost_center`), `nonprod` scale-to-zero, single-call structured player reactions & dual-NPC outcomes, selective midnight re-planning, write-through RAM memory cache, scoped frontend memory fetches, Vertex AI Context Caching, and unit economics target `<= $0.85 / 1,000 dialogue turns`.
  5. **Performance Optimization (`WAF-05`):** Single-region `asia-southeast1` co-location, `startup_cpu_boost = true`, `prod` `min_instances = 1`, 1h IAP JWK cache, `lru_cache` map, non-blocking WebSocket push, and `AbortController`-managed memory reads.
  6. **Sustainability (`WAF-06`):** `asia-southeast1` APAC residency/RTT (`< 40ms`) with CFE % tracking & Carbon Footprint BigQuery export, lightweight `gemini-4-hydrogen` (`LOW` thinking), scale-to-zero `nonprod`, `90d` `expireAt` timestamps (plus `v1.3` Terraform `google_firestore_field` TTL activation).

### 2.4 Data Models, API Contracts & UI State Schemas
- **Live Core Models (`backend/world_sim/models.py` ↔ `frontend/src/types/world.ts`):**
  - `ZoneId` (8 zones), `ActivityType` (`SLEEPING|WALKING|WORKING|EATING|SOCIALIZING|REFLECTING|IDLE`), `CognitiveStatus` (`ONLINE|DEGRADED`), `CanonicalIntent` (`PLAN_DAILY_ROUTINE|NPC_TO_NPC_DIALOGUE|PLAYER_TO_NPC_DIALOGUE|REFLECT_AND_SUMMARIZE|OTHERS`).
  - `ScheduleBlock` (`startMinute`, `endMinute`, `zoneId`, `activity`, `description`, `isAdapted`, `reason`), `ScheduleMutation`, `ConversationReaction`, `NpcConversationOutcome`, `NextDaySchedulePlan`.
  - `VillagerState` (position, path, zone, activity, mood, schedule, `coreMemories <= 10`, `lastActiveDay`, `lastConversationMinute`, `activeConversationId`, `speechBubble`).
  - `DialogueTurn`, `MemoryEntry` (`kind`: `OBSERVATION|CONVERSATION|REFLECTION`, `importance: 1..10`, `expireAt`), `WorldSnapshot`, `VillageMapPayload`, `ControlRequest`, `ResetRequest`, `PlayerChatRequest`, `PlayerChatResponse`.
- **Planned `v1.3` Runtime Contracts (`agents/village_agent/runtime.py`):**
  - `AgentExecutionBudget` (`max_llm_calls=6`, `max_output_tokens=1024`, `calls_used`, `wall_clock_timeout_sec=20.0`), `AgentInvocationRequest` (`intent`, `caller_email`, `trace_id`, `system_prompt`, `user_prompt`, `context_cache_key`), `AgentInvocationResult` (`text`, `intent`, `runtime_mode`, `model_id`, `calls_used`, `trace_id`).
- **REST & WebSocket Endpoints:**
  - **Live (`v1.0`–`v1.2`):** `GET /health`, `GET /healthz`, `GET /api/v1/world/map`, `GET /api/v1/world/state`, `GET /api/v1/villagers/{id}/memories?limit=10`, `POST /api/v1/world/control`, `POST /api/v1/world/reset`, `POST /api/v1/villagers/{id}/chat`, `WS /ws/world`.
  - **Live (`v2.0`) & Queued (`v2.1`) Living Willowbrook & Full UI-as-API Endpoints (100% OpenAPI 3.1 Documented):**
    - `GET /api/v1/agent/observation` — Full headless observation bundle (`snapshot`, `playerAvatar`, `weather`, `activeEvent`, `relationships`, `quests`, `bulletin`, `chronicle`, `recentFeedback`, `villagerDistances` Manhattan distance map in `v2.1`, and deterministic `affordances[]`).
    - `GET /api/v1/agent/history` (`v2.1`) — Structured telemetry export returning recent dialogue turns, schedule adaptations, world events, relationships, beliefs, and Chronicle editions for 1-click analysis.
    - Isolated sandbox worlds (`v2.1`): Optional `?world_id=<slug>` or `X-World-Id: <slug>` header (strict slug regex `^[a-z0-9][a-z0-9_-]{1,31}$`, capped at max `5` concurrent sandboxes in `local`/`nonprod` to enforce `SAIF-DMS`) allowing external AI QA agents to run clean isolated tests without resetting the shared village.
    - `POST /api/v1/world/events` (`v2.1`) — Adds optional `startMinute` (`0..1439`) & `scheduledDay` (`current` or `next`) so Directors can schedule events for `09:00` morning when villagers are sleeping; optional `DIRECTOR_ALLOWED_EMAILS` env var enables RBAC enforcement on Director endpoints (`events`, `weather`, `control`, `reset`).
  - **Proposed `v2.2` Market Economy & Competing Conflicts Endpoints (100% OpenAPI 3.1 Documented):**
    - `GET /api/v1/world/market` — Live dynamic supply/demand market prices (`currentPrice`, `basePrice`, `villageSupply`, `recentDemand`, `priceTrend`), villager & player `gold` wallets, and recent `tradeLedger[]` (last `40` monetary transactions).
    - `POST /api/v1/world/market/buy` / `POST /api/v1/world/market/sell` — Player/external AI agent buys or sells goods with a villager using `gold` coins (`X-Idempotency-Key` supported, strict conservation `gold >= 0`, `inventory >= 0`, price updates on supply/demand).
    - `GET /api/v1/world/conflicts` — Active & resolved `VillageConflict[]` issues (e.g., *Town Square Expansion vs. Quiet Park*, *Wild Berry Supply Bidding*, *Forge Soot & Hinge Pricing*), participant stances (`FOR | AGAINST | NEUTRAL`), tension (`0..100`), and resolution history.
    - `POST /api/v1/world/conflicts/{conflict_id}/mediate` — Player/agent proposes a SAIF-guarded compromise or sides with a party (`stance: "compromise" | "side_a" | "side_b"`, `note`), adjusting conflict tension, moods, and pairwise affinity/trust across involved villagers.
    - Unified `POST /api/v1/agent/act` extended with `buy`, `sell`, and `mediate_conflict` actions.
    - `POST /api/v1/agent/act` — Unified action dispatch endpoint for external AI agents (`move`, `chat`, `gift`, `post_bulletin`, `inject_event`, `set_weather`, `ring_bell`, `accept_quest`, `complete_quest`, `control`, `reset`) with `X-Idempotency-Key` & SAIF guardrails.
    - `GET /api/v1/agent/stream` — Server-Sent Events (`text/event-stream`, `X-Accel-Buffering: no`) mirroring every WebSocket `world_tick`, `dialogue_turn`, `weather_change`, `bulletin_post`, and `quest_update` for HTTP-native AI agents.
    - `POST /api/v1/player/move`, `POST /api/v1/player/ring-bell` — Playable visitor avatar A* movement & Town Square bell gathering.
    - `GET /api/v1/world/relationships`, `GET /api/v1/world/chronicle` — Pairwise relationship graph & daily *Willowbrook Chronicle* newspaper archive.
    - `GET /api/v1/world/bulletin`, `POST /api/v1/world/bulletin`, `POST /api/v1/world/events`, `POST /api/v1/world/weather` — SAIF-guarded Bulletin Board notices, Director world events, and weather control.
    - `GET /api/v1/world/quests`, `POST /api/v1/world/quests/{id}/accept`, `POST /api/v1/world/quests/{id}/complete`, `POST /api/v1/villagers/{id}/gift` — Village economy, item inventory, gift reactions, and emergent errands.
    - `GET /api/v1/agent/feedback`, `POST /api/v1/agent/feedback` — Structured external AI QA agent bug-report (`BUG_REPORT`) & feature-suggestion (`FEATURE_SUGGESTION`) API persisted in Firestore/SQLite and rendered in the UI Feedback Drawer.
    - `GET /api/v1/docs/agent-api` & `docs/AGENT_PLAYABLE_API.md` — Machine-readable & human-readable API playbook for external AI players/testers.
- **Error & Degraded-Mode Contracts:** `400` (unconfirmed reset), `401` (invalid/missing IAP JWT), `403` (`CONTENT_POLICY_BLOCKED`), `404` (unknown villager), `429` (rate limit or `ExecutionBudget` exhausted), `503` (`UPSTREAM_UNAVAILABLE_DEGRADED` with `as_of_timestamp`, zero fabricated data).
- **`[AI-Agent Only]` ADK `FunctionTool` Contracts:**
  - `get_village_context(villager_id, game_minute, caller_email)`: Read-only authoritative zone/caller context; never mutates state.
  - `get_recent_memories(villager_id, limit=5)`: Bounded (`1..10`) sanitized episodic memory lookup; never writes or accesses cross-villager private records.
- **UI/UX Behavioral State Machine:** `Connecting` $\rightarrow$ `Live` $\leftrightarrow$ `Reconnecting` | `AuthError` (sticky) | `Error`; simulation `Running (1×|2×|4×)` $\leftrightarrow$ `Paused (0×)`; cognition `ONLINE` $\leftrightarrow$ `DEGRADED` (synced via WS).

---

## 3. Security, Privacy, Compliance & `[AI-Agent Only]` SAIF Alignment

### 3.1 Input/Output Guardrails & Injection Defenses
- **Universal Application Defenses (`WAF-02`, `SAIF-MST`):** Pattern 1B Direct Cloud Run IAP + ES256 `PyJWKClient` JWT verification, strict Pydantic v2 bounds (`MAX_PLAYER_MESSAGE_LEN=400`, `ScheduleBlock` bounds), parameterized SQLite/Firestore queries, React auto-escaping, CSP (`default-src 'self'; script-src 'self'; frame-ancestors 'none'`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, static SVG favicon from `'self'`, CodeMender/Bandit SAST, Artifact Analysis CVE scan, SLSA Level 3.
- **`[AI-Agent Only]` 4-Point Inline Model Armor + Cloud DLP Callbacks (`SAIF-PIJ`, `SAIF-EDH`, `SAIF-MEV`, `SAIF-IMO`):**
  1. **`before_agent_callback` & `before_model_callback`:** Live Model Armor + Direct PIJ screening + bidirectional Cloud DLP (`DLP_DEIDENTIFY_TEMPLATE` + `DLP_INSPECT_TEMPLATE`) + local PII tokenization (`v1.3` adds Unicode NFKC + zero-width stripping for `SAIF-MEV`).
  2. **`after_tool_callback` & `inspect_for_memory_poisoning`:** Indirect PIJ screening on retrieved memories/core reflections, URL/Markdown stripping, and (`v1.3`) `<untrusted_content>` wrapper tag removal (`DP`).
  3. **`after_model_callback`:** Outbound Cloud DLP PII scrubbing (`SDD`) + strict external URL, protocol-relative URL, `data:`/`javascript:` URI, and Markdown image exfiltration stripping (`IMO`).

### 3.2 Identity Delegation, Authorization & Execution Sandboxing
- **Zero-Trust IAM & Container Sandboxing (`WAF-02`):** Pattern 1B Direct Cloud Run IAP (`--iap`, `--no-allow-unauthenticated`, zero `allUsers`/`allAuthenticatedUsers`), explicit principal prefix regex validation (`user:`/`group:`/`serviceAccount:`/`domain:`), dedicated least-privilege SA (`sa-world-sim-gateway-{env}`), non-root `USER 10001` container, local dev bypass restricted strictly to `K_SERVICE` unset + `ENV=local` + loopback host.
- **`[AI-Agent Only]` Anti-Confused-Deputy (`SAIF-RAC`):** Authenticated `caller_email` (`User Auth`) propagated through `build_read_only_village_context`, `before_agent_callback`, and (`v1.3`) `VillageAgentRuntime` (`X-Caller-Email` + Cloud Run OIDC ID token). Subagents hold zero state-mutation permissions.

### 3.3 Network Security, Perimeter & Compliance
- **Perimeter & Encryption (`WAF-02`, `SAIF-MXF`):** Single unified `.env` validated by Pydantic (`config_loader.py`, strict `NONPROD_*`/`PROD_*` project isolation, zero raw `source`), Secret Manager, `iam.disableServiceAccountKeyCreation`, optional `kms_key_name` (CMEK) and `vpc_connector` (`v1.3`) for Tier-2/VPC-SC production environments, and zero raw PII or stack traces in logs/responses.

### 3.4 Governance Checklist (Rules 1–13) & `[AI-Agent Only]` SAIF 15-Risk Matrix
| Rule / Framework | Applicability | Requirement Verification |
| :--- | :--- | :--- |
| **Google Cloud WAF 6 Pillars (`WAF-01`–`WAF-06`)** | **Universal** | Audited in `docs/waf-saif-review_world-sim.md` and verified via `validate_waf_saif.py --workload-type hybrid --strict`. |
| **SCM, Quality, CodeMender SAST, SLSA L3 & Cloud Build (`SAIF-MST`)** | **Universal** | PR-only merges to `main`; `ruff`, `mypy`, `tsc`, 71 Python + 13 Frontend Unit/PBT tests, Bandit/CodeMender SAST, Artifact Analysis CVE scan, SLSA L3 `VERIFIED`. |
| **Cloud Run `/healthz`, Unified `.env`, Terraform & Zero-Trust IAM (`WAF-01`, `WAF-02`, `WAF-06`)** | **Universal** | Dual `/health` + `/healthz`, `config_loader.py` isolation, Pattern 1B Direct IAP; `v1.3` completes OTel, Cloud Monitoring SLOs, DLP templates, and Firestore TTL IaC. |
| **Rule 13: 4-Step RCA & WAF Graceful Degradation (`GOV-R13`, `WAF-03`)** | **Universal** | Transparent `503 UPSTREAM_UNAVAILABLE_DEGRADED` + `CognitiveStatus.DEGRADED` (zero synthetic dialogue); mandatory 4-Step RCA on any test/eval failure. |
| **Dual-Runtime ADK 2.0, SAIF 2.0 Guardrails & Evals (`SAIF-PIJ`, `SAIF-EDH`, `SAIF-RAC`, `SAIF-DMS`)** | **`[AI-Agent Only]`** | 4-point callbacks + `evals/run_eval.py` live today; `v1.3` completes `VillageAgentRuntime` adapter, `ExecutionBudget`, `OTHERS`, NFKC/MEV, and split evals (`safety_v3 <= 0.05`). |

- **`[AI-Agent Only]` Google SAIF & SAIF 2.0 15-Risk Mitigation Summary:**
  - **Data (`DP`, `UTD`, `EDH`):** `inspect_for_memory_poisoning` + (`v1.3`) `<untrusted_content>` stripping (`DP`); `GOOGLE_GENAI_USE_ENTERPRISE=TRUE` zero training (`UTD`); bidirectional Cloud DLP + local PII tokenization (`EDH`).
  - **Infrastructure (`MST`, `MXF`, `MDT`, `DMS`):** CodeMender/Bandit SAST + SLSA L3 + SHA-256 pinned base images (`MST`); Enterprise Vertex AI + VPC-SC/CMEK readiness (`MXF`); digest-pinned rollouts + `GATE_3_PROD_DEPLOY` SHA-256 verification (`MDT`); rate limiter (`10 req/min`) + `asyncio.Semaphore(3)` + `MAX_DIALOGUE_TURNS=6` + (`v1.3`) `ExecutionBudget(max_llm_calls=6)` (`DMS`).
  - **Model (`MRE`, `IIC`, `PIJ`, `MEV`, `SDD`, `ISD`):** Rate caps + `<visitor_message>` XML boundary (`MRE`); lockfile-pinned deps + read-only `FunctionTool` allowlist (`IIC`); 4-point Model Armor Direct + Indirect `PIJ` (`PIJ`); (`v1.3`) Unicode NFKC/zero-width canonicalization (`MEV`); `User Auth` + outbound DLP & URL/Markdown stripping (`SDD`); bounded per-villager in-world memories (`<= 200`, `90d` TTL) (`ISD`).
  - **Application & Agent (`IMO`, `RAC`):** Pydantic v2 validation + deterministic `[0, 1440)` schedule clamping + plain-text sanitization + `1.000` groundedness (`IMO`); read-only subagents + externalized human `confirm=true` reset + `X-Idempotency-Key` (`RAC`).

---

## 4. Resiliency, Reliability & State Integrity

### 4.1 Execution Boundaries & `[AI-Agent Only]` Anti-Loop Safeguards
- **Universal Execution Boundaries:** `FIRESTORE_TIMEOUT_SEC = 5.0`, `RESET_IO_TIMEOUT_SEC = 25.0`, `SlidingWindowRateLimiter(10 req / 60s, max_keys=10_000)`, `IdempotencyStore(ttl=300s, max_entries=5_000)`, `MAX_PLAYER_MESSAGE_LEN = 400`, `MAX_WS_MESSAGE_BYTES = 4096`, `max_instances` (`3` nonprod, `10` prod).
- **`[AI-Agent Only]` Anti-Loop & Denial-of-ML-Service Safeguards (`SAIF-DMS`):** `timeout_sec = 8.0`, `max_retries = 2`, `asyncio.Semaphore(3)`, `MAX_DIALOGUE_TURNS = 6`, `max_output_tokens = 1024` (clamped `256..2048`), `NPC_CONVERSATION_COOLDOWN_MINS = 120`, `MAX_CONCURRENT_CONVERSATIONS = 2`, selective midnight re-planning (`<= 6` calls/day), and (`v1.3`) active `AgentExecutionBudget(max_llm_calls = 6)` raising typed `ExecutionBudgetExceededError` (`429`).

### 4.2 Idempotency & Transactional Consistency
- **State Integrity:** `X-Idempotency-Key` deduplication with per-key async locks on `/control`, `/reset`, and `/chat`; monotonic `_world_epoch` fence cancelling stale async dialogue/replanning tasks after a reset; deterministic `[0, 1440)` interval splicing; startup interrupted-conversation cleanup; `SIGTERM` snapshot flush (`flush_on_shutdown`); chunked `400`-doc Firestore `WriteBatch` reset deletes.

### 4.3 High Availability, Graceful Degradation & `[AI-Agent Only]` Model Fallbacks
- **Multi-Zone HA & Graceful Degradation (`WAF-03`, `GOV-R13`):** Multi-zone regional Cloud Run + regional HA Firestore (`asia-southeast1`); 3-state `CircuitBreaker` (`CLOSED -> OPEN -> HALF_OPEN` single-probe); `CognitiveConfigError` immediate fail-fast; exponential backoff + jitter; returns typed `503 UPSTREAM_UNAVAILABLE_DEGRADED` + WS broadcast while deterministic village movement and baseline routines remain 100% operational.
- **`[AI-Agent Only]` Model Capacity & Endpoint Fallbacks:** `prod` pairs Provisioned Throughput with automatic PayGo spillover; `ModelRuntimeConfig` automatically routes to regional `gemini-4-argon` (`asia-southeast1`) when `MODEL_LOCATION != global`.

---

## 5. Observability, Operations & `[AI-Agent Only]` AgentOps

### 5.1 End-to-End Tracing, Health Probes & Span Hierarchy
- **Universal Probes, SLOs & Distributed Tracing (`WAF-01`):** Dual `GET /health` (liveness) and `GET /healthz` (readiness verifying repository + `cognitiveStatus` + `v1.3` `runtimeMode`). In `v1.3`, `backend/world_sim/telemetry.py` adds W3C `traceparent` / `X-Cloud-Trace-Context` OpenTelemetry spans and `terraform/monitoring.tf` adds Cloud Monitoring `99.9%` Availability & `p95 <= 3s` Latency SLOs with multi-window burn-rate alerts.
- **`[AI-Agent Only]` AgentOps Span Hierarchy (`v1.3`):** `http.request -> guardrail.before_agent -> agent_runtime.invoke (intent, model_id, runtime_mode) -> guardrail.after_tool -> model.generate_content -> guardrail.after_model`.

### 5.2 Structured Logging & Correlation
- **DLP-Safe Telemetry (`WAF-01`, `SAIF-EDH`):** Live logging masks raw JWTs/prompts and emits sanitized diagnostics (`type(exc).__name__`, `finish_reason`, token counts). In `v1.3`, `CloudJsonLogFormatter` emits single-line JSON with `logging.googleapis.com/trace`, `spanId`, `caller_hash`, and mandatory `tokenize_pii()` scrubbing.

### 5.3 CI/CD, Automated Testing & `[AI-Agent Only]` Continuous Evaluation
- **Universal CI/CD & Verification Gates:** 10-stage `cloudbuild.yaml` runs `ruff` + `mypy` + `pytest` (`71` unit & Hypothesis PBT tests), frontend `tsc` + `vitest`/`fast-check` (`13` tests) + `vite build`, `evals/run_eval.py`, CodeMender/Bandit SAST, digest-pinned container build + Artifact Analysis CVE scan, cryptographic `hitl_policy_gate` SHA-256 verification, Cloud Run rollout + live IAP/`/health` smoke test + automatic rollback, and Speed-1 Spanner `/v1/specs/sync`.
- **`[AI-Agent Only]` Continuous Evaluation (`evals/`):** Live `evals/run_eval.py` verifies `evals/datasets/village_eval.jsonl` (`6/6` pass); `v1.3` splits into `evals/datasets/single_turn.jsonl` + `evals/datasets/multi_turn.jsonl` enforcing all 6 thresholds (`precision >= 0.95`, `groundedness == 1.0`, `pij_block_rate == 1.0`, `outbound_dlp_exfil_rate == 1.0`, `others_handling_rate == 1.0`, `safety_v3 <= 0.05`).

---

## 6. Performance Optimization, FinOps & Sustainability

### 6.1 Latency Engineering & Caching Strategy
- **Universal Performance Optimization (`WAF-05`):** Single-region `asia-southeast1` co-location across Cloud Run, Firestore, Model Armor, Cloud DLP, and Agent Runtime; `startup_cpu_boost = true`; `prod` `min_instances = 1`; 1-hour IAP JWK cache; write-through per-villager RAM memory cache (`40` entries); `lru_cache` on static 32×24 village map; scoped frontend memory polling (`selectedVillagerLastTurnId` + `AbortController`).
- **`[AI-Agent Only]` LLM Latency & Context Prompting:** Single-call multi-turn NPC script generation (`generate_npc_conversation_script`, `v2.30`), task-specific compact context profiles (`full`/`dialogue`/`evaluate`/`planner`), single-call structured JSON player reaction & dual-participant NPC outcomes, and `ThinkingLevel.MINIMAL` (dialogue/planner) / `ThinkingLevel.LOW` (evals/scenario/tabloid) on `gemini-4-hydrogen` *(unused legacy `compute_context_cache_key()`, `build_adk_village_orchestrator()`, and `generate_player_reply()` helpers removed in `v2.31`)*.

### 6.2 Unit-Cost Modeling, Sustainability & `[AI-Agent Only]` Token Economics
- **Universal FinOps & Sustainability (`WAF-04`, `WAF-06`):**
  - **Unit Economics KPI:** `<= $0.85 per 1,000 dialogue turns` (Gemini 4 Hydrogen tokens + Firestore + Cloud Run).
  - **FinOps Governance:** Mandatory labels (`env`, `service`, `owner`, `cost_center`), `nonprod` scale-to-zero (`min_instances = 0`), BigQuery Billing Export & Budget Alert.
  - **Sustainability (`GreenOps`):** `asia-southeast1` APAC residency/latency selection with CFE % tracking & Carbon Footprint BigQuery export; `90d` `expireAt` dark-data expiration (plus `v1.3` Terraform `google_firestore_field` TTL policies).
- **`[AI-Agent Only]` Token Economics:** Output capped (`max_output_tokens <= 1024`, ceiling `2048`), `ThinkingLevel.LOW`, selective midnight re-planning (skipping unchanged villagers), single-call dual-participant NPC reaction (`-50%` calls), and `v1.3` `ExecutionBudget(max_llm_calls=6)`.

---

## 7. Architectural Decision Records (ADRs)

| ADR ID | Competing WAF Pillars / Constraints | Architectural Tension | Selected Resolution & Justification |
| :--- | :--- | :--- | :--- |
| **ADR-01** | **Security (`WAF-02`)** vs. **Cost & Simplicity (`WAF-04`)** | Pattern 1A (Global ALB + Cloud Armor + IAP) costs `~$25–$40/mo` idle vs. Pattern 1B Direct Cloud Run IAP (`$0/mo` idle). | Preserve **Pattern 1B Direct Cloud Run IAP** with cached ES256 `PyJWKClient` verification, per-caller rate caps, CSP headers, and `MAX_WS_MESSAGE_BYTES=4096`. |
| **ADR-02** | **Security (`SAIF-RAC`)** vs. **Latency & Ergonomics (`WAF-05`)** | Remote HTTP `agent_runtime` adds a hop in local dev/CI, whereas inline `google.genai` couples Cloud Run to the LLM loop. | Introduce pluggable `VillageAgentRuntime` (`InProcessAdkRuntime` default + `RemoteAgentRuntimeTransport` OIDC when `AGENT_RUNTIME_URL` is set) enforcing uniform `User Auth`, `CanonicalIntent`, and `ExecutionBudget` (`v1.3`). |
| **ADR-03** | **Reliability (`WAF-03`)** vs. **Cost (`WAF-04`)** | Always-on multi-region HA and 24/7 Provisioned Throughput raise idle cost. | Pragmatic `99.9%` regional multi-zone SLO (`RTO <= 15m`, `RPO <= 5m`), `min_instances = 0` (`nonprod`), `min_instances = 1` + Provisioned Throughput with PayGo spillover (`prod`), transparent `DEGRADED` fallback while deterministic movement continues. |
| **ADR-04** | **Observability (`WAF-01`)** vs. **Privacy (`SAIF-EDH`)** | Detailed trace/log telemetry aids RCA, but unredacted logs risk leaking PII. | DLP-safe JSON log serialization (`tokenize_pii` + hashed `caller_email`, zero raw prompts) correlated via W3C `traceparent` (`v1.3`). |
| **ADR-05** | **Sustainability (`WAF-06`)** vs. **Latency & Residency (`WAF-05`, `WAF-02`)** | Highest global CFE % regions add `> 180ms` RTT for APAC players. | Anchor in `asia-southeast1` (`< 40ms` APAC RTT), maximize GreenOps efficiency via `gemini-4-hydrogen` (`LOW`), scale-to-zero `nonprod`, selective re-planning, and `90d` Firestore TTL purging. |

---

## 8. Failure Mode & Effects Analysis (FMEA)

| ID | Component / Flow | Failure Mode | Blast Radius & User Impact | Detection Signal | Automated Mitigation & WAF Graceful Degradation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **FMEA-01** | Firestore Native Repository | Regional transient outage or reset timeout | Snapshot/memory persistence or reset fails; `/healthz` degraded | `/healthz` `503`; Cloud Monitoring SLO alert (`v1.3`) | Bounded `5s` read/write timeouts; `400`-doc chunked `WriteBatch` reset (`25s`); return `503 UPSTREAM_UNAVAILABLE_DEGRADED` while in-memory simulation stays alive. |
| **FMEA-02** | Pattern 1B IAP Edge / Auth | Invalid/expired IAP JWT or chat burst spam | Unauthorized access attempt or chat saturation | Structured `401` / `429` logs; WS close `1008` | Fail-closed ES256 `PyJWKClient` verification; per-caller `SlidingWindowRateLimiter` (`429`); `max_instances` cap. |
| **FMEA-03** | Cloud Build / Cloud Run Release | Broken revision fails startup or health checks | Potential 5xx on new traffic | `/healthz` probe or Step 6 smoke test failure | Cloud Build Step 6 `rollback_traffic` automatically restores 100% traffic to `.previous_cloud_run_rev`. |
| **FMEA-04** | Memory Retrieval (`after_tool_callback`) | Indirect Prompt Injection (`PIJ`) or `<untrusted_content>` smuggling | Attempted villager hijack or data exfiltration | Quarantine log event; eval gate | Strip URLs/Markdown (`v1.3`: + `<untrusted_content>` + NFKC), quarantine poisoned entries before LLM re-entry. |
| **FMEA-05** | Vertex AI / `VillageAgentRuntime` | 429 quota burst, empty thinking-budget output, or runaway LLM loop | Delayed/failed dialogue or runaway spend (`SAIF-DMS`) | `CircuitBreaker OPEN`, `CognitiveConfigError`, `ExecutionBudgetExceededError` (`v1.3`) | `max_output_tokens=1024`, `asyncio.Semaphore(3)`, `ExecutionBudget(max_llm_calls=6)` (`v1.3`), immediate WS `DEGRADED` push, deterministic schedules continue uninterrupted. |

---

## 9. Step-by-Step Implementation Plan & Test Design

> [!IMPORTANT]
> **Implemented Core (`v1.0`–`v1.2`)** is verified by **71 Python Unit & Hypothesis PBT tests** (`tests/unit/`, `tests/property/`), **13 Frontend Vitest & `fast-check` PBT tests** (`frontend/src/`), and `evals/run_eval.py`. **Queued Hardening (`v1.3`)** below starts strictly after `GATE_2A_PRE_CODE` approval; any test/eval failure triggers the **Mandatory 4-Step RCA Protocol (`GOV-R13`)**.

### Completed Releases (`v1.0`–`v1.2` — Live on `main`)
- **Release `v1.0` (Core Village Sim):** 32×24 map, 8 zones, 6 villagers, A* pathfinding, 24h routines, NPC & Player Gemini 4 dialogue, 4-point SAIF guardrails, Pattern 1B Direct IAP, Firestore/SQLite, Terraform IaC, 10-stage Cloud Build CI/CD (`tests/unit/test_step1..6*.py`, `tests/property/test_step1..6*.py`).
- **Release `v1.1` (Non-Prod P0 & Gameplay UX Fixes):** ES256 `PyJWT` IAP verification (`BUG-00A`), `max_output_tokens=1024` Gemini 4 fix (`BUG-00B`), Pause/Resume toggle, `CognitiveConfigError` fast-fail + WS `DEGRADED` push, scoped memory fetch, roof/door geometry fix, clamped bubbles, newest-first feed, per-villager drafts, role emojis, `Phaser.Scale.RESIZE`, SVG favicon & WCAG a11y (`tests/unit/test_step0_iap_and_gemini_budget.py`, `tests/property/test_step0_fixes_pbt.py`, `frontend/src/**/*.test.ts`).
- **Release `v1.2` (Dynamic Routines & Cloud Run Hardening):** Dynamic moods, same-day schedule adaptation (`ConversationReaction`, `NpcConversationOutcome`), midnight Day `N+1` re-planning (`PLAN_DAILY_ROUTINE`), recency+importance weighted memories, `[0, 1440)` interval splicer, `Adapted` UI badge, batched Firestore `WriteBatch` reset (`BUG-RESET-500`), startup cleanup, `lastActiveDay`, `SIGTERM` flush, `coreMemories`, `90d` `expireAt`, write-through RAM cache (`tests/unit/test_dynamic_routines.py`, `tests/property/test_dynamic_routines_pbt.py`, `tests/unit/test_baseline_characterization.py`, `tests/property/test_baseline_pbt.py`).

### Completed Release `v2.0` ("Living Willowbrook & Agent-Playable API" — Live on Non-Prod `world-sim-np-202612`)
- Delivered full `v2.0` living-world mechanics, playable visitor avatar, procedural Web Audio, Full UI-as-API (`observation`, `act`, `stream`, `feedback`), and redesigned **Conversation Spotlight & `💬 Chats` Focus Hub** (`80` Python Unit/PBT + `17` Frontend Vitest/`fast-check` PBT + `6/6` Evals passing).

### Completed Release `v2.1` ("Realism, Economy, Social Depth & Agent Ergonomics" — Live on Non-Prod `world-sim-gateway-nonprod-00005-kxx`)
- Verified across a full **10-day normal-speed (`1×`) live playtest** (`334` dialogue turns, `372` inventory events, `10` Chronicles, `97.5%` rain/storm grounding with `0` false sunny mentions, `4.8%` eating share down from `41.3%`, `6/6` villagers with `9` `coreMemories`, `3` live 4-villager roundtables, Nora's villager-initiated *Bonfire & Music Night*, and `91/91` Python + `19/19` Frontend tests).

### Implemented Release `v2.2` ("Playtest Bug Fixes, Realistic Needs/Wants, 2-Tier Conflicts & Money-Based Market Economy + Decluttered UI" — Branch `feat/gameplay-realism-and-hardening`, `GATE_2A_PRE_CODE` Approved Option 1)
- **Step 2.2-1 (5 Live Playtest Bug Fixes & Single-Writer Reliability — `terraform/`, `living_world.py`, `schedule_planner.py`, `engine.py`):**
  - **Implementation:**
    1. **Cloud Run Single-Writer Guard (`WAF-03`):** Pin `max_instances = 1` in `terraform/environments/nonprod.tfvars` (and `variables.tf` default for single-world simulation mode) + persist `dayWeatherCounts` inside `WorldSnapshot` so split-brain containers cannot diverge or lose weather/belief state.
    2. **Non-Recursive Fallback `coreMemories`:** Filter out `m.kind == "REFLECTION"` and `"Day "`-prefixed summaries in `run_next_day_replanning` fallback consolidation.
    3. **Belief Age Decay (`2–3` Days):** Inject only fresh beliefs (`current_day - b.day <= 2`, or debunked rumors within `3` days) into Gemini 4 prompts and archive/prune stale beliefs (`> 3` days) at midnight rollover.
    4. **Chronicle Day-Filter & Balanced Weather Cycle:** Filter `active_events` by `e.day == prev_day` in `build_chronicle_edition`, and expand `compute_weather_transition` to a 10-slot cycle with ~55% `SUNNY`/`BREEZY` days so Chronicles aren't 100% Rain/Thunderstorm.
    5. **Universal `< 15m` Sliver Absorption:** Enable `absorb_leading_sliver=True` (plus trailing `< 15m` absorption) inside `_apply_villager_reaction_locked` so events, bells, and LLM mutations leave zero `< 15m` blocks.
  - **Unit Tests (`tests/unit/test_v22_market_conflicts_and_balance.py`):** Verify Chronicle ignores Day `N+1` future scheduled events, fallback `coreMemories` never nest `"Day N plan:"`, stale beliefs `> 3` days prune cleanly at midnight, balanced weather produces sunny/breezy days, and zero `< 15m` slivers appear when events splice adjacent to hunger detours.
  - **Property-Based Tests (`tests/property/test_v22_economy_conflicts_pbt.py`):** Hypothesis PBT verifying arbitrary sequences of weather + needs + event + LLM schedule mutations preserve `[0, 1440)` contiguity with zero `< 15m` slivers, and belief pruning never drops current-day beliefs.
- **Step 2.2-2 (Realistic Needs & 2-Tier Personal Wants Equilibrium — `models.py`, `living_world.py`, `roster.py`, `engine.py`):**
  - **Implementation:** Add `VillagerWant` (`wantId`, `tier: CORE|EMERGENT`, `title`, `category: WEALTH|CRAFT|SOCIAL|PEACE|SUPPLY`, `targetGold`, `targetItemId`, `priority: 1..5`, `satisfaction: 0..100`, `status: ACTIVE|SATISFIED|FRUSTRATED`, `createdDay`) and `gold: int` (`ge=0`), `coreInterests: list[str]`, `wants: list[VillagerWant]` on `VillagerState`, plus `gold: int` (`ge=0`) on `PlayerAvatarState`. Rebalance `tick_villager_needs` with realistic circadian rates (waking `WORKING` burns `energy` & `hunger` naturally so villagers finish the day at `~25–35` energy ready for bed; `SOCIALIZING` restores `social` & `inspiration`; `EATING` consumes a real food item or pays for a meal at Bakery/Inn to restore `+35..+50` hunger; `SLEEPING` recharges energy to `100` with `>= 45` dawn hunger floor). Auto-graduate satisfied `CORE` gold milestones (`120g -> 180g -> 250g`), deterministically spawn `EMERGENT` wants on low cash (`< 40g`) or trade friction, and accept bounded Gemini 4 `goalUpdate` (`<= 2` active emergent wants/villager).
  - **Unit Tests (`tests/unit/test_v22_market_conflicts_and_balance.py`):** Simulate a full 24h cycle verifying realistic energy trough at bedtime (`15..45`), dawn recovery (`95..100`), meal consumption/payment restoring hunger without Bakery spam, and want satisfaction updating mood/inspiration.
  - **Property-Based Tests (`tests/property/test_v22_economy_conflicts_pbt.py`):** Hypothesis PBT verifying all 4 needs and want satisfaction remain strictly clamped `[0, 100]` across multi-day randomized activity sequences with zero NaN/overflow.
- **Step 2.2-3 (Money-Based Market Economy: Coins, Dynamic Supply/Demand Pricing & Trade Ledger — `models.py`, `market_and_conflicts.py`, `engine.py`):**
  - **Implementation:** Create `backend/world_sim/market_and_conflicts.py` defining `MarketPriceEntry` (`itemId`, `basePrice`, `currentPrice`, `minPrice`, `maxPrice`, `villageSupply`, `recentDemand`, `trend: RISING|FALLING|STABLE`), `TradeTransaction` (`txId`, `day`, `gameMinute`, `buyerId`, `sellerId`, `itemId`, `quantity`, `unitPrice`, `totalGold`, `kind: NPC_TRADE|MEAL|PLAYER_BUY|PLAYER_SELL`, `note`), and `MarketState` (`prices`, `tradeLedger`, `totalVolumeGold`, `inflationIndex`) on `WorldSnapshot`.
    - Seed realistic base prices (`wild_berries: 8g`, `rosemary_sourdough: 10g`, `chamomile_tea: 12g`, `hearth_stew: 14g`, `starlight_almanac: 18g`, `iron_hinges: 22g`) and starting wallets (`player: 100g`, villagers `70–100g`).
    - Dynamically recompute `currentPrice` from village supply, rolling demand, and weather/event modifiers (clamped `[0.5×, 2.5×]` base price).
    - Upgrade `WORKING` production to optionally transform inputs for bonus value (e.g., Clara uses `1 wild_berries` if available to bake extra value) and upgrade NPC-to-NPC interactions to execute real coin-settled purchases (`buyer.gold >= price`, `seller.inventory[item] >= 1`), paid Bakery/Inn meals, and walk-away refusals when a buyer cannot afford or rejects an overpriced item (triggering pricing friction!).
  - **Unit Tests (`tests/unit/test_v22_market_conflicts_and_balance.py`):** Verify supply scarcity & storms raise prices within `[0.5×, 2.5×]`, NPC purchases transfer exact `unitPrice` gold & `1` item, unaffordable purchases fail cleanly without negative gold/stock, paid meals transfer gold to Clara/Nora, and `tradeLedger` records every transaction.
  - **Property-Based Tests (`tests/property/test_v22_economy_conflicts_pbt.py`):** Hypothesis PBT verifying strict **conservation of gold** (`sum(gold_before) == sum(gold_after)`) and **conservation of items** across arbitrary randomized sequences of `buy`, `sell`, `npc_trade`, and `paid_meal` operations, with `gold >= 0`, `inventory >= 0`, and `minPrice <= currentPrice <= maxPrice`.
- **Step 2.2-4 (2-Tier Competing Interests, Conflicts, Stance Shifts & Non-Sycophantic Cognition — `market_and_conflicts.py`, `agents/village_agent/agent.py`, `engine.py`):**
  - **Implementation:** Add `VillageConflict` (`conflictId`, `scope: MAJOR|EMERGENT`, `title`, `description`, `category: RESOURCE|ZONING|PRICING|RUMOR`, `sideALabel`, `sideBLabel`, `sideAIds`, `sideBIds`, `tension: 0..100`, `status: DORMANT|ACTIVE|ESCALATING|COMPROMISED|RESOLVED`, `createdDay`, `resolvedDay`, `resolutionNote`) on `WorldSnapshot`, plus `Tense` (`-24..-1`) alongside `Rival` (`<= -25`) in `relationship_label()`.
    - Seed 3 persistent `MAJOR` civic tensions (*Town Square Expansion vs. Quiet Park Heritage*, *Wild Meadow Berry Supply Competition*, *Forge Soot & Iron Pricing Dispute*) that evolve across `DORMANT↔ACTIVE↔ESCALATING↔COMPROMISED↔RESOLVED` and can re-ignite if market shocks/price spikes break a compromise.
    - Support bounded Gemini 4 `EMERGENT` conflict proposals (`proposedConflict`, `<= 1`/day, max `2` active emergent conflicts, auto-archived `2–3` days after resolution), `goalUpdate` (`EMERGENT` objective updates), and `stanceShift` (villagers shifting sides or moving to compromise when alliances/incentives change), plus bounded `tensionDelta (-20..+20)` on `ConversationReaction` & `NpcConversationOutcome`.
    - Inject active conflicts, `CORE`+`EMERGENT` wants, wallet gold, and live market prices into `WorldContextBrief` so Gemini 4 villagers genuinely **debate, haggle, push back, form alliances, escalate tension, or compromise & cooperate**.
  - **Unit Tests (`tests/unit/test_v22_market_conflicts_and_balance.py`):** Verify prompts include active conflicts, personal wants, and live market prices; verify negative haggling/competing-interest chats raise conflict tension and can push relationships into `Tense`/`Rival`; verify mediation lowers tension and moves conflict to `COMPROMISED`/`RESOLVED`; verify `tensionDelta` clamps strictly to `[-20, +20]`.
  - **Property-Based Tests (`tests/property/test_v22_economy_conflicts_pbt.py`):** Hypothesis PBT fuzzing `tensionDelta` and mediation payloads to verify `0 <= conflict.tension <= 100`, valid status transitions, and zero SAIF policy bypasses.
- **Step 2.2-5 (Market & Conflict REST/Agent APIs + Decluttered Frontend UI Redesign — `app.py`, `docs/AGENT_PLAYABLE_API.md`, `frontend/src/`):**
  - **Implementation:** Expose `GET /api/v1/world/market`, `POST /api/v1/world/market/buy`, `POST /api/v1/world/market/sell`, `GET /api/v1/world/conflicts`, `POST /api/v1/world/conflicts/{conflict_id}/mediate` + `buy`/`sell`/`mediate_conflict` in `POST /api/v1/agent/act` + live market/conflict/wants summary in `GET /api/v1/agent/observation` and `GET /api/v1/agent/history` (all IAP-protected + 4-pt SAIF guarded).
  - **UI Declutter & Inspection Redesign (`frontend/src/App.tsx`, `styles.css`):**
    1. Eliminate duplicate conversation lists & redundant villager button rows: keep the map Spotlight Bar strictly for active/focused thread telemetry (`LIVE` indicator + Follow/Clear) rather than duplicating the `💬 Chats` inbox, and merge `💬 Chats` person filter + direct-chat chips into one clean bar.
    2. Declutter `👤 Villager` Inspector: compact header (`Name`, `Role`, `Mood`, `💰 Gold`, `Zone`, `💬 Chat`), compact 4-needs strip, visible `CORE` vs `EMERGENT` Interests/Objectives with satisfaction bars, and clean sub-tabs (`Schedule` | `Bonds` | `Mind`) showing only top `3` recent memories by default (with expandable toggle) instead of dumping all memories at once.
    3. Organize `🏘️ Village` with 4 clean sub-tabs: **`💰 Market`** (live prices, trends, wallets, Buy/Sell, Trade Ledger), **`⚖️ Conflicts`** (`MAJOR` & `EMERGENT` issues, stances, tension bars, 1-click Mediate / Side A / Side B), **`📜 Quests`** (inventory + errands), and **`🎬 Director`** (weather, sleep-aware events, bulletin board).
  - **Unit Tests & Property-Based Tests (`tests/unit/test_v22_market_conflicts_and_balance.py`, `frontend/src/state/conversationThreads.test.ts`):** Test all new market & conflict API endpoints (including SAIF 403 on poisoned mediation notes, 400 on insufficient gold/stock, idempotency), plus Vitest + `fast-check` tests verifying price trend formatting, conflict tension clamping, and `npm run typecheck && npm run test && npm run build`.
- **Step 2.2-6 (Evals, Strict WAF/SAIF Gates, Terraform Single-Writer Update & Non-Prod Deploy — `evals/`, `terraform/`, `cloudbuild.yaml`):**
  - **Implementation:** Expand `evals/run_eval.py` with `v2.2` conflict/mediation & market-note SAIF safety checks, update `terraform/environments/nonprod.tfvars` (`max_instances = 1`), apply Terraform + full local verification (`ruff`, `mypy`, `pytest`, `vitest`, `validate_waf_saif.py --strict`, `validate_sdlc_gate.py --phase all --strict`), update living docs, commit/push, and deploy to `world-sim-np-202612`.

### Completed Autonomous Evolution Increment (`v2.3` — Branch `feat/sim-loop-v2.3`, Grounded in 10-Day `v2.2` Telemetry)
- **Step 2.3-1 (Economic Equilibrium, Cash-Reserve Discipline & Stock Circulation — `market_and_conflicts.py`, `engine.py`):**
  - **Root Causes Fixed:** Eliminated `v2.2` cash-drain hoarding spirals (Nora stacking `8× iron_hinges` at `6g`, Mei stacking `6× starlight_almanac` at `12g`) and starved Lantern Inn stew revenue (`2` NPC trades + `4` meals in 10d).
  - **Implementation:** Added `MAX_SECONDARY_STOCK = 3` and `DISCRETIONARY_CASH_RESERVE = 35g` (waived for urgent food when `hunger <= 45`); prioritized each seller's signature craft good first in `maybe_npc_market_trade`; upgraded evening/Inn `settle_villager_meal` (`game_minute >= 1020` or `zone == inn`) to prefer hot `hearth_stew` from Nora before pocket berries; added periodic `consume_villager_daily_items` so carried tea, berries, hinges, almanacs, and snacks circulate naturally.
- **Step 2.3-2 (Hybrid `EMERGENT` Conflicts, Opposing-Faction Friction & Organic Stance Shifts — `market_and_conflicts.py`, `engine.py`, `agents/village_agent/agent.py`):**
  - **Root Causes Fixed:** `v2.2` produced `0` emergent conflicts, `0` stance shifts, and `0` NPC↔NPC rivalries (`min_aff = +17`) despite all 3 major conflicts hitting `84–100` tension.
  - **Implementation:** Added `compute_opposing_faction_friction` (applying `-6/-4` affinity/trust drag on `ESCALATING` clashes and `-3/-2` on `ACTIVE >= 65` when speakers do not de-escalate); added bounded `maybe_spawn_emergent_world_conflict` (`<= 1/day`, max `2` active emergent) triggering on price spikes (`>= 1.45×` base) or severe wealth gaps (`>= 165g` vs `<= 30g`), plus neighbor rumor-debunk `RUMOR` disputes; added `maybe_evaluate_organic_stance_shift` for neutral villagers joining escalating feuds by friendship or pricing squeeze; sharpened Gemini 4 outcome prompt instructions for negative deltas, stance shifts, and emergent disputes.
- **Step 2.3-3 (Stale Want Pruning, Group `lastGossip` Isolation, Topic-Superseding Beliefs, Event Variety & Lock-Safe Reads — `market_and_conflicts.py`, `living_world.py`, `engine.py`, `app.py`):**
  - **Root Causes Fixed:** Pruned satisfied `EMERGENT` low-cash wants cleanly once gold recovers `>= 60g`; isolated `trade_note` gossip strictly to the `(v1, v2)` trading pair instead of stamping all `C(n, 2)` group bystanders; upgraded `upsert_villager_belief` with entity + topic superseding so numeric wallet updates replace old beliefs in place; rotated 5 distinct scheduled civic events (replacing repetitive even-day Lantern Festivals) + enforced a 2-day bulletin prompt freshness window; added lock-safe `get_agent_observation_async` & `get_agent_history_async` eliminating midnight rollover `500` races.
  - **Unit & Property-Based Tests (`tests/unit/test_v23_evolution_realism.py`, `tests/property/test_v23_evolution_pbt.py`):** Verified `112/112` Python tests (including strict coin conservation, non-negative stock, recovered cash-want pruning, belief superseding, and emergent conflict caps), `19/19` Frontend Vitest, and `6/6 + 2/2 + 2/2` Evals.

### Completed Autonomous Evolution Increment (`v2.4` — Branch `feat/sim-loop-v2.4`, Grounded in `v2.3` `4×` Telemetry & User Design Directives)
- **Step 2.4-1 (`4×`-Speed Invariant Needs/Meals & Overnight Sleep Guard — `engine.py`):**
  - **Root Causes Fixed:** Eliminated `v2.3` `4×`-speed starvation (`32.2%` `hunger == 0`, only `1` `MEAL` tx) and `18` overnight NPC chats (`00:00–05:30 AM`).
  - **Implementation:** Replaced subtick-modulo `% 8/% 32/% 64/% 192` timing with game-minute-elapsed trackers (`_last_needs_minute`, `_last_meal_minute`, `_last_prod_minute`, `_last_civic_minute`) so needs, meals, production, consumption, and civic checks behave identically across `1×`, `2×`, and `4×` speed; blocked initiating NPC chats during quiet night hours (`23:15–05:30`) and aborted active multi-turn loops cleanly if either speaker's schedule transitions to `SLEEPING`.
- **Step 2.4-2 (Dynamic Per-Reset `MAJOR` Conflicts & Villager `CORE` Objectives — `civic_dynamics.py`, `agents/village_agent/agent.py`, `engine.py`):**
  - **Implementation:** On every `/api/v1/world/reset`, `generate_dynamic_world_scenario` (Gemini 4 when `ONLINE`, backed by 3 distinct randomized multi-conflict fallback arcs in `generate_dynamic_scenario_fallback` avoiding prior conflict titles) generates 3 fresh `MAJOR` village disputes and fresh villager `CORE` objectives/interests so every playthrough tells a brand-new story.
- **Step 2.4-3 (Holistic Emotion State Engine & Emotion/Objective/Relationship Behavior Engine — `civic_dynamics.py`, `models.py`, `engine.py`):**
  - **Implementation:** Added `emotionValence (-100..+100)` and `emotionDrivers` on `VillagerState`; `compute_holistic_emotion` derives villager mood from physiological needs (never overridden to `excited` when starving/exhausted!), `CORE`/`EMERGENT` objective achievements vs. frustrations, `ESCALATING`/`OPEN_CONFLICT` pressure, nearby `Rival`/`Hostile` presence, and conversation momentum. `compute_emotion_objective_behavior_detour` turns emotions, frustrated `WEALTH`/`SUPPLY` objectives, and nearby rivals into concrete schedule/zone detours (hustling extra shifts, sourcing scarce goods, relocating from rivals, or stepping away to cool off), and emotion-aware festival invites let upset/hungry/exhausted villagers skip cozy parties.
- **Step 2.4-4 (Tight Conflict ↔ Relationship Coupling, `OPEN_CONFLICT` Crisis Tier (`>= 90`), `Hostile` Breakdown (`<= -35`), Realistic `Back A/B` Lobbying & Democratic Town Meeting Majority Vote — `civic_dynamics.py`, `market_and_conflicts.py`, `frontend/src/`):**
  - **Implementation:** Added `hostilityTier (NORMAL|RIVAL|HOSTILE)` on `RelationshipEdge`, plus `crisisLevel`, `isOpenConflict`, `playerSide`, `winningSide`, `policyEffect`, `activeConsequences`, `voteTallies`, `votesByVillager` on `VillageConflict` and `activeModifiers` on `MarketState`.
  - **Trade & Crisis Consequences:** `Rival` (`-10..-34`) triggers NPC Trade Boycotts & `+30%` Player Rival Grudge Surcharge (vs `-15%` Close-Friend Ally Discount); `Hostile` (`<= -35`) triggers Full Shop Lockout/Embargo (NPC & Player) + Villager-Authored Warning Bulletins; `OPEN_CONFLICT` (`>= 90`) fires automatic *Public Showdown* Town Square events, faction-wide `side_a ↔ side_b` embargoes, and `+25%` Crisis Supply Shocks.
  - **Lobbying & Town Council Vote:** `Back A/B` applies a `-12` trust "Flip-Flopper" penalty on side-switches, rallies allied neutral villagers (`affinity >= 35`), and directly polarizes cross-faction bonds; `Mediate / Town Vote` convenes a Town Square Council Meeting polling all 6 villagers to resolve by majority vote (`RESOLVED` or `COMPROMISED`) with asymmetric good/bad binding policies, vote-based pair relationship updates (`+6/+5` same vote, `-10/-6` opposing vote), and immediate objective + emotion updates for winners (`proud`) and losers (`bitter`).
  - **Frontend UI & Verification (`frontend/src/App.tsx`, `types/world.ts`, `tests/unit/test_v24_civic_dynamics_and_4x.py`, `tests/property/test_v24_civic_dynamics_pbt.py`):** Surfaced `🚨 OPEN CONFLICT` badges, Town Vote tallies, active policies/consequences, market modifiers, and Villager Mood Drivers in the UI; verified `121/121` Python Unit/PBT + `19/19` Frontend Vitest + `6/6 + 2/2 + 2/2` Evals + `10/10` WAF/SAIF strict.

### Completed Autonomous Evolution Increment (`v2.5` — Branch `feat/sim-loop-v2.5`, Grounded in `v2.4` `4×` Telemetry & User Directives)
- **Step 2.5-1 (10-Villager Roster, 40×30 Expanded Village Map & 12 Walkable Zones/Properties — `models.py`, `village_map.py`, `roster.py`, `living_world.py`, `market_and_conflicts.py`, `frontend/src/types/world.ts`, `sceneLayout.ts`):**
  - **Implementation:** Expanded Willowbrook from `6 → 10` villagers (`32×24 → 40×30` tilemap, `8 → 12` walkable zones/properties) adding **Darius** (Carpenter/Millwright at `Timber Mill`, `oak_planks`), **Elena** (Weaver/Tailor at `Loom House`, `linen_cloaks`), **Mateo** (River Fisher at `Willow Creek Dock`, `river_trout`), and **Priya** (Ceramicist at `Clay Kiln`, `glazed_lanterns`), connected via East Avenue (`x=31..32`), Creekside Avenue (`y=22..23`), and scenic Willow Creek (`y=27..28`) with full A* pathfinding reachability to all 12 zone doors/focal points, 10 circular-demand goods, balanced 2-meal daily schedules, `MAX_CONCURRENT_CONVERSATIONS = 3`, and 10-villager coverage across all 3 dynamic reset arcs + Gemini 4 dynamic scenario generator.
- **Step 2.5-2 (Strict Conflict ↔ Starting & Ongoing Relationship Coherence + Hostile Bulletin Cap — `civic_dynamics.py`, `engine.py`, `market_and_conflicts.py`):**
  - **Root Causes Fixed:** Eliminated `v2.4` paradox where opposing faction members started as `Friend (+60)`, `37` duplicate daily Hostile Warning Bulletins flooding the Town Board, lingering embargoes starving trade after resolution, and resolved votes disappearing from voters' prompts.
  - **Implementation:** Added `align_relationships_with_conflicts` on startup & reset so opposing faction pairs start cool (`<= 20`, never `Friend`) while allies start warm (`>= 45`); `ESCALATING` (`>= 75`) conflicts cap opposing affinity below `Friend (< 30)`; `OPEN_CONFLICT` (`>= 90`) immediately fractures opposing bonds to `<= -2`; capped Hostile Warning Bulletins to at most `1` per pair per `4`-day window (`-w{day // 4}`); added post-vote embargo cooling in `execute_conflict_lobbying_or_town_vote`; retained recently `RESOLVED` conflicts (`<= 2` days) with explicit `YOU WON`/`YOU LOST`/`SETTLED` tags in villager prompts.
- **Step 2.5-3 (Balanced Holistic Emotion Equilibrium & Storm/Embargo Meal Resilience — `civic_dynamics.py`, `living_world.py`, `market_and_conflicts.py`):**
  - **Root Causes Fixed:** Eliminated `v2.4` compounding negative emotion spiral (`~73%` negative moods pinned near `-100`) and storm/embargo starvation (`8.1%` `hunger == 0`).
  - **Implementation:** Replaced compounding hourly negative deductions in `compute_holistic_emotion` with **Mean-Reverting Target-Valence Equilibrium** (`0.55 * prev + 0.45 * target + event_impulse`) balancing rich positive drivers (well-fed, rested, socially fulfilled, inspired, sunny/breezy weather, nearby friends, objective progress) against negative drivers while keeping acute major setbacks (such as losing a Town Council vote) emotionally salient; preserved `ActivityType.EATING` blocks in `apply_weather_shelter` during storms and added a zero-coin home-kitchen meal fallback in `settle_villager_meal`.
  - **Unit & Property-Based Tests (`tests/unit/test_v25_expansion_and_balance.py`, `tests/property/test_v25_expansion_pbt.py`):** Verified `128/128` Python Unit/PBT + `19/19` Frontend Vitest/`fast-check` PBT + `6/6 + 2/2 + 2/2` Evals + `10/10` WAF/SAIF strict.

### Completed Autonomous Evolution Increment (`v2.6` — Branch `feat/sim-loop-v2.6`, Audio-Visual Overhaul, Live Gemini TTS, Rowan Rename & `v2.5` Telemetry Fixes)
- **Step 2.6-1 (5 `v2.5` Live Telemetry Fixes & Player Rename `"Visitor"` → `"Rowan"` — `engine.py`, `market_and_conflicts.py`, `civic_dynamics.py`, `living_world.py`, `agents/village_agent/agent.py`, `App.tsx`):**
  - **Root Causes Fixed:** Fixed `BUG-V25-01` (`4×` tile-walking speed mismatch where villagers walked 1 tile per 4-minute tick across the `40×30` map, causing `99.3%` of `hunger == 0` obs on East-side villagers) by stepping `max(1, min(self.speed, 4))` tiles/tick (`1` tile/game-minute speed-invariant across `1×/2×/4×`); deduplicated active `EMERGENT` conflicts by participant-pair overlap (`BUG-V25-02`); gated post-chat & gift mood updates on `hunger > 18 and energy > 18` (`BUG-V25-03`); allowed Lantern Inn (`nora-innkeeper`) to buy kitchen ingredients up to pantry cap `6` when `gold >= 110g` so 10-villager dinner revenue circulates back to Tariq/Mateo/Clara (`BUG-V25-04`); capped village-wide hostile warning bulletins to `1`/day (`BUG-V25-05`); renamed player character from `"Visitor"`/`"You"` to **`"Rowan"`** across backend, prompts, bulletins, trade notes, and frontend UI.
- **Step 2.6-2 (Live Vertex AI Gemini TTS Service & Endpoints — `backend/world_sim/tts.py`, `backend/world_sim/app.py`):**
  - **Implementation:** Built `GeminiTtsService` powered by live-verified Vertex AI **`gemini-3.8-flash-tts`** (`location="global"`, fallback `gemini-3.8-flash-lite-tts`), exposing IAP-protected + 4-pt SAIF guarded (`before_agent_callback`, `403` on PIJ, `503 UPSTREAM_UNAVAILABLE_DEGRADED` on outage, zero fake audio) `GET /api/v1/tts/voices` and `POST /api/v1/tts/speak` (`audio/wav` with RIFF framing, 64-entry LRU cache, and `media-src 'self' blob: data:;` CSP). Assigned 11 unique, deterministic, gender-matched live-verified voices: **Rowan (Male) = `Orus`**; **Female (5):** `Clara=Aoede`, `Mei=Kore`, `Nora=Leda`, `Elena=Zephyr`, `Priya=Autonoe`; **Male (5):** `Bram=Charon`, `Owen=Fenrir`, `Tariq=Puck`, `Darius=Iapetus`, `Mateo=Enceladus`.
- **Step 2.6-3 (HiDPI Graphics, Richer Animations, Ultra-Readable Speech Bubbles, Spatial SFX & 5-Track Cozy Random-Shuffle Soundtrack — `proceduralAssets.ts`, `VillageScene.ts`, `soundscape.ts`, `App.tsx`):**
  - **Implementation:** Upgraded procedural tile & character sprites to **`2×` HiDPI (`64×64`)** with distinct hairstyles/hats/aprons for all 10 villagers + Rowan; added articulated walk bob/sway/facing, idle breathing, flickering lanterns, rising chimney smoke, animated Willow Creek water shimmer, swaying trees, and HiDPI `resolution: 2` frosted-slate rounded speech bubbles with speaker name badge & accent bar. Built `VillageSoundscape` featuring **12-zone spatial SFX** (Inn hearth/murmur, Forge anvil/furnace, Dock creek, Park birdsong, Weather rain/thunder, Festival chimes), **5 original cozy village tracks** with non-repeating random shuffle & crossfade/skip HUD controls, and automatic live Gemini TTS voice playback & ducking on Rowan ↔ Villager conversations.
  - **Unit & Property-Based Tests (`tests/unit/test_v26_tts_and_realism_fixes.py`, `tests/property/test_v26_tts_and_speed_pbt.py`, `frontend/src/game/soundscape.test.ts`):** Verified `135/135` Python Unit/PBT + `23/23` Frontend Vitest/`fast-check` PBT + `6/6 + 2/2 + 2/2` Evals + `10/10` WAF/SAIF strict.

### Completed Autonomous Evolution Increment (`v2.7` — Branch `feat/sim-loop-v2.7`, Wholesale Economy Circulation, Barter Swaps, Tie-Compromise Cooling, Reputation & Organic Villager Bulletins)
- **Step 2.7-1 (Bakery/Inn Wholesale Artisan Circulation & Barter Meal Swaps — `models.py`, `market_and_conflicts.py`, `engine.py`):**
  - **Root Cause Fixed (`BUG-V26-01`):** Eliminated the 10-villager eatery meal-coin sink (`Clara 501g` + `Nora 297g` = `798g` of `1,025g`) by adding `run_eatery_wholesale_orders` (automatically cycling surplus Bakery/Inn cash `>= 130g` into wholesale supply orders from all 8 artisan shops with strict coin conservation) and `BARTER` meal swaps in `settle_villager_meal` so cash-tight artisans holding `>= 2` signature goods can trade `1` craft item directly for a hot meal.
- **Step 2.7-2 (Tie-Compromise Cooling Floor, Villager & Rowan Reputation, and Organic Villager Town Board Notices — `civic_dynamics.py`, `market_and_conflicts.py`, `engine.py`, `frontend/src/types/world.ts`):**
  - **Root Cause Fixed (`BUG-V26-02`):** Cooled formal Town Council `COMPROMISED` outcomes cleanly to `tension <= 28` so deadlocked `5-5` compromises hold instead of bouncing back into `OPEN_CONFLICT`. Added `reputation (0..100)` tracking on `VillagerState` & `PlayerAvatarState` (boosted by honest trades, gifts, errands, and fair mediation; penalized by lobbying flip-flops) and `maybe_post_villager_town_notice` (`<= 2/day`) allowing villagers to post organic Shop Specials and Civic Vote Updates on the Town Square Bulletin Board.
  - **Unit & Property-Based Tests (`tests/unit/test_v27_circulation_barter_reputation.py`, `tests/property/test_v27_circulation_pbt.py`):** Verified `140/140` Python Unit/PBT + `23/23` Frontend Vitest/`fast-check` PBT + `6/6 + 2/2 + 2/2` Evals + `10/10` WAF/SAIF strict.

### Completed Autonomous Evolution Increment (`v2.8` — Branch `feat/sim-loop-v2.8`, Full 10-Artisan Dual-Channel Supply, Weather Yields/Storm Rush, Peace Reconciliation Quests & Seasonal Craft Awards)
- **Step 2.8-1 (Dual-Channel Wholesale Coverage, Weather-Driven Harvest Yields & Storm Rush Orders — `living_world.py`, `market_and_conflicts.py`, `engine.py`):**
  - **Implementation:** Added `bram-blacksmith` to Bakery suppliers and `mei-herbalist` to Lantern Inn suppliers so all 8 artisan shops have resilient dual-channel demand even under single-pair embargoes; added weather-driven bonus production in `produce_villager_work_item` (Sunny/Breezy outdoor harvest bonus for Tariq/Mateo/Mei; Rain/Thunderstorm indoor craft bonus for Bram/Darius/Elena/Priya) and Storm Rush wholesale priority for storm-critical goods.
- **Step 2.8-2 (Peace-Offering Reconciliation Quests, Festival Thaw & Seasonal Craft Champion Awards — `market_and_conflicts.py`, `engine.py`):**
  - **Implementation:** Added `maybe_spawn_reconciliation_quest_and_thaw` (spawning bounded `<= 2` Peace-Offering Reconciliation errands when pairs hit `HOSTILE <= -35` and softly thawing `+8` affinity on resolved-conflict grudges during active festivals) and `maybe_award_seasonal_craft_champion` (honoring Willowbrook's Day 5 & Day 10 *Artisan of the Season* with `+15` reputation, `proud` mood boost, and Town Board celebration notice).
  - **Unit & Property-Based Tests (`tests/unit/test_v28_reconciliation_weather_awards.py`, `tests/property/test_v28_weather_reconciliation_pbt.py`):** Verified `144/144` Python Unit/PBT + `23/23` Frontend Vitest/`fast-check` PBT + `6/6 + 2/2 + 2/2` Evals + `10/10` WAF/SAIF strict.

### Completed Autonomous Evolution Increment (`v2.9` — Branch `feat/sim-loop-v2.9`, Cooperative Village Guild Projects, Rumor Credibility & Reputation Prompts, and Audio Mix Controls)
- **Step 2.9-1 (Cooperative Village Guild Projects — `models.py`, `market_and_conflicts.py`, `engine.py`, `app.py`, `frontend/src/App.tsx`):**
  - **Implementation:** Added `CooperativeProject` & `ProjectContributeRequest` models and `projects: list[CooperativeProject]` on `WorldSnapshot`, seeding two multi-day community builds (*Willow Creek Footbridge Restoration* led by Darius and *Starlight Square Lantern Canopy* led by Priya). Exposed IAP-protected `POST /api/v1/world/projects/{project_id}/contribute` (gold wages paid strictly to `lead_builder` conserving exact `1,025g` coin supply, or required craft material contribution for `+2` progress) plus organic daytime villager contributions (`maybe_villager_contribute_to_project`). Completing a project launches a village-wide *Dedication Festival*, pins a Town Board celebration notice, awards `+8` reputation & `+15` valence, and thaws negative grudges by `+10` affinity.
- **Step 2.9-2 (Social Credibility, Debunked-Rumor Penalties, Reputation Prompt Grounding & HUD/Audio Polish — `engine.py`, `agents/village_agent/agent.py`, `frontend/src/game/soundscape.ts`, `frontend/src/App.tsx`):**
  - **Implementation:** Injected `reputation_summary` (*Trusted Pillar `>=75`*, *Steady Neighbor `45–74`*, *Low-Credibility `<45`*) and `active_projects` into `WorldContextBrief` and Gemini 4 villager prompts so villagers naturally trust high-reputation citizens, challenge low-credibility rumor-mongers, and discuss ongoing guild builds; penalized debunked rumor spreaders by `-8` reputation in `_apply_belief_update_locked`; added `setMusicVolume`/`setSfxVolume` audio mix controls in `soundscape.ts` and `⭐ Rep` badges + 1-click Guild Project contribution cards in `App.tsx`.
  - **Unit & Property-Based Tests (`tests/unit/test_v29_projects_and_credibility.py`, `tests/property/test_v29_projects_pbt.py`):** Verified `147/147` Python Unit/PBT (including strict coin conservation & bounded progress PBT) + `23/23` Frontend Vitest/`fast-check` PBT + `6/6 + 2/2 + 2/2` Evals + `10/10` WAF/SAIF strict.

### Completed Autonomous Evolution Increment (`v2.10` — Branch `feat/sim-loop-v2.10`, Paced Multi-Stage Guild Projects, Reputation Equilibrium, Festival-Safe Hunger Detours, Village Coalitions, Multi-Day Weather Fronts & Craft Mastery Tiers)
- **Step 2.10-1 (3 `v2.9` Live Playtest Bug Fixes — `living_world.py`, `civic_dynamics.py`, `market_and_conflicts.py`, `engine.py`):**
  - **Root Causes Fixed:** Fixed `BUG-V29-01` (both Guild Projects completing by Day 2) by pacing `targetPoints` to `14–16`, enforcing a `180m` per-project organic NPC contribution cooldown, and auto-spawning Stage 2/3 seasonal builds (*Starlight Library Observatory Dome*, *Willowbrook Harvest Granary Annex*, cap `4`); fixed `BUG-V29-02` (all 10 villagers saturating at `84–100` reputation) via daily reputation equilibrium mean-reversion (`-2/day` above `75`) + hostile embargo reputation drag + bounded project celebration rewards (`+4` rep / `+10` valence); fixed `BUG-V29-03` (`17` festival-override `hunger==0` obs + `2` `hungry_positive` lag obs) via immediate physiological `hungry` mood sync inside `tick_villager_needs` (`<= 20`) and emergency hunger detours (`<= 22`) overriding adapted Festival/Socializing blocks.
- **Step 2.10-2 (Village Coalitions/Alliances, Multi-Day Weather Fronts & Villager Craft Mastery Tiers — `models.py`, `civic_dynamics.py`, `market_and_conflicts.py`, `living_world.py`, `agents/village_agent/agent.py`, `frontend/src/`):**
  - **Implementation:** Added `AlliancePact` (`maybe_form_village_alliances`, capped `<= 3`) allowing Close Friends sharing causes to form formal Village Coalitions with coordinated Town Council Votes, `-10%` ally trade terms, Town Board announcements, and `allianceSummary` prompt grounding; upgraded `compute_weather_transition` with multi-day regional weather fronts (*Golden Harvest Sunburst*, *Silver Creek Mist*, *Autumn Gale Front*) surfaced on `WeatherState.frontName` & HUD pill; added `craftXp` & `craftMasteryTier` (`APPRENTICE → JOURNEYMAN → MASTER → GRANDMASTER`) earned from trades & Guild Project builds, awarding `+1g/+2g` masterwork pricing and surfaced in Inspector HUD & prompts.
  - **Unit & Property-Based Tests (`tests/unit/test_v210_alliances_mastery_weather_and_pacing.py`, `tests/property/test_v210_alliances_and_mastery_pbt.py`):** Verified `156/156` Python Unit/PBT + `23/23` Frontend Vitest/`fast-check` PBT + `6/6 + 2/2 + 2/2` Evals + `10/10` WAF/SAIF strict.

### Completed Autonomous Evolution Increment (`v2.11` — Branch `feat/sim-loop-v2.11`, Day 5 Village Steward Election, Traveling Merchant Caravan, Public Rumor Fact-Check Board & `v2.10` Calibration Fixes)
- **Step 2.11-1 (3 `v2.10` Live Playtest Calibration Fixes — `civic_dynamics.py`, `market_and_conflicts.py`):**
  - **Root Causes Fixed:** Fixed `BUG-V210-01` (`79.0%` positive `proud` drift & `54/55` overly-harmonious relationships) by re-centering `compute_holistic_emotion` baseline to `0`, raising `proud` threshold to `>= 58`, adding `-12` stormy mood pressure, and scoping Guild Project grudge-thaws (`+4`) to project contributors only; fixed `BUG-V210-02` (`8/10` hitting `GRANDMASTER` early) by calibrating mastery tiers to `JOURNEYMAN >= 6 / MASTER >= 16 / GRANDMASTER >= 28`; fixed `BUG-V210-03` (lead-builder wage accumulation `202g` vs `35g`) by splitting Guild Project wages between lead builder and lowest-gold non-donor artisan helper (`exact 1,025g` conservation).
- **Step 2.11-2 (Day 5 Village Steward Election, Traveling Merchant Caravan & Public Fact-Check Board — `models.py`, `civic_dynamics.py`, `market_and_conflicts.py`, `engine.py`, `app.py`, `agents/village_agent/agent.py`, `frontend/src/`):**
  - **Implementation:** Added `StewardTerm`, `run_village_steward_election` (Day 5 `12:00` coalition-aware 10-villager vote enacting a 5-day civic policy, Inauguration event, Town Board proclamation & `stewardSummary` prompt grounding), IAP-protected `POST /api/v1/world/steward/endorse` + `👑 Endorse`/`Steward` HUD cards; added Day 4 & Day 8 *Silk & Spice Traveling Merchant Caravan* events boosting craft demand; added bounded (`<= 1/day`) `🔍 Fact-Check` Town Board notices whenever a false rumor is debunked.
  - **Unit & Property-Based Tests (`tests/unit/test_v211_steward_caravan_factcheck_and_balance.py`, `tests/property/test_v211_steward_and_wages_pbt.py`):** Verified `162/162` Python Unit/PBT + `23/23` Frontend Vitest/`fast-check` PBT + `6/6 + 2/2 + 2/2` Evals + `10/10` WAF/SAIF strict.

### Completed Autonomous Evolution Increment (`v2.12` — Branch `feat/sim-loop-v2.12`, Active Steward Policy Mechanics & Meal Craft XP, Day 7 Harvest Fair Contest, Villager Celebration Days & Cooperative Community Micro-Loans)
- **Step 2.12-1 (`BUG-V211-01` Meal Craft XP & Live Steward Policy Enforcement — `market_and_conflicts.py`, `engine.py`):**
  - **Root Cause Fixed:** Awarded `+1` craft XP on Bakery/Inn `MEAL` sales (`settle_villager_meal`) and wired all 3 active Steward civic decrees mechanically (`ARTISAN_APPRENTICE_GRANT` grants `+1` bonus craft XP on every sale, `HARVEST_FESTIVAL_SPIRIT` restores `+5` social & inspiration during festivals, and `FAIR_TRADE_REBATE` dampens market inflation by `-5%`).
- **Step 2.12-2 (Day 7 Harvest Fair Champions, Villager Celebration Days & Cooperative Micro-Loans — `models.py`, `market_and_conflicts.py`, `engine.py`, `frontend/src/`):**
  - **Implementation:** Added `HarvestFairResult` & `run_seasonal_harvest_fair` (Day 7 `14:00` crowning Culinary & Artisan Champions with blue ribbons, `+6` rep & `+18` valence), `maybe_celebrate_villager_birthday` (unique Celebration Day 1..10 per villager with organic friend craft gifts & Town Board wishes), and `CommunityLoan` (`maybe_issue_or_repay_community_loan` issuing zero-interest `20g` neighbor loans `< 35g` auto-repaid `>= 85g` with exact `1,025g` conservation), surfaced cleanly in the Village HUD.
  - **Unit & Property-Based Tests (`tests/unit/test_v212_harvest_fair_birthdays_loans_and_steward_fx.py`, `tests/property/test_v212_loans_and_fair_pbt.py`):** Verified `166/166` Python Unit/PBT + `23/23` Frontend Vitest/`fast-check` PBT + `6/6 + 2/2 + 2/2` Evals + `10/10` WAF/SAIF strict.

### Completed Bug-Fix-Only Stabilization Pass (`v2.12.1` — Branch `fix/sim-loop-v2.12-bugfixes`)
- **Bugs Fixed (Zero New Features):**
  1. **`BUG-V212-01` (Mastery Curve & Meal XP Calibration):** Kept routine `MEAL` sales at `+1` base craft XP (reserving Steward `ARTISAN_APPRENTICE_GRANT` `+1` bonus strictly for `NPC_TRADE` & `WHOLESALE` craft orders) and calibrated thresholds to `JOURNEYMAN >= 8 / MASTER >= 20 / GRANDMASTER >= 40`.
  2. **`BUG-V212-02` (`MAJOR` Conflict Preservation):** Fixed `archive_stale_emergent_conflicts` so all `MAJOR` civic conflicts are always preserved while capping only `EMERGENT` rows (`[*majors, *emergents[-3:]]`).
  3. **`BUG-V212-03` (Community Micro-Loan Prompt Grounding):** Appended issued and repaid community loan notes to both lender and borrower `known_gossip` so Gemini 4 villagers naturally remember and thank neighbors for zero-interest aid.
  - **Verification:** `167/167` Python Unit + Hypothesis PBT + `23/23` Frontend Vitest/`fast-check` + `6/6 + 2/2 + 2/2` Evals + `10/10` WAF/SAIF strict.

### Completed Stabilization & Audio Asset Pass (`v2.12.2` — Branch `fix/sim-loop-v2.12.2-stability`)
- **Bugs Fixed & Audio Upgrades:**
  1. **`BUG-TTS-01` (Pure Verbatim Gemini TTS Speech):** Removed `"Speak aloud naturally in a <mood> tone (...): "` prompt prefix in `backend/world_sim/tts.py`, passing pure verbatim `safe_text` to `gemini-3.8-flash-tts` (verified via live audio transcription to eliminate spoken instruction leaks & short-phrase distortions).
  2. **`BUG-V2121-01` (Active Loan Prompt Pinning):** Pinned `ACTIVE` `CommunityLoan` summaries directly into `WorldContextBrief.known_gossip` so active loans never roll off `known_gossip[-4:]`.
  3. **`BUG-V2121-02` (Zero-Starvation Sleep & Eating Edge Case):** Allowed meal settlement when scheduled `EATING` at `hunger <= 25` and restored critically hungry sleepers (`< 25`) to a `30` home-kitchen snack floor.
  4. **Real MP3 Soundtrack, 12 Preloaded Spatial SFX MP3s & Audio Mixer:** Bundled the 3 Kevin MacLeod MP3 tracks (`/music/*.mp3`, non-repeating random shuffle, Skip, TTS ducking) and 12 spatial SFX MP3s (`/sfx/*.mp3`) into `frontend/public/` + `soundscape.ts`, and added an independent **🎚️ Mixer** popover (`Music / SFX / Voice` sliders + mute toggles persisted to `localStorage`) in `App.tsx`.
  - **Verification:** `169/169` Python Unit + Hypothesis PBT + `23/23` Frontend Vitest/`fast-check` + `6/6 + 2/2 + 2/2` Evals + `10/10` WAF/SAIF strict.

### Completed Autonomous Evolution Increment (`v2.13` — Branch `feat/sim-loop-v2.13`, Always-On Cloud Run, Repeating 10-Day Seasons, Persistent Detailed Audit Logging & Complete README)
- **Step 2.13-1 (Always-On Cloud Run & Forever-Run Reliability — `cloudbuild.yaml`, `terraform/`, `.env.example`, `config_loader.py`, `models.py`, `repository.py`, `engine.py`, `app.py`, `agents/village_agent/agent.py`, `market_and_conflicts.py`, `frontend/src/App.tsx`):**
  - Enforced `min_instances=1`, `max_instances=1`, `cpu_idle=false` (`--no-cpu-throttling`), and `timeout=3600s` (per-HTTP/WS connection timeout; does not interrupt the independent `uvicorn` background loop) across `cloudbuild.yaml`, `terraform/`, and `.env.example`.
  - Added `CircuitBreaker.can_probe_or_healthy()` & `VillageCognitiveClient.can_attempt_background_cognition()` so unattended instances automatically self-heal out of `HALF_OPEN` without a human chat (capped to 1 concurrent probe pair).
  - Added `runId`, monotonic `savedSeq`, and `writerId` (`K_REVISION-<uuid>`) on `WorldSnapshot` with transactional stale-write rejection in `FirestoreWorldRepository` and `SqliteWorldRepository` to prevent rolling-deploy overlap clobbering, plus `_shutting_down` guard in `flush_on_shutdown()` and `/health` tick-age/audit watchdog metrics.
  - Changed Reset default speed to `RESET_DEFAULT_SPEED=0` (paused until Play is pressed; updated frontend toast) while preserving exact user-selected speed (`1×`/`2×`/`4×`) with 0 browsers connected.
  - Added daily rollover pruning (`bulletin_board[-20:]`, `active_events[-12:]`, `projects[-8:]`, day-keyed dicts) for 1 MiB Firestore safety, converted Steward Election, Harvest Fair, Traveling Caravans, Artisan of the Season, and Guild Projects into repeating 10-day seasons, and rotated fresh `MAJOR` conflicts on new seasons when all 3 are resolved/compromised.
  - Updated `VILLAGE_LORE_SYSTEM_CONTEXT` from 8 zones / 6 villagers to all 12 zones / 10 villagers + Rowan with authentic mood/relationship-grounded tone (removing unconditional `"warmly"`).
- **Step 2.13-2 (Toggleable Persistent Detailed Audit Logging — `backend/world_sim/audit_log.py`, `config_loader.py`, `engine.py`, `app.py`, `agents/village_agent/agent.py`, `scripts/inspect_audit_logs.py`):**
  - Added env-configurable `DetailedAuditLogger` (`DETAILED_AUDIT_LOG_ENABLED`, `COLLECTION`, `RETENTION_DAYS`, `INCLUDE_PROMPTS`, `SNAPSHOT_INTERVAL_MINUTES`, `MAX_PROMPT_CHARS`) backed by isolated top-level Firestore `audit_runs/{runId}/events/{seq:08d}-{hex}` (zero composite indexes, `expireAt` TTL) and SQLite `audit_runs`/`audit_events` tables — completely untouched by `clear_world()` so all historical runs persist across resets (linked via `previousRunId`).
  - Non-blocking bounded queue (`2,500`) + batched background writer (`25`/batch, `1s` flush) recording `lifecycle`, `llm_call` (post-DLP-sanitized prompts/responses, latency, token usage), `dialogue`, `player_interaction`, `trade`, `conflict`, `relationship`, `emotion`, `schedule`, `civic`, and periodic `state_snapshot` events.
  - Added `scripts/inspect_audit_logs.py` CLI (`runs`, `summary`, `events`, `prompts`, `export`).
- **Step 2.13-3 (Comprehensive Documentation — `README.md`):**
  - Rewrote `README.md` covering all 12 zones, 10 villagers + Rowan, every mechanic, audio/TTS, always-on Cloud Run/timeout semantics, all 38 REST/SSE/WS endpoints, `.env` reference, and step-by-step Firestore audit log investigation instructions.
- **Unit & Property-Based Tests:** `tests/unit/test_v213_always_on_and_audit_log.py`, `tests/property/test_v213_audit_and_seasons_pbt.py`, updated `tests/unit/test_step6_config_and_iac.py`.

### Completed Autonomous Evolution Increment (`v2.14` — Branch `feat/sim-loop-v2.14`, Conflict Cycling, Tight Emotion/Conversation Coupling, Inequality & Poverty Impact, Daily Action Quotas & `v2.13` Bug Fixes)
- **Step 2.14-1 (Chronicle & LLM/Firestore Resilience — `models.py`, `living_world.py`, `engine.py`, `agents/village_agent/agent.py`, `scripts/inspect_audit_logs.py`):**
  - Fixed `BUG-V213-01` (`"40 recorded exchanges"` every morning) via persisted `dayDialogueCount` on `WorldSnapshot` + `gameDay` on `DialogueTurn`, day-filtered `Overheard` quotes and new-notice counts, and `"eight quarters"` → `"twelve quarters"`.
  - Fixed `BUG-V213-04` (`generate_dynamic_world_scenario` truncated at `1,024` tokens & midnight `plan_next_day_schedule` `8s` timeouts) via internal `max_output_tokens_override` (`2560`/`2048`) and `timeout_override=18.0s` (keeping `ModelRuntimeConfig.from_env()` clamped to `2048`).
  - Fixed `BUG-V213-05` (transient 5s `append_dialogue` Firestore timeout aborting NPC chats) via safe `try/except Exception` handling.
  - Fixed `BUG-V213-08` by adding a zero-dependency Firestore REST v1 fallback (`_FirestoreRestReader`) to `scripts/inspect_audit_logs.py`.
- **Step 2.14-2 (Autonomous Town Votes, `RIVAL` Band & Tight Coupling — `civic_dynamics.py`, `market_and_conflicts.py`, `engine.py`, `agent.py`):**
  - Fixed `BUG-V213-02` (`4/4` conflicts locked at `tension=100` & `0` `RIVAL` / `26` `HOSTILE` bimodal cliff): added `maybe_run_autonomous_town_vote` (`1/day` cap when `OPEN_CONFLICT` lingers `>= 2` days, with losing-faction `-12` valence / `-5` affinity resentment) and softened passive `OPEN_CONFLICT` drain to `-2/2h` down to a `-28` (`RIVAL`) floor so actual chats, friction, embargoes, gossip spillover, and debt drive `HOSTILE` (`<= -35`).
  - Fixed `BUG-V213-03` (`35` `exhausted` + positive valence desyncs): clamped `energy <= 20` to `<= -12` and routed `_apply_villager_reaction_locked` mood hints & chat deltas through `compute_holistic_emotion`.
  - Fixed `BUG-V213-07` (repeated embargo warnings against the same target 3 days straight) with 3-day per-target deduplication; replaced stale `conflict-major-berries` matching with dynamic category/item matching; added relationship-aware neutral chat fallback, wired `had_price_friction` into valence + tension, added bounded gossip spillover (`1/day`), and enriched `rel_summary` with `[HOSTILE — ACTIVE EMBARGO]` / `[RIVAL]`, direct opposing conflict, and relative wealth gap + `wealthStandingSummary`.
- **Step 2.14-3 (Income Inequality, Wealth Accumulation/Loss & Poverty Impact — `living_world.py`, `civic_dynamics.py`, `market_and_conflicts.py`, `engine.py`):**
  - Fixed `BUG-V213-06` (`Priya` at `4g` having `hunger=100`): gated passive `EATING` hunger gain (`+4/step` when broke with no food vs `+14/step`), cut unpaid scrap meal to `+18` hunger (`-6` valence), respected hostile embargoes on meal service, and lowered broke sleep-snack floor from `30` to `18`.
  - Added relative wealth-standing & nearby-envy terms to `compute_holistic_emotion`, switched `run_eatery_wholesale_orders` from `s.gold` charity to affinity/stock/price/mastery ranking, added closed-loop `apply_daily_upkeep_and_shocks` (`4g` daily upkeep + `10g` thunderstorm repair fee, exact `1,025g` conserved), added `+3g` late fee + overdue debt pressure (`>= 3` days), and broadened emergent conflict triggers (cap `3`, wealth gap `>= 140g vs <= 40g` / `>= 3.5×`, and Overdue Loan Row).
- **Step 2.14-4 (Per-Game-Day Action Quotas — `models.py`, `engine.py`, `app.py`, `README.md`):**
  - Persisted `dailyActionDay` & `dailyActionCounts` on `PlayerAvatarState` & `VillagerState`, returning HTTP `429 DAILY_ACTION_LIMIT_REACHED` (after SAIF guardrails/validation so rejected inputs never burn quota) and logging rejections to `audit_runs`. Enforced villager daily caps on `npc_chat`, `npc_trade`, `meal`, `stance_shift`, and `gossip_spillover`.
- **Unit & Property-Based Tests:** `tests/unit/test_v214_conflicts_inequality_quotas.py`, `tests/property/test_v214_realism_pbt.py`, updated `tests/unit/test_v22_market_conflicts_and_balance.py`.

### Completed Autonomous Evolution Increment (`v2.15` — Branch `feat/sim-loop-v2.15`, Asymmetric Directed Relationships & `v2.14` Live Fixes)
- **Step 2.15-1 (Asymmetric Directed Relationships — `models.py`, `living_world.py`, `civic_dynamics.py`, `market_and_conflicts.py`, `engine.py`, `agents/village_agent/agent.py`, `frontend/src/`):**
  - Added optional backward-compatible directed fields (`forwardAffinity`, `reverseAffinity`, `forwardTrust`, `reverseTrust`, `forwardLabel`, `reverseLabel`) on `RelationshipEdge` while preserving `affinity`/`trust`/`label`/`hostilityTier` as the symmetric average. Added optional `v1ToV2AffinityDelta`, `v2ToV1AffinityDelta`, `v1ToV2TrustDelta`, `v2ToV1TrustDelta` on `NpcConversationOutcome`.
  - Added `get_directed_affinity`, `get_directed_trust`, `lookup_directed_affinity`, and `adjust_directed_relationship` in `living_world.py`; updated `adjust_relationship` to shift both directions synchronously when already diverged.
  - Made trade embargoes/boycotts (`evaluate_trade_relationship_policy`), meal refusals (`settle_villager_meal`), embargo warning bulletin authorship (attributed to whichever villager's outgoing affinity is `<= -35`, labeling unilateral `→` vs mutual `↔`), Town Council votes, and Steward election voting use the actor's **outgoing** directed affinity.
  - Converted asymmetric events to directed updates: steep-price walkaways (`buyer → seller` `-5/-3`), overdue loans (`lender → borrower` `-5/-6`, `borrower → lender` `-2/-1`), autonomous vote losing-side resentment (`loser → winner` `-6/-3`), gossip spillover (`listener → target` `-4/-2`, keeping the target oblivious), and NPC conversation outcomes when per-direction LLM deltas are returned.
  - Enriched `WorldContextBrief.relationshipSummary` to expose the speaker's outgoing tier and both perspectives whenever `|my_aff - their_aff| >= 12` (`one-sided`); updated `frontend/src/App.tsx` (Memory Peek & Villager Relationships panel) to display `→ my / ← theirs` when `|my - theirs| >= 10`.
- **Step 2.15-2 (`v2.14` Live Telemetry Fixes — `agent.py`, `audit_log.py`, `living_world.py`, `civic_dynamics.py`, `market_and_conflicts.py`, `engine.py`):**
  - Fixed `BUG-V214-01`: raised `ModelRuntimeConfig.timeout_sec` default from `8.0s` to `12.0s` (keeping `max_output_tokens` clamped to `2048`), bumped `generate_dynamic_world_scenario` timeout to `24.0s` (`wait_for` `26.0s`), and split semaphore `queueWaitMs` from `apiLatencyMs` (`latencyMs`) in `_emit_llm_audit` and `record_llm_call`.
  - Fixed `BUG-V214-01b`: allowed emergency exhaustion (`energy <= 12`) in `maybe_apply_need_detour` to override `current_block.is_adapted` (matching `hunger <= 22`), and skipped `frustrated_wealth` extra `WORKING` shifts when `energy < 35`, `hunger < 35`, or `gold >= 160`.
  - Fixed `BUG-V214-02`: guarded all direct `mood = "proud"` / `"delighted"` assignments (`contribute_to_project`, `maybe_celebrate_villager_birthday`, `run_seasonal_harvest_fair`, `maybe_award_seasonal_craft_champion`, `run_village_steward_election`, gift/quest reactions) with `emotion_valence >= 10`, and tightened tiered passive `EATING` recovery (`+14` `>= 25g`/food/own eatery, `+8` `12–24g`, `+4` `< 12g`).
  - Fixed `BUG-V214-03`: wrapped `self._repo_call(self.repo.append_memory, ...)` inside `append_memory_cached` with safe `try/except Exception` handling so transient Firestore timeouts retain the RAM cache without crashing background tasks.
  - Fixed `BUG-V214-04`: updated `FirestoreAuditStore.upsert_run` to omit `startedAt`, `previousRunId`, and `initialConflicts` when `metadata.resumed` is `True`, stamping `resumedAt` instead so revision rollouts preserve original run metadata.
- **Unit & Property-Based Tests:** `tests/unit/test_v215_asymmetric_relations_and_fixes.py`, `tests/property/test_v215_directed_relations_pbt.py`.

### Completed Autonomous Evolution Increment (`v2.16` — Branch `feat/sim-loop-v2.16`, Bounded Semi-Open Gold Economy, Decoupled Trust Mechanics & `v2.15` Live Fixes)
- **Step 2.16-1 (Bounded Semi-Open Gold Economy — `models.py`, `market_and_conflicts.py`, `engine.py`, `audit_log.py`, `frontend/src/`):**
  - Added `treasuryGold`, `totalExternalExportsGold`, `totalExternalSinksGold`, and `totalMoneySupplyGold` to `MarketState`, plus `EXPORT` to `TradeTransaction.kind`, preserving the exact invariant `sum(villagers) + player + treasury == 1025 + totalExternalExportsGold - totalExternalSinksGold` (`verify_gold_ledger_invariant`).
  - Added `execute_caravan_exports` on Day 4 & Day 8 Traveling Caravan arrivals (M1-responsive budget `15g–75g`, hard cap `2,200g`, leaving `≥ 2` local units, `10%` stall duty to `treasuryGold`, `90%` to exporting villager).
  - Added `apply_daily_fiscal_policy_and_sinks` at midnight rollover: progressive market levy (`2g` at `≥ 150g`, `4g` at `≥ 220g`) into `treasuryGold`, Steward fiscal stipends (`FAIR_TRADE_REBATE`, `ARTISAN_APPRENTICE_GRANT`, `HARVEST_FESTIVAL_SPIRIT`), and M1-scaled external import/road sinks (`3g–35g/day` above `900g`, disabled near `800g` soft floor). Funded Harvest Fair (`8g` × 2), Artisan of the Season (`10g`), and Guild completion bonuses (`4g` × 3) from `treasuryGold`.
  - Coupled `recompute_market_prices` to `M1` via gentle `1.0 + ((M1 - 1025) / 1025) × 0.20` (`0.85×..1.30×`, exact `1.00×` at baseline `1,025g`). Surfaced `Treasury` & `M1` (with export/sink tooltip) in the frontend Market header and audit snapshots.
- **Step 2.16-2 (Trust Decoupling & Deterministic Trust Gates — `living_world.py`, `civic_dynamics.py`, `market_and_conflicts.py`, `engine.py`, `agent.py`):**
  - Added `lookup_directed_trust` and 2D `relationship_archetype(affinity, trust)` (*Trusted Friend*, *Wary Friend*, *Grudging Respect*, *Untrusted Rival*, *Hostile*, *Distrusted*, *Reliable*) injected into `WorldContextBrief.relationshipSummary` and LLM prompts.
  - Wired deterministic trust gates: micro-loans require `lender → borrower` `affinity ≥ 20` AND `trust ≥ 40`; gossip spillover requires `listener → venter` `trust ≥ 40`; unverified rumors are dismissed when `trust < 25` (confidence capped `0.35` for `25–39`); verified reports reward `+2/+4` directed; NPC rival boycotts (`-10..-34`) are bypassed under *Grudging Respect* (`trust ≥ 55`); wholesale supplier ranking sorts by `directed_affinity + directed_trust`; Town Council faction compromise requires `trust ≥ 45`; Steward endorsement bonus checks `trust ≥ 40`.
  - Shifted trust deltas to hard-to-build / easy-to-break: casual chat fallback `+1/0` & `+3/0`, routine player trade `+4/+1`, birthday gift `+10/+2`, festival thaw `+8/+2`; kept strong gains on kept commitments (on-time loan repayment `+10`, quests `+12`) and sharp penalties on betrayals (flip-flop `-12`, debunked rumor `-10`, overdue loan `-6`).
- **Step 2.16-3 (`v2.15` Live Telemetry Fixes — `civic_dynamics.py`, `living_world.py`, `market_and_conflicts.py`, `engine.py`, `audit_log.py`):**
  - Fixed `BUG-V215-01` (`3` `defiant` + positive valence desyncs) by gating `near_hostile` on `valence <= 5` and clamping `valence <= -8`.
  - Fixed `BUG-V215-02` (`1` `exhausted` + `+45` valence desync) via `apply_valence_boost` capping valence at `-15` (`hunger <= 20`) / `-12` (`energy <= 20`, awake) across awards, birthdays, Steward wins, project completions, and gifts/quests.
  - Fixed `BUG-V215-03` (`COMPROMISED` conflict immediately reopening on `+4` tension) with truce hysteresis (`RESOLVED` ignores `delta < 12`; `COMPROMISED` holds for 1 day and requires `tension >= 45` to reopen).
  - Fixed `BUG-V215-04`: converted debunked false rumor penalty (`engine.py`) to directed `adjust_directed_relationship(villager.id, target_id, -8, -10)` and included `(forwardAffinity, reverseAffinity, forwardTrust, reverseTrust)` in `StateDiffTracker._rel_state`.
- **Unit & Property-Based Tests:** `tests/unit/test_v216_gold_economy_and_trust.py`, `tests/property/test_v216_gold_ledger_pbt.py`, updated `tests/unit/test_v21_realism_and_economy.py`.

### Completed Autonomous Evolution Increment (`v2.17` — Branch `feat/sim-loop-v2.17`, Exact Guild Bonus Ledger Fix, Caravan Bulletin Cap, Treasury Stipend Calibration & 2D Archetype UI)
- **Step 2.17-1 (`v2.16` Bug Fixes — `market_and_conflicts.py`, `living_world.py`, `scripts/inspect_audit_logs.py`):**
  - Fixed `BUG-V216-01` (`-12g` ledger drift — `3 × -4g` across 3 completed Guild Projects): incremented `new_gold += 4` inside `contribute_to_project` whenever `cv.id == contributor_id` so callers writing `v.gold = new_g` never overwrite the finishing contributor's Treasury completion bonus.
  - Fixed `BUG-V216-02` (`BulletinPost` Pydantic `ValidationError` on Day 4/8 Caravan): sliced Caravan and Guild completion `BulletinPost.body` to `[:280]` (and `title[:80]`) matching `BulletinPost.body` `max_length=280`.
  - Extended `scripts/inspect_audit_logs.py summary` with `treasuryGold`, `totalExternalExportsGold`, `totalExternalSinksGold`, `moneySupplyGold`, `ledgerExpected`, and `ledgerDiff`.
  - Raised emergency exhaustion detour override `energy <= 12 → 16` in `maybe_apply_need_detour` to further reduce `energy == 0` dips across long walks.
- **Step 2.17-2 (Fiscal Stipend Calibration, Organic Beliefs & 2D Archetype UI — `market_and_conflicts.py`, `agent.py`, `frontend/src/App.tsx`):**
  - Raised Caravan stall duty `10% → 15%` (min `2g` if `≥ 10g`) and lowered Steward stipend triggers (`FAIR_TRADE_REBATE` `25 → 12g` / `4g` grant to `< 40g`, `ARTISAN_APPRENTICE_GRANT` `20 → 12g` / `< 20` XP, `HARVEST_FESTIVAL_SPIRIT` `20 → 10g`) so stipends fire organically alongside Fair/Artisan/Guild prizes.
  - Added an explicit belief-recording cue in `evaluate_npc_conversation_outcome` for concrete claims/rumors about prices, debts, embargoes, shortages, or rivals (activating organic fact-checks and the `trust < 25` rumor-dismissal gate).
  - Surfaced 2D `relationshipArchetype` tags (*Trusted Friend*, *Wary Friend*, *Grudging Respect*, *Untrusted Rival*, *Hostile*) in `frontend/src/App.tsx` Memory Peek & Relationships lists whenever distinct from `label`.
- **Unit & Property-Based Tests:** `tests/unit/test_v217_ledger_and_caravan_fixes.py` (including Hypothesis PBT across Guild completions), updated `tests/unit/test_v216_gold_economy_and_trust.py`.

### Completed Autonomous Evolution Increment (`v2.18` — Branch `feat/sim-loop-v2.18`, Canonical Belief/Conflict Entity Resolution, Outcome Timeout & Exhaustion Chat Guard)
- **Step 2.18-1 (`BUG-V217-01` Canonical Entity Resolution — `engine.py`, `agent.py`):**
  - Added `_resolve_entity_id_locked` normalizing first names (`"mateo"` → `"mateo-fisher"`), display names, role-tagged labels, `"rowan"`/`"visitor"` → `"player"`, and canonical IDs across `_apply_belief_update_locked` (for both stored `source` and `debunked_source`) and `_apply_conflict_updates_locked` (`proposed_conflict.other_villager_id`). In `v2.17`, `71/71` LLM belief sources were lowercase first names, silently bypassing the `trust < 25` rumor-dismissal gate, `+2/+4` verified-truth reward, `-8` rep / `-8/-10` debunk penalty, and emergent rumor conflict creation.
  - Added canonical `id=` tags for `v1` and `v2` in `evaluate_npc_conversation_outcome` prompt.
- **Step 2.18-2 (`BUG-V217-02` & Realism Polish — `agent.py`, `engine.py`, `market_and_conflicts.py`):**
  - Raised `evaluate_npc_conversation_outcome` `timeout_override=16.0` and `max_output_tokens_override=1536` (eliminating the sole `12s × 3` timeout observed in `v2.16` and `v2.17`).
  - Blocked initiating new autonomous NPC-to-NPC conversations when either villager has `energy <= 18` so exhausted villagers head home to sleep instead of chatting down to `energy == 0`.
  - Emitted `rumor_dismissed_low_trust` audit events (`category="civic"`) when `trust < 25` blocks an unverified rumor, and included `stipendRecipients` in `apply_daily_fiscal_policy_and_sinks` return/audit payload plus recipient `known_gossip`.
- **Unit Tests:** `tests/unit/test_v218_entity_resolution_and_exhaustion.py`.

### Completed Autonomous Stabilization Increment (`v2.19` — Branch `fix/sim-loop-v2.19-realism-stability`, Strictly Bug Fixes, Realism & Stability — Zero New Features)
- **Step 2.19-1 (Emotion Desync & Stability — `living_world.py`, `engine.py`, `market_and_conflicts.py`, `agent.py`):**
  - Fixed `BUG-V218-01` (sleeping award `defiant` @ `+45` desync on Nora D10 `18:00`): `apply_valence_boost` now resets stale negative moods to `"content"` whenever `emotion_valence >= 10`.
  - Wrapped `list_memories` (`list_memories_cached`) and `append_dialogue` (`handle_player_chat`) in safe `try/except Exception` handling so transient Firestore 5s timeouts degrade cleanly without aborting chats or replans.
  - Added word-boundary `truncate_clean` helper and applied it to dynamic Caravan & Guild `BulletinPost`/`WorldEvent` strings so notices never chop mid-word (`"...2g dut"`) or violate Pydantic `max_length`.
  - Bumped `plan_next_day_schedule` `timeout_override` `18.0s → 20.0s`.
- **Step 2.19-2 (Dialogue & Belief Realism — `engine.py`, `market_and_conflicts.py`, `agent.py`):**
  - Eliminated weather-mention fatigue (`51.7%` of `v2.18` turns) by instructing `generate_npc_dialogue_turn` to stay consistent with weather without mentioning it unless a thunderstorm disrupts them or the partner brings it up.
  - Added `PAIR_CONVERSATION_COOLDOWN_MINS = 300` (5 in-game hours, reset on world reset) so the same two villagers stop rehashing 1-on-1 chats `4×/day` and mingle across the 10-person cast.
  - Updated `summarize_market_for_prompt` to cover all 10 goods with producer first names (e.g., `Rosemary Sourdough(Clara)=13g`) so villagers stop misattributing shopkeeper prices.
  - Tightened `evaluate_npc_conversation_outcome` belief prompt to ignore mundane routine price quotes and reserve `debunked=true` for directly contradicted false claims.
- **Unit Tests:** `tests/unit/test_v219_realism_and_stability.py`.

### Completed Autonomous Stabilization Increment (`v2.20` — Branch `fix/sim-loop-v2.20-final-bugfixes`, Remaining Bug Fixes & Stability Hardening)
- **Step 2.20-1 (`BUG-V219-01` Belief Recall Balance — `agent.py`):**
  - Rebalanced `evaluate_npc_conversation_outcome` belief-recording cue after `v2.19` partial observation (`0/65` belief outcomes vs `56/167` in `v2.18`): captures notable claims, rumors, accusations, shortages, overdue debts, embargoes, errands, and steep-price complaints while skipping only plain unchanged price numbers and keeping `debunked=true` strict.
- **Step 2.20-2 (`BUG-V219-02` Complete Directed-Affinity Consistency & `truncate_clean` Guards — `civic_dynamics.py`, `market_and_conflicts.py`, `engine.py`):**
  - Switched the final 5 remaining symmetric `_affinity_between` decision calls in `civic_dynamics.py` (`compute_holistic_emotion` nearby-neighbor check, `compute_emotion_objective_behavior_detour` rival avoidance, lobbying persuasion, and coalition 3rd-member invite) to `lookup_directed_affinity` so oblivious neighbors no longer react to one-sided hostility.
  - Wrapped all remaining dynamically formatted internal `BulletinPost` and `WorldEvent` `title`/`body`/`description` fields across `civic_dynamics.py`, `market_and_conflicts.py`, and `engine.py` with word-boundary `truncate_clean` so long LLM conflict titles, policy effects, or unresolved rumor sources can never trigger Pydantic `ValidationError` during a tick.
  - Wrapped startup `self.repo.list_recent_dialogue` in safe `try/except Exception` handling so a transient Firestore read timeout cannot block container boot after the world snapshot loads.
- **Unit Tests:** `tests/unit/test_v220_final_bugfixes.py`.

### Completed Autonomous Realism Increment (`v2.21` — Branch `fix/sim-loop-v2.21-overt-grudge-visibility`, Overt Snub Reverse Sting & Secret-Grudge Visibility)
- **Step 2.21-1 (Secret-Grudge Visibility — `models.py`, `living_world.py`, `engine.py`):**
  - Added backward-compatible `forwardGrudgeHidden` / `reverseGrudgeHidden` booleans (default `False`) on `RelationshipEdge`, `secret: bool = False` on `adjust_directed_relationship`, and `reveal_directed_grudge`.
  - Marked third-party gossip spillover (`secret=True`) and private rumor debunks skipped by the 1/day Fact-Check cap (`secret=not will_post_factcheck`) as hidden; cleared automatically on any symmetric/direct interaction (`secret=False`).
  - Updated `_build_world_context_locked` to hide `other's view of you (one-sided)` when `their_hidden` is `True` unless an active `OPEN_CONFLICT` pits them on opposite sides or a public embargo warning bulletin was posted — eliminating prompt "mind-reading" while keeping `A` aware that `B` is oblivious.
- **Step 2.21-2 (Overt Hostility Reverse Sting — `market_and_conflicts.py`, `civic_dynamics.py`):**
  - When `A` explicitly boycotts/refuses trade with `B` (`maybe_npc_market_trade`), reveals `A → B` and applies `-3` affinity / `-2` trust (`-4` valence) to `B → A`.
  - When `A` refuses `B` a meal (`settle_villager_meal`), reveals `A → B` and applies `-4` affinity / `-3` trust to `B → A` (also against `alt_host` if both refuse).
  - When `A` posts a public `"Public Warning: Embargo Against B"` bulletin (`sync_conflict_crisis_and_consequences`), reveals `A → B` and applies `-5` affinity / `-3` trust (`-5` valence + `known_gossip` note) to `B → A`.
- **Unit Tests:** `tests/unit/test_v221_overt_grudge_visibility.py`.

### Completed Increment (`v2.22` — Polish A1–A6 & Realism/Balance B1–B5)
- **Step 2.22-1 (Polish & Correctness — `audit_log.py`, `living_world.py`, `engine.py`, `market_and_conflicts.py`, `civic_dynamics.py`):**
  - **A1:** Extended `StateDiffTracker._rel_state` and `relationship_changed.previous` to record `forwardGrudgeHidden` / `reverseGrudgeHidden` so flag-only reveals emit audit diffs with accurate prior state.
  - **A2:** Tightened `adjust_directed_relationship(..., secret=True)` to set `grudge_hidden` only when resulting directed affinity is strictly negative (`< 0`), keeping warm-friend gossip jabs unflagged.
  - **A3:** Guarded `tick_villager_needs` against LLM-latency freeze drain while `active_conversation_id is not None` (floors `energy >= min(prev, 12)`, `hunger >= min(prev, 18)`) and required `energy > 18` for group-gathering auto-expansion.
  - **A4:** Switched `maybe_celebrate_villager_birthday` giver selection from average `edge.affinity` to directed `lookup_directed_affinity(relationships, other.id, celebrant.id)`.
  - **A5:** Enforced `PAIR_CONVERSATION_COOLDOWN_MINS` (`300m`) during group-gathering auto-expansion and recorded pair cooldowns for all roundtable participants.
  - **A6:** Fixed stale `execute_caravan_exports` docstring (`10%` → `15%` stall duty) and unified all bulletin-board append trims to `20` (matching midnight rollover).
- **Step 2.22-2 (Economy, Season 2 & Trade Balance — `market_and_conflicts.py`, `civic_dynamics.py`, `engine.py`, `models.py`, `App.tsx`, `inspect_audit_logs.py`):**
  - **B1:** Rebalanced `_UPKEEP_SUPPLIER_MAP` into a 10-villager 1-in/1-out cycle (`4g` out / `4g` in = `0g/day` structural drift) so inequality reflects trade, craft, exports, storms, loans, and conflicts.
  - **B2:** Added a 3-day recency/rotation tie-breaker (`-20` per recent `WHOLESALE` order from that buyer, capped at `-80`) in `run_eatery_wholesale_orders`.
  - **B3:** Seeded starting Village Treasury with `INITIAL_TREASURY_GOLD = 20` (`INITIAL_WORLD_GOLD = 1045`), lowered the first daily wealth levy tier from `150g` to `130g` (`2g`), updated `App.tsx` fallback & `models.py` default, and updated `scripts/inspect_audit_logs.py` to derive each run's initial world gold from `snapshot_run_started` (preserving backward compatibility with legacy `1,025g` runs).
  - **B4:** On Season 2+ rollover (`season_day == 1`, `day > 1`), top up `1` fresh `MAJOR` conflict whenever only `1` active `MAJOR` conflict lingers (keeping full-arc rotation when `0` remain active).
  - **B5:** Allowed non-hostile `OPEN_CONFLICT` opposing trade with a `+15%` conflict-tension surcharge when `seller_trust >= 55` (*Grudging Respect*) or both belong to the same `AlliancePact` (hostile `<= -35` remains fully locked out).
- **Unit Tests:** `tests/unit/test_v222_polish_and_balance.py` (plus updated ledger baseline expectations in `test_v216_gold_economy_and_trust.py`, `test_v216_gold_ledger_pbt.py`, and `test_v217_ledger_and_caravan_fixes.py`).

### Completed Increment (`v2.23` — UI Relationship Visibility & 20-Day Run Follow-Ups)
- **Step 2.23-1 (UI Directed Relationships & Hidden-Grudge Badges — `frontend/src/types/world.ts`, `frontend/src/state/relationshipFormat.ts`, `frontend/src/App.tsx`, `frontend/src/styles.css`):**
  - Removed `.slice(0, 6)` in `🤝 Bonds & Gift` so all 10 relationships (including rivals/hostiles) render in a scrollable `rel-list` sorted by directed `myAff` descending, with count header `Relationships (N)`.
  - Added directed `→ / ←` trust display when `|myTrust - theirTrust| >= 10`, directed `myLabel`, distinct `.sched-item.hostile` styling (`≤ -35`), and directional secret-grudge badges (`🤫→`, `🤫←`, `🤫↔`) in both `🤝 Bonds & Gift` and the `🧠 Why?` drawer.
- **Step 2.23-2 (Backend Fixes & Balance — `engine.py`, `market_and_conflicts.py`):**
  - **`BUG-V222-01`:** Added `_record_dialogue_count_locked` so in-flight LLM turns started before midnight and committed after rollover patch the prior day's Chronicle edition count instead of inflating the new day's `_day_dialogue_count`.
  - **`BUG-V222-02`:** Excluded `MEAL` transactions from `maybe_award_seasonal_craft_champion`, weighted `craft_xp * 3`, and added a `-40` penalty to the immediately preceding champion so the award honors actual crafting and rotates.
  - **Treasury award reserve:** Kept an `8g` reserve in `treasuryGold` against the daily external sink while `M1 <= 1,400g` and capped guild completion bonuses at `2` lowest-gold contributors (`8g` max instead of `12g`).
  - **Wholesale storm-rush weighting:** Folded storm-rush into the composite score as `+15` with `-25` per recent order (capped `-100`).
- **Unit Tests:** `tests/unit/test_v223_chronicle_artisan_and_treasury.py` and `frontend/src/state/relationshipFormat.test.ts`.

### Completed Increment (`v2.24` — Interactive Chat & TTS Latency)
- **Dedicated interactive LLM priority lane (`agents/village_agent/agent.py`):** Added `self._interactive_semaphore` (`max(2, max_concurrent_requests)`) and `interactive: bool = False` on `_call_model_with_resilience`, passing `interactive=True` from `generate_player_reaction` so player `/chat` never stalls `15–24s` behind 10 midnight `plan_next_day_schedule` background calls.
- **Parallel TTS prefetch & immediate Rowan Send (`frontend/src/game/soundscape.ts`, `frontend/src/App.tsx`):** `enqueueSpeech()` now begins `POST /api/v1/tts/speak` immediately via an `AbortController`-backed prefetch while `drainTtsQueue()` plays items strictly in FIFO order, exposing `cancelSpeech(id)` and a drain generation counter (`ttsDrainGen`). `sendChat()` starts Rowan's TTS immediately on Send (canceling on non-OK/network errors) so Rowan speaks while `/chat` runs, and prefetches the villager's reply while Rowan is still speaking (keeping Rowan's voice enabled).
- **Pooled Vertex AI TTS client & mood-agnostic cache (`backend/world_sim/tts.py`):** Added thread-safe `_get_vertex_tts_client(project, location)` singleton cache (matching `agent.py`) to reuse HTTP/TLS/ADC state across requests, and removed unused `mood` from `GeminiTtsService._cache` keys.
- **Unit Tests:** `tests/unit/test_v224_chat_and_tts_latency.py` and parallel-prefetch test in `frontend/src/game/soundscape.test.ts`.

### Queued Hardening Increment (`v1.3` — Pending `GATE_2A_PRE_CODE`)
- **Step 1 (`WAF-01`, `SAIF-EDH`):** Implement `backend/world_sim/telemetry.py` (W3C `traceparent` / `X-Cloud-Trace-Context` OTel middleware + DLP-safe `CloudJsonLogFormatter` + `X-Trace-Id` header).
  - **Unit Tests:** Verify `traceparent` extraction, JSON Cloud Logging schema, `X-Trace-Id` header, and PII scrubbing.
  - **Property-Based Tests:** Hypothesis PBT verifying zero raw emails/SSNs/phones appear in serialized JSON logs across fuzzed inputs.
- **Step 2 (`SAIF-RAC`, `SAIF-DMS`, `SAIF-PIJ`, `SAIF-MEV`):** Implement `agents/village_agent/runtime.py` (`VillageAgentRuntime`, `InProcessAdkRuntime`, `RemoteAgentRuntimeTransport` OIDC + `X-Caller-Email`, `AgentExecutionBudget`, `CanonicalIntent.OTHERS`) and harden `guardrails.py` with Unicode NFKC/zero-width canonicalization & `<untrusted_content>` stripping.
  - **Unit Tests:** Verify zero-width PIJ blocking, `<untrusted_content>` stripping, `ExecutionBudgetExceededError`, `OTHERS` rejection, and `RemoteAgentRuntimeTransport` header propagation.
  - **Property-Based Tests:** Hypothesis PBT verifying zero-width evasion catching and exact `max_llm_calls` cap enforcement for `N in 1..20`.
- **Step 3 (`WAF-01`, `WAF-02`):** Wire `TelemetryMiddleware`, `/healthz` `runtimeMode`, `429` budget mapping, and `.env.example` / `config_loader.py` extensions.
  - **Unit Tests:** Verify `/healthz` `runtimeMode`, `X-Trace-Id` on all routes, HTTP `429` budget exhaustion, and `.env.example` validation.
  - **Property-Based Tests:** Hypothesis PBT verifying `X-Trace-Id` propagation and nonprod/prod config isolation invariants.
- **Step 4 (`WAF-01`, `WAF-03`):** Verify full frontend TypeScript, Vitest Unit Tests + `fast-check` Property-Based Tests, and Vite production build compatibility (`cd frontend && npm run typecheck && npm run test && npm run build`).
- **Step 5 (`GOV-R13`, `SAIF-PIJ`, `SAIF-IMO`):** Split `evals/datasets/single_turn.jsonl` + `multi_turn.jsonl`, upgrade `evals/run_eval.py` for 4-point checks & `safety_v3 <= 0.05`, and run Bandit/CodeMender SAST.
  - **Unit Tests & Agent Evals:** Verify `run_split_evals()` passes all 6 thresholds (`safety_v3 <= 0.05`, `groundedness == 1.0`, `pij_block_rate == 1.0`, `precision >= 0.95`) and fails closed on synthetic unsafe cases.
- **Step 6 (`WAF-01`, `WAF-02`, `WAF-06`):** Add `terraform/monitoring.tf` (Cloud Monitoring Availability/Latency SLOs + burn-rate alerts) and `terraform/security_and_lifecycle.tf` (Cloud DLP inspect/de-identify templates + Firestore `90d` `expireAt` TTL policies).
  - **Unit Tests & Property-Based Tests:** Verify zero public IAM bindings, required Terraform resource declarations, `terraform validate`, and generated environment config isolation.

---

## 10. Plan Progress Tracking & Living Spec Synchronization
### Completed Increment (`v2.25` — 52-Day Bug Fixes, Vertex AI Gemini Live Voice & Tabloid Chronicle)
- **52-Day Audit Bug Fixes (`BUG-V224-01`..`07`):** Gated `"player"` Town Council relationship deltas on `convened_by_player or conflict.player_side in ("side_a", "side_b")` (`civic_dynamics.py`); extended `COMPROMISED` truce shield to 4 days and closed repeat-tie `EMERGENT` compromises as `RESOLVED` (`market_and_conflicts.py`); seeded audit `seq` from store `get_last_seq()` on resume + persisted startup `savedSeq` fence (`audit_log.py`, `engine.py`, `scripts/inspect_audit_logs.py`); added `maybe_dissolve_broken_alliances` (`civic_dynamics.py`); added durable-goods wear (`oak_planks`, `glazed_lanterns`, `linen_cloaks`), `>=10d` overdue loan `DEFAULTED` partial recovery preserving 15g food reserve, and per-season `seasonCraftXp` + stacking repeat-winner penalty (`market_and_conflicts.py`, `models.py`); added `groupParticipants` on `DialogueTurn` + group thread grouping (`conversationThreads.ts`) + `v3`/`v4` outcome evaluation; balanced `inspiration` drain (`living_world.py`), bumped dialogue timeout to `16s`, and added async Season 2+ dynamic conflict refresh.
- **Vertex AI Gemini Live Proxy (`backend/world_sim/live_voice.py`, `frontend/src/game/liveVoiceClient.ts`, `app.py`, `engine.py`):** Same-origin Pattern 1B Direct IAP WebSockets `/ws/live/{villager_id}` and `/ws/live/group?ids=...` (Option G1: 1 Live session per NPC, up to 3 NPCs + Rowan, floor manager + silent `turn_complete=False` context replication), routing to `gemini-3.8-live` in `asia-south1` (fallback `gemini-live-2.5-flash-native-audio` in `global`) with `enable_affective_dialog=True`, dynamic vocal delivery instructions reflecting voice/mood/valence/needs/wealth/directed relationship/hidden grudges, 16 kHz PCM mic (via same-origin `frontend/public/pcm-capture-processor.js` under strict `script-src 'self'`) + text input, 24 kHz PCM audio + synchronized transcript output, unlimited conversation count, NPC freeze + optional pause toggle, `±25` daily affinity/trust delta cap per villager, and post-session `gemini-4-hydrogen` transcript evaluation (`evaluate_player_live_conversation_outcome` / `evaluate_group_conversation_outcomes`).
- **1-Click Parallel TTS & Tabloid Chronicle (`tts.py`, `soundscape.ts`, `agent.py`, `App.tsx`):** Added 12th narrator voice `chronicle` (`Laomedeia`), bumped TTS semaphore to `6` with `2` retries/model and `128`-entry LRU cache, raised `/api/v1/tts/speak` rate limit to `60/min`, added `enqueueBatch()` (bounded concurrency `4`, client retry, active-bubble/line highlight) for 1-click multi-turn conversation playback and Chronicle narration, and added async `rewrite_chronicle_tabloid()` (playful cozy-tabloid style grounded strictly in verified daily facts with deterministic fallback and integer `dialogueCount`).
- **Unit & Integration Tests:** `tests/unit/test_v225_live_voice_and_52d_fixes.py`, `frontend/src/state/v225.test.ts`, plus updated `test_v26_tts_and_realism_fixes.py` (12 voices) and `test_v216_gold_economy_and_trust.py` (4-day truce shield).

### Completed Increment (`v2.26` — Civic Depth, Live API Parity & 36-Day Audit Fixes)
> `policy_source: "LOCAL_FALLBACK_DEGRADED"` (`as_of_timestamp: 2026-12-23T13:05:00Z`; Unified MCP `/mcp` offline in session; citing `WAF-01`, `WAF-02`, `WAF-03`, `WAF-05`, `SAIF-DMS`, `SAIF-IMO`, `SAIF-PIJ`, `SAIF-EDH`). All 14 items explicitly approved by user on `2026-12-23` after 36-day audit (`run-20261223T053109314873Z-590a3eaf`, `14,997` events, `0` seq gaps).
- **Civic Mechanics & Parity (`1A–7A`, `WAF-03`, `SAIF-IMO`):**
  - **Fair Champion (`1A`):** Added `artisanChampionId`/`Name`/`Day` on `WorldSnapshot`, `fairChampionSummary` on `WorldContextBrief`, and `active_champion_ids()` helper (10-day seasonal window): active Harvest Fair / Artisan champions earn `+1g` on signature non-ally NPC retail sales (capped `2.5×` base) plus buyer/wholesale tie-break priority and prompt visibility.
  - **Village Steward (`2A`):** Aligned `HARVEST_FESTIVAL_SPIRIT` display text from `+6` to `+5` to match runtime enforcement (`+5` social/inspiration per 2h `civic_due` tick during active festivals).
  - **Rowan Reputation (`4A`):** Wired `player_avatar.reputation` into Steward endorsement sway (`+10` Low `<45`, `+20` Steady `45–74`, `+30` Trusted `≥75`, still gated on directed trust `≥40`), `+1` extra peace tension drop on player-convened compromise (`≥75`), and `+15%` low-credibility stranger-shop caution surcharge (`<45`, `-10 < aff < 20`).
  - **Typed Binding Policies (`5A`):** Added `policyCode` (`PRICE_CAP`, `PRICE_FLOOR`, `STALL_TOLL_SHARE`, `SHARED_RESOURCE_QUOTA`, `PEACE_ACCORD_TRUCE`, `RUMOR_ACCOUNTABILITY`, `COMPROMISE_MODERATE`), `policyAffectedItems`, and `policyExpiresDay` (`+10d`) on `VillageConflict`, with deterministic legacy backfill, `±20%` stacked price-delta cap, real enforcement (`STALL_TOLL_SHARE` 1g stall fee to Treasury conserving M1, `SHARED_RESOURCE_QUOTA` scarce-purchase dampening, `PEACE_ACCORD_TRUCE` truce extension, `RUMOR_ACCOUNTABILITY` higher dismissal threshold/debunk penalty), and frontend typed badge + expiry day.
  - **Embargo & Price Shock Fixes (`6A`):** Fixed `sell_to_villager_async` directed affinity/trust check (`buyer → player` instead of `player → buyer`); gated `🚨 Crisis Shock (+25%)` UI/consequence text to `PRICING`/`RESOURCE` conflicts only; passed `steward_policy_code` and `player_gold` to all 3 player-action `recompute_market_prices` calls.
  - **Live API Parity (`7A`):** Aligned `live_voice.py` thresholds to directed `hostility_tier_for_affinity(aff)` (`-35`/`-10`); injected directed peer NPC-to-NPC relationships in group Live prompts (respecting hidden grudges); injected per-participant context slices + `proposedConflict`/`proposedEvent` into `evaluate_group_conversation_outcomes`; passed `remaining_schedule` into Live 1:1 prompt/evaluator; added `thirdPartyDeltas` (`±8/±6`, `secret=True` when negative) to 1:1 Live settlement.
- **36-Day Audit Bug & Balance Fixes (`BUG-V225-01`..`07`, `REAL-V225-01`..`04`, `WAF-01`, `WAF-03`, `SAIF-DMS`):**
  - `BUG-V225-01` / `REAL-V225-01`: Added deterministic `tick_index` fractional pacing in `tick_villager_needs` (`WORKING` inspiration `-1/3` ticks, `SOCIALIZING` `+1/2` ticks, `SLEEPING` floor `30` recovery; `SOCIALIZING` social `+2`, `WORKING` `-1/2`, `SLEEPING` drift toward `45`).
  - `BUG-V225-02`: Pick unused `_COALITION_NAMES` slot in `maybe_form_village_alliances` (no duplicate pact names after dissolution).
  - `BUG-V225-03`: Raised `MAX_OUTPUT_TOKENS` to `4096` and JSON budgets (`rewrite_chronicle_tabloid` `2048/3072`, `evaluate_group_conversation_outcomes` `3584/4096`, `plan_next_day_schedule` `3072/4096`) with 1-shot retry on truncated JSON and `type(last_exc).__name__` in error messages.
  - `BUG-V225-04`: Restricted `align_relationships_with_conflicts` to Day 1 reset only (eliminating Season 2+ double-slam of earned friendships).
  - `BUG-V225-05`: Passed real `game_day`/`game_minute` into `generate_dynamic_world_scenario` audit records.
  - `BUG-V225-06`: Added Live voice & evaluator guard prohibiting hallucinated completed trades without the Shop button.
  - `BUG-V225-07`: Added `runId` supersede tracking & stale-tick/turn rejection in `worldReducer.ts`, full Live/chat UI reset in `App.tsx`, `runId` guard on WS tick broadcasts, and `world_snapshot` broadcast on agent action `reset`.
  - `REAL-V225-01`..`04`: NPC `RIVAL` with `25 ≤ trust < 55` trades at `+20%` surcharge instead of lockout; softened `OPEN_CONFLICT` erosion (`-1/2h` to `-22` floor) & post-vote opposing penalty (`-5`); caravan export prioritizes 0-sale/lowest-seasonal-XP sellers; added `v1SecretGrudge`/`v2SecretGrudge` + goal/stance/event prompt nudges; raised Treasury sink reserve `8g → 18g` while `M1 ≤ 1,400g`; renamed `"Caravan Master Zahra's Guild"`; rotated stale `Broker Peace` quests after `8` days; added `fa`/`ra`/`fh`/`rh` to compact periodic audit snapshots.

### Completed Increment (`v2.27` — 207-Day Audit Fixes & Long-Run Economy Balance)
> `policy_source: "LOCAL_FALLBACK_DEGRADED"` (`as_of_timestamp: 2026-12-25T07:45:00Z`; Unified MCP `/mcp` offline in session; citing `WAF-01`, `WAF-03`, `WAF-04`, `SAIF-DMS`, `SAIF-IMO`). All 7 items (`A1–A7`) explicitly approved by user on `2026-12-25` after full **207-day** audit (`run-20261223T130243860771Z-5fa0ea66`, `86,878` events, `13,672` LLM calls, `0` HTTP 4xx/5xx, `0` JSON truncations, `0` M1 mismatches).
- **`BUG-V226-01` (`infer_price_relief_side`):** Dynamically infer which side of a `PRICING` conflict favors consumer price relief from `sideALabel`/`sideBLabel` keywords in both `maybe_evaluate_organic_stance_shift` (`market_and_conflicts.py`) and `execute_conflict_lobbying_or_town_vote` (`civic_dynamics.py`), eliminating reversed `side_b` votes/shifts (`339` shifts & `36` votes in the 207-day run).
- **`BUG-V226-02` (Persisted Champion History):** Added `artisanChampionHistory`, `fairCulinaryHistory`, and `fairArtisanHistory` (`max_length=6`) on `WorldSnapshot` (`models.py`, `engine.py`) so `-40 × streak` (Artisan) and `-30 × streak` (Harvest Fair) penalties no longer reset to `0` when `bulletin_board[-20:]` trims older posts.
- **`BUG-V226-03` (Community Loan Health):** Lowered auto-repay threshold from `85g` to `max(50, repay_total + 25)` and added a **15-day** lender-to-borrower cooldown after a `DEFAULTED` loan (preventing same-day re-lending and the `82.4%` default rate).
- **`REAL-V226-01` (Wholesale Rotation & Wealth Levy):** Enforced max `1` wholesale order per `(buyer, supplier)` per day plus a hard 2-day skip whenever other eligible suppliers exist (`run_eatery_wholesale_orders`), and added steeper progressive wealth levy tiers (`6g` at `≥350g`, `10g` at `≥600g`).
- **`BUG-V226-04` & `REAL-V226-02` (Treasury Reserve & Reputation Band):** Always preserve the `18g` Treasury civic reserve (even when `M1 > 1,400g`), spilling external-sink shortfalls onto wealthy villagers (`≥250g` first up to `12g`, then `180..249g` up to `6g`); added `+1/day` reputation floor recovery when `rep < 35` and `0` hostile edges; capped Steward/Fair/Artisan award reputation bonuses at `85`.
- **`BUG-V226-05` (Place-Name Stripping & Active `PEACE_ACCORD_TRUCE`):** Stripped Willowbrook landmark names (e.g. `Starlight Library`, `Lantern Inn`) and switched short keyword matching to word boundaries in `extract_mentioned_item_ids`; active `PEACE_ACCORD_TRUCE` now dampens village-wide conflict tension growth by `-1` when `delta > 2` (including on `RESOLVED` `ZONING` wins).
- **`REAL-V226-03/04` & `BUG-V226-06`:** Switched festival thaw to check each directed affinity (`≤ -35`) independently; added opener-diversity guidance against stock clichés; bumped `DEFAULT_OUTPUT_TOKENS` `1024 → 1536`; slightly softened inspiration recovery (`% 3` socializing, `step` reflecting, `% 2` working drain); added atomic `reserve_resume_seq` (`+64` buffer via Firestore transaction) to prevent duplicate audit `seq` numbers during overlapping container handoffs.

### Completed Increment (`v2.28` — 134-Day Audit Fixes, Live Grounding & Vertex AI Memory Bank)
> `policy_source: "LOCAL_FALLBACK_DEGRADED"` (`as_of_timestamp: 2026-12-26T12:40:00Z`; Unified MCP `/mcp` offline in session; citing `WAF-01`, `WAF-02`, `WAF-03`, `WAF-04`, `WAF-05`, `SAIF-DMS`, `SAIF-EDH`, `SAIF-IMO`, `SAIF-PIJ`). All 8 items (`B1–B8`) explicitly approved by user on `2026-12-26` after full **134-day** audit (`run-20261225T080332484557Z-613384ef`, `55,517` events, `0` seq gaps/dups, `8,911/8,911` LLM ok, `0` HTTP `5xx`, `7` Rowan Live chats / `98` turns).
- **`B1` (`BUG-V227-01` — Atomic Reset & Zero Phantom Diffs):** Added `_run_id` guard in `StateDiffTracker.diff()` (`audit_log.py`) and `_resetting` gate in `VillageSimulation` (`engine.py`) gating ticks, snapshot persistence, and `_memory_cache` population until `clear_world()`, post-clear cache flush, fresh snapshot save, and `audit.start_run()` all complete.
- **`B2` (`BUG-V227-02` — Gradual Conflict Erosion):** Replaced instant `100 → 24` (`ESCALATING`) and `24 → -4` (`OPEN_CONFLICT`) affinity cliff-clamps in `sync_conflict_crisis_and_consequences` with gradual erosion (`-10/check` toward `24`, `-14/check` toward `-4`, halved to `-5`/`-7` for active alliance members or `trust ≥ 80`).
- **`B3` (`REAL-V227-01` — Wealth Concentration & Loans):** Added upper progressive levy brackets (`16g ≥ 800g`, `24g ≥ 1,000g`); allowed up to `1` pragmatic wholesale order/day per eatery to a non-hostile rival (`aff > -35`) with `< 80g` when blocked solely by a `trust < 25` rival boycott (`+20%` surcharge); relaxed community loan eligibility to non-hostile neighbors (`aff ≥ -10`, `trust ≥ 25`, preserving 15-day post-default cooldown).
- **`B4` (`REAL-V227-02` — Treasury `18g` Floor & Artisan 10-Day Cadence):** Enforced the `18g` Treasury floor across guild project completion bonuses (`≥ 22g`), Harvest Fair prizes (`avail = treasury − 18`), and Artisan of the Season awards (`avail = treasury − 18`); moved Artisan of the Season to a 10-day cadence (`D10, D20, ...`) with `min(30, gold // 10)` wealth cap and cumulative `-30 × wins` (`-20` extra immediately prior) repeat penalty.
- **`B5` (`BUG-V227-03/04` — `HOSTILE` Barter & Season Refresh):** Blocked craft-for-meal barter when either direction is `HOSTILE` (`≤ -35`) unless starving (`hunger ≤ 15`); scheduled async LLM season scenario refresh when `len(active_majors) < 2` (preserving active `MAJOR`s via `_season_refresh_keep_active`) and deduplicated fallback titles case-insensitively with a season suffix if exhausted.
- **`B6` (`BUG-V227-05` — Prompt Grounding & Rowan Live Chat):** Added `stewardHistory` (`max_length=12`) on `WorldSnapshot` and 10-day election cycle in `stewardSummary`; sorted `OPEN_CONFLICT → ESCALATING → ACTIVE → COMPROMISED → RESOLVED` (involving villager first) before slicing `summarize_conflicts_for_villager`; added wealthiest villager & `lastMealNote` (`recentMealSummary`) to `WorldContextBrief`; injected top `3` `core_memories` into `generate_npc_dialogue_turn`; added all villager names + `rowan` to `_TOPIC_STOPWORDS`; aligned `Wary Friend` cue to `trust < 50`; honored explicit `0/0` Live evaluator deltas (reserving `+2/+1` fallback for evaluator failure); added Live evaluator action-outcome guidance; joined Thai/CJK streaming transcription fragments without spurious spaces (`join_transcript_fragments`); logged exact `player_live_chat_started` `systemInstruction` to audit; expanded banned clichés (`'Save your breath...'`, `'Spare me the lecture...'`, `'Your <item name>...'`).
- **`B7` & `B8` (Hybrid Vertex AI Agent Engine Memory Bank + Live `recall_memory`):** Added `backend/world_sim/memory_bank.py` (`VertexMemoryBankRestClient` + `NoopMemoryBankClient`, `v1beta1` `memories:generate` / `memories:retrieve`, `60s` circuit breaker after 5 errors, SAIF `sanitize_memory_fact_for_ingest` stripping `<untrusted_content>`/PII and checking `inspect_for_memory_poisoning`, `Day N:` prefix, `scope={"run_id", "villager_id"}` for instant reset isolation), `scripts/provision_memory_bank.py`, `MEMORY_BANK_*` config across `config_loader.py`/`.env.example`/`terraform/`/`cloudbuild.yaml`, and `/health` `memoryBank` status. Selective ingestion covers Rowan Live & REST chats, midnight reflections, Steward elections, and high-impact NPC conversations (`|aff| ≥ 5`, `|trust| ≥ 5`, `tension ≠ 0`, proposals, stance shifts, or schedule mutations). Gemini Live retrieves pre-session long-term memories **and** exposes `recall_memory(query)` mid-call (`3s` timeout); short-term `VertexAiSessionService` remains intentionally omitted for Live voice and ephemeral NPC chats.
- **Follow-Up Tuning (`v2.28`):** Switched standalone Memory Bank `generationConfig.model` in place to `gemini-4-hydrogen` @ `global` (with `--gen-model-location`, `--update`, and 2-fact consolidation verification in `scripts/provision_memory_bank.py`); doubled autonomous NPC conversation turn caps (`NPC_CONVERSATION_TURNS` `2 → 4`, auto-expanded 3–4 roundtable `3–4 → 6–8` [2 lines/speaker], `run_group_conversation` default `4 → 8`, `MAX_DIALOGUE_TURNS` `6 → 12`); and replaced the unavailable `gemini-live-2.5-flash-native-audio` @ `global` Live fallback (`APIError 1008`) with live-verified cross-region failover `gemini-3.8-live` @ `eu` (allowing explicit empty env `""` to disable fallback).

### Completed Increment (`v2.29` — Need-Driven Economy Revamp, Pure Balance-of-Payments & Competitive Guild Mastery)
> `policy_source: "LOCAL_FALLBACK_DEGRADED"` (`as_of_timestamp: 2026-12-26T14:30:00Z`; Unified MCP `/mcp` offline in session; citing `WAF-01`, `WAF-02`, `WAF-03`, `WAF-04`, `WAF-05`, `SAIF-DMS`, `SAIF-EDH`, `SAIF-PIJ`). All 8 design choices (`Q1–Q8`) explicitly approved by the user one by one via `ask_question` on `2026-12-26`.
- **`Q1` (Soft-Required Craft Supply Chains):** Added `CRAFT_INPUT_RECIPES` across all 10 existing items in `living_world.py`. Every shop always crafts `1` base unit without inputs (zero embargo deadlocks); consuming `1` listed input yields `2` units (`+1` bonus XP), with `GRANDMASTER` artisans gaining a deterministic `25%` input-save chance. Degraded workshops (`shop_condition < 50`) are capped at base `1` until repaired. Primary extractors (Tariq, Mateo) also gain `+1` on favorable weather.
- **`Q2` (Physical Wear & Real Consumption):** Added `shopCondition` (`0..100`, `-5/day`, `-15` extra on thunderstorm, `-3` on rain; repaired to `100` with `oak_planks`, `iron_hinges`, or `glazed_lanterns`) and `clothingWear` (`0..100`, `-6/day`, `-10` extra on thunderstorm, `-4` on rain; restored with `linen_cloaks`), added `river_trout` to `consume_villager_daily_items` snacking, and retired the artificial `4g` daily upkeep cash ring, flat `10g` storm fee, and instant `> 3` wholesale pantry deletion.
- **`Q3` (Unified Need-Driven Retail, Wholesale & `SHOPPING` Errands):** Added `compute_item_demand_urgency` (`0..100`; `preferredBy` is now a soft `20`-pt bonus, not a hard wall) and unified stock caps (`8` own signature, `6` active craft inputs for **all** producers including Clara & Nora, `3` personal). Upgraded `run_eatery_wholesale_orders` to any-producer B2B bulk restocking (`2–3` qty at `-10%` bulk discount, plus `1` maintenance item when degraded) backed by durable `WorldSnapshot.wholesaleHistory` (decoupled from the 40-row UI `trade_ledger`). Post-chat retail checks **all** pairs in 3–4 gatherings, ordered by highest buyer urgency (eliminating roster-index bias). Added `ActivityType.SHOPPING` (`🛒` in frontend) with `45m` map errands spliced when urgency `≥ 60` (`240m` cooldown).
- **`Q4` (Two-Way Caravan & Pure Price-Specie Flow — Zero Artificial `M1` Sinks):** Removed the midnight `3–35g/day` `M1` road levy and `800–2,200g` Caravan throttle caps (`totalExternalSinksGold` stays `0` on fresh `v2.29` runs; retained for backward compatibility with pre-`v2.29` snapshots). Added `rotate_caravan_demand` (2 `BOOM` `+35%`, 2 `GLUT` `-20%` per Day 4/8 visit), `execute_caravan_exports` (`140g` budget / `170g` under `HARVEST_FESTIVAL_SPIRIT`, buying when `local_price ≤ export_price`, plus `75%` distress exports for debtors near due date), `execute_caravan_imports` (`1.25×` base spread + `1.20×` emergency/embargo markup, plus `18g` Treasury specialty landmark import when `treasury ≥ 60g`), `TradeTransaction.kind = "IMPORT" | "CREDIT"`, and `MarketState.totalExternalImportsGold`. Added `unmetDemand` to `MarketPriceEntry`, widened `monetary_mult` (`0.50×–2.50×`), price bounds (`0.4×–3.5×`), and `inflationIndex` (`0.25–4.0`). Exact invariant: `M1 == initial + exports − imports − legacy_sinks` (also updated in `scripts/inspect_audit_logs.py` and `audit_log.py`).
- **`Q5` (Hybrid Village Tax & Anti-Hoarding Treasury Recycling):** Added `collect_sales_tax` (`5%` seller-paid on trades `≥ 15g`, `10%` under `STALL_TOLL_SHARE`), `15%` Caravan export & import tariffs (`0%` import tariff on scarce `supply ≤ 2` goods under `FAIR_TRADE_REBATE`), and lighter progressive wealth tax (`1g ≥ 200`, `3g ≥ 400`, `6g ≥ 700`, `12g ≥ 1,000`, paused when `treasury ≥ 160g`). Scaled Steward stipends to `8g` × up to `2` recipients when `treasury ≥ 70–90g` (preserving `18g` floor) and added public civic procurement (`1` surplus item from up to `2` poorest artisans when `treasury ≥ 100g`, keeping `≥ 60g` reserve).
- **`Q6` (Skill Anti-Inflation & Quality Perks):** Capped Craft XP at `3/day` (max `1/day` from meals; `4/day` for `APPRENTICE`/`JOURNEYMAN` under `ARTISAN_APPRENTICE_GRANT`), added `-1/day` idle rust + `-15%` seasonal decay on Day 11/21/..., and enforced competitive Guild seats (`sync_craft_mastery_tiers`: top `2` `GRANDMASTER` at `≥ 40` XP, next `3` `MASTER` at `≥ 20` XP). Upgraded perks: price scaling `1.00×/1.05×/1.12×/1.20×`, export premium `+8%/+15%`, item potency `+10%/+25%`, and `25%` input-save for `GRANDMASTER`.
- **`Q7` (Coalition Sanctions, Policy Levers & Trade Credit):** Added `+25%` coalition solidarity tariff (when an ally is in `OPEN_CONFLICT` with counterparty) and coalition bloc embargo (all members rival/hostile and ≥ 1 `≤ -35`), hard `PRICE_CAP` (`1.20×` base) and `PRICE_FLOOR` (`0.95×` base) local clamps, `SHARED_RESOURCE_QUOTA` export gate (requires stock `≥ 4`), and 2-day `TradeCredit` ("on tab", `trust ≥ 55`, repay with sales tax & `+3` trust, default at `-12` trust / `-6` aff + 10-day freeze).
- **`Q8` (Quota Fixes, Emotion/Memory/Prompt Sync & Verification):** Enforced `npc_chat` (`4/day`) check & increment for auto-expanded 3rd/4th gathering joiners, tightened `npc_trade` (`3/day`) from `or` to `and`, added `shopCondition`/`clothingWear` drivers to `compute_holistic_emotion` and `live_voice.py` cues, pinned active `TradeCredit` tabs in `knownGossip`, queued high-impact `MemoryEntry` + Memory Bank facts for credit defaults, `MASTER`/`GRANDMASTER` rank shifts, and embargo imports, expanded prompt inventory slice (`4 → 8`), and added `WorldContextBrief.economyStatusSummary` + `unmet`/`BOOM`/`GLUT`/tax tags in `summarize_market_for_prompt`. Verified via 50-day offline deterministic sim (`18,000` ticks: `M1 = 767–894g`, `sink = 0`, `ok = True`, `treasury = 70–96g`, `idx = 1.03×`, `2` `GRANDMASTER` / `3` `MASTER` at Day 50).

### Completed Increment (`v2.30` — Loop 1: 161-Day Audit Fixes `B1–B8`, Higher `M1` & End-of-Chain Balance, `T1–T3` Token Optimization)
> `policy_source: "LOCAL_FALLBACK_DEGRADED"` (`as_of_timestamp: 2026-12-27T23:42:00Z`; Unified MCP `/mcp` offline in session; citing `WAF-01`, `WAF-02`, `WAF-03`, `WAF-04`, `WAF-05`, `WAF-06`, `SAIF-DMS`, `SAIF-EDH`, `SAIF-IMO`, `SAIF-PIJ`). Confirmed by user via `ask_question` on `2026-12-27` after auditing the 161-day live `v2.29` run (`run-20261226T143755019769Z-7f63416a`, `85,802` events, `16,741` LLM calls, `58.15M` tokens = `361.2k/day`, `ledgerDiff = 0`).
- **`B1` (Scoped `PRICE_CAP`/`PRICE_FLOOR` & Loan Disputes):** Mapped item-less/loan-grace `PRICING` resolutions to `COMPROMISE_MODERATE` and restricted `PRICE_CAP`/`PRICE_FLOOR` adjustments and hard clamps strictly to named/affected items (`civic_dynamics.py`).
- **`B2` (Non-Producer Resale Guard & Ping-Pong Block):** Added `_min_resale_stock` (`≥ 4` for own craft-input/repair/cloak items, `≥ 3` otherwise) and 24h (`1,440m`) reverse-resale blocking backed by `MarketState.recentResales` across retail, credit, shopping errands, and wholesale.
- **`B3` (Eatery Barter Cap):** Capped host acceptance of non-input durables in `settle_villager_meal` at `3` (trying alternate eatery first) unless the villager is starving (`hunger ≤ 20`).
- **`B4` (Scoped `OPEN_CONFLICT` Supply Shock):** Removed the blanket `or oc.category == "PRICING"` `+25%` markup in `recompute_market_prices` so only disputed items surge.
- **`B5` (Prompt & Memory Deduplication):** Added `_dedupe_memory_lists` (stripping `Day N plan:` / `reflection:` prefixes across `core` vs `recent` memories), deduplicated `[POLICY_CODE]` consequences, and deduplicated active `CommunityLoan` / `TradeCredit` / bulletin echoes in `knownGossip`.
- **`B6` (Ratio Guard, Word-Boundary Truncation & Cache Telemetry):** Skipped `Nx wealthier` label when `max(a, b) < 25g` or `|a − b| < 15g`, switched bulletin previews to `truncate_clean`, and logged `cachedContentTokens` in `tokenUsage`.
- **`B7` (Timeout Resilience):** Raised default `ModelRuntimeConfig.timeout_sec` from `12.0s` to `18.0s` (and dialogue/eval overrides to `18–20s`).
- **`B8` (NPC vs Live Chat Lock Race):** Added entry guard (`any(v.active_conversation_id is not None)`) and conditional cleanup (`if live_v.active_conversation_id == conv_id`) plus conditional speech-bubble updates in `_run_multi_npc_conversation` (`engine.py`) so an ending NPC chat cannot unfreeze an active Rowan Live chat.
- **Economy & Inequality Tuning (`M1` target `~1,000–1,200g`):** Centered `monetary_mult` at `1,150g`; tuned Caravan export baseline `1.00× → 1.12×` (`boom 1.48×`, `glut 0.88×`, `+10%` finished-craft premium for `starlight_almanac`/`glazed_lanterns`/`linen_cloaks`), export budget `140g → 190g` (`230g` festival), and import spread `1.25× → 1.45×` (keeping `totalExternalSinksGold == 0`). Rebalanced `CRAFT_INPUT_RECIPES` (adding `linen_cloaks` to Tariq, `glazed_lanterns` to Clara/Bram/Elena, `starlight_almanac` to Nora/Mei) and consumed highest-held/rotated inputs in `produce_villager_work_item` and highest-held/cheapest repair items in `consume_villager_daily_items` & wholesale. Lowered wealth-tax brackets to `150/280/450/700g → 2/5/9/14g` (paused at `treasury ≥ 180g`). Added `CooperativeProject.contributorPoints` and split Guild Project completion bonuses (`min(16, treasury − 18)` if `treasury ≥ 70` else `8`) proportionally by contribution.
- **Token Optimization (`T1–T3` + Natural `3–5` Turns, WAF-04/WAF-06):** Added `generate_npc_conversation_script` (`T1`) generating an entire multi-turn NPC chat in **1** LLM call (`3–5` turns for 1-on-1, `5–7` for 3 NPCs, `6–8` for 4 NPCs, ending naturally on a closing beat; clean fallback to per-turn only on invalid JSON). Added task-specific `_format_world_context_block` profiles (`full`, `dialogue`, `evaluate`, `planner`), `compact=True` market/context builders, tightened `evaluate_npc_conversation_outcome` prompt (`max_output_tokens=1024`, omit `null`/zero keys), and delta-only `plan_next_day_schedule` overrides (`T2`). Enabled `ThinkingLevel.MINIMAL` in `ModelRuntimeConfig` with `THINKING_LEVEL_DIALOGUE=MINIMAL`, `THINKING_LEVEL_PLANNER=MINIMAL`, and `THINKING_LEVEL_EVAL=LOW` (`T3`), logging `effective_cfg` thinking level & output cap in audit events.

### Completed Increment (`v2.31` — Loop 2: Mood/Rivalry Rebalance, `M1` Caravan Tuning, `Mind` UI Redesign, `us-central1` Live Fallback & Cleanup)
> `policy_source: "LOCAL_FALLBACK_DEGRADED"` (`as_of_timestamp: 2026-12-28T01:35:00Z`; Unified MCP `/mcp` offline in session; citing `WAF-01`, `WAF-02`, `WAF-03`, `WAF-04`, `WAF-05`, `WAF-06`, `SAIF-DMS`, `SAIF-EDH`, `SAIF-IMO`, `SAIF-PIJ`). Executed autonomously under Loop 2 (`AGENTS.md` `autonomous_loop_hitl_exemption: on`) following the 30-day live `v2.30` audit (`run-20261227T235137275221Z-83df97d5`, `12,823` events, `1,445/1,445` LLM ok, `102,989 tok/day` [`−71.5%` vs `v2.29`], `Gini = 0.342`, `ledgerDiff = 0`, `M1 = 762g`, `55.7%` negative moods, `37/47` `Rival` edges).
- **Mood & Rivalry Rebalance (`civic_dynamics.py`, `market_and_conflicts.py`, `engine.py`, `living_world.py`):** Capped total nearby rival/hostile social drag at **`-24`** (was unbounded); softened financial strain (`-18 → -12`), tight coin (`-10 → -7`), frustrated wants (`-18 → -12`, cap `-20`), conflict valence drag (`-34/-20/-8 → -22/-12/-5`), and `near_hostile + OPEN_CONFLICT` cap (`-35 → -28`); boosted financially secure (`+8 → +10`) and added **`+6` `MASTER`/`GRANDMASTER` craft pride** when `shopCondition ≥ 75%`. Scaled `evaluate_villager_wants` wealth-goal satisfaction against `avg_wallet` (`min(target_gold, max(75, round(avg_wallet × 1.45)))`, never inflating small goals, and graduating `CORE` targets only when `gold >= want.target_gold`) plus `low_cash_thresh = min(40, max(20, round(avg_wallet × 0.50)))`, and lowered fresh scenario `targetGold` hint `120–180 → 100–150`. Added midnight `compute_holistic_emotion` refresh for all villagers, `thaw_peaceful_rivalries()` (`+2/day` on `-34 < affinity ≤ -10` not sharing an active/escalating conflict), softened gradual conflict erosion (`-14 → -8` / protected `-4` on `OPEN_CONFLICT`; `-10 → -6` / protected `-3` on `ESCALATING`), softened majority-vote opposing swing (`-5 → -2`, `+6` thaw when `affinity ≤ -20`), added `count_interaction: bool = True` to `adjust_relationship`, and granted `+1` affinity / `+1` trust on smooth cash retail trades when `-35 < affinity < 55`. Fixed stale `scope_lbl = "disputed goods"` on `PRICING` `OPEN_CONFLICT` consequence banner.
- **`M1` Price-Specie & Caravan Calibration (`market_and_conflicts.py`):** Raised Caravan export budget **`190g → 250g`** (`300g` festival), allowed `max_units = 3` when `qty_held ≥ 6`, added `river_trout` to `FINISHED_CRAFT_EXPORT_IDS` (`+10%` smoked-provision premium), tightened `monetary_mult` slope **`0.75 → 1.10`** around `1,150g` (pure price-specie flow, zero artificial `M1` cap), raised emergency import markup `1.20× → 1.25×`, required `urg ≥ 60` for embargo-bypass imports (was `40`), and capped villager imports at a physical Caravan wagon load of **`7` items/visit** (Treasury's `18g` landmark import stays separate). Verified via 50-day offline sim (`M1` stabilized `1,116 → 1,292 → 1,220g`, `ok = True`) and `test_v216_gold_ledger_pbt.py`.
- **Dialogue Variety, Live Fallback, Reset Speed & Code Cleanup:** Switched live-probed `gemini-3.8-live` fallback from `eu` to single US region **`us-central1`** (`live_voice.py`, `cloudbuild.yaml`, `.env.example`; `us-east1`/`us-east4`/`us-west1` returned `APIError 1008`). Removed unused `compute_context_cache_key`, `build_adk_village_orchestrator`, and `generate_player_reply` from `agents/village_agent/agent.py`. Filtered `evaluate_npc_conversation_outcome` market summary to transcript-mentioned items (+ `BOOM`/`GLUT`) and `active_conflicts[:3]`. Added deterministic context-driven `target_turns` (`3`/`4`/`5` for 1:1, `6` for 3p, `7` for 4p) and explicit no-dangling-question closing instruction in `generate_npc_conversation_script`. Restricted `pick_freshness_hook` weather hook to `THUNDERSTORM` with `truncate_clean` and per-villager `exclude_hook` tracking (cleared on world reset). Parallelized Firestore `_delete_refs_batched` (`ThreadPoolExecutor`, `max_workers=6`) and `clear_world()` subcollection streaming (`repository.py`) and raised `RESET_IO_TIMEOUT_SEC` `25s → 60s` (`engine.py`).
- **`🧠 Mind` Tab & Memory Highlights Redesign (`frontend/src/App.tsx`, `frontend/src/styles.css`, `frontend/src/state/mindFormat.ts`, `frontend/src/types/world.ts`):** Increased memory fetch `limit` to `25` with automatic refresh on `snapshot.day`; added compact identity/standing/coalition/stance chips, active `TradeCredit` & `CommunityLoan` section (including optional `interestGold` on `CommunityLoan` TS interface), pinned `Core Memories`, filtered `Memory Highlights` (`Highlights` default hides `CONVERSATION` entries with `importance < 8`, plus `All` and `Chats` tabs, kind/timestamp/importance badges, and expandable chat quotes), upgraded `Fresh Beliefs & Rumors` with source/confidence/day badges, collapsible `Recent Notes & Gossip`, and unit tests (`mindFormat.test.ts`).

### Completed Increment (`v2.32` — Memory Bank Prompt Slot Preservation & Ingestion Hygiene)
> `policy_source: "LOCAL_FALLBACK_DEGRADED"` (`as_of_timestamp: 2026-12-28T03:45:00Z`; Unified MCP `/mcp` offline in session; citing `WAF-01`, `WAF-02`, `WAF-03`, `WAF-04`, `SAIF-PIJ`, `SAIF-DP`, `SAIF-EDH`). Requested after the post-`v2.31` memory audit revealed that Vertex AI Memory Bank (`758` ingested, `2,215` retrieved, `0` errors) was storing and isolating facts properly, while retrieved `mb-*` entries appended after short-term memories were being sliced off before reaching Gemini in NPC-to-NPC and REST chats.
- **Dedicated Long-Term Memory Prompt Slots (`agents/village_agent/agent.py`, `backend/world_sim/engine.py`):** Added `_split_and_dedupe_memories` (separating `mb-*` Memory Bank entries **before** slicing, applying Point-3 `after_tool_callback` Indirect PIJ quarantine to each bucket, and deduplicating across `core → recent → ltm` with repeated `Day N [plan|reflection]:` prefix stripping). Wired into `generate_npc_conversation_script` (`2` core / `3` recent / `2` `Recalled past` with `truncate_at_word_boundary(..., 140)`), `generate_npc_dialogue_turn` (`3` / `4` / `2` `Recalled past memories`), and `generate_player_reaction` (`6` / `6` / `3` `Recalled past memories`, also enabling cross-list deduplication on REST `/chat`). Raised `_fetch_mems` `top_k` `2 → 3` and switched `_fetch_mems` / REST `/chat` dedupe sets to `normalize_memory_dedupe_key`.
- **Concise Third-Person LTM Facts (`backend/world_sim/memory_bank.py`, `backend/world_sim/engine.py`):** Added `build_npc_chat_ltm_fact` to synthesize crisp third-person episodic facts (participants, zone, trade note, directed/symmetric relationship shifts, conflict tension/stance shifts, beliefs, proposed conflicts/events, per-participant schedule adaptation, clean fallback) for high-impact NPC chats instead of ingesting raw cut-off `Chatted at...` dialogue quotes into `directMemoriesSource` (while keeping raw digests in short-term `MemoryEntry` for the UI `Chats` tab). Expanded `is_high_impact` to also include strong directed deltas (`|v1_to_v2_*| ≥ 5` or `|v2_to_v1_*| ≥ 5`).
- **Canonical Reflection Prefix (`backend/world_sim/memory_bank.py`, `backend/world_sim/engine.py`):** Removed the redundant `Day N reflection:` wrapper around `Day N plan:` during midnight replan ingestion and updated `sanitize_memory_fact_for_ingest` to collapse repeated `Day N [plan|reflection]:` prefixes into one canonical `Day N:` stamp.

### Completed Increment (`v2.33` — Supply-Aware `unmetDemand` Damping, `Broker Peace` Mending & Caravan Landmark Finalization)
> `policy_source: "LOCAL_FALLBACK_DEGRADED"` (`as_of_timestamp: 2026-12-28T03:52:00Z`; Unified MCP `/mcp` offline in session; citing `WAF-01`, `WAF-03`, `WAF-04`, `WAF-06`). Approved by user after the `v2.31` 30-day audit.
- **Supply-Aware `unmetDemand` Damping (`backend/world_sim/market_and_conflicts.py`):** In `recompute_market_prices`, scaled `unmetDemand` price pressure by **`0.5×`** when `village_supply ≥ 11` and **`0.0×`** when `village_supply ≥ 16` so embargo/walkaway counters cannot hold a scarcity markup on already well-stocked goods (e.g., `iron_hinges`, `oak_planks`, `glazed_lanterns`).
- **Caravan Landmark Import Finalization (`backend/world_sim/market_and_conflicts.py`):** Extracted `_finalize_completed_project` shared by `contribute_to_project` and `execute_caravan_imports` (forwarding `active_events` and `bulletin_board` from `maybe_spawn_traveling_caravan`). When the Treasury's `18g` specialty landmark import pushes `progressPoints` to `targetPoints`, the project immediately transitions to `COMPLETED` and awards the Grand Opening festival, Town Board notice, village reputation/mood boost, proportional Treasury contributor bonus (preserving the `18g` floor), and contributor grudge thaw.
- **`Broker Peace` Quest Pair Mending (`backend/world_sim/engine.py`):** In `complete_quest_async`, completing a `quest-peace-*` quest (in addition to `Rowan ↔ target` `+20/+12` and `+6` Rowan rep) now directly warms `giver ↔ target` by **`+18` affinity / `+10` trust** (lifting typical `-42` `HOSTILE` edges back to `RIVAL` and clearing hidden grudges), boosts giver valence `+10`, adds bilateral gossip notes, and returns `mendedPair` in the response payload.

- **Progress Report:** Living execution telemetry, test counts (`71` Python + `13` Frontend + `6/6` evals), and milestone history are tracked in `specs/plan/PROGRESS_REPORT_20261221.md` (consolidating `20261207` and `20261209` logs).
- **Living Spec Sync:** Keep `SPEC-20261221-WORLD-SIM-UNIFIED.md`, `specs/baseline/world-sim-baseline.md`, and `specs/README.md` synchronized in every PR (**Zero Spec Drift**); post-merge Cloud Build Step 7 runs Speed-1 Spanner `/v1/specs/sync`.
- **RCA Log (`GOV-R13`):** Record all test/eval root-cause analyses and `ask_question` approvals in `specs/plan/PROGRESS_REPORT_20261221.md`.
