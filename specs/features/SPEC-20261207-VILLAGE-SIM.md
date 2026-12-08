---
spec_id: SPEC-20261207-VILLAGE-SIM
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

# Enterprise Solution Design & Specification: SPEC-20261207-VILLAGE-SIM — 2D AI Village Life Simulation

## Document Control

| Field | Value |
| :--- | :--- |
| **Spec ID** | `SPEC-20261207-VILLAGE-SIM` |
| **Workload Type** | `Hybrid` |
| **Status** | `Implemented` |
| **Author** | `admin@pantana.altostrat.com` |
| **Date** | `2026-12-07` |
| **Version** | `1.0` |
| **Discovery Reference** | `N/A` |
| **Baseline Reference** | `N/A (Greenfield)` |
| **Phase 1 Gate Approval** | `GATE1-WORLD-SIM-20261207` (`APPROVED`, `payload_sha256: 4c7e21d25b951912f149ae726a1600ac7733e36ba0448190dd9d28e11df29999`) |
| **Policy Source** | Live Cloud Spanner `SdlcGraph` via Unified MCP `query_governing_policies` (`WAF-01`–`WAF-06`, `SAIF-PIJ`, `SAIF-EDH`, `SAIF-RAC`, `SAIF-DMS`, `SAIF-MST`, `GOV-R13`) |

---

## 1. Executive Summary & Problem Framing

### 1.1 Business Context & Problem Statement
- **Context & Motivation:** Interactive virtual worlds traditionally rely on brittle, pre-scripted dialogue trees and static patrol loops that break immersion quickly. `world-sim` delivers a cozy, browser-based **2D Village Life Simulation** where **6 autonomous villagers** live, work, socialize, remember events, and hold natural multi-turn conversations (both NPC-to-NPC and Player-to-NPC) powered by **Gemini 4 Hydrogen (`gemini-4-hydrogen`)**, while keeping gameplay fluid at deterministic frame rates inside any modern browser.
- **Target Personas:**
  1. **Player / Observer (`authenticated_user`):** Explores the 32×24 village map in the browser, controls simulation speed (`pause`, `1x`, `2x`, `4x`), inspects villager plans/memories/moods, and chats naturally with any villager.
  2. **Platform Operator (`admin@pantana.altostrat.com`):** Runs local dev mode or deploys the Dual-Runtime stack into a dedicated new GCP project (`asia-southeast1`) using Terraform Infrastructure Manager and Cloud Build.
- **Goals:**
  1. Render an interactive **32×24 tilemap village** in **Phaser 3 (MIT) + React/Vite/TypeScript** with **8 named zones** (*Bakery, Forge, Herbal Shop, Library, Farm, Inn, Town Square, Park*), procedurally generated pixel-art spritesheets/tilesets (Tiled `.json` compatible), layered depth sorting, A* pathfinding, activity icons, and live speech bubbles.
  2. Simulate **6 autonomous villagers** (*Clara the Baker, Bram the Blacksmith, Mei the Herbalist, Owen the Librarian, Tariq the Farmer, Nora the Innkeeper*) with deterministic time-blocked daily routines (`06:00`–`23:00`) that never stall on LLM latency.
  3. Power natural multi-turn **NPC-to-NPC** proximity conversations and **Player-to-NPC** chats using **Google ADK 2.0 + `gemini-4-hydrogen`**, episodic memory streams, and reflections protected by 4-point **Model Armor + Cloud DLP** guardrails.
  4. Support seamless **Local Dev Mode** (`ENV=local`, Vite + FastAPI + Vertex AI ADC + SQLite/in-memory store) and **Production Dual-Runtime GCP Deployment** (`Cloud Run` + `Vertex AI agent_runtime` + `Firestore` in a dedicated new GCP project in `asia-southeast1`).

### 1.2 Scope Definition & Operational / Autonomy Boundaries
- **In-Scope Automated Capabilities:**
  - Deterministic simulation clock, A* tile pathfinding, collision avoidance, zone-to-zone scheduling, spatial proximity detection, WebSocket state delta streaming, and Firestore/SQLite world persistence.
  - Autonomous daily plan synthesis, NPC-to-NPC natural dialogue generation, Player-to-NPC dialogue generation, and episodic memory/reflection summarization via `gemini-4-hydrogen`.
  - Simulation transport controls (pause, speed `1x`/`2x`/`4x`, manual world snapshot save/reset).
- **Human-Gated / Role-Approved Capabilities:**
  - Infrastructure provisioning (new GCP project creation, billing association, Terraform Infrastructure Manager apply, production deployment) gated via externalized HITL phase gates (`GATE_1_INCEPTION`, `GATE_2A_PRE_CODE`, `GATE_2_OPERATION`, `GATE_3_PROD_DEPLOY`).
  - Destructive world reset (`POST /api/v1/world/reset`) requiring explicit human confirmation modal in the UI plus `X-Idempotency-Key`.
- **Explicit Non-Goals (Out-of-Scope for v1):**
  - Real-time voice synthesis/STT audio streaming, combat/economy crafting trees, multi-tenant public matchmaking across separate village shards, and third-party external web browsing tools for villagers.
- **Autonomous Agent vs. Externalized HITL Boundaries (`SAIF-RAC`):**
  - **Autonomous Read-Only & Bounded Cognitive Scope:** Villager agents may read village map topology, current zone occupants, schedules, and sanitized episodic memories (`read_village_context`, `search_villager_memories`), and emit structured `DailyPlan` / `DialogueTurn` / `MemoryReflection` JSON responses. Agents have **zero** shell, filesystem, database-DDL, or external HTTP tools.
  - **Deterministic Policy-Capped & Human-Gated Scope:** All state persistence (saving conversation transcripts, memories, or world resets) is performed exclusively by deterministic `cloud_run` backend code enforcing strict schema validation, per-villager cooldown caps, turn ceilings, and rate limits outside the LLM context window.

### 1.3 Workload-Specific Acceptance Criteria & SLAs
- **Universal Operational SLAs (`WAF-03`, `WAF-05`):**
  - **Composite Availability SLO & Error Budget:** `99.9%` monthly availability in `prod` (`43.2m` monthly error budget); `nonprod` scales to zero (`min-instances=0`).
  - **Deterministic Simulation Tick & API Latency:** Simulation server tick stability `10 Hz` (`<= 15ms` tick compute p95); REST API p95 `<= 250ms` at `50 RPS`; WebSocket delta broadcast p95 `<= 100ms`.
  - **Recovery Objectives:** `RTO: <= 15m` | `RPO: <= 5m` (Firestore regional HA point-in-time recovery + periodic world snapshots).
- **Agentic Quality & Streaming SLAs (`SAIF-2.0`, `WAF-05`):**
  - **Cognitive Latency:** Dialogue turn `TTFT p95 <= 900ms` | Complete dialogue turn `p95 <= 3.0s` (asynchronous to the 10 Hz movement loop so sprites never stutter).
  - **Agent Evaluation Gates (`agents-cli eval`):** Intent/Subagent Routing Precision `>= 95%`, Persona/Memory Groundedness `1.000` (`100%`), SAIF Adversarial Prompt-Injection Block Rate `100%`.

---

## 2. System Architecture, Topology & Code Contracts

### 2.1 Architecture Diagram

```mermaid
sequenceDiagram
    actor Player as Authenticated Player
    participant Edge as Direct Cloud Run IAP (Pattern 1B / Local Dev Auth)
    participant UI as Browser SPA (Phaser 3 + React/Vite/TS)
    participant API as Simulation & WS Gateway (Cloud Run / FastAPI)
    participant DB as Firestore Native (Local SQLite in ENV=local)
    participant Guard as 4-Point Model Armor + Cloud DLP
    participant Agent as ADK 2.0 Village Orchestrator (agent_runtime / gemini-4-hydrogen)
    participant Tools as Read-Only Village Context Tools (User Auth Scoped)

    Player->>Edge: HTTPS / WSS Request (Google Identity)
    Edge->>UI: Serve Phaser 3 SPA + Verified x-goog-iap-jwt-assertion
    UI->>API: WSS /ws/world + REST /api/v1/* (Verified Caller Identity)
    loop Deterministic 10 Hz Village Tick (WAF-03)
        API->>API: Advance World Clock, A* Pathfinding, Proximity Check
        API-->>UI: Broadcast Compact WorldTickDelta (Positions, Activities, Bubbles)
    end
    opt NPC-to-NPC Proximity Trigger OR Player-to-NPC Chat
        API->>API: Enforce Cooldown, Turn Cap & Rate Limit (SAIF-DMS)
        API->>Guard: 1. before_agent / before_model (Direct PIJ Scan + DLP Tokenization)
        Guard->>Agent: Sanitized & Tokenized Prompt + Cached Village Lore
        Agent->>Tools: Invoke Read-Only Tool (Propagate User Auth + Villager ID)
        Tools->>DB: Fetch Persona, Active Schedule & Top-K Memories
        DB-->>Tools: Grounded Records
        Tools->>Guard: 2. after_tool_callback (Indirect PIJ / Memory Poisoning Scan)
        Guard-->>Agent: Verified Grounded Context
        Agent->>Guard: 3. after_model_callback (DLP Output Scrub + URL Blocklist)
        Guard-->>API: Validated DialogueTurn JSON
        API->>DB: Deterministic Idempotent Transcript & Memory Persist
        API-->>UI: Stream DialogueEvent + Speech Bubble Update
    end
    UI-->>Player: Render 2D Village Animation & Natural Dialogue
```

### 2.2 Service Interaction Flow & Agent Topology
- **Service & Component Interaction Flow:**
  1. **Browser SPA (`frontend/`):** Phaser 3 renders the procedural 32×24 pixel-art Tiled map (`ground`, `paths`, `buildings`, `roofs`, `props`) and 6 animated villagers with smooth client-side interpolation between server ticks. React renders the village clock HUD, speed controls, villager inspector, transcript log, and Player-to-NPC chat drawer.
  2. **Simulation & WS Gateway (`backend/` on `cloud_run`):** FastAPI hosts the built SPA static bundle (in container deployment), verifies `x-goog-iap-jwt-assertion` (or enforces explicit `ENV=local` loopback identity in local dev), drives the deterministic `VillageSimulation` engine (A* pathfinding on the 32×24 walkability grid, daily schedule state machine, proximity conversation detector), and bridges async cognitive requests to `agent_runtime` behind a circuit breaker.
  3. **Storage Abstraction (`WorldRepository`):** Clean repository interface with `FirestoreWorldRepository` (production/nonprod GCP using per-villager subcollections `worlds/{world_id}/villagers/{villager_id}/memories` with single-field `createdAt` indexing — zero composite indexes — and `5.0s` RPC timeouts) and `SqliteWorldRepository` (local dev mode), paired with an in-memory `deque(maxlen=40)` dialogue cache (`0` per-tick DB reads) and `asyncio.Lock` + monotonic `world_epoch` concurrency guards.
- **ADK 2.0 Agent Topology & Orchestration Flow (`agent_runtime` & v1 Gateway Execution):**
  - **v1 Live Runtime Path & v1.1 `agent_runtime` Cutover:** v1 executes `gemini-4-hydrogen` (`ThinkingConfig`, automatic regional fallback to `gemini-4-argon`) via the shared thread-safe `_VertexGenAiCaller` client behind `asyncio.Semaphore(3)`, a single-probe `HALF_OPEN` `CircuitBreaker`, and 4-point Model Armor + Cloud DLP (`deidentify_content`) guardrails. `build_adk_village_orchestrator()` (`agents/village_agent/agent.py`) + `agents-cli-manifest.yaml` codify the ADK 2.0 `LlmAgent` hierarchy (`village_orchestrator_agent` → `daily_planner_agent`, `dialogue_agent`, `memory_reflector_agent`) for v1.1 `agent_runtime` deployment cutover and Vertex AI `CachedContent` activation.
  - **Canonical MECE Intent Topology:**
    - `PLAN_DAILY_ROUTINE`: Generate or adjust time-blocked daily activities for a villager.
    - `NPC_TO_NPC_DIALOGUE`: Generate next natural conversational turn between two nearby villagers.
    - `PLAYER_TO_NPC_DIALOGUE`: Respond in-character to a direct message from the authenticated player.
    - `REFLECT_AND_SUMMARIZE`: Condense recent interactions into episodic memories and reflections.
    - `OTHERS`: Out-of-scope, off-world, or unsafe meta-requests — safely deflected in-character or rejected cleanly without exposing system instructions.

### 2.3 Compute Runtime, WAF 6-Pillar Alignment & Model Selection

| Dimension | Web Frontend, Sim Engine & WS Gateway (`cloud_run`) | Cognitive & Conversation Engine (`agent_runtime`) |
| :--- | :--- | :--- |
| **Target Runtime** | **Google Cloud Run (`cloud_run`)** + **Cloud Firestore (Native)** (local dev: Vite + FastAPI + SQLite) | **Vertex AI Agent Platform (`agent_runtime`)** with Google ADK 2.0 (local dev: ADK runner via Vertex AI ADC) |
| **Compute & Sizing** | Non-root container (`1 vCPU`, `1Gi` RAM), `min-instances=0` (`nonprod`) / `1` (`prod`), `max-instances=5`, co-located **`asia-southeast1`** | Managed ADK runtime co-located in **`asia-southeast1`** |
| **Model Selection** | `N/A (Deterministic Simulation & Pathfinding)` | **`gemini-4-hydrogen`** (`MODEL_LOCATION=global`, regional fallback `gemini-4-argon`); Vertex AI Context Caching + Provisioned Throughput with PayGo spillover |
| **Deployment & Governance** | Cloud Build (`cloudbuild.yaml`, SLSA Level 3 + Binary Auth) + Terraform Infrastructure Manager in dedicated new GCP project (`world-sim-nonprod-*`) | `agents-cli deploy --deployment-target agent_runtime` governed by Spanner `SdlcGraph` policies & externalized HITL gates |

- **Google Cloud Well-Architected Framework (6 Pillars) Alignment:**
  1. **Operational Excellence (`WAF-01`):** Dual `/health` & `/healthz`, OpenTelemetry Cloud Trace (`traceparent`), structured JSON Cloud Logging, 100% Terraform Infrastructure Manager IaC, Cloud Build canary rollout + rollback.
  2. **Security, Privacy & Compliance (`WAF-02`):** Pattern 1B Direct Cloud Run IAP (`--iap`, `--no-allow-unauthenticated`, zero public IAM), backend `x-goog-iap-jwt-assertion` validation, dedicated least-privilege SAs, Secret Manager, Cloud KMS CMEK, VPC-SC readiness, CodeMender SAST, SLSA Level 3 + Binary Authorization, and 4-point Model Armor + Cloud DLP.
  3. **Reliability (`WAF-03`):** Decoupled 10 Hz deterministic loop, Firestore regional HA, bounded timeouts (`8s` per LLM call), circuit breaker, exponential backoff + jitter, and transparent `cognitive_status: "DEGRADED"` fallback (zero fabricated dialogue).
  4. **Cost Optimization (`WAF-04`):** Unit economics target (`<= $0.08 / 1,000 dialogue turns`), Vertex AI Context Caching (50%–90% prompt token savings on village lore/personas), per-villager dialogue cooldowns (`120` in-game mins), `nonprod` scale-to-zero, mandatory FinOps labels (`env`, `service`, `owner`, `cost_center`), BigQuery Billing Export + Budget alerts.
  5. **Performance Optimization (`WAF-05`):** Single-region co-location (`asia-southeast1`), Startup CPU Boost, WebSocket compact delta encoding (`X-Accel-Buffering: no`), client-side sprite interpolation, and async cognitive dispatch.
  6. **Sustainability (`WAF-06`):** Single-region `asia-southeast1` co-location (documenting Google Cloud Region Picker CFE % & carbon intensity), lightweight `gemini-4-hydrogen` model efficiency + Context Caching, scale-to-zero idle compute, 90-day Firestore transcript/memory TTL lifecycle rules, and Carbon Footprint export to BigQuery.

### 2.4 Data Models, API Contracts & UI State Schemas

#### Village Map & Roster Baseline (32×24 Tilemap, 8 Zones, 6 Villagers)
- **8 Zones:** `bakery` (4,4), `forge` (24,4), `herbal_shop` (4,18), `library` (24,18), `farm` (14,3), `inn` (14,19), `town_square` (15,11), `park` (7,11).
- **6 Autonomous Villagers:**
  1. `clara-baker` — **Clara** (Baker; warm, early riser, gossips warmly about sourdough & village news)
  2. `bram-blacksmith` — **Bram** (Blacksmith; stoic, pragmatic, proud of craftsmanship, visits Inn evenings)
  3. `mei-herbalist` — **Mei** (Herbalist; observant, curious botanist, gathers herbs in Park & Farm)
  4. `owen-librarian` — **Owen** (Librarian; thoughtful historian, tracks village stories and weather lore)
  5. `tariq-farmer` — **Tariq** (Farmer; cheerful, hardworking, delivers produce to Bakery and Inn)
  6. `nora-innkeeper` — **Nora** (Innkeeper; hospitable organizer, knows everyone's mood and hosts evening gatherings)

#### Core Data Contracts (TypeScript / Pydantic Parity)
```typescript
export type ZoneId =
  | 'bakery' | 'forge' | 'herbal_shop' | 'library'
  | 'farm' | 'inn' | 'town_square' | 'park';

export type ActivityType =
  | 'SLEEPING' | 'WALKING' | 'WORKING' | 'EATING'
  | 'SOCIALIZING' | 'REFLECTING' | 'IDLE';

export type CognitiveStatus = 'ONLINE' | 'DEGRADED';

export interface TileCoord {
  x: number; // 0..31
  y: number; // 0..23
}

export interface ScheduleBlock {
  startMinute: number; // 0..1439
  endMinute: number;   // 1..1440
  zoneId: ZoneId;
  activity: ActivityType;
  description: string;
}

export interface VillagerState {
  id: string;
  name: string;
  role: string;
  personality: string;
  homeZone: ZoneId;
  workZone: ZoneId;
  position: TileCoord;
  path: TileCoord[];
  currentZone: ZoneId;
  activity: ActivityType;
  activityLabel: string;
  mood: string;
  activeConversationId: string | null;
  speechBubble: string | null;
  schedule: ScheduleBlock[];
  lastConversationMinute: number;
}

export interface DialogueTurn {
  turnId: string;
  conversationId: string;
  speakerId: string;   // villager_id or "player"
  speakerName: string;
  listenerId: string;
  text: string;
  gameMinute: number;
  createdAt: string;
  degraded: boolean;
}

export interface WorldSnapshot {
  worldId: string;
  day: number;
  gameMinute: number; // 0..1439
  speed: 0 | 1 | 2 | 4;
  cognitiveStatus: CognitiveStatus;
  cognitiveStatusDetail: string | null;
  villagers: VillagerState[];
  recentDialogue: DialogueTurn[];
}
```

#### REST & WebSocket API Contracts (`world-sim-rest-v1` / `world-sim-ws-v1`)
- **`GET /health`**: Shallow liveness (`200 OK`, `{"status": "ok", "service": "svc-world-sim-gateway"}`).
- **`GET /healthz`**: Deep readiness (`200 OK` or `503 Service Unavailable`) verifying storage repository connectivity and `agent_runtime` circuit breaker state.
- **`GET /api/v1/world/map`**: Returns the Tiled-compatible 32×24 village tilemap definition (layers, collision grid, 8 zone bounds & doors).
- **`GET /api/v1/world/state`**: Returns full `WorldSnapshot` (`200 OK`).
- **`GET /api/v1/villagers/{villager_id}/memories`**: Returns top recent episodic memories & reflections (`200 OK`, `404 Not Found`).
- **`POST /api/v1/world/control`**: Updates simulation speed (`0 | 1 | 2 | 4`). Headers: `X-Idempotency-Key`. Returns `200 OK` / `400 Bad Request`.
- **`POST /api/v1/world/reset`**: Resets village to Day 1 `06:00` (requires `X-Idempotency-Key` + `confirm: true`). Returns `200 OK` / `400 Bad Request`.
- **`POST /api/v1/villagers/{villager_id}/chat`**: Sends a Player-to-NPC message (`{"message": "..."}`, max `400` chars, requires `X-Idempotency-Key`).
  - `200 OK`: `{"turn": DialogueTurn, "reply": DialogueTurn, "cognitiveStatus": "ONLINE"}`
  - `400 Bad Request`: Empty/oversized payload or validation failure.
  - `401 Unauthorized` / `403 Forbidden`: Missing/invalid IAP JWT or Model Armor SAIF policy block (`{"error": "CONTENT_POLICY_BLOCKED"}`).
  - `429 Too Many Requests`: Player chat rate limit exceeded (`10 requests / minute`).
  - `503 Service Unavailable`: `{"status": "UPSTREAM_UNAVAILABLE_DEGRADED", "as_of_timestamp": "...", "detail": "Cognitive engine temporarily unavailable"}` — zero fabricated NPC replies.
- **`WS /ws/world`**: Authenticated bidirectional WebSocket streaming `world_snapshot` on connect, `world_tick` deltas (`10 Hz` throttled to movement changes), `dialogue_turn` events, and `cognitive_status` updates.

#### ADK `FunctionTool` Contracts (Read-Only, `User Auth` Propagated)
1. `get_village_context(villager_id: str, game_minute: int, caller_email: str) -> dict`:
   - *When to use:* Retrieve a villager's immutable persona, current zone, nearby villagers, and active schedule before planning or replying.
   - *When NOT to use:* Never use to mutate positions, schedules, or reset world state.
2. `get_recent_memories(villager_id: str, limit: int, caller_email: str) -> list[dict]`:
   - *When to use:* Retrieve up to `limit <= 10` sanitized episodic memories/reflections for conversational grounding.
   - *When NOT to use:* Never pass raw unscreened player input directly as a write; memory writes occur deterministically in backend code after `after_model_callback` screening.

#### UI/UX Behavioral State Machine
- **Simulation Viewport:** `Connecting` $\rightarrow$ `Running (1x/2x/4x)` | `Paused (0x)` | `Degraded (LLM Offline — Routines Active)` | `Reconnecting` | `AuthError`.
- **Player-to-NPC Chat Drawer:** `Idle` $\rightarrow$ `Sending` $\rightarrow$ `Streaming / Waiting` $\rightarrow$ `Replied` | `PolicyBlocked (403)` | `RateLimited (429)` | `DegradedMode (503)`.

---

## 3. Security, Privacy, Compliance & SAIF 2.0 Alignment

### 3.1 Input/Output Guardrails & Injection Defenses
- **Application Defenses:** Strict Pydantic v2 & TypeScript schema validation, message length caps (`<= 400` chars), per-user sliding-window rate limiter (`10 req/min`), HTML/XSS escaping in React HUD, strict Content Security Policy (CSP), pre-build **CodeMender** SAST (`cm find/verify/fix` or `SAST_MODE=FALLBACK_STATIC` via Ruff Bandit `--select S`), Artifact Analysis CVE scan, and **SLSA Level 3 provenance + Binary Authorization**.
- **4-Point Inline Model Armor + Cloud DLP Callbacks (`SAIF-PIJ`, `SAIF-EDH`):**
  1. `before_agent_callback` & `before_model_callback`: Invokes **Model Armor** (`sanitizeUserPrompt`) to block direct prompt injection/jailbreaks + **Cloud DLP (`sdpSettings`)** to tokenize any accidental email/phone/PII in player messages before LLM submission, context caching, or logging.
  2. `after_tool_callback`: Invokes **Model Armor** on retrieved episodic memories/transcripts to block **Indirect Prompt Injection / Memory Poisoning (`DP`/`PIJ`)** before re-entering the prompt context.
  3. `after_model_callback`: Runs outbound **Cloud DLP** scrubbing (`SDD`) + strips/blocks any external URLs or Markdown image links (`IMO`) so villager dialogue stays strictly in-world plain text.

### 3.2 Identity Delegation, Authorization & Execution Sandboxing
- **Zero-Trust IAM & Ingress (`WAF-02`):**
  - Production & Non-Prod Cloud Run deploy declaratively via Terraform (`google-beta`, `iap_enabled = true`) with **Pattern 1B Direct Cloud Run IAP (`--iap`)**, Google-managed IAP Service Agent (`roles/run.invoker`), explicit `roles/iap.httpsResourceAccessor` bindings, and zero public IAM bindings. Backend middleware (`authenticate_headers`, shared across HTTP & `/ws/world`) cryptographically verifies ES256 `x-goog-iap-jwt-assertion` via `https://www.gstatic.com/iap/verify/public_key-jwk`, validating both `aud` (`IAP_AUDIENCE`) and `iss == "https://cloud.google.com/iap"`.
  - **Local Dev Exception Guard (Fail-Closed Default):** `ENV` defaults to `""` (fail-closed; `Dockerfile` sets `ENV=prod`). Local bypass identity (`local-dev@localhost`) is permitted **only** when `ENV=local` explicitly, `K_SERVICE` is unset, AND client host is loopback (`127.0.0.1` / `::1`).
  - Dedicated least-privilege Service Account (`sa-world-sim-gateway-{env}`) with `roles/datastore.user`, `roles/aiplatform.user`, `roles/cloudtrace.agent`, `roles/modelarmor.user`, and `roles/dlp.user`. Multi-stage SHA-256 pinned `Dockerfile` running as non-root `USER 10001`.
- **Agentic Identity & Anti-Confused-Deputy (`SAIF-RAC`):**
  - End-user email from verified IAP JWT (`caller_email`) propagates to `agent_runtime` alongside attested service identity. Villager subagents possess strictly read-only lookup tools.

### 3.3 Network Security, Perimeter & Compliance
- **Perimeter & Encryption (`WAF-02`):** Dedicated new GCP project (`world-sim-nonprod-*`) configured with Secret Manager for runtime secrets, unified single-file `.env` (`NONPROD_*` / `PROD_*` blocks — zero hardcoded secrets), Cloud KMS CMEK encryption option (`ENABLE_CMEK` toggle for Tier-2 Sovereign promotion), VPC-SC perimeter readiness (`ENABLE_VPC_SC` org-level hook), `constraints/gcp.resourceLocations` pinned to `asia-southeast1`, and immutable Cloud Audit Logs.

### 3.4 Governance Checklist (Rules 1–13) & SAIF 15-Risk Matrix

| Rule / Framework | Applicability | Verification in `world-sim` |
| :--- | :--- | :--- |
| **Google Cloud WAF (6 Pillars)** | Universal | Validated via `validate_waf_saif.py --workload-type hybrid`; all 6 pillars explicitly engineered. |
| **Rules 1–5 (SCM, Quality, CodeMender SAST, SLSA L3, Cloud Build)** | Universal | `main` branch + PR-only `prod` promotion, `ruff`/`mypy`/`tsc`/`eslint`, CodeMender SAST, Artifact Analysis + SLSA L3, immutable Cloud Build tags. |
| **Rules 6–10 (`/healthz`, Smoke Tests, `.env`, Terraform/FinOps/CFE, Zero-Trust IAM)** | Universal | Dual `/health` & `/healthz`, SLO burn-rate alerts, unified `.env.example`, Terraform Infra Manager, Pattern 1B IAP (zero public IAM). |
| **Rule 13 (`GOV-R13` 4-Step RCA & Graceful Degradation)** | Universal | Mandatory 4-Step RCA + `ask_question` on any test/eval failure; zero fake dialogue fallbacks. |
| **Rules 11–12 (`google-adk`, SAIF 2.0 Guardrails & DLP-Safe Live Eval)** | Hybrid (`AI-Agent`) | Official ADK 2.0 on `agent_runtime`, `gemini-4-hydrogen`, MECE intents (`OTHERS`), 4-point Model Armor/DLP, `agents-cli eval`. |

#### Complete SAIF 15-Risk Mitigation Summary
- **Data (`DP`, `UTD`, `EDH`):** Deterministic backend memory validation + `after_tool_callback` Model Armor anti-poisoning (`DP`); Vertex AI zero-data-retention / zero customer-data training (`UTD`); `before_agent_callback` Cloud DLP tokenization (`EDH`).
- **Infrastructure (`MST`, `MXF`, `MDT`, `DMS`):** CodeMender SAST + SLSA L3 + Binary Auth + SHA-256 pinned base images (`MST`); IAM/VPC-SC + CMEK (`MXF`); Terraform Infrastructure Manager drift checks (`MDT`); per-user rate caps (`10 req/min`), per-villager dialogue cooldowns (`120` game mins), `max_llm_calls=6`, `max_turns=6`, and Provisioned Throughput + PayGo spillover (`DMS`).
- **Model (`MRE`, `IIC`, `PIJ`, `MEV`, `SDD`, `ISD`):** Per-user rate throttling (`MRE`); minimal read-only allowlisted `FunctionTool`s (`IIC`); Model Armor on `before_agent` (Direct `PIJ`) and `after_tool_callback` (Indirect `PIJ`); canonical input length/UTF-8 normalization (`MEV`); DLP output scrubbing + caller scoping (`SDD`, `ISD`).
- **Application & Agent (`IMO`, `RAC`):** Strict Pydantic JSON output schemas + React XSS escaping + outbound URL stripping (`IMO`); strictly read-only agent tools, authenticated IAP identity propagation, deterministic backend policy caps, `X-Idempotency-Key` writes, and externalized HITL phase gates (`RAC`).

---

## 4. Resiliency, Reliability & State Integrity

### 4.1 Execution Boundaries & Anti-Loop Safeguards (`SAIF-DMS`)
- **HTTP / WebSocket / Storage Limits:** LLM call timeout `8.0s`, Firestore operation timeout `5.0s`, max WebSocket payload `4 KiB`, max concurrent LLM requests `3` per world instance, player chat limit `10 req/min`, Cloud Run `max-instances=5`.
- **Cognitive Loop Safeguards:** `max_llm_calls=6` per ADK invocation, max `6` turns per NPC-to-NPC conversation, `120` in-game minute cooldown between conversations for the same villager pair, and max `2` active NPC-to-NPC conversations simultaneously in the village.

### 4.2 Idempotency & Transactional Consistency
- All state-mutating REST endpoints (`POST /api/v1/world/control`, `POST /api/v1/world/reset`, `POST /api/v1/villagers/{id}/chat`) enforce `X-Idempotency-Key` deduplication (`TTL 300s`) so retried browser requests never duplicate dialogue turns or reset twice.
- World state mutations execute atomically inside the simulation lock and persist cleanly to Firestore / SQLite via optimistic snapshot versioning.

### 4.3 High Availability, Graceful Degradation & Model Fallbacks (`WAF-03`, `GOV-R13`)
- **Circuit Breaker & Backoff:** The `CognitiveClient` wraps `agent_runtime` / Vertex AI calls with bounded retries (max `2` retries, exponential backoff `0.5s` / `1.0s` + full jitter) and a 3-state circuit breaker (`CLOSED` $\rightarrow$ `OPEN` after 3 consecutive failures for `30s` $\rightarrow$ `HALF_OPEN` probe).
- **Graceful Degradation (Zero Fake Dialogue):** When the circuit breaker is `OPEN` or Vertex AI returns `429`/`503`:
  - The 10 Hz Phaser simulation continues moving villagers along their scheduled daily routines seamlessly.
  - NPC-to-NPC dialogue initiation pauses cleanly (never injects fabricated hardcoded chat strings).
  - Player-to-NPC chat returns HTTP `503` with `{"status": "UPSTREAM_UNAVAILABLE_DEGRADED", "as_of_timestamp": "..."}` and the HUD renders an honest *"AI Cognition Temporarily Degraded — Villager Routines Active"* banner.
- **Model Capacity Spillover:** Production Vertex AI configures Provisioned Throughput baseline with automatic PayGo spillover and `MODEL_REGIONAL_FALLBACK=gemini-4-argon` if `global` encounters regional disruption.

---

## 5. Observability, Operations & AgentOps

### 5.1 End-to-End Tracing, Health Probes & Span Hierarchy
- **Probes & Alerts (`WAF-01`):** `GET /health` (liveness) and `GET /healthz` (readiness) wired into Cloud Run startup/liveness probes; Cloud Monitoring multi-window burn-rate alerts on `5xx` error rate, p95 REST latency, and circuit-breaker open duration.
- **OpenTelemetry Cloud Trace:** Propagates W3C `traceparent` across `Direct IAP -> Cloud Run Gateway -> Sim Dispatcher -> Model Armor/DLP Pre-Hook -> ADK Orchestrator -> Subagent -> gemini-4-hydrogen -> Tool Read -> Post-Tool PIJ Scan`.

### 5.2 Structured Logging & Correlation
- JSON-structured logs emitted to Cloud Logging with `logging.googleapis.com/trace`, `spanId`, `world_id`, `villager_id`, `conversation_id`, and `cognitive_status`. Zero raw player PII or auth tokens logged (redacted via Cloud DLP).

### 5.3 CI/CD, Automated Testing & Continuous Evaluation
- **Cloud Build (`cloudbuild.yaml`):**
  1. Static analysis: `ruff check` (including Bandit `--select S`), `mypy`, TypeScript `tsc --noEmit`, `eslint`.
  2. Test gates: `pytest` (Unit + `hypothesis` PBT) and `vitest` (Unit + `fast-check` PBT).
  3. Security gate: CodeMender SAST (`cm find` / `SAST_MODE=FALLBACK_STATIC`) + Artifact Analysis CVE + SLSA Level 3 provenance.
  4. Governance gates: `validate_sdlc_gate.py --verify-hitl-gate GATE_3_PROD_DEPLOY` (before `prod`) + post-merge `POST /v1/specs/sync` to Cloud Spanner `SdlcGraph`.
- **DLP-Safe Live Agent Evaluation:** `evals/datasets/village_eval.jsonl` (single-turn persona/routing + multi-turn dialogue + red-team PIJ adversarial cases) executed via `agents-cli eval` against synthetic Non-Prod datasets (`>= 95%` routing precision, `1.000` persona groundedness, `100%` SAIF PIJ block rate).

---

## 6. Performance Optimization, FinOps & Sustainability

### 6.1 Latency Engineering & Caching Strategy
- Co-locate Cloud Run, Vertex AI `agent_runtime`, Firestore, and Model Armor in **`asia-southeast1`**.
- **Vertex AI Context Caching:** Cache the shared village lore, 8-zone map descriptions, and 6 immutable villager personas (`TTL 60m`) to cut input prompt latency (TTFT) and input token cost by 50%–90%.
- **Client-Side Interpolation:** Server broadcasts lightweight tile coordinates and target paths at up to `10 Hz`; Phaser 3 interpolates smooth `60 FPS` sprite motion locally.
- Enable Cloud Run **Startup CPU Boost** and `X-Accel-Buffering: no` for real-time WebSocket/SSE delivery.

### 6.2 Unit-Cost Modeling, Sustainability & Token Economics
- **Unit Economics KPI:** Target `<= $0.08 per 1,000 dialogue turns` using `gemini-4-hydrogen` + Context Caching + `120` in-game minute dialogue cooldowns + max `150` output tokens per spoken turn.
- **FinOps Governance (`WAF-04`):** Mandatory labels (`env`, `service=world-sim`, `owner=team-world-sim`, `cost_center=engineering`), `nonprod` `min-instances=0`, BigQuery Billing Export, and monthly budget alert (`$50/mo` nonprod cap).
- **Sustainability (`WAF-06`):** `asia-southeast1` selected to minimize APAC RTT latency while keeping compute/data/AI co-located (zero cross-region egress waste); scale-to-zero eliminates idle compute emissions; 90-day Firestore TTL purges stale transcripts/memories; Carbon Footprint exported to BigQuery.

---

## 7. Architectural Decision Records (ADRs)

| ADR ID | Competing WAF Pillars / Constraints | Architectural Tension | Selected Resolution & Justification |
| :--- | :--- | :--- | :--- |
| **ADR-01** | **Velocity & Maintainability** vs. **Raw Render Scale** | Full 2D game framework features (tilemaps, depth sorting, camera, collisions) vs. bare WebGL renderer flexibility. | **Phaser 3 (MIT) + React/Vite/TS** over PixiJS v8/Excalibur.js — native Tiled `.json` maps & mature ecosystem fit a 6–12 villager village sim without reinventing camera/collision loops. |
| **ADR-02** | **Reliability & Performance** vs. **Architecture Simplicity** | LLM network jitter (`500ms–3s`) vs. smooth `60 FPS` 2D gameplay and SAIF 2.0 security isolation. | **Dual-Runtime (`cloud_run` + `agent_runtime`)** — deterministic simulation loop runs asynchronously on Cloud Run while ADK 2.0 + `gemini-4-hydrogen` + 4-point Model Armor/DLP run isolated on `agent_runtime`. |
| **ADR-03** | **Security & Cost Optimization** vs. **Multi-Region Public Reach** | Enterprise Zero-Trust auth (`WAF-02`) vs. `$0` idle baseline for Non-Prod/personal deployment. | **Pattern 1B Direct Cloud Run IAP (`--iap`)** + backend `x-goog-iap-jwt-assertion` verification (zero public IAM, `$0` idle LB cost), with clean upgrade path to Pattern 1A/2 for public release. |
| **ADR-04** | **Developer Velocity & Sustainability** vs. **Asset Licensing** | Rich pixel-art 2D visuals vs. external asset licensing risk and CI build reliability. | **Procedural pixel-art spritesheets & Tiled-format JSON map generated in code** — zero copyright ambiguity, deterministic offline/CI rendering, and clean Tiled schema compatibility for dropping in custom PNG tilesets later. |

### ADR-01: Adopt Phaser 3 + React/Vite/TypeScript for the 2D Browser Client
- **Context & Options Considered:** Evaluated Phaser 3 (MIT), Excalibur.js (BSD-2), PixiJS v8 (MIT), and KAPLAY (MIT) for a 32×24 top-down village simulation with depth-sorted roofs, pathfinding, speech bubbles, and an interactive chat/inspector HUD.
- **Decision & Consequences:** Adopt **Phaser 3** embedded inside a **React + Vite + TypeScript** shell. Phaser owns the `<canvas>` 2D world, tile layers, camera, and sprites; React owns accessible HUD controls, transcript logs, and Player-to-NPC chat. Clear event-bus boundary keeps canvas rendering independent of React re-renders.

### ADR-02: Decouple Deterministic Village Simulation (`cloud_run`) from Cognitive AI (`agent_runtime`)
- **Context & Options Considered:** Calling Gemini synchronously inside the game tick loop vs. decoupling the simulation clock/pathfinding (`cloud_run`) from ADK 2.0 cognitive orchestration (`agent_runtime`).
- **Decision & Consequences:** Decouple completely via an async `CognitiveClient` behind a circuit breaker. Gameplay remains smooth at `60 FPS` even under `gemini-4-hydrogen` latency spikes or outages, and `agent_runtime` enforces 4-point SAIF 2.0 guardrails cleanly.

---

## 8. Failure Mode & Effects Analysis (FMEA)

| ID | Component / Flow | Failure Mode | Blast Radius & User Impact | Detection Signal (SLO / Alert / Probe) | Automated Mitigation & WAF Graceful Degradation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **FMEA-01** | Cloud Firestore / Local SQLite | Transient write timeout or regional unavailability | Snapshot persistence stalls; live in-memory tick unaffected | `/healthz` degraded status, repository error counter alert | Bounded retry with backoff + jitter; keep in-memory simulation alive and queue next snapshot; return `503 UPSTREAM_UNAVAILABLE_DEGRADED` on explicit write APIs |
| **FMEA-02** | Pattern 1B IAP / Auth Edge | Missing, expired, or forged `x-goog-iap-jwt-assertion` header | Unauthorized access attempt | 401/403 spike in Cloud Logging & Cloud Monitoring | Reject strictly with `401`/`403`; fail closed whenever `ENV != local` or `K_SERVICE` is present |
| **FMEA-03** | Cloud Build / Cloud Run Release | Broken container fails `/healthz` or breaks WebSocket handshake | Newly routed traffic drops connections | Cloud Run startup probe failure + post-deploy smoke test failure | Halt canary rollout and roll traffic back automatically to last healthy SHA-pinned revision |
| **FMEA-04** | Player Chat & Memory Retrieval (`SAIF-PIJ`) | Direct prompt injection in player chat or Indirect PIJ planted in episodic memory | Attempted persona hijack or instruction leakage | `before_model_callback` / `after_tool_callback` Model Armor block event | Quarantine payload, return HTTP `403 CONTENT_POLICY_BLOCKED`, log DLP-redacted security audit event, never persist poisoned memory |
| **FMEA-05** | Vertex AI `gemini-4-hydrogen` / `agent_runtime` (`SAIF-DMS`) | `429` quota burst, network timeout `> 8s`, or cognitive service outage | New dialogue turns delayed or unavailable | Circuit breaker `OPEN` metric, `429`/`503` counter, TTFT p95 alert | Spill over to PayGo; trip circuit breaker after 3 failures (`30s` cool-off); pause autonomous chats and return `503 UPSTREAM_UNAVAILABLE_DEGRADED` for player chat while deterministic daily routines continue uninterrupted |

---

## 9. Step-by-Step Implementation Plan & Test Design

> [!IMPORTANT]
> Every step defines both **Deterministic Unit Tests** and **Generative Property-Based Tests (PBT)** before writing production code. Any failing test/eval triggers the **Mandatory 4-Step RCA Protocol (`GOV-R13`)** with stakeholder `ask_question` sign-off.

### Step 1: Core Domain Models, 32×24 Village Map, A* Pathfinding & Storage Repository
- **Implementation:** Author `backend/world_sim/models.py` (Pydantic v2 domain models matching §2.4), `backend/world_sim/village_map.py` (32×24 Tiled-compatible map, 8 zones, walkability grid, deterministic A* pathfinder), `backend/world_sim/roster.py` (6 villagers + baseline daily schedules), and `backend/world_sim/repository.py` (`WorldRepository` with `SqliteWorldRepository` for local dev and `FirestoreWorldRepository` for GCP).
- **Unit Tests (`pytest`):** Verify all 8 zones are mutually reachable via A* without walking through solid wall tiles; verify all 6 villagers initialize with valid home/work zones and 24-hour non-overlapping schedules; verify SQLite snapshot round-trip persistence.
- **Property-Based Tests (`hypothesis`):** Verify for any generated pair of walkable tiles `(start, goal)` on the 32×24 grid, A* produces a contiguous 4-neighbor path containing zero blocked tiles, starting at `start` and ending at `goal`; verify `WorldSnapshot` JSON serialization round-trips losslessly across fuzzed valid states.
- **Completion Criteria:** 100% unit and PBT pass rate (`pytest`).

### Step 2: ADK 2.0 Village Cognitive Engine, `gemini-4-hydrogen` & 4-Point SAIF 2.0 Guardrails
- **Implementation:** Author `agents/village_agent/` using official Google ADK (`Orchestrator`, `DailyPlanner`, `DialogueAgent`, `MemoryReflector`) targeting `gemini-4-hydrogen` with read-only `FunctionTool`s (`get_village_context`, `get_recent_memories`), Vertex AI Context Caching hooks, 4-point Model Armor + Cloud DLP guardrail callbacks (`before_agent`, `before_model`, `after_tool`, `after_model` — with local deterministic safety/DLP policy validator when running unit tests offline and live GCP Model Armor/DLP SDK in cloud), and `CognitiveClient` with retries + circuit breaker.
- **Unit Tests (`pytest`):** Validate MECE intent classification schema, read-only tool allowlist, 4-point guardrail blocking of direct PIJ, indirect memory PIJ, PII redaction, external URL stripping, and circuit breaker transition to `UPSTREAM_UNAVAILABLE_DEGRADED` (zero fake dialogue).
- **Property-Based Tests (`hypothesis`):** Verify zero raw email/phone PII patterns survive the DLP sanitizer across fuzzed player inputs; verify zero `http://`/`https://` external URLs survive `after_model_callback` scrubbing; verify conversation turn counters never exceed `max_turns=6`.
- **DLP-Safe Live Agent Evaluation:** Author `evals/datasets/village_eval.jsonl` and runner validating live `gemini-4-hydrogen` responses (`>= 95%` routing precision, `1.000` persona groundedness, `100%` SAIF PIJ block rate).
- **Completion Criteria:** 100% unit, PBT, and live eval pass rate.

### Step 3: Deterministic Simulation Engine, FastAPI REST/WebSocket Gateway & IAP Auth (`cloud_run`)
- **Implementation:** Author `backend/world_sim/engine.py` (10 Hz simulation loop, clock, movement, proximity detector, per-villager dialogue cooldowns, `SAIF-DMS` concurrency budgets) and `backend/world_sim/app.py` (FastAPI REST endpoints, `/ws/world` broadcaster, `x-goog-iap-jwt-assertion` verifier with fail-closed `K_SERVICE` check, `X-Idempotency-Key` middleware, sliding-window rate limiter, dual `/health` & `/healthz`).
- **Unit Tests (`pytest`):** Test `/health`, `/healthz`, `/api/v1/world/map`, `/api/v1/world/state`, `/api/v1/world/control`, `/api/v1/world/reset`, `/api/v1/villagers/{id}/chat` (`200`, `400`, `401`, `403`, `429`, `503 UPSTREAM_UNAVAILABLE_DEGRADED`), and `/ws/world` streaming.
- **Property-Based Tests (`hypothesis`):** Verify simulation clock monotonicity and bounded tile coordinates (`0 <= x < 32`, `0 <= y < 24`) across arbitrary randomized tick sequences and speed toggles; verify `X-Idempotency-Key` deduplication never double-applies mutations; verify zero stack traces leak in 4xx/5xx error bodies.
- **Completion Criteria:** 100% unit and PBT pass rate.

### Step 4: Browser 2D Game Client (`Phaser 3 + React + Vite + TypeScript`)
- **Implementation:** Scaffold `frontend/` with Vite + React + TypeScript + Phaser 3; build procedural 16×16 pixel-art tileset & 6-villager animated spritesheet generator (`proceduralAssets.ts`), Phaser `VillageScene` (Tiled 32×24 layers, y-depth sorting, smooth interpolation, click-to-inspect, activity icons, speech bubbles, camera pan/zoom), WebSocket client with auto-reconnect (`worldClient.ts`), and React HUD (`ClockBar`, `VillagerInspector`, `DialogueLog`, `PlayerChatPanel`, `DegradedBanner`).
- **Unit Tests (`vitest`):** Verify state store reducers (`Connecting`, `Running`, `Paused`, `Degraded`, `Error`), chat input validation (`<= 400` chars), degraded banner rendering, and Tiled map layer parsing.
- **Property-Based Tests (`fast-check`):** Verify frontend world-state reducer preserves villager uniqueness, valid coordinates, and bounded transcript buffer (`<= 100` entries) across randomized WebSocket event streams.
- **Completion Criteria:** `tsc --noEmit`, `vitest`, and `npm run build` pass cleanly; live browser preview verified.

### Step 5: Security Gates, CodeMender SAST & WAF/SAIF Audit
- **Implementation:** Run `ruff check` (including Bandit `S` rules), `mypy`, `tsc`, `validate_waf_saif.py --target specs/features/SPEC-20261207-VILLAGE-SIM.md --workload-type hybrid`, and MCP `run_codemender_audit` (plus `cm find` / `SAST_MODE=FALLBACK_STATIC` audit report in `docs/codemender-audit-20261207.md`).
- **Unit & Property-Based Tests:** Security regression tests covering IAP fail-closed bypass prevention, XSS output escaping, and PIJ/URL sanitization.
- **Completion Criteria:** Zero Critical/High SAST findings and zero WAF/SAIF compliance errors.

### Step 6: New GCP Project Bootstrap, Multi-Env Terraform IaC & Cloud Build CI/CD
- **Implementation:** Author unified `.env.example` (`Shared`, `NONPROD_*`, `PROD_*`), `scripts/bootstrap-gcp-project.sh` (creates dedicated new GCP project, links billing, enables required APIs, sets up Artifact Registry & Terraform state bucket), `terraform/` (Infrastructure Manager modules for Cloud Run with Pattern 1B IAP, Firestore Native, Vertex AI `agent_runtime`, Model Armor, Cloud DLP, Secret Manager, Cloud Monitoring SLO alerts, mandatory FinOps labels — zero public IAM), `Dockerfile` (multi-stage Vite build + non-root FastAPI runtime), and `cloudbuild.yaml` (SLSA L3 + `GATE_3_PROD_DEPLOY` + post-merge `POST /v1/specs/sync`).
- **Unit & Property-Based Tests:** `terraform validate` / config loader unit tests + `hypothesis` PBT verifying strict isolation between `NONPROD_*` and `PROD_*` environment namespaces and hard rejection of public IAM bindings.
- **Completion Criteria:** Passing validation, clean local full-stack run, and `validate_sdlc_gate.py --phase operation`.

---

## 10. Plan Progress Tracking & Living Spec Synchronization
- **Progress Report:** Tracked live in [`specs/plan/PROGRESS_REPORT_20261207.md`](../plan/PROGRESS_REPORT_20261207.md) and indexed in [`specs/README.md`](../README.md).
- **Living Spec Sync:** Updated in the same commit as any schema, API, ADR, or failure-mode change (**Zero Spec Drift**), and synced post-merge to Cloud Spanner `SdlcGraph` via `POST /v1/specs/sync`.
- **RCA Log (`GOV-R13`):** Any test/eval failures and user-approved architectural fixes are recorded in `specs/plan/PROGRESS_REPORT_20261207.md`.
