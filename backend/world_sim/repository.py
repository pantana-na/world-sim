"""World state, transcript, and episodic memory repositories (SQLite local dev + Firestore GCP)."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol

from world_sim.models import AgentFeedbackItem, DialogueTurn, MemoryEntry, WorldSnapshot

logger = logging.getLogger("world_sim.repository")
FIRESTORE_TIMEOUT_SEC = 5.0
FIRESTORE_BATCH_LIMIT = 400
RETENTION_DAYS = 90
MAX_MEMORIES_PER_VILLAGER = 200


def _is_stale_snapshot_write(prev_snap: dict[str, object], incoming: WorldSnapshot) -> bool:
    """Reject stale writes during rolling deploys so an outgoing revision cannot clobber newer state."""
    prev_run = str(prev_snap.get("runId") or "")
    prev_seq_raw = prev_snap.get("savedSeq")
    prev_seq = int(prev_seq_raw) if isinstance(prev_seq_raw, int | float | str) and str(prev_seq_raw).isdigit() else 0
    prev_writer = prev_snap.get("writerId")
    if prev_run and incoming.run_id and prev_run != incoming.run_id:
        # Both timestamped `run-<UTC>-<hex>` IDs compare chronologically; reject an older run overwriting a newer reset.
        return prev_run.startswith("run-2") and incoming.run_id.startswith("run-2") and prev_run > incoming.run_id
    if prev_run == incoming.run_id:
        if prev_writer and incoming.writer_id and prev_writer != incoming.writer_id:
            return prev_seq >= incoming.saved_seq
        return prev_seq > incoming.saved_seq
    return False


class WorldRepository(Protocol):
    def load_snapshot(self, world_id: str) -> WorldSnapshot | None: ...
    def save_snapshot(self, snapshot: WorldSnapshot) -> None: ...
    def append_dialogue(self, world_id: str, turn: DialogueTurn) -> None: ...
    def list_recent_dialogue(self, world_id: str, limit: int = 50) -> list[DialogueTurn]: ...
    def append_memory(self, world_id: str, memory: MemoryEntry) -> None: ...
    def list_memories(self, world_id: str, villager_id: str, limit: int = 10) -> list[MemoryEntry]: ...
    def append_feedback(self, world_id: str, item: AgentFeedbackItem) -> None: ...
    def list_feedback(self, world_id: str, limit: int = 50) -> list[AgentFeedbackItem]: ...
    def clear_world(self, world_id: str) -> None: ...
    def health_check(self) -> tuple[bool, str]: ...


class SqliteWorldRepository:
    """Thread-safe local SQLite repository for zero-cloud local development and unit/PBT testing."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        max_memories_per_villager: int = MAX_MEMORIES_PER_VILLAGER,
    ) -> None:
        self._db_path = str(db_path)
        self._max_memories_per_villager = max(1, max_memories_per_villager)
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
                CREATE TABLE IF NOT EXISTS world_snapshots (
                    world_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS dialogue_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    world_id TEXT NOT NULL,
                    turn_id TEXT NOT NULL UNIQUE,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS villager_memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    world_id TEXT NOT NULL,
                    villager_id TEXT NOT NULL,
                    memory_id TEXT NOT NULL UNIQUE,
                    importance INTEGER NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS agent_feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    world_id TEXT NOT NULL,
                    feedback_id TEXT NOT NULL UNIQUE,
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_dialogue_world ON dialogue_turns(world_id, id DESC);
                CREATE INDEX IF NOT EXISTS idx_memories_villager ON villager_memories(world_id, villager_id, id DESC);
                CREATE INDEX IF NOT EXISTS idx_feedback_world ON agent_feedback(world_id, id DESC);
                """
            )

    def load_snapshot(self, world_id: str) -> WorldSnapshot | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM world_snapshots WHERE world_id = ?",
                (world_id,),
            ).fetchone()
            if not row:
                return None
            return WorldSnapshot.model_validate_json(row["payload_json"])

    def save_snapshot(self, snapshot: WorldSnapshot) -> None:
        payload = snapshot.model_dump_json(by_alias=True)
        with self._lock, self._conn:
            if snapshot.saved_seq > 0:
                existing = self._conn.execute(
                    "SELECT payload_json FROM world_snapshots WHERE world_id = ?",
                    (snapshot.world_id,),
                ).fetchone()
                if existing and _is_stale_snapshot_write(
                    json.loads(existing["payload_json"]),
                    snapshot,
                ):
                    logger.warning(
                        "Skipping stale SQLite snapshot write (runId=%s seq=%d writer=%s)",
                        snapshot.run_id,
                        snapshot.saved_seq,
                        snapshot.writer_id,
                    )
                    return
            self._conn.execute(
                """
                INSERT INTO world_snapshots(world_id, payload_json, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(world_id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (snapshot.world_id, payload),
            )

    def append_dialogue(self, world_id: str, turn: DialogueTurn) -> None:
        payload = turn.model_dump_json(by_alias=True)
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO dialogue_turns(world_id, turn_id, payload_json)
                VALUES (?, ?, ?)
                """,
                (world_id, turn.turn_id, payload),
            )

    def list_recent_dialogue(self, world_id: str, limit: int = 50) -> list[DialogueTurn]:
        safe_limit = max(1, min(limit, 200))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT payload_json FROM dialogue_turns
                WHERE world_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (world_id, safe_limit),
            ).fetchall()
        turns = [DialogueTurn.model_validate_json(r["payload_json"]) for r in rows]
        turns.reverse()
        return turns

    def append_memory(self, world_id: str, memory: MemoryEntry) -> None:
        payload = memory.model_dump_json(by_alias=True)
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO villager_memories(world_id, villager_id, memory_id, importance, payload_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (world_id, memory.villager_id, memory.memory_id, memory.importance, payload),
            )
            self._conn.execute(
                """
                DELETE FROM villager_memories
                WHERE world_id = ? AND villager_id = ?
                  AND id NOT IN (
                      SELECT id FROM villager_memories
                      WHERE world_id = ? AND villager_id = ?
                      ORDER BY id DESC
                      LIMIT ?
                  )
                """,
                (
                    world_id,
                    memory.villager_id,
                    world_id,
                    memory.villager_id,
                    self._max_memories_per_villager,
                ),
            )

    def list_memories(self, world_id: str, villager_id: str, limit: int = 10) -> list[MemoryEntry]:
        safe_limit = max(1, min(limit, 50))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT payload_json FROM villager_memories
                WHERE world_id = ? AND villager_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (world_id, villager_id, safe_limit),
            ).fetchall()
        return [MemoryEntry.model_validate_json(r["payload_json"]) for r in rows]

    def append_feedback(self, world_id: str, item: AgentFeedbackItem) -> None:
        payload = item.model_dump_json(by_alias=True)
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO agent_feedback(world_id, feedback_id, payload_json)
                VALUES (?, ?, ?)
                """,
                (world_id, item.feedback_id, payload),
            )

    def list_feedback(self, world_id: str, limit: int = 50) -> list[AgentFeedbackItem]:
        safe_limit = max(1, min(limit, 200))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT payload_json FROM agent_feedback
                WHERE world_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (world_id, safe_limit),
            ).fetchall()
        return [AgentFeedbackItem.model_validate_json(r["payload_json"]) for r in rows]

    def clear_world(self, world_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM world_snapshots WHERE world_id = ?", (world_id,))
            self._conn.execute("DELETE FROM dialogue_turns WHERE world_id = ?", (world_id,))
            self._conn.execute("DELETE FROM villager_memories WHERE world_id = ?", (world_id,))

    def health_check(self) -> tuple[bool, str]:
        try:
            with self._lock:
                self._conn.execute("SELECT 1").fetchone()
            return True, "sqlite:ready"
        except Exception:
            logger.exception("SQLite health check failed")
            return False, "sqlite:unavailable"


class FirestoreWorldRepository:
    """Google Cloud Firestore (Native) repository using single-field indexed subcollections."""

    def __init__(
        self,
        project_id: str,
        database: str = "(default)",
        retention_days: int = RETENTION_DAYS,
        max_memories_per_villager: int = MAX_MEMORIES_PER_VILLAGER,
    ) -> None:
        from google.cloud import firestore  # Lazy import so local dev works without GCP SDK

        self._project_id = project_id
        self._database = database
        self._retention_days = max(1, retention_days)
        self._max_memories_per_villager = max(1, max_memories_per_villager)
        self._write_counts: dict[tuple[str, str], int] = {}
        self._client = firestore.Client(project=project_id, database=database)

    def _compute_expire_at(self) -> datetime:
        return datetime.now(tz=UTC) + timedelta(days=self._retention_days)

    def _world_doc(self, world_id: str):
        return self._client.collection("worlds").document(world_id)

    def _villager_memories_col(self, world_id: str, villager_id: str):
        # Per-villager subcollection avoids composite index requirement on (villagerId, createdAt DESC)
        return self._world_doc(world_id).collection("villagers").document(villager_id).collection("memories")

    def load_snapshot(self, world_id: str) -> WorldSnapshot | None:
        doc = self._world_doc(world_id).get(timeout=FIRESTORE_TIMEOUT_SEC)
        if not doc.exists:
            return None
        data = doc.to_dict() or {}
        if "snapshot" not in data:
            return None
        return WorldSnapshot.model_validate(data["snapshot"])

    def save_snapshot(self, snapshot: WorldSnapshot) -> None:
        doc_ref = self._world_doc(snapshot.world_id)
        payload = snapshot.model_dump(mode="json", by_alias=True)
        if snapshot.saved_seq <= 0:
            doc_ref.set({"snapshot": payload}, merge=True, timeout=FIRESTORE_TIMEOUT_SEC)
            return
        from google.cloud import firestore

        @firestore.transactional
        def _txn_save(transaction: object) -> bool:
            existing = doc_ref.get(transaction=transaction, timeout=FIRESTORE_TIMEOUT_SEC)
            if existing.exists:
                data = existing.to_dict() or {}
                prev_snap = data.get("snapshot") if isinstance(data, dict) else None
                if isinstance(prev_snap, dict) and _is_stale_snapshot_write(prev_snap, snapshot):
                    return False
            transaction.set(doc_ref, {"snapshot": payload}, merge=True)  # type: ignore[attr-defined]
            return True

        wrote = _txn_save(self._client.transaction())
        if not wrote:
            logger.warning(
                "Skipping stale Firestore snapshot write (runId=%s seq=%d writer=%s)",
                snapshot.run_id,
                snapshot.saved_seq,
                snapshot.writer_id,
            )

    def append_dialogue(self, world_id: str, turn: DialogueTurn) -> None:
        doc_payload = turn.model_dump(mode="json", by_alias=True)
        doc_payload["expireAt"] = self._compute_expire_at()
        self._world_doc(world_id).collection("dialogue").document(turn.turn_id).set(
            doc_payload,
            timeout=FIRESTORE_TIMEOUT_SEC,
        )

    def list_recent_dialogue(self, world_id: str, limit: int = 50) -> list[DialogueTurn]:
        from google.cloud import firestore

        safe_limit = max(1, min(limit, 200))
        query = (
            self._world_doc(world_id)
            .collection("dialogue")
            .order_by("createdAt", direction=firestore.Query.DESCENDING)
            .limit(safe_limit)
        )
        turns = [DialogueTurn.model_validate(d.to_dict()) for d in query.stream(timeout=FIRESTORE_TIMEOUT_SEC)]
        turns.reverse()
        return turns

    def prune_villager_memories(self, world_id: str, villager_id: str) -> int:
        """Delete oldest raw memory documents beyond `max_memories_per_villager` via WriteBatch."""
        from google.cloud import firestore

        col = self._villager_memories_col(world_id, villager_id)
        query = (
            col.order_by("createdAt", direction=firestore.Query.DESCENDING)
            .offset(self._max_memories_per_villager)
            .select([])
        )
        excess_refs = [snap.reference for snap in query.stream(timeout=FIRESTORE_TIMEOUT_SEC)]
        if excess_refs:
            self._delete_refs_batched(excess_refs)
        return len(excess_refs)

    def append_memory(self, world_id: str, memory: MemoryEntry) -> None:
        doc_payload = memory.model_dump(mode="json", by_alias=True)
        doc_payload["expireAt"] = self._compute_expire_at()
        self._villager_memories_col(world_id, memory.villager_id).document(memory.memory_id).set(
            doc_payload,
            timeout=FIRESTORE_TIMEOUT_SEC,
        )
        key = (world_id, memory.villager_id)
        self._write_counts[key] = self._write_counts.get(key, 0) + 1
        prune_every = max(1, min(10, self._max_memories_per_villager))
        if self._write_counts[key] % prune_every == 0:
            try:
                self.prune_villager_memories(world_id, memory.villager_id)
            except Exception:
                logger.warning("Periodic Firestore memory prune failed for %s; continuing safely", memory.villager_id)

    def list_memories(self, world_id: str, villager_id: str, limit: int = 10) -> list[MemoryEntry]:
        from google.cloud import firestore

        safe_limit = max(1, min(limit, 50))
        query = (
            self._villager_memories_col(world_id, villager_id)
            .order_by("createdAt", direction=firestore.Query.DESCENDING)
            .limit(safe_limit)
        )
        return [MemoryEntry.model_validate(d.to_dict()) for d in query.stream(timeout=FIRESTORE_TIMEOUT_SEC)]

    def append_feedback(self, world_id: str, item: AgentFeedbackItem) -> None:
        doc_payload = item.model_dump(mode="json", by_alias=True)
        doc_payload["expireAt"] = self._compute_expire_at()
        self._world_doc(world_id).collection("feedback").document(item.feedback_id).set(
            doc_payload,
            timeout=FIRESTORE_TIMEOUT_SEC,
        )

    def list_feedback(self, world_id: str, limit: int = 50) -> list[AgentFeedbackItem]:
        from google.cloud import firestore

        safe_limit = max(1, min(limit, 200))
        query = (
            self._world_doc(world_id)
            .collection("feedback")
            .order_by("createdAt", direction=firestore.Query.DESCENDING)
            .limit(safe_limit)
        )
        return [AgentFeedbackItem.model_validate(d.to_dict()) for d in query.stream(timeout=FIRESTORE_TIMEOUT_SEC)]

    def _delete_refs_batched(self, refs: list[object]) -> None:
        """Delete Firestore DocumentReferences in parallel 400-doc WriteBatches (v2.31: fast post-160d reset)."""
        if not refs:
            return
        batch_timeout = max(FIRESTORE_TIMEOUT_SEC, 25.0)
        chunks = [refs[i : i + FIRESTORE_BATCH_LIMIT] for i in range(0, len(refs), FIRESTORE_BATCH_LIMIT)]

        def _commit_chunk(chunk: list[object]) -> None:
            batch = self._client.batch()
            for ref in chunk:
                batch.delete(ref)
            batch.commit(timeout=batch_timeout)

        if len(chunks) == 1:
            _commit_chunk(chunks[0])
            return
        with ThreadPoolExecutor(max_workers=min(6, len(chunks))) as pool:
            for fut in [pool.submit(_commit_chunk, ch) for ch in chunks]:
                fut.result()

    def clear_world(self, world_id: str) -> None:
        wdoc = self._world_doc(world_id)
        stream_timeout = max(FIRESTORE_TIMEOUT_SEC, 30.0)
        refs_to_delete: list[object] = []

        # Stream ID-only projections (`select([])`) concurrently across dialogue + per-villager memories
        def _collect_dialogue() -> list[object]:
            return [snap.reference for snap in wdoc.collection("dialogue").select([]).stream(timeout=stream_timeout)]

        def _collect_villager(vdoc: object) -> list[object]:
            out = [msnap.reference for msnap in vdoc.collection("memories").select([]).stream(timeout=stream_timeout)]  # type: ignore[attr-defined]
            out.append(vdoc)
            return out

        vdocs = list(wdoc.collection("villagers").list_documents())
        with ThreadPoolExecutor(max_workers=min(8, max(2, len(vdocs) + 1))) as pool:
            futs = [pool.submit(_collect_dialogue), *(pool.submit(_collect_villager, vd) for vd in vdocs)]
            for fut in futs:
                refs_to_delete.extend(fut.result())
        refs_to_delete.append(wdoc)

        self._delete_refs_batched(refs_to_delete)

    def health_check(self) -> tuple[bool, str]:
        try:
            self._client.collection("worlds").limit(1).get(timeout=FIRESTORE_TIMEOUT_SEC)
            return True, "firestore:ready"
        except Exception:
            logger.exception("Firestore health check failed")
            return False, "firestore:unavailable"
