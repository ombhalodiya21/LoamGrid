# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_verified_user
from loamgrid_api.dependencies.farms import FarmPermission, authorize_farm_access
from loamgrid_api.dependencies.rate_limit import enforce_rate_limit
from loamgrid_api.dependencies.telemetry import (
    consume_ws_ticket,
    is_valid_ws_origin,
    issue_ws_ticket,
)
from loamgrid_api.deps import get_app_settings
from loamgrid_api.errors import AppError
from loamgrid_api.schemas.telemetry import WsTicketResponse
from loamgrid_api.services.ws_broker import (
    MAX_TOPICS_PER_SOCKET,
    MAX_WS_FRAME_BYTES,
    WebSocketBroker,
)
from loamgrid_core.config import Settings, get_settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.telemetry import Device
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["websocket"])


def get_ws_broker(request_or_ws: Request | WebSocket) -> WebSocketBroker:
    """Return the app-scoped bounded WebSocketBroker instance."""
    broker = getattr(request_or_ws.app.state, "ws_broker", None)
    if isinstance(broker, WebSocketBroker):
        return broker
    broker = WebSocketBroker()
    request_or_ws.app.state.ws_broker = broker
    return broker


@router.post(
    "/ws/ticket",
    response_model=WsTicketResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Issue a 60-second single-use WebSocket authentication ticket",
)
def create_websocket_ticket(
    request: Request,
    user: User = Depends(require_verified_user),
    settings: Settings = Depends(get_app_settings),
) -> WsTicketResponse:
    enforce_rate_limit(
        request=request,
        scope="ws_ticket",
        limit=30,
        window_seconds=60,
        email=user.email,
        settings=settings,
    )
    ticket, ttl_seconds = issue_ws_ticket(user=user, settings=settings)
    return WsTicketResponse(ticket=ticket, expires_in_seconds=ttl_seconds)


def _resolve_topic_farm_id(
    db: Session,
    topic: str,
) -> tuple[uuid.UUID | None, str | None]:
    """Parse 'farm:<uuid>' or 'device:<uuid>' and resolve owning farm_id."""
    if ":" not in topic:
        return None, "invalid_topic"
    prefix, raw_id = topic.split(":", 1)
    try:
        entity_id = uuid.UUID(raw_id)
    except ValueError:
        return None, "invalid_topic"

    if prefix == "farm":
        return entity_id, None
    if prefix == "device":
        device = db.get(Device, entity_id)
        if device is None or device.archived_at is not None:
            return None, "not_found"
        return device.farm_id, None
    return None, "invalid_topic"


@router.websocket("/ws")
async def telemetry_websocket(websocket: WebSocket) -> None:
    """Two-step ticket-authenticated WebSocket stream with per-topic BOLA verification."""
    settings: Settings = getattr(websocket.app.state, "settings", None) or get_settings()
    origin = websocket.headers.get("origin")
    if not is_valid_ws_origin(origin, settings=settings):
        await websocket.close(code=1008)
        return

    broker = get_ws_broker(websocket)
    session_factory = getattr(websocket.app.state, "session_factory", None)
    if session_factory is None:
        await websocket.close(code=1011)
        return

    raw_ticket = websocket.query_params.get("ticket")
    with session_factory() as db:
        user = consume_ws_ticket(
            raw_ticket,
            db=db,
            settings=settings,
            ticket_store=broker.ticket_store,
        )
        user_id = user.id if user is not None else None

    if user_id is None:
        await websocket.close(code=4401)
        return

    registered = await broker.register(websocket, user_id)
    if not registered:
        await websocket.close(code=1008)
        return

    try:
        await websocket.accept()
        await websocket.send_json(
            {
                "type": "connected",
                "user_id": str(user_id),
                "max_topics": MAX_TOPICS_PER_SOCKET,
            }
        )

        while True:
            raw_msg = await websocket.receive()
            if raw_msg.get("type") == "websocket.disconnect":
                break

            raw_bytes: bytes
            if raw_msg.get("bytes") is not None:
                raw_bytes = bytes(raw_msg["bytes"])
            elif raw_msg.get("text") is not None:
                raw_bytes = str(raw_msg["text"]).encode("utf-8")
            else:
                await websocket.send_json(
                    {"type": "error", "code": "invalid_frame", "topic": None}
                )
                continue

            if len(raw_bytes) > MAX_WS_FRAME_BYTES:
                await websocket.send_json(
                    {"type": "error", "code": "frame_too_large", "topic": None}
                )
                continue

            try:
                frame = json.loads(raw_bytes.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                await websocket.send_json(
                    {"type": "error", "code": "invalid_frame", "topic": None}
                )
                continue

            if not isinstance(frame, dict):
                await websocket.send_json(
                    {"type": "error", "code": "invalid_frame", "topic": None}
                )
                continue

            msg_type = frame.get("type")
            if msg_type == "ping":
                await websocket.send_json(
                    {"type": "pong", "ts_utc": datetime.now(UTC).isoformat()}
                )
                continue

            topic = frame.get("topic")
            if not isinstance(topic, str):
                await websocket.send_json(
                    {"type": "error", "code": "invalid_topic", "topic": None}
                )
                continue

            if msg_type == "subscribe":
                with session_factory() as db:
                    farm_id, parse_err = _resolve_topic_farm_id(db, topic)
                    if parse_err is not None or farm_id is None:
                        await websocket.send_json(
                            {"type": "error", "code": parse_err or "invalid_topic", "topic": topic}
                        )
                        continue
                    try:
                        authorize_farm_access(db, user_id, farm_id, FarmPermission.FARM_READ)
                    except AppError as exc:
                        await websocket.send_json(
                            {"type": "error", "code": exc.code, "topic": topic}
                        )
                        continue

                ok, sub_err = await broker.subscribe(websocket, topic, farm_id=farm_id)
                if not ok:
                    await websocket.send_json(
                        {"type": "error", "code": sub_err or "subscribe_failed", "topic": topic}
                    )
                    continue
                await websocket.send_json({"type": "subscribed", "topic": topic})
                continue

            if msg_type == "unsubscribe":
                await broker.unsubscribe(websocket, topic)
                await websocket.send_json({"type": "unsubscribed", "topic": topic})
                continue

            await websocket.send_json(
                {"type": "error", "code": "unsupported_message_type", "topic": topic}
            )
    except WebSocketDisconnect:
        pass
    finally:
        await broker.unregister(websocket, user_id)
