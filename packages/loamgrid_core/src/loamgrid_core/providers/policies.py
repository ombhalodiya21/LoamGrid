# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ProviderPolicy:
    """Immutable timeout, retry, fair-use rate, circuit, and cache TTL policy for a provider."""

    provider: str
    connect_timeout_s: float = 5.0
    read_timeout_s: float = 15.0
    write_timeout_s: float = 5.0
    pool_timeout_s: float = 5.0
    max_retries: int = 2
    base_backoff_s: float = 1.0
    max_backoff_s: float = 15.0
    max_calls_per_minute: int = 30
    failure_threshold: int = 4
    cooldown_seconds: int = 120
    half_open_probe_timeout_seconds: int = 90
    default_ttl_seconds: int = 3600
    allow_stale_on_error: bool = True


DEFAULT_PROVIDER_POLICIES: dict[str, ProviderPolicy] = {
    "open_meteo": ProviderPolicy(
        provider="open_meteo",
        connect_timeout_s=5.0,
        read_timeout_s=12.0,
        write_timeout_s=5.0,
        pool_timeout_s=5.0,
        max_retries=2,
        base_backoff_s=1.0,
        max_backoff_s=10.0,
        max_calls_per_minute=60,
        failure_threshold=4,
        cooldown_seconds=120,
        default_ttl_seconds=3 * 3600,
        allow_stale_on_error=True,
    ),
    "nasa_power": ProviderPolicy(
        provider="nasa_power",
        connect_timeout_s=5.0,
        read_timeout_s=20.0,
        write_timeout_s=5.0,
        pool_timeout_s=5.0,
        max_retries=2,
        base_backoff_s=1.5,
        max_backoff_s=15.0,
        max_calls_per_minute=30,
        failure_threshold=4,
        cooldown_seconds=180,
        default_ttl_seconds=7 * 86400,
        allow_stale_on_error=True,
    ),
    "soilgrids": ProviderPolicy(
        provider="soilgrids",
        connect_timeout_s=5.0,
        read_timeout_s=15.0,
        write_timeout_s=5.0,
        pool_timeout_s=5.0,
        max_retries=1,
        base_backoff_s=2.0,
        max_backoff_s=15.0,
        max_calls_per_minute=5,
        failure_threshold=4,
        cooldown_seconds=300,
        default_ttl_seconds=90 * 86400,
        allow_stale_on_error=True,
    ),
    "planetary_computer": ProviderPolicy(
        provider="planetary_computer",
        connect_timeout_s=5.0,
        read_timeout_s=15.0,
        write_timeout_s=5.0,
        pool_timeout_s=5.0,
        max_retries=2,
        base_backoff_s=1.0,
        max_backoff_s=12.0,
        max_calls_per_minute=60,
        failure_threshold=4,
        cooldown_seconds=120,
        default_ttl_seconds=6 * 3600,
        allow_stale_on_error=True,
    ),
}

KNOWN_PROVIDERS: tuple[str, ...] = tuple(DEFAULT_PROVIDER_POLICIES.keys())


def get_provider_policy(provider: str) -> ProviderPolicy:
    """Return canonical ProviderPolicy for a known provider or raise ValueError."""
    policy = DEFAULT_PROVIDER_POLICIES.get(provider)
    if policy is None:
        raise ValueError(f"Unknown provider policy requested: {provider!r}")
    return policy
