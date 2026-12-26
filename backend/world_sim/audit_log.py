"""Toggleable, non-blocking detailed audit logging for World-Sim (Firestore + SQLite).

Stores every simulation run in an isolated top-level collection (`audit_runs/{runId}` and
`audit_runs/{runId}/events/{eventId}` in Firestore; `audit_runs` / `audit_events` tables in
SQLite) so that full interaction traces, state snapshots, conversation turns, and Gemini
prompts/responses persist even after the simulation world is reset.

All writes run on a single bounded background worker thread using batched commits and strict
timeouts so audit I/O can never block or crash the real-time simulation loop.
"""

from __future__ import annotations

import logging
import os
import queue
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from world_sim.config_loader import AuditLogConfig, load_audit_log_config
from world_sim.models import WorldSnapshot

logger = logging.getLogger("world_sim.audit_log")

AUDIT_FIRESTORE_TIMEOUT_SEC = 5.0
AUDIT_BATCH_SIZE = 25
AUDIT_FLUSH_INTERVAL_SEC = 1.0
AUDIT_QUEUE_MAXSIZE = 2500
_WARN_INTERVAL_SEC = 30.0


def new_run_id() -> str:
    """Return a lexicographically sortable, unique simulation run identifier."""
    stamp = datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%S%fZ")
    return f"run-{stamp}-{uuid.uuid4().hex[:8]}"


def _format_clock(game_minute: int) -> str:
    clamped = max(0, int(game_minute) % 1440)
    return f"{clamped // 60:02d}:{clamped % 60:02d}"


def _truncate_text(value: str | None, max_chars: int) -> tuple[str | None, bool, int]:
    if value is None:
        return None, False, 0
    total = len(value)
    if total <= max_chars:
        return value, False, total
    return value[:max_chars], True, total


@dataclass(frozen=True)
class AuditRunRecord:
    run_id: str
    world_id: str
    revision: str
    writer_id: str
    env: str
    started_at: str
    previous_run_id: str | None = None
    initial_conflicts: list[dict[str, Any]] = field(default_factory=list)
    expire_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AuditEventRecord:
    event_id: str
    seq: int
    run_id: str
    world_id: str
    recorded_at: str
    day: int
    game_minute: int
    clock: str
    speed: int
    category: str
    event_type: str
    actor_ids: list[str]
    summary: str
    payload: dict[str, Any]
    expire_at: datetime | None = None


class AuditStore(Protocol):
    def upsert_run(self, run: AuditRunRecord) -> None: ...
    def finish_run(self, run_id: str, ended_at: str, reason: str, summary: dict[str, Any]) -> None: ...
    def write_events_batch(self, events: list[AuditEventRecord]) -> None: ...


class SqliteAuditStore:
    """Thread-safe local SQLite audit store kept strictly separate from `clear_world()`."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._db_path = str(db_path)
        self._lock = threading.RLock()
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS audit_runs (
                    run_id TEXT PRIMARY KEY,
                    world_id TEXT NOT NULL,
                    revision TEXT NOT NULL,
                    writer_id TEXT NOT NULL,
                    env TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    end_reason TEXT,
                    previous_run_id TEXT,
                    last_event_at TEXT,
                    last_day INTEGER NOT NULL DEFAULT 1,
                    last_game_minute INTEGER NOT NULL DEFAULT 360,
                    event_count INTEGER NOT NULL DEFAULT 0,
                    llm_call_count INTEGER NOT NULL DEFAULT 0,
                    dialogue_count INTEGER NOT NULL DEFAULT 0,
                    trade_count INTEGER NOT NULL DEFAULT 0,
                    initial_conflicts_json TEXT NOT NULL DEFAULT '[]',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    end_summary_json TEXT,
                    expire_at TEXT
                );
                CREATE TABLE IF NOT EXISTS audit_events (
                    event_id TEXT PRIMARY KEY,
                    seq INTEGER NOT NULL,
                    run_id TEXT NOT NULL,
                    world_id TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    day INTEGER NOT NULL,
                    game_minute INTEGER NOT NULL,
                    clock TEXT NOT NULL,
                    speed INTEGER NOT NULL,
                    category TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    actor_ids_json TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    expire_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_audit_runs_started ON audit_runs(started_at DESC);
                CREATE INDEX IF NOT EXISTS idx_audit_events_run_seq ON audit_events(run_id, seq ASC);
                CREATE INDEX IF NOT EXISTS idx_audit_events_run_cat ON audit_events(run_id, category, seq ASC);
                CREATE INDEX IF NOT EXISTS idx_audit_events_run_day ON audit_events(run_id, day, seq ASC);
                """
            )

    def upsert_run(self, run: AuditRunRecord) -> None:
        import json

        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO audit_runs(
                    run_id, world_id, revision, writer_id, env, started_at, previous_run_id,
                    last_event_at, initial_conflicts_json, metadata_json, expire_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    revision = excluded.revision,
                    writer_id = excluded.writer_id,
                    last_event_at = excluded.last_event_at,
                    metadata_json = excluded.metadata_json
                """,
                (
                    run.run_id,
                    run.world_id,
                    run.revision,
                    run.writer_id,
                    run.env,
                    run.started_at,
                    run.previous_run_id,
                    run.started_at,
                    json.dumps(run.initial_conflicts, ensure_ascii=False),
                    json.dumps(run.metadata, ensure_ascii=False),
                    run.expire_at.isoformat() if run.expire_at else None,
                ),
            )

    def finish_run(self, run_id: str, ended_at: str, reason: str, summary: dict[str, Any]) -> None:
        import json

        with self._lock, self._conn:
            self._conn.execute(
                """
                UPDATE audit_runs
                SET ended_at = ?, end_reason = ?, end_summary_json = ?, last_event_at = ?
                WHERE run_id = ?
                """,
                (ended_at, reason, json.dumps(summary, ensure_ascii=False), ended_at, run_id),
            )

    def write_events_batch(self, events: list[AuditEventRecord]) -> None:
        import json

        if not events:
            return
        with self._lock, self._conn:
            self._conn.executemany(
                """
                INSERT OR IGNORE INTO audit_events(
                    event_id, seq, run_id, world_id, recorded_at, day, game_minute, clock,
                    speed, category, event_type, actor_ids_json, summary, payload_json, expire_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        e.event_id,
                        e.seq,
                        e.run_id,
                        e.world_id,
                        e.recorded_at,
                        e.day,
                        e.game_minute,
                        e.clock,
                        e.speed,
                        e.category,
                        e.event_type,
                        json.dumps(e.actor_ids, ensure_ascii=False),
                        e.summary,
                        json.dumps(e.payload, ensure_ascii=False),
                        e.expire_at.isoformat() if e.expire_at else None,
                    )
                    for e in events
                ],
            )
            by_run: dict[str, list[AuditEventRecord]] = {}
            for e in events:
                by_run.setdefault(e.run_id, []).append(e)
            for rid, items in by_run.items():
                last = items[-1]
                llm_inc = sum(1 for x in items if x.category == "llm_call")
                dlg_inc = sum(1 for x in items if x.category == "dialogue")
                trd_inc = sum(1 for x in items if x.category == "trade")
                self._conn.execute(
                    """
                    UPDATE audit_runs
                    SET event_count = event_count + ?,
                        llm_call_count = llm_call_count + ?,
                        dialogue_count = dialogue_count + ?,
                        trade_count = trade_count + ?,
                        last_event_at = ?,
                        last_day = CASE WHEN ? > last_day THEN ? ELSE last_day END,
                        last_game_minute = CASE WHEN ? >= last_day THEN ? ELSE last_game_minute END
                    WHERE run_id = ?
                    """,
                    (
                        len(items),
                        llm_inc,
                        dlg_inc,
                        trd_inc,
                        last.recorded_at,
                        last.day,
                        last.day,
                        last.day,
                        last.game_minute,
                        rid,
                    ),
                )

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        import json

        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_runs ORDER BY started_at DESC LIMIT ?",
                (max(1, min(limit, 200)),),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            out.append(
                {
                    "runId": r["run_id"],
                    "worldId": r["world_id"],
                    "revision": r["revision"],
                    "writerId": r["writer_id"],
                    "env": r["env"],
                    "startedAt": r["started_at"],
                    "endedAt": r["ended_at"],
                    "endReason": r["end_reason"],
                    "previousRunId": r["previous_run_id"],
                    "lastEventAt": r["last_event_at"],
                    "lastDay": r["last_day"],
                    "lastGameMinute": r["last_game_minute"],
                    "eventCount": r["event_count"],
                    "llmCallCount": r["llm_call_count"],
                    "dialogueCount": r["dialogue_count"],
                    "tradeCount": r["trade_count"],
                    "initialConflicts": json.loads(r["initial_conflicts_json"] or "[]"),
                    "metadata": json.loads(r["metadata_json"] or "{}"),
                    "endSummary": json.loads(r["end_summary_json"]) if r["end_summary_json"] else None,
                    "expireAt": r["expire_at"],
                }
            )
        return out

    def list_events(self, run_id: str, limit: int = 1000) -> list[dict[str, Any]]:
        import json

        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_events WHERE run_id = ? ORDER BY seq ASC LIMIT ?",
                (run_id, max(1, min(limit, 50000))),
            ).fetchall()
        return [
            {
                "eventId": r["event_id"],
                "seq": r["seq"],
                "runId": r["run_id"],
                "worldId": r["world_id"],
                "recordedAt": r["recorded_at"],
                "day": r["day"],
                "gameMinute": r["game_minute"],
                "clock": r["clock"],
                "speed": r["speed"],
                "category": r["category"],
                "eventType": r["event_type"],
                "actorIds": json.loads(r["actor_ids_json"] or "[]"),
                "summary": r["summary"],
                "payload": json.loads(r["payload_json"] or "{}"),
                "expireAt": r["expire_at"],
            }
            for r in rows
        ]

    def get_last_seq(self, run_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM audit_events WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            return int(row["max_seq"]) if row else 0

    def reserve_resume_seq(self, run_id: str, buffer: int = 64) -> int:
        """v2.27 BUG-V226-06: Advance resume sequence seed by a small buffer to avoid handoff collisions."""
        base = self.get_last_seq(run_id)
        return base + max(0, int(buffer)) if base > 0 else 0

    def close(self) -> None:
        with self._lock:
            self._conn.close()


class FirestoreAuditStore:
    """Google Cloud Firestore (Native) audit store in an isolated top-level collection.

    Zero composite indexes are required: each run lives at `{collection}/{runId}` and its
    append-only events live at `{collection}/{runId}/events/{seq:08d}-{rand}`.
    """

    def __init__(
        self,
        project_id: str,
        database: str = "(default)",
        collection: str = "audit_runs",
    ) -> None:
        from google.cloud import firestore

        self._collection_name = collection
        self._client = firestore.Client(project=project_id, database=database)

    def _run_doc(self, run_id: str) -> Any:
        return self._client.collection(self._collection_name).document(run_id)

    def upsert_run(self, run: AuditRunRecord) -> None:
        is_resumed = bool(run.metadata.get("resumed"))
        doc: dict[str, Any] = {
            "runId": run.run_id,
            "worldId": run.world_id,
            "revision": run.revision,
            "writerId": run.writer_id,
            "env": run.env,
            "lastEventAt": run.started_at,
            "metadata": run.metadata,
        }
        if is_resumed:
            # v2.15 BUG-V214-04: Preserve original startedAt / initialConflicts / previousRunId across container restarts.
            doc["resumedAt"] = run.started_at
        else:
            doc["startedAt"] = run.started_at
            doc["previousRunId"] = run.previous_run_id
            doc["initialConflicts"] = run.initial_conflicts
        if run.expire_at is not None:
            doc["expireAt"] = run.expire_at
        self._run_doc(run.run_id).set(doc, merge=True, timeout=AUDIT_FIRESTORE_TIMEOUT_SEC)

    def finish_run(self, run_id: str, ended_at: str, reason: str, summary: dict[str, Any]) -> None:
        self._run_doc(run_id).set(
            {
                "endedAt": ended_at,
                "endReason": reason,
                "endSummary": summary,
                "lastEventAt": ended_at,
            },
            merge=True,
            timeout=AUDIT_FIRESTORE_TIMEOUT_SEC,
        )

    def get_last_seq(self, run_id: str) -> int:
        from google.cloud import firestore

        best = 0
        try:
            q = (
                self._run_doc(run_id)
                .collection("events")
                .order_by("seq", direction=firestore.Query.DESCENDING)
                .limit(1)
            )
            for doc in q.stream(timeout=AUDIT_FIRESTORE_TIMEOUT_SEC):
                data = doc.to_dict() or {}
                best = max(best, int(data.get("seq") or 0))
        except Exception:
            best = 0
        try:
            rdoc = self._run_doc(run_id).get(timeout=AUDIT_FIRESTORE_TIMEOUT_SEC)
            if rdoc.exists:
                rdata = rdoc.to_dict() or {}
                best = max(best, int(rdata.get("lastSeq") or 0), int(rdata.get("eventCount") or 0))
        except Exception as exc:
            logger.debug("Audit get_last_seq run doc read skipped for %s: %s", run_id, exc)
        return best

    def reserve_resume_seq(self, run_id: str, buffer: int = 64) -> int:
        """v2.27 BUG-V226-06: Atomically reserve a sequence offset on resume so overlapping Cloud Run containers
        during deploy handoff never emit duplicate seq numbers while the old instance flushes shutdown events."""
        from google.cloud import firestore

        buf = max(0, int(buffer))
        doc_ref = self._run_doc(run_id)

        @firestore.transactional
        def _txn(transaction: Any) -> int:
            snap = doc_ref.get(transaction=transaction, timeout=AUDIT_FIRESTORE_TIMEOUT_SEC)
            cur = 0
            if snap.exists:
                data = snap.to_dict() or {}
                cur = max(int(data.get("lastSeq") or 0), int(data.get("eventCount") or 0))
            if cur <= 0:
                return 0
            reserved = cur + buf
            transaction.set(doc_ref, {"lastSeq": reserved}, merge=True)
            return reserved

        try:
            txn = self._client.transaction()
            reserved = int(_txn(txn))
            if reserved > 0:
                return reserved
        except Exception as exc:
            logger.debug("Audit reserve_resume_seq txn skipped for %s: %s", run_id, exc)
        base = self.get_last_seq(run_id)
        return base + buf if base > 0 else 0

    def write_events_batch(self, events: list[AuditEventRecord]) -> None:
        from google.cloud import firestore

        if not events:
            return
        batch = self._client.batch()
        by_run: dict[str, list[AuditEventRecord]] = {}
        for e in events:
            by_run.setdefault(e.run_id, []).append(e)
            doc: dict[str, Any] = {
                "eventId": e.event_id,
                "seq": e.seq,
                "runId": e.run_id,
                "worldId": e.world_id,
                "recordedAt": e.recorded_at,
                "day": e.day,
                "gameMinute": e.game_minute,
                "clock": e.clock,
                "speed": e.speed,
                "category": e.category,
                "eventType": e.event_type,
                "actorIds": e.actor_ids,
                "summary": e.summary,
                "payload": e.payload,
            }
            if e.expire_at is not None:
                doc["expireAt"] = e.expire_at
            batch.set(self._run_doc(e.run_id).collection("events").document(e.event_id), doc)

        for rid, items in by_run.items():
            last = items[-1]
            batch.set(
                self._run_doc(rid),
                {
                    "runId": rid,
                    "worldId": last.world_id,
                    "lastEventAt": last.recorded_at,
                    "lastDay": last.day,
                    "lastGameMinute": last.game_minute,
                    "lastSeq": max(x.seq for x in items),
                    "eventCount": firestore.Increment(len(items)),
                    "llmCallCount": firestore.Increment(sum(1 for x in items if x.category == "llm_call")),
                    "dialogueCount": firestore.Increment(sum(1 for x in items if x.category == "dialogue")),
                    "tradeCount": firestore.Increment(sum(1 for x in items if x.category == "trade")),
                },
                merge=True,
            )
        batch.commit(timeout=AUDIT_FIRESTORE_TIMEOUT_SEC)


class StateDiffTracker:
    """Computes compact, high-signal audit deltas between consecutive `WorldSnapshot` saves."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._seen_tx_ids: set[str] = set()
        self._seen_bulletin_ids: set[str] = set()
        self._seen_event_ids: set[str] = set()
        self._seen_chronicle_days: set[int] = set()
        self._seen_alliance_ids: set[str] = set()
        self._loan_status: dict[str, str] = {}
        self._credit_status: dict[str, str] = {}
        self._project_status: dict[str, tuple[str, int]] = {}
        self._conflict_state: dict[str, tuple[Any, ...]] = {}
        self._rel_state: dict[str, tuple[int, int, str, str, int | None, int | None, int | None, int | None, bool, bool]] = {}
        self._emotion_state: dict[str, tuple[str, int]] = {}
        self._weather_cond: str | None = None
        self._steward_key: tuple[str, int] | None = None
        self._fair_day: int | None = None
        self._run_id: str | None = None
        self._initialized = False

    def prime(self, snap: WorldSnapshot) -> None:
        """Seed tracker baselines from an initial snapshot without emitting spurious diffs."""
        self.reset()
        self._run_id = snap.run_id
        self._seen_tx_ids = {t.tx_id for t in snap.market.trade_ledger}
        self._seen_bulletin_ids = {p.post_id for p in snap.bulletin_board}
        self._seen_event_ids = {e.event_id for e in snap.active_events}
        self._seen_chronicle_days = {c.day for c in snap.chronicle}
        self._seen_alliance_ids = {a.alliance_id for a in snap.alliances}
        self._loan_status = {ln.loan_id: ln.status for ln in snap.community_loans}
        self._credit_status = {cr.credit_id: cr.status for cr in snap.trade_credits}
        self._project_status = {p.project_id: (p.status, p.progress_points) for p in snap.projects}
        for c in snap.conflicts:
            self._conflict_state[c.conflict_id] = (
                c.tension,
                c.status,
                c.crisis_level,
                tuple(sorted(c.side_a_ids)),
                tuple(sorted(c.side_b_ids)),
                c.winning_side,
                c.player_side,
            )
        for r in snap.relationships:
            self._rel_state[f"{r.source_id}::{r.target_id}"] = (
                r.affinity,
                r.trust,
                r.label,
                r.hostility_tier,
                r.forward_affinity,
                r.reverse_affinity,
                r.forward_trust,
                r.reverse_trust,
                r.forward_grudge_hidden,
                r.reverse_grudge_hidden,
            )
        for v in snap.villagers:
            self._emotion_state[v.id] = (v.mood, v.emotion_valence)
        self._weather_cond = snap.weather.condition.value
        self._steward_key = (snap.steward.steward_id, snap.steward.elected_day) if snap.steward else None
        self._fair_day = snap.harvest_fair.day if snap.harvest_fair else None
        self._initialized = True

    def diff(self, snap: WorldSnapshot) -> list[tuple[str, str, list[str], str, dict[str, Any]]]:
        """Return `(category, event_type, actor_ids, summary, payload)` tuples for state changes."""
        # v2.28 BUG-V227-01: Never diff across run boundaries (prevents phantom +113 Day 1 reset spikes).
        if not self._initialized or (self._run_id is not None and snap.run_id and snap.run_id != self._run_id):
            self.prime(snap)
            return []
        events: list[tuple[str, str, list[str], str, dict[str, Any]]] = []

        # Trades
        for tx in snap.market.trade_ledger:
            if tx.tx_id not in self._seen_tx_ids:
                self._seen_tx_ids.add(tx.tx_id)
                events.append(
                    (
                        "trade",
                        tx.kind.lower(),
                        [tx.buyer_id, tx.seller_id],
                        f"{tx.buyer_id} -> {tx.seller_id}: {tx.quantity}x {tx.item_id} for {tx.total_gold}g ({tx.kind})",
                        tx.model_dump(mode="json", by_alias=True),
                    )
                )
        if len(self._seen_tx_ids) > 500:
            self._seen_tx_ids = {t.tx_id for t in snap.market.trade_ledger}

        # Conflicts
        for c in snap.conflicts:
            cur = (
                c.tension,
                c.status,
                c.crisis_level,
                tuple(sorted(c.side_a_ids)),
                tuple(sorted(c.side_b_ids)),
                c.winning_side,
                c.player_side,
            )
            prev = self._conflict_state.get(c.conflict_id)
            if prev is None:
                events.append(
                    (
                        "conflict",
                        "conflict_created",
                        [*c.side_a_ids, *c.side_b_ids],
                        f"New {c.scope} conflict: {c.title} (tension {c.tension})",
                        c.model_dump(mode="json", by_alias=True),
                    )
                )
            elif prev != cur:
                events.append(
                    (
                        "conflict",
                        "conflict_updated",
                        [*c.side_a_ids, *c.side_b_ids],
                        f"{c.title}: tension {prev[0]}->{c.tension}, status {prev[1]}->{c.status}, crisis {prev[2]}->{c.crisis_level}",
                        {
                            "conflictId": c.conflict_id,
                            "title": c.title,
                            "scope": c.scope,
                            "previous": {
                                "tension": prev[0],
                                "status": prev[1],
                                "crisisLevel": prev[2],
                                "sideAIds": list(prev[3]),
                                "sideBIds": list(prev[4]),
                                "winningSide": prev[5],
                                "playerSide": prev[6],
                            },
                            "current": c.model_dump(mode="json", by_alias=True),
                        },
                    )
                )
            self._conflict_state[c.conflict_id] = cur

        # Relationships (v2.16 BUG-V215-04: include directed forward/reverse scores so balanced opposite shifts emit diffs)
        for r in snap.relationships:
            key = f"{r.source_id}::{r.target_id}"
            cur_r = (
                r.affinity,
                r.trust,
                r.label,
                r.hostility_tier,
                r.forward_affinity,
                r.reverse_affinity,
                r.forward_trust,
                r.reverse_trust,
                r.forward_grudge_hidden,
                r.reverse_grudge_hidden,
            )
            prev_r = self._rel_state.get(key)
            if prev_r is not None and prev_r != cur_r:
                d_aff = r.affinity - prev_r[0]
                d_trust = r.trust - prev_r[1]
                events.append(
                    (
                        "relationship",
                        "relationship_changed",
                        [r.source_id, r.target_id],
                        f"{r.source_id} <-> {r.target_id}: aff {prev_r[0]}->{r.affinity} ({d_aff:+d}), "
                        f"trust {prev_r[1]}->{r.trust} ({d_trust:+d}), tier {prev_r[3]}->{r.hostility_tier}",
                        {
                            "sourceId": r.source_id,
                            "targetId": r.target_id,
                            "previous": {
                                "affinity": prev_r[0],
                                "trust": prev_r[1],
                                "label": prev_r[2],
                                "hostilityTier": prev_r[3],
                                "forwardAffinity": prev_r[4],
                                "reverseAffinity": prev_r[5],
                                "forwardTrust": prev_r[6],
                                "reverseTrust": prev_r[7],
                                "forwardGrudgeHidden": prev_r[8],
                                "reverseGrudgeHidden": prev_r[9],
                            },
                            "current": r.model_dump(mode="json", by_alias=True),
                            "deltaAffinity": d_aff,
                            "deltaTrust": d_trust,
                        },
                    )
                )
            self._rel_state[key] = cur_r

        # Significant mood/emotion shifts (mood label change or |valence delta| >= 8)
        for v in snap.villagers:
            prev_e = self._emotion_state.get(v.id)
            cur_e = (v.mood, v.emotion_valence)
            if prev_e is not None and (prev_e[0] != cur_e[0] or abs(cur_e[1] - prev_e[1]) >= 8):
                events.append(
                    (
                        "emotion",
                        "emotion_changed",
                        [v.id],
                        f"{v.name}: mood {prev_e[0]}->{v.mood}, valence {prev_e[1]}->{v.emotion_valence} ({cur_e[1] - prev_e[1]:+d})",
                        {
                            "villagerId": v.id,
                            "name": v.name,
                            "previousMood": prev_e[0],
                            "mood": v.mood,
                            "previousValence": prev_e[1],
                            "emotionValence": v.emotion_valence,
                            "emotionDrivers": list(v.emotion_drivers),
                            "gold": v.gold,
                            "needs": v.needs.model_dump(mode="json", by_alias=True),
                            "activity": v.activity.value,
                            "zone": v.current_zone.value,
                        },
                    )
                )
                self._emotion_state[v.id] = cur_e

        # Weather
        w_cond = snap.weather.condition.value
        if self._weather_cond != w_cond:
            events.append(
                (
                    "civic",
                    "weather_changed",
                    [],
                    f"Weather: {self._weather_cond} -> {w_cond} (front={snap.weather.front_name})",
                    snap.weather.model_dump(mode="json", by_alias=True),
                )
            )
            self._weather_cond = w_cond

        # Bulletin posts
        for p in snap.bulletin_board:
            if p.post_id not in self._seen_bulletin_ids:
                self._seen_bulletin_ids.add(p.post_id)
                events.append(
                    (
                        "civic",
                        "bulletin_posted",
                        [],
                        f"Bulletin: {p.title} (by {p.author})",
                        p.model_dump(mode="json", by_alias=True),
                    )
                )

        # World events
        for e in snap.active_events:
            if e.event_id not in self._seen_event_ids:
                self._seen_event_ids.add(e.event_id)
                events.append(
                    (
                        "civic",
                        "world_event_created",
                        [],
                        f"Event: {e.title} ({e.kind} at {e.zone_id.value})",
                        e.model_dump(mode="json", by_alias=True),
                    )
                )

        # Chronicle
        for ch in snap.chronicle:
            if ch.day not in self._seen_chronicle_days:
                self._seen_chronicle_days.add(ch.day)
                events.append(
                    (
                        "civic",
                        "chronicle_published",
                        [],
                        f"Chronicle Day {ch.day}: {ch.headline}",
                        ch.model_dump(mode="json", by_alias=True),
                    )
                )

        # Alliances
        for a in snap.alliances:
            if a.alliance_id not in self._seen_alliance_ids:
                self._seen_alliance_ids.add(a.alliance_id)
                events.append(
                    (
                        "civic",
                        "alliance_formed",
                        list(a.member_ids),
                        f"Alliance formed: {a.name} ({', '.join(a.member_ids)})",
                        a.model_dump(mode="json", by_alias=True),
                    )
                )

        # Loans
        for ln in snap.community_loans:
            prev_ls = self._loan_status.get(ln.loan_id)
            if prev_ls != ln.status:
                self._loan_status[ln.loan_id] = ln.status
                events.append(
                    (
                        "trade",
                        "loan_issued" if prev_ls is None else f"loan_{ln.status.lower()}",
                        [ln.lender_id, ln.borrower_id],
                        f"Loan {ln.loan_id}: {ln.lender_id} -> {ln.borrower_id} {ln.amount_gold}g ({ln.status})",
                        ln.model_dump(mode="json", by_alias=True),
                    )
                )

        # Trade Credits ("on tab", v2.29)
        for cr in snap.trade_credits:
            prev_cs = self._credit_status.get(cr.credit_id)
            if prev_cs != cr.status:
                self._credit_status[cr.credit_id] = cr.status
                events.append(
                    (
                        "trade",
                        "credit_issued" if prev_cs is None else f"credit_{cr.status.lower()}",
                        [cr.seller_id, cr.buyer_id],
                        f"Credit {cr.credit_id}: {cr.buyer_id} owes {cr.seller_id} {cr.amount_gold}g ({cr.status})",
                        cr.model_dump(mode="json", by_alias=True),
                    )
                )

        # Projects
        for pr in snap.projects:
            cur_ps = (pr.status, pr.progress_points)
            prev_ps = self._project_status.get(pr.project_id)
            if prev_ps != cur_ps:
                self._project_status[pr.project_id] = cur_ps
                if prev_ps is None or pr.status != prev_ps[0] or (cur_ps[1] - prev_ps[1]) >= 2:
                    events.append(
                        (
                            "civic",
                            "project_completed" if pr.status == "COMPLETED" else "project_progress",
                            [pr.lead_builder_id],
                            f"Project {pr.title}: {pr.progress_points}/{pr.target_points} ({pr.status})",
                            pr.model_dump(mode="json", by_alias=True),
                        )
                    )

        # Steward election
        cur_sk = (snap.steward.steward_id, snap.steward.elected_day) if snap.steward else None
        if cur_sk is not None and cur_sk != self._steward_key and snap.steward is not None:
            self._steward_key = cur_sk
            events.append(
                (
                    "civic",
                    "steward_elected",
                    [snap.steward.steward_id],
                    f"Steward elected Day {snap.steward.elected_day}: {snap.steward.steward_name} ({snap.steward.policy_title})",
                    snap.steward.model_dump(mode="json", by_alias=True),
                )
            )

        # Harvest fair
        cur_fd = snap.harvest_fair.day if snap.harvest_fair else None
        if cur_fd is not None and cur_fd != self._fair_day and snap.harvest_fair is not None:
            self._fair_day = cur_fd
            events.append(
                (
                    "civic",
                    "harvest_fair_completed",
                    [snap.harvest_fair.culinary_champion_id, snap.harvest_fair.artisan_champion_id],
                    snap.harvest_fair.summary,
                    snap.harvest_fair.model_dump(mode="json", by_alias=True),
                )
            )

        return events


def build_compact_state_payload(snap: WorldSnapshot) -> dict[str, Any]:
    """Serialize a full-fidelity yet Firestore-friendly world state snapshot for diagnostics."""
    return {
        "worldId": snap.world_id,
        "runId": snap.run_id,
        "day": snap.day,
        "gameMinute": snap.game_minute,
        "speed": snap.speed,
        "cognitiveStatus": snap.cognitive_status.value,
        "weather": snap.weather.model_dump(mode="json", by_alias=True),
        "playerAvatar": {
            "gold": snap.player_avatar.gold,
            "reputation": snap.player_avatar.reputation,
            "zone": snap.player_avatar.current_zone.value,
            "inventory": dict(snap.player_avatar.inventory),
        },
        "market": {
            "totalVolumeGold": snap.market.total_volume_gold,
            "inflationIndex": snap.market.inflation_index,
            "treasuryGold": snap.market.treasury_gold,
            "totalExternalExportsGold": snap.market.total_external_exports_gold,
            "totalExternalImportsGold": snap.market.total_external_imports_gold,
            "totalExternalSinksGold": snap.market.total_external_sinks_gold,
            "totalTaxCollectedGold": snap.market.total_tax_collected_gold,
            "totalMoneySupplyGold": snap.market.total_money_supply_gold,
            "caravanBoomItems": list(snap.market.caravan_boom_items),
            "caravanGlutItems": list(snap.market.caravan_glut_items),
            "activeModifiers": list(snap.market.active_modifiers),
            "prices": {
                k: {
                    "base": v.base_price,
                    "current": v.current_price,
                    "supply": v.village_supply,
                    "demand": v.recent_demand,
                    "unmet": v.unmet_demand,
                    "caravan": v.caravan_demand_tag,
                    "trend": v.trend,
                }
                for k, v in snap.market.prices.items()
            },
        },
        "villagers": [
            {
                "id": v.id,
                "name": v.name,
                "zone": v.current_zone.value,
                "position": {"x": v.position.x, "y": v.position.y},
                "activity": v.activity.value,
                "activityLabel": v.activity_label,
                "mood": v.mood,
                "emotionValence": v.emotion_valence,
                "emotionDrivers": list(v.emotion_drivers),
                "gold": v.gold,
                "reputation": v.reputation,
                "craftXp": v.craft_xp,
                "craftMasteryTier": v.craft_mastery_tier,
                "shopCondition": v.shop_condition,
                "clothingWear": v.clothing_wear,
                "needs": v.needs.model_dump(mode="json", by_alias=True),
                "inventory": dict(v.inventory),
                "wants": [w.model_dump(mode="json", by_alias=True) for w in v.wants],
                "beliefsCount": len(v.beliefs),
                "beliefs": [b.model_dump(mode="json", by_alias=True) for b in v.beliefs],
                "knownGossip": list(v.known_gossip),
                "coreMemoriesCount": len(v.core_memories),
            }
            for v in snap.villagers
        ],
        "conflicts": [c.model_dump(mode="json", by_alias=True) for c in snap.conflicts],
        "relationships": [
            {
                "s": r.source_id,
                "t": r.target_id,
                "aff": r.affinity,
                "trust": r.trust,
                "fa": r.forward_affinity if r.forward_affinity is not None else r.affinity,
                "ra": r.reverse_affinity if r.reverse_affinity is not None else r.affinity,
                "fh": bool(r.forward_grudge_hidden),
                "rh": bool(r.reverse_grudge_hidden),
                "label": r.label,
                "tier": r.hostility_tier,
                "n": r.interactions,
            }
            for r in snap.relationships
        ],
        "alliances": [a.model_dump(mode="json", by_alias=True) for a in snap.alliances],
        "steward": snap.steward.model_dump(mode="json", by_alias=True) if snap.steward else None,
        "communityLoans": [ln.model_dump(mode="json", by_alias=True) for ln in snap.community_loans],
        "tradeCredits": [cr.model_dump(mode="json", by_alias=True) for cr in snap.trade_credits],
        "projects": [
            {
                "id": p.project_id,
                "title": p.title,
                "progress": p.progress_points,
                "target": p.target_points,
                "status": p.status,
                "completedDay": p.completed_day,
            }
            for p in snap.projects
        ],
        "activeEvents": [
            {
                "id": e.event_id,
                "title": e.title,
                "kind": e.kind,
                "zone": e.zone_id.value,
                "active": e.active,
            }
            for e in snap.active_events
        ],
    }


class DetailedAuditLogger:
    """Async-safe, bounded-queue, batched audit logger with optional zero-overhead disabled mode."""

    def __init__(
        self,
        config: AuditLogConfig,
        store: AuditStore | None = None,
    ) -> None:
        self.config = config
        self._store = store
        self.enabled: bool = bool(config.enabled and store is not None)
        self._seq_lock = threading.Lock()
        self._seq_by_run: dict[str, int] = {}
        self._ctx_lock = threading.Lock()
        self._current_run_id: str = ""
        self._current_world_id: str = "willowbrook-v1"
        self._current_day: int = 1
        self._current_minute: int = 360
        self._current_speed: int = 0
        self._last_snapshot_total_min: int | None = None
        self._diff_tracker = StateDiffTracker()
        self.dropped_count: int = 0
        self.written_count: int = 0
        self.error_count: int = 0
        self._last_warn_ts: float = 0.0
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue(maxsize=AUDIT_QUEUE_MAXSIZE)
        self._worker: threading.Thread | None = None
        self._closed = False
        if self.enabled:
            self._worker = threading.Thread(target=self._worker_loop, name="world-sim-audit-writer", daemon=True)
            self._worker.start()

    @property
    def store(self) -> AuditStore | None:
        return self._store

    def _expire_at(self) -> datetime | None:
        if self.config.retention_days <= 0:
            return None
        return datetime.now(tz=UTC) + timedelta(days=self.config.retention_days)

    def _next_seq(self, run_id: str) -> int:
        with self._seq_lock:
            nxt = self._seq_by_run.get(run_id, 0) + 1
            self._seq_by_run[run_id] = nxt
            if len(self._seq_by_run) > 20:
                oldest = next(iter(self._seq_by_run))
                if oldest != run_id:
                    del self._seq_by_run[oldest]
            return nxt

    def _warn_throttled(self, msg: str, *args: Any) -> None:
        now = time.monotonic()
        if (now - self._last_warn_ts) >= _WARN_INTERVAL_SEC:
            self._last_warn_ts = now
            logger.warning(msg, *args)

    def _enqueue(self, kind: str, item: Any) -> None:
        if not self.enabled or self._closed:
            return
        try:
            self._queue.put_nowait((kind, item))
        except queue.Full:
            self.dropped_count += 1
            self._warn_throttled("Audit log queue full; dropped %d item(s)", self.dropped_count)

    def update_clock(self, *, run_id: str, world_id: str, day: int, game_minute: int, speed: int) -> None:
        with self._ctx_lock:
            self._current_run_id = run_id
            self._current_world_id = world_id
            self._current_day = day
            self._current_minute = game_minute
            self._current_speed = speed

    def start_run(
        self,
        snap: WorldSnapshot,
        *,
        writer_id: str,
        resumed: bool = False,
        previous_run_id: str | None = None,
    ) -> None:
        if not self.enabled:
            return
        if resumed and self._store is not None:
            reserver = getattr(self._store, "reserve_resume_seq", None)
            getter = getattr(self._store, "get_last_seq", None)
            if callable(reserver) or callable(getter):
                with self._seq_lock:
                    if snap.run_id not in self._seq_by_run:
                        try:
                            seed = reserver(snap.run_id) if callable(reserver) else getter(snap.run_id)  # type: ignore[misc]
                            self._seq_by_run[snap.run_id] = max(0, int(seed))
                        except Exception as exc:
                            self._warn_throttled("Audit resume seq reservation failed safely: %s", exc)
        self.update_clock(
            run_id=snap.run_id,
            world_id=snap.world_id,
            day=snap.day,
            game_minute=snap.game_minute,
            speed=snap.speed,
        )
        self._diff_tracker.prime(snap)
        self._last_snapshot_total_min = (snap.day - 1) * 1440 + snap.game_minute
        now_iso = datetime.now(tz=UTC).isoformat()
        rec = AuditRunRecord(
            run_id=snap.run_id,
            world_id=snap.world_id,
            revision=os.getenv("K_REVISION", "local"),
            writer_id=writer_id,
            env=os.getenv("ENV", "local"),
            started_at=now_iso,
            previous_run_id=previous_run_id,
            initial_conflicts=[
                {"conflictId": c.conflict_id, "title": c.title, "scope": c.scope, "tension": c.tension}
                for c in snap.conflicts
            ],
            expire_at=self._expire_at(),
            metadata={
                "includePrompts": self.config.include_prompts,
                "snapshotIntervalMinutes": self.config.snapshot_interval_minutes,
                "collection": self.config.collection,
                "resumed": resumed,
            },
        )
        self._enqueue("upsert_run", rec)
        self.record_event(
            category="lifecycle",
            event_type="run_resumed" if resumed else "run_started",
            summary=(
                f"Resumed run {snap.run_id} at Day {snap.day} {_format_clock(snap.game_minute)} (speed={snap.speed}x)"
                if resumed
                else f"Started run {snap.run_id} (prev={previous_run_id or 'none'}, speed={snap.speed}x)"
            ),
            payload={
                "writerId": writer_id,
                "previousRunId": previous_run_id,
                "resumed": resumed,
                "initialConflicts": rec.initial_conflicts,
            },
            run_id=snap.run_id,
            world_id=snap.world_id,
            day=snap.day,
            game_minute=snap.game_minute,
            speed=snap.speed,
        )
        self.record_state_snapshot(snap, reason="run_resumed" if resumed else "run_started")

    def finish_run(self, snap: WorldSnapshot, *, reason: str = "reset") -> None:
        if not self.enabled:
            return
        self.record_state_snapshot(snap, reason=f"before_{reason}")
        now_iso = datetime.now(tz=UTC).isoformat()
        wallets = sorted(v.gold for v in snap.villagers)
        summary = {
            "finalDay": snap.day,
            "finalGameMinute": snap.game_minute,
            "totalVolumeGold": snap.market.total_volume_gold,
            "inflationIndex": snap.market.inflation_index,
            "treasuryGold": snap.market.treasury_gold,
            "totalExternalExportsGold": snap.market.total_external_exports_gold,
            "totalExternalImportsGold": snap.market.total_external_imports_gold,
            "totalExternalSinksGold": snap.market.total_external_sinks_gold,
            "totalTaxCollectedGold": snap.market.total_tax_collected_gold,
            "totalMoneySupplyGold": snap.market.total_money_supply_gold,
            "minWallet": wallets[0] if wallets else 0,
            "maxWallet": wallets[-1] if wallets else 0,
            "activeConflicts": len([c for c in snap.conflicts if c.status in ("ACTIVE", "ESCALATING")]),
            "hostilePairs": len([r for r in snap.relationships if r.hostility_tier == "HOSTILE"]),
            "steward": snap.steward.steward_name if snap.steward else None,
        }
        self.record_event(
            category="lifecycle",
            event_type=f"run_{reason}",
            summary=f"Ended run {snap.run_id} ({reason}) at Day {snap.day} {_format_clock(snap.game_minute)}",
            payload=summary,
            run_id=snap.run_id,
            world_id=snap.world_id,
            day=snap.day,
            game_minute=snap.game_minute,
            speed=snap.speed,
        )
        self._enqueue("finish_run", (snap.run_id, now_iso, reason, summary))

    def record_event(
        self,
        *,
        category: str,
        event_type: str,
        summary: str,
        payload: dict[str, Any] | None = None,
        actor_ids: list[str] | None = None,
        run_id: str | None = None,
        world_id: str | None = None,
        day: int | None = None,
        game_minute: int | None = None,
        speed: int | None = None,
    ) -> None:
        if not self.enabled:
            return
        with self._ctx_lock:
            rid = run_id or self._current_run_id or "run-unknown"
            wid = world_id or self._current_world_id
            d = self._current_day if day is None else day
            gm = self._current_minute if game_minute is None else game_minute
            sp = self._current_speed if speed is None else speed
        seq = self._next_seq(rid)
        ev = AuditEventRecord(
            event_id=f"{seq:08d}-{uuid.uuid4().hex[:6]}",
            seq=seq,
            run_id=rid,
            world_id=wid,
            recorded_at=datetime.now(tz=UTC).isoformat(),
            day=int(d),
            game_minute=int(gm) % 1440,
            clock=_format_clock(gm),
            speed=int(sp),
            category=category,
            event_type=event_type,
            actor_ids=list(actor_ids or []),
            summary=summary[:400],
            payload=payload or {},
            expire_at=self._expire_at(),
        )
        self._enqueue("event", ev)

    def record_state_snapshot(self, snap: WorldSnapshot, *, reason: str = "periodic") -> None:
        if not self.enabled:
            return
        self.record_event(
            category="state_snapshot",
            event_type=f"snapshot_{reason}",
            summary=f"State snapshot ({reason}) Day {snap.day} {_format_clock(snap.game_minute)} | vol={snap.market.total_volume_gold}g",
            payload={"reason": reason, "state": build_compact_state_payload(snap)},
            run_id=snap.run_id,
            world_id=snap.world_id,
            day=snap.day,
            game_minute=snap.game_minute,
            speed=snap.speed,
        )

    def observe_snapshot(self, snap: WorldSnapshot) -> None:
        """Emit compact diff events and periodic full state snapshots for a `WorldSnapshot`."""
        if not self.enabled:
            return
        self.update_clock(
            run_id=snap.run_id,
            world_id=snap.world_id,
            day=snap.day,
            game_minute=snap.game_minute,
            speed=snap.speed,
        )
        for cat, etype, actors, summary, payload in self._diff_tracker.diff(snap):
            self.record_event(
                category=cat,
                event_type=etype,
                actor_ids=actors,
                summary=summary,
                payload=payload,
                run_id=snap.run_id,
                world_id=snap.world_id,
                day=snap.day,
                game_minute=snap.game_minute,
                speed=snap.speed,
            )
        interval = self.config.snapshot_interval_minutes
        if interval > 0:
            total_min = (snap.day - 1) * 1440 + snap.game_minute
            if self._last_snapshot_total_min is None or (total_min - self._last_snapshot_total_min) >= interval:
                self._last_snapshot_total_min = total_min
                self.record_state_snapshot(snap, reason="periodic")

    def record_llm_call(self, record: dict[str, Any]) -> None:
        """Record a Gemini 4 cognitive invocation (prompts/responses are post-DLP sanitized)."""
        if not self.enabled:
            return
        max_chars = self.config.max_prompt_chars
        sys_txt, sys_trunc, sys_len = _truncate_text(record.get("systemPrompt"), max_chars)
        usr_txt, usr_trunc, usr_len = _truncate_text(record.get("userPrompt"), max_chars)
        raw_txt, raw_trunc, raw_len = _truncate_text(record.get("rawResponse"), max_chars)
        payload: dict[str, Any] = {
            "operation": record.get("operation", "unknown"),
            "modelId": record.get("modelId"),
            "location": record.get("location"),
            "thinkingLevel": record.get("thinkingLevel"),
            "maxOutputTokens": record.get("maxOutputTokens"),
            "status": record.get("status", "ok"),
            "attempts": record.get("attempts", 1),
            "latencyMs": record.get("latencyMs"),
            "queueWaitMs": record.get("queueWaitMs", 0),
            "error": record.get("error"),
            "tokenUsage": record.get("tokenUsage"),
            "systemPromptChars": sys_len,
            "userPromptChars": usr_len,
            "rawResponseChars": raw_len,
            "parsedResult": record.get("parsedResult"),
        }
        if self.config.include_prompts:
            payload["systemPrompt"] = sys_txt
            payload["systemPromptTruncated"] = sys_trunc
            payload["userPrompt"] = usr_txt
            payload["userPromptTruncated"] = usr_trunc
            payload["rawResponse"] = raw_txt
            payload["rawResponseTruncated"] = raw_trunc
        op = str(record.get("operation", "llm_call"))
        st = str(record.get("status", "ok"))
        lat = record.get("latencyMs", 0)
        self.record_event(
            category="llm_call",
            event_type=op,
            actor_ids=list(record.get("actorIds") or []),
            summary=f"LLM {op} [{st}] {lat}ms ({sys_len + usr_len} in / {raw_len} out chars)",
            payload=payload,
            day=record.get("day"),
            game_minute=record.get("gameMinute"),
        )

    def flush(self, timeout: float = 4.0) -> None:
        if not self.enabled or self._closed:
            return
        done = threading.Event()
        try:
            self._queue.put(("flush", done), timeout=min(1.0, timeout))
        except queue.Full:
            return
        done.wait(timeout=timeout)

    def close(self, timeout: float = 4.0) -> None:
        if not self.enabled or self._closed:
            return
        self.flush(timeout=timeout)
        self._closed = True
        try:
            self._queue.put(("stop", None), timeout=1.0)
        except queue.Full:
            pass
        if self._worker is not None:
            self._worker.join(timeout=timeout)

    def _commit_events(self, pending: list[AuditEventRecord]) -> None:
        if not pending or self._store is None:
            return
        try:
            self._store.write_events_batch(pending)
            self.written_count += len(pending)
        except Exception as exc:
            self.error_count += 1
            self.dropped_count += len(pending)
            self._warn_throttled("Audit log batch write failed (%s): %s", type(exc).__name__, exc)
        finally:
            pending.clear()

    def _worker_loop(self) -> None:
        pending: list[AuditEventRecord] = []
        last_flush = time.monotonic()
        while True:
            timeout = max(0.05, AUDIT_FLUSH_INTERVAL_SEC - (time.monotonic() - last_flush))
            try:
                kind, item = self._queue.get(timeout=timeout)
            except queue.Empty:
                if pending:
                    self._commit_events(pending)
                    last_flush = time.monotonic()
                continue

            if kind == "event":
                pending.append(item)
                if len(pending) >= AUDIT_BATCH_SIZE:
                    self._commit_events(pending)
                    last_flush = time.monotonic()
            elif kind == "upsert_run":
                if pending:
                    self._commit_events(pending)
                if self._store is not None:
                    try:
                        self._store.upsert_run(item)
                    except Exception as exc:
                        self.error_count += 1
                        self._warn_throttled("Audit log upsert_run failed: %s", exc)
                last_flush = time.monotonic()
            elif kind == "finish_run":
                if pending:
                    self._commit_events(pending)
                if self._store is not None:
                    rid, ended_at, reason, summary = item
                    try:
                        self._store.finish_run(rid, ended_at, reason, summary)
                    except Exception as exc:
                        self.error_count += 1
                        self._warn_throttled("Audit log finish_run failed: %s", exc)
                last_flush = time.monotonic()
            elif kind == "flush":
                if pending:
                    self._commit_events(pending)
                    last_flush = time.monotonic()
                item.set()
            elif kind == "stop":
                if pending:
                    self._commit_events(pending)
                break


def build_noop_audit_logger() -> DetailedAuditLogger:
    return DetailedAuditLogger(AuditLogConfig(enabled=False), store=None)


def build_default_audit_logger() -> DetailedAuditLogger:
    """Build the configured `DetailedAuditLogger` from environment variables (safe fallback on disabled)."""
    cfg = load_audit_log_config(os.environ)
    if not cfg.enabled:
        return DetailedAuditLogger(cfg, store=None)
    backend = os.getenv("STORAGE_BACKEND", "sqlite").strip().lower()
    try:
        if backend == "firestore":
            project_id = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
            if not project_id:
                raise RuntimeError("DETAILED_AUDIT_LOG_ENABLED=true with firestore requires GOOGLE_CLOUD_PROJECT")
            store: AuditStore = FirestoreAuditStore(
                project_id=project_id,
                database=os.getenv("FIRESTORE_DATABASE", "(default)"),
                collection=cfg.collection,
            )
        else:
            db_path = os.getenv("LOCAL_SQLITE_PATH", "./data/world_sim.sqlite3")
            store = SqliteAuditStore(db_path=db_path)
        logger.info(
            "Detailed audit logging ENABLED (backend=%s, collection=%s, retention_days=%d, include_prompts=%s, snapshot_interval_min=%d)",
            backend,
            cfg.collection,
            cfg.retention_days,
            cfg.include_prompts,
            cfg.snapshot_interval_minutes,
        )
        return DetailedAuditLogger(cfg, store=store)
    except Exception as exc:
        logger.warning("Failed to initialize detailed audit log store; continuing with logging disabled: %s", exc)
        return DetailedAuditLogger(cfg.model_copy(update={"enabled": False}), store=None)
