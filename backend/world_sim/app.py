"""FastAPI REST, SSE & WebSocket Gateway (`cloud_run`) for World-Sim (v2.0 Full UI-as-API)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import time
from collections import OrderedDict
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from agents.village_agent.agent import CognitiveDegradedError, VillageCognitiveClient
from agents.village_agent.guardrails import GuardrailBlockedError
from world_sim.audit_log import DetailedAuditLogger, build_default_audit_logger, build_noop_audit_logger
from world_sim.engine import ActionLimitExceededError, VillageSimulation
from world_sim.live_voice import LIVE_MAX_GROUP_NPCS, GeminiLiveProxyService, run_live_voice_bridge
from world_sim.living_world import ITEM_CATALOG
from world_sim.models import (
    AgentActionRequest,
    AgentActionResult,
    AgentFeedbackItem,
    AgentFeedbackRequest,
    AgentHistoryPayload,
    AgentObservation,
    BulletinPost,
    BulletinPostRequest,
    ConflictMediateRequest,
    ControlRequest,
    GiftRequest,
    GiftResponse,
    MarketTradeRequest,
    PlayerAvatarState,
    PlayerChatRequest,
    PlayerChatResponse,
    PlayerMoveRequest,
    ProjectContributeRequest,
    ResetRequest,
    StewardEndorseRequest,
    WeatherState,
    WeatherUpdateRequest,
    WorldEvent,
    WorldEventRequest,
)
from world_sim.repository import FirestoreWorldRepository, SqliteWorldRepository, WorldRepository
from world_sim.security import (
    IdempotencyStore,
    SlidingWindowRateLimiter,
    assert_director_authorized,
    authenticate_headers,
    is_local_dev_allowed,
    resolve_authenticated_caller,
    validate_sandbox_world_id,
)
from world_sim.tts import GeminiTtsService, TtsUnavailableError, list_voice_catalog


class TtsSpeakRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    speaker_id: str = Field(default="player", alias="speakerId", min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=400)
    mood: str | None = Field(default=None, max_length=32)

logger = logging.getLogger("world_sim.app")
MAX_WS_MESSAGE_BYTES = 4096
MAX_SANDBOX_WORLDS = 5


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
    tts_service: GeminiTtsService | None = None,
    audit_logger: DetailedAuditLogger | None = None,
    live_service: GeminiLiveProxyService | None = None,
) -> FastAPI:
    resolved_audit = audit_logger if audit_logger is not None else (
        simulation.audit if simulation is not None else build_default_audit_logger()
    )
    sim = simulation or VillageSimulation(
        repository=_build_default_repository(),
        cognitive_client=VillageCognitiveClient(),
        audit_logger=resolved_audit,
    )
    if simulation is not None and audit_logger is not None:
        sim.audit = audit_logger
        if audit_logger.enabled and sim.cognitive.on_llm_call is None:
            sim.cognitive.on_llm_call = audit_logger.record_llm_call
    tts = tts_service or GeminiTtsService()
    live_svc = live_service or GeminiLiveProxyService()
    sandbox_worlds: OrderedDict[str, VillageSimulation] = OrderedDict()
    ws_hub = WebSocketHub()
    sse_hub = SseHub()
    rate_limiter = SlidingWindowRateLimiter(max_requests=10, window_sec=60.0)
    tts_rate_limiter = SlidingWindowRateLimiter(max_requests=60, window_sec=60.0)
    idempotency = IdempotencyStore(ttl_sec=300.0)

    def _resolve_sim(request: Request) -> VillageSimulation:
        raw_wid = request.query_params.get("world_id") or request.headers.get("x-world-id")
        slug = validate_sandbox_world_id(raw_wid)
        if slug is None or slug == sim.world_id:
            return sim
        existing = sandbox_worlds.get(slug)
        if existing is not None:
            sandbox_worlds.move_to_end(slug)
            return existing
        while len(sandbox_worlds) >= MAX_SANDBOX_WORLDS:
            sandbox_worlds.popitem(last=False)
        created = VillageSimulation(
            repository=SqliteWorldRepository(":memory:"),
            cognitive_client=sim.cognitive,
            world_id=slug,
            audit_logger=build_noop_audit_logger(),
        )
        sandbox_worlds[slug] = created
        return created

    async def _broadcast_event(payload: dict[str, Any], target_sim: VillageSimulation | None = None) -> None:
        if target_sim is not None and target_sim is not sim:
            return
        sse_hub.publish(payload)
        await ws_hub.broadcast_json(payload)

    async def _broadcast_async_snapshot(snap: Any) -> None:
        # v2.26 BUG-V225-07: Never broadcast a stale snapshot from a superseded run after reset
        if getattr(snap, "run_id", None) and snap.run_id != sim.run_id:
            return
        payload = {
            "type": "world_tick",
            "snapshot": snap.model_dump(mode="json", by_alias=True),
        }
        sse_hub.publish(payload)
        if ws_hub.client_count > 0:
            await ws_hub.broadcast_json(payload)

    sim.on_snapshot_updated = _broadcast_async_snapshot

    last_tick_mono: float | None = None
    last_tick_iso: str | None = None

    def _audit_interaction(
        target: VillageSimulation,
        event_type: str,
        summary: str,
        *,
        caller: str,
        actor_ids: list[str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        if target is not sim or not target.audit.enabled:
            return
        target.audit.record_event(
            category="player_interaction",
            event_type=event_type,
            actor_ids=actor_ids or ["player"],
            summary=summary,
            payload={"caller": caller, **(payload or {})},
            day=target.day,
            game_minute=target.game_minute,
            speed=target.speed,
        )

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        nonlocal last_tick_mono, last_tick_iso
        tick_task: asyncio.Task[None] | None = None
        if enable_background_loop:
            async def _loop() -> None:
                nonlocal last_tick_mono, last_tick_iso
                while True:
                    await asyncio.sleep(tick_interval_sec)
                    tick_start = time.monotonic()
                    try:
                        # Skip idle tick work when paused and no clients are listening
                        if sim.speed == 0 and ws_hub.client_count == 0 and sse_hub.subscriber_count == 0:
                            last_tick_mono = time.monotonic()
                            last_tick_iso = datetime.now(tz=UTC).isoformat()
                            continue
                        pairs, snap = await sim.step_async(ticks=1)
                        last_tick_mono = time.monotonic()
                        last_tick_iso = datetime.now(tz=UTC).isoformat()
                        elapsed = last_tick_mono - tick_start
                        if elapsed > 5.0:
                            logger.warning("Slow simulation tick: %.2fs (day=%d speed=%d)", elapsed, snap.day, snap.speed)
                        for a_id, b_id in pairs:
                            sim.schedule_npc_conversation(a_id, b_id)
                        if (ws_hub.client_count > 0 or sse_hub.subscriber_count > 0) and snap.run_id == sim.run_id:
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
            "img-src 'self' data: blob:; media-src 'self' blob: data:; worker-src 'self'; connect-src 'self' ws: wss:; frame-ancestors 'none';",
        )
        return response

    @app.exception_handler(ActionLimitExceededError)
    async def _action_limit_exception_handler(request: Request, exc: ActionLimitExceededError) -> JSONResponse:
        if sim.audit.enabled:
            sim.audit.record_event(
                category="player_interaction",
                event_type="action_limit_reached",
                actor_ids=["player"],
                summary=f"Blocked {exc.action} ({exc.used}/{exc.limit}) on {request.url.path}",
                payload={
                    "action": exc.action,
                    "used": exc.used,
                    "limit": exc.limit,
                    "resetsOnDay": exc.resets_on_day,
                    "path": request.url.path,
                },
                day=sim.day,
                game_minute=sim.game_minute,
                speed=sim.speed,
            )
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "error": "DAILY_ACTION_LIMIT_REACHED",
                "action": exc.action,
                "used": exc.used,
                "limit": exc.limit,
                "resetsOnDay": exc.resets_on_day,
                "detail": exc.detail,
            },
        )

    @app.exception_handler(Exception)
    async def _safe_exception_handler(_request: Any, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error in world-sim gateway: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"error": "INTERNAL_SERVER_ERROR", "detail": "An internal error occurred"},
        )

    @app.get("/health", tags=["Health"])
    async def health() -> dict[str, Any]:
        age_sec = round(time.monotonic() - last_tick_mono, 2) if last_tick_mono is not None else None
        return {
            "status": "ok",
            "service": "svc-world-sim-gateway",
            "simDay": sim.day,
            "gameMinute": sim.game_minute,
            "simSpeed": sim.speed,
            "runId": sim.run_id,
            "writerId": sim.writer_id,
            "lastTickAt": last_tick_iso,
            "lastTickAgeSec": age_sec,
            "auditLogEnabled": sim.audit.enabled,
            "auditEventsWritten": sim.audit.written_count,
            "auditEventsDropped": sim.audit.dropped_count,
            "memoryBank": sim.memory_bank.status_summary(),
        }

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
    async def get_world_state(
        request: Request,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        target = _resolve_sim(request)
        return target.get_snapshot().model_dump(mode="json", by_alias=True)

    @app.get("/api/v1/world/items", tags=["World"])
    async def get_world_items(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        return {"items": [item.model_dump(mode="json", by_alias=True) for item in ITEM_CATALOG]}

    @app.get("/api/v1/world/relationships", tags=["World"])
    async def get_world_relationships(
        request: Request,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        snap = _resolve_sim(request).get_snapshot()
        return {"relationships": [r.model_dump(mode="json", by_alias=True) for r in snap.relationships]}

    @app.get("/api/v1/world/chronicle", tags=["World"])
    async def get_world_chronicle(
        request: Request,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        snap = _resolve_sim(request).get_snapshot()
        return {"editions": [c.model_dump(mode="json", by_alias=True) for c in snap.chronicle]}

    @app.get("/api/v1/world/market", tags=["Economy"])
    async def get_world_market(
        request: Request,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        snap = _resolve_sim(request).get_snapshot()
        return {
            "market": snap.market.model_dump(mode="json", by_alias=True),
            "playerGold": snap.player_avatar.gold,
            "playerInventory": dict(snap.player_avatar.inventory),
            "villagerWallets": {v.id: {"gold": v.gold, "inventory": dict(v.inventory)} for v in snap.villagers},
        }

    @app.post("/api/v1/world/market/buy", tags=["Economy"])
    async def buy_from_market(
        request: Request,
        body: MarketTradeRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        target = _resolve_sim(request)
        try:
            res = await target.buy_from_villager_async(
                villager_id=body.villager_id,
                item_id=body.item_id,
                quantity=body.quantity,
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
        _audit_interaction(
            target,
            "market_buy",
            f"Bought {body.quantity}x {body.item_id} from {body.villager_id}",
            caller=caller,
            actor_ids=["player", body.villager_id],
            payload={"itemId": body.item_id, "quantity": body.quantity, "transaction": res.get("transaction")},
        )
        await _broadcast_event({"type": "market_trade", "trade": res["transaction"]}, target_sim=target)
        return JSONResponse(status_code=status.HTTP_200_OK, content=res)

    @app.post("/api/v1/world/market/sell", tags=["Economy"])
    async def sell_to_market(
        request: Request,
        body: MarketTradeRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        target = _resolve_sim(request)
        try:
            res = await target.sell_to_villager_async(
                villager_id=body.villager_id,
                item_id=body.item_id,
                quantity=body.quantity,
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
        _audit_interaction(
            target,
            "market_sell",
            f"Sold {body.quantity}x {body.item_id} to {body.villager_id}",
            caller=caller,
            actor_ids=["player", body.villager_id],
            payload={"itemId": body.item_id, "quantity": body.quantity, "transaction": res.get("transaction")},
        )
        await _broadcast_event({"type": "market_trade", "trade": res["transaction"]}, target_sim=target)
        return JSONResponse(status_code=status.HTTP_200_OK, content=res)

    @app.get("/api/v1/world/conflicts", tags=["Social"])
    async def get_world_conflicts(
        request: Request,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        snap = _resolve_sim(request).get_snapshot()
        return {"conflicts": [c.model_dump(mode="json", by_alias=True) for c in snap.conflicts]}

    @app.post("/api/v1/world/conflicts/{conflict_id}/mediate", tags=["Social"])
    async def mediate_world_conflict(
        request: Request,
        conflict_id: str,
        body: ConflictMediateRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        target = _resolve_sim(request)
        try:
            res = await target.mediate_conflict_async(
                conflict_id=conflict_id,
                stance=body.stance,
                note=body.note,
                caller_email=caller,
            )
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except GuardrailBlockedError as exc:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"error": "CONTENT_POLICY_BLOCKED", "detail": exc.reason},
            )
        _audit_interaction(
            target,
            "conflict_mediate",
            f"Mediated {conflict_id} with stance {body.stance}",
            caller=caller,
            actor_ids=["player"],
            payload={"conflictId": conflict_id, "stance": body.stance, "result": res},
        )
        await _broadcast_event({"type": "conflict_update", "detail": res}, target_sim=target)
        return JSONResponse(status_code=status.HTTP_200_OK, content=res)

    @app.get("/api/v1/world/bulletin", tags=["World"])
    async def get_world_bulletin(
        request: Request,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        snap = _resolve_sim(request).get_snapshot()
        return {"posts": [p.model_dump(mode="json", by_alias=True) for p in snap.bulletin_board]}

    @app.post("/api/v1/world/bulletin", response_model=BulletinPost, tags=["World"])
    async def post_world_bulletin(
        request: Request,
        body: BulletinPostRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        target = _resolve_sim(request)
        try:
            post = await target.post_bulletin_async(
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
        _audit_interaction(
            target,
            "bulletin_post",
            f"Posted bulletin: {post.title}",
            caller=caller,
            payload=payload,
        )
        await _broadcast_event({"type": "bulletin_post", "post": payload}, target_sim=target)
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

    @app.post("/api/v1/world/events", response_model=WorldEvent, tags=["Director"])
    async def inject_world_event(
        request: Request,
        body: WorldEventRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        assert_director_authorized(caller)
        target = _resolve_sim(request)
        try:
            evt = await target.inject_world_event_async(
                title=body.title,
                description=body.description,
                kind=body.kind,
                zone_id=body.zone_id,
                duration_minutes=body.duration_minutes,
                weather_override=body.weather_override,
                caller_email=caller,
                start_minute=body.start_minute,
                scheduled_day=body.scheduled_day,
            )
        except GuardrailBlockedError as exc:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"error": "CONTENT_POLICY_BLOCKED", "detail": exc.reason},
            )
        payload = evt.model_dump(mode="json", by_alias=True)
        _audit_interaction(
            target,
            "inject_event",
            f"Injected event: {evt.title} ({evt.kind})",
            caller=caller,
            payload=payload,
        )
        await _broadcast_event({"type": "world_event", "event": payload}, target_sim=target)
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

    @app.post("/api/v1/world/weather", response_model=WeatherState, tags=["Director"])
    async def set_world_weather(
        request: Request,
        body: WeatherUpdateRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        assert_director_authorized(caller)
        target = _resolve_sim(request)
        weather = await target.set_weather_async(condition=body.condition, description=body.description)
        payload = weather.model_dump(mode="json", by_alias=True)
        _audit_interaction(
            target,
            "set_weather",
            f"Set weather to {weather.condition.value}",
            caller=caller,
            payload=payload,
        )
        await _broadcast_event({"type": "weather_change", "weather": payload}, target_sim=target)
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

    @app.get("/api/v1/world/quests", tags=["Quests"])
    async def list_quests(
        request: Request,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        snap = _resolve_sim(request).get_snapshot()
        return {
            "quests": [q.model_dump(mode="json", by_alias=True) for q in snap.quests],
            "playerInventory": dict(snap.player_avatar.inventory),
        }

    @app.post("/api/v1/world/quests/{quest_id}/accept", tags=["Quests"])
    async def accept_quest(
        request: Request,
        quest_id: str,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        target = _resolve_sim(request)
        try:
            quest = await target.accept_quest_async(quest_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        res_q = quest.model_dump(mode="json", by_alias=True)
        _audit_interaction(target, "quest_accept", f"Accepted quest {quest_id}", caller="authenticated", payload=res_q)
        return res_q

    @app.post("/api/v1/world/quests/{quest_id}/complete", tags=["Quests"])
    async def complete_quest(
        request: Request,
        quest_id: str,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        target = _resolve_sim(request)
        try:
            res_c = await target.complete_quest_async(quest_id)
            _audit_interaction(target, "quest_complete", f"Completed quest {quest_id}", caller="authenticated", payload=res_c)
            return res_c
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @app.post("/api/v1/player/move", response_model=PlayerAvatarState, tags=["Player"])
    async def move_player_avatar(
        request: Request,
        body: PlayerMoveRequest,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        target = _resolve_sim(request)
        try:
            avatar = await target.move_player_avatar_async(
                x=body.x,
                y=body.y,
                zone_id=body.zone_id,
                direction=body.direction,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        av_payload = avatar.model_dump(mode="json", by_alias=True)
        _audit_interaction(
            target,
            "player_move",
            f"Moved Rowan to ({avatar.position.x},{avatar.position.y}) in {avatar.current_zone.value}",
            caller="authenticated",
            payload={"x": body.x, "y": body.y, "zoneId": body.zone_id.value if body.zone_id else None, "direction": body.direction},
        )
        return av_payload

    @app.post("/api/v1/player/ring-bell", tags=["Player"])
    async def ring_town_bell(
        request: Request,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        target = _resolve_sim(request)
        res = await target.ring_town_bell_async(caller_email=caller)
        _audit_interaction(target, "ring_bell", f"Rang town bell (gathered={res.get('gatheredCount', 0)})", caller=caller, payload=res)
        await _broadcast_event({"type": "town_bell", "detail": res}, target_sim=target)
        return res

    @app.get("/api/v1/villagers/{villager_id}/memories", tags=["Villagers"])
    async def get_villager_memories(
        request: Request,
        villager_id: str,
        limit: int = 10,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        target = _resolve_sim(request)
        if villager_id not in target.villagers:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Villager not found")
        memories = await target.list_memories_cached(villager_id, limit=limit)
        return {
            "villagerId": villager_id,
            "memories": [m.model_dump(mode="json", by_alias=True) for m in memories],
        }

    @app.post("/api/v1/villagers/{villager_id}/gift", response_model=GiftResponse, tags=["Villagers"])
    async def gift_villager(
        request: Request,
        villager_id: str,
        body: GiftRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        target = _resolve_sim(request)
        try:
            resp = await target.give_gift_async(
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
        res_payload = resp.model_dump(mode="json", by_alias=True)
        _audit_interaction(
            target,
            "gift",
            f"Gifted {body.item_id} to {villager_id} (affinity={resp.affinity})",
            caller=caller,
            actor_ids=["player", villager_id],
            payload=res_payload,
        )
        return JSONResponse(status_code=status.HTTP_200_OK, content=res_payload)

    @app.post("/api/v1/world/control", tags=["World"])
    async def control_world(
        request: Request,
        body: ControlRequest,
        caller: str = Depends(resolve_authenticated_caller),
        x_idempotency_key: str | None = Header(default=None),
    ) -> JSONResponse:
        assert_director_authorized(caller)
        target = _resolve_sim(request)
        composite = f"{caller}:{target.world_id}:control:{x_idempotency_key}" if x_idempotency_key else None
        if composite:
            async with idempotency.lock_for(composite):
                cached = idempotency.get(composite)
                if cached:
                    return JSONResponse(status_code=cached.status_code, content=cached.payload)
                snap = (await target.set_speed_async(body.speed)).model_dump(mode="json", by_alias=True)
                await _broadcast_event({"type": "world_tick", "snapshot": snap}, target_sim=target)
                idempotency.put(composite, status.HTTP_200_OK, snap)
                return JSONResponse(status_code=status.HTTP_200_OK, content=snap)

        snap = (await target.set_speed_async(body.speed)).model_dump(mode="json", by_alias=True)
        await _broadcast_event({"type": "world_tick", "snapshot": snap}, target_sim=target)
        return JSONResponse(status_code=status.HTTP_200_OK, content=snap)

    @app.post("/api/v1/world/reset", tags=["World"])
    async def reset_world(
        request: Request,
        body: ResetRequest,
        caller: str = Depends(resolve_authenticated_caller),
        x_idempotency_key: str | None = Header(default=None),
    ) -> JSONResponse:
        assert_director_authorized(caller)
        target = _resolve_sim(request)
        if not body.confirm:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Explicit human confirmation (confirm=true) required to reset village",
            )

        async def _execute_reset() -> JSONResponse:
            try:
                snap = (await target.reset_world_async()).model_dump(mode="json", by_alias=True)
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
            await _broadcast_event({"type": "world_snapshot", "snapshot": snap}, target_sim=target)
            return JSONResponse(status_code=status.HTTP_200_OK, content=snap)

        composite = f"{caller}:{target.world_id}:reset:{x_idempotency_key}" if x_idempotency_key else None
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
        request: Request,
        villager_id: str,
        body: PlayerChatRequest,
        caller: str = Depends(resolve_authenticated_caller),
        x_idempotency_key: str | None = Header(default=None),
    ) -> JSONResponse:
        target = _resolve_sim(request)
        if villager_id not in target.villagers:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Villager not found")

        async def _execute_chat() -> JSONResponse:
            if not rate_limiter.check_and_record(caller):
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Player chat rate limit exceeded (max 10 messages per minute)",
                )
            try:
                resp = await target.handle_player_chat(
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
                        "snapshot": target.get_snapshot().model_dump(mode="json", by_alias=True),
                    },
                    target_sim=target,
                )
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={
                        "status": "UPSTREAM_UNAVAILABLE_DEGRADED",
                        "as_of_timestamp": datetime.now(tz=UTC).isoformat(),
                        "detail": target.cognitive.last_error
                        or "Cognitive engine temporarily unavailable; villager daily routines remain active.",
                    },
                )

            payload = resp.model_dump(mode="json", by_alias=True)
            await _broadcast_event(
                {
                    "type": "dialogue_turn",
                    "turns": [payload["turn"], payload["reply"]],
                    "snapshot": target.get_snapshot().model_dump(mode="json", by_alias=True),
                },
                target_sim=target,
            )
            return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

        composite = f"{caller}:{target.world_id}:chat:{villager_id}:{x_idempotency_key}" if x_idempotency_key else None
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
    # External AI Agent Playable, Testing & Feedback API (v2.0–v2.1 UI-as-API)
    # =========================================================================

    @app.get("/api/v1/agent/observation", response_model=AgentObservation, tags=["Agent API"])
    async def get_agent_observation(
        request: Request,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        return (await _resolve_sim(request).get_agent_observation_async()).model_dump(mode="json", by_alias=True)

    @app.get("/api/v1/agent/history", response_model=AgentHistoryPayload, tags=["Agent API"])
    async def get_agent_history(
        request: Request,
        _caller: str = Depends(resolve_authenticated_caller),
    ) -> dict[str, Any]:
        return (await _resolve_sim(request).get_agent_history_async()).model_dump(mode="json", by_alias=True)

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
        _audit_interaction(sim, "submit_feedback", f"Feedback ({item.kind}): {item.title}", caller=caller, payload=payload)
        await _broadcast_event({"type": "agent_feedback", "feedback": payload})
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

    @app.post("/api/v1/agent/act", response_model=AgentActionResult, tags=["Agent API"])
    async def execute_agent_action(
        request: Request,
        body: AgentActionRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        """Unified headless UI-as-API action endpoint for external AI agents playing & testing Willowbrook."""
        target = _resolve_sim(request)
        p = body.params
        action = body.action
        if action in ("control", "reset", "inject_event", "set_weather"):
            assert_director_authorized(caller)
        data: dict[str, Any] = {}
        try:
            if action == "control":
                req = ControlRequest.model_validate(p)
                snap = await target.set_speed_async(req.speed)
                data = {"speed": snap.speed}
                summary = f"Set simulation speed to {snap.speed}x"
            elif action == "move":
                mreq = PlayerMoveRequest.model_validate(p)
                av = await target.move_player_avatar_async(
                    x=mreq.x, y=mreq.y, zone_id=mreq.zone_id, direction=mreq.direction
                )
                data = av.model_dump(mode="json", by_alias=True)
                summary = f"Moved avatar to ({av.position.x}, {av.position.y}) in {av.current_zone.value}"
            elif action == "ring_bell":
                data = await target.ring_town_bell_async(caller_email=caller)
                summary = f"Rang Town Square bell; summoned {data['gatheredCount']} villager(s)"
            elif action == "chat":
                vid = str(p.get("villagerId") or p.get("villager_id") or "")
                creq = PlayerChatRequest(message=str(p.get("message", "")))
                if vid not in target.villagers:
                    raise KeyError(f"Unknown villager_id: {vid}")
                chat_resp = await target.handle_player_chat(vid, creq.message, caller_email=caller)
                data = chat_resp.model_dump(mode="json", by_alias=True)
                summary = f"Chatted with {vid}"
            elif action == "gift":
                vid = str(p.get("villagerId") or p.get("villager_id") or "")
                greq = GiftRequest.model_validate(p)
                gresp = await target.give_gift_async(
                    villager_id=vid, item_id=greq.item_id, note=greq.note, caller_email=caller
                )
                data = gresp.model_dump(mode="json", by_alias=True)
                summary = f"Gifted {greq.item_id} to {vid} (affinity={gresp.affinity})"
            elif action == "buy":
                treq = MarketTradeRequest.model_validate(p)
                data = await target.buy_from_villager_async(
                    villager_id=treq.villager_id,
                    item_id=treq.item_id,
                    quantity=treq.quantity,
                    note=treq.note,
                    caller_email=caller,
                )
                summary = f"Bought {treq.quantity}x {treq.item_id} from {treq.villager_id}"
            elif action == "sell":
                treq = MarketTradeRequest.model_validate(p)
                data = await target.sell_to_villager_async(
                    villager_id=treq.villager_id,
                    item_id=treq.item_id,
                    quantity=treq.quantity,
                    note=treq.note,
                    caller_email=caller,
                )
                summary = f"Sold {treq.quantity}x {treq.item_id} to {treq.villager_id}"
            elif action == "mediate_conflict":
                cid = str(p.get("conflictId") or p.get("conflict_id") or "")
                mreq_c = ConflictMediateRequest.model_validate(p)
                data = await target.mediate_conflict_async(
                    conflict_id=cid,
                    stance=mreq_c.stance,
                    note=mreq_c.note,
                    caller_email=caller,
                )
                summary = f"Mediated {cid} ({mreq_c.stance}, tension={data['tension']})"
            elif action == "post_bulletin":
                breq = BulletinPostRequest.model_validate(p)
                post = await target.post_bulletin_async(
                    title=breq.title, body=breq.body, zone_id=breq.zone_id, caller_email=caller
                )
                data = post.model_dump(mode="json", by_alias=True)
                summary = f"Posted bulletin '{post.title}'"
            elif action == "inject_event":
                ereq = WorldEventRequest.model_validate(p)
                evt = await target.inject_world_event_async(
                    title=ereq.title,
                    description=ereq.description,
                    kind=ereq.kind,
                    zone_id=ereq.zone_id,
                    duration_minutes=ereq.duration_minutes,
                    weather_override=ereq.weather_override,
                    caller_email=caller,
                    start_minute=ereq.start_minute,
                    scheduled_day=ereq.scheduled_day,
                )
                data = evt.model_dump(mode="json", by_alias=True)
                summary = f"Injected world event '{evt.title}'"
            elif action == "set_weather":
                wreq = WeatherUpdateRequest.model_validate(p)
                w = await target.set_weather_async(condition=wreq.condition, description=wreq.description)
                data = w.model_dump(mode="json", by_alias=True)
                summary = f"Weather set to {w.condition.value}"
            elif action == "accept_quest":
                qid = str(p.get("questId") or p.get("quest_id") or "")
                q = await target.accept_quest_async(qid)
                data = q.model_dump(mode="json", by_alias=True)
                summary = f"Accepted quest '{q.title}'"
            elif action == "complete_quest":
                qid = str(p.get("questId") or p.get("quest_id") or "")
                data = await target.complete_quest_async(qid)
                summary = f"Completed quest '{qid}'"
            elif action == "submit_feedback":
                freq = AgentFeedbackRequest.model_validate(p)
                fb = await sim.submit_feedback_async(freq, caller_email=caller)
                data = fb.model_dump(mode="json", by_alias=True)
                summary = f"Filed {fb.kind}: {fb.title}"
            elif action == "step_ticks":
                ticks = max(1, min(60, int(p.get("ticks", 5))))
                pairs, snap = await target.step_async(ticks=ticks)
                data = {"ticksAdvanced": ticks, "day": snap.day, "gameMinute": snap.game_minute, "pairs": pairs}
                summary = f"Advanced simulation by {ticks} tick(s) to Day {snap.day} {snap.game_minute}m"
            elif action == "reset":
                rreq = ResetRequest.model_validate(p)
                if not rreq.confirm:
                    raise ValueError("Explicit confirm=true required to reset village")
                snap = await target.reset_world_async()
                await _broadcast_event(
                    {"type": "world_snapshot", "snapshot": snap.model_dump(mode="json", by_alias=True)},
                    target_sim=target,
                )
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
                    "detail": target.cognitive.last_error or "Cognitive engine temporarily unavailable",
                },
            )
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        obs = target.get_agent_observation()
        _audit_interaction(
            target,
            f"agent_act_{action}",
            f"Agent action {action}: {summary}",
            caller=caller,
            payload={"action": action, "params": p, "summary": summary},
        )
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

    @app.post("/api/v1/world/projects/{project_id}/contribute", tags=["World"])
    async def contribute_world_project(
        request: Request,
        project_id: str,
        body: ProjectContributeRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        target = _resolve_sim(request)
        try:
            res = await target.contribute_project_async(
                project_id=project_id,
                item_id=body.item_id,
                gold_amount=body.gold_amount,
                caller_email=caller,
            )
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        _audit_interaction(
            target,
            "project_contribute",
            f"Contributed to project {project_id}",
            caller=caller,
            payload={"projectId": project_id, "itemId": body.item_id, "goldAmount": body.gold_amount, "summary": res.get("summary")},
        )
        return JSONResponse(status_code=status.HTTP_200_OK, content=res)

    @app.post("/api/v1/world/steward/endorse", tags=["World"])
    async def endorse_village_steward(
        request: Request,
        body: StewardEndorseRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> JSONResponse:
        target = _resolve_sim(request)
        try:
            res = await target.endorse_steward_async(
                candidate_id=body.candidate_id,
                caller_email=caller,
            )
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        _audit_interaction(
            target,
            "steward_endorse",
            f"Endorsed {body.candidate_id} for Village Steward",
            caller=caller,
            actor_ids=["player", body.candidate_id],
            payload=res,
        )
        return JSONResponse(status_code=status.HTTP_200_OK, content=res)

    @app.get("/api/v1/tts/voices", tags=["Voice & Audio"])
    async def get_tts_voices(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        return {
            "model": tts.primary_model,
            "fallbackModel": tts.fallback_model,
            "location": tts.location,
            "playerName": "Rowan",
            "voices": list_voice_catalog(tts.primary_model, tts.location),
        }

    @app.post("/api/v1/tts/speak", tags=["Voice & Audio"])
    async def synthesize_speech(
        body: TtsSpeakRequest,
        caller: str = Depends(resolve_authenticated_caller),
    ) -> Response:
        if not tts_rate_limiter.check_and_record(caller):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Voice speech rate limit exceeded (max 60 requests/minute)",
            )
        try:
            speech = await tts.synthesize(
                speaker_id=body.speaker_id,
                text=body.text,
                caller_email=caller,
                mood=body.mood,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except GuardrailBlockedError as exc:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"error": "CONTENT_POLICY_BLOCKED", "detail": exc.reason},
            )
        except TtsUnavailableError as exc:
            logger.warning("Gemini TTS degraded for %s: %s", body.speaker_id, exc)
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "UPSTREAM_UNAVAILABLE_DEGRADED",
                    "as_of_timestamp": datetime.now(tz=UTC).isoformat(),
                    "detail": "Live Gemini TTS is temporarily unavailable; please retry shortly.",
                },
            )
        return Response(
            content=speech.wav_bytes,
            media_type="audio/wav",
            headers={
                "X-TTS-Speaker": speech.speaker_id,
                "X-TTS-Name": speech.display_name,
                "X-TTS-Gender": speech.gender,
                "X-TTS-Voice": speech.voice_name,
                "X-TTS-Model": speech.model,
                "X-TTS-Cache": "HIT" if speech.cache_hit else "MISS",
                "Cache-Control": "private, max-age=300",
            },
        )

    @app.get("/api/v1/docs/agent-api", tags=["Agent API"])
    async def get_agent_api_markdown(_caller: str = Depends(resolve_authenticated_caller)) -> PlainTextResponse:
        doc_path = Path("docs/AGENT_PLAYABLE_API.md")
        if doc_path.exists():
            return PlainTextResponse(doc_path.read_text(encoding="utf-8"), media_type="text/markdown")
        return PlainTextResponse("# World-Sim Agent API v2.0\nSee `/openapi.json` for schema.", media_type="text/markdown")

    @app.get("/api/v1/live/config", tags=["Voice & Audio"])
    async def get_live_voice_config(_caller: str = Depends(resolve_authenticated_caller)) -> dict[str, Any]:
        from world_sim.engine import LIVE_DAILY_AFFINITY_DELTA_CAP, LIVE_DAILY_TRUST_DELTA_CAP

        return {
            **live_svc.config_summary(),
            "unlimitedConversations": True,
            "dailyAffinityDeltaCap": LIVE_DAILY_AFFINITY_DELTA_CAP,
            "dailyTrustDeltaCap": LIVE_DAILY_TRUST_DELTA_CAP,
            "voices": list_voice_catalog(tts.primary_model, tts.location),
        }

    async def _handle_live_ws(ws: WebSocket, raw_ids: list[str]) -> None:
        client_host = ws.client.host if ws.client else None
        try:
            caller = authenticate_headers(ws.headers, client_host=client_host)
        except HTTPException:
            await ws.close(code=1008)
            return

        cleaned_ids = list(dict.fromkeys(x.strip() for x in raw_ids if x and x.strip()))
        if not cleaned_ids or len(cleaned_ids) > LIVE_MAX_GROUP_NPCS:
            await ws.close(code=1008)
            return
        if any(vid not in sim.villagers for vid in cleaned_ids):
            await ws.close(code=1008)
            return

        await ws.accept()
        try:
            conv_id, participants = await sim.begin_live_conversation_async(cleaned_ids)
        except Exception:
            await ws.send_json({"type": "error", "code": "INIT_FAILED", "detail": "Unable to start live session."})
            await ws.close(code=1011)
            return

        async def _finalize(transcript: list[tuple[str, str, str]]) -> dict[str, Any]:
            return await sim.finish_live_conversation_async(
                conversation_id=conv_id,
                villager_ids=cleaned_ids,
                transcript=transcript,
                caller_email=caller,
            )

        async def _recall(villager_id: str, query: str) -> list[str]:
            return await sim.recall_long_term_memories(villager_id, query, top_k=5)

        try:
            await run_live_voice_bridge(
                ws=ws,
                live_service=live_svc,
                conversation_id=conv_id,
                participants=participants,
                caller_email=caller,
                on_finalize=_finalize,
                on_recall_memory=_recall if sim.memory_bank.enabled else None,
            )
        finally:
            with contextlib.suppress(Exception):
                await ws.close()

    @app.websocket("/ws/live/group")
    async def ws_live_group(ws: WebSocket) -> None:
        """v2.25 Option G1 multi-session Vertex AI Gemini Live group chat (up to 3 NPCs + Rowan)."""
        ids_param = (ws.query_params.get("ids") or "").strip()
        raw_ids = [part.strip() for part in ids_param.split(",") if part.strip()]
        await _handle_live_ws(ws, raw_ids)

    @app.websocket("/ws/live/{villager_id}")
    async def ws_live_villager(ws: WebSocket, villager_id: str) -> None:
        """v2.25 Unlimited 1-on-1 Vertex AI Gemini Live bidirectional voice & text conversation."""
        await _handle_live_ws(ws, [villager_id])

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
