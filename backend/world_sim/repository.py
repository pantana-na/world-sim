"""World state, transcript, and episodic memory repositories (SQLite local dev + Firestore GCP)."""

from __future__ import annotations

import logging
import sqlite3
import threading
from pathlib import Path
from typing import Protocol

from world_sim.models import DialogueTurn, MemoryEntry, WorldSnapshot

logger = logging.getLogger("world_sim.repository")
FIRESTORE_TIMEOUT_SEC = 5.0
FIRESTORE_BATCH_LIMIT = 400


class WorldRepository(Protocol):
    def load_snapshot(self, world_id: str) -> WorldSnapshot | None: ...
    def save_snapshot(self, snapshot: WorldSnapshot) -> None: ...
    def append_dialogue(self, world_id: str, turn: DialogueTurn) -> None: ...
    def list_recent_dialogue(self, world_id: str, limit: int = 50) -> list[DialogueTurn]: ...
    def append_memory(self, world_id: str, memory: MemoryEntry) -> None: ...
    def list_memories(self, world_id: str, villager_id: str, limit: int = 10) -> list[MemoryEntry]: ...
    def clear_world(self, world_id: str) -> None: ...
    def health_check(self) -> tuple[bool, str]: ...


class SqliteWorldRepository:
    """Thread-safe local SQLite repository for zero-cloud local development and unit/PBT testing."""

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
                CREATE INDEX IF NOT EXISTS idx_dialogue_world ON dialogue_turns(world_id, id DESC);
                CREATE INDEX IF NOT EXISTS idx_memories_villager ON villager_memories(world_id, villager_id, id DESC);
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

    def __init__(self, project_id: str, database: str = "(default)") -> None:
        from google.cloud import firestore  # Lazy import so local dev works without GCP SDK

        self._project_id = project_id
        self._database = database
        self._client = firestore.Client(project=project_id, database=database)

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
        self._world_doc(snapshot.world_id).set(
            {"snapshot": snapshot.model_dump(mode="json", by_alias=True)},
            merge=True,
            timeout=FIRESTORE_TIMEOUT_SEC,
        )

    def append_dialogue(self, world_id: str, turn: DialogueTurn) -> None:
        self._world_doc(world_id).collection("dialogue").document(turn.turn_id).set(
            turn.model_dump(mode="json", by_alias=True),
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

    def append_memory(self, world_id: str, memory: MemoryEntry) -> None:
        self._villager_memories_col(world_id, memory.villager_id).document(memory.memory_id).set(
            memory.model_dump(mode="json", by_alias=True),
            timeout=FIRESTORE_TIMEOUT_SEC,
        )

    def list_memories(self, world_id: str, villager_id: str, limit: int = 10) -> list[MemoryEntry]:
        from google.cloud import firestore

        safe_limit = max(1, min(limit, 50))
        query = (
            self._villager_memories_col(world_id, villager_id)
            .order_by("createdAt", direction=firestore.Query.DESCENDING)
            .limit(safe_limit)
        )
        return [MemoryEntry.model_validate(d.to_dict()) for d in query.stream(timeout=FIRESTORE_TIMEOUT_SEC)]

    def _delete_refs_batched(self, refs: list[object]) -> None:
        """Delete Firestore DocumentReferences in 400-doc WriteBatches (fixes BUG-RESET-500)."""
        if not refs:
            return
        for i in range(0, len(refs), FIRESTORE_BATCH_LIMIT):
            chunk = refs[i : i + FIRESTORE_BATCH_LIMIT]
            batch = self._client.batch()
            for ref in chunk:
                batch.delete(ref)
            batch.commit(timeout=FIRESTORE_TIMEOUT_SEC)

    def clear_world(self, world_id: str) -> None:
        wdoc = self._world_doc(world_id)
        refs_to_delete: list[object] = []

        # Stream ID-only projections (`select([])`) and delete in chunked WriteBatches
        for snap in wdoc.collection("dialogue").select([]).stream(timeout=FIRESTORE_TIMEOUT_SEC):
            refs_to_delete.append(snap.reference)
        for vdoc in wdoc.collection("villagers").list_documents():
            for msnap in vdoc.collection("memories").select([]).stream(timeout=FIRESTORE_TIMEOUT_SEC):
                refs_to_delete.append(msnap.reference)
            refs_to_delete.append(vdoc)
        refs_to_delete.append(wdoc)

        self._delete_refs_batched(refs_to_delete)

    def health_check(self) -> tuple[bool, str]:
        try:
            self._client.collection("worlds").limit(1).get(timeout=FIRESTORE_TIMEOUT_SEC)
            return True, "firestore:ready"
        except Exception:
            logger.exception("Firestore health check failed")
            return False, "firestore:unavailable"
