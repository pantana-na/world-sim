# World-Sim: Target Dual-Runtime System Architecture

> **Standalone Interactive Visual Diagram:** Open [`docs/world-sim-architecture.html`](./world-sim-architecture.html) in any browser for the dark-themed interactive SVG topology.

## 1. Inception Summary & Scope

| Dimension | Confirmed Phase 1 Decision |
| :--- | :--- |
| **Repository** | `pantana-na/world-sim` (Greenfield — no legacy baseline) |
| **Workload Type** | `Hybrid` (Real-Time 2D Browser Simulation + Autonomous Multi-Agent AI) |
| **2D Browser Engine** | **Phaser 3** (MIT) + **React + Vite + TypeScript** (Tiled `.json` tilemaps, multi-layer depth sorting, `easystarjs` A* pathfinding, sprite animations, speech bubbles & inspector HUD) |
| **Conversation Model** | Natural multi-turn **NPC-to-NPC** & **Player-to-NPC** text dialogue + transcript log powered by **Gemini 4 Hydrogen** (`gemini-4-hydrogen`) |
| **Runtime Topology** | **Dual-Runtime** co-located in **`asia-southeast1`**: `Cloud Run` (Phaser 3 SPA + FastAPI/WebSocket Deterministic Simulation Engine) + **Vertex AI `agent_runtime`** (ADK 2.0 Villager Cognitive Agents) |
| **Data & Memory Store** | **Cloud Firestore (Native, `asia-southeast1`)** with per-villager memory subcollections (`worlds/{id}/villagers/{vid}/memories`, zero composite indexes, `5.0s` timeout) + in-memory dialogue ring buffer (`0` idle reads/tick); local dev uses SQLite |
| **Zero-Trust Edge** | **Pattern 1B — Direct Cloud Run IAP (`--iap`)** declared in Terraform (`iap_enabled = true`, `roles/iap.httpsResourceAccessor`) + backend ES256 `public_key-jwk` & `iss` JWT verification + CSP headers; zero public IAM, `$0` idle baseline in Non-Prod |
| **Live Non-Prod Endpoint** | `https://world-sim-gateway-nonprod-u7g6uumgtq-as.a.run.app` (`world-sim-np-516608`, revision `world-sim-gateway-nonprod-00002-4gm`, `sha256:8ac793ae1fbefcc8bb77ef6f410599528a42f80b4333ad834b4a6ffb80aff5e8`) |
| **Governing Policy Source** | Live Cloud Spanner `SdlcGraph` via Unified MCP (`query_governing_policies` — 25 active policies verified) |

---

## 2. Target Dual-Runtime Architecture Diagram (Mermaid)

```mermaid
flowchart LR
    subgraph Client["Player Browser (Client SPA)"]
        UI["React + Vite + TypeScript HUD<br/>Inspector • Transcript • Player Chat"]
        Phaser["Phaser 3 (MIT) 2D Engine<br/>Tiled Tilemap • Depth Sort • Speech Bubbles"]
        UI <--> Phaser
    end

    subgraph Edge["Zero-Trust Edge (Pattern 1B — WAF-02)"]
        IAP["Direct Cloud Run IAP (--iap)<br/>Google Identity Auth • Zero allUsers"]
    end

    subgraph GCP["Google Cloud Region: asia-southeast1 (Co-Located — WAF-05)"]
        subgraph CloudRun["Google Cloud Run (cloud_run)"]
            GW["SPA + WebSocket Gateway<br/>x-goog-iap-jwt-assertion • /health & /healthz"]
            Sim["Deterministic Village Sim Engine<br/>World Clock • A* Pathfinding • Daily Routines<br/>Graceful Degradation (WAF-03)"]
            Dispatch["Dialogue & Event Dispatcher<br/>Proximity Triggers • Cooldown Caps (SAIF-DMS)"]
            GW <--> Sim
            Sim <--> Dispatch
        end

        subgraph AgentRuntime["Vertex AI Agent Platform (agent_runtime — ADK 2.0)"]
            Guard["4-Point Model Armor + Cloud DLP<br/>before_agent • before_model • after_tool • after_model"]
            Orch["ADK Village Orchestrator<br/>gemini-4-hydrogen • Context Caching • Max Budgets"]
            Planner["Daily Planner<br/>Subagent"]
            Dialogue["Dialogue<br/>Subagent"]
            Memory["Memory & Reflector<br/>Subagent"]
            Sessions["Managed Sessions / Memory Bank<br/>agentengine:// Sanitized Episodic Memory"]
            Guard <--> Orch
            Orch --> Planner
            Orch --> Dialogue
            Orch --> Memory
            Memory <--> Sessions
        end

        FS[("Cloud Firestore (Native)<br/>World State • Schedules • Transcripts<br/>Vector Memory Index • 90d TTL")]
        Obs["Cloud Monitoring • Trace • Logging<br/>OTel TTFT/FPS • SLO Burn-Rate • Carbon Export"]
        CICD["Cloud Build (SLSA L3) + Infra Manager<br/>CodeMender SAST • /v1/specs/sync • HITL Gates"]
    end

    Client -->|"HTTPS / WSS"| IAP
    IAP -.->|"Verified IAP JWT"| GW
    Dispatch -->|"OIDC + User Auth"| Guard
    Sim <--> FS
    Memory <--> FS
    CloudRun -.-> Obs
    AgentRuntime -.-> Obs
    CICD -.-> CloudRun
    CICD -.-> AgentRuntime
```

---

## 3. Component & Boundary Responsibilities

### 3.1 Browser Client (`Phaser 3 + React/Vite/TypeScript`)
- **2D World Rendering (`Phaser 3`):** Renders a multi-layer Tiled-compatible 2D village map (ground, paths, buildings, roofs with y-depth sorting, props), animated villager sprites, smooth tile-to-tile interpolation, activity badges (e.g., cooking, farming, reading, chatting), and floating speech bubbles.
- **Observer & Player HUD (`React + Tailwind/CSS`):** Displays the simulated village clock (speed controls: pause / 1× / 2× / 4×), clickable villager inspector (bio, traits, current plan, recent memories, mood), live conversation transcript feed, and a **Player-to-NPC chat input** allowing the player to converse naturally with any villager.
- **Zero Client Secrets:** Never embeds model API keys; communicates exclusively over authenticated HTTPS/WebSocket to `cloud_run`.

### 3.2 Deterministic Simulation Plane (`cloud_run` — Python FastAPI + WebSockets)
- **Decoupled Game Loop (`WAF-03`):** Ticks the village clock (e.g., 1 real second = 1 in-game minute), advances A* grid movement paths, detects proximity between idle/socializing villagers, and broadcasts compact state deltas over WebSocket.
- **Graceful Degradation (`WAF-03`, `GOV-R13`):** If `agent_runtime` or `gemini-4-hydrogen` experiences elevated latency or transient `429`/`503` errors, the simulation loop never stalls or fabricates fake LLM dialogue; villagers continue their scheduled physical routines and surface an explicit `cognitive_status: "DEGRADED"` badge until upstream recovers.
- **Execution & Cost Budgets (`SAIF-DMS`, `WAF-04`):** Enforces per-villager conversation cooldowns, max turns per dialogue (e.g., 6 turns), max concurrent LLM requests, and player message rate limiting before calling `agent_runtime`.
- **Health Probes (`WAF-01`):** Exposes dual `GET /health` (shallow liveness) and `GET /healthz` (deep readiness verifying Firestore & `agent_runtime` reachability).

### 3.3 Cognitive & Conversation Plane (`agent_runtime` — Google ADK 2.0 + `gemini-4-hydrogen`)
- **Village Orchestrator (`gemini-4-hydrogen`):** Routes cognitive requests across three focused subagents using **Vertex AI Context Caching** (50%–90% prompt token reduction across shared village map lore and immutable villager personas):
  1. **Daily Planner Subagent:** Generates/revises time-blocked daily schedules based on persona, time of day, weather, and recent reflections (strictly read-only world query tools).
  2. **Natural Dialogue Subagent:** Conducts multi-turn NPC-to-NPC and Player-to-NPC conversations grounded in both participants' personas, current activity, and top-K relevant memories.
  3. **Memory & Reflection Subagent:** Summarizes completed conversations and events into importance-scored episodic memories and periodic high-level reflections stored in Firestore + `agentengine://`.
- **4-Point SAIF 2.0 Guardrails (`SAIF-PIJ`, `SAIF-EDH`, `SAIF-RAC`):**
  1. `before_agent_callback` / `before_model_callback`: **Model Armor** screens player chat inputs for direct prompt injection/jailbreaks + **Cloud DLP (`sdpSettings`)** tokenizes any accidental PII before prompts reach the model or logs.
  2. `after_tool_callback`: **Model Armor** scans retrieved Firestore memory chunks for **Indirect Prompt Injection / Memory Poisoning (`DP`/`PIJ`)** before injecting memories into the reasoning context.
  3. `after_model_callback`: **Cloud DLP** scrubs outputs and enforces strict plain-text/Markdown safety (zero unapproved external URLs) before returning dialogue to the browser HUD.
  4. **Anti-Confused-Deputy (`SAIF-RAC`):** Propagates authenticated player identity (`x-goog-iap-jwt-assertion` email) alongside attested agent identity; villager agents have **no** arbitrary code/shell/external network tools.

---

## 4. Live Cloud Spanner Governing Policy Alignment

All architectural decisions above directly satisfy the live policies retrieved from Cloud Spanner (`SdlcGraph`) via Unified MCP `query_governing_policies`:

| Policy ID | Framework | Architectural Control in `world-sim` |
| :--- | :--- | :--- |
| **`WAF-01`** | GCP-WAF | Terraform Infrastructure Manager IaC, Cloud Build CI/CD, dual `/health` & `/healthz`, OpenTelemetry traces, SLO burn-rate alerts. |
| **`WAF-02`** | GCP-WAF | Zero `allUsers` / `allAuthenticatedUsers`; Pattern 1B Direct Cloud Run IAP (`--iap`) + backend JWT verification; least-privilege per-tier SAs. |
| **`WAF-03`** | GCP-WAF | Deterministic simulation loop decoupled from LLM latency; circuit breaker + bounded retries with jitter; transparent `DEGRADED` status (zero fake fallbacks). |
| **`WAF-04`** | GCP-WAF | Non-prod scale-to-zero (`min-instances=0`), Vertex AI Context Caching, dialogue cooldown budgets, FinOps resource labels (`env`, `service`, `owner`, `cost_center`). |
| **`WAF-05`** | GCP-WAF | Co-located `asia-southeast1` Cloud Run + `agent_runtime` + Firestore + Model Armor; WebSocket delta streaming (`X-Accel-Buffering: no`) & Startup CPU Boost. |
| **`WAF-06`** | GCP-WAF | Single-model `gemini-4-hydrogen` efficiency, Context Caching, scale-to-zero idle compute, 90-day Firestore conversation/memory TTL hygiene. |
| **`SAIF-PIJ`** | SAIF-2.0 | 4-point Model Armor callbacks across `before_agent`, `before_model`, `after_tool` (anti-memory-poisoning), and `after_model`. |
| **`SAIF-EDH`** | SAIF-2.0 | Bound Cloud DLP (`sdpSettings`) de-identification before prompts enter LLM context, caches, sessions, or Cloud Logging. |
| **`SAIF-RAC`** | SAIF-2.0 | Read-only planning/dialogue tools, authenticated IAP human controller binding, zero shell/unbounded write tools, PR-only promotion + externalized HITL gates. |
| **`SAIF-DMS`** | SAIF-2.0 | Hard `max_llm_calls`, max dialogue turns, per-villager cooldown windows, and player chat rate limits. |
| **`SAIF-MST`** | SAIF-2.0 | CodeMender SAST pre-build gate, Artifact Analysis CVE scan, SLSA Level 3 provenance, SHA-256 pinned base images. |
| **`GOV-R13`** | AI-SDLC | Mandatory 4-Step RCA + stakeholder `ask_question` on any failing Unit/PBT/Eval test; zero synthetic fallback workarounds. |

---

## 5. Key Trade-Off ADRs (Phase 1 Baseline)

1. **ADR-01 — Phaser 3 over Excalibur.js / PixiJS v8:** Selected **Phaser 3 (MIT)** paired with React/Vite/TypeScript for native Tiled `.json` tilemap layers, built-in camera/depth sorting, and mature A* grid pathfinding integration (`easystarjs`), accelerating delivery of a rich 2D village simulation over building custom PixiJS game-loop primitives.
2. **ADR-02 — Dual-Runtime (`cloud_run` + `agent_runtime`) over Monolithic LLM Calls:** Decoupling the deterministic 2D simulation loop on `Cloud Run` from ADK 2.0 `gemini-4-hydrogen` cognition on `agent_runtime` prevents LLM tail latency from stuttering gameplay while isolating Model Armor/DLP guardrails and token budgets.
3. **ADR-03 — Pattern 1B Direct Cloud Run IAP over Pattern 1A ALB+Cloud Armor (Non-Prod / Team Default):** Uses Direct Cloud Run IAP (`--iap`) with mandatory backend `x-goog-iap-jwt-assertion` validation to achieve a `$0` idle baseline (`min-instances=0`) while preserving strict Zero-Trust authentication (`WAF-02`). Upgradeable to Pattern 1A or Pattern 2 (Google Sign-In + Cloud Armor) for public multi-player production.
