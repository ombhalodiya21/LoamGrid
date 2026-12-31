# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import logging
import os
import queue
import signal
import threading
import time
from typing import Any

import httpx
import paho.mqtt.client as mqtt

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s [loamgrid-mqtt-bridge] %(message)s",
)
logger = logging.getLogger("loamgrid_mqtt_bridge")

MQTT_BROKER_HOST = os.environ.get("MQTT_BROKER_HOST", "mosquitto")
MQTT_BROKER_PORT = int(os.environ.get("MQTT_BROKER_PORT", "1883"))
MQTT_TOPIC_FILTER = os.environ.get("MQTT_TOPIC_FILTER", "loamgrid/+/+/telemetry")
LOAMGRID_WEBHOOK_URL = os.environ.get(
    "LOAMGRID_WEBHOOK_URL",
    "http://api:8000/api/v1/telemetry/mqtt-webhook",
)
MQTT_HMAC_SECRET = os.environ.get("MQTT_HMAC_SECRET", "").strip()
MAX_PAYLOAD_BYTES = 65_536
QUEUE_MAXSIZE = 200
RETRY_DELAYS_SECONDS = (2.0, 5.0, 10.0)
RETRYABLE_STATUS_CODES = frozenset({502, 503, 504})


def sign_webhook_payload(*, secret: str, timestamp_seconds: int, raw_body: bytes) -> str:
    """Compute canonical X-LoamGrid-Signature header ('sha256=<hex>')."""
    signing_input = f"{timestamp_seconds}.".encode() + raw_body
    digest = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def build_envelope_bytes(*, topic: str, client_id: str, payload_bytes: bytes) -> bytes:
    """Decode UTF-8 JSON payload and wrap into canonical LoamGrid webhook envelope."""
    if len(payload_bytes) > MAX_PAYLOAD_BYTES:
        raise ValueError("payload_too_large")

    raw_text = payload_bytes.decode("utf-8")
    parsed_payload: Any = json.loads(raw_text)
    if not isinstance(parsed_payload, dict):
        raise ValueError("payload_must_be_json_object")

    envelope = {
        "broker_source": "mosquitto_dev",
        "topic": topic,
        "clientid": client_id,
        "timestamp": int(time.time() * 1000),
        "payload": parsed_payload,
    }
    return json.dumps(envelope, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def forward_with_retries(
    http_client: httpx.Client,
    *,
    webhook_url: str,
    hmac_secret: str,
    topic: str,
    client_id: str,
    payload_bytes: bytes,
    stop_event: threading.Event | None = None,
) -> int:
    """Sign and POST wrapped MQTT message to LoamGrid webhook with cold-wake retries."""
    body_bytes = build_envelope_bytes(
        topic=topic,
        client_id=client_id,
        payload_bytes=payload_bytes,
    )

    last_status = 0
    for attempt in range(len(RETRY_DELAYS_SECONDS) + 1):
        if stop_event is not None and stop_event.is_set():
            return last_status or 503

        ts_seconds = int(time.time())
        signature = sign_webhook_payload(
            secret=hmac_secret,
            timestamp_seconds=ts_seconds,
            raw_body=body_bytes,
        )
        headers = {
            "Content-Type": "application/json",
            "X-LoamGrid-Timestamp": str(ts_seconds),
            "X-LoamGrid-Signature": signature,
            "X-MQTT-Topic": topic,
        }
        try:
            resp = http_client.post(webhook_url, content=body_bytes, headers=headers)
            last_status = resp.status_code
            if resp.status_code not in RETRYABLE_STATUS_CODES:
                return resp.status_code
        except httpx.TransportError as exc:
            logger.warning(
                "Webhook transport error for topic=%s (attempt=%s): %s",
                topic,
                attempt + 1,
                type(exc).__name__,
            )
            last_status = 503

        if attempt < len(RETRY_DELAYS_SECONDS):
            delay = RETRY_DELAYS_SECONDS[attempt]
            if stop_event is not None:
                if stop_event.wait(delay):
                    return last_status
            else:
                time.sleep(delay)

    return last_status


def _sender_worker(
    work_queue: queue.Queue[tuple[str, bytes] | None],
    http_client: httpx.Client,
    stop_event: threading.Event,
    *,
    webhook_url: str,
    hmac_secret: str,
) -> None:
    while True:
        try:
            item = work_queue.get(timeout=0.5)
        except queue.Empty:
            if stop_event.is_set():
                break
            continue

        try:
            if item is None:
                break
            topic, payload_bytes = item
            try:
                status_code = forward_with_retries(
                    http_client,
                    webhook_url=webhook_url,
                    hmac_secret=hmac_secret,
                    topic=topic,
                    client_id="mosquitto-dev-client",
                    payload_bytes=payload_bytes,
                    stop_event=stop_event,
                )
                logger.info(
                    "Forwarded MQTT message topic=%s bytes=%s -> HTTP %s",
                    topic,
                    len(payload_bytes),
                    status_code,
                )
            except UnicodeDecodeError:
                logger.warning(
                    "Dropped non-UTF-8 MQTT payload topic=%s bytes=%s",
                    topic,
                    len(payload_bytes),
                )
            except json.JSONDecodeError:
                logger.warning(
                    "Dropped invalid JSON MQTT payload topic=%s bytes=%s",
                    topic,
                    len(payload_bytes),
                )
            except ValueError as exc:
                logger.warning(
                    "Dropped invalid MQTT payload topic=%s bytes=%s reason=%s",
                    topic,
                    len(payload_bytes),
                    exc,
                )
            except Exception as exc:  # noqa: BLE001
                logger.error(
                    "Unexpected sender error topic=%s bytes=%s err=%s",
                    topic,
                    len(payload_bytes),
                    type(exc).__name__,
                )
        finally:
            work_queue.task_done()


def main() -> int:
    if not MQTT_HMAC_SECRET:
        logger.error("MQTT_HMAC_SECRET must be set before starting loamgrid-mqtt-bridge.")
        return 1

    stop_event = threading.Event()
    work_queue: queue.Queue[tuple[str, bytes] | None] = queue.Queue(maxsize=QUEUE_MAXSIZE)
    http_client = httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0))

    sender_thread = threading.Thread(
        target=_sender_worker,
        args=(work_queue, http_client, stop_event),
        kwargs={
            "webhook_url": LOAMGRID_WEBHOOK_URL,
            "hmac_secret": MQTT_HMAC_SECRET,
        },
        name="mqtt-http-sender",
        daemon=True,
    )
    sender_thread.start()

    mqtt_client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="loamgrid-dev-mqtt-bridge",
    )
    mqtt_client.reconnect_delay_set(min_delay=1, max_delay=30)

    def _on_connect(
        client: mqtt.Client,
        _userdata: object,
        _flags: mqtt.ConnectFlags,
        reason_code: mqtt.ReasonCode,
        _properties: mqtt.Properties | None = None,
    ) -> None:
        is_ok = not getattr(reason_code, "is_failure", reason_code != 0)
        if is_ok:
            logger.info(
                "Connected to Mosquitto %s:%s; subscribing to %s",
                MQTT_BROKER_HOST,
                MQTT_BROKER_PORT,
                MQTT_TOPIC_FILTER,
            )
            client.subscribe(MQTT_TOPIC_FILTER, qos=1)
        else:
            logger.warning("Mosquitto connect returned reason_code=%s", reason_code)

    def _on_message(
        _client: mqtt.Client,
        _userdata: object,
        msg: mqtt.MQTTMessage,
    ) -> None:
        payload_len = len(msg.payload)
        if payload_len > MAX_PAYLOAD_BYTES:
            logger.warning(
                "Rejected oversized MQTT message topic=%s bytes=%s (limit=%s)",
                msg.topic,
                payload_len,
                MAX_PAYLOAD_BYTES,
            )
            return

        try:
            decoded_text = msg.payload.decode("utf-8")
            parsed = json.loads(decoded_text)
            if not isinstance(parsed, dict):
                logger.warning(
                    "Rejected non-object JSON MQTT message topic=%s bytes=%s",
                    msg.topic,
                    payload_len,
                )
                return
        except UnicodeDecodeError:
            logger.warning(
                "Rejected non-UTF-8 binary MQTT message topic=%s bytes=%s",
                msg.topic,
                payload_len,
            )
            return
        except json.JSONDecodeError:
            logger.warning(
                "Rejected invalid JSON MQTT message topic=%s bytes=%s",
                msg.topic,
                payload_len,
            )
            return

        try:
            work_queue.put_nowait((msg.topic, bytes(msg.payload)))
        except queue.Full:
            logger.warning(
                "Dropped MQTT message because sender queue is full (maxsize=%s) topic=%s bytes=%s",
                QUEUE_MAXSIZE,
                msg.topic,
                payload_len,
            )

    mqtt_client.on_connect = _on_connect
    mqtt_client.on_message = _on_message

    def _shutdown(_signum: int, _frame: object) -> None:
        logger.info("Shutting down MQTT bridge")
        stop_event.set()
        with contextlib.suppress(Exception):
            mqtt_client.disconnect()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    try:
        mqtt_client.connect(MQTT_BROKER_HOST, MQTT_BROKER_PORT, keepalive=60)
        mqtt_client.loop_forever()
    finally:
        stop_event.set()
        with contextlib.suppress(queue.Full):
            work_queue.put_nowait(None)
        sender_thread.join(timeout=3.0)
        http_client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
