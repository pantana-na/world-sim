# World-Sim Workspace Agent Settings

Repository-level overrides for the AI-SDLC constitution (`core_sdlc_and_safety_constitution.md`, Section 5). Kept outside `AI-SDLC MANAGED` markers so toolkit sync preserves them.

## Autonomous Self-Improvement Loop (Non-Prod Only)

- `autonomous_loop_hitl_exemption: on`
- `autonomous_loop_max_iterations: 5`

**Scope:** Applies only when a continuous autonomous self-improvement loop (e.g., `/goal`) is explicitly triggered. Single-shot tasks keep normal HITL gates. All Section 4 safety rails, zero-quick-patch rules, PR-only merges to `main`, `--config=cloudbuild.yaml` builds, and `GATE_3_PROD_DEPLOY` remain strictly enforced. Non-prod Cloud Run deploys remain enabled; the loop stops after 5 iterations, on manual stop, expired credentials, a required `prod` action, or repeated consecutive failures without progress.
