# World-Sim: Willowbrook 2D AI Village Life Simulation

A browser-based **2D Village Life Simulation** powered by **Phaser 3 + React/Vite/TypeScript** on the frontend and **FastAPI/WebSockets + Google ADK 2.0 / Gemini 4 Hydrogen (`gemini-4-hydrogen`)** on the backend, built under the **3-Phase AI-SDLC**, **Google Cloud Well-Architected Framework (WAF 6 Pillars)**, and **Google Secure AI Framework (SAIF 2.0)**.

## Features
- **32×24 Pixel-Art Village (`Phaser 3`):** Procedural pixel-art tilesets & 6 animated villager spritesheets across 8 zones (*Sunlit Bakery, Willowbrook Farm, Ember Forge, Whispering Park, Town Square, Dewdrop Apothecary, Lantern Inn, Starlight Library*) with layered roof depth sorting, subtle day/night lighting, camera pan/zoom, activity badges, and floating speech bubbles.
- **Autonomous Daily Activities & Natural Conversations (`gemini-4-hydrogen`):** 6 villagers follow deterministic 24-hour routines via A* pathfinding while holding natural multi-turn NPC-to-NPC and Player-to-NPC conversations grounded in episodic memories and protected by 4-point SAIF 2.0 Model Armor + Cloud DLP guardrails.
- **WAF-03 Graceful Degradation:** Deterministic movement and daily schedules never stutter or freeze if Vertex AI is unavailable, surfacing transparent `DEGRADED` status instead of fabricated dialogue.

## Live Non-Prod Deployment (Google Cloud Run — Direct IAP)
- **Live App URL:** https://world-sim-gateway-nonprod-xgj5z7s6ha-as.a.run.app *(GCP Project `world-sim-np-202612`, `asia-southeast1`, revision `world-sim-gateway-nonprod-00002-mlg`, Pattern 1B Direct Cloud Run IAP)*
- **Consolidation PR Branch:** https://github.com/pantana-na/world-sim/pull/new/feat/waf-saif-best-practices

## Quickstart: Run Locally in Your Browser
```bash
# 1. Configure local environment (set GOOGLE_CLOUD_PROJECT for live Gemini 4 Hydrogen via Vertex AI ADC)
cp .env.example .env
# Ensure Vertex AI ADC is authenticated:
gcloud auth application-default login

# 2. Run the FastAPI + Phaser 3 single-origin server (serves pre-built frontend/dist automatically)
ENV=local STORAGE_BACKEND=sqlite GOOGLE_CLOUD_PROJECT="<YOUR_GCP_PROJECT>" \
  .venv/bin/uvicorn world_sim.app:app --host 127.0.0.1 --port 8000
# Open http://127.0.0.1:8000 in your browser!

# Or run Vite HMR dev server alongside FastAPI:
# Terminal 1: .venv/bin/uvicorn world_sim.app:app --host 127.0.0.1 --port 8000 --reload
# Terminal 2: cd frontend && npm run dev   # http://127.0.0.1:5173
```

## Verification & Testing
```bash
.venv/bin/ruff check backend/ agents/ tests/
.venv/bin/mypy backend/ agents/
.venv/bin/pytest -v
cd frontend && npm run test && npm run build
```

## Deploy to a Dedicated New GCP Project (Phase 3)
```bash
./scripts/bootstrap-gcp-project.sh --project world-sim-nonprod-001 --billing <BILLING_ACCOUNT_ID>
# Then deploy via Cloud Build (`cloudbuild.yaml`) + Terraform Infrastructure Manager (`terraform/`).
```

## Governance & Specifications
- **Unified Feature SDD:** [`specs/features/SPEC-20261221-WORLD-SIM-UNIFIED.md`](./specs/features/SPEC-20261221-WORLD-SIM-UNIFIED.md)
- **Re-Baselined System Spec:** [`specs/baseline/world-sim-baseline.md`](./specs/baseline/world-sim-baseline.md)
- **WAF & SAIF 2.0 Review:** [`docs/waf-saif-review_world-sim.md`](./docs/waf-saif-review_world-sim.md)
- **Architecture:** [`docs/world-sim-architecture.md`](./docs/world-sim-architecture.md) & [`docs/world-sim-architecture.html`](./docs/world-sim-architecture.html)
- **Progress Report:** [`specs/plan/PROGRESS_REPORT_20261221.md`](./specs/plan/PROGRESS_REPORT_20261221.md)
- **Security Audit:** [`docs/codemender-audit-20261207.md`](./docs/codemender-audit-20261207.md)
