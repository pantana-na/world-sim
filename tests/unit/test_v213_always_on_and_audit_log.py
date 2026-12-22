"""v2.13 Deterministic Unit Tests: Always-On Cloud Run reliability, repeating seasons & persistent audit logging."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from agents.village_agent.agent import (
    VILLAGE_LORE_SYSTEM_CONTEXT,
    CircuitBreaker,
    ModelRuntimeConfig,
    VillageCognitiveClient,
)
from world_sim.app import create_app
from world_sim.audit_log import DetailedAuditLogger, SqliteAuditStore
from world_sim.config_loader import AuditLogConfig, load_audit_log_config, load_reset_default_speed
from world_sim.engine import VillageSimulation
from world_sim.market_and_conflicts import (
    create_initial_projects,
    maybe_award_seasonal_craft_champion,
    maybe_spawn_followup_guild_project,
    maybe_spawn_traveling_caravan,
)
from world_sim.models import BulletinPost, MarketState, WorldEvent
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_terraform_and_cloudbuild_enforce_always_on_single_writer() -> None:
    tf_main = (REPO_ROOT / "terraform" / "main.tf").read_text(encoding="utf-8")
    tf_vars = (REPO_ROOT / "terraform" / "variables.tf").read_text(encoding="utf-8")
    cb = (REPO_ROOT / "cloudbuild.yaml").read_text(encoding="utf-8")

    assert "cpu_idle          = false" in tf_main or "cpu_idle = false" in tf_main
    assert "request_timeout_seconds" in tf_main and "request_timeout_seconds" in tf_vars
    assert "DETAILED_AUDIT_LOG_ENABLED" in tf_main and "DETAILED_AUDIT_LOG_ENABLED" in cb
    assert "RESET_DEFAULT_SPEED" in tf_main and "RESET_DEFAULT_SPEED" in cb
    assert "--no-cpu-throttling" in cb
    assert "--min-instances=" in cb
    assert "--timeout=" in cb


def test_lore_context_lists_all_12_zones_and_10_villagers() -> None:
    for name in ("Clara", "Bram", "Mei", "Owen", "Tariq", "Nora", "Darius", "Elena", "Mateo", "Priya", "Rowan"):
        assert name in VILLAGE_LORE_SYSTEM_CONTEXT
    for zone in ("Timber Mill", "Loom House", "Clay Kiln", "Willow Creek Dock"):
        assert zone in VILLAGE_LORE_SYSTEM_CONTEXT
    assert "12 zones" in VILLAGE_LORE_SYSTEM_CONTEXT
    assert "10 villagers" in VILLAGE_LORE_SYSTEM_CONTEXT


def test_circuit_breaker_half_open_allows_background_probe_recovery(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 100.0
    monkeypatch.setattr("agents.village_agent.agent.time.monotonic", lambda: now)
    cb = CircuitBreaker(failure_threshold=2, recovery_timeout_sec=30.0)
    assert cb.can_probe_or_healthy() is True
    cb.record_failure()
    cb.record_failure()
    assert cb.state == "OPEN"
    assert cb.is_healthy() is False
    assert cb.can_probe_or_healthy() is False

    now = 135.0
    assert cb.state == "HALF_OPEN"
    # Status remains DEGRADED until a probe actually succeeds (WAF-03)
    assert cb.is_healthy() is False
    # Background cognition IS allowed to send a single recovery probe
    assert cb.can_probe_or_healthy() is True
    assert cb.allow_request() is True
    # While probe is in flight, no second concurrent probe is allowed
    assert cb.can_probe_or_healthy() is False
    cb.record_success()
    assert cb.state == "CLOSED"
    assert cb.is_healthy() is True
    assert cb.can_probe_or_healthy() is True


def test_sqlite_repository_rejects_stale_snapshot_writes() -> None:
    repo = SqliteWorldRepository(":memory:")
    sim_a = VillageSimulation(repository=repo)
    run_id = sim_a.run_id
    snap1 = sim_a.get_snapshot(for_save=True)
    snap2 = snap1.model_copy(update={"saved_seq": snap1.saved_seq + 5, "day": 3, "writer_id": "rev-new-1111"})
    repo.save_snapshot(snap2)

    # Older seq from same run & different writer must be ignored
    stale_same_run = snap1.model_copy(update={"saved_seq": snap1.saved_seq + 2, "day": 1, "writer_id": "rev-old-0000"})
    repo.save_snapshot(stale_same_run)
    loaded = repo.load_snapshot(sim_a.world_id)
    assert loaded is not None and loaded.day == 3 and loaded.run_id == run_id

    # Equal seq from DIFFERENT writer must also be ignored
    equal_seq_diff_writer = snap2.model_copy(update={"day": 2, "writer_id": "rev-old-0000"})
    repo.save_snapshot(equal_seq_diff_writer)
    loaded2 = repo.load_snapshot(sim_a.world_id)
    assert loaded2 is not None and loaded2.day == 3

    # Older timestamped runId must not overwrite newer reset runId
    newer_run = "run-20990101T000000000000Z-ffffffff"
    snap_new_run = snap2.model_copy(update={"run_id": newer_run, "saved_seq": 1, "day": 1})
    repo.save_snapshot(snap_new_run)
    repo.save_snapshot(snap2.model_copy(update={"saved_seq": 999, "day": 99}))
    loaded3 = repo.load_snapshot(sim_a.world_id)
    assert loaded3 is not None and loaded3.run_id == newer_run and loaded3.day == 1


async def test_reset_starts_paused_by_default_and_audit_logs_survive_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENV", "local")
    monkeypatch.delenv("K_SERVICE", raising=False)
    db_path = tmp_path / "world_test.sqlite3"
    repo = SqliteWorldRepository(db_path=db_path)
    store = SqliteAuditStore(db_path=db_path)
    cfg = AuditLogConfig(
        enabled=True,
        collection="audit_runs",
        retention_days=14,
        include_prompts=True,
        snapshot_interval_minutes=60,
        max_prompt_chars=4000,
    )
    audit = DetailedAuditLogger(cfg, store=store)

    def _fake_llm(_cfg: ModelRuntimeConfig, _sys: str, _usr: str) -> str:
        return json.dumps({"reply": "Fresh loaves are out!", "mood": "cheerful", "affinityDelta": 3, "trustDelta": 2})

    cog = VillageCognitiveClient(generate_fn=_fake_llm)
    sim = VillageSimulation(repository=repo, cognitive_client=cog, audit_logger=audit)
    first_run_id = sim.run_id

    app = create_app(simulation=sim, enable_background_loop=False)
    client = TestClient(app)

    # /health reports runId and audit metrics
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["runId"] == first_run_id
    assert h.json()["auditLogEnabled"] is True

    # Trigger player chat (records LLM prompt/response + dialogue turn)
    chat = client.post("/api/v1/villagers/clara-baker/chat", json={"message": "Morning Clara!"})
    assert chat.status_code == 200

    # Trigger speed change
    ctrl = client.post("/api/v1/world/control", json={"speed": 4})
    assert ctrl.status_code == 200 and ctrl.json()["speed"] == 4

    # Advance a bit so state diffs + snapshot fire
    sim.step_deterministic(ticks=30)

    # Reset world -> MUST start paused (speed == 0) AND create a new runId
    rst = client.post("/api/v1/world/reset", json={"confirm": True})
    assert rst.status_code == 200
    rst_json = rst.json()
    assert rst_json["day"] == 1
    assert rst_json["gameMinute"] == 360
    assert rst_json["speed"] == 0
    second_run_id = rst_json["runId"]
    assert second_run_id != first_run_id

    audit.flush(timeout=4.0)

    # Verify active world dialogue was cleared, while BOTH audit runs survived!
    assert repo.list_recent_dialogue(sim.world_id) == []
    runs = store.list_runs(limit=10)
    run_map = {r["runId"]: r for r in runs}
    assert first_run_id in run_map and second_run_id in run_map
    assert run_map[first_run_id]["endedAt"] is not None
    assert run_map[first_run_id]["endReason"] == "reset"
    assert run_map[second_run_id]["previousRunId"] == first_run_id

    # Verify LLM prompt/response, dialogue, lifecycle, and state snapshots were logged for run 1
    ev1 = store.list_events(first_run_id, limit=5000)
    cats = {e["category"] for e in ev1}
    assert {"lifecycle", "llm_call", "dialogue", "state_snapshot"} <= cats
    llm_ev = next(e for e in ev1 if e["category"] == "llm_call" and e["eventType"] == "generate_player_reaction")
    assert "systemPrompt" in llm_ev["payload"]
    assert "Morning Clara!" in llm_ev["payload"]["userPrompt"]
    assert "Fresh loaves are out!" in llm_ev["payload"]["rawResponse"]
    assert llm_ev["expireAt"] is not None

    # Verify CLI inspector script works on SQLite backend
    proc = subprocess.run(  # noqa: S603
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "inspect_audit_logs.py"),
            "--backend",
            "sqlite",
            "--sqlite",
            str(db_path),
            "runs",
            "--json",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    cli_runs = json.loads(proc.stdout)
    assert len(cli_runs) == 2

    audit.close()
    store.close()


def test_audit_log_metadata_only_omits_prompt_bodies(tmp_path: Path) -> None:
    store = SqliteAuditStore(db_path=tmp_path / "meta.sqlite3")
    cfg = AuditLogConfig(enabled=True, include_prompts=False, retention_days=0)
    audit = DetailedAuditLogger(cfg, store=store)
    audit.update_clock(run_id="run-meta", world_id="w", day=1, game_minute=400, speed=1)
    audit.record_llm_call(
        {
            "operation": "test_op",
            "status": "ok",
            "latencyMs": 120,
            "systemPrompt": "secret system",
            "userPrompt": "secret user",
            "rawResponse": "secret resp",
        }
    )
    audit.flush()
    events = store.list_events("run-meta")
    assert len(events) == 1
    p = events[0]["payload"]
    assert "systemPrompt" not in p and "userPrompt" not in p and "rawResponse" not in p
    assert p["userPromptChars"] == len("secret user")
    assert events[0]["expireAt"] is None
    audit.close()
    store.close()


def test_audit_log_config_rejects_worlds_collection_and_disabled_is_noop(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="distinct from 'worlds'"):
        load_audit_log_config({"DETAILED_AUDIT_LOG_COLLECTION": "worlds"})
    assert load_reset_default_speed({}) == 0
    assert load_reset_default_speed({"RESET_DEFAULT_SPEED": "2"}) == 2
    assert load_reset_default_speed({"RESET_DEFAULT_SPEED": "99"}) == 0

    store = SqliteAuditStore(db_path=tmp_path / "noop.sqlite3")
    disabled = DetailedAuditLogger(AuditLogConfig(enabled=False), store=store)
    assert disabled.enabled is False
    disabled.record_event(category="lifecycle", event_type="test", summary="should not write")
    disabled.flush()
    assert store.list_runs() == []
    store.close()


def test_repeating_10_day_seasons_and_rollover_pruning() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    for i in range(40):
        sim.bulletin_board.append(
            BulletinPost(postId=f"p-{i}", author="test", title=f"t{i}", body=f"b{i}", day=1, gameMinute=400)
        )
        sim.active_events.append(
            WorldEvent(
                eventId=f"e-{i}", title=f"ev{i}", description="d", day=1, startMinute=400, endMinute=500, active=False
            )
        )
    sim._villager_events_by_day = {1: 1, 2: 1, 9: 1, 10: 1}
    sim._emergent_conflicts_by_day = {1: 1, 8: 1, 10: 1}
    for c in sim.conflicts:
        if c.scope == "MAJOR":
            c.status = "RESOLVED"
            c.resolved_day = 9
    old_titles = {c.title for c in sim.conflicts if c.scope == "MAJOR"}
    sim.day = 11
    sim._endorsed_steward_id = "clara-baker"
    sim._on_day_rollover_locked(10)

    assert len(sim.bulletin_board) <= 20
    assert len(sim.active_events) <= 12
    assert set(sim._villager_events_by_day.keys()) <= {9, 10, 11}
    assert set(sim._emergent_conflicts_by_day.keys()) <= {9, 10, 11}
    assert sim._endorsed_steward_id is None
    new_majors = [c for c in sim.conflicts if c.scope == "MAJOR"]
    assert len(new_majors) == 3
    assert any(c.title not in old_titles for c in new_majors) or all(c.status == "ACTIVE" for c in new_majors)

    mkt = MarketState()
    evts: list[WorldEvent] = []
    posts: list[BulletinPost] = []
    assert maybe_spawn_traveling_caravan(market=mkt, active_events=evts, bulletin_board=posts, day=14, game_minute=720) is not None
    assert maybe_spawn_traveling_caravan(market=mkt, active_events=evts, bulletin_board=posts, day=15, game_minute=720) is None
    assert maybe_spawn_traveling_caravan(market=mkt, active_events=evts, bulletin_board=posts, day=18, game_minute=720) is not None

    vs = {v.id: v for v in create_initial_villagers()}
    assert maybe_award_seasonal_craft_champion(villagers=vs, market=mkt, bulletin_board=posts, day=15, game_minute=1080) is not None
    assert maybe_award_seasonal_craft_champion(villagers=vs, market=mkt, bulletin_board=posts, day=20, game_minute=1080) is not None

    projs = create_initial_projects()
    for p in projs:
        p.status = "COMPLETED"
    s2 = maybe_spawn_followup_guild_project(projects=projs, bulletin_board=posts, day=11, game_minute=600)
    assert s2 is not None and s2.project_id.endswith("-s2")
