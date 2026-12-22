# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.infra import CircuitState, ProviderCircuit
from loamgrid_core.providers import (
    BaseProviderClient,
    PostgresCircuitBreaker,
    PostgresRateLimiter,
    ProviderCacheService,
    ProviderCircuitOpenError,
    ProviderPolicy,
    ProviderRateLimitError,
    ProviderUnavailableError,
    get_provider_policy,
    sanitize_error_message,
    soilgrids_cache_key,
    stac_discovery_cache_key,
    weather_cache_key,
)


def test_deterministic_cache_keys_snap_coordinates_consistently() -> None:
    k1 = weather_cache_key("open_meteo", 41.5861, -93.6249, date(2026, 7, 1), date(2026, 7, 8), "forecast")
    k2 = weather_cache_key("open_meteo", 41.5920, -93.6190, "2026-07-01", "2026-07-08", "forecast")
    assert k1 == k2

    sg1 = soilgrids_cache_key(22.3010, 70.8010, ["soc", "phh2o"], ["0-5cm", "5-15cm"])
    sg2 = soilgrids_cache_key(22.3012, 70.8012, ["phh2o", "soc"], ["5-15cm", "0-5cm"])
    assert sg1 == sg2

    st1 = stac_discovery_cache_key([-93.6261, 41.5861, -93.6241, 41.5881], "2026-06-01", "2026-07-01")
    st2 = stac_discovery_cache_key([-93.6264, 41.5864, -93.6238, 41.5882], date(2026, 6, 1), date(2026, 7, 1))
    assert st1 == st2


def test_fresh_cache_hit_skips_network_call(
    test_context: tuple[object, sessionmaker[Session], object, Settings],
) -> None:
    _client, session_factory, _email, _settings = test_context
    network_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal network_calls
        network_calls += 1
        assert "LoamGrid/" in request.headers.get("User-Agent", "")
        return httpx.Response(200, json={"elevation": 281.0})

    policy = get_provider_policy("open_meteo")
    clock = [datetime(2026, 12, 22, 10, 0, 0, tzinfo=UTC)]

    with (
        BaseProviderClient(
            policy,
            transport=httpx.MockTransport(handler),
            sleep_fn=lambda _s: None,
            rng_fn=lambda: 0.5,
            now_fn=lambda: clock[0],
        ) as client,
        session_factory() as db,
    ):
        r1 = client.fetch_json(
            db,
            cache_key="weather:open_meteo:test:1",
            url="https://api.open-meteo.test/v1/forecast",
        )
        assert r1.from_cache is False
        assert r1.is_stale is False
        assert r1.data == {"elevation": 281.0}
        assert network_calls == 1

        # Second fetch inside TTL hits cache with zero HTTP calls
        clock[0] = clock[0] + timedelta(minutes=30)
        r2 = client.fetch_json(
            db,
            cache_key="weather:open_meteo:test:1",
            url="https://api.open-meteo.test/v1/forecast",
        )
        assert r2.from_cache is True
        assert r2.is_stale is False
        assert r2.data == {"elevation": 281.0}
        assert network_calls == 1


def test_transient_503_and_429_retry_after_succeed_with_jitter(
    test_context: tuple[object, sessionmaker[Session], object, Settings],
) -> None:
    _client, session_factory, _email, _settings = test_context
    attempts = 0
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, json={"error": "busy"})
        if attempts == 2:
            return httpx.Response(429, headers={"Retry-After": "4"}, json={"error": "slow down"})
        return httpx.Response(200, json={"ok": True, "attempts": attempts})

    policy = ProviderPolicy(
        provider="open_meteo",
        max_retries=2,
        base_backoff_s=1.0,
        max_backoff_s=10.0,
        max_calls_per_minute=30,
        failure_threshold=4,
        cooldown_seconds=60,
        default_ttl_seconds=3600,
    )

    with (
        BaseProviderClient(
            policy,
            transport=httpx.MockTransport(handler),
            sleep_fn=sleeps.append,
            rng_fn=lambda: 0.5,
        ) as client,
        session_factory() as db,
    ):
        res = client.fetch_json(
            db,
            cache_key="weather:retry:test",
            url="https://api.open-meteo.test/v1/forecast",
        )
        assert res.data["ok"] is True
        assert attempts == 3
        assert len(sleeps) == 2
        assert sleeps[1] >= 4.0


def test_circuit_breaker_opens_half_opens_and_recovers(
    test_context: tuple[object, sessionmaker[Session], object, Settings],
) -> None:
    _client, session_factory, _email, _settings = test_context
    clock = [datetime(2026, 12, 22, 12, 0, 0, tzinfo=UTC)]
    mode = ["timeout"]
    network_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal network_calls
        network_calls += 1
        if mode[0] == "timeout":
            raise httpx.ReadTimeout("upstream timed out", request=request)
        if mode[0] == "fail_503":
            return httpx.Response(503, text="still down")
        return httpx.Response(200, json={"recovered": True})

    policy = ProviderPolicy(
        provider="planetary_computer",
        max_retries=0,
        max_calls_per_minute=60,
        failure_threshold=2,
        cooldown_seconds=60,
        default_ttl_seconds=3600,
        allow_stale_on_error=False,
    )

    with (
        BaseProviderClient(
            policy,
            transport=httpx.MockTransport(handler),
            sleep_fn=lambda _s: None,
            now_fn=lambda: clock[0],
        ) as client,
        session_factory() as db,
    ):
        # 2 consecutive timeouts reach failure_threshold=2 and trip circuit to OPEN
        with pytest.raises(ProviderUnavailableError):
            client.fetch_json(db, cache_key="stac:1", url="https://pc.test/search")
        with pytest.raises(ProviderUnavailableError):
            client.fetch_json(db, cache_key="stac:2", url="https://pc.test/search")
        assert network_calls == 2

        circuit = db.get(ProviderCircuit, "planetary_computer")
        assert circuit is not None
        assert circuit.state == CircuitState.OPEN

        # Subsequent call during cooldown is blocked immediately with ZERO network call
        with pytest.raises(ProviderCircuitOpenError):
            client.fetch_json(db, cache_key="stac:3", url="https://pc.test/search")
        assert network_calls == 2

        # Advance past cooldown_until -> half_open probe fails -> re-opens circuit
        clock[0] = clock[0] + timedelta(seconds=61)
        mode[0] = "fail_503"
        with pytest.raises(ProviderUnavailableError):
            client.fetch_json(db, cache_key="stac:4", url="https://pc.test/search")
        assert network_calls == 3

        db.expire_all()
        circuit = db.get(ProviderCircuit, "planetary_computer")
        assert circuit is not None
        assert circuit.state == CircuitState.OPEN

        # Advance past second cooldown -> half_open probe succeeds -> closes circuit
        clock[0] = clock[0] + timedelta(seconds=61)
        mode[0] = "ok"
        res = client.fetch_json(db, cache_key="stac:5", url="https://pc.test/search")
        assert res.data == {"recovered": True}
        assert network_calls == 4

        db.expire_all()
        circuit = db.get(ProviderCircuit, "planetary_computer")
        assert circuit is not None
        assert circuit.state == CircuitState.CLOSED
        assert circuit.consecutive_failures == 0


def test_stale_while_error_fallback_returns_expired_cache_on_outage(
    test_context: tuple[object, sessionmaker[Session], object, Settings],
) -> None:
    _client, session_factory, _email, _settings = test_context
    clock = [datetime(2026, 12, 22, 10, 0, 0, tzinfo=UTC)]
    cache_svc = ProviderCacheService(now_fn=lambda: clock[0])

    def fail_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="upstream outage")

    policy = ProviderPolicy(
        provider="nasa_power",
        max_retries=0,
        max_calls_per_minute=30,
        failure_threshold=1,
        cooldown_seconds=120,
        default_ttl_seconds=60,
        allow_stale_on_error=True,
    )

    with session_factory() as db:
        cache_svc.set_cached(
            db,
            cache_key="weather:nasa:stale_test",
            provider="nasa_power",
            payload={"t2m": [21.5, 22.0]},
            status_code=200,
            ttl_seconds=60,
            now=clock[0],
        )

        # Expire the cache entry
        clock[0] = clock[0] + timedelta(minutes=5)

        with BaseProviderClient(
            policy,
            transport=httpx.MockTransport(fail_handler),
            sleep_fn=lambda _s: None,
            now_fn=lambda: clock[0],
        ) as client:
            # First call fails upstream (trips circuit to open), falls back to stale cache
            r1 = client.fetch_json(
                db,
                cache_key="weather:nasa:stale_test",
                url="https://power.test/api",
            )
            assert r1.from_cache is True
            assert r1.is_stale is True
            assert r1.data == {"t2m": [21.5, 22.0]}
            assert r1.degraded_reason == "http_503"

            # Second call hits open circuit and still falls back cleanly to stale cache
            r2 = client.fetch_json(
                db,
                cache_key="weather:nasa:stale_test",
                url="https://power.test/api",
            )
            assert r2.from_cache is True
            assert r2.is_stale is True
            assert r2.degraded_reason == "circuit_open"


def test_soilgrids_fair_use_rate_limiter_enforces_5_calls_per_minute(
    test_context: tuple[object, sessionmaker[Session], object, Settings],
) -> None:
    _client, session_factory, _email, _settings = test_context
    clock = [datetime(2026, 12, 22, 14, 10, 15, tzinfo=UTC)]
    limiter = PostgresRateLimiter(now_fn=lambda: clock[0])

    with session_factory() as db:
        for expected in range(1, 6):
            count = limiter.acquire_rate_slot(db, "soilgrids", 5)
            assert count == expected

        with pytest.raises(ProviderRateLimitError) as exc:
            limiter.acquire_rate_slot(db, "soilgrids", 5)
        assert exc.value.retry_after_seconds == 45

        # Next minute window resets cleanly
        clock[0] = clock[0] + timedelta(minutes=1)
        assert limiter.acquire_rate_slot(db, "soilgrids", 5) == 1


def test_circuit_error_sanitization_strips_tokens_and_query_strings(
    test_context: tuple[object, sessionmaker[Session], object, Settings],
) -> None:
    _client, session_factory, _email, _settings = test_context
    raw = "GET https://user:pass@api.example.org/data?api_key=secret123&foo=bar failed with Bearer tok_abc"
    cleaned = sanitize_error_message(raw)
    assert "secret123" not in cleaned
    assert "tok_abc" not in cleaned
    assert "user:pass" not in cleaned
    assert "?api_key" not in cleaned

    breaker = PostgresCircuitBreaker()
    with session_factory() as db:
        row = breaker.record_failure(
            db,
            "open_meteo",
            error_code="http_502",
            error_message=raw,
        )
        assert row.last_error_message is not None
        assert "secret123" not in row.last_error_message
        assert "tok_abc" not in row.last_error_message
