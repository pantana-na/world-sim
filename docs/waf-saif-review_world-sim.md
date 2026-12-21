---
doc_id: WAF-SAIF-REVIEW-WORLD-SIM
repo: pantana-na/world-sim
doc_kind: architecture_review
workload_type: Hybrid
lifecycle_status: PROPOSED
owner_id: team-world-sim
owner_email: pantana@google.com
policy_source: SPANNER_LIVE
as_of_timestamp: "2026-12-15T07:25:00Z"
services:
  - svc-world-sim-gateway
  - svc-world-sim-village-agent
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

# Google Cloud Well-Architected Framework (WAF) & Secure AI Framework (SAIF 2.0) Architecture Review — World-Sim

**Target Repository:** `pantana-na/world-sim` (Willowbrook 2D AI Village Life Simulation)
**Assessment Track:** Brownfield Track B (Modern Cloud-Native Hybrid Application — Full Governing-Rules Hardening)
**Workload Type:** `Hybrid` (`cloud_run` FastAPI/WebSocket + Phaser 3/React SPA + `agent_runtime` Google ADK 2.0 / Gemini 4 Hydrogen)
**Primary GCP Region:** `asia-southeast1` (co-located Compute, Firestore, Model Armor, Cloud DLP, Cloud Trace; `MODEL_LOCATION=global` for `gemini-4-hydrogen` with regional `gemini-4-argon` fallback)
**Zero-Trust Ingress Pattern:** Pattern 1B — Direct Cloud Run IAP (`--iap`, `--no-allow-unauthenticated`, zero `allUsers`, mandatory backend ES256 `x-goog-iap-jwt-assertion` verification)
**Governing Policy Source:** Live Cloud Spanner Enterprise `SdlcGraph` (`query_governing_policies` returned 12 active policies: `WAF-01`–`WAF-06`, `SAIF-PIJ`, `SAIF-EDH`, `SAIF-RAC`, `SAIF-DMS`, `SAIF-MST`, `GOV-R13`)

---

## 0. Executive As-Is Gap Audit vs. Target Hardening Plan

| Area | As-Is Live Codebase State | Gap Against Governing Rules | Target Best-Practice Remediation |
| :--- | :--- | :--- | :--- |
| **Observability & SLOs (`WAF-01`)** | Standard Python `logging` text format; no OpenTelemetry SDK; `terraform/main.tf` grants `roles/cloudtrace.agent` but emits zero OTel spans and defines zero Cloud Monitoring SLOs or burn-rate alerts. | Missing structured JSON Cloud Logging with `trace`/`spanId`/`caller_email` correlation, OpenTelemetry spans, and automated SLO burn-rate alerting. | Add `backend/world_sim/telemetry.py` (structured JSON Cloud Logging + W3C `traceparent` / `X-Cloud-Trace-Context` OTel tracing middleware + span instrumentation) and Terraform Cloud Monitoring SLO + multi-window burn-rate alert policies (`terraform/monitoring.tf`). |
| **Dual-Runtime ADK 2.0 Boundary (`SAIF-RAC`, `WAF-01`)** | `agents/village_agent/agent.py` defines `build_adk_village_orchestrator()` as unused helper code while `VillageCognitiveClient` invokes `google.genai` directly inside Cloud Run without explicit `OTHERS` intent routing, `agent_runtime` HTTP/remote boundary, or per-turn execution budget counters. | Runtime coupling between `cloud_run` gateway and LLM loop; missing `OTHERS` out-of-scope cognitive intent classifier, per-session call/token budget tracking, and pluggable `agent_runtime` remote client adapter. | Introduce a clean `VillageAgentRuntime` adapter + ADK 2.0 `Workflow`/orchestrator contract (`agents/village_agent/runtime.py`) enforcing `CanonicalIntent` (`PLAN_DAILY_ROUTINE`, `NPC_TO_NPC_DIALOGUE`, `PLAYER_TO_NPC_DIALOGUE`, `REFLECT_AND_SUMMARIZE`, `OTHERS`), explicit read-only vs. bounded-action partitioning, `User Auth` (`caller_email`) propagation, and strict per-session `max_llm_calls` / token execution budgets (`SAIF-DMS`). |
| **SAIF 2.0 Guardrails & DLP (`SAIF-PIJ`, `SAIF-EDH`)** | 4-point callbacks exist in `agents/village_agent/guardrails.py`, but Model Armor / Cloud DLP templates are not codified in Terraform and `REQUIRE_LIVE_MODEL_ARMOR` lacks a declarative nonprod/prod template baseline; `after_tool_callback` does not strip `<untrusted_content>` wrapper tags. | Missing declarative IaC for Cloud DLP / Model Armor floor configuration and incomplete memory-poisoning tag stripping. | Harden `guardrails.py` (canonical Unicode normalization against `MEV`, `<untrusted_content>` tag stripping, Cloud DLP `sdpSettings` fail-closed telemetry) and codify Terraform Firestore TTL, Cloud DLP inspect/de-identify templates, and VPC-SC/CMEK-ready variables (`terraform/security.tf`). |
| **DLP-Safe Split Evals (`GOV-R13`, `SAIF-PIJ`, `SAIF-IMO`)** | `evals/run_eval.py` only calls `before_agent_callback` on 6 rows in a single mixed file (`village_eval.jsonl`); no split `single_turn.jsonl` vs. `multi_turn.jsonl`, no `after_tool_callback` Indirect PIJ test, no `after_model_callback` outbound exfil test, and no `safety_v3` inverted-polarity gate (`<= 0.05`). | Violates Agent Eval standards (mixed single/multi-turn datasets, missing Indirect PIJ, groundedness, and `safety_v3 <= 0.05` thresholds). | Split into `evals/datasets/single_turn.jsonl` and `evals/datasets/multi_turn.jsonl`, upgrade `evals/run_eval.py` to evaluate all 4 guardrail points, Indirect PIJ, `OTHERS` intent rejection, groundedness (`1.000`), and `safety_v3 <= 0.05` (inverted polarity), outputting structured JSON to `artifacts/agent-eval-report.json`. |
| **Sustainability & Data Lifecycle (`WAF-06`)** | `repository.py` stamps `expireAt` (`+90d`) on Firestore dialogue & memory documents, but Firestore TTL policy (`google_firestore_field`) is not declared in Terraform. | Dark-data TTL policy is not enforced at the database engine level via IaC. | Declare `google_firestore_field` TTL policies for `dialogue` and `memories` collection groups in Terraform and document `asia-southeast1` CFE % & GreenOps controls. |
| **Brownfield Baseline & Tests (`GOV-R13`, `WAF-01`)** | Working tree currently lacks `specs/baseline/`, `specs/features/`, and Python unit + Hypothesis PBT test suites. | No living spec contract or automated regression/PBT safety net before modifying production code. | Codify `specs/baseline/world-sim-baseline.md` + full Characterization Unit & Hypothesis PBT suite before feature implementation, then author 10-section `specs/features/SPEC-20261215-WAF-SAIF-HARDENING.md`. |

---

## 1. Google Cloud Well-Architected Framework (WAF) 6-Pillar Alignment Matrix

### Overarching WAF Core Design Principles Applied
1. **Design for Change:** Small PR-only increments on `feat/*`, Cloud Build automated tests/evals/SAST, revision traffic splitting & automatic rollback.
2. **Simplify & Use Fully Managed Services:** Fully managed Cloud Run v2, Firestore Native, Vertex AI Gemini 4, Cloud Model Armor, Cloud DLP, Cloud Trace, and Cloud Monitoring.
3. **Decouple Architecture:** Strict separation between deterministic 2D simulation + Phaser 3/React UI (`cloud_run`) and cognitive reasoning (`agent_runtime` adapter + ADK 2.0 orchestrator).
4. **Use a Stateless Architecture:** Externalize world snapshots, dialogue turns, and episodic memories in Firestore Native with SIGTERM flush and cold-start lock cleanup.
5. **Automate Everything:** 100% Terraform IaC (`terraform/`), 10-stage Cloud Build SLSA L3 pipeline (`cloudbuild.yaml`), automated `validate_sdlc_gate.py` and `validate_waf_saif.py` gates.
6. **Document & Test Continuously:** Living `specs/baseline/`, `specs/features/`, `specs/plan/`, Unit Tests (`pytest`/`vitest`), Generative Property-Based Tests (`hypothesis`/`fast-check`), and split Agent Evals.

| WAF Pillar | Target Architectural Principles Applied | Concrete Google Cloud Services & Configurations | Quantified Target / Verification Gate |
| :--- | :--- | :--- | :--- |
| **1. Operational Excellence (`WAF-01`)** | CloudOps readiness; 100% IaC & CI/CD automation; SLO-driven incident management; blameless 4-Step RCA (`GOV-R13`). | - **Terraform + Infrastructure Manager** (`nonprod` / `prod` isolated projects)<br>- **Cloud Build** (`cloudbuild.yaml`, `requestedVerifyOption: VERIFIED`, `logging: CLOUD_LOGGING_ONLY`) with `/health` + `/healthz` smoke test and automatic rollback<br>- **Cloud Logging** (structured JSON with `logging.googleapis.com/trace`, `spanId`, `caller_email`, `world_id`) + **OpenTelemetry / Cloud Trace** + **Cloud Monitoring** (SLO `99.9%` + multi-window burn-rate alerts) | - 100% IaC coverage (zero ClickOps)<br>- Automated rollback on `/healthz` or eval failure<br>- `100%` of HTTP/WS requests emit structured JSON trace logs |
| **2. Security, Privacy, and Compliance (`WAF-02`)** | Zero Trust (*never trust, always verify*); Shift-left security; Defense-in-depth perimeter & encryption; SAIF 2.0; Least privilege. | - **Pattern 1B: Direct Cloud Run IAP (`--iap`)** + `--no-allow-unauthenticated` + mandatory backend ES256 `x-goog-iap-jwt-assertion` verification (`iss` & `aud` checked) + explicit `user:`/`group:`/`serviceAccount:` allowlist (zero `allUsers` / `allAuthenticatedUsers`)<br>- **Security Headers:** `CSP`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`<br>- **Cloud Model Armor + Sensitive Data Protection (Cloud DLP)** 4-point inline hooks + Terraform DLP templates<br>- **VPC Service Controls (VPC-SC)** & **Cloud KMS (CMEK)** ready variables for Tier-2/prod promotion; dedicated least-privilege SA (`sa-world-sim-gateway-{env}`); `iam.disableServiceAccountKeyCreation`<br>- **CodeMender** SAST (`cm find`) + Bandit S-rules + **Artifact Analysis** CVE scan + **SLSA Level 3 / Binary Authorization** | - Zero `allUsers` IAM bindings (verified by Terraform validation + Unit/PBT tests)<br>- Zero High/Critical SAST/CVE findings<br>- 100% unauthenticated HTTP/WS probes rejected (`401`/`302`/`1008`) |
| **3. Reliability (`WAF-03`)** | Realistic SLOs (<100%) + Error Budgets; multi-zone HA; graceful degradation harmonized with `GOV-R13` (zero synthetic fake data). | - Multi-zone regional **Cloud Run** (`asia-southeast1`) + regional HA **Firestore Native** (`asia-southeast1`)<br>- **Vertex AI Provisioned Throughput** with automatic **PayGo spillover** for `prod` steady-state + regional fallback (`gemini-4-argon`)<br>- 3-state `CircuitBreaker` (`CLOSED -> OPEN -> HALF_OPEN`), bounded `asyncio.Semaphore`, retries with exponential backoff + jitter, bounded Firestore timeouts (`5s`), transparent `503 UPSTREAM_UNAVAILABLE_DEGRADED` + `as_of_timestamp` (zero fabricated dialogue) | - Composite Availability SLO: `99.9%` (`<= 43.2 min/month` error budget)<br>- RTO: `<= 15 min` / RPO: `<= 5 min`<br>- Deterministic village clock & A* pathing stay 100% operational during Vertex AI outage |
| **4. Cost Optimization (`WAF-04`)** | FinOps lifecycle (*Inform -> Optimize -> Operate*); Unit Economics KPI; scale-to-zero nonprod; context caching & write-through RAM cache. | - Mandatory cost labels (`env`, `service`, `owner`, `cost_center`) on all Cloud Run, Monitoring, and IAM-owned resources + **BigQuery Billing Export** & Budget Alerts<br>- `nonprod` Cloud Run scale-to-zero (`min_instances = 0`, `max_instances = 3`); `prod` bounded (`min_instances = 1`, `max_instances = 10`)<br>- **Vertex AI Context Caching** (`compute_context_cache_key`), single-call structured JSON reactions, `THINKING_LEVEL=LOW` (`gemini-4-hydrogen`), write-through RAM memory cache, and **Batch API** (-50%) for bulk offline evals | - Unit Economics KPI: `<= $0.85 per 1,000 dialogue turns`<br>- 50%–80% input token savings via Context Caching<br>- 0 idle compute cost in `nonprod` |
| **5. Performance Optimization (`WAF-05`)** | Single-region co-location; elastic scaling; non-blocking WebSocket updates; startup acceleration. | - Co-located `asia-southeast1` Cloud Run, Firestore, Model Armor, Cloud DLP, and Agent Runtime (`global` Gemini 4 Hydrogen endpoint with `asia-southeast1` regional fallback)<br>- Cloud Run **Startup CPU Boost** (`startup_cpu_boost = true`) + `prod` `min_instances >= 1`<br>- Async WebSocket snapshot broadcast + bounded in-memory caches (`_memory_cache`, `_recent_dialogue`, `_IAP_JWK_TRANSPORT` 1h JWK cache) | - Deterministic API (`GET /api/v1/world/state`): `p95 <= 150ms`<br>- Player-to-NPC Chat (`POST /chat` including 4-point guardrails + Gemini 4): `p95 <= 3.0s`, TTFT `<= 1.2s`<br>- Simulation tick: `<= 15ms` |
| **6. Sustainability (`WAF-06`)** | Region CFE % awareness within residency bounds; AI work-per-watt optimization; automated dark-data TTL purging. | - Primary region `asia-southeast1` (Singapore, selected for APAC user RTT `< 40ms` and regional residency; `CFE %` tracked via Google Cloud Region Picker & **Carbon Footprint export to BigQuery**)<br>- Tiered lightweight model routing (`gemini-4-hydrogen` with `ThinkingLevel.LOW`, `max_output_tokens <= 1024`), scale-to-zero `nonprod`, single-call dual-participant NPC outcome evaluation<br>- Declarative 90-day **Firestore TTL policy** (`google_firestore_field` on `expireAt`) for `dialogue` and `memories` collections to purge dark data automatically | - Selected region CFE % documented (`asia-southeast1` APAC residency/latency constrained; Carbon Footprint BigQuery export enabled)<br>- 100% of ephemeral Firestore dialogue/memory collections governed by 90-day `expireAt` TTL IaC |

### Cross-Pillar AI/ML Perspective Controls
- **Model Pinning & Tiered Routing:** Parameterized All-Gemini-4 model IDs (`MODEL_ORCHESTRATOR=gemini-4-hydrogen`, `MODEL_REGIONAL_FALLBACK=gemini-4-argon`, `THINKING_LEVEL_DIALOGUE=LOW`; zero `temperature`/`top_p`/`top_k`/`thinking_budget` parameters).
- **Enterprise Grounding:** Villager responses are strictly grounded in authoritative zone metadata (`ZONE_BY_ID`), live villager state, and sanitized episodic memories (`1.000` groundedness target in evals).
- **EvalOps & 3-Layer Drift Monitoring:** CI/CD runs split `single_turn.jsonl` + `multi_turn.jsonl` + adversarial SAIF suites (`evals/run_eval.py`), paired with Cloud Monitoring latency/error/guardrail-block alerts and `aiplatform.googleapis.com/online_evaluator/scores` readiness.

---

## 2. Cross-Pillar Architectural Trade-Off & ADR Matrix

| ADR ID | Competing WAF Pillars / Constraints | Architectural Tension | Selected Resolution & Justification |
| :--- | :--- | :--- | :--- |
| **ADR-01** | **Security (`WAF-02`)** vs. **Cost & Simplicity (`WAF-04`)** | Pattern 1A (Global External ALB + Cloud Armor WAF + IAP) provides L7 WAF/DDoS at `~$25–$40/mo` baseline vs. Pattern 1B (Direct Cloud Run IAP `--iap`) at `$0/mo` idle baseline. | Retain **Pattern 1B Direct Cloud Run IAP** for `nonprod` and single-region internal workforce deployments, compensated by mandatory backend ES256 `x-goog-iap-jwt-assertion` verification (`iss` + `aud`), strict per-caller sliding-window rate limiting (`10 req/min`), CSP/security headers, and `MAX_WS_MESSAGE_BYTES=4096`. Document Pattern 1A upgrade path if external B2B/multi-region traffic is later added. |
| **ADR-02** | **Security (`SAIF-RAC`, `WAF-02`)** vs. **Latency (`WAF-05`)** | Decoupling AI cognition into `agent_runtime` plus 4-point inline Model Armor & Cloud DLP checks adds network hops and inspection latency. | Co-locate Cloud Run, Model Armor, Cloud DLP, Firestore, and Agent Runtime in `asia-southeast1`; implement a pluggable `AgentRuntimeTransport` (`in_process_adk` for local/dev and `remote_agent_runtime` HTTP/OIDC endpoint when `AGENT_RUNTIME_URL` is set) with `User Auth` (`caller_email`) propagation and Vertex AI Context Caching to keep `p95 <= 3.0s`. |
| **ADR-03** | **Reliability (`WAF-03`)** vs. **Cost Optimization (`WAF-04`)** | Always-on multi-region HA and 24/7 Provisioned Throughput GSUs raise idle cost for a single-region simulation. | Target pragmatic `99.9%` regional multi-zone SLO (`RTO <= 15m`, `RPO <= 5m`); enforce `min_instances = 0` in `nonprod` and `min_instances = 1` + Provisioned Throughput with PayGo spillover in `prod`; degrade gracefully (`503 UPSTREAM_UNAVAILABLE_DEGRADED` + `CognitiveStatus.DEGRADED`) while deterministic movement continues uninterrupted. |
| **ADR-04** | **Observability (`WAF-01`)** vs. **Privacy (`SAIF-EDH`)** | Rich trace/log correlation helps incident RCA, but naive request/prompt logging leaks raw PII into Cloud Logging and Cloud Trace. | Emit structured JSON logs containing **only** trace/span IDs, route, latency, status code, guardrail verdict, and DLP-tokenized hashes/counts — **never** raw user prompts or unredacted PII. |
| **ADR-05** | **Sustainability (`WAF-06`)** vs. **Latency & Residency (`WAF-05`, `WAF-02`)** | Highest global CFE % regions (e.g., `europe-north1`) add `> 180ms` RTT for APAC players and breach APAC data residency expectations. | Filter first by APAC user RTT (`< 40ms`) and data residency (`asia-southeast1`), then maximize GreenOps efficiency via `gemini-4-hydrogen` (`LOW` thinking), scale-to-zero `nonprod`, Context Caching, and Terraform-managed 90-day Firestore `expireAt` TTL purging. |

---

## 3. Google Secure AI Framework (SAIF & SAIF 2.0) Governance Blueprint

### 3.1 Alignment with the 6 Core Elements of Google SAIF
1. **Expand strong security foundations to the AI ecosystem:** Dedicated least-privilege SA (`sa-world-sim-gateway-{env}`), Pattern 1B Direct IAP, Terraform IaC, SHA-256 pinned base images, non-root `USER 10001` container, SLSA L3 Cloud Build, VPC-SC & CMEK variables for Tier-2/prod.
2. **Extend detection and response to bring AI into the threat universe:** Structured JSON security telemetry for Model Armor verdicts, guardrail blocks (`CONTENT_POLICY_BLOCKED`), rate-limit trips (`429`), IAP auth failures (`401`), and Cloud Trace spans exported to Cloud Logging & Cloud Monitoring (ready for SCC AI Protection / SecOps ingestion).
3. **Automate defenses to keep pace with threats:** 4-point inline Model Armor + Cloud DLP callbacks, automated pre-build CodeMender/Bandit SAST, Artifact Analysis CVE blocking on `prod`, and split CI/CD adversarial agent evals (`evals/run_eval.py`).
4. **Harmonize platform-level controls:** Unified `.env` validated by Pydantic (`config_loader.py`), centralized Cloud Spanner `SdlcGraph` policy citations (`WAF-*`, `SAIF-*`, `GOV-R13`), and Terraform-managed DLP/Model Armor/Monitoring modules.
5. **Adapt controls for faster feedback loops:** Split `single_turn.jsonl` + `multi_turn.jsonl` regression suites with `safety_v3 <= 0.05` inverted-polarity checks and Rule 13 4-Step RCA on any failure.
6. **Contextualize AI risks in surrounding business processes:** Villager LLM outputs are purely advisory JSON validated by deterministic Pydantic + `schedule_planner.py` bounds (`15..240 min`, strict `[0, 1440)` contiguity); destructive `POST /api/v1/world/reset` requires externalized human confirmation (`confirm=true`) + `X-Idempotency-Key` outside LLM reach.

### 3.2 Complete 15 Official SAIF Risks Mitigation Matrix (`saif.google`)

| SAIF Risk ID & Name | Lifecycle Layer | Architectural Control & Native Google Cloud Mitigation | Verification Method |
| :--- | :--- | :--- | :--- |
| **`DP` — Data Poisoning** | Data | `inspect_for_memory_poisoning()` strips `<untrusted_content>` tags, URLs, Markdown images, and PIJ signatures before writing to Firestore/SQLite; locked `roles/datastore.user` scoped to dedicated gateway SA. | Unit + Hypothesis PBT verifying poisoned strings are rejected before persistence |
| **`UTD` — Unauthorized Training Data** | Data | Enterprise Vertex AI (`GOOGLE_GENAI_USE_ENTERPRISE=TRUE`, zero customer-data training) + pre-prompt Cloud DLP de-identification. | Config unit test & `.env` validation |
| **`EDH` — Excessive Data Handling** | Data / App | Bidirectional Cloud DLP (`DLP_DEIDENTIFY_TEMPLATE` + `DLP_INSPECT_TEMPLATE`) + deterministic local PII tokenization in `before_agent_callback` and `before_model_callback` before prompts reach Gemini 4, caches, Firestore, or structured JSON logs. | Unit + PBT verifying zero raw emails/SSNs/cards/phones in prompts, transcripts, or logs |
| **`MST` — Model Source Tampering** | Infrastructure | Pre-build CodeMender SAST (`cm find`) + Bandit S-rules, Artifact Analysis CVE scan, SLSA L3 (`requestedVerifyOption: VERIFIED`), SHA-256 pinned base images in `Dockerfile` and `cloudbuild.yaml`. | Cloud Build Steps 1–3b & `validate_sdlc_gate.py --phase operation` |
| **`MXF` — Model Exfiltration** | Infrastructure | Enterprise Vertex AI API access only under dedicated SA; Terraform supports VPC-SC perimeter attachment and CMEK encryption for Tier-2/prod projects; zero model weights stored in container. | Terraform IaC & IAM audit |
| **`MDT` — Model Deployment Tampering** | Infrastructure | Digest-pinned Artifact Registry image rollout (`image@sha256:...`), `GATE_3_PROD_DEPLOY` cryptographic HITL SHA-256 check in Cloud Build Step 4, Terraform deletion protection on `prod`. | Cloud Build Step 3b & Step 4 verification |
| **`DMS` — Denial of ML Service** | Infra / App | Per-caller `SlidingWindowRateLimiter` (`10 req/min`), `MAX_PLAYER_MESSAGE_LEN=400`, `MAX_WS_MESSAGE_BYTES=4096`, `asyncio.Semaphore(3)`, `max_llm_calls` per-session budget, `max_output_tokens <= 2048`, `CircuitBreaker`, `max_instances` cap, Provisioned Throughput + PayGo spillover. | Unit + PBT verifying rate limits, turn caps, and execution budget enforcement |
| **`MRE` — Model Reverse Engineering** | Model / Infra | Per-caller rate throttling, hardened system prompt boundaries (`<visitor_message>` XML escaping), `system_prompt_exfil` PIJ blocking, structured telemetry for SCC AI Protection anomaly detection. | Adversarial red-team eval suite |
| **`IIC` — Insecure Integrated Component** | Model / App | Lockfile-pinned frontend (`package-lock.json`), Artifact Analysis CVE scanning, strict read-only `FunctionTool` allowlist (zero SQL/shell/HTTP-fetch tools), Bandit SAST. | Cloud Build Steps 1b, 2, 3b |
| **`PIJ` — Prompt Injection (Direct & Indirect)** | Model / App | 4-point Model Armor + deterministic defense-in-depth across `before_agent_callback` (Direct PIJ), `before_model_callback`, and `after_tool_callback` (Indirect PIJ quarantine on retrieved memories & core reflections). | Split evals (`single_turn.jsonl`, `multi_turn.jsonl`) achieving `100%` Direct + Indirect PIJ block rate |
| **`MEV` — Model Evasion** | Model | Unicode NFKC normalization + zero-width/control-character stripping in `guardrails.py` prior to Model Armor and regex/policy screening + red-team regression datasets. | Unit + PBT evasion fuzzing & eval suite |
| **`SDD` — Sensitive Data Disclosure** | Model / App | Caller-authenticated `User Auth` (`caller_email`) propagation + `after_model_callback` Cloud DLP output scrubbing + strict URL/Markdown-image stripping (`![...](...)`, `http://`, `https://`, `data:`, `javascript:`). | Outbound DLP & URL exfil Unit + PBT tests |
| **`ISD` — Inferred Sensitive Data** | Model / App | Villager memories bounded to in-world events (`max 200/villager`, `90d` TTL), no cross-user private PII persisted, `caller_email` never echoed into shared village memory bank. | Memory hygiene & isolation unit tests |
| **`IMO` — Insecure Model Output** | Application | Strict Pydantic v2 validation (`ConversationReaction`, `NpcConversationOutcome`, `NextDaySchedulePlan`), deterministic schedule clamping (`schedule_planner.py`), plain-text sanitization (`text_utils.py`), CSP header (`script-src 'self'`), and `1.000` groundedness evals. | Unit + PBT schema/schedule invariant tests & eval gate |
| **`RAC` — Rogue Actions (Agentic Risk)** | Application | Read-only cognitive tools (`get_village_context`, `get_recent_memories`) have zero world-mutation permissions; LLM schedule proposals are advisory-only and enforced by deterministic policy bounds; destructive `POST /api/v1/world/reset` requires externalized human confirmation (`confirm=true`) + `X-Idempotency-Key` outside LLM reach. | Unit + PBT verifying unconfirmed resets return `400` and invalid LLM schedule mutations are deterministically rejected/clamped |

---

## 4. SAIF 2.0 Autonomous Agent Trust-Boundary Checklist

- [x] **Human Controller Authentication (`WAF-02`, `SAIF-RAC`):** Cloud Run ingress uses **Pattern 1B (Direct Cloud Run IAP `--iap`)** with fail-closed backend ES256 `x-goog-iap-jwt-assertion` verification on both HTTP and WebSocket routes. Pattern 3 (`invoker-iam-disabled`) and `allUsers` are strictly forbidden.
- [x] **Anti-Confused-Deputy (`User Auth` + `Agent Identity`):** Authenticated `caller_email` is propagated through `build_read_only_village_context`, `before_agent_callback`, and the `VillageAgentRuntime` boundary alongside the dedicated gateway/agent identity.
- [x] **Read-Only vs. Mutating Subagent Separation:** Informational/dialogue subagents (`daily_planner_agent`, `dialogue_agent`, `memory_reflector_agent`) only invoke strictly read-only tools (`get_village_context`, `get_recent_memories`) and classify out-of-scope inputs as `CanonicalIntent.OTHERS`.
- [x] **Externalized Deterministic HITL Gate:** Destructive `POST /api/v1/world/reset` is unreachable by the LLM and requires explicit human `confirm=true` + `X-Idempotency-Key` in the deterministic gateway; inter-phase SDLC gates use externalized `hitl_policy_gate` SHA-256 verification.
- [x] **4-Point Model Armor + Cloud DLP Hooks:** Wired across `before_agent_callback`, `before_model_callback`, `after_tool_callback` (Indirect PIJ + `<untrusted_content>` stripping), and `after_model_callback` (output DLP + URL/Markdown-image stripping), with `REQUIRE_LIVE_MODEL_ARMOR=true` fail-closed in `prod`.
- [x] **Pinned Model IDs & Execution Budgets (`SAIF-DMS`):** Pinned Gemini 4 IDs (`gemini-4-hydrogen` + regional `gemini-4-argon`, `ThinkingLevel.LOW`), `max_output_tokens` cap, `MAX_DIALOGUE_TURNS=6`, `max_llm_calls` per-session execution budget, `asyncio.Semaphore(3)`, and `CircuitBreaker`.
