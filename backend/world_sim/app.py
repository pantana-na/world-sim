"""FastAPI REST & WebSocket Gateway (`cloud_run`) for World-Sim."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from agents.village_agent.agent import CognitiveDegradedError, VillageCognitiveClient
from agents.village_agent.guardrails import GuardrailBlockedError
from world_sim.engine import VillageSimulation
from world_sim.models import (
    ControlRequest,
    PlayerChatRequest,
    PlayerChatResponse,
    ResetRequest,
)
from world_sim.repository import FirestoreWorldRepository, SqliteWorldRepository, WorldRepository
from world_sim.security import (
    IdempotencyStore,
    SlidingWindowRateLimiter,
    authenticate_headers,
    is_local_dev_allowed,
    resolve_authenticated_caller,
)

logger = logging.getLogger("world_sim.app")
MAX_WS_MESSAGE_BYTES = 4096


class WebSocketHub:
    """Tracks live browser WebSocket clients and broadcasts compact world snapshots."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    @property
    def client_count(self) -> int:
        return len(self._clients)

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def broadcast_json(self, payload: dict[str, Any]) -> None:
        if not self._clients:
            return
        stale: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(ws)


def _build_default_repository() -> WorldRepository:
    backend = os.getenv("STORAGE_BACKEND", "sqlite").strip().lower()
    if backend == "firestore":
        project_id = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
        if not project_id:
            raise RuntimeError("STORAGE_BACKEND=firestore requires GOOGLE_CLOUD_PROJECT")
        return FirestoreWorldRepository(
            project_id=project_id,
            database=os.getenv("FIRESTORE_DATABASE", "(default)"),
        )
    db_path = os.getenv("LOCAL_SQLITE_PATH", "./data/world_sim.sqlite3")
    return SqliteWorldRepository(db_path=db_path)


def create_app(
    simulation: VillageSimulation | None = None,
    enable_background_loop: bool = True,
    tick_interval_sec: float = 0.5,
) -> FastAPI:
    sim = simulation or VillageSimulation(
        repository=_build_default_repository(),
        cognitive_client=VillageCognitiveClient(),
    )
    ws_hub = WebSocketHub()
    rate_limiter = SlidingWindowRateLimiter(max_requests=10, window_sec=60.0)
    idempotency = IdempotencyStore(ttl_sec=300.0)

    async def _broadcast_async_snapshot(snap: Any) -> None:
        if ws_hub.client_count > 0:
            await ws_hub.broadcast_json(
                {
                    "type": "world_tick",
                    "snapshot": snap.model_dump(mode="json", by_alias=True),
                }
            )

    sim.on_snapshot_updated = _broadcast_async_snapshot

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        tick_task: asyncio.Task[None] | None = None
        if enable_background_loop:
            async def _loop() -> None:
                while True:
                    await asyncio.sleep(tick_interval_sec)
                    try:
                        # Skip idle tick work when paused and no clients are listening
                        if sim.speed == 0 and ws_hub.client_count == 0:
                            continue
                        pairs, snap = await sim.step_async(ticks=1)
                        for a_id, b_id in pairs:
                            sim.schedule_npc_conversation(a_id, b_id)
                        if ws_hub.client_count > 0:
                            await ws_hub.broadcast_json(
                                {
                                    "type": "world_tick",
                                    "snapshot": snap.model_dump(mode="json", by_alias=True),
                                }
                            )
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        logger.exception("Simulation tick error; continuing loop safely")

            tick_task = asyncio.create_task(_loop())
        try:
            yield
        finally:
            if tick_task is not None:
                tick_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await tick_task
            await sim.flush_on_shutdown()

    app = FastAPI(
        title="World-Sim: 2D AI Village Life Simulation",
        version="0.1.0",
        lifespan=lifespan,
    )

    if is_local_dev_allowed():
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
            allow_credentials=True,
            allow_methods=["GET", "POST"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def _security_headers_middleware(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; connect-src 'self' ws: wss:; frame-ancestors 'none';",
        )
        return response

    @app.exception_handler(Exception)
    async def _safe_exception_handler(_request: Any, exc: Exception) -> JSONResponse:
        # Never leak stack traces in API responses (SPEC §9 Step 3)
        logger.exception("Unhandled error in world-sim gateway: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"error": "INTERNAL_SERVER_ERROR", "detail": "An internal error occurred"},
        )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "svc-world-sim-gateway"}

    @app.get("/healthz")
    async def healthz() -> JSONResponse:
        repo_ok, repo_status = await asyncio.to_thread(sim.repo.health_check)
        cog_status = sim.cognitive.cognitive_status.value
        code = status.HTTP_200_OK if repo_ok else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(
            status_code=code,
            content={
                "status": "ok" if repo_ok else "UPSTREAM_UNAVAILABLE_DEGRADED",
                "repository": repo_status,
                "cognitiveStatus": cog_status,
                "as_of_timestamp": datetime.now(tz=UTC).isoformat(),
            },
        )

    @app.get("/api/v1/world/map")
    async def get_world_map(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        return sim.vmap.model_dump(mode="json", by_alias=True)

    @app.get("/api/v1/world/state")
    async def get_world_state(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        return sim.get_snapshot().model_dump(mode="json", by_alias=True)

    @app.get("/api/v1/villagers/{villager_id}/memories")
    async def get_villager_memories(
        villager_id: str,
        limit: int = 10,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        if villager_id not in sim.villagers:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Villager not found")
        memories = await sim.list_memories_cached(villager_id, limit=limit)
        return {
            "villagerId": villager_id,
            "memories": [m.model_dump(mode="json", by_alias=True) for m in memories],
        }

    @app.post("/api/v1/world/control")
    async def control_world(
        body: ControlRequest,
        caller: str = Depends(resolve_authenticated_caller),
        x_idempotency_key: str | None = Header(default=None),
    ) -> JSONResponse:
        composite = f"{caller}:control:{x_idempotency_key}" if x_idempotency_key else None
        if composite:
            async with idempotency.lock_for(composite):
                cached = idempotency.get(composite)
                if cached:
                    return JSONResponse(status_code=cached.status_code, content=cached.payload)
                snap = (await sim.set_speed_async(body.speed)).model_dump(mode="json", by_alias=True)
                await ws_hub.broadcast_json({"type": "world_tick", "snapshot": snap})
                idempotency.put(composite, status.HTTP_200_OK, snap)
                return JSONResponse(status_code=status.HTTP_200_OK, content=snap)

        snap = (await sim.set_speed_async(body.speed)).model_dump(mode="json", by_alias=True)
        await ws_hub.broadcast_json({"type": "world_tick", "snapshot": snap})
        return JSONResponse(status_code=status.HTTP_200_OK, content=snap)

    @app.post("/api/v1/world/reset")
    async def reset_world(
        body: ResetRequest,
        caller: str = Depends(resolve_authenticated_caller),
        x_idempotency_key: str | None = Header(default=None),
    ) -> JSONResponse:
        if not body.confirm:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Explicit human confirmation (confirm=true) required to reset village",
            )
        async def _execute_reset() -> JSONResponse:
            try:
                snap = (await sim.reset_world_async()).model_dump(mode="json", by_alias=True)
            except TimeoutError:
                logger.warning("World reset timed out against repository")
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={
                        "status": "UPSTREAM_UNAVAILABLE_DEGRADED",
                        "as_of_timestamp": datetime.now(tz=UTC).isoformat(),
                        "detail": "World reset timed out while clearing storage; please retry in a moment.",
                    },
                )
            await ws_hub.broadcast_json({"type": "world_snapshot", "snapshot": snap})
            return JSONResponse(status_code=status.HTTP_200_OK, content=snap)

        composite = f"{caller}:reset:{x_idempotency_key}" if x_idempotency_key else None
        if composite:
            async with idempotency.lock_for(composite):
                cached = idempotency.get(composite)
                if cached:
                    return JSONResponse(status_code=cached.status_code, content=cached.payload)
                resp = await _execute_reset()
                if resp.status_code == status.HTTP_200_OK:
                    import json

                    idempotency.put(composite, resp.status_code, json.loads(bytes(resp.body).decode("utf-8")))
                return resp

        return await _execute_reset()

    @app.post("/api/v1/villagers/{villager_id}/chat", response_model=PlayerChatResponse)
    async def chat_with_villager(
        villager_id: str,
        body: PlayerChatRequest,
        caller: str = Depends(resolve_authenticated_caller),
        x_idempotency_key: str | None = Header(default=None),
    ) -> JSONResponse:
        if villager_id not in sim.villagers:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Villager not found")

        async def _execute_chat() -> JSONResponse:
            if not rate_limiter.check_and_record(caller):
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Player chat rate limit exceeded (max 10 messages per minute)",
                )
            try:
                resp = await sim.handle_player_chat(
                    villager_id=villager_id,
                    message=body.message,
                    caller_email=caller,
                )
            except GuardrailBlockedError as exc:
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"error": "CONTENT_POLICY_BLOCKED", "detail": exc.reason},
                )
            except CognitiveDegradedError:
                await ws_hub.broadcast_json(
                    {
                        "type": "world_tick",
                        "snapshot": sim.get_snapshot().model_dump(mode="json", by_alias=True),
                    }
                )
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={
                        "status": "UPSTREAM_UNAVAILABLE_DEGRADED",
                        "as_of_timestamp": datetime.now(tz=UTC).isoformat(),
                        "detail": sim.cognitive.last_error
                        or "Cognitive engine temporarily unavailable; villager daily routines remain active.",
                    },
                )

            payload = resp.model_dump(mode="json", by_alias=True)
            await ws_hub.broadcast_json(
                {
                    "type": "dialogue_turn",
                    "turns": [payload["turn"], payload["reply"]],
                    "snapshot": sim.get_snapshot().model_dump(mode="json", by_alias=True),
                }
            )
            return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

        composite = f"{caller}:chat:{villager_id}:{x_idempotency_key}" if x_idempotency_key else None
        if composite:
            async with idempotency.lock_for(composite):
                cached = idempotency.get(composite)
                if cached:
                    return JSONResponse(status_code=cached.status_code, content=cached.payload)
                response = await _execute_chat()
                if response.status_code == status.HTTP_200_OK:
                    import json

                    idempotency.put(composite, response.status_code, json.loads(bytes(response.body).decode("utf-8")))
                return response

        return await _execute_chat()

    @app.websocket("/ws/world")
    async def ws_world(ws: WebSocket) -> None:
        client_host = ws.client.host if ws.client else None
        try:
            authenticate_headers(ws.headers, client_host=client_host)
        except HTTPException:
            await ws.close(code=1008)
            return

        await ws_hub.connect(ws)
        try:
            await ws.send_json(
                {
                    "type": "world_snapshot",
                    "snapshot": sim.get_snapshot().model_dump(mode="json", by_alias=True),
                }
            )
            while True:
                msg = await ws.receive_text()
                if len(msg.encode("utf-8")) > MAX_WS_MESSAGE_BYTES:
                    await ws.close(code=1009)
                    return
                if msg.strip().lower() == "ping":
                    await ws.send_json({"type": "pong"})
        except WebSocketDisconnect:
            pass
        finally:
            ws_hub.disconnect(ws)

    # Mount built Phaser 3 + React SPA bundle when present (Cloud Run single-origin Pattern 1B)
    dist_dir = Path(os.getenv("FRONTEND_DIST_DIR", "frontend/dist"))
    if dist_dir.exists() and dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="spa")

    return app


app = create_app(enable_background_loop=os.getenv("DISABLE_BG_LOOP", "").lower() != "true")
