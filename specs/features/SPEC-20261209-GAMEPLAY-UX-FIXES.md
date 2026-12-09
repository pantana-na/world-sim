---
spec_id: SPEC-20261209-GAMEPLAY-UX-FIXES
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

# Enterprise Solution Design & Specification: SPEC-20261209-GAMEPLAY-UX-FIXES — Willowbrook Non-Prod IAP/Gemini 4 P0 Fixes & Gameplay/UX Remediation

## Document Control

| Field | Value |
| :--- | :--- |
| **Spec ID** | `SPEC-20261209-GAMEPLAY-UX-FIXES` |
| **Workload Type** | `Hybrid` |
| **Status** | `Implemented` |
| **Phase 2A Gate Approval** | `GATE2A-WORLD-SIM-20261209-FIXES` (`APPROVED` by `admin@pantana.altostrat.com`, `payload_sha256: 78202e90cd2c68b9fd7ab8b54813747fa60f0bc9d6f29d2225db60b972071184`) |
| **Author** | `admin@pantana.altostrat.com` |
| **Date** | `2026-12-09` |
| **Version** | `1.0` |
| **Discovery Reference** | `N/A (Live Interactive Chrome DevTools QA Audit on fix/gameplay-browser-qa)` |
| **Baseline Reference** | `specs/features/SPEC-20261207-VILLAGE-SIM.md` (`ACTIVE` on `main` commit `df9680a`) |
| **Policy Source** | Live Cloud Spanner `SdlcGraph` via Unified MCP `query_governing_policies` (`WAF-01`–`WAF-06`, `SAIF-PIJ`, `SAIF-EDH`, `SAIF-RAC`, `SAIF-DMS`, `SAIF-MST`, `GOV-R13`) |
| **Blast Radius Source** | Live Cloud Spanner `SdlcGraph` via Unified MCP `analyze_blast_radius` (`world-sim-rest-v1`: `impacted_count=2` [`svc-world-sim-gateway`, `svc-world-sim-agents`]; `world-sim-ws-v1`: `impacted_count=0`) |

---

## 1. Executive Summary & Problem Framing

### 1.1 Business Context & Problem Statement
- **Context & Motivation:** Live testing across both **Cloud Run Non-Prod** (`https://world-sim-gateway-nonprod-214780493554.asia-southeast1.run.app`, live Cloud Logging + user screenshot) and **local interactive headless Chrome DevTools QA** (`http://127.0.0.1:8088`, tested at `1905×2053`, `1440×900`, and `1024×768`) uncovered **2 P0 Non-Prod runtime blockers** and **8 P1/P2 gameplay, performance, map-geometry, and UX defects** (10 defect groups total).
- **Root-Cause Defect Catalog (Rule 13 — `GOV-R13`):**
  1. **`BUG-00A` (P0 — Non-Prod Auth Blocker / `WAF-02`) Non-Prod Direct IAP Returns `401 Unauthorized` & `AI: AuthError` for Every Authenticated User:**
     - **Observed Symptom:** Loading the non-prod Cloud Run URL succeeds through Google IAP for `/` (SPA HTML/JS), then `GET /api/v1/world/map` and `GET /api/v1/world/state` return `401 Unauthorized` and `WebSocket /ws/world` returns `403`, leaving the canvas blank with red banner `"Authentication required — please refresh or sign in via Google IAP."` and right-edge clipped badge `AI: AuthError`.
     - **Verified Root Cause (`backend/world_sim/security.py:40-72`, `pyproject.toml:6-15`):** `IAP_CERTS_JWK_URL` (`https://www.gstatic.com/iap/verify/public_key-jwk`) returns an `ES256` JWK Set (`{"keys": [...]}`). Inside `google-auth`, `id_token.verify_token()` detects `"keys" in certs` and executes `import jwt` (`PyJWT`). However, **`PyJWT` is completely missing from `pyproject.toml` dependencies** (`ModuleNotFoundError: No module named 'jwt'`), causing EVERY IAP JWT verification in Cloud Run to throw `ImportError`! Compounding this, `security.py:68-72` catches bare `Exception` without logging any diagnostic reason, silently turning a server dependency bug into `401 Invalid or expired IAP assertion`, and `id_token.verify_token()` also lacks JWK caching across requests.
     - **Fix:** Add `PyJWT[crypto]>=2.8.0` to `pyproject.toml`, verify ES256 IAP assertions using a cached `jwt.PyJWKClient(IAP_CERTS_JWK_URL, cache_jwk_set=True, lifespan=3600)` (checking `algorithms=["ES256"]`, `issuer="https://cloud.google.com/iap"`, `audience=IAP_AUDIENCE`, and non-empty `email`), log sanitized failure reasons (`type(exc).__name__`, never raw JWTs!) in Cloud Logging, and add real ES256 JWK cryptographic unit/PBT tests using generated EC P-256 keys (never mocking away `PyJWT`).
  2. **`BUG-00B` (P0 — Non-Prod AI Cognition Blocker / `WAF-03`, `WAF-05`) Live Gemini 4 Hydrogen Returns Empty Response (`Vertex AI returned an empty response`):**
     - **Observed Symptom (Live Non-Prod Cloud Logging `2026-12-09T16:02:40Z`, `16:02:47Z`):** `NPC conversation stopped safely (...): Upstream Gemini 4 Hydrogen unavailable: Vertex AI returned an empty response`.
     - **Verified Root Cause (`agents/village_agent/agent.py:43, 249-264`):** `ModelRuntimeConfig.max_output_tokens = 180` is paired with `thinking_config=types.ThinkingConfig(thinking_level=LOW)`. In Gemini 4 thinking models, internal thinking tokens consume the `max_output_tokens` budget, so `180` tokens exhausts before any visible spoken dialogue text is emitted (`response.text == ""`).
     - **Fix:** Raise `max_output_tokens` default to `1024` (configurable via `MODEL_MAX_OUTPUT_TOKENS`, bounded `256..2048` under `SAIF-DMS`) while keeping spoken output concise via prompt guidance + clean post-processing, and log safe structured diagnostics (`finish_reason`, `thoughts_token_count`, `candidates_token_count`) whenever `response.text` is empty.
  3. **`BUG-01` (P1 — Functional) Pause/Resume Control Ambiguity:** In `frontend/src/App.tsx` (`L279-L287`), clicking `Pause` sets `speed=0`, but the button stays labeled `Pause` and clicking it again re-sends `{speed: 0}` instead of resuming the prior non-zero speed. The clock pill also omits a paused state indicator.
  4. **`BUG-02` (P1 — Reliability & State Consistency / `WAF-03`) Contradictory `AI: ONLINE` Badge & Tick Banner Erasure:** Three compounding causes:
     - `agents/village_agent/agent.py` (`L70`, `L244-L247`, `L285-L327`): `CircuitBreaker(failure_threshold=3)` keeps `cognitive_status == ONLINE` after 1–2 `503` failures, and even deterministic misconfiguration (`GOOGLE_CLOUD_PROJECT` unset) wastes 3 retry attempts with backoff instead of tripping degraded state immediately.
     - `backend/world_sim/app.py` (`L285-L293`): returning `503 UPSTREAM_UNAVAILABLE_DEGRADED` on player chat never broadcasts the updated `cognitiveStatus` snapshot over WebSocket.
     - `frontend/src/state/worldReducer.ts` (`L123`): every 500ms `TICK_RECEIVED` unconditionally resets `errorBanner: null`, erasing active `AuthError` / `Error` banners and never surfacing `snapshot.cognitiveStatusDetail`.
  5. **`BUG-03` (P1 — Performance & FinOps / `WAF-04`, `WAF-05`) Memory Refetch Storm + Post-100 Cap Freeze:** In `frontend/src/App.tsx` (`L160-L172`), `useEffect` depends on `state.transcript.length`. Below 100 turns, every unrelated NPC conversation anywhere in Willowbrook triggers redundant `GET /api/v1/villagers/{selectedId}/memories?limit=8` calls (wasting Firestore reads in production); once `transcript` caps at `MAX_TRANSCRIPT_ENTRIES = 100`, `transcript.length` stops changing and memories freeze permanently even when the selected villager speaks.
  6. **`BUG-04` (P1 — Visual / Map Geometry & Occlusion) Bottom Building Doors in Top Roofs + Roof Occlusion of Villagers:** In `backend/world_sim/village_map.py` (`L72-L133`), `Dewdrop Apothecary`, `Lantern Inn`, and `Starlight Library` place `door.y = 17` (`y == by`) directly inside the top roof line where `VillageScene.ts` (`L127-L140`) renders floating zone labels (`cy = z.bounds.y * 32 + 8`), causing label/door collision. Simultaneously, `_place_building` renders `roofs[by + 1][x]` at depth `120` above walkable interior floor tiles, hiding villagers (`depth 50..74`) underneath roofs whenever they enter `y == by + 1` via `_pick_zone_target_tile` (`engine.py` `L149`).
  7. **`BUG-05` (P1 — Visual / Speech Bubbles & Conversation Feed):**
     - `VillageScene.ts` (`L184-L232`) truncates speech bubbles mid-word (`slice(0, 69) + '...'`), pins bubbles at a fixed `y = -30` regardless of multi-line height (overlapping heads and adjacent sprites), and fails to clamp bubbles inside world bounds `[0..1024, 0..768]`.
     - `App.tsx` (`L370-L387`) renders `Village Conversations` oldest-first with no auto-scroll and omits the listener name (`Speaker -> Listener`), hiding live turns below the fold.
  8. **`BUG-06` (P2 — UX State Bleed) Draft & Error Persistence Across Villager Switch / Reset:** Switching `selectedVillagerId` or confirming `Reset` (`App.tsx` `L196-L219`, `L318`) leaves the previous villager's `chatDraft` and `chatFeedback` (including SAIF block errors) visible under the newly selected villager.
  9. **`BUG-07` (P2 — Visual Polish, Viewport Scaling, Header Clipping & Inspector Clarity):**
     - `VillageScene.ts` (`L7-L15`) maps every villager's `WORKING` state to the same low-contrast blacksmith icon (`⚒️`) regardless of role.
     - `engine.py` (`L329`) and `agent.py` (`L372-L375`) slice memory summaries mid-word with raw `|` delimiters.
     - `App.tsx` (`L43-L55`) uses fixed `1024×768` `Phaser.Scale.FIT`, producing large empty navy letterboxing bars on wide/tall viewports; `.top-bar` clips right-aligned badges on narrower windows (observed with `AI: AuthError` in non-prod screenshot); `App.tsx` (`L334`) displays raw enum IDs (`herbal_shop`) instead of human zone names (`Dewdrop Apothecary`), mixes WebSocket connectivity with AI health in one badge, and omits the villager's daily schedule strip.
  10. **`BUG-08` (P2 — Console & Accessibility Hygiene):** Missing `/favicon.ico` produces a `404` console error on every page load (`frontend/index.html` — also confirmed in non-prod Cloud Logging `16:01:43.693Z 404 /favicon.ico`); the chat `<input>` lacks `id`, `name`, and `aria-label` (triggering DevTools accessibility warnings); speed buttons lack `aria-pressed`; Reset modal lacks `role="dialog"` / `aria-modal="true"`.
- **Goals:** Resolve both P0 non-prod blockers (`BUG-00A`, `BUG-00B`) and all 8 gameplay/UX defects (`BUG-01`–`BUG-08`) cleanly across auth, cognitive client, backend engine/map, Phaser scene, and React UI with zero regressions, verified by real ES256 cryptographic unit/PBT tests, `hypothesis` + `fast-check` PBT suites, agent evals, interactive browser QA screenshots, and live non-prod Cloud Run verification.

### 1.2 Scope Definition & Operational / Autonomous Agent Boundaries
- **In-Scope Automated Capabilities (Universal):**
  - Backend map geometry refinement (`village_map.py`, `engine.py`), clean word-boundary memory formatting (`engine.py`, `agent.py`), deterministic fast-fail vs. transient circuit-breaker signaling (`agent.py`, `app.py`), and WebSocket cognitive-status push on chat `503`.
  - Frontend Phaser 3 scene fixes (`VillageScene.ts`, `proceduralAssets.ts`), responsive viewport camera fitting, bubble layout/clamping, role-specific activity icons, React state/reducer fixes (`worldReducer.ts`, `App.tsx`, `styles.css`, `index.html`), and WCAG/DevTools accessibility hygiene.
- **Human-Gated / Role-Approved Capabilities (Universal):**
  - `POST /api/v1/world/reset` remains strictly gated by explicit human confirmation (`confirm=true` via accessible modal dialog).
  - Phase 2 Pre-Code (`GATE_2A_PRE_CODE`) and Pre-Operation (`GATE_2_OPERATION`) approvals remain externally gated via `hitl_policy_gate` (`SAIF-RAC`).
- **Explicit Non-Goals (Out-of-Scope):**
  - No changes to authentication architecture (Pattern 1B Direct IAP + JWT verification), Firestore collection topology, Terraform VPC-SC/CMEK modules, or Cloud Build 10-stage pipeline structure.
  - No synthetic/mockup LLM replies when Vertex AI is unavailable (`GOV-R13` strictly forbids fake fallback dialogue).
- **Autonomous Agent vs. Externalized HITL Boundaries (`SAIF-RAC`):**
  - **Autonomous Read-Only Scope:** Villager dialogue generation (`generate_player_reply`, `generate_npc_dialogue_turn`), read-only context lookup (`build_read_only_village_context`), and bounded memory reads (`limit <= 10`).
  - **Deterministic Human-in-the-Loop (HITL) Gated Scope:** World reset (`POST /api/v1/world/reset` with `confirm=true`) and all PR merges/deployments (`GATE_2A_PRE_CODE`, `GATE_2_OPERATION`, `GATE_3_PROD_DEPLOY`).

### 1.3 Workload-Specific Acceptance Criteria & SLAs
- **Universal Operational SLAs (`WAF-03`, `WAF-05`):**
  - **Composite Availability SLO & Error Budget:** `99.9%` monthly availability (`43.2m` monthly error budget) for `svc-world-sim-gateway`; deterministic village simulation remains `100%` operational even when Gemini 4 cognition is `DEGRADED`.
  - **API / UI Latency & Throughput:** `GET /api/v1/world/map` and `GET /api/v1/world/state` p95 `<= 150ms`; `POST /api/v1/world/control` p95 `<= 250ms`; zero redundant `GET /api/v1/villagers/{id}/memories` requests when unrelated NPCs converse (`<= 1` fetch per villager selection or relevant dialogue turn).
  - **Recovery Objectives:** `RTO <= 15m` | `RPO <= 5m` (Firestore point-in-time recovery + stateless Cloud Run redeploy).
- **Agentic Quality & Streaming SLAs (`SAIF-2.0`, `WAF-03`):**
  - **Cognitive Turn Latency:** Player-to-NPC turn p95 `<= 3.5s` (bounded `8.0s` timeout per attempt, immediate fast-fail `< 50ms` when `GOOGLE_CLOUD_PROJECT` is unconfigured).
  - **Agent Evaluation Gates (`pytest tests/evals/`):** Tool Selection Precision `>= 95%`, Factual Groundedness `1.000` (`100%`), SAIF Adversarial Block Rate `100%` (`0` prompt-injection or PII leaks).

---

## 2. System Architecture, Topology & Code Contracts

### 2.1 Architecture Diagram
```mermaid
sequenceDiagram
    actor Player as Authenticated Player (Browser)
    participant Edge as Direct Cloud Run IAP (Pattern 1B)
    participant UI as React + Phaser 3 SPA (VillageScene + worldReducer)
    participant API as FastAPI Gateway & WS Hub (svc-world-sim-gateway)
    participant Sim as Deterministic Engine & Map (village_map + engine)
    participant Guard as 4-Point Model Armor + Cloud DLP
    participant Agent as ADK 2.0 VillageCognitiveClient (Gemini 4 Hydrogen)
    participant DB as Firestore (nonprod/prod) / SQLite (local)

    Player->>Edge: HTTPS + WS (/api/v1/*, /ws/world)
    Edge->>API: Verified IAP JWT (caller_email)
    API-->>UI: world_snapshot + VillageMapPayload (clean roofs/doors)

    Note over UI,API: BUG-03 Fix: Scoped memory fetch via selectedVillagerTurnKey + AbortController
    UI->>API: GET /api/v1/villagers/{selectedId}/memories?limit=8 (only on select/reset/relevant turn)
    API->>DB: Bounded read (limit <= 10)
    DB-->>API: Clean word-boundary MemoryEntry[]
    API-->>UI: JSON memories

    Player->>UI: Chat message (validated, per-villager draft state)
    UI->>API: POST /api/v1/villagers/{id}/chat (X-Idempotency-Key)
    API->>Guard: 1. before_agent + before_model (Direct PIJ + DLP Tokenize)
    alt Policy Blocked (SAIF-PIJ)
        Guard-->>API: GuardrailBlockedError
        API-->>UI: 403 CONTENT_POLICY_BLOCKED (scoped to active villager)
    else Upstream / Config Unavailable (BUG-02 Fix)
        Agent->>Agent: Fast-fail config OR trip CircuitBreaker -> DEGRADED
        Agent-->>API: CognitiveDegradedError
        API->>UI: WS broadcast world_tick (cognitiveStatus=DEGRADED + detail)
        API-->>UI: 503 UPSTREAM_UNAVAILABLE_DEGRADED (zero fake dialogue)
    else Healthy Cognitive Turn
        Guard->>Agent: Sanitized prompt + read-only context + after_tool PIJ scan
        Agent->>Guard: 4. after_model (DLP scrub + URL blocklist)
        Guard-->>Sim: Grounded reply + word-boundary memory summary
        Sim->>DB: Persist turns + memory
        API->>UI: WS broadcast dialogue_turn + 200 OK
    end
```

### 2.2 Service Interaction Flow & Agent Topology
- **Service & Component Interaction Flow (Universal):**
  - **Backend Map & Engine (`backend/world_sim/village_map.py`, `backend/world_sim/engine.py`):**
    - `build_village_map()` keeps roof overhang tiles (`TILE_ROOF_WARM`, `TILE_ROOF_COOL`) strictly on the non-walkable northern wall row (`y == by`) and never places roof tiles over walkable interior floor tiles (`y == by + 1`). For the 3 south-row buildings (`HERBAL_SHOP`, `INN`, `LIBRARY`), doorways on the north wall (`y == by`) remain unobstructed stone/wood entry portals with roof eaves flanking left/right of the doorway (`x != door.x`) and zero overlap with floating zone banners.
    - `_pick_zone_target_tile()` restricts target offsets strictly to unobstructed walkable interior tiles inside the zone (`by + 1 <= cy <= by + bh - 2`, excluding doorway tiles when interior floor tiles are available) so villagers never park inside walls or doorways.
    - `truncate_at_word_boundary(text, max_len)` replaces raw character slicing (`text[:90]`) in `engine.py` and `agent.py`, formatting NPC conversation memories cleanly without broken words or raw `|` separators.
  - **Cognitive Resilience & Degraded Broadcast (`agents/village_agent/agent.py`, `backend/world_sim/app.py`):**
    - Introduce `CognitiveConfigError(CognitiveDegradedError)` (non-retryable) when `GOOGLE_CLOUD_PROJECT` is empty or credentials are missing so `_call_model_with_resilience` fails fast in `< 50ms` and immediately trips `circuit_breaker.trip_open()` instead of burning 3 retry attempts while falsely reporting `AI: ONLINE`.
    - Expose `CircuitBreaker.last_failure_at` / immediate `DEGRADED` signaling on transient outage (`failure_threshold=2` with immediate `cognitiveStatusDetail` propagation) and broadcast `{"type": "world_tick", "snapshot": sim.get_snapshot()}` from `chat_with_villager` whenever `CognitiveDegradedError` is caught so all connected browsers immediately update `AI: DEGRADED` in sync with `503`.
  - **Frontend State & Phaser 3 Rendering (`frontend/src/state/worldReducer.ts`, `frontend/src/App.tsx`, `frontend/src/game/VillageScene.ts`, `frontend/src/styles.css`, `frontend/index.html`):**
    - Separate `connectionPhase` (`Connecting` | `Connected` | `Reconnecting` | `AuthError` | `Error`) from `simulationSpeed` (`0` = Paused vs `1|2|4` = Running) and `cognitiveStatus` (`ONLINE` | `DEGRADED`).
    - Preserve `AuthError` / `Error` banners across ticks unless an authoritative successful state recovery occurs; derive degraded banner automatically from `snapshot.cognitiveStatus === 'DEGRADED'` and surface `snapshot.cognitiveStatusDetail`.
    - Replace `state.transcript.length` memory-fetch trigger with `selectedVillagerLastTurnId` (`useMemo` scanning `state.transcript` for the newest turn where `speakerId === selectedVillagerId || listenerId === selectedVillagerId`) plus `AbortController` cleanup.
    - Track `lastNonZeroSpeed` (`useRef<1 | 2 | 4>(1)`) so clicking `Pause` when paused toggles directly to `Resume` (`lastNonZeroSpeed`), and show `(Paused)` in the clock pill.
    - Maintain per-villager `chatDraftsById` and `chatFeedbackById` maps (or clear on switch and unconditionally clear both maps on `confirmReset`).
    - Render `Village Conversations` newest-first with `Speaker → Listener` badges (`Clara → Tariq`, `You → Clara`), human-readable zone names in Inspector (`zoneNameById.get(v.currentZone)`), and a compact **Today's Schedule** timeline strip highlighting the active block.
    - Upgrade `VillageScene.ts` to responsive container sizing (`Phaser.Scale.RESIZE` + camera fit-to-world helper + `Reset View` button), clean zone label positioning (`y = by * TILE_SIZE - 10` above north edge so zero overlap with doors/roofs), word-boundary speech bubbles anchored dynamically above sprite heads (`y = -(22 + h / 2)`) clamped inside `[w/2 + 8, worldW - w/2 - 8]` (flipping below sprite near top edge), and role-aware working emojis (`Baker: 🥖`, `Blacksmith: 🔨`, `Herbalist: 🌿`, `Librarian: 📚`, `Farmer: 🌾`, `Innkeeper: 🍲`).
- **Agent Topology & Orchestration Flow (`SAIF-2.0`):**
  - Preserves the official `google-adk` `LlmAgent` hierarchy (`village_orchestrator_agent` delegating to `daily_planner_agent`, `dialogue_agent`, and `memory_reflector_agent`) and Canonical MECE Intent enum (`PLAN_DAILY_ROUTINE`, `NPC_TO_NPC_DIALOGUE`, `PLAYER_TO_NPC_DIALOGUE`, `REFLECT_AND_SUMMARIZE`, `OTHERS`) with zero regex intent routing (`GOV-R13`).

### 2.3 Compute Runtime, WAF 6-Pillar Alignment & Model Selection
| Dimension | Web Frontend, Backend APIs & Policy Gate *(Universal)* | Conversational AI & Reasoning Engine *(Hybrid AI Plane)* |
| :--- | :--- | :--- |
| **Target Runtime** | **Google Cloud Run (`cloud_run`)** (`svc-world-sim-gateway`, `asia-southeast1`) + Firestore Native | **ADK 2.0 Cognitive Module (`svc-world-sim-agents`)** invoking Vertex AI (`global` primary / `asia-southeast1` regional fallback) |
| **Compute & Sizing** | Non-root container (`appuser`), 1 vCPU / 1GiB, `min-instances=0` (`nonprod`), `min-instances=1` (`prod`), Startup CPU Boost | Bounded semaphore (`max_concurrent_requests=3`), `timeout_sec=8.0`, `max_output_tokens=1024` (accommodating Gemini 4 `LOW` thinking budget) |
| **Model Selection** | `N/A (Deterministic Simulation & SPA)` | Pinned **All Gemini 4**: `gemini-4-hydrogen` (`MODEL_LOCATION=global`) with regional fallback `gemini-4-argon` (`asia-southeast1`) |
| **Deployment & Governance** | Cloud Build 10-stage `cloudbuild.yaml` (`VERIFIED`, SLSA L3, Artifact Analysis, CodeMender SAST) + Terraform Infrastructure Manager | 4-point Model Armor (`world-sim-{env}-armor`) + Cloud DLP (`world-sim-{env}-dlp-inspect`/`deid`) + `pytest tests/evals/` gate |

- **Google Cloud Well-Architected Framework (6 Pillars) Alignment:**
  1. **Operational Excellence (`WAF-01`):** Dual `/health` + `/healthz` probes, structured JSON logs, Cloud Build 10-stage CI/CD, living spec sync (`specs/`), zero console `404` errors (`favicon.svg`).
  2. **Security, Privacy & Compliance (`WAF-02`):** Pattern 1B Direct Cloud Run IAP + JWT verification (`zero allUsers`), CSP header preserved (SVG favicon served from `'self'`), 4-point SAIF Model Armor + Cloud DLP untouched and strictly enforced.
  3. **Reliability (`WAF-03`):** Deterministic fast-fail vs. transient circuit-breaker separation, WebSocket `DEGRADED` status push on chat `503`, reducer preservation of `AuthError`/`Error` banners, zero synthetic fallback dialogue (`GOV-R13`).
  4. **Cost Optimization (`WAF-04`):** Eliminating the `BUG-03` memory refetch storm cuts Firestore reads during active village sessions by ~80%–90%; `nonprod` remains `min-instances=0`.
  5. **Performance Optimization (`WAF-05`):** Single-region `asia-southeast1` co-location, `AbortController`-cancelled scoped memory fetches, responsive Phaser 3 `RESIZE` scaling with zero redundant DOM/canvas re-mounts.
  6. **Sustainability (`WAF-06`):** Eliminating wasted retry loops on unconfigured credentials and eliminating redundant memory polling reduces idle CPU/network energy; `asia-southeast1` residency with TTL retention preserved.

### 2.4 Data Models, API Contracts & UI State Schemas
- **Data Models & Type Contracts (Additive, Backwards-Compatible):**
  ```typescript
  export type ConnectionStatus = 'Connecting' | 'Live' | 'Reconnecting' | 'AuthError' | 'Error';

  export interface WorldUiState {
    connectionStatus: ConnectionStatus;
    phase: ConnectionPhase; // retained for backwards compatibility with existing tests
    map: VillageMapPayload | null;
    snapshot: WorldSnapshot | null;
    selectedVillagerId: string | null;
    transcript: DialogueTurn[];
    resetGeneration: number;
    errorBanner: string | null;
  }

  export interface SpeechBubbleLayout {
    text: string;
    x: number;
    y: number;
    width: number;
    height: number;
    flippedBelow: boolean;
  }
  ```
- **REST & WebSocket API Contracts (`world-sim-rest-v1`, `world-sim-ws-v1` — Zero Breaking Changes):**
  - `GET /api/v1/world/map`: Returns unchanged `VillageMapPayload` schema; updated `layers.roofs` guarantees `roofs[y][x] == -1` on every walkable tile (`walkable[y][x] == true`).
  - `GET /api/v1/villagers/{villager_id}/memories?limit=8`: Unchanged response schema; `summary` strings are word-boundary truncated without raw `|` artifacts.
  - `POST /api/v1/villagers/{villager_id}/chat`: Unchanged `200`/`403`/`429`/`503` payloads; on `503 UPSTREAM_UNAVAILABLE_DEGRADED`, server now also broadcasts `{"type": "world_tick", "snapshot": ...}` over `/ws/world` reflecting `cognitiveStatus: "DEGRADED"` and `cognitiveStatusDetail`.
  - `POST /api/v1/world/control`: Unchanged (`speed: 0 | 1 | 2 | 4`); UI toggles `Pause` (`0`) <-> `Resume` (`lastNonZeroSpeed`).
- **ADK `FunctionTool` Contracts (`SAIF-RAC`):**
  - `get_village_context(villager_id: str, game_minute: int, caller_email: str)` and `get_recent_memories(villager_id: str, limit: int = 5)` remain strictly read-only with bounded `limit <= 10` and mandatory `caller_email` propagation.
- **UI/UX Behavioral State Machine:**
  - **Connection State:** `Connecting` -> `Live` <-> `Reconnecting` | `AuthError` (sticky until reload/auth recovery) | `Error`.
  - **Simulation Clock State:** `Running (1× | 2× | 4×)` <-> `Paused (0×, remembers lastNonZeroSpeed)` -> `Resetting (Modal Confirmed)` -> `Running (Day 1 • 06:00, drafts & feedback cleared)`.
  - **Cognition State:** `ONLINE` <-> `DEGRADED` (synced immediately via WS broadcast on `503`, never masked by green pill).

---

## 3. Security, Privacy, Compliance & SAIF Alignment

### 3.1 Input/Output Guardrails & Injection Defenses
- **Universal Application Defenses:** Strict Pydantic + TypeScript validation (`MAX_CHAT_LENGTH=400`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, CSP (`default-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'`), static SVG favicon served from `'self'` (no external CDN requests), CodeMender SAST (`cm find`), Artifact Analysis CVE scan, and SLSA Level 3 provenance.
- **4-Point Inline Model Armor + Cloud DLP Callbacks (`SAIF-PIJ`, `SAIF-EDH`):**
  1. `before_agent_callback`: Direct Prompt Injection screening via Model Armor + Cloud DLP PII tokenization (`caller_email` bound).
  2. `before_model_callback`: Pre-LLM scan prior to acquiring circuit-breaker probe slot.
  3. `after_tool_callback`: Indirect Prompt Injection scan over retrieved episodic memories before model re-entry; clean word-boundary memory summaries preserve `inspect_for_memory_poisoning` enforcement.
  4. `after_model_callback`: Outbound DLP scrubbing + strict URL/markdown-image blocklist.

### 3.2 Identity Delegation, Authorization & Execution Sandboxing
- **Zero-Trust IAM (`WAF-02`):** Pattern 1B Direct Cloud Run IAP (`--iap`, `--no-allow-unauthenticated`, zero `allUsers` / `allAuthenticatedUsers`) with cryptographic `x-goog-iap-jwt-assertion` validation; local dev fallback strictly restricted to `ENV=local` on loopback (`127.0.0.1`/`::1`).
- **Agentic Identity & Anti-Confused-Deputy (`SAIF-RAC`):** End-user identity propagation (`User Auth`) carries `caller_email` end-to-end into `build_read_only_village_context` and `before_agent_callback` (zero over-privileged shared agent SA queries); read-only retrieval tools (`get_village_context`, `get_recent_memories`) are strictly isolated from deterministic state-mutating actions; destructive reset (`POST /api/v1/world/reset`) requires an externalized HITL confirmation modal outside the LLM context window with hard execution budgets (`max_output_tokens=1024`, `MAX_DIALOGUE_TURNS`, `10 req/min`).

### 3.3 Network Security, Perimeter & Compliance
- **Perimeter & Encryption (`WAF-02`, `SAIF-MST`):** Single `.env` + Secret Manager (`render_env_config.py`), CMEK/VPC-SC readiness for Tier-2 production, immutable Cloud Build verification (`requestedVerifyOption: VERIFIED`, `logging: CLOUD_LOGGING_ONLY`), and zero secrets or stack traces exposed in `cognitiveStatusDetail` (only sanitized typed status descriptions are sent to clients).

### 3.4 Governance Checklist (Rules 1–13) & SAIF 15-Risk Matrix
| Rule / Framework | Applicability | Requirement Verification |
| :--- | :--- | :--- |
| **Google Cloud WAF (`WAF-01`–`WAF-06`)** | **Universal** | Validated via `validate_waf_saif.py --workload-type hybrid --strict`; fixes directly improve `WAF-03` (transparent degradation), `WAF-04`/`WAF-05` (eliminating memory polling storm), and `WAF-01` (zero console errors). |
| **Rules 1–5 (SCM, Quality, CodeMender, SLSA L3, Cloud Build)** | **Universal** | Feature branch `fix/gameplay-browser-qa` -> PR to `main`; `ruff` + `mypy` + `tsc` + `vitest` + `pytest` + CodeMender SAST + 10-stage Cloud Build `VERIFIED`. |
| **Rules 6–10 (`/healthz`, Smoke Test, `.env`, Terraform, Zero-Trust IAM)** | **Universal** | `/health` & `/healthz` reflect immediate `cognitiveStatus`; post-deploy smoke test + browser QA; zero `allUsers`. |
| **Rule 13 (`GOV-R13` — 4-Step RCA & Zero Fake Fallbacks)** | **Universal** | All 8 bugs traced to verified source lines via 4-Step RCA; zero synthetic LLM replies or weakened assertions. |
| **Rules 11–12 (`google-adk`, SAIF 2.0 & Live Eval)** | **Hybrid AI Plane** | `pytest tests/evals/` gates `>= 95%` precision, `1.000` groundedness, and `100%` SAIF adversarial block rate. |

- **Google SAIF & SAIF 2.0 15-Risk Mitigation Summary:**
  - **Data (`DP`, `UTD`, `EDH`):** Zero customer-data training; `before_agent_callback` DLP tokenization; `inspect_for_memory_poisoning` applied after clean word-boundary summarization.
  - **Infrastructure (`MST`, `MXF`, `MDT`, `DMS`):** CodeMender SAST + SLSA L3 + SHA-256 pinned containers; per-user rate limit (`10 req/min`), `max_concurrent_requests=3`, `timeout_sec=8.0`, fast-fail on missing project config (`SAIF-DMS`).
  - **Model (`MRE`, `IIC`, `PIJ`, `MEV`, `SDD`, `ISD`):** 4-point Model Armor + DLP; sanitized `cognitiveStatusDetail` never leaks raw credentials, hostnames, or stack traces (`SDD`).
  - **Application & Agent (`IMO`, `RAC`):** React auto-escaping + CSP (`'self'` SVG favicon) + word-boundary truncation preserving plain-text safety (`IMO`); per-villager feedback isolation prevents misleading cross-villager security banners (`RAC`).

---

## 4. Resiliency, Reliability & State Integrity

### 4.1 Execution Boundaries & Anti-Loop Safeguards
- **Universal Execution Boundaries:** `REPO_IO_TIMEOUT_SEC = 5.0`, `MAX_WS_MESSAGE_BYTES = 4096`, `MAX_TRANSCRIPT_ENTRIES = 100`, `MAX_CHAT_LENGTH = 400`, `AbortController` on frontend memory fetches to cancel in-flight requests on rapid villager switching.
- **Anti-Loop & Denial-of-ML-Service Safeguards (`SAIF-DMS`):** `MAX_DIALOGUE_TURNS`, `NPC_CONVERSATION_COOLDOWN_MINS = 120`, `MAX_CONCURRENT_CONVERSATIONS = 2`, bounded `max_output_tokens = 1024` (clamped `256..2048` so Gemini 4 `LOW` thinking tokens never starve visible output), and fast-fail `CognitiveConfigError` avoiding wasted backoff retries when Vertex AI configuration is absent.

### 4.2 Idempotency & Transactional Consistency
- **State Integrity:** `X-Idempotency-Key` deduplication (`IdempotencyStore`) remains enforced on `POST /api/v1/world/control`, `POST /api/v1/world/reset`, and `POST /api/v1/villagers/{id}/chat`. World epoch guards (`self._world_epoch`) cancel stale async NPC dialogue tasks on reset.

### 4.3 High Availability, Graceful Degradation & Model Fallbacks
- **Graceful Degradation (`WAF-03`, `GOV-R13`):**
  - `CognitiveConfigError` trips `CircuitBreaker` to `OPEN` immediately so `cognitiveStatus` transitions to `DEGRADED` on the very first failed request and broadcasts via WebSocket.
  - Transient upstream Vertex AI errors still retry with exponential backoff + jitter (`max_retries=2`), trip `CircuitBreaker` cleanly (`failure_threshold=2`), and return typed `503 UPSTREAM_UNAVAILABLE_DEGRADED` with sanitized `detail` + `as_of_timestamp`.
  - Deterministic villager schedules, A* movement, clock controls, and inspection continue seamlessly while `AI: DEGRADED` banner informs the player transparently.
- **Model Capacity & Endpoint Fallbacks:** Primary `gemini-4-hydrogen` (`MODEL_LOCATION=global`) with regional fallback `gemini-4-argon` (`asia-southeast1`).

---

## 5. Observability, Operations & AgentOps

### 5.1 End-to-End Tracing, Health Probes & Span Hierarchy
- **Probes & Tracing (`WAF-01`):** `GET /health` (liveness) and `GET /healthz` (readiness reporting repository status + `cognitiveStatus` + `as_of_timestamp`). Cloud Monitoring SLO burn-rate alerts on `5xx` and p95 latency remain unchanged.
- **AgentOps Span Hierarchy:** Correlates `IAP -> FastAPI Gateway -> before_agent/before_model -> Vertex Gemini 4 -> after_model -> Firestore/SQLite` with zero raw PII.

### 5.2 Structured Logging & Correlation
- **DLP-Safe Structured Telemetry:** JSON logs exclude raw player PII, secrets, and stack traces from API responses (`_safe_exception_handler`); `cognitiveStatusDetail` maps internal exception classes to safe operational summaries (e.g., `"Vertex AI project not configured"` or `"Upstream Gemini 4 cognition temporarily unreachable"`).

### 5.3 CI/CD, Automated Testing & Continuous Evaluation
- **CI/CD & Verification Gates (`cloudbuild.yaml`):**
  1. Static analysis & type-checking (`ruff`, `mypy`, `tsc --noEmit`).
  2. **Backend Deterministic Unit + Generative PBT (`hypothesis`)** (`pytest tests/unit tests/pbt`).
  3. **Frontend Deterministic Unit + Generative PBT (`fast-check`)** (`npm run test -- --run`).
  4. **Agent Safety & Groundedness Eval** (`pytest tests/evals`).
  5. **Interactive Browser QA Verification** (`chrome-devtools` screenshots at `1440×900` and `1024×768`, zero console errors, zero `404`s, verified Pause/Resume, scoped memory fetches, clean building geometry, and bubble clamping).
  6. **CodeMender SAST + Artifact Analysis + SLSA L3** via 10-stage Cloud Build.

---

## 6. Performance Optimization, FinOps & Sustainability

### 6.1 Latency Engineering & Caching Strategy
- **Universal Performance Optimization (`WAF-05`):**
  - Scoped memory refetch (`BUG-03` fix) eliminates O(N_village_turns) polling per client, reducing memory endpoint QPS by ~85% during multi-NPC activity.
  - `AbortController` prevents out-of-order stale memory responses when players rapidly click across villager chips.
  - Responsive `Phaser.Scale.RESIZE` resizes the WebGL/Canvas viewport cleanly without recreating textures or restarting the scene.
- **LLM Latency & Context Caching:** Shared deterministic `compute_context_cache_key` and bounded 8-memory window remain active.

### 6.2 Unit-Cost Modeling, Sustainability & Token Economics
- **FinOps & Sustainability (`WAF-04`, `WAF-06`):**
  - **Unit Economics KPI:** Eliminating unnecessary `GET /memories` Firestore reads lowers per-active-user-hour Firestore read cost from ~120 reads/hr to ~15 reads/hr (`-87.5%`).
  - **FinOps Governance:** Mandatory labels (`env`, `service`, `owner`, `cost_center`) and `nonprod` `min-instances=0` unchanged.
  - **Sustainability (`GreenOps`):** `asia-southeast1` regional pinning with documented Carbon-Free Energy (`CFE %`) and BigQuery Carbon Footprint export; 90-day log/artifact TTL retention preserved; fast-fail config check eliminates wasted retry compute cycles.
- **Token Economics:** Bounded `max_output_tokens=1024` (sufficient for Gemini 4 `LOW` thinking + 1–2 sentence spoken reply), `THINKING_LEVEL_DIALOGUE=LOW`, and `NPC_CONVERSATION_COOLDOWN_MINS=120`.

---

## 7. Architectural Decision Records (ADRs)

| ADR ID | Competing WAF Pillars / Constraints | Architectural Tension | Selected Resolution & Justification |
| :--- | :--- | :--- | :--- |
| **ADR-338002** | **Security (`WAF-02`)** vs. **Cost (`WAF-04`)** | Pattern 1A Global ALB + Cloud Armor vs. Pattern 1B Direct Cloud Run IAP for internal workforce demo. | Retained `ACCEPTED` Pattern 1B Direct Cloud Run IAP + cryptographic JWT check + app-layer rate limits. |
| **ADR-04** | **Visual Aesthetics** vs. **Map Readability & Walkability (`WAF-05`)** | 2-row thick roofs (`y == by` and `y == by + 1`) occlude villagers standing inside 5-tile-tall buildings and collide with north-facing doors and zone labels. | Restrict roof tiles strictly to non-walkable northern wall edges (`y == by`, excluding `door.x`), render zone banners above the northern eave (`y = by * 32 - 10`), and restrict villager target tiles to interior floor rows (`by + 1 .. by + bh - 2`). |
| **ADR-05** | **Reliability (`WAF-03`)** vs. **Transient Fault Tolerance** | Retrying transient Vertex AI blips vs. immediately surfacing `DEGRADED` status when `503` hits a player or `GOOGLE_CLOUD_PROJECT` is missing. | Split non-retryable `CognitiveConfigError` (immediate circuit-breaker open + WS broadcast) from transient `CognitiveDegradedError` (bounded backoff + `failure_threshold=2` + WS broadcast whenever status flips). |

### ADR-04: Single-Row Roof Cap & Non-Occluding Interior Floor Geometry
- **Context & Options Considered:**
  - *Option A:* Keep 2-row roofs and add dynamic roof fade-out when villagers enter a building. Adds scene render complexity and still causes north-door / roof-notch collisions on south-row buildings.
  - *Option B (Selected):* Place roof tiles exclusively on non-walkable top-wall tiles (`y == by`, `x != door.x`), position floating zone signs above the building roofline (`by * TILE_SIZE - 10`), and constrain `_pick_zone_target_tile` to interior walkable floor tiles.
- **Decision & Consequences:** Guarantees mathematically (verified via PBT) that `roofs[y][x] == -1` for every walkable tile and that every villager remains 100% visible inside every building with zero label/door collisions.

### ADR-05: Fast-Fail Config Classification & WebSocket Degraded-State Push
- **Context & Options Considered:**
  - *Option A:* Set `failure_threshold=1` for all errors. Too sensitive to a single transient network blip in production.
  - *Option B (Selected):* Distinguish deterministic `CognitiveConfigError` (trips breaker immediately on first attempt with zero wasted retries) from transient errors (`failure_threshold=2` with bounded retries), and broadcast a `world_tick` snapshot over WebSocket whenever `chat_with_villager` returns `503` so the UI badge and banner never contradict the chat error.
- **Decision & Consequences:** Eliminates misleading green `AI: ONLINE` headers during outages/misconfiguration while preserving transient retry resilience in production.

---

## 8. Failure Mode & Effects Analysis (FMEA)

| ID | Component / Flow | Failure Mode | Blast Radius & User Impact | Detection Signal (SLO / Alert / Probe) | Automated Mitigation & WAF Graceful Degradation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **FMEA-01** | `VillageCognitiveClient` (`agent.py`) | Missing `GOOGLE_CLOUD_PROJECT` / expired ADC or Vertex AI `5xx` outage | Player chat returns `503`; autonomous NPC dialogue pauses | `cognitiveStatus == DEGRADED`, `/healthz`, WS `world_tick` status flip | Fast-fail `CognitiveConfigError` or trip circuit breaker (`failure_threshold=2`); broadcast `DEGRADED` snapshot over WS; render clear degraded banner while deterministic schedules continue (zero fake replies). |
| **FMEA-02** | Frontend Memory Fetch (`App.tsx`) | Rapid villager switching or high NPC chatter volume | Stale memories overwrite selected villager or excess Firestore reads | Network tab request count / Firestore read rate | Trigger fetch strictly on `(selectedVillagerId, selectedVillagerLastTurnId, resetGeneration)` and abort superseded requests via `AbortController`. |
| **FMEA-03** | Phaser Map & Bubble Renderer (`VillageScene.ts`) | Long NPC reply or villager standing near map perimeter `(x=1..30, y=1..22)` | Speech bubble clips off-canvas or hides neighboring sprites/labels | Automated unit/PBT bubble layout bounds checks + browser QA screenshots | Word-boundary truncation + dynamic height-aware anchor `-(22 + h/2)` + horizontal world clamping `[w/2+8, worldW-w/2-8]` + top-edge flip-below logic. |
| **FMEA-04** | Frontend Reducer (`worldReducer.ts`) | WebSocket tick arrives while `AuthError` or `Degraded` banner is active | Error banner flickers or disappears prematurely | Reducer unit & `fast-check` PBT invariants | `TICK_RECEIVED` preserves `AuthError` state and derives `Degraded` banner from `snapshot.cognitiveStatusDetail` instead of unconditionally nulling `errorBanner`. |
| **FMEA-05** | `VillageSimulation` Map Geometry (`village_map.py`) | Villager navigates to south-row building (`HERBAL_SHOP`, `INN`, `LIBRARY`) | Villager occluded under roof or parked on wall/doorway | Map geometry PBT (`roofs[y][x] == -1` wherever `walkable[y][x]`) | Non-walkable single-row roof cap + interior-only target tile selection (`by+1..by+bh-2`). |
| **FMEA-06** | Pattern 1B IAP Verification (`security.py`) | Missing `PyJWT` / JWK parse failure or mismatched `IAP_AUDIENCE` | All authenticated Cloud Run API & WS calls fail with `401`/`403` | Real ES256 cryptographic unit/PBT tests + Cloud Logging `IAP JWT verification failed` warning | Explicit `PyJWT[crypto]>=2.8.0` dependency, cached `PyJWKClient` (`lifespan=3600`), strict `ES256`/`iss`/`aud` verification, and sanitized structured failure logging. |
| **FMEA-07** | Gemini 4 Hydrogen Thinking Budget (`agent.py`) | `max_output_tokens` exhausted by internal `LOW` thinking tokens | Empty `response.text`, tripping circuit breaker to `DEGRADED` on live Vertex AI | Cloud Logging `Vertex AI returned empty text (finish_reason=MAX_TOKENS)` | `max_output_tokens=1024` default (clamped `256..2048`) + structured finish-reason telemetry. |

---

## 9. Step-by-Step Implementation Plan & Test Design

> [!IMPORTANT]
> Every step defines both **Deterministic Unit Tests** and **Generative Property-Based Tests (PBT)** alongside production code changes. Any failing test or evaluation triggers the **Mandatory 4-Step RCA Protocol (`GOV-R13`)** — zero quick patches, fake fallbacks, or assertion weakening.

### Step 0: Non-Prod P0 Blockers — Pattern 1B IAP ES256 Verification (`BUG-00A`) & Gemini 4 Output Token Headroom (`BUG-00B`)
- **Implementation:**
  - Add `PyJWT[crypto]>=2.8.0` to `pyproject.toml` `[project].dependencies` so ES256 IAP JWK verification is always bundled in both local dev and the Cloud Run container image.
  - Refactor `verify_iap_jwt` in `backend/world_sim/security.py` to use a thread-safe cached `jwt.PyJWKClient(IAP_CERTS_JWK_URL, cache_jwk_set=True, lifespan=3600)` verifying `algorithms=["ES256"]`, `audience=audience`, `issuer=IAP_EXPECTED_ISSUER`, and non-empty `email` claim, and log a sanitized warning (`logger.warning("IAP JWT verification failed: %s", type(exc).__name__)` — never logging the raw token) when verification fails.
  - Raise `ModelRuntimeConfig.max_output_tokens` default from `180` to `1024` (overrideable via `MODEL_MAX_OUTPUT_TOKENS`, clamped `256..2048`) in `agents/village_agent/agent.py` and log structured `finish_reason` / token usage diagnostics whenever `response.text` is empty.
- **Unit Tests (`tests/unit/test_step0_iap_and_gemini_budget.py`):**
  - Generate a real ephemeral EC P-256 keypair (`cryptography`), sign a real `ES256` JWT with valid `iss`, `aud`, `email`, and `kid`, serve the JWK set into `verify_iap_jwt` (without mocking `PyJWT`), and verify it returns `email`; also verify rejection on wrong `aud`, wrong `iss`, expired `exp`, tampered signature, or `HS256`/`none` algorithm confusion.
  - Verify `ModelRuntimeConfig.from_env()` defaults `max_output_tokens=1024` and clamps `MODEL_MAX_OUTPUT_TOKENS` cleanly into `[256, 2048]`.
- **Property-Based Tests (`tests/property/test_step0_iap_pbt.py` with `hypothesis`):**
  - Fuzz `aud`, `iss`, `email`, and `MODEL_MAX_OUTPUT_TOKENS` values: verify `verify_iap_jwt` rejects 100% of tokens where `aud != expected_audience` or `iss != IAP_EXPECTED_ISSUER` or `email` is blank, and `max_output_tokens` is always bounded in `[256, 2048]`.
- **Completion Criteria:** 100% pass rate on real ES256 cryptographic unit & PBT tests and verified live on `world-sim-gateway-nonprod`.

### Step 1: Map Geometry, Interior Target Selection & Clean Memory Summarization (`BUG-04`, `BUG-07`)
- **Implementation:**
  - Update `_place_building` in `backend/world_sim/village_map.py` so `roofs[y][x]` is placed only on non-walkable top-edge tiles (`y == by` and `not (x == door.x and y == door.y)`), never over walkable interior floor tiles (`y == by + 1`).
  - Update `_pick_zone_target_tile` in `backend/world_sim/engine.py` to prefer unobstructed interior floor tiles (`walkable` and not `TILE_DOOR`) inside enclosed buildings.
  - Add pure helper `truncate_at_word_boundary(text: str, max_len: int) -> str` in `backend/world_sim/text_utils.py` (or `engine.py`) and use it for NPC conversation memory digests (`engine.py`) and player chat memory summaries (`agent.py`), removing raw `|` mid-word slices.
- **Unit Tests (`tests/unit/test_map_and_text.py`):**
  - Verify all 5 enclosed buildings have unobstructed interior floor rows (`by + 1 .. by + bh - 2`) with `roofs[y][x] == -1` and valid A* paths from every zone door to every zone focal point.
  - Verify `truncate_at_word_boundary` never splits a word when spaces exist, preserves short strings untouched, and formats multi-turn NPC memories cleanly without `|`.
- **Property-Based Tests (`tests/pbt/test_map_and_text_pbt.py` with `hypothesis`):**
  - Invariant: for every `(x, y)` in `build_village_map()`, `walkable[y][x] => roofs[y][x] == -1`.
  - Invariant: for every `zone_id` and `villager_index` in `0..100`, `_pick_zone_target_tile(zone_id, villager_index)` returns a walkable tile inside `zone.bounds` with `roofs[y][x] == -1`.
  - Invariant: for arbitrary Unicode strings `s` and `max_len >= 12`, `len(truncate_at_word_boundary(s, max_len)) <= max_len` and output contains zero control characters.
- **Completion Criteria:** 100% pass rate on backend unit and PBT suites.

### Step 2: Cognitive Fast-Fail Circuit Breaker & WebSocket Degraded-State Broadcast (`BUG-02`)
- **Implementation:**
  - Add `CognitiveConfigError(CognitiveDegradedError)` and `CircuitBreaker.trip_open()` in `agents/village_agent/agent.py`; lower default transient `failure_threshold` to `2`; sanitize `last_error` into safe client-facing `cognitiveStatusDetail` strings (never leaking internal paths/secrets).
  - Update `chat_with_villager` in `backend/world_sim/app.py` to broadcast `{"type": "world_tick", "snapshot": sim.get_snapshot()...}` whenever `CognitiveDegradedError` is caught so connected clients immediately synchronize `AI: DEGRADED`.
- **Unit Tests (`tests/unit/test_cognitive_degradation.py`):**
  - Verify missing `GOOGLE_CLOUD_PROJECT` raises `CognitiveConfigError` in 1 attempt (zero retries), immediately flips `cognitive_status == DEGRADED`, and causes `POST /api/v1/villagers/{id}/chat` to return `503` AND push a WS `world_tick` with `cognitiveStatus == "DEGRADED"`.
  - Verify transient failures still retry with bounded attempts, preserve `ONLINE` recovery on subsequent success, and never expose raw tracebacks in `cognitiveStatusDetail`.
- **Property-Based Tests (`tests/pbt/test_circuit_breaker_pbt.py` with `hypothesis`):**
  - State-machine invariant across randomized sequences of `(transient_fail, config_fail, success, guardrail_block, time_advance)`: `guardrail_block` never trips breaker; `config_fail` always leaves `is_healthy() == False`; `success` always resets breaker to `CLOSED`.
- **Agent Evaluation (`tests/evals/`):** Re-run full eval suite confirming `>= 95%` precision, `1.000` groundedness, and `100%` SAIF block rate.
- **Completion Criteria:** 100% pass rate on unit, PBT, and eval suites.

### Step 3: Frontend Reducer, Pause/Resume, Scoped Memory Fetch & Per-Villager State (`BUG-01`, `BUG-02`, `BUG-03`, `BUG-06`, `BUG-07`, `BUG-08`)
- **Implementation:**
  - Update `frontend/src/state/worldReducer.ts`:
    - Add explicit `connectionStatus: ConnectionStatus` alongside `phase`.
    - Stop `TICK_RECEIVED` from wiping `AuthError` or clearing `errorBanner` while `cognitiveStatus === 'DEGRADED'`; surface `snapshot.cognitiveStatusDetail`.
    - Add pure helpers `getLatestRelevantTurnId(transcript, villagerId)` and `resolvePauseToggleSpeed(currentSpeed, lastNonZeroSpeed)`.
  - Update `frontend/src/App.tsx`, `frontend/src/styles.css`, and `frontend/index.html`:
    - Toggle `Pause` / `Resume` cleanly using `lastNonZeroSpeed` (`aria-pressed` on speed buttons, `(Paused)` badge on clock pill).
    - Separate **Connection pill** (`Live` / `Reconnecting` / `Auth Error`) from **AI pill** (`AI: ONLINE` / `AI: DEGRADED`).
    - Scope memory `useEffect` strictly to `[state.selectedVillagerId, latestRelevantTurnId, state.resetGeneration]` with `AbortController`.
    - Isolate `chatDraft` and `chatFeedback` per villager (`Record<string, string>`) and clear both maps completely on `confirmReset`.
    - Render `Village Conversations` newest-first with `Speaker → Listener` labels; show human zone name in Inspector `Now:` line; add compact **Daily Schedule** strip inside Inspector.
    - Add `frontend/public/favicon.svg` + `<link rel="icon" type="image/svg+xml" href="/favicon.svg" />` in `frontend/index.html`; add `id="villager-chat-input"`, `name="villagerChat"`, and `aria-label` on chat `<input>`, plus `role="dialog" aria-modal="true"` on Reset modal.
- **Unit Tests (`frontend/src/state/worldReducer.test.ts` + `frontend/src/App.test.tsx`):**
  - Test Pause/Resume toggle across `1×`, `2×`, `4×`; test `latestRelevantTurnId` ignores unrelated NPC turns and STILL changes past 100 transcript entries when the selected villager speaks; test `TICK_RECEIVED` preserves `AuthError` and reflects `DEGRADED`; test draft/error isolation on villager switch and clearing on reset.
- **Property-Based Tests (`frontend/src/state/worldReducer.pbt.test.ts` with `fast-check`):**
  - Randomized event-stream invariants: `transcript.length <= MAX_TRANSCRIPT_ENTRIES`, `AuthError` is sticky across `TICK_RECEIVED` / `CONNECTION_LOST`, `getLatestRelevantTurnId` returns `null` iff no turn involves `villagerId`, and `resolvePauseToggleSpeed` always toggles `0 <-> {1,2,4}`.
- **Completion Criteria:** 100% pass rate on `vitest` unit + `fast-check` PBT suites and `tsc --noEmit`.

### Step 4: Phaser 3 Responsive Scaling, Bubble Layout/Clamping & Role Icons (`BUG-04`, `BUG-05`, `BUG-07`)
- **Implementation:**
  - Extract pure layout helpers into `frontend/src/game/sceneLayout.ts`:
    - `truncateBubbleText(text, maxLen)` (word-boundary truncation).
    - `computeBubbleLayout(spriteX, spriteY, textW, textH, worldW, worldH)` (dynamic height anchor above head, horizontal clamping inside `[w/2+8, worldW-w/2-8]`, top-edge flip below sprite).
    - `getActivityIcon(activity, role)` (role-specific working icons: Baker `🥖`, Blacksmith `🔨`, Herbalist `🌿`, Librarian `📚`, Farmer `🌾`, Innkeeper `🍲`).
    - `computeFitCameraZoom(viewW, viewH, worldW, worldH)` (responsive cover/fit zoom eliminating huge letterboxing bars).
  - Integrate helpers into `frontend/src/game/VillageScene.ts` and switch Phaser config in `App.tsx` to `Phaser.Scale.RESIZE` with a `Reset View` button in `.map-hint` and zone labels anchored cleanly above rooflines (`by * TILE_SIZE - 10`).
- **Unit Tests (`frontend/src/game/sceneLayout.test.ts`):**
  - Verify role-specific icons for all 6 villagers, word-boundary bubble truncation, edge-case clamping at corners `(0,0)`, `(1024,0)`, `(1024,768)`, and camera fit zoom across `1905×2053`, `1440×900`, and `1024×768`.
- **Property-Based Tests (`frontend/src/game/sceneLayout.pbt.test.ts` with `fast-check`):**
  - Invariant: for any `spriteX ∈ [0, 1024]`, `spriteY ∈ [0, 768]`, `textW ∈ [20, 180]`, `textH ∈ [12, 80]`, the computed bubble bounding box `[x - w/2, x + w/2]` and `[y - h/2, y + h/2]` stays strictly inside `[0, 1024] × [0, 768]` and never overlaps the sprite center `(spriteX, spriteY)`.
- **Completion Criteria:** 100% pass rate on `vitest` unit + `fast-check` PBT suites and production Vite build (`npm run build`).

### Step 5: Security Gates, CodeMender SAST, Full Test Suite & Interactive Browser QA Verification
- **Implementation:**
  - Run `ruff check`, `mypy`, `pytest tests/unit tests/pbt tests/evals`, `npm run test -- --run`, and `npm run build`.
  - Run `validate_waf_saif.py --strict` and `validate_sdlc_gate.py --phase execution --run-tests`.
  - Run CodeMender audit via Unified MCP (`run_codemender_audit`) ensuring zero Critical/High SAST findings.
  - Restart local QA server and run live headless Chrome DevTools verification (`1440×900` and `1024×768`), confirming visually via screenshots + network/console inspection that all 8 bugs (`BUG-01`–`BUG-08`) are fixed with zero console errors and zero `404`s.
- **Unit & PBT Tests:** Full regression run across all backend (`pytest`) and frontend (`vitest`) suites + JUnit/JSON artifact generation under `artifacts/`.
- **Completion Criteria:** 100% passing unit, PBT, eval, SAST, and visual browser QA checks.

### Step 6: Phase 2 Gate Sync, Pull Request Review & Cloud Build Non-Prod Verification
- **Implementation:**
  - Synchronize `SPEC-20261209-GAMEPLAY-UX-FIXES` + `specs/plan/PROGRESS_REPORT_20261209.md`, open `GATE_2_OPERATION` on `hitl_policy_gate`, push `fix/gameplay-browser-qa`, open PR into `main`, run Cloud Build 10-stage verification (`cloudbuild.yaml`) against `world-sim-np-516608`, and verify non-prod Cloud Run revision health.
- **Unit & PBT Tests:** Cloud Build runs full unit + PBT + eval + CodeMender + smoke test pipeline automatically.
- **Completion Criteria:** Passing PR review, 10/10 Cloud Build stages green, and Spanner post-merge spec sync verified.

---

## 10. Plan Progress Tracking & Living Spec Synchronization
- **Progress Report:** Implementation progress, test pass rates (`pytest`, `hypothesis`, `vitest`, `fast-check`, `tests/evals`), and browser QA verification evidence will be tracked in `specs/plan/PROGRESS_REPORT_20261209.md`.
- **Living Spec Sync:** Any schema, map geometry, or UI contract refinement discovered during implementation will be updated in `specs/features/SPEC-20261209-GAMEPLAY-UX-FIXES.md` in the same commit (**Zero Spec Drift**) and synced to Cloud Spanner `SdlcGraph` on merge (`POST /v1/specs/sync`).
- **RCA Log (`GOV-R13`):** All 8 browser QA bugs documented in Section 1.1 and any subsequent test failures will follow the 4-Step RCA protocol logged in `specs/plan/PROGRESS_REPORT_20261209.md`.
