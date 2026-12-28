# World-Sim: Willowbrook — 2D AI Village Life Simulation (`v2.33`)

An always-on, autonomous **2D AI Village Life Simulation** powered by **Phaser 3 + React 18 / Vite / TypeScript** on the frontend and **FastAPI (REST, SSE & WebSockets) + Google ADK 2.0 / Gemini 4 Hydrogen (`gemini-4-hydrogen`) + Vertex AI Gemini Live (`gemini-3.8-live`) + Gemini TTS (`gemini-3.8-flash-tts`) + Vertex AI Agent Engine Memory Bank** on the backend. Built under the **3-Phase AI-SDLC**, **Google Cloud Well-Architected Framework (WAF 6 Pillars)**, and **Google Secure AI Framework (SAIF 2.0)**.

---

## Table of Contents
1. [Live Deployment & Architecture](#1-live-deployment--architecture)
2. [World Map & 12 Zones (`40×30`)](#2-world-map--12-zones-4030)
3. [Cast: 10 Villagers & Playable Avatar Rowan](#3-cast-10-villagers--playable-avatar-rowan)
4. [Detailed Game Mechanics](#4-detailed-game-mechanics)
5. [Always-On Cloud Run, Timeouts & Persistence](#5-always-on-cloud-run-timeouts--persistence)
6. [Audio, TTS & Frontend UI](#6-audio-tts--frontend-ui)
7. [Complete REST, SSE & WebSocket API Reference](#7-complete-rest-sse--websocket-api-reference)
8. [Configuration Reference (`.env`)](#8-configuration-reference-env)
9. [Detailed Firestore Audit Logging & Troubleshooting Guide](#9-detailed-firestore-audit-logging--troubleshooting-guide)
10. [Local Development, Testing & Deployment](#10-local-development-testing--deployment)
11. [Governance & Specifications](#11-governance--specifications)

---

## 1. Live Deployment & Architecture

- **Live Non-Prod URL:** https://world-sim-gateway-nonprod-xgj5z7s6ha-as.a.run.app
- **GCP Project / Region:** `world-sim-np-202612` / `asia-southeast1`
- **Cloud Run Service:** `world-sim-gateway-nonprod` (`min_instances=1`, `max_instances=1`, `--no-cpu-throttling` / `cpu_idle=false`, `1 vCPU / 1 GiB`, `timeout=3600s`)
- **Zero-Trust Auth:** Pattern 1B **Direct Cloud Run IAP** (zero `allUsers` / `allAuthenticatedUsers`). Programmatic agents authenticate via ADC-signed JWTs (`sa-world-sim-agent-nonprod@world-sim-np-202612.iam.gserviceaccount.com`).
- **Storage:** Google Cloud Firestore (Native, `(default)` database) in GCP; SQLite (`./data/world_sim.sqlite3`) for local development.
- **Long-Term Semantic Memory (`v2.28`):** Standalone **Vertex AI Agent Engine Memory Bank** in `asia-southeast1` (`reasoningEngines/2633717376616497152`, `gemini-4-hydrogen` @ `global` consolidation + `text-embedding-005` @ `asia-southeast1` embeddings), scoped by `(run_id, villager_id)` for instant zero-leak reset isolation.
- **Repository:** `pantana-na/world-sim` (`main` branch, PR-only merges; latest release `v2.33`).

```text
Browser (Phaser 3 + React SPA) ──(HTTPS + WSS / IAP)──► Cloud Run Gateway (min=1, max=1, no CPU throttling)
External AI Agent (ADC signJwt) ─(REST + SSE / IAP)───►   ├─ FastAPI REST/WS/SSE + Static SPA (frontend/dist)
                                                          ├─ Deterministic 2Hz Engine (asyncio lifespan loop)
                                                          ├─ ADK 2.0 Cognitive Client (gemini-4-hydrogen @ global, LOW)
                                                          │    └─ 4-Point SAIF 2.0 Guardrails (Model Armor + Cloud DLP)
                                                          ├─ Gemini Live Proxy (gemini-3.8-live @ asia-south1, fb: eu)
                                                          ├─ Gemini TTS Service (gemini-3.8-flash-tts, WAV + cache)
                                                          ├─ Vertex AI Memory Bank (asia-southeast1, hydrogen @ global)
                                                          ├─ Firestore `worlds/{worldId}` (active world, dialogue, memories)
                                                          └─ Firestore `audit_runs/{runId}/events/*` (optional, survives reset)
```

---

## 2. World Map & 12 Zones (`40×30`)

Every tile is `32×32` px (`40×30` grid). Villagers and Rowan navigate via deterministic **A\* pathfinding** over walkable tiles, avoiding blocked tiles and roofs.

| Zone ID | Display Name | Bounds (`x, y, w×h`) | Role / Producer |
| :--- | :--- | :--- | :--- |
| `bakery` | Sunlit Bakery | `(2, 2, 6×5)` | Clara's home & bakery (`rosemary_sourdough`) |
| `farm` | Willowbrook Farm | `(12, 2, 8×5)` | Tariq's home & farm (`wild_berries`) |
| `forge` | Ember Forge | `(24, 2, 6×5)` | Bram's home & smithy (`iron_hinges`) |
| `park` | Whispering Park | `(2, 9, 8×6)` | Meadow, pond & gathering space |
| `town_square` | Town Square | `(12, 9, 8×6)` | Central plaza, fountain, Bulletin Board, Town Bell, festivals & councils |
| `herbal_shop` | Dewdrop Apothecary | `(2, 17, 6×5)` | Mei's home & apothecary (`chamomile_tea`) |
| `inn` | Lantern Inn | `(12, 17, 8×5)` | Nora's home & tavern (`hearth_stew`) |
| `library` | Starlight Library | `(24, 17, 6×5)` | Owen's home & archive (`starlight_almanac`) |
| `mill` | Timber Mill | `(33, 2, 6×5)` | Darius's home & sawmill (`oak_planks`) |
| `tailor` | Loom House | `(33, 9, 6×5)` | Elena's home & weaving cottage (`linen_cloaks`) |
| `kiln` | Clay Kiln | `(33, 17, 6×5)` | Priya's home & pottery studio (`glazed_lanterns`) |
| `dock` | Willow Creek Dock | `(12, 24, 10×5)` | Mateo's home & river pier (`river_trout`) |

---

## 3. Cast: 10 Villagers & Playable Avatar Rowan

Total conserved village gold at start is **`1,045g`** (`925g` across 10 villagers + `100g` for Rowan + `20g` starting Village Treasury).

| ID | Name | Role | Home / Work | Signature Item | Start Gold | TTS Voice (Gender) | Core Personality |
| :--- | :--- | :--- | :--- | :--- | ---: | :--- | :--- |
| `player` | **Rowan** | Resident Traveler | — (starts Square) | — (playable) | `100g` | `Orus` (M) | Playable avatar (human or external AI agent) |
| `clara-baker` | Clara | Baker | `bakery` | `rosemary_sourdough` | `95g` | `Aoede` (F) | Warm, early riser; sourdough & honey buns |
| `bram-blacksmith` | Bram | Blacksmith | `forge` | `iron_hinges` | `110g` | `Charon` (M) | Stoic, steady craftsman; dry humor, proud of ironwork |
| `mei-herbalist` | Mei | Herbalist | `herbal_shop` | `chamomile_tea` | `85g` | `Kore` (F) | Observant botanist; wild flora, teas, natural remedies |
| `owen-librarian` | Owen | Librarian | `library` | `starlight_almanac` | `90g` | `Fenrir` (M) | Thoughtful village historian; folklore & chronicles |
| `tariq-farmer` | Tariq | Farmer | `farm` | `wild_berries` | `80g` | `Puck` (M) | Upbeat, generous grower; soil & weather watcher |
| `nora-innkeeper` | Nora | Innkeeper | `inn` | `hearth_stew` | `105g` | `Leda` (F) | Hospitable, lively tavern heart |
| `darius-carpenter` | Darius | Carpenter | `mill` | `oak_planks` | `95g` | `Iapetus` (M) | Pragmatic, booming-voiced millwright |
| `elena-tailor` | Elena | Weaver | `tailor` | `linen_cloaks` | `90g` | `Zephyr` (F) | Artistic, poised botanical-dye tailor |
| `mateo-fisher` | Mateo | Fisher | `dock` | `river_trout` | `85g` | `Enceladus` (M) | Easygoing, sharp-eyed river boatman |
| `priya-potter` | Priya | Ceramicist | `kiln` | `glazed_lanterns` | `90g` | `Autonoe` (F) | Expressive, enterprising potter |

---

## 4. Detailed Game Mechanics

### 4.1 Clock, Tick Rate & Speed Invariance
- The backend runs a `0.5s` (`2 Hz`) async loop (`tick_interval_sec = 0.5`). Each tick advances the village clock by `speed` in-game minutes (`0`, `1`, `2`, or `4`).
- All physiological, production, and civic cadence gates are **game-minute-driven** (needs every `8` game-min, production/emotion every `60` game-min, civic/market events every `120` game-min), ensuring identical behavior at `1×`, `2×`, and `4×`.

| Speed | Game-Min / Real Sec | Real Time / Game-Day (`1,440m`) | Game-Days / 24 Real Hours | Est. Gemini Calls / 24 Real Hours* |
| :---: | :---: | :---: | :---: | :---: |
| `0×` | Paused | — | `0` | `0` |
| `1×` | `2` min/s | `12` min | `120` | ~`9,000–10,800` |
| `2×` | `4` min/s | `6` min | `240` | ~`18,000–21,600` |
| `4×` | `8` min/s | `3` min | `480` | ~`36,000–43,200` |

*\*Estimated at ~`75–90` `gemini-4-hydrogen` calls per game-day after doubling NPC chats from `2 → 4` turns (`3 → 5` calls per 1:1 chat; `7–9` calls per `6–8`-turn gathering), scaled from the `v2.22` 20-day 2-turn baseline (~`50` calls/day, `990` calls across 20 days). Excludes async Memory Bank consolidation calls and player-initiated Live/TTS calls.*

- **Pause & Reset:** Setting `speed=0` persists immediately to Firestore. Pressing **Reset** (`/api/v1/world/reset`) generates a fresh `runId`, clears the active `worlds/{worldId}` doc/subcollections (preserving `audit_runs/`), generates 3 fresh `MAJOR` conflicts + tailored villager goals, and sets `speed` to `RESET_DEFAULT_SPEED` (**default `0` = paused until you press Play**).
- **Overnight Quiet Hours:** Between `23:15` (`1395m`) and `05:30` (`330m`), autonomous NPC-to-NPC small talk is suppressed so villagers rest cleanly.

### 4.2 Needs, Schedules & Meal Settlement
- Each villager tracks 4 needs (`0..100`): `energy`, `hunger`, `social`, `inspiration`.
- **Circadian Detours:** Low `hunger` (`<= 22`) or critical exhaustion (`energy <= 16`) triggers emergency schedule detours (even overriding adapted/leisure blocks), while `frustrated_wealth` extra work shifts are skipped when tired (`energy < 35`), hungry (`hunger < 35`), or already flush (`gold >= 160`). Severe hunger/exhaustion (`<= 20`) clamps valence negative (`<= -15` / `<= -12`) via `apply_valence_boost`, `near_hostile` defiant mood is gated on `valence <= 5`, and direct `proud`/`delighted` mood assignments require `emotionValence >= 10` so mood and valence never desync. While a villager is paused waiting on an in-flight LLM response (`active_conversation_id` set), an LLM-latency freeze guard (`v2.22`) prevents `energy` from draining below `min(prev, 12)` and `hunger` below `min(prev, 18)`.
- **Meal Settlement & Poverty Impact:** Eating blocks (`EATING`) or critically hungry arrivals (`<= 25`) settle meals (`60` game-min cooldown, max `3/day` per villager) with Baker/Innkeeper supply. Hostile embargoes (`host → guest <= -35`, including unilateral embargoes) are respected on meal service (falling back to the alternate eatery); in `v2.28`, craft-for-meal barter is also blocked whenever **either** direction is `HOSTILE` (`<= -35`) unless starving (`hunger <= 15`), falling back to the alternate eatery or meager scraps (`+16` hunger, `-6` valence). Passive `EATING` recovery is tiered by wealth when carrying no food (`+14/step` at `>= 25g` or own eatery, `+8/step` at `12–24g`, `+4/step` at `< 12g`), unpaid scrap meals grant only **`+18` hunger** (`-6` valence, `"Could not afford..."` driver), and the midnight sleep snack floor drops from `30` to `18` so poverty visibly drives recurring hunger without permanent `0` starvation.
- **Dynamic Schedules:** Baseline 24-hour routines cover `[0, 1440)`. Same-day mutations splice into the current day with leading-sliver absorption (no `< 30m` slivers). At midnight rollover, `run_next_day_replanning` (`PLAN_DAILY_ROUTINE`) re-plans the next day for villagers active on the prior day and consolidates reflections into `coreMemories`.

### 4.3 Economy, Trade & Craft Mastery (`v2.29–v2.31` Need-Driven Revamp)
- **Pure Balance-of-Payments Gold Economy (Zero Artificial Sinks, `v2.29–v2.31`):** Starts at **`1,045g`** across Rowan (`100g`), 10 villagers (`925g`), and the **Village Treasury (`20g` seed)**, obeying the exact balance-of-payments invariant: `sum(villagers) + player + treasury == 1,045 + totalExternalExportsGold − totalExternalImportsGold` *(legacy `totalExternalSinksGold` stays `0` on `v2.29+` runs and is retained only for pre-`v2.29` snapshot compatibility)*. The old midnight road levy (`3–35g/day`) and `800–2,200g` Caravan throttle caps are **removed**; instead, `M1` self-balances via **price-specie flow** using a widened monetary multiplier (`0.50×–2.50×`, centered at **`1,150g`** with **`1.10`** slope in `v2.31`) and `unmetDemand` pressure (`inflationIndex` `0.25–4.0`).
  - **Two-Way Traveling Caravan (Day 4 & Day 8 each season):** Each visit deterministically rotates **2 `BOOM` items (`1.48×` export)** and **2 `GLUT` items (`0.88×` export)** (normal **`1.12×`**, plus a **`+10%`** finished-craft/smoked-provision export premium on `starlight_almanac`, `glazed_lanterns`, `linen_cloaks`, and `river_trout` in `v2.31`).
    - **Exports (`EXPORT`, gold *in*):** **`250g`** external budget (**`300g`** under `HARVEST_FESTIVAL_SPIRIT`, `v2.31`), buying up to `2` units per seller (`3` when holding `≥ 6`). Buys surplus (`≥ 3` stock, or `≥ 4` under `SHARED_RESOURCE_QUOTA`) when `local_price ≤ export_price` *(plus `75%` distress sales for debtors near due date)*. Prioritizes distressed sellers, zero-recent-sale artisans, and `BOOM` items. `15%` export tariff (min `2g` if `gross ≥ 10g`) flows into `treasuryGold`; `85%` goes to the seller.
    - **Imports (`IMPORT`, gold *out*):** Sells at **`1.45×`** base spread (`× 1.10` `BOOM` / `× 0.90` `GLUT`, **`× 1.25`** emergency/embargo markup in `v2.31`) whenever `local_price ≥ import_price`, a local producer is stocked out (`< 2` with `urg ≥ 60`), or a buyer is embargoed with genuine need (**`urg ≥ 60`** in `v2.31`), capped at a physical Caravan wagon load of **`7` villager items/visit**. Also lets the Treasury buy **`18g` specialty landmark materials** for the active Guild Project when `treasury ≥ 60g` (`+2` progress, separate from the villager wagon cap). `15%` import tariff goes to `treasuryGold` (**`0%`** on scarce `supply ≤ 2` goods under `FAIR_TRADE_REBATE`).
  - **Hybrid Village Tax & Treasury Recycling (Internal, Zero Net `M1`):**
    - **`5%` local sales tax** (seller-paid, min `1g` on trades `≥ 15g`; raised to **`10%`** while `STALL_TOLL_SHARE` is active) on `NPC_TRADE`, `WHOLESALE`, `MEAL`, `PLAYER_BUY`, and repaid `TradeCredit` tabs.
    - **`15%` Caravan export & import tariffs** (`0%` import tariff on scarce goods under `FAIR_TRADE_REBATE`).
    - **Progressive daily wealth tax (`v2.30`):** `2g` (`≥ 150g`), `5g` (`≥ 280g`), `9g` (`≥ 450g`), `14g` (`≥ 700g`) — **paused when `treasury ≥ 180g`** so an overflowing Treasury never drains villager liquidity.
    - **Treasury spending:** Funds Steward stipends (`4g`, scaling to **`8g` × up to `2` recipients** when `treasury ≥ 70–90g`, preserving the `18g` floor), Harvest Fair & Artisan awards, **proportional Guild Project completion bonuses** (`v2.30`: `min(16, treasury − 18)` pool when `treasury ≥ 70g`, else `8g`, split by `contributorPoints`), Caravan landmark imports (`18g`), and **public civic procurement** (when `treasury ≥ 100g`, buys `1` surplus signature item from up to `2` poorest artisans holding `≥ 2`, keeping `≥ 60g` reserve).
- **Soft-Required Craft Supply Chains (`CRAFT_INPUT_RECIPES`, `v2.30`):** Every shop can always craft **`1` base unit** without inputs (zero embargo deadlocks); consuming `1` listed input (choosing the highest-held available input, rotating ties deterministically) yields **`2` units** (`+1` bonus XP), and `GRANDMASTER` artisans get a deterministic `25%` input-save chance. Degraded workshops (`shopCondition < 50`) are capped at `1` until repaired. Primary extractors (**Tariq**, **Mateo**) also gain `+1` in favorable weather. Inputs: Clara (`wild_berries`/`oak_planks`/`glazed_lanterns`), Nora (`river_trout`/`wild_berries`/`starlight_almanac`), Bram (`oak_planks`/`glazed_lanterns`), Darius (`iron_hinges`), Elena (`chamomile_tea`/`glazed_lanterns`), Priya (`oak_planks`/`iron_hinges`), Mei (`wild_berries`/`starlight_almanac`), Owen (`linen_cloaks`/`glazed_lanterns`), Tariq (`iron_hinges`/`linen_cloaks`), Mateo (`oak_planks`).
- **Physical Wear & Real Consumption:** Replaces the old `4g` upkeep ring, flat `10g` storm fee, and instant `> 3` pantry deletion. Every villager tracks **`shopCondition`** (`0..100`, `-5/day`, `-15` extra on thunderstorm, `-3` on rain; repaired to `100` with `oak_planks`, `iron_hinges`, or `glazed_lanterns`) and **`clothingWear`** (`0..100`, `-6/day`, `-10` extra on thunderstorm, `-4` on rain; restored with `linen_cloaks`). Low condition/wear reduces valence and surfaces in prompts, vocal cues, and the inspector. `consume_villager_daily_items` also includes `river_trout` snacking alongside `hearth_stew`, `rosemary_sourdough`, and `wild_berries`.
- **10-Item Catalog & Dynamic Pricing:**

| Item ID | Name | Icon | Base Price | Producer Zone | Preferred By |
| :--- | :--- | :---: | ---: | :--- | :--- |
| `wild_berries` | Wild Meadow Berries | 🫐 | `8g` | `farm` | Clara, Mei, Nora |
| `rosemary_sourdough` | Rosemary Sourdough | 🥖 | `10g` | `bakery` | Owen, Tariq, Nora |
| `river_trout` | Smoked River Trout | 🐟 | `11g` | `dock` | Nora, Darius, Elena, Clara |
| `chamomile_tea` | Chamomile Tea | 🍵 | `12g` | `herbal_shop` | Owen, Clara, Bram |
| `hearth_stew` | Lantern Hearth Stew | 🍲 | `14g` | `inn` | Bram, Tariq, Clara, Darius, Mateo |
| `oak_planks` | Seasoned Oak Planks | 🪵 | `16g` | `mill` | Bram, Tariq, Mateo, Priya |
| `starlight_almanac` | Starlight Almanac | 📘 | `18g` | `library` | Mei, Bram |
| `glazed_lanterns` | Glazed Clay Lantern | 🏮 | `18g` | `kiln` | Nora, Elena, Owen, Mei |
| `linen_cloaks` | Woven Linen Cloak | 🧣 | `20g` | `tailor` | Clara, Mei, Owen, Nora |
| `iron_hinges` | Forged Iron Hinges | 🔩 | `22g` | `forge` | Tariq, Nora |

- **Channels & Unified Need-Driven Market (`v2.29`):** Every villager scores demand urgency (`0..100`) for each item (`100` urgent food, `80` missing craft input, `75` shop repair / cloak wear, `60` active Guild Project / quest / want, `40` tea/almanac recovery, `20` `preferredBy` soft bonus — no longer a hard block). Unified stock caps apply to everyone (`8` own signature, `6` active craft inputs for **all** producers including Clara & Nora, `3` personal).
  - **Retail (`NPC_TRADE`):** Triggered both at the end of conversations (checking **all** pairs in 3–4 gatherings, ordered by highest buyer urgency with zero roster-index bias) and via **physical `SHOPPING` errands** (`🛒`, `45m` detour spliced when top urgency `≥ 60`, `240m` cooldown).
  - **Any-Producer Bulk Wholesale (`WHOLESALE`):** Every 2h civic cycle, *any* producer whose craft input drops `≤ 1` (`≤ 2` for eateries with `≥ 130g`) and holds `≥ 60g` (or is credit-eligible) can order `2–3` units at a **`-10%` bulk discount** (plus `1` maintenance item when degraded). Rotation (`max 1 / supplier / day`, 2-day skip) is stored in durable `WorldSnapshot.wholesaleHistory` (decoupled from the 40-row UI `tradeLedger`). Includes `1/day` pragmatic non-hostile rival override (`aff > -35`, supplier `< 80g`, `+20%` price).
  - **Other Channels:** Scheduled meals (`MEAL`), craft-for-meal barter (`BARTER`, capped at `3` non-input durables per eatery unless starving `hunger ≤ 20`, `v2.30`), Caravan `EXPORT` & `IMPORT`, `CREDIT` (2-day tabs), and `PLAYER_BUY` / `PLAYER_SELL`. Non-producer resales require `≥ 4` stock for own craft-input/repair/cloak items (`≥ 3` otherwise) with a `24h` reverse-resale (`A → B → A`) block backed by `MarketState.recentResales`.
- **Dynamic Price Formula (`v2.33`):** Recomputed from village supply, decaying `recentDemand` + **supply-aware `unmetDemand`** (stockouts, embargoes, walkaways; halved at `supply ≥ 11` and zeroed at `supply ≥ 16` in `v2.33` so well-stocked shelves cannot sustain false scarcity markups), weather, active events, conflict `PRICE_CAP` (`1.20×` base) / `PRICE_FLOOR` (`0.95×` base) clamps, coalition `+25%` solidarity tariffs (and bloc embargoes when all members are rival/hostile and ≥ 1 `≤ -35`), Steward policies, and `M1` monetary coupling (`0.50×–2.50×`).
- **Competitive Craft Mastery Tiers (`v2.29`):** Earned on sales, `2×` input crafting, and Guild builds — capped at **`3` XP/day** (max **`1` XP/day** from meals; `4/day` for `APPRENTICE`/`JOURNEYMAN` under `ARTISAN_APPRENTICE_GRANT`). Decays **`-1/day`** when idle and **`-15%`** each 10-day season rollover. Limited Guild seats prevent everyone from becoming Grandmaster: only the **top `2`** with `XP ≥ 40` hold `GRANDMASTER`, next **`3`** with `XP ≥ 20` hold `MASTER`, remaining `≥ 8` hold `JOURNEYMAN`. Perks: price multiplier (`1.00× / 1.05× / 1.12× / 1.20×`), Caravan export premium (`+8%` / `+15%`), stronger item potency (`+10%` / `+25%`), and `25%` input-save chance for `GRANDMASTER`.
- **Cooperative Micro-Loans & 2-Day Trade Credit ("On Tab"):** Neighbor micro-loans (`CommunityLoan`, up to `2` active, `20g`) require borrower `< 35g`, lender `≥ 115g`, `affinity ≥ -10`, `trust ≥ 25`, and a `15`-day post-default cooldown (`+3g` late fee at `≥ 3` days). In `v2.29`, high-trust pairs (`trust(seller → buyer) ≥ 55`) can also settle wholesale or urgent retail purchases **on 2-day `TradeCredit` tabs** (`< 2` active per buyer, `0` with same seller, `10`-day default freeze); timely repayment collects sales tax & `+3` trust, while defaulting slashes trust `-12` / affinity `-6` and triggers high-impact memories. Active loans and tabs are both pinned in `WorldContextBrief.knownGossip`.

### 4.4 Social Graph, Emotions, Conflicts & Coalitions
- **Asymmetric Directed Relationships & Decoupled Trust (`v2.15`–`v2.23`):** Pairwise edges (`55` total for 10 NPCs + Rowan) store symmetric summary fields (`affinity` `-100..+100`, `trust` `0..100`, `label`, `hostilityTier`) **plus** optional directed views (`forwardAffinity`/`reverseAffinity`, `forwardTrust`/`reverseTrust`, `forwardLabel`/`reverseLabel`) whenever feelings diverge (`A → B` vs `B → A`). Steep-price walkaways (`buyer → seller` `-5/-3`), overdue loans, autonomous vote losing-side resentment (`loser → winner` `-6/-3`), gossip spillover (`listener → target` `-4/-2`, keeping the target oblivious), debunked false rumors (`discoverer → spreader` `-8/-10`), verified facts (`+2/+4`), and one-sided LLM conversation outcomes (`v1ToV2*`/`v2ToV1*`) update each direction independently. Trade embargoes (`seller → buyer`), meal refusals (`host → guest`), embargo warning bulletin authorship (showing unilateral `→` vs mutual `↔`), Town Council votes, and Steward voting all evaluate the actor's **outgoing** scores. Prompts expose both perspectives when `|my - theirs| >= 12` **only when observable** (secret grudges formed via third-party gossip spillover or unposted private debunks set `forwardGrudgeHidden`/`reverseGrudgeHidden` **only when the resulting directed affinity is strictly negative `< 0`**, and never re-hide an already-rival edge `<= -10`, so the target cannot "mind-read" them until a direct chat, `OPEN_CONFLICT`, or overt snub occurs). When `A` openly boycotts `B` (`-3/-2` to `B → A`), refuses `B` a meal (`-4/-3`), or posts a public `"Embargo Against B"` warning (`-5/-3`), `A`'s grudge is immediately revealed and `B` reacts in kind. In the UI (`v2.23`), both `🤝 Bonds & Gift` (showing all 10 relationships without a top-6 cutoff) and the `🧠 Why?` drawer display directed `→ / ←` affinity and trust whenever each diverges by `≥ 10`, directed labels, distinct hostile styling (`≤ -35`), and directional secret-grudge badges (`🤫→`, `🤫←`, `🤫↔`).
  - **Distinct Trust Mechanics (Hard to Build, Easy to Break):** `affinity` (liking) and `trust` (reliability/credibility) now drive separate deterministic rules and 2D quadrants (`relationship_archetype`: *Trusted Friend*, *Wary Friend*, *Grudging Respect*, *Untrusted Rival*, *Hostile*, *Distrusted*, *Reliable*). Micro-loans require borrower `< 35g`, lender `≥ 115g`, a `15`-day post-default cooldown between that pair, and `lender → borrower` **`affinity ≥ -10` AND `trust ≥ 25`** (`v2.28`, relaxed from `20`/`40` so aid does not dry up); gossip spillover requires `listener → venter` **`trust ≥ 40`**; unverified rumors are rejected when `listener → source` **`trust < 25`** (and capped at `0.35` confidence for `25–39`); NPC rival boycotts (`-10..-34`) are bypassed under ***Grudging Respect*** (`seller → buyer trust ≥ 55`), and non-hostile `OPEN_CONFLICT` opposing embargoes soften into a `+15%` conflict-tension surcharge when `trust ≥ 55` or both share an active `AlliancePact`; wholesale ranking weighs `directed_affinity + directed_trust`; Town Council faction compromise requires `villager → mediator` `trust ≥ 45`; Steward endorsement bonus checks `trust ≥ 40`. Casual chat fallback (`+1/0`, `+3/0`), routine player trades (`+4/+1`), birthday gifts (`+10/+2`), and festival thaws (`+8/+2`) build warmth far faster than trust, while kept commitments (on-time loan repayment `+10`, quests `+12`, verified reports `+4`) earn strong trust and betrayals (flip-flop `-12`, debunked rumor `-10`, overdue loan `-6`) sharply erode it.
- **Holistic Emotion Engine (`v2.31` rebalanced):** `compute_holistic_emotion` computes `emotionValence` (`-100..+100`), `emotionDrivers`, and grounded `mood` from needs (clamping `hunger <= 20` to `<= -15` and `energy <= 20` to `<= -12` so mood and valence never desync), weather (`-12` in storms), **relative wealth standing** (vs village median + envy near neighbors `>= 2.5×` wealthier, softened to `-12/-7/+10`), **`MASTER`/`GRANDMASTER` craft pride (`+6` when `shopCondition ≥ 75%`)**, wallet-scaled wealth wants (`min(target, max(75, round(avg_wallet × 1.45)))`), active conflicts (`-22/-12/-5`), nearby friend/rival presence (total nearby rival/hostile drag capped at **`-24`**; `near_hostile + OPEN_CONFLICT` cap `-28`), and recent conversation/trade-friction impulses, refreshed for everyone at midnight.
- **2-Tier Conflicts (`VillageConflict`):**
  - `MAJOR` (3 persistent civic/economic issues generated dynamically on reset with `2560`-token budget; preserved separately from archival truncation).
  - `EMERGENT` (up to `1/day`, rolling cap `3`, triggered by price spikes `>= 1.45×`, wealth gaps `>= 140g vs <= 40g` or `>= 3.5×` ratio, **overdue loans `>= 3` days**, or LLM proposals).
  - States: `DORMANT` → `ACTIVE` → `ESCALATING` → `COMPROMISED` / `RESOLVED`; crisis tiers: `NORMAL` / `TENSE` / `ESCALATING` / `OPEN_CONFLICT`.
  - **Consequences & Coupling:** Opposing `MAJOR` pairs start gently strained (`0` on 1 conflict, `-14` `RIVAL` on 2+). During `ESCALATING` and `OPEN_CONFLICT`, passive erosion decays opposing pairs **gradually** (`v2.28`/`v2.31`, no instant cliff-clamps): `ESCALATING` pulls down at most **`-6`/check toward `24`** and `OPEN_CONFLICT` pulls down at most **`-8`/check toward `-4`** (halved to `-3`/`-4` for active allies or `trust >= 80`), then `-1`/check down to a **`-22` floor**; peaceful `RIVAL` pairs (`-34 < affinity ≤ -10`) sharing no active/escalating conflict thaw **`+2`/day** (`thaw_peaceful_rivalries`), majority council votes ease opposing swings to `-2` (`+6` thaw when `affinity ≤ -20`), and smooth cash retail trades grant `+1/+1` when `-35 < affinity < 55`. Actual conversations (with opposing-faction friction starting at `tension >= 55` and relationship-aware neutral fallbacks), trade friction/boycotts (`-8` valence, `+3` tension), bounded gossip spillover (`1/day` per villager), and overdue debt push rivals across `-35` into `HOSTILE` embargoes. Hostile embargo warning bulletins are deduplicated per target across a 3-day window.
  - **Resolution:** Democratic Town Council majority votes (`BACK_A` / `BACK_B` / `COMPROMISE`), plus player mediation (`POST /api/v1/world/conflicts/{id}/mediate`), **autonomous Town Council votes** (automatically convened once/day by the Steward or highest-reputation villager when an `OPEN_CONFLICT` lingers `>= 2` days, applying `-12` valence & `-5` affinity resentment to the losing faction), and Peace-Offering reconciliation quests.
- **Beliefs & Fact-Checks:** Villagers hold `VillagerBelief` records (`claim`, `source`, `confidence`, `verified`, `debunked`, pruned after 3 days). Debunked rumors post public `🔍 Fact-Check` notices on the Town Board (`<= 1/day`).
- **Village Coalitions (`AlliancePact`):** Up to `3` alliances formed by close friends sharing civic causes; grants coordinated Town Council voting (`+25` weight) and `-10%` ally trade terms.
- **Reputation:** `0..100` (starts `65`), boosted by builds/awards/Steward wins, dragged by hostile embargoes, and mean-reverted (`-2/day` above `75`) for equilibrium.

### 4.5 Repeating 10-Day Seasons (Forever Mode)
Every 10 in-game days forms a repeating season (`season_day = ((day - 1) % 10) + 1`, `season_num = ((day - 1) // 10) + 1`):
- **Days 1–10:** `10/10` rotating Villager Celebration Days (organic friend gift from warmest ally by directed `giver → celebrant` affinity `> 15` holding `>= 2` signature items).
- **Rotating Calendar Festivals & Markets (`day ≥ 2`):** Even days cycle through 5 events (*Willowbrook Lantern Festival*, *Artisan Craft & Barter Fair*, *Whispering Park Storytelling Night*, *Mid-Season Harvest & Cider Market*, *Civic Council & Hearth Feast*); odd multiples of 3 (*Days 3, 9, 15, …*) host the *Morning Harvest Market* (`09:00–12:00`).
- **Days 4 & 8 (each season):** *Silk & Spice Traveling Merchant Caravan* (*Caravan Master Zahra's Guild*) in Town Square (`11:00–16:00`), boosting craft demand and prioritizing zero-recent-sale / lowest-seasonal-XP artisans for exports (`v2.26`).
- **Day 5 (each season, `12:00`):** Coalition-aware **Village Steward Election** (top 3 reputation candidates + optional Rowan endorsement scaled by credibility tier: `+10` Low `<45`, `+20` Steady `45–74`, `+30` Trusted `≥75`, gated on directed trust `≥40`; incumbent remains in office across Days 11–14 until the next election). Policies: `FAIR_TRADE_REBATE`, `HARVEST_FESTIVAL_SPIRIT` (`+5` social & inspiration per 2h during active festivals), or `ARTISAN_APPRENTICE_GRANT`.
- **Day 10 (each season, `18:00`):** *Artisan of the Season* award (`+15` rep capped at `85`, `proud` mood, `+10g` if `treasury − 18 ≥ 10g`). Excludes `MEAL` sales, weights `seasonCraftXp × 3`, caps the wealth bonus at `min(30, gold // 10)`, and applies a cumulative recent-win penalty (`-30 × wins` in the persisted 6-entry `artisanChampionHistory`, plus `-20` for the immediately prior winner) so it rotates fairly (`v2.28`).
- **Day 7 (each season, `14:00`):** *Seasonal Harvest Fair & Craft Contest* crowning Culinary & Artisan Champions. Active Harvest Fair & Artisan champions hold a **10-day seasonal prestige buff** (`+1g` signature non-ally retail bonus, wholesale/buyer tie-break priority, and `Seasonal Fair Standing` prompt context, `v2.26`).
- **Typed Binding Council Policies (`v2.26`):** Settled Town Council votes assign a typed `policyCode` (`PRICE_CAP`, `PRICE_FLOOR`, `STALL_TOLL_SHARE`, `SHARED_RESOURCE_QUOTA`, `PEACE_ACCORD_TRUCE`, `RUMOR_ACCOUNTABILITY`, `COMPROMISE_MODERATE`), `policyAffectedItems`, and a **10-day `policyExpiresDay`** (with deterministic legacy backfill, `±20%` stacked price-delta cap, and UI badge + expiry).
- **Cooperative Guild Projects:** 4 rotating landmark builds per season (*Willow Creek Footbridge*, *Starlight Square Lantern Canopy*, *Starlight Library Observatory Dome*, *Willowbrook Harvest Granary Annex*; `14–16` points, `180m` NPC cooldown, split builder wages; Season 2+ auto-cycles with `-s{season_num}` IDs, rolling cap `8`).
- **Day 11, 21, ... Rollover:** Clears prior Steward endorsement and resets `seasonCraftXp`; if all `MAJOR` conflicts are `RESOLVED`/`COMPROMISED`, introduces a fresh dynamic `MAJOR` conflict arc without wiping earned friendships (`align_relationships_with_conflicts` runs only on fresh Day 1 reset, `v2.26`), and if only `1` active `MAJOR` conflict lingers, tops up `1` fresh `MAJOR` conflict.
- **Weather & Chronicle:** Multi-day regional weather fronts (*Golden Harvest Sunburst*, *Silver Creek Mist*, *Autumn Gale Front*) plus automated morning *Willowbrook Chronicle* editions (rolling cap `10`) displaying the **exact** persisted `dayDialogueCount` from the prior day (not the 40-turn ring buffer cap) and day-filtered new notices (in-flight LLM turns started before midnight that finish after rollover patch the prior day's Chronicle count rather than inflating the new day's total).

### 4.5b Per-Game-Day Action Limits & Quotas (Persisted Across Restarts)
To prevent unlimited spamming by either Rowan (via UI or `/api/v1/agent/act`) or villagers, per-game-day counters (`dailyActionDay`, `dailyActionCounts`) are enforced inside `VillageSimulation` and persisted in `WorldSnapshot`, resetting automatically at in-game midnight rollover. Blocked SAIF/PIJ or invalid requests never consume quota. Exceeding a limit returns **HTTP `429 DAILY_ACTION_LIMIT_REACHED`** with `{action, used, limit, resetsOnDay, detail}` and is logged to `audit_runs`.

| Actor | Action | Daily Limit | Per-Target Limit |
| :--- | :--- | :---: | :---: |
| **Rowan** | Conflict siding (`side_a` / `side_b`) | `1 / day` | `1 / conflict / day` |
| **Rowan** | Conflict mediation / council vote (`compromise`) | `1 / day` | `1 / conflict / day` |
| **Rowan** | Gemini Live (`/ws/live/*`, 1:1 & group) | **Unlimited** | `±25` affinity & `±25` trust / villager / day (`600s` max session, `120s` idle) |
| **Rowan** | Legacy REST chat (`/chat`) | `8 / day` | `2 / villager / day` |
| **Rowan** | Gift (`/gift`) | `2 / day` | `1 / villager / day` |
| **Rowan** | Market buy / sell (combined) | `4 / day` | `2 / villager / day` |
| **Rowan** | Bulletin post | `1 / day` | — |
| **Rowan** | Guild project contribution | `2 / day` | — |
| **Rowan** | Town bell | `1 / day` | — |
| **Rowan** | Quest accept / complete | `2 / day` each | — |
| **Rowan** | Steward endorsement | `1 / season` | — |
| **Rowan (Director)** | Inject event / set weather | `2 / day` each | — |
| **Rowan** | Movement | Unlimited | — |
| **Villager (NPC)** | Autonomous conversations (`npc_chat`) | `4 / day` | `120m` cooldown (`300m` per pair); quiet hours `23:15–05:30`; max `3` concurrent; enforced on both initial pair and auto-expanded 3rd/4th gathering joiners (`v2.29`); Rowan chats do not count |
| **Villager (NPC)** | Conversation trades (`npc_trade`) | `3 / day` | Strict `v1 < 3 and v2 < 3` check (`v2.29`); all pairs in a gathering are eligible |
| **Villager (NPC)** | Meals (`meal`) | `3 / day` | `60m` cooldown |
| **Villager (NPC)** | Eatery wholesale orders | `≤ 2 / 2h cycle` | While `gold ≥ 110`; max `1 / supplier / day` (plus `1/day` pragmatic non-hostile rival at `+20%`) |
| **Villager (NPC)** | Stance shift (`stance_shift`) | `1 / day` | — |
| **Villager (NPC)** | Gossip spillover (`gossip_spillover`) | `1 / day` | — |
| **Villager (NPC)** | Project contributions | `2 / day` *(declared)* | Enforced via `180m` cooldown per active project |
| **Villager (NPC)** | Organic bulletin notices / fact-checks / embargo warnings | Village-wide caps | `≤ 2/day` organic notices, `≤ 1/day` fact-check, `≤ 1/day` hostile embargo warning |
| **Village-wide** | Emergent conflicts / community loans / Town Council vote | `1/day` / `≤ 2` active / `1/day` | `1` emergent conflict/day; max `2` active loans at once (`15d` post-default pair cooldown); `1` autonomous council vote/day |

### 4.6 AI Cognitive Engine, Models & 4-Point SAIF 2.0 Guardrails
- **Active Models & Thinking Modes:**

| Subsystem / Purpose | Primary Model (Location) | Fallback Model (Location) | Thinking Mode |
| :--- | :--- | :--- | :--- |
| **Core Cognition** (NPC script/dialogue, REST chat, nightly replan, 1:1/Live/group outcome evals, dynamic scenario, tabloid Chronicle) | `gemini-4-hydrogen` (`global`) | `gemini-4-argon` *(only if `MODEL_LOCATION != "global"`)* | **`MINIMAL`** for dialogue/planner (`THINKING_LEVEL_DIALOGUE`, `THINKING_LEVEL_PLANNER`); **`LOW`** for evals/scenario/tabloid (`THINKING_LEVEL_EVAL`, `v2.30`) |
| **Rowan Live Chat** (`/ws/live/*`, 1:1 & group voice/text) | `gemini-3.8-live` (`asia-south1`) | `gemini-3.8-live` (`us-central1` single-region, `v2.31`) | **Model default** *(not customizable on this project; API rejects `thinking_config` with `1007`)* |
| **On-Demand TTS** (NPC chats, REST replies, Chronicle) | `gemini-3.8-flash-tts` (`global`) | `gemini-3.8-flash-lite-tts` (`global`) | **N/A** (`AUDIO`-only) |
| **Memory Bank Consolidation** (`memories:generate`) | `gemini-4-hydrogen` (`global`) | RAM/Firestore recency cache | **API-managed** *(no `thinkingConfig` field in `MemoryBankConfig.GenerationConfig`)* |
| **Memory Bank Embeddings** (`memories:retrieve`) | `text-embedding-005` (`asia-southeast1`) | RAM/Firestore recency cache | **N/A** (embedding model) |

- **Long-Term Semantic Memory (`v2.28`, `v2.32`, `backend/world_sim/memory_bank.py`):** Hybrid architecture combining in-RAM/Firestore `MemoryEntry` recency caches (`<= 40` RAM, `<= 200` Firestore subcollection, `90d` TTL, `coreMemories` `<= 10`) with a standalone **Vertex AI Agent Engine Memory Bank** (`asia-southeast1`, `scope={"run_id", "villager_id"}` for instant zero-leak isolation across resets). Uses `directMemoriesSource` on `memories:generate` (so already-summarized third-person facts are not dropped by user-preference filters while still triggering consolidation & embedding), selectively ingesting Rowan Live/REST chats, midnight reflections, Steward elections, economic milestones, and concise third-person high-impact NPC chat summaries (`build_npc_chat_ltm_fact`, `v2.32`, rather than raw cut-off quotes) after SAIF memory-poisoning & DLP sanitization (`sanitize_memory_fact_for_ingest`, canonical `Day N:` prefix collapsing repeated `plan`/`reflection` prefixes). Retrieved Memory Bank (`mb-*`) facts are split into a **dedicated `Recalled past` / `Recalled past memories` prompt slot** (`_split_and_dedupe_memories`, `v2.32`, deduplicated across `core → recent → ltm` and quarantined via `after_tool_callback`) across NPC script/turn and Rowan REST `/chat` so `max_recent` caps never slice them off. Gemini Live fetches pre-session memories **and** exposes a `recall_memory(query)` tool mid-call (`3s` timeout); short-term `VertexAiSessionService` is intentionally omitted. Provision or update via `scripts/provision_memory_bank.py --project <id> --region asia-southeast1 --update --smoke-test`.
- **Concurrency & Timeouts:** Semaphore-bounded concurrency (`3` for background NPC/replan calls, plus a **dedicated interactive priority semaphore** for player `/chat` & Live outcome evaluation so live replies never stall behind midnight schedule replanning, `v2.24`–`v2.25`), `16s` dialogue timeout (`v2.25`, bumped from `12s` to eliminate cold-cancel retry cliffs; `16s`–`22s` outcome eval, `26s` group eval, `20s` next-day schedule replan, `22s` tabloid Chronicle rewrite, `24s` dynamic reset/season scenario), up to `2` jittered retries. Audit `llm_call` records separate semaphore `queueWaitMs` from `latencyMs` (API execution time).
- **5 Canonical Intents:** `PLAN_DAILY_ROUTINE`, `NPC_TO_NPC_DIALOGUE`, `PLAYER_TO_NPC_DIALOGUE`, `REFLECT_AND_SUMMARIZE`, `OTHERS`.
- **Proximity & Roundtable Conversations:** Up to `3` concurrent conversations (`dist <= 3` Manhattan, `120m` per-villager cooldown, `300m` per-pair cooldown so villagers mingle across the cast instead of repeating the same 1-on-1 chat, blocked when either villager has `energy <= 18`). In `v2.30`, autonomous NPC conversations are generated in a **single multi-turn script call** (`generate_npc_conversation_script`, passing shared village context once + compact per-speaker cards, with clean fallback to per-turn only on invalid JSON): 1-on-1 chats span **`3–5` natural turns** (`NPC_CONVERSATION_MIN_TURNS=3`, `NPC_CONVERSATION_MAX_TURNS=5`), ending cleanly on a closing beat, and 3–4 villager gatherings span **`5–8` turns** (hard SAIF ceiling `MAX_DIALOGUE_TURNS = 12`). In `v2.25`, group `DialogueTurn`s carry `groupParticipants` so the UI keeps each roundtable in a single group thread (instead of splintering into pairs), and 3rd/4th participants receive individual mood/belief/goal/plan outcome evaluation via `evaluate_group_conversation_outcomes`.
- **4-Point Guardrails (`agents/village_agent/guardrails.py`):**
  1. `before_agent_callback` — direct prompt-injection (PIJ) detection + Cloud DLP PII tokenization.
  2. `before_model_callback` — pre-model prompt inspection & Model Armor check.
  3. `after_tool_callback` — indirect PIJ quarantine on retrieved memories.
  4. `after_model_callback` — outbound DLP redaction, URL/markdown-image stripping, and memory-poisoning check.
- **Circuit Breaker & `HALF_OPEN` Auto-Recovery:** 3-state breaker (`CLOSED` → `OPEN` after 2 failures → `HALF_OPEN` after `30s`). While `HALF_OPEN`, `cognitiveStatus` transparently stays `DEGRADED` until a single probe succeeds; `can_attempt_background_cognition()` permits unattended background tasks (capped to `1` pair at a time) to probe automatically so an unattended instance never deadlocks in `DEGRADED` mode.

---

## 5. Always-On Cloud Run, Timeouts & Persistence

- **Always-On Execution:** Cloud Run runs with `min_instances=1`, `max_instances=1`, and `cpu_idle=false` (`--no-cpu-throttling`, instance-based billing). Closing the browser or disconnecting WebSocket/SSE **never pauses** the simulation; it continues at your exact selected speed (`1×`, `2×`, or `4×`) until you press Pause (`0×`) or Reset. On container restart/revision rollout, `FirestoreAuditStore.upsert_run` preserves the original `startedAt` and `initialConflicts` (stamping `resumedAt` instead).
- **What happens if Cloud Run times out?**
  - `timeoutSeconds` (`3600s` = 1 hour max) is strictly a **per-HTTP-request / per-WebSocket-connection** timeout — **not** a container lifetime limit. The `uvicorn` process and `asyncio` background simulation loop continue running independently when an idle WebSocket/SSE connection hits 3600s, and the browser automatically reconnects with exponential backoff (`1s → 15s`).
  - **Container Recycle / Host Maintenance (`SIGTERM`):** Cloud Run grants a `10s` shutdown window. `flush_on_shutdown()` sets `_shutting_down=True`, cancels transient tasks, clears mid-chat locks/bubbles, saves the snapshot (including `day`, `gameMinute`, `speed`, `runId`, `savedSeq`), and flushes pending audit logs. The replacement `min_instances=1` instance loads the snapshot from Firestore and resumes automatically.
  - **Hard Crash / OOM (`SIGKILL`):** Worst-case loss is at most `15s` of ticks (periodic snapshots save every `30` subticks = `15s`, plus immediately on every conversation, trade, pause, reset, and day rollover).
  - **Rolling-Deploy Overlap Guard:** Every `WorldSnapshot` carries a chronological `runId`, monotonic `savedSeq`, and `writerId` (`K_REVISION-<uuid>`). `save_snapshot()` executes a transactional check rejecting stale writes from an outgoing revision (or an older pre-reset `runId`) during the ~10–30s deploy overlap.
  - **Bounded Storage (1 MiB Firestore Safety):** On every day rollover, `bulletin_board` (`<= 20`), `active_events` (`<= 12`), `projects` (`<= 8`), `chronicle` (`<= 10`), `quests` (`<= 12`), `trade_ledger` (`<= 40`), `community_loans` (`<= 10`), and day-keyed dicts are pruned. Per-villager memories are stored in subcollections (`<= 200`/villager + `90d` `expireAt`).

---

## 6. Audio, TTS & Frontend UI

- **Rendering:** HiDPI Phaser 3 canvas (`40×30`), procedural pixel-art tilesets & animated spritesheets, depth-sorted roofs, day/night tinting, weather overlays, camera pan/zoom, clamped speech bubbles, and activity badges.
- **Realtime Voice & Text (`v2.25` — Vertex AI Gemini Live, `gemini-3.8-live` @ `asia-south1`, cross-region fallback `gemini-3.8-live` @ `us-central1`):**
  - Rowan's 1-on-1 (`/ws/live/{villager_id}`) and Option G1 multi-session group (`/ws/live/group?ids=a,b,c`, up to **3 NPCs + Rowan**) conversations proxy bidirectionally through Cloud Run using the same Pattern 1B Direct IAP check (zero credentials exposed to the browser; strict `script-src 'self'` CSP with same-origin `/pcm-capture-processor.js` `AudioWorklet` for 16 kHz PCM capture; gapless 24 kHz Web Audio playback with barge-in interruption and synchronized input/output transcriptions).
  - Supports **both voice and text input** and **both voice and text output** in the same session, with `enable_affective_dialog=True` and a dynamic **Vocal Delivery & State** system instruction reflecting each villager's voice persona, mood/valence, energy/hunger, wallet strain, directed relationship & hidden grudges toward Rowan, active conflicts, and memories.
  - **Unlimited Live conversations per day** (no daily chat count cap); participating NPCs freeze in `SOCIALIZING` during the call (with the existing energy/hunger drain guard) and an optional **Pause village clock** toggle lets the player pause/resume the world. When the session ends, `gemini-4-hydrogen` evaluates the full transcript to apply mood, directed relationship deltas (clamped to **`±25` affinity / `±25` trust per villager per day**), beliefs, goals, conflict tension, stance shifts, events, and schedule adaptations, logging `player_live_chat` to `audit_runs`.
  - In **group Live mode**, each NPC runs in its own Gemini Live session with their own unique voice, private grudge, **remaining schedule**, and **directed relationships toward the other NPCs in the room** (`v2.26`); a deterministic floor manager routes addressed/next speakers (with a prominent **Next reply** selector & **Let `<Name>` Speak Now** button) and silently replicates each spoken line (`turn_complete=False`) to the other NPCs so everyone reacts to one another. Vocal delivery uses directed `-35` Hostile / `-10` Rival thresholds matching the trade engine, and includes a guard preventing hallucinated completed coin trades without the Shop button. On settlement, `evaluate_group_conversation_outcomes` receives per-participant context slices (wants, reputation, conflicts, peer bonds) and returns per-NPC outcomes (including `proposedConflict`/`proposedEvent`) plus directed **NPC-to-NPC `pairDeltas`** (present pairs clamped `±15`/`±10` and `±25/pair/day`; absent villagers mentioned in group or **1:1 Live chat** via `thirdPartyDeltas` clamped `±8`/`±6` with `secret=true` when negative), also applied to non-primary pairs in NPC-only 3–4 roundtables instead of cloning `(v1, v2)`. Launch via **👥 Group Live** picker or active gathering quick-join chips in the chat inbox, or **🎙️ Join Group Live** inside an NPC thread.
- **On-Demand TTS (`gemini-3.8-flash-tts`, fallback `gemini-3.8-flash-lite-tts`):** **12** unique gender-matched prebuilt HD voices (10 villagers + Rowan `Orus` + dedicated 12th tabloid Chronicle narrator `chronicle` / `Laomedeia`) returning 24 kHz WAV via a pooled Vertex AI `genai.Client`, concurrency semaphore (`6`), `2` retries per model with backoff, `128`-entry LRU cache, and pure verbatim synthesis.
  - **1-Click Multi-Turn Conversation Playback (`v2.25`):** Non-Rowan (and archived) conversations are grouped by `conversationId` with a **`▶ Play Conversation` / `⏹ Stop`** button that prefetches all turns in parallel (bounded concurrency `4`, up to `2` client retries on `429`/`5xx`) and plays strictly FIFO while highlighting the active speech bubble.
  - **Tabloid-Style Morning Chronicle + TTS (`v2.25`):** At midnight rollover, `gemini-4-hydrogen` asynchronously rewrites the deterministic *Willowbrook Chronicle* into a playful, cozy-village tabloid edition (*The Willowbrook Tattler & Chronicle*, strictly grounded in verified daily facts, storing an exact integer `dialogueCount` field, falling back cleanly to the deterministic edition if degraded). Every edition includes **`🔊 Read Edition` / `⏹ Stop`** using narrator `Laomedeia` with parallel chunk prefetch and active-line highlighting.
- **Music & Spatial SFX:**
  - `3` bundled Kevin MacLeod MP3 tracks (`frontend/public/music/`) with non-repeating shuffle, auto-advance, Skip button, and `30%` TTS ducking.
  - `12` preloaded seamless spatial SFX MP3 clips (`frontend/public/sfx/`): creek, festival, forge, inn hearth, library, park birds, square bustle, workshop, chime, town bell, rain, thunder.
- **Audio Mixer:** Top-bar **🎚️ Mixer** popover with independent `0–100%` sliders and mute toggles for **Music**, **SFX**, and **Voice**, persisted in `localStorage`.
- **Inspector, `🧠 Mind` Tab & Relationship UI (`v2.23`, `v2.31`):** Selecting a villager → **`🤝 Bonds & Gift`** displays all **10** relationships (scrollable, sorted by directed `myAff` descending) with directed labels, 2D archetype tags, `→ / ←` affinity and trust whenever each diverges by `≥ 10`, rival/hostile row styling, `🤫→` / `🤫←` / `🤫↔` hidden-grudge badges, and `lastGossip` tooltips. The **`🧠 Mind`** tab (`v2.31`) auto-refreshes each day (fetching `25` memories) and shows compact identity/standing/coalition/stance chips, active `TradeCredit` tabs & `CommunityLoan`s (including late interest), pinned `Core Memories`, filterable **`Memory Highlights`** (`Highlights` default hides `CONVERSATION` rows with `importance < 8`, plus `All` and `Chats` tabs with kind/timestamp/importance badges and expandable chat quotes), `Fresh Beliefs & Rumors` (source/confidence/day), and collapsible `Recent Notes & Gossip`. Clicking **`🧠 Why?`** inside any `Chats` thread opens the **`🧠 Inside <Name>'s Mind`** drawer. The **Market** panel displays live `treasuryGold` and `M1`.

---

## 7. Complete REST, SSE & WebSocket API Reference

All `/api/*` and `/ws/*` endpoints require IAP authentication (bypassed only when `ENV=local` and `K_SERVICE` is unset). Routes marked **Director** additionally require the caller to be in `DIRECTOR_ALLOWED_EMAILS` (when configured). Append `?world_id=<slug>` (or `X-World-Id`) on supported endpoints to operate in an isolated in-memory sandbox (up to `5` LRU sandboxes).

### Health
| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Probe / IAP | Fast (`<1ms`, zero DB I/O) liveness + `simDay`, `gameMinute`, `simSpeed`, `runId`, `writerId`, `lastTickAt`, `lastTickAgeSec`, `auditLogEnabled`, `auditEventsWritten`, `auditEventsDropped`, `memoryBank` (`enabled`, `status`, `location`, `engineId`, `ingestedCount`, `retrievedCount`, `errorCount`, `lastError`). |
| `GET` | `/healthz` | Probe / Internal | Startup/readiness probe checking repository health and `cognitiveStatus` (`200` or `503 UPSTREAM_UNAVAILABLE_DEGRADED`). Note: Google Cloud Run Direct IAP may intercept `/healthz` externally; use `/health` through IAP. |

### World & Civic
| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/world/map` | User | Full `40×30` tile layers, walkability matrix, and 12 zone metadata objects. |
| `GET` | `/api/v1/world/state` | User | Current `WorldSnapshot` (clock, villagers, weather, market, conflicts, projects, alliances, steward, loans, etc.). |
| `GET` | `/api/v1/world/items` | User | 10-item `ITEM_CATALOG` metadata. |
| `GET` | `/api/v1/world/relationships` | User | All pairwise `RelationshipEdge` records. |
| `GET` | `/api/v1/world/chronicle` | User | Rolling *Willowbrook Chronicle* editions (last 10). |
| `GET` | `/api/v1/world/bulletin` | User | Pinned Town Square bulletin board notices (last 20). |
| `POST` | `/api/v1/world/bulletin` | User | Post a notice (`{title, body, zoneId?}`). |
| `POST` | `/api/v1/world/control` | **Director** | Set simulation speed (`{speed: 0\|1\|2\|4}`). Supports `X-Idempotency-Key`. |
| `POST` | `/api/v1/world/reset` | **Director** | Reset world to Day 1 `06:00` (`{confirm: true}`). Starts at `RESET_DEFAULT_SPEED` (`0`). Preserves `audit_runs/`. Supports `X-Idempotency-Key`. |
| `POST` | `/api/v1/world/projects/{project_id}/contribute` | User | Contribute an item (`itemId`) and/or `goldAmount` to an active Guild Project. |
| `POST` | `/api/v1/world/steward/endorse` | User | Endorse a candidate (`{candidateId}`) for the current season's Steward Election. |

### Economy, Social & Quests
| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/world/market` | User | Live prices, trade ledger, volume, inflation index, player & villager wallets. |
| `POST` | `/api/v1/world/market/buy` | User | Buy item from villager (`{villagerId, itemId, quantity, note?}`). |
| `POST` | `/api/v1/world/market/sell` | User | Sell item to villager (`{villagerId, itemId, quantity, note?}`). |
| `GET` | `/api/v1/world/conflicts` | User | Active & resolved `MAJOR` and `EMERGENT` conflicts. |
| `POST` | `/api/v1/world/conflicts/{conflict_id}/mediate` | User | Mediate or side (`{stance: "BACK_A"\|"BACK_B"\|"COMPROMISE", note?}`). |
| `GET` | `/api/v1/world/quests` | User | Open, active, and completed quests + player inventory. |
| `POST` | `/api/v1/world/quests/{quest_id}/accept` | User | Accept an open quest. |
| `POST` | `/api/v1/world/quests/{quest_id}/complete` | User | Complete an active quest (transfers required item & awards reward). |

### Director Controls
| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/world/events` | **Director** | Inject a world event (`{title, description, kind, zoneId, durationMinutes, weatherOverride?, startMinute?, scheduledDay?}`). |
| `POST` | `/api/v1/world/weather` | **Director** | Override weather (`{condition, description?}`). |

### Player Avatar & Villagers
| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/player/move` | User | Move Rowan via `(x, y)`, `zoneId`, or `direction` (`up\|down\|left\|right`). |
| `POST` | `/api/v1/player/ring-bell` | User | Ring Town Square bell to summon nearby villagers. |
| `GET` | `/api/v1/villagers/{villager_id}/memories` | User | List villager episodic memories (`?limit=10`, max 40). |
| `POST` | `/api/v1/villagers/{villager_id}/gift` | User | Gift an inventory item (`{itemId, note?}`). |
| `POST` | `/api/v1/villagers/{villager_id}/chat` | User | Chat with a villager (`{message}`). Rate-limited `10 req/min`. Supports `X-Idempotency-Key`. |

### External AI Agent API (UI-as-API)
| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/agent/observation` | User | Snapshot + structured action affordances for headless agents. |
| `GET` | `/api/v1/agent/history` | User | Dialogue, events, chronicle, relationships, adapted schedules, beliefs, core memories, market, conflicts, wallets, wants. |
| `GET` | `/api/v1/agent/feedback` | User | List submitted agent/QA bug reports and suggestions. |
| `POST` | `/api/v1/agent/feedback` | User | File a `BUG_REPORT` or `FEATURE_SUGGESTION`. |
| `POST` | `/api/v1/agent/act` | User | Unified action dispatch (`control`, `move`, `ring_bell`, `chat`, `gift`, `buy`, `sell`, `mediate_conflict`, `post_bulletin`, `inject_event`, `set_weather`, `accept_quest`, `complete_quest`, `submit_feedback`, `step_ticks`, `reset`). |
| `GET` | `/api/v1/agent/stream` | User | Real-time SSE stream (`world_snapshot`, `world_tick`, `dialogue_turn`, `market_trade`, `conflict_update`, `bulletin_post`, `world_event`, `weather_change`, `town_bell`, `agent_feedback`). |
| `GET` | `/api/v1/docs/agent-api` | User | Markdown guide (`docs/AGENT_PLAYABLE_API.md`). |

### Voice & Realtime WebSocket
| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/tts/voices` | User | Catalog of all 12 unique Gemini TTS voices (10 villagers + Rowan `Orus` + Chronicle narrator `Laomedeia`). |
| `POST` | `/api/v1/tts/speak` | User | Synthesize `audio/wav` (`{speakerId, text, mood?}`). Rate-limited `60 req/min` (`v2.25`, for parallel multi-turn & news batches). |
| `GET` | `/api/v1/live/config` | User | Vertex AI Gemini Live configuration (`model`, `location`, sample rates, `unlimitedConversations`, `±25` daily cap, 12 voices). |
| `WS` | `/ws/live/{villager_id}` | User | Unlimited 1-on-1 Vertex AI Gemini Live bidirectional voice (16/24 kHz PCM) & text proxy (`v2.25`). Settles outcomes on `end`. |
| `WS` | `/ws/live/group?ids=...` | User | Option G1 multi-session Gemini Live group voice & text proxy (up to 3 NPCs + Rowan, `v2.25`). |
| `WS` | `/ws/world` | User | Realtime bidirectional socket (4 KiB max msg, `ping` → `{"type":"pong"}`, broadcasts snapshots/ticks/events). |

OpenAPI interactive schema is served at `/openapi.json` and `/docs` when authenticated.

---

## 8. Configuration Reference (`.env`)

Copy [`.env.example`](./.env.example) → `.env` (never commit `.env`).

| Variable | Default | Description |
| :--- | :--- | :--- |
| `ENV` | `local` | Runtime environment (`local`, `nonprod`, `prod`). |
| `STORAGE_BACKEND` | `sqlite` | `sqlite` (local) or `firestore` (GCP). |
| `LOCAL_SQLITE_PATH` | `./data/world_sim.sqlite3` | SQLite file path when `STORAGE_BACKEND=sqlite`. |
| `FIRESTORE_DATABASE` | `(default)` | Firestore database name. |
| `GOOGLE_CLOUD_PROJECT` | — | GCP project ID for Vertex AI, Firestore, DLP, Model Armor. |
| `GCP_REGION` / `AI_REGION` | `asia-southeast1` | Primary GCP region. |
| `MODEL_LOCATION` | `global` | Vertex AI location (`global` uses `MODEL_ORCHESTRATOR`, else `MODEL_REGIONAL_FALLBACK`). |
| `MODEL_ORCHESTRATOR` | `gemini-4-hydrogen` | Primary Gemini 4 model ID. |
| `MODEL_REGIONAL_FALLBACK` | `gemini-4-argon` | Regional fallback model ID. |
| `THINKING_LEVEL_DIALOGUE` | `MINIMAL` | `MINIMAL`, `LOW`, `MEDIUM`, `HIGH`, or `XHIGH` (NPC script/dialogue). |
| `THINKING_LEVEL_PLANNER` | `MINIMAL` | `MINIMAL`, `LOW`, `MEDIUM`, `HIGH`, or `XHIGH` (nightly schedule replan). |
| `THINKING_LEVEL_EVAL` | `LOW` | `MINIMAL`, `LOW`, `MEDIUM`, `HIGH`, or `XHIGH` (outcome evals, dynamic scenario, tabloid). |
| `MODEL_MAX_OUTPUT_TOKENS` | `1536` | Clamped `256..4096`. |
| `GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts` | Primary TTS model (`GEMINI_TTS_FALLBACK_MODEL=gemini-3.8-flash-lite-tts`). |
| `GEMINI_LIVE_MODEL` | `gemini-3.8-live` | Primary Vertex AI Gemini Live model (`v2.25`). |
| `GEMINI_LIVE_LOCATION` | `asia-south1` | Closest GA Vertex AI region for `gemini-3.8-live` (cross-region fallback `GEMINI_LIVE_FALLBACK_MODEL=gemini-3.8-live` @ `GEMINI_LIVE_FALLBACK_LOCATION=us-central1`; set fallback empty to disable). |
| `IAP_AUDIENCE` | — | Expected IAP JWT audience on Cloud Run. |
| `DIRECTOR_ALLOWED_EMAILS` | — | Comma-separated emails allowed to call Director routes (control/reset/events/weather). |
| `MODEL_ARMOR_TEMPLATE` | `""` | Optional Model Armor template resource name. |
| `DLP_DEIDENTIFY_TEMPLATE` / `DLP_INSPECT_TEMPLATE` | `""` | Optional Cloud DLP templates. |
| `REQUIRE_LIVE_MODEL_ARMOR` | `false` (`true` in prod) | Fail closed if `MODEL_ARMOR_TEMPLATE` is unset. |
| `RESET_DEFAULT_SPEED` | `0` | Speed immediately after `/api/v1/world/reset` (`0`=paused, `1`, `2`, `4`). |
| `DETAILED_AUDIT_LOG_ENABLED` | `false` (`true` on nonprod Cloud Run) | Master toggle for persistent detailed audit logging. |
| `DETAILED_AUDIT_LOG_COLLECTION` | `audit_runs` | Isolated top-level Firestore collection (must not be `worlds`). |
| `DETAILED_AUDIT_LOG_RETENTION_DAYS` | `30` | Days until `expireAt` TTL timestamp (`0` omits `expireAt`). |
| `DETAILED_AUDIT_LOG_INCLUDE_PROMPTS` | `true` | Store full post-DLP-sanitized `systemPrompt`, `userPrompt`, and `rawResponse`. |
| `DETAILED_AUDIT_LOG_SNAPSHOT_INTERVAL_MINUTES` | `60` | In-game minutes between periodic full `state_snapshot` docs (`0` disables). |
| `DETAILED_AUDIT_LOG_MAX_PROMPT_CHARS` | `16000` | Per-field truncation cap (`500..100000`); records original char length + `truncated` flag. |
| `MEMORY_BANK_ENABLED` | `false` (`true` on nonprod Cloud Run) | Enable standalone **Vertex AI Agent Engine Memory Bank** (`v2.28`) for long-term cross-language semantic recall scoped by `(run_id, villager_id)` (instant zero-leak reset isolation). |
| `MEMORY_BANK_LOCATION` | `asia-southeast1` | Region hosting the Vertex AI Reasoning Engine Memory Bank resource (co-located with Cloud Run). |
| `MEMORY_BANK_AGENT_ENGINE_ID` | `""` (`2633717376616497152` on nonprod) | Reasoning Engine ID or full resource name provisioned via `scripts/provision_memory_bank.py` (`gemini-4-hydrogen` @ `global` consolidation + `text-embedding-005` @ `asia-southeast1` similarity search; thinking level is managed by Vertex AI). |
| `MEMORY_BANK_TIMEOUT_SEC` | `4.0` | Per-request timeout (`0.5..15.0s`) with 60s circuit breaker after 5 consecutive errors (falls back cleanly to RAM/Firestore recency cache). |
| `MEMORY_BANK_TOP_K` | `5` | Default top-K semantic memories retrieved (`1..12`). |
| `DISABLE_BG_LOOP` | `false` | Set `true` in unit tests to disable the 2 Hz background loop. |
| `NONPROD_MIN_INSTANCES` / `NONPROD_MAX_INSTANCES` | `1` / `1` | Non-prod Cloud Run scaling (always-on single-writer). |
| `PROD_MIN_INSTANCES` / `PROD_MAX_INSTANCES` | `1` / `1` | Prod Cloud Run scaling. |

---

## 9. Detailed Firestore Audit Logging & Troubleshooting Guide

When `DETAILED_AUDIT_LOG_ENABLED=true`, World-Sim records every Gemini LLM prompt/response, dialogue turn, player interaction, trade, conflict change, relationship shift, emotion shift, schedule mutation, civic event, lifecycle event, and periodic full state snapshot via a non-blocking, batched background worker (`25` docs/batch, `1s` flush, `2,500`-item bounded queue). **Audit writes can never block or crash the simulation.**

### 9.1 Turning Logging On or Off
- **Local (`.env`):** Set `DETAILED_AUDIT_LOG_ENABLED=true` (or `false`) and restart `uvicorn`.
- **Cloud Run (without rebuilding):**
  ```bash
  # Turn OFF
  gcloud run services update world-sim-gateway-nonprod \
    --project=world-sim-np-202612 --region=asia-southeast1 \
    --update-env-vars=DETAILED_AUDIT_LOG_ENABLED=false

  # Turn ON (with metadata-only LLM logs to cut storage size)
  gcloud run services update world-sim-gateway-nonprod \
    --project=world-sim-np-202612 --region=asia-southeast1 \
    --update-env-vars=DETAILED_AUDIT_LOG_ENABLED=true,DETAILED_AUDIT_LOG_INCLUDE_PROMPTS=false
  ```
- **Via Cloud Build deploy:** Override `_DETAILED_AUDIT_LOG_ENABLED=false` in `--substitutions`.

### 9.2 Schema & Why Logs Survive Resets
Active game state lives under `worlds/{worldId}`. Detailed audit logs live in a **separate top-level collection** (`audit_runs` by default, validated never to equal `worlds`), so `clear_world()` during `/api/v1/world/reset` **never touches it**. Each reset marks the previous run with `endedAt`, `endReason: "reset"`, and `endSummary`, then creates a new `runId` linked via `previousRunId`.

**Zero composite indexes are required:**
- **Run document:** `audit_runs/{runId}` (where `runId = run-YYYYMMDDTHHMMSSffffffZ-<8hex>`)
  - `runId`, `worldId`, `revision`, `writerId`, `env`, `startedAt`, `endedAt`, `endReason`, `previousRunId`, `lastEventAt`, `lastDay`, `lastGameMinute`, `eventCount`, `llmCallCount`, `dialogueCount`, `tradeCount`, `initialConflicts`, `metadata`, `endSummary`, `expireAt`.
- **Event subcollection:** `audit_runs/{runId}/events/{seq:08d}-{6hex}`
  - `eventId`, `seq`, `runId`, `worldId`, `recordedAt`, `day`, `gameMinute`, `clock`, `speed`, `category`, `eventType`, `actorIds`, `summary`, `payload`, `expireAt`.
- **Local SQLite mirror:** Uses separate `audit_runs` and `audit_events` tables in `LOCAL_SQLITE_PATH` (also untouched by `clear_world()`).
- **Privacy (SAIF-EDH):** Stored Gemini prompts and responses are strictly **post-DLP-sanitized** (`before_agent_callback` / `before_model_callback` / `after_model_callback`).

### 9.3 Event Categories & Types
| Category | `eventType` values | What's inside `payload` |
| :--- | :--- | :--- |
| `lifecycle` | `run_started`, `run_resumed`, `run_reset`, `speed_changed`, `shutdown_flush` | `writerId`, `previousRunId`, `initialConflicts`, speed transition, final run summary |
| `llm_call` | `generate_npc_dialogue_turn`, `evaluate_npc_conversation_outcome`, `evaluate_player_live_conversation_outcome`, `evaluate_group_conversation_outcomes`, `generate_player_reaction`, `plan_next_day_schedule`, `generate_dynamic_world_scenario`, `rewrite_chronicle_tabloid` | `modelId`, `thinkingLevel`, `status`, `attempts`, `queueWaitMs`, `latencyMs`, `tokenUsage`, `error`, `systemPrompt`, `userPrompt`, `rawResponse` (when `INCLUDE_PROMPTS=true`) |
| `dialogue` | `npc_turn`, `npc_conversation_outcome`, `player_chat`, `player_live_chat_started`, `player_live_chat` | Full turn text, `conversationId`, moods/valence, reaction deltas, `systemInstruction` (on `player_live_chat_started`), `tradeNote`, `adaptationNotes` |
| `player_interaction` | `market_buy`, `market_sell`, `conflict_mediate`, `bulletin_post`, `inject_event`, `set_weather`, `gift`, `quest_accept`, `quest_complete`, `player_move`, `ring_bell`, `project_contribute`, `steward_endorse`, `submit_feedback`, `agent_act_*` | `caller` email + sanitized parameters & result |
| `trade` | `npc_trade`, `meal`, `wholesale`, `barter`, `export`, `import`, `credit`, `player_buy`, `player_sell`, `loan_issued`, `loan_repaid`, `credit_issued`, `credit_repaid`, `credit_defaulted`, `daily_fiscal_settlement` | Full `TradeTransaction`, `CommunityLoan`, `TradeCredit`, or midnight fiscal ledger (`levyCollected`, `stipendsPaid`, `stipendRecipients`, `externalSink` [`0` in `v2.29`], `moneySupply`) |
| `conflict` | `conflict_created`, `conflict_updated` | `previous` & `current` tension, status, crisisLevel, `sideAIds`, `sideBIds`, `winningSide` |
| `relationship` | `relationship_changed` | `sourceId`, `targetId`, `previous` & `current` (including directed affinity/trust and `forwardGrudgeHidden`/`reverseGrudgeHidden`), `deltaAffinity`, `deltaTrust` |
| `emotion` | `emotion_changed` | Emitted on mood label change or `|Δvalence| >= 8`; includes `emotionDrivers`, `gold`, `needs` |
| `schedule` | `schedule_mutation`, `next_day_replan` | Adaptation reason/summary or nightly reflection |
| `civic` | `weather_changed`, `bulletin_posted`, `world_event_created`, `chronicle_published`, `alliance_formed`, `project_progress`, `project_completed`, `steward_elected`, `harvest_fair_completed`, `rumor_dismissed_low_trust` | Full corresponding domain object (or dismissed rumor `claim`, `source`, `trust`) |
| `state_snapshot` | `snapshot_run_started`, `snapshot_run_resumed`, `snapshot_periodic`, `snapshot_before_reset`, `snapshot_shutdown` | Full compact world state (all villagers, wallets, needs, wants, beliefs, market, conflicts, relationships, alliances, steward, loans, projects) |

### 9.4 Investigating Logs with `scripts/inspect_audit_logs.py`
Authenticate ADC once (`gcloud auth application-default login`), then run *(automatically uses the Firestore Python SDK if installed, or falls back seamlessly to the Firestore REST API v1 using `google-auth` + `urllib` with zero extra packages)*:

```bash
# 1. List all runs (including ended runs from BEFORE a reset!)
.venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 runs

# 2. High-level summary of a run (event counts, LLM latency/tokens, Gini wealth, M1 ledger reconciliation — auto-detects 1,025g legacy vs 1,045g+ baseline from snapshot_run_started — mood/conflict breakdown)
.venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 summary --run latest
# Or inspect a specific older run from step 1:
.venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 summary --run run-20261222T060000000000Z-a1b2c3d4

# 3. Inspect exact Gemini system/user prompts and raw responses
.venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 prompts \
  --run latest --actor clara-baker --day 3 --limit 5

# 4. Trace why two villagers fell out (dialogue + conflict + relationship + emotion timeline)
.venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 events \
  --run latest --category dialogue,conflict,relationship,emotion --actor bram-blacksmith --min-day 2 --max-day 4 --limit 60

# 5. Inspect all trades & loans (full JSON payloads)
.venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 events \
  --run latest --category trade --limit 30 --full

# 6. Find LLM errors or guardrail blocks
.venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 events \
  --run latest --category llm_call --search '"status": "error"' --full

# 7. Export an entire run to JSONL for offline analysis (Python / jq)
.venv/bin/python scripts/inspect_audit_logs.py --project world-sim-np-202612 export \
  --run latest --out /tmp/willowbrook_run.jsonl

# 8. Inspect local SQLite audit logs instead of Firestore
.venv/bin/python scripts/inspect_audit_logs.py --backend sqlite --sqlite ./data/world_sim.sqlite3 runs
```

### 9.5 Inspecting in Google Cloud Console (Firestore Studio)
1. Open **Google Cloud Console → Firestore → Databases → `(default)` → Data** for project `world-sim-np-202612`.
2. Open the **`audit_runs`** collection. Sort/browse documents by `runId` (newest timestamps are at the bottom, or filter/order by `startedAt DESC`).
3. Click any run document to check `startedAt`, `endedAt`, `previousRunId`, `eventCount`, `llmCallCount`, and `initialConflicts`.
4. Expand its **`events`** subcollection; documents are lexicographically ordered by `seq` (`00000001-...`). Add a single-field filter such as `category == "llm_call"` or `actorIds array-contains "clara-baker"` or `day == 4` (no composite index needed).

### 9.6 Quick One-Liner Python Query & Firestore TTL Policy
```bash
# Quick check of audit health counters on the live Cloud Run instance (via IAP or local):
curl -s http://127.0.0.1:8000/health | jq '{runId, simDay, simSpeed, auditLogEnabled, auditEventsWritten, auditEventsDropped}'

# Enable automatic Firestore TTL cleanup using `expireAt` (one-time per project):
gcloud firestore fields ttls update expireAt \
  --project=world-sim-np-202612 --database='(default)' \
  --collection-group=events --enable-ttl

gcloud firestore fields ttls update expireAt \
  --project=world-sim-np-202612 --database='(default)' \
  --collection-group=audit_runs --enable-ttl

# Check Cloud Run container/application logs for warnings or slow ticks:
gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="world-sim-gateway-nonprod" AND severity>=WARNING' \
  --project=world-sim-np-202612 --limit=50 --format='table(timestamp,severity,textPayload)'
```

---

## 10. Local Development, Testing & Deployment

### Run Locally
```bash
cp .env.example .env
gcloud auth application-default login

# Single-origin FastAPI + built Phaser 3 SPA (http://127.0.0.1:8000)
ENV=local STORAGE_BACKEND=sqlite DETAILED_AUDIT_LOG_ENABLED=true \
  GOOGLE_CLOUD_PROJECT="world-sim-np-202612" \
  .venv/bin/uvicorn world_sim.app:app --host 127.0.0.1 --port 8000

# Optional Vite HMR dev server (Terminal 2, http://127.0.0.1:5173)
cd frontend && npm run dev
```

### Verification Suite
```bash
.venv/bin/ruff check backend/ agents/ evals/ tests/ scripts/
.venv/bin/mypy backend/ agents/ evals/
.venv/bin/pytest -v
PYTHONPATH=backend:. .venv/bin/python evals/run_eval.py
cd frontend && npm run typecheck && npm run test && npm run build
```

### Deploy to Non-Prod (Cloud Build — Always via `cloudbuild.yaml`)
```bash
SHA="$(git rev-parse --short HEAD)"
BRANCH="$(git rev-parse --abbrev-ref HEAD)"
gcloud builds submit --config=cloudbuild.yaml \
  --project=world-sim-np-202612 --region=asia-southeast1 \
  --substitutions="_BUILD_TAG=v228-${SHA},_MERGED_BRANCH=${BRANCH}" .
```
*(Current verified baseline: `293` Python unit + Hypothesis PBT tests, `35` Frontend Vitest tests, `6/6 + 2/2 + 2/2` evals, `10/10` strict Google Cloud WAF/SAIF audit. Note: Cloud Build Step 9 `7-post-merge-spanner-graph-sync` returns an expected `404` while external Spanner MCP is offline; verify Steps 0–8 pass and confirm the new Cloud Run revision at `100%` traffic.)*
For provisioning a brand-new GCP project, run `./scripts/bootstrap-gcp-project.sh` and apply `terraform/` (which configures Pattern 1B Direct IAP, `min_instance_count=1`, `max_instance_count=1`, `cpu_idle=false`, and `timeout=3600s`). Never push directly to `main` or promote to `prod` without a reviewed PR and `GATE_3_PROD_DEPLOY`.

---

## 11. Governance & Specifications
- **Unified Feature SDD:** [`specs/features/SPEC-20261221-WORLD-SIM-UNIFIED.md`](./specs/features/SPEC-20261221-WORLD-SIM-UNIFIED.md)
- **Re-Baselined System Spec:** [`specs/baseline/world-sim-baseline.md`](./specs/baseline/world-sim-baseline.md)
- **Agent-Playable API Guide:** [`docs/AGENT_PLAYABLE_API.md`](./docs/AGENT_PLAYABLE_API.md)
- **WAF & SAIF 2.0 Review:** [`docs/waf-saif-review_world-sim.md`](./docs/waf-saif-review_world-sim.md)
- **Architecture:** [`docs/world-sim-architecture.md`](./docs/world-sim-architecture.md) & [`docs/world-sim-architecture.html`](./docs/world-sim-architecture.html)
- **Progress Report:** [`specs/plan/PROGRESS_REPORT_20261221.md`](./specs/plan/PROGRESS_REPORT_20261221.md)
- **Security Audit:** [`docs/codemender-audit-20261207.md`](./docs/codemender-audit-20261207.md)
