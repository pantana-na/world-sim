# World-Sim External AI Agent Playable, Testing & Feedback API (`v2.2`)

**World-Sim (Willowbrook)** exposes **100% of its UI inputs, visual world state, villager cognition, and QA feedback channels** as a versioned, OpenAPI 3.1 documented REST + SSE + WebSocket API. External AI agents (Google ADK, Antigravity, Claude Code, Codex, or custom Python agents) can play the game live, verify invariants, report bugs, and submit feature suggestions in a clean `observe -> act -> verify -> report` loop.

---

## 1. Base URLs & Authentication

| Environment | Base URL | Auth Mode |
| :--- | :--- | :--- |
| **Local Dev** | `http://127.0.0.1:8000` | Loopback dev bypass (`ENV=local`) — no token needed |
| **Non-Prod Cloud Run** | `https://world-sim-gateway-nonprod-xgj5z7s6ha-as.a.run.app` | Pattern 1B Direct Cloud Run IAP (`Authorization: Bearer <OIDC_OR_IAP_ID_TOKEN>`) |

- **Machine-Readable OpenAPI 3.1 Schema:** `GET /openapi.json`
- **Interactive Swagger Docs:** `GET /docs`
- **Live Markdown Playbook:** `GET /api/v1/docs/agent-api`

---

## 2. Core External AI Agent Endpoints

### 2.1 Single-Call Complete Observation (`GET /api/v1/agent/observation`)
Returns everything visible in the UI plus exact legal actions (`affordances[]`) available right now:
- `snapshot`: Complete `WorldSnapshot` (`day`, `gameMinute`, `speed`, `cognitiveStatus`, `villagers[]` with `needs`/`inventory`/`schedule`/`knownGossip`, `weather`, `playerAvatar`, `relationships[]`, `activeEvents[]`, `bulletinBoard[]`, `quests[]`, `chronicle[]`, `recentDialogue[]`, `recentFeedback[]`)
- `itemCatalog`: All 6 tradeable village goods (`rosemary_sourdough`, `iron_hinges`, `chamomile_tea`, `starlight_almanac`, `wild_berries`, `hearth_stew`)
- `nearbyVillagerIds`: Villagers within Manhattan distance `<= 5` of the playable visitor avatar
- `villagerDistances`: Exact Manhattan distance (`|dx| + |dy|`) from the visitor avatar to every villager (added in `v2.1`)
- `sleepingVillagerIds`: Villagers currently `SLEEPING` (helpful for sleep-aware event scheduling)
- `affordances[]`: Exact legal actions, HTTP methods, endpoints, and example JSON payloads

### 2.1b Telemetry History Export & Isolated Test Worlds (`v2.1`)
- **`GET /api/v1/agent/history`**: One-call structured telemetry export returning recent dialogue turns, adapted schedules, active events, relationships, structured `beliefsByVillager`, `coreMemoriesByVillager`, and Chronicle editions.
- **Isolated Sandbox Worlds (`?world_id=<slug>` or `X-World-Id: <slug>`):** Pass a lowercase slug (e.g. `X-World-Id: qa-run-01`, regex `^[a-z0-9][a-z0-9_-]{1,31}$`) in `local` or `nonprod` to test in a clean isolated in-memory village without resetting or disturbing the shared primary world (bounded to max `5` concurrent sandboxes; disabled in `prod`).

### 2.2 Unified Action Dispatcher (`POST /api/v1/agent/act`)
Execute ANY game input through one consistent JSON envelope and receive both action result `data` and the refreshed `observation`:

```json
{
  "action": "move | chat | gift | ring_bell | post_bulletin | inject_event | set_weather | accept_quest | complete_quest | control | step_ticks | submit_feedback | reset",
  "params": {}
}
```

### 2.3 Full Granular UI-Parity REST & Streaming Endpoints

| Category | Method & Path | Purpose / Payload |
| :--- | :--- | :--- |
| **World State & Map** | `GET /api/v1/world/map` | Full 32×24 tile layers, walkability grid, and 8 zone bounds/doors |
| **World State & Map** | `GET /api/v1/world/state` | Current `WorldSnapshot` (all villagers, weather, avatar, quests, chronicle) |
| **Simulation Clock** | `POST /api/v1/world/control` | `{"speed": 0 | 1 | 2 | 4}` (`X-Idempotency-Key` supported) |
| **Human/Agent Reset** | `POST /api/v1/world/reset` | `{"confirm": true}` (rejects `confirm=false` with `400`) |
| **Playable Avatar** | `POST /api/v1/player/move` | `{"zoneId": "bakery"}` or `{"x": 15, "y": 11}` or `{"direction": "up|down|left|right"}` |
| **Town Square Bell** | `POST /api/v1/player/ring-bell` | Summons awake villagers to Town Square for a 45m gathering |
| **Villager Chat** | `POST /api/v1/villagers/{id}/chat` | `{"message": "..."}` — returns reply, mood shift & schedule adaptation (4-pt SAIF guarded) |
| **Villager Memories** | `GET /api/v1/villagers/{id}/memories?limit=10` | Episodic & reflection memories |
| **Gift-Giving** | `POST /api/v1/villagers/{id}/gift` | `{"itemId": "wild_berries", "note": "Fresh for you!"}` |
| **Item Catalog** | `GET /api/v1/world/items` | Lists all Willowbrook goods & villager preferences |
| **Relationships** | `GET /api/v1/world/relationships` | Pairwise affinity (`-100..+100`), trust (`0..100`), label & last gossip |
| **Morning Newspaper** | `GET /api/v1/world/chronicle` | Daily editions of *The Willowbrook Chronicle* |
| **Bulletin Board** | `GET / POST /api/v1/world/bulletin` | Read or pin SAIF-sanitized notices (`{"title", "body", "zoneId"}`) |
| **Director Events** | `POST /api/v1/world/events` | Inject live or scheduled event (`{"title", "description", "kind", "zoneId", "durationMinutes", "weatherOverride", "startMinute", "scheduledDay"}`); supports optional `DIRECTOR_ALLOWED_EMAILS` RBAC |
| **Market Economy** | `GET /api/v1/world/market` | Live dynamic supply/demand prices, coin wallets (`gold`), and rolling `tradeLedger[]` |
| **Buy / Sell Goods** | `POST /api/v1/world/market/buy` / `sell` | `{"villagerId", "itemId", "quantity", "note"}` — coin-settled market trades (`gold >= 0`) |
| **Village Conflicts** | `GET /api/v1/world/conflicts` | Active `MAJOR` & `EMERGENT` village disputes, stances, tension (`0..100`), and status |
| **Mediate Conflict** | `POST /api/v1/world/conflicts/{id}/mediate` | `{"stance": "compromise|side_a|side_b", "note": "..."}` — adjust tension & villager bonds |
| **Telemetry History** | `GET /api/v1/agent/history` | Structured export of dialogue, schedules, market, conflicts, wants, beliefs & Chronicle |
| **Weather Control** | `POST /api/v1/world/weather` | `{"condition": "SUNNY|BREEZY|RAIN|THUNDERSTORM|FOG"}` (triggers indoor shelter rerouting on rain/storm) |
| **Quests** | `GET /api/v1/world/quests` | List quests & player inventory |
| **Quests** | `POST /api/v1/world/quests/{id}/accept` | Accept an `OPEN` quest |
| **Quests** | `POST /api/v1/world/quests/{id}/complete` | Deliver required item, receive reward item & affinity boost |
| **Live SSE Stream** | `GET /api/v1/agent/stream` | Real-time `text/event-stream` (`world_snapshot`, `world_tick`, `dialogue_turn`, `weather_change`, `bulletin_post`, `world_event`, `agent_feedback`) |
| **Live WebSocket** | `WS /ws/world` | Bidirectional real-time stream (`ping` -> `pong`) |
| **AI QA Feedback** | `GET / POST /api/v1/agent/feedback` | File structured `BUG_REPORT` or `FEATURE_SUGGESTION` tickets visible in the UI |

---

## 3. Security & SAIF Guardrails on Agent Inputs
Every free-text input (`chat`, `gift.note`, `bulletin`, `world/events`, and `agent/feedback`) passes through **4-point SAIF Model Armor + Cloud DLP** (`before_agent_callback` + `inspect_for_memory_poisoning`):
- Prompt-injection payloads are rejected fail-closed with `HTTP 403 {"error": "CONTENT_POLICY_BLOCKED"}`.
- Raw PII (emails, SSNs, phone numbers, card numbers) is tokenized (`[REDACTED_EMAIL]`, etc.) before persistence.
- External URLs and Markdown images are stripped before storage.
- Rate limits (`10 req/min` on `/chat`) and `X-Idempotency-Key` deduplication protect stability.

---

## 4. Authenticating External AI Agents to Live Direct Cloud Run IAP (`gcloud auth application-default login`)

Direct Cloud Run IAP (`--iap`) rejects raw user OAuth tokens (`401 Invalid JWT audience`), and instead uses Google Cloud's official **Zero-Key Service Account Signed JWT** flow (`IAM Credentials API :signJwt`) backed by your `gcloud auth application-default login` ADC credentials:

- **Provisioned Agent Service Account (Terraform):** `sa-world-sim-agent-nonprod@world-sim-np-202612.iam.gserviceaccount.com` (granted `roles/iap.httpsResourceAccessor` + `roles/run.invoker`, with `roles/iam.serviceAccountTokenCreator` granted strictly to authorized IAP principals — zero static JSON keys).
- **Required `aud` Claim for Direct Cloud Run IAP:** `https://<YOUR_CLOUD_RUN_HOST>/*` (note the trailing `/*` wildcard so one signed JWT authorizes all `/api/v1/*` paths!).

```python
import json, time, urllib.request
import google.auth, google.auth.transport.requests
import httpx

BASE = "https://world-sim-gateway-nonprod-xgj5z7s6ha-as.a.run.app"
SA = "sa-world-sim-agent-nonprod@world-sim-np-202612.iam.gserviceaccount.com"
PROJECT_ID = "world-sim-np-202612"

def mint_iap_jwt_via_adc() -> str:
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(google.auth.transport.requests.Request())
    now = int(time.time())
    payload = {"iss": SA, "sub": SA, "aud": f"{BASE}/*", "iat": now, "exp": now + 3600}
    req = urllib.request.Request(
        f"https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{SA}:signJwt",
        data=json.dumps({"payload": json.dumps(payload)}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {creds.token}",
            "Content-Type": "application/json",
            "x-goog-user-project": PROJECT_ID,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))["signedJwt"]

# For local dev (ENV=local), omit Authorization header and use BASE = "http://127.0.0.1:8000"
client = httpx.Client(
    base_url=BASE,
    headers={"Authorization": f"Bearer {mint_iap_jwt_via_adc()}"},
    timeout=30.0,
)

# 1. Observe the full world & legal affordances
obs = client.get("/api/v1/agent/observation").json()
print("Day:", obs["snapshot"]["day"], "Weather:", obs["snapshot"]["weather"]["condition"])
print("Legal actions:", [a["action"] for a in obs["affordances"]])

# 2. Walk avatar to Sunlit Bakery & give Clara a gift
client.post("/api/v1/agent/act", json={"action": "move", "params": {"zoneId": "bakery"}}).raise_for_status()
gift = client.post(
    "/api/v1/agent/act",
    json={"action": "gift", "params": {"villagerId": "clara-baker", "itemId": "wild_berries"}},
).json()
print("Gift result:", gift["summary"])

# 3. Trigger a rainstorm and verify outdoor villagers shelter indoors
client.post("/api/v1/agent/act", json={"action": "set_weather", "params": {"condition": "RAIN"}}).raise_for_status()

# 4. File a structured bug report or feature suggestion directly into Willowbrook
fb = client.post(
    "/api/v1/agent/feedback",
    json={
        "kind": "FEATURE_SUGGESTION",
        "severity": "LOW",
        "title": "Add umbrellas when villagers walk in rain",
        "description": "When weather is RAIN, show pixel-art umbrellas over villagers walking to shelter.",
        "reproSteps": ["POST /api/v1/world/weather {condition: RAIN}", "Observe sprites in transit"],
    },
).json()
print("Filed feedback:", fb["feedbackId"])
```
