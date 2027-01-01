# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.operations import (
    ArchiveResourceResponse,
    CostEntryListResponse,
    CostEntrySchema,
    CreateCostEntryRequest,
    CreateHarvestRecordRequest,
    CurrencyEconomicsItem,
    FarmEconomicsData,
    FarmEconomicsResponse,
    HarvestRecordListResponse,
    HarvestRecordSchema,
    UpdateCostEntryRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_core.analytics.stale_hooks import mark_season_rollup_stale
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostCategory,
    CostEntry,
    HarvestRecord,
)
from loamgrid_core.models.parcels import Parcel, Season
from loamgrid_core.operations.accounting import (
    ECONOMICS_METHOD_VERSION,
    CostLedgerInput,
    HarvestLedgerInput,
    compute_currency_economics_summary,
    compute_moisture_adjusted_weight,
    quantize_money,
    quantize_qty,
)
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintySpec,
)

ECONOMICS_ADVISORY_NOTE = (
    "Farm economics reflect operator-recorded costs and harvest records separated strictly by currency; "
    "unrecorded revenues or prices are flagged as INSUFFICIENT_INPUTS without zero substitution."
)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _validate_currency(code: str) -> str:
    clean = code.strip().upper()
    if len(clean) != 3 or not clean.isalpha():
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="currency_code must be a 3-letter ISO currency code.",
        )
    return clean


def _to_cost_schema(
    row: CostEntry,
    *,
    parcel_name: str | None = None,
) -> CostEntrySchema:
    return CostEntrySchema(
        id=row.id,
        farm_id=row.farm_id,
        parcel_id=row.parcel_id,
        parcel_name=parcel_name,
        season_id=row.season_id,
        application_log_id=row.application_log_id,
        category=row.category,
        description=row.description,
        incurred_on=row.incurred_on,
        amount=row.amount,
        currency_code=row.currency_code,
        auto_generated=row.auto_generated,
        notes=row.notes,
        created_by_user_id=row.created_by_user_id,
        created_at=_ensure_utc(row.created_at),
        updated_at=_ensure_utc(row.updated_at),
    )


def _to_harvest_schema(
    row: HarvestRecord,
    *,
    parcel_name: str | None = None,
    phi_warning_message: str | None = None,
) -> HarvestRecordSchema:
    if phi_warning_message is None and row.phi_warning_flag:
        phi_warning_message = (
            "Harvest date preceded an active Pre-Harvest Interval (PHI) window on this parcel. "
            "Verify physical product labels."
        )
    return HarvestRecordSchema(
        id=row.id,
        farm_id=row.farm_id,
        parcel_id=row.parcel_id,
        parcel_name=parcel_name,
        season_id=row.season_id,
        harvested_at=row.harvested_at,
        crop_name=row.crop_name,
        harvested_area_ha=row.harvested_area_ha,
        gross_quantity_kg=row.gross_quantity_kg,
        moisture_pct=row.moisture_pct,
        standard_moisture_pct=row.standard_moisture_pct,
        dry_quantity_kg=row.dry_quantity_kg,
        yield_t_ha=row.yield_t_ha,
        sale_price_per_kg=row.sale_price_per_kg,
        gross_revenue=row.gross_revenue,
        currency_code=row.currency_code,
        buyer_or_lot_note=row.buyer_or_lot_note,
        phi_warning_flag=row.phi_warning_flag,
        phi_warning_message=phi_warning_message,
        notes=row.notes,
        created_by_user_id=row.created_by_user_id,
        created_at=_ensure_utc(row.created_at),
        updated_at=_ensure_utc(row.updated_at),
    )


# ---------------------------------------------------------------------------
# Cost Entries CRUD
# ---------------------------------------------------------------------------


def list_cost_entries(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID | None = None,
    season_id: uuid.UUID | None = None,
    category: CostCategory | None = None,
    limit: int = 50,
    offset: int = 0,
) -> CostEntryListResponse:
    base_where = [
        CostEntry.farm_id == farm_id,
        CostEntry.archived_at.is_(None),
    ]
    if parcel_id is not None:
        base_where.append(CostEntry.parcel_id == parcel_id)
    if season_id is not None:
        base_where.append(CostEntry.season_id == season_id)
    if category is not None:
        base_where.append(CostEntry.category == category)

    total = int(
        db.execute(select(func.count()).select_from(CostEntry).where(*base_where)).scalar_one()
    )
    rows = db.execute(
        select(CostEntry, Parcel.name)
        .outerjoin(Parcel, Parcel.id == CostEntry.parcel_id)
        .where(*base_where)
        .order_by(CostEntry.incurred_on.desc(), CostEntry.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    return CostEntryListResponse(
        farm_id=farm_id,
        items=[_to_cost_schema(c, parcel_name=p_name) for c, p_name in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def create_cost_entry(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: CreateCostEntryRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> CostEntrySchema:
    parcel_name: str | None = None
    if payload.parcel_id is not None:
        parcel = db.get(Parcel, payload.parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        if parcel.farm_id != farm.id:
            raise AppError(
                status_code=403,
                code="insufficient_scope",
                message="Parcel does not belong to this farm.",
            )
        parcel_name = parcel.name

    if payload.season_id is not None:
        season = db.get(Season, payload.season_id)
        if season is None or season.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Season not found.")
        if season.farm_id != farm.id:
            raise AppError(
                status_code=403,
                code="insufficient_scope",
                message="Season does not belong to this farm.",
            )
        if payload.parcel_id is not None and season.parcel_id != payload.parcel_id:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Season does not belong to the specified parcel.",
            )

    currency_code = _validate_currency(payload.currency_code)
    amount = quantize_money(payload.amount)

    row = CostEntry(
        farm_id=farm.id,
        parcel_id=payload.parcel_id,
        season_id=payload.season_id,
        application_log_id=None,
        category=payload.category,
        description=payload.description.strip(),
        incurred_on=payload.incurred_on,
        amount=amount,
        currency_code=currency_code,
        auto_generated=False,
        notes=payload.notes.strip() if payload.notes else None,
        created_by_user_id=actor.id,
    )
    db.add(row)
    db.flush()

    record_audit_event(
        db,
        action="cost_entry.create",
        resource_type="cost_entry",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(row.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "category": row.category.value,
            "amount": str(amount),
            "currency_code": currency_code,
        },
    )
    if row.parcel_id is not None:
        mark_season_rollup_stale(db, row.parcel_id, row.season_id)
    db.commit()
    db.refresh(row)
    return _to_cost_schema(row, parcel_name=parcel_name)


def update_cost_entry(
    db: Session,
    *,
    cost: CostEntry,
    actor: User,
    payload: UpdateCostEntryRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> CostEntrySchema:
    old_parcel_id = cost.parcel_id
    old_season_id = cost.season_id
    if "parcel_id" in payload.model_fields_set:
        if payload.parcel_id is not None:
            parcel = db.get(Parcel, payload.parcel_id)
            if parcel is None or parcel.archived_at is not None:
                raise AppError(status_code=404, code="not_found", message="Parcel not found.")
            if parcel.farm_id != cost.farm_id:
                raise AppError(
                    status_code=403,
                    code="insufficient_scope",
                    message="Parcel does not belong to this farm.",
                )
        cost.parcel_id = payload.parcel_id

    if "season_id" in payload.model_fields_set:
        if payload.season_id is not None:
            season = db.get(Season, payload.season_id)
            if season is None or season.archived_at is not None:
                raise AppError(status_code=404, code="not_found", message="Season not found.")
            if season.farm_id != cost.farm_id:
                raise AppError(
                    status_code=403,
                    code="insufficient_scope",
                    message="Season does not belong to this farm.",
                )
        cost.season_id = payload.season_id

    if payload.category is not None:
        cost.category = payload.category
    if payload.description is not None:
        cost.description = payload.description.strip()
    if payload.incurred_on is not None:
        cost.incurred_on = payload.incurred_on
    if payload.amount is not None:
        cost.amount = quantize_money(payload.amount)
    if payload.currency_code is not None:
        cost.currency_code = _validate_currency(payload.currency_code)
    if "notes" in payload.model_fields_set:
        cost.notes = payload.notes.strip() if payload.notes else None

    record_audit_event(
        db,
        action="cost_entry.update",
        resource_type="cost_entry",
        actor_user_id=actor.id,
        farm_id=cost.farm_id,
        resource_id=str(cost.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"updated_fields": sorted(payload.model_fields_set)},
    )
    if old_parcel_id is not None:
        mark_season_rollup_stale(db, old_parcel_id, old_season_id)
    if cost.parcel_id is not None and (cost.parcel_id, cost.season_id) != (
        old_parcel_id,
        old_season_id,
    ):
        mark_season_rollup_stale(db, cost.parcel_id, cost.season_id)
    db.commit()
    db.refresh(cost)

    parcel_name = None
    if cost.parcel_id is not None:
        p = db.get(Parcel, cost.parcel_id)
        if p is not None:
            parcel_name = p.name
    return _to_cost_schema(cost, parcel_name=parcel_name)


def archive_cost_entry(
    db: Session,
    *,
    cost: CostEntry,
    actor: User,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ArchiveResourceResponse:
    now_utc = datetime.now(UTC)
    cost.archived_at = now_utc
    record_audit_event(
        db,
        action="cost_entry.archive",
        resource_type="cost_entry",
        actor_user_id=actor.id,
        farm_id=cost.farm_id,
        resource_id=str(cost.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"category": cost.category.value, "amount": str(cost.amount)},
    )
    if cost.parcel_id is not None:
        mark_season_rollup_stale(db, cost.parcel_id, cost.season_id)
    db.commit()
    return ArchiveResourceResponse(id=cost.id, archived=True, archived_at=now_utc)


# ---------------------------------------------------------------------------
# Harvest Records CRUD & PHI Guard
# ---------------------------------------------------------------------------


def _fetch_harvest_list(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID | None,
    season_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> HarvestRecordListResponse:
    base_where = [
        HarvestRecord.farm_id == farm_id,
        HarvestRecord.archived_at.is_(None),
    ]
    if parcel_id is not None:
        base_where.append(HarvestRecord.parcel_id == parcel_id)
    if season_id is not None:
        base_where.append(HarvestRecord.season_id == season_id)

    total = int(
        db.execute(select(func.count()).select_from(HarvestRecord).where(*base_where)).scalar_one()
    )
    rows = db.execute(
        select(HarvestRecord, Parcel.name)
        .join(Parcel, Parcel.id == HarvestRecord.parcel_id)
        .where(*base_where)
        .order_by(HarvestRecord.harvested_at.desc(), HarvestRecord.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    return HarvestRecordListResponse(
        farm_id=farm_id,
        parcel_id=parcel_id,
        items=[_to_harvest_schema(h, parcel_name=p_name) for h, p_name in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def list_parcel_harvests(
    db: Session,
    *,
    parcel: Parcel,
    season_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> HarvestRecordListResponse:
    return _fetch_harvest_list(
        db,
        farm_id=parcel.farm_id,
        parcel_id=parcel.id,
        season_id=season_id,
        limit=limit,
        offset=offset,
    )


def list_farm_harvests(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID | None = None,
    season_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> HarvestRecordListResponse:
    return _fetch_harvest_list(
        db,
        farm_id=farm_id,
        parcel_id=parcel_id,
        season_id=season_id,
        limit=limit,
        offset=offset,
    )


def create_harvest_record(
    db: Session,
    *,
    parcel: Parcel,
    actor: User,
    payload: CreateHarvestRecordRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> HarvestRecordSchema:
    if payload.season_id is not None:
        season = db.get(Season, payload.season_id)
        if season is None or season.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Season not found.")
        if season.farm_id != parcel.farm_id:
            raise AppError(
                status_code=403,
                code="insufficient_scope",
                message="Season does not belong to this farm.",
            )
        if season.parcel_id != parcel.id:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Season does not belong to the target parcel.",
            )

    parcel_area = quantize_qty(Decimal(str(parcel.area_ha)))
    harvested_area = (
        quantize_qty(payload.harvested_area_ha)
        if payload.harvested_area_ha is not None
        else parcel_area
    )
    if harvested_area <= Decimal("0") or harvested_area > parcel_area * Decimal("1.05"):
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="harvested_area_ha must be positive and within 105% of parcel area.",
        )

    if (payload.moisture_pct is None) != (payload.standard_moisture_pct is None):
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Provide both moisture_pct and standard_moisture_pct together for dry-weight adjustment.",
        )

    gross_kg = quantize_money(payload.gross_quantity_kg)
    dry_kg = compute_moisture_adjusted_weight(
        gross_kg,
        payload.moisture_pct,
        payload.standard_moisture_pct,
    )
    effective_kg = dry_kg if dry_kg is not None else gross_kg
    yield_t_ha = quantize_qty((effective_kg / Decimal("1000")) / harvested_area)

    sale_price: Decimal | None = None
    gross_revenue: Decimal | None = None
    currency_code: str | None = None
    if payload.sale_price_per_kg is not None:
        sale_price = quantize_qty(payload.sale_price_per_kg)
        gross_revenue = quantize_money(effective_kg * sale_price)
        currency_code = _validate_currency(payload.currency_code or "USD")
    elif payload.currency_code is not None:
        currency_code = _validate_currency(payload.currency_code)

    # PHI safety check against active parcel applications
    blocking_phi_dates = list(
        db.execute(
            select(ApplicationLog.earliest_safe_harvest_date).where(
                ApplicationLog.parcel_id == parcel.id,
                ApplicationLog.archived_at.is_(None),
                ApplicationLog.earliest_safe_harvest_date.is_not(None),
                ApplicationLog.earliest_safe_harvest_date > payload.harvested_at,
            )
        )
        .scalars()
        .all()
    )
    phi_flag = len(blocking_phi_dates) > 0
    phi_message: str | None = None
    if phi_flag:
        latest_phi_date: date = max(d for d in blocking_phi_dates if d is not None)
        phi_message = (
            f"Harvest date {payload.harvested_at.isoformat()} precedes active Pre-Harvest Interval "
            f"clearance ({latest_phi_date.isoformat()}). Verify physical product labels."
        )

    row = HarvestRecord(
        farm_id=parcel.farm_id,
        parcel_id=parcel.id,
        season_id=payload.season_id,
        harvested_at=payload.harvested_at,
        crop_name=payload.crop_name.strip(),
        harvested_area_ha=harvested_area,
        gross_quantity_kg=gross_kg,
        moisture_pct=payload.moisture_pct,
        standard_moisture_pct=payload.standard_moisture_pct,
        dry_quantity_kg=dry_kg,
        yield_t_ha=yield_t_ha,
        sale_price_per_kg=sale_price,
        gross_revenue=gross_revenue,
        currency_code=currency_code,
        buyer_or_lot_note=payload.buyer_or_lot_note.strip() if payload.buyer_or_lot_note else None,
        phi_warning_flag=phi_flag,
        notes=payload.notes.strip() if payload.notes else None,
        created_by_user_id=actor.id,
    )
    db.add(row)
    db.flush()

    record_audit_event(
        db,
        action="harvest_record.create",
        resource_type="harvest_record",
        actor_user_id=actor.id,
        farm_id=parcel.farm_id,
        resource_id=str(row.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "parcel_id": str(parcel.id),
            "crop_name": row.crop_name,
            "yield_t_ha": str(yield_t_ha),
            "phi_warning_flag": phi_flag,
        },
    )
    mark_season_rollup_stale(db, parcel.id, payload.season_id)
    db.commit()
    db.refresh(row)
    return _to_harvest_schema(row, parcel_name=parcel.name, phi_warning_message=phi_message)


def archive_harvest_record(
    db: Session,
    *,
    harvest: HarvestRecord,
    actor: User,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ArchiveResourceResponse:
    now_utc = datetime.now(UTC)
    harvest.archived_at = now_utc
    record_audit_event(
        db,
        action="harvest_record.archive",
        resource_type="harvest_record",
        actor_user_id=actor.id,
        farm_id=harvest.farm_id,
        resource_id=str(harvest.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"parcel_id": str(harvest.parcel_id), "crop_name": harvest.crop_name},
    )
    mark_season_rollup_stale(db, harvest.parcel_id, harvest.season_id)
    db.commit()
    return ArchiveResourceResponse(id=harvest.id, archived=True, archived_at=now_utc)


# ---------------------------------------------------------------------------
# Farm & Season Economics Summary
# ---------------------------------------------------------------------------


def get_farm_economics_summary(
    db: Session,
    *,
    farm: Farm,
    parcel_id: uuid.UUID | None = None,
    season_id: uuid.UUID | None = None,
    season_year: int | None = None,
) -> FarmEconomicsResponse:
    now_utc = datetime.now(UTC)

    total_area_ha = Decimal("0.0000")
    if parcel_id is not None:
        parcel = db.get(Parcel, parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        if parcel.farm_id != farm.id:
            raise AppError(
                status_code=403,
                code="insufficient_scope",
                message="Parcel does not belong to this farm.",
            )
        total_area_ha = quantize_qty(Decimal(str(parcel.area_ha)))
    else:
        area_rows = list(
            db.execute(
                select(Parcel.area_ha).where(
                    Parcel.farm_id == farm.id,
                    Parcel.archived_at.is_(None),
                )
            )
            .scalars()
            .all()
        )
        total_area_ha = quantize_qty(sum((Decimal(str(a)) for a in area_rows), Decimal("0")))

    if season_id is not None:
        season = db.get(Season, season_id)
        if season is None or season.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Season not found.")
        if season.farm_id != farm.id:
            raise AppError(
                status_code=403,
                code="insufficient_scope",
                message="Season does not belong to this farm.",
            )

    season_ids_for_year: list[uuid.UUID] | None = None
    if season_year is not None:
        season_stmt = select(Season.id).where(
            Season.farm_id == farm.id,
            Season.archived_at.is_(None),
            Season.season_year == season_year,
        )
        if parcel_id is not None:
            season_stmt = season_stmt.where(Season.parcel_id == parcel_id)
        season_ids_for_year = list(db.execute(season_stmt).scalars().all())

    cost_where = [CostEntry.farm_id == farm.id, CostEntry.archived_at.is_(None)]
    harvest_where = [HarvestRecord.farm_id == farm.id, HarvestRecord.archived_at.is_(None)]
    if parcel_id is not None:
        cost_where.append(CostEntry.parcel_id == parcel_id)
        harvest_where.append(HarvestRecord.parcel_id == parcel_id)
    if season_id is not None:
        cost_where.append(CostEntry.season_id == season_id)
        harvest_where.append(HarvestRecord.season_id == season_id)
    if season_ids_for_year is not None:
        if season_ids_for_year:
            cost_where.append(CostEntry.season_id.in_(season_ids_for_year))
            harvest_where.append(HarvestRecord.season_id.in_(season_ids_for_year))
        else:
            # No seasons match that season_year -> empty sets
            cost_rows: list[CostEntry] = []
            harvest_rows: list[HarvestRecord] = []
            return _build_economics_response(
                farm=farm,
                parcel_id=parcel_id,
                season_id=season_id,
                season_year=season_year,
                total_area_ha=total_area_ha,
                cost_rows=cost_rows,
                harvest_rows=harvest_rows,
                now_utc=now_utc,
            )

    cost_rows = list(db.execute(select(CostEntry).where(*cost_where)).scalars().all())
    harvest_rows = list(db.execute(select(HarvestRecord).where(*harvest_where)).scalars().all())

    return _build_economics_response(
        farm=farm,
        parcel_id=parcel_id,
        season_id=season_id,
        season_year=season_year,
        total_area_ha=total_area_ha,
        cost_rows=cost_rows,
        harvest_rows=harvest_rows,
        now_utc=now_utc,
    )


def _build_economics_response(
    *,
    farm: Farm,
    parcel_id: uuid.UUID | None,
    season_id: uuid.UUID | None,
    season_year: int | None,
    total_area_ha: Decimal,
    cost_rows: list[CostEntry],
    harvest_rows: list[HarvestRecord],
    now_utc: datetime,
) -> FarmEconomicsResponse:
    cost_inputs = [
        CostLedgerInput(
            category=c.category.value,
            amount=c.amount,
            currency_code=c.currency_code,
            is_overhead=c.parcel_id is None,
        )
        for c in cost_rows
    ]
    harvest_inputs = [
        HarvestLedgerInput(
            harvested_area_ha=h.harvested_area_ha,
            effective_quantity_kg=h.dry_quantity_kg if h.dry_quantity_kg is not None else h.gross_quantity_kg,
            sale_price_per_kg=h.sale_price_per_kg,
            gross_revenue=h.gross_revenue,
            currency_code=h.currency_code,
        )
        for h in harvest_rows
    ]

    breakdowns = compute_currency_economics_summary(cost_inputs, harvest_inputs, total_area_ha)
    currency_items = [
        CurrencyEconomicsItem(
            currency_code=b.currency_code,
            status="computed" if b.status == "computed" else "insufficient_inputs",
            missing_inputs=b.missing_inputs,
            total_cost=b.total_cost,
            direct_parcel_cost=b.direct_parcel_cost,
            farm_overhead_cost=b.farm_overhead_cost,
            cost_by_category=b.cost_by_category,
            cost_per_ha=b.cost_per_ha,
            total_gross_revenue=b.total_gross_revenue,
            net_margin=b.net_margin,
            margin_per_ha=b.margin_per_ha,
            total_harvested_t=b.total_harvested_t,
            weighted_yield_t_ha=b.weighted_yield_t_ha,
            breakeven_yield_t_ha=b.breakeven_yield_t_ha,
        )
        for b in breakdowns
    ]

    if harvest_rows:
        total_harvested_t = quantize_qty(
            sum(
                (
                    (h.dry_quantity_kg if h.dry_quantity_kg is not None else h.gross_quantity_kg)
                    / Decimal("1000")
                    for h in harvest_rows
                ),
                Decimal("0"),
            )
        )
        total_harvest_area = sum((h.harvested_area_ha for h in harvest_rows), Decimal("0"))
        weighted_yield_t_ha = (
            quantize_qty(total_harvested_t / total_harvest_area)
            if total_harvested_t > Decimal("0") and total_harvest_area > Decimal("0")
            else None
        )
    else:
        total_harvested_t = None
        weighted_yield_t_ha = None

    has_computed = any(c.status == "computed" for c in currency_items)
    overall_status: str = "computed" if has_computed else "insufficient_inputs"

    missing_inputs: list[str] = []
    if not cost_rows:
        missing_inputs.append("cost_entries")
    if not harvest_rows:
        missing_inputs.append("harvest_records")
    for item_c in currency_items:
        for m in item_c.missing_inputs:
            if m not in missing_inputs:
                missing_inputs.append(m)
    if (
        harvest_rows
        and not any(h.sale_price_per_kg is not None for h in harvest_rows)
        and "harvest_records.sale_price_per_kg" not in missing_inputs
    ):
        missing_inputs.append("harvest_records.sale_price_per_kg")

    all_dates: list[datetime] = []
    for cost_row in cost_rows:
        all_dates.append(datetime.combine(cost_row.incurred_on, datetime.min.time(), tzinfo=UTC))
    for harvest_row in harvest_rows:
        all_dates.append(datetime.combine(harvest_row.harvested_at, datetime.min.time(), tzinfo=UTC))

    obs_at: datetime | ObservedTimeRange = (
        ObservedTimeRange(start=min(all_dates), end=max(all_dates))
        if all_dates
        else now_utc
    )
    all_updated = [_ensure_utc(cost_row.updated_at) for cost_row in cost_rows] + [
        _ensure_utc(harvest_row.updated_at) for harvest_row in harvest_rows
    ]
    retrieved_at = max(all_updated) if all_updated else now_utc

    badge = (
        EpistemicBadge.MEASURED
        if overall_status == "computed"
        else EpistemicBadge.INSUFFICIENT_INPUTS
    )

    return FarmEconomicsResponse(
        data=FarmEconomicsData(
            farm_id=farm.id,
            parcel_id=parcel_id,
            season_id=season_id,
            season_year=season_year,
            total_area_ha=total_area_ha,
            status="computed" if overall_status == "computed" else "insufficient_inputs",
            missing_inputs=missing_inputs if overall_status != "computed" else [],
            cost_entries_count=len(cost_rows),
            harvest_records_count=len(harvest_rows),
            total_harvested_t=total_harvested_t,
            weighted_yield_t_ha=weighted_yield_t_ha,
            currencies=currency_items,
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.OBSERVED,
            epistemic_badge=badge,
            source_name="Farm Cost & Harvest Ledger",
            source_identifier=f"farm:{farm.id}:economics",
            source_citation="Operator-recorded cost entries and harvest weight/revenue records.",
            retrieved_at=retrieved_at,
            observed_at=obs_at,
            method_name="Currency-Isolated Decimal Farm Economics Ledger",
            method_version=ECONOMICS_METHOD_VERSION,
            spatial_resolution_m=None,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="ledger_entries",
                value=len(cost_rows) + len(harvest_rows),
                unit="records",
                notes=(
                    "Currencies are strictly separated; missing sale prices prevent margin and breakeven calculation."
                ),
            ),
            assumptions=[
                "All monetary totals use exact Decimal rounding (ROUND_HALF_UP to 0.01).",
                "Multi-currency entries are never summed or FX-converted automatically.",
                (
                    "Parcel-scoped query includes only costs linked to this parcel; "
                    "farm-level overhead costs (parcel_id IS NULL) are excluded from parcel-only margins."
                    if parcel_id is not None
                    else (
                        "Farm-wide summary separates direct_parcel_cost from farm_overhead_cost "
                        "(parcel_id IS NULL) and sums both into total_cost."
                    )
                ),
            ],
            missing_inputs=missing_inputs if overall_status != "computed" else [],
            advisory_boundary_note=ECONOMICS_ADVISORY_NOTE,
        ),
    )
