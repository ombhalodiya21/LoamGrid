# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from enum import Enum
from typing import Protocol


class DailyRecordLike(Protocol):
    """Read-only structural protocol for daily weather rows across ORM and worker models."""

    @property
    def local_date(self) -> date: ...
    @property
    def provider(self) -> str: ...
    @property
    def data_kind(self) -> object: ...
    @property
    def retrieved_at(self) -> datetime: ...
    @property
    def tmin_c(self) -> float | None: ...
    @property
    def tmax_c(self) -> float | None: ...
    @property
    def rh_pct(self) -> float | None: ...
    @property
    def rh_min_pct(self) -> float | None: ...
    @property
    def rh_max_pct(self) -> float | None: ...
    @property
    def wind_2m_ms(self) -> float | None: ...
    @property
    def solar_rad_mj_m2(self) -> float | None: ...
    @property
    def precip_mm(self) -> float | None: ...


_DATA_KIND_RANK: dict[str, int] = {
    "observed": 0,
    "reanalysis": 1,
    "forecast": 2,
}

_PROVIDER_RANK: dict[str, int] = {
    "manual": 0,
    "open_meteo": 1,
    "nasa_power": 2,
}


def _normalize_kind(raw_kind: object) -> str:
    if isinstance(raw_kind, Enum):
        return str(raw_kind.value).strip().lower()
    return str(raw_kind).strip().lower()


def _fao56_completeness_score(rec: DailyRecordLike) -> int:
    """Count non-null required FAO-56 fields (temperature, humidity, wind, radiation, precip)."""
    score = 0
    if rec.tmin_c is not None:
        score += 1
    if rec.tmax_c is not None:
        score += 1
    if (rec.rh_min_pct is not None and rec.rh_max_pct is not None) or rec.rh_pct is not None:
        score += 1
    if rec.wind_2m_ms is not None:
        score += 1
    if rec.solar_rad_mj_m2 is not None:
        score += 1
    if rec.precip_mm is not None:
        score += 1
    return score


def _record_priority_key(rec: DailyRecordLike) -> tuple[int, int, int, float]:
    kind_rank = _DATA_KIND_RANK.get(_normalize_kind(rec.data_kind), 9)
    completeness = _fao56_completeness_score(rec)
    provider_rank = _PROVIDER_RANK.get(rec.provider.strip().lower(), 9)
    retrieved_ts = rec.retrieved_at.timestamp() if rec.retrieved_at else 0.0
    # Lower tuple is better: lower kind_rank, higher completeness, lower provider_rank, newer retrieved_at.
    return (kind_rank, -completeness, provider_rank, -retrieved_ts)


def select_best_daily_series[T: DailyRecordLike](records: Sequence[T]) -> list[T]:
    """Select strictly one canonical daily weather record per local_date.

    Precedence per local_date:
      1. data_kind: observed > reanalysis > forecast
      2. Within the same data_kind: more non-null required FAO-56 fields
      3. Provider: manual > open_meteo > nasa_power
      4. Newest retrieved_at timestamp
    """
    chosen: dict[date, T] = {}
    for rec in records:
        existing = chosen.get(rec.local_date)
        if existing is None or _record_priority_key(rec) < _record_priority_key(existing):
            chosen[rec.local_date] = rec
    return [chosen[d] for d in sorted(chosen.keys())]
