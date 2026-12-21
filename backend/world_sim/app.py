"""FastAPI REST, SSE & WebSocket Gateway (`cloud_run`) for World-Sim (v2.0 Full UI-as-API)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from agents.village_agent.agent import CognitiveDegradedError, VillageCognitiveClient
from agents.village_agent.guardrails import GuardrailBlockedError
from world_sim.engine import VillageSimulation
from world_sim.living_world import ITEM_CATALOG
from world_sim.models import (
    AgentActionRequest,
    AgentActionResult,
    AgentFeedbackItem,
    AgentFeedbackRequest,
    AgentObservation,
    BulletinPost,
    BulletinPostRequest,
    ControlRequest,
    GiftRequest,
    GiftResponse,
    PlayerAvatarState,
    PlayerChatRequest,
    PlayerChatResponse,
    PlayerMoveRequest,
    ResetRequest,
    WeatherState,
    WeatherUpdateRequest,
    WorldEvent,
    WorldEventRequest,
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


class SseHub:
    """Broadcasts live JSON events to external AI agents subscribed via GET /api/v1/agent/stream."""

    def __init__(self) -> None:
        self._queues: set[asyncio.Queue[dict[str, Any]]] = set()

    @property
    def subscriber_count(self) -> int:
        return len(self._queues)

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)
        self._queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._queues.discard(q)

    def publish(self, payload: dict[str, Any]) -> None:
        for q in list(self._queues):
            if q.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    q.get_nowait()
            with contextlib.suppress(asyncio.QueueFull):
                q.put_nowait(payload)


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
    sse_hub = SseHub()
    rate_limiter = SlidingWindowRateLimiter(max_requests=10, window_sec=60.0)
    idempotency = IdempotencyStore(ttl_sec=300.0)

    async def _broadcast_event(payload: dict[str, Any]) -> None:
        sse_hub.publish(payload)
        await ws_hub.broadcast_json(payload)

    async def _broadcast_async_snapshot(snap: Any) -> None:
        payload = {
            "type": "world_tick",
            "snapshot": snap.model_dump(mode="json", by_alias=True),
        }
        sse_hub.publish(payload)
        if ws_hub.client_count > 0:
            await ws_hub.broadcast_json(payload)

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
                        if sim.speed == 0 and ws_hub.client_count == 0 and sse_hub.subscriber_count == 0:
                            continue
                        pairs, snap = await sim.step_async(ticks=1)
                        for a_id, b_id in pairs:
                            sim.schedule_npc_conversation(a_id, b_id)
                        if ws_hub.client_count > 0 or sse_hub.subscriber_count > 0:
                            await _broadcast_event(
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
        title="World-Sim: Willowbrook 2D AI Village & Agent-Playable API",
        version="2.0.0",
        description=(
            "Full UI-as-API gateway for Willowbrook 2D AI Village Simulation. "
            "Every browser UI observation, control, avatar movement, gift, quest, bulletin notice, "
            "director world event, weather shift, and AI QA feedback submission is exposed for both "
            "human players and external AI agents."
        ),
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
        logger.exception("Unhandled error in world-sim gateway: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"error": "INTERNAL_SERVER_ERROR", "detail": "An internal error occurred"},
        )

    @app.get("/health", tags=["Health"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "svc-world-sim-gateway"}

    @app.get("/healthz", tags=["Health"])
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

    @app.get("/api/v1/world/map", tags=["World"])
    async def get_world_map(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        return sim.vmap.model_dump(mode="json", by_alias=True)

    @app.get("/api/v1/world/state", tags=["World"])
    async def get_world_state(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        return sim.get_snapshot().model_dump(mode="json", by_alias=True)

    @app.get("/api/v1/world/items", tags=["World"])
    async def get_world_items(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        return {"items": [item.model_dump(mode="json", by_alias=True) for item in ITEM_CATALOG]}

    @app.get("/api/v1/world/relationships", tags=["World"])
    async def get_world_relationships(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        snap = sim.get_snapshot()
        return {"relationships": [r.model_dump(mode="json", by_alias=True) for r in snap.relationships]}

    @app.get("/api/v1/world/chronicle", tags=["World"])
    async def get_world_chronicle(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        snap = sim.get_snapshot()
        return {"editions": [c.model_dump(mode="json", by_alias=True) for c in snap.chronicle]}

    @app.get("/api/v1/world/bulletin", tags=["World"])
    async def get_world_bulletin(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        snap = sim.get_snapshot()
        return {"posts": [p.model_dump(mode="json", by_alias=True) for p in snap.bulletin_board]}

    @app.post("/api/v1/world/bulletin", response_model=BulletinPost, tags=["World"])
    async def post_world_bulletin(
        body: BulletinPostRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        try:
            post = await sim.post_bulletin_async(
                title=body.title,
                body=body.body,
                zone_id=body.zone_id,
                caller_email=caller,
            )
        except GuardrailBlockedError as exc:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"error": "CONTENT_POLICY_BLOCKED", "detail": exc.reason},
            )
        payload = post.model_dump(mode="json", by_alias=True)
        await _broadcast_event({"type": "bulletin_post", "post": payload})
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

    @app.post("/api/v1/world/events", response_model=WorldEvent, tags=["Director"])
    async def inject_world_event(
        body: WorldEventRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        try:
            evt = await sim.inject_world_event_async(
                title=body.title,
                description=body.description,
                kind=body.kind,
                zone_id=body.zone_id,
                duration_minutes=body.duration_minutes,
                weather_override=body.weather_override,
                caller_email=caller,
            )
        except GuardrailBlockedError as exc:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"error": "CONTENT_POLICY_BLOCKED", "detail": exc.reason},
            )
        payload = evt.model_dump(mode="json", by_alias=True)
        await _broadcast_event({"type": "world_event", "event": payload})
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

    @app.post("/api/v1/world/weather", response_model=WeatherState, tags=["Director"])
    async def set_world_weather(
        body: WeatherUpdateRequest,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        weather = await sim.set_weather_async(condition=body.condition, description=body.description)
        payload = weather.model_dump(mode="json", by_alias=True)
        await _broadcast_event({"type": "weather_change", "weather": payload})
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

    @app.get("/api/v1/world/quests", tags=["Quests"])
    async def list_quests(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        snap = sim.get_snapshot()
        return {
            "quests": [q.model_dump(mode="json", by_alias=True) for q in snap.quests],
            "playerInventory": dict(snap.player_avatar.inventory),
        }

    @app.post("/api/v1/world/quests/{quest_id}/accept", tags=["Quests"])
    async def accept_quest(
        quest_id: str,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        try:
            quest = await sim.accept_quest_async(quest_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return quest.model_dump(mode="json", by_alias=True)

    @app.post("/api/v1/world/quests/{quest_id}/complete", tags=["Quests"])
    async def complete_quest(
        quest_id: str,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        try:
            return await sim.complete_quest_async(quest_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @app.post("/api/v1/player/move", response_model=PlayerAvatarState, tags=["Player"])
    async def move_player_avatar(
        body: PlayerMoveRequest,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        try:
            avatar = await sim.move_player_avatar_async(
                x=body.x,
                y=body.y,
                zone_id=body.zone_id,
                direction=body.direction,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return avatar.model_dump(mode="json", by_alias=True)

    @app.post("/api/v1/player/ring-bell", tags=["Player"])
    async def ring_town_bell(
        caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        res = await sim.ring_town_bell_async(caller_email=caller)
        await _broadcast_event({"type": "town_bell", "detail": res})
        return res

    @app.get("/api/v1/villagers/{villager_id}/memories", tags=["Villagers"])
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

    @app.post("/api/v1/villagers/{villager_id}/gift", response_model=GiftResponse, tags=["Villagers"])
    async def gift_villager(
        villager_id: str,
        body: GiftRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        try:
            resp = await sim.give_gift_async(
                villager_id=villager_id,
                item_id=body.item_id,
                note=body.note,
                caller_email=caller,
            )
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except GuardrailBlockedError as exc:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"error": "CONTENT_POLICY_BLOCKED", "detail": exc.reason},
            )
        return JSONResponse(status_code=status.HTTP_200_OK, content=resp.model_dump(mode="json", by_alias=True))

    @app.post("/api/v1/world/control", tags=["World"])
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
                await _broadcast_event({"type": "world_tick", "snapshot": snap})
                idempotency.put(composite, status.HTTP_200_OK, snap)
                return JSONResponse(status_code=status.HTTP_200_OK, content=snap)

        snap = (await sim.set_speed_async(body.speed)).model_dump(mode="json", by_alias=True)
        await _broadcast_event({"type": "world_tick", "snapshot": snap})
        return JSONResponse(status_code=status.HTTP_200_OK, content=snap)

    @app.post("/api/v1/world/reset", tags=["World"])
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
            await _broadcast_event({"type": "world_snapshot", "snapshot": snap})
            return JSONResponse(status_code=status.HTTP_200_OK, content=snap)

        composite = f"{caller}:reset:{x_idempotency_key}" if x_idempotency_key else None
        if composite:
            async with idempotency.lock_for(composite):
                cached = idempotency.get(composite)
                if cached:
                    return JSONResponse(status_code=cached.status_code, content=cached.payload)
                resp = await _execute_reset()
                if resp.status_code == status.HTTP_200_OK:
                    idempotency.put(composite, resp.status_code, json.loads(bytes(resp.body).decode("utf-8")))
                return resp

        return await _execute_reset()

    @app.post("/api/v1/villagers/{villager_id}/chat", response_model=PlayerChatResponse, tags=["Villagers"])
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
                await _broadcast_event(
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
            await _broadcast_event(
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
                    idempotency.put(composite, response.status_code, json.loads(bytes(response.body).decode("utf-8")))
                return response

        return await _execute_chat()

    # =========================================================================
    # External AI Agent Playable, Testing & Feedback API (v2.0 UI-as-API)
    # =========================================================================

    @app.get("/api/v1/agent/observation", response_model=AgentObservation, tags=["Agent API"])
    async def get_agent_observation(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        return sim.get_agent_observation().model_dump(mode="json", by_alias=True)

    @app.get("/api/v1/agent/feedback", tags=["Agent API"])
    async def list_agent_feedback(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        snap = sim.get_snapshot()
        return {"feedback": [f.model_dump(mode="json", by_alias=True) for f in snap.recent_feedback]}

    @app.post("/api/v1/agent/feedback", response_model=AgentFeedbackItem, tags=["Agent API"])
    async def submit_agent_feedback(
        body: AgentFeedbackRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        try:
            item = await sim.submit_feedback_async(body, caller_email=caller)
        except GuardrailBlockedError as exc:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"error": "CONTENT_POLICY_BLOCKED", "detail": exc.reason},
            )
        payload = item.model_dump(mode="json", by_alias=True)
        await _broadcast_event({"type": "agent_feedback", "feedback": payload})
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

    @app.post("/api/v1/agent/act", response_model=AgentActionResult, tags=["Agent API"])
    async def execute_agent_action(
        body: AgentActionRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        """Unified headless UI-as-API action endpoint for external AI agents playing & testing Willowbrook."""
        p = body.params
        action = body.action
        data: dict[str, Any] = {}
        try:
            if action == "control":
                req = ControlRequest.model_validate(p)
                snap = await sim.set_speed_async(req.speed)
                data = {"speed": snap.speed}
                summary = f"Set simulation speed to {snap.speed}x"
            elif action == "move":
                mreq = PlayerMoveRequest.model_validate(p)
                av = await sim.move_player_avatar_async(
                    x=mreq.x, y=mreq.y, zone_id=mreq.zone_id, direction=mreq.direction
                )
                data = av.model_dump(mode="json", by_alias=True)
                summary = f"Moved avatar to ({av.position.x}, {av.position.y}) in {av.current_zone.value}"
            elif action == "ring_bell":
                data = await sim.ring_town_bell_async(caller_email=caller)
                summary = f"Rang Town Square bell; summoned {data['gatheredCount']} villager(s)"
            elif action == "chat":
                vid = str(p.get("villagerId") or p.get("villager_id") or "")
                creq = PlayerChatRequest(message=str(p.get("message", "")))
                if vid not in sim.villagers:
                    raise KeyError(f"Unknown villager_id: {vid}")
                chat_resp = await sim.handle_player_chat(vid, creq.message, caller_email=caller)
                data = chat_resp.model_dump(mode="json", by_alias=True)
                summary = f"Chatted with {vid}"
            elif action == "gift":
                vid = str(p.get("villagerId") or p.get("villager_id") or "")
                greq = GiftRequest.model_validate(p)
                gresp = await sim.give_gift_async(
                    villager_id=vid, item_id=greq.item_id, note=greq.note, caller_email=caller
                )
                data = gresp.model_dump(mode="json", by_alias=True)
                summary = f"Gifted {greq.item_id} to {vid} (affinity={gresp.affinity})"
            elif action == "post_bulletin":
                breq = BulletinPostRequest.model_validate(p)
                post = await sim.post_bulletin_async(
                    title=breq.title, body=breq.body, zone_id=breq.zone_id, caller_email=caller
                )
                data = post.model_dump(mode="json", by_alias=True)
                summary = f"Posted bulletin '{post.title}'"
            elif action == "inject_event":
                ereq = WorldEventRequest.model_validate(p)
                evt = await sim.inject_world_event_async(
                    title=ereq.title,
                    description=ereq.description,
                    kind=ereq.kind,
                    zone_id=ereq.zone_id,
                    duration_minutes=ereq.duration_minutes,
                    weather_override=ereq.weather_override,
                    caller_email=caller,
                )
                data = evt.model_dump(mode="json", by_alias=True)
                summary = f"Injected world event '{evt.title}'"
            elif action == "set_weather":
                wreq = WeatherUpdateRequest.model_validate(p)
                w = await sim.set_weather_async(condition=wreq.condition, description=wreq.description)
                data = w.model_dump(mode="json", by_alias=True)
                summary = f"Weather set to {w.condition.value}"
            elif action == "accept_quest":
                qid = str(p.get("questId") or p.get("quest_id") or "")
                q = await sim.accept_quest_async(qid)
                data = q.model_dump(mode="json", by_alias=True)
                summary = f"Accepted quest '{q.title}'"
            elif action == "complete_quest":
                qid = str(p.get("questId") or p.get("quest_id") or "")
                data = await sim.complete_quest_async(qid)
                summary = f"Completed quest '{qid}'"
            elif action == "submit_feedback":
                freq = AgentFeedbackRequest.model_validate(p)
                fb = await sim.submit_feedback_async(freq, caller_email=caller)
                data = fb.model_dump(mode="json", by_alias=True)
                summary = f"Filed {fb.kind}: {fb.title}"
            elif action == "step_ticks":
                ticks = max(1, min(60, int(p.get("ticks", 5))))
                pairs, snap = await sim.step_async(ticks=ticks)
                data = {"ticksAdvanced": ticks, "day": snap.day, "gameMinute": snap.game_minute, "pairs": pairs}
                summary = f"Advanced simulation by {ticks} tick(s) to Day {snap.day} {snap.game_minute}m"
            elif action == "reset":
                rreq = ResetRequest.model_validate(p)
                if not rreq.confirm:
                    raise ValueError("Explicit confirm=true required to reset village")
                snap = await sim.reset_world_async()
                data = {"day": snap.day, "gameMinute": snap.game_minute}
                summary = "Reset Willowbrook to Day 1 06:00"
            else:
                raise ValueError(f"Unsupported action: {action}")
        except GuardrailBlockedError as exc:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"error": "CONTENT_POLICY_BLOCKED", "detail": exc.reason},
            )
        except CognitiveDegradedError:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "UPSTREAM_UNAVAILABLE_DEGRADED",
                    "as_of_timestamp": datetime.now(tz=UTC).isoformat(),
                    "detail": sim.cognitive.last_error or "Cognitive engine temporarily unavailable",
                },
            )
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        obs = sim.get_agent_observation()
        result = AgentActionResult(ok=True, action=action, summary=summary, data=data, observation=obs)
        return JSONResponse(status_code=status.HTTP_200_OK, content=result.model_dump(mode="json", by_alias=True))

    @app.get("/api/v1/agent/stream", tags=["Agent API"])
    async def stream_agent_events(
        request: Request,
        max_events: int = 0,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> StreamingResponse:
        """Real-time Server-Sent Events (SSE) stream mirroring all WebSocket world updates."""
        q = sse_hub.subscribe()

        async def _event_gen() -> AsyncIterator[str]:
            sent = 0
            try:
                initial = {
                    "type": "world_snapshot",
                    "snapshot": sim.get_snapshot().model_dump(mode="json", by_alias=True),
                }
                yield f"event: world_snapshot\ndata: {json.dumps(initial)}\n\n"
                sent += 1
                if max_events > 0 and sent >= max_events:
                    return
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        event = await asyncio.wait_for(q.get(), timeout=15.0)
                        ev_type = str(event.get("type", "message"))
                        yield f"event: {ev_type}\ndata: {json.dumps(event)}\n\n"
                        sent += 1
                        if max_events > 0 and sent >= max_events:
                            break
                    except TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                sse_hub.unsubscribe(q)

        return StreamingResponse(
            _event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/v1/docs/agent-api", tags=["Agent API"])
    async def get_agent_api_markdown(_caller: str = Depends(resolve_authenticated_caller)) -> PlainTextResponse:
        doc_path = Path("docs/AGENT_PLAYABLE_API.md")
        if doc_path.exists():
            return PlainTextResponse(doc_path.read_text(encoding="utf-8"), media_type="text/markdown")
        return PlainTextResponse("# World-Sim Agent API v2.0\nSee `/openapi.json` for schema.", media_type="text/markdown")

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
