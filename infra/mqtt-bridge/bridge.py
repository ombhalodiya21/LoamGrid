# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import signal
import sys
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
RETRY_DELAYS_SECONDS = (2.0, 5.0, 10.0)
RETRYABLE_STATUS_CODES = frozenset({502, 503, 504})


def sign_webhook_payload(*, secret: str, timestamp_seconds: int, raw_body: bytes) -> str:
    """Compute canonical X-LoamGrid-Signature header ('sha256=<hex>')."""
    signing_input = f"{timestamp_seconds}.".encode("utf-8") + raw_body
    digest = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def build_envelope_bytes(*, topic: str, client_id: str, payload_bytes: bytes) -> bytes:
    """Wrap raw MQTT message into canonical LoamGrid webhook envelope."""
    raw_text = payload_bytes.decode("utf-8", errors="replace")
    parsed_payload: Any = raw_text
    try:
        candidate = json.loads(raw_text)
        if isinstance(candidate, dict):
            parsed_payload = candidate
    except json.JSONDecodeError:
        pass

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
) -> int:
    """Sign and POST wrapped MQTT message to LoamGrid webhook with cold-wake retries."""
    body_bytes = build_envelope_bytes(
        topic=topic,
        client_id=client_id,
        payload_bytes=payload_bytes,
    )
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

    last_status = 0
    for attempt in range(len(RETRY_DELAYS_SECONDS) + 1):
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
            time.sleep(RETRY_DELAYS_SECONDS[attempt])

    return last_status


def main() -> int:
    if not MQTT_HMAC_SECRET:
        logger.error("MQTT_HMAC_SECRET must be set before starting loamgrid-mqtt-bridge.")
        return 1

    http_client = httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0))
    mqtt_client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="loamgrid-dev-mqtt-bridge",
    )

    def _on_connect(
        client: mqtt.Client,
        _userdata: object,
        _flags: mqtt.ConnectFlags,
        reason_code: mqtt.ReasonCode,
        _properties: mqtt.Properties | None = None,
    ) -> None:
        if reason_code == 0:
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
        status_code = forward_with_retries(
            http_client,
            webhook_url=LOAMGRID_WEBHOOK_URL,
            hmac_secret=MQTT_HMAC_SECRET,
            topic=msg.topic,
            client_id="mosquitto-dev-client",
            payload_bytes=msg.payload,
        )
        logger.info(
            "Forwarded MQTT message topic=%s bytes=%s -> HTTP %s",
            msg.topic,
            len(msg.payload),
            status_code,
        )

    mqtt_client.on_connect = _on_connect
    mqtt_client.on_message = _on_message

    def _shutdown(_signum: int, _frame: object) -> None:
        logger.info("Shutting down MQTT bridge")
        mqtt_client.disconnect()
        http_client.close()
        sys.exit(0)

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    mqtt_client.connect(MQTT_BROKER_HOST, MQTT_BROKER_PORT, keepalive=60)
    mqtt_client.loop_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
