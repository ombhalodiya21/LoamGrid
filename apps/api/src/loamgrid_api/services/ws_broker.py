# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import asyncio
import contextlib
import threading
import time
import uuid
from collections.abc import Callable, Coroutine, Iterable
from typing import Any

import anyio
from fastapi import WebSocket

MAX_WS_PER_USER = 5
MAX_TOPICS_PER_SOCKET = 20
MAX_WS_FRAME_BYTES = 4096
MAX_CONSUMED_JTIS = 10_000
MAX_TICKET_RETENTION_SECONDS = 120.0


class WsTicketStore:
    """Bounded-memory single-use JTI store enforcing 60-second WS ticket non-replay."""

    def __init__(self, *, max_entries: int = MAX_CONSUMED_JTIS) -> None:
        self._lock = threading.Lock()
        self._max_entries = max_entries
        self._consumed: dict[str, float] = {}

    def consume_jti(self, jti: str, exp_unix: float, *, now_unix: float | None = None) -> bool:
        """Consume jti if unseen; return False if replayed."""
        now_ts = time.time() if now_unix is None else now_unix
        retain_until = min(exp_unix, now_ts + MAX_TICKET_RETENTION_SECONDS)
        with self._lock:
            expired = [k for k, exp in self._consumed.items() if exp <= now_ts]
            for k in expired:
                self._consumed.pop(k, None)

            if jti in self._consumed:
                return False

            while len(self._consumed) >= self._max_entries:
                oldest_key = next(iter(self._consumed))
                self._consumed.pop(oldest_key, None)

            self._consumed[jti] = retain_until
            return True

    def tracked_count(self) -> int:
        """Return number of currently retained JTIs (diagnostic helper)."""
        with self._lock:
            return len(self._consumed)

    def reset(self) -> None:
        """Clear tracked JTIs (used by isolated tests)."""
        with self._lock:
            self._consumed.clear()


def _parse_farm_topic_id(topic: str) -> uuid.UUID | None:
    if not topic.startswith("farm:"):
        return None
    try:
        return uuid.UUID(topic.split(":", 1)[1])
    except ValueError:
        return None


def _run_coro_from_sync[T](coro_fn: Callable[..., Coroutine[Any, Any, T]], *args: Any) -> T | int:
    """Bridge sync service calls to async broker methods via AnyIO portal when available."""
    try:
        return anyio.from_thread.run(coro_fn, *args)
    except RuntimeError:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro_fn(*args))
        return 0


class WebSocketBroker:
    """Bounded in-memory WebSocket topic fan-out broker for Render 512 MB RAM safety."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._connections_by_user: dict[uuid.UUID, set[WebSocket]] = {}
        self._topics_by_socket: dict[WebSocket, set[str]] = {}
        self._sockets_by_topic: dict[str, set[WebSocket]] = {}
        self._topic_farm_ids: dict[str, uuid.UUID] = {}
        self.ticket_store = WsTicketStore()

    async def register(self, websocket: WebSocket, user_id: uuid.UUID) -> bool:
        """Register socket under user_id if under MAX_WS_PER_USER cap."""
        async with self._lock:
            existing = self._connections_by_user.setdefault(user_id, set())
            if len(existing) >= MAX_WS_PER_USER:
                return False
            existing.add(websocket)
            self._topics_by_socket[websocket] = set()
            return True

    async def unregister(self, websocket: WebSocket, user_id: uuid.UUID) -> None:
        """Remove socket and clean up all subscribed topic buckets."""
        async with self._lock:
            user_sockets = self._connections_by_user.get(user_id)
            if user_sockets is not None:
                user_sockets.discard(websocket)
                if not user_sockets:
                    self._connections_by_user.pop(user_id, None)

            topics = self._topics_by_socket.pop(websocket, set())
            for topic in topics:
                subscribers = self._sockets_by_topic.get(topic)
                if subscribers is not None:
                    subscribers.discard(websocket)
                    if not subscribers:
                        self._sockets_by_topic.pop(topic, None)
                        self._topic_farm_ids.pop(topic, None)

    async def subscribe(
        self,
        websocket: WebSocket,
        topic: str,
        *,
        farm_id: uuid.UUID | None = None,
    ) -> tuple[bool, str | None]:
        """Subscribe an active socket to topic while enforcing MAX_TOPICS_PER_SOCKET."""
        resolved_farm_id = farm_id or _parse_farm_topic_id(topic)
        async with self._lock:
            topics = self._topics_by_socket.get(websocket)
            if topics is None:
                return False, "socket_not_registered"
            if topic in topics:
                if resolved_farm_id is not None:
                    self._topic_farm_ids[topic] = resolved_farm_id
                return True, None
            if len(topics) >= MAX_TOPICS_PER_SOCKET:
                return False, "topic_limit_exceeded"
            topics.add(topic)
            self._sockets_by_topic.setdefault(topic, set()).add(websocket)
            if resolved_farm_id is not None:
                self._topic_farm_ids[topic] = resolved_farm_id
            return True, None

    async def unsubscribe(self, websocket: WebSocket, topic: str) -> None:
        """Remove topic subscription from socket."""
        async with self._lock:
            topics = self._topics_by_socket.get(websocket)
            if topics is not None:
                topics.discard(topic)
            subscribers = self._sockets_by_topic.get(topic)
            if subscribers is not None:
                subscribers.discard(websocket)
                if not subscribers:
                    self._sockets_by_topic.pop(topic, None)
                    self._topic_farm_ids.pop(topic, None)

    async def revoke_farm_subscriptions(
        self,
        user_id: uuid.UUID,
        farm_id: uuid.UUID,
    ) -> int:
        """Immediately remove all farm and farm-device subscriptions for user_id."""
        farm_topic = f"farm:{farm_id}"
        revoked = 0
        async with self._lock:
            user_sockets = self._connections_by_user.get(user_id)
            if not user_sockets:
                return 0
            for ws in list(user_sockets):
                topics = self._topics_by_socket.get(ws)
                if not topics:
                    continue
                matching = [
                    topic
                    for topic in topics
                    if topic == farm_topic or self._topic_farm_ids.get(topic) == farm_id
                ]
                for topic in matching:
                    topics.discard(topic)
                    subs = self._sockets_by_topic.get(topic)
                    if subs is not None:
                        subs.discard(ws)
                        if not subs:
                            self._sockets_by_topic.pop(topic, None)
                            self._topic_farm_ids.pop(topic, None)
                    revoked += 1
        return revoked

    def revoke_farm_subscriptions_sync(
        self,
        user_id: uuid.UUID,
        farm_id: uuid.UUID,
    ) -> int:
        """Synchronously invoke revoke_farm_subscriptions from sync route/service handlers."""
        return int(_run_coro_from_sync(self.revoke_farm_subscriptions, user_id, farm_id))

    async def disconnect_user(
        self,
        user_id: uuid.UUID,
        *,
        code: int = 1008,
        reason: str = "session_revoked",
    ) -> int:
        """Unregister and close every active WebSocket belonging to user_id."""
        async with self._lock:
            sockets = list(self._connections_by_user.pop(user_id, set()))
            for ws in sockets:
                topics = self._topics_by_socket.pop(ws, set())
                for topic in topics:
                    subs = self._sockets_by_topic.get(topic)
                    if subs is not None:
                        subs.discard(ws)
                        if not subs:
                            self._sockets_by_topic.pop(topic, None)
                            self._topic_farm_ids.pop(topic, None)

        for ws in sockets:
            with contextlib.suppress(Exception):
                await ws.close(code=code, reason=reason)
        return len(sockets)

    def disconnect_user_sync(
        self,
        user_id: uuid.UUID,
        *,
        code: int = 1008,
        reason: str = "session_revoked",
    ) -> int:
        """Synchronously invoke disconnect_user from sync auth handlers."""
        return int(
            _run_coro_from_sync(
                lambda uid: self.disconnect_user(uid, code=code, reason=reason),
                user_id,
            )
        )

    async def publish_reading_event(
        self,
        *,
        farm_id: uuid.UUID,
        device_id: uuid.UUID,
        parcel_id: uuid.UUID | None,
        event_payload: dict[str, Any],
    ) -> int:
        """Broadcast a JSON telemetry frame to authorized farm and device subscribers."""
        topics: tuple[str, ...] = (f"farm:{farm_id}", f"device:{device_id}")
        targets = await self._collect_targets(topics)
        if not targets:
            return 0

        delivered = 0
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(event_payload)
                delivered += 1
            except Exception:  # noqa: BLE001
                dead.append(ws)

        if dead:
            await self._purge_dead(dead)
        return delivered

    async def _collect_targets(self, topics: Iterable[str]) -> list[WebSocket]:
        async with self._lock:
            seen: set[WebSocket] = set()
            for topic in topics:
                subs = self._sockets_by_topic.get(topic)
                if subs:
                    seen.update(subs)
            return list(seen)

    async def _purge_dead(self, sockets: Iterable[WebSocket]) -> None:
        async with self._lock:
            for ws in sockets:
                topics = self._topics_by_socket.pop(ws, set())
                for topic in topics:
                    subs = self._sockets_by_topic.get(topic)
                    if subs is not None:
                        subs.discard(ws)
                        if not subs:
                            self._sockets_by_topic.pop(topic, None)
                            self._topic_farm_ids.pop(topic, None)
                for uid, user_sockets in list(self._connections_by_user.items()):
                    user_sockets.discard(ws)
                    if not user_sockets:
                        self._connections_by_user.pop(uid, None)

    async def active_connection_count(self) -> int:
        """Return total active sockets (diagnostic helper)."""
        async with self._lock:
            return len(self._topics_by_socket)

    async def user_connection_count(self, user_id: uuid.UUID) -> int:
        """Return active socket count for user_id (diagnostic helper)."""
        async with self._lock:
            return len(self._connections_by_user.get(user_id, ()))
