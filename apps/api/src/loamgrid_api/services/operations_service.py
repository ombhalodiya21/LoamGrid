# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.operations import (
    ActivePhiAlertItem,
    ActiveReiAlertItem,
    ApplicationLogListData,
    ApplicationLogListResponse,
    ApplicationLogResponse,
    ApplicationLogSchema,
    AppliedNutrientsData,
    AppliedNutrientsResponse,
    ArchiveResourceResponse,
    CreateApplicationLogRequest,
    CreateInputCatalogRequest,
    CreateInventoryLotRequest,
    ExpiringLotAlertItem,
    InputCatalogItemSchema,
    InputCatalogListResponse,
    InventoryLotListResponse,
    InventoryLotSchema,
    LowStockLotAlertItem,
    OperationsAlertsSummary,
    UpdateInputCatalogRequest,
    UpdateInventoryLotRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.weather_service import (
    _resolve_target_season,
    recompute_parcel_season_water_balance,
)
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.analytics.stale_hooks import mark_season_rollup_stale
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.infra import JobStatus
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostCategory,
    CostEntry,
    InputCatalogItem,
    InputCategory,
    InventoryLot,
    MeasurementUnit,
    OperationType,
)
from loamgrid_core.models.parcels import Parcel, Season, SeasonStatus
from loamgrid_core.operations.accounting import (
    compute_irrigation_mm,
    quantize_money,
    quantize_qty,
)
from loamgrid_core.operations.safety_intervals import (
    SAFETY_INTERVAL_DISCLAIMER,
    compute_safety_intervals,
)
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintySpec,
)

OPERATIONS_METHOD_VERSION = "farm-operations-v1.0"
OPERATIONS_ADVISORY_NOTE = (
    "Application logs and safety intervals reflect user-entered quantities and product label values; "
    "always verify physical labels, equipment calibration, and local regulations before field entry or harvest."
)


def _safe_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _map_cost_category(
    operation_type: OperationType,
    input_category: InputCategory | None,
) -> CostCategory:
    if input_category == InputCategory.SEED:
        return CostCategory.SEED
    if input_category == InputCategory.FERTILIZER:
        return CostCategory.FERTILIZER
    if input_category == InputCategory.CROP_PROTECTION:
        return CostCategory.CROP_PROTECTION
    if input_category == InputCategory.IRRIGATION_WATER:
        return CostCategory.IRRIGATION
    if input_category == InputCategory.FUEL_ENERGY:
        return CostCategory.FUEL

    mapping: dict[OperationType, CostCategory] = {
        OperationType.FERTILIZATION: CostCategory.FERTILIZER,
        OperationType.SPRAYING: CostCategory.CROP_PROTECTION,
        OperationType.IRRIGATION: CostCategory.IRRIGATION,
        OperationType.SEEDING: CostCategory.SEED,
        OperationType.TILLAGE: CostCategory.MACHINERY,
        OperationType.AMENDMENT: CostCategory.FERTILIZER,
        OperationType.OTHER: CostCategory.OTHER,
    }
    return mapping.get(operation_type, CostCategory.OTHER)


def _to_catalog_schema(item: InputCatalogItem) -> InputCatalogItemSchema:
    return InputCatalogItemSchema(
        id=item.id,
        farm_id=item.farm_id,
        name=item.name,
        category=item.category,
        brand=item.brand,
        active_ingredient=item.active_ingredient,
        unit=item.unit,
        n_pct=item.n_pct,
        p2o5_pct=item.p2o5_pct,
        k2o_pct=item.k2o_pct,
        phi_days=item.phi_days,
        rei_hours=item.rei_hours,
        notes=item.notes,
        created_by_user_id=item.created_by_user_id,
        created_at=_ensure_utc(item.created_at),
        updated_at=_ensure_utc(item.updated_at),
    )


def _to_lot_schema(lot: InventoryLot, item: InputCatalogItem) -> InventoryLotSchema:
    return InventoryLotSchema(
        id=lot.id,
        farm_id=lot.farm_id,
        input_item_id=lot.input_item_id,
        input_item_name=item.name,
        input_item_category=item.category,
        input_item_unit=item.unit,
        batch_code=lot.batch_code,
        supplier_name=lot.supplier_name,
        quantity_initial=lot.quantity_initial,
        quantity_remaining=lot.quantity_remaining,
        unit_cost=lot.unit_cost,
        currency_code=lot.currency_code,
        purchased_at=lot.purchased_at,
        expires_at=lot.expires_at,
        notes=lot.notes,
        created_by_user_id=lot.created_by_user_id,
        created_at=_ensure_utc(lot.created_at),
        updated_at=_ensure_utc(lot.updated_at),
    )


def _to_application_schema(
    row: ApplicationLog,
    *,
    parcel_name: str | None = None,
    input_item_name: str | None = None,
    inventory_batch_code: str | None = None,
    auto_cost_entry_id: uuid.UUID | None = None,
) -> ApplicationLogSchema:
    has_safety = row.earliest_safe_harvest_date is not None or row.earliest_reentry_at is not None
    return ApplicationLogSchema(
        id=row.id,
        farm_id=row.farm_id,
        parcel_id=row.parcel_id,
        parcel_name=parcel_name,
        season_id=row.season_id,
        operation_type=row.operation_type,
        input_item_id=row.input_item_id,
        input_item_name=input_item_name,
        inventory_lot_id=row.inventory_lot_id,
        inventory_batch_code=inventory_batch_code,
        applied_at=_ensure_utc(row.applied_at),
        applied_local_date=row.applied_local_date,
        quantity_total=row.quantity_total,
        unit=row.unit,
        area_treated_ha=row.area_treated_ha,
        rate_per_ha=row.rate_per_ha,
        irrigation_mm=row.irrigation_mm,
        earliest_safe_harvest_date=row.earliest_safe_harvest_date,
        earliest_reentry_at=(
            _ensure_utc(row.earliest_reentry_at) if row.earliest_reentry_at is not None else None
        ),
        safety_interval_disclaimer=SAFETY_INTERVAL_DISCLAIMER if has_safety else None,
        lot_deducted_quantity=row.lot_deducted_quantity,
        auto_cost_entry_id=auto_cost_entry_id,
        weather_snapshot_note=row.weather_snapshot_note,
        notes=row.notes,
        created_by_user_id=row.created_by_user_id,
        created_at=_ensure_utc(row.created_at),
        updated_at=_ensure_utc(row.updated_at),
    )


def _application_provenance(
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID | None,
    rows: list[ApplicationLog],
    method_name: str,
    method_version: str = OPERATIONS_METHOD_VERSION,
    extra_assumptions: list[str] | None = None,
) -> ProvenanceEnvelope:
    now_utc = datetime.now(UTC)
    if rows:
        obs_start = min(_ensure_utc(r.applied_at) for r in rows)
        obs_end = max(_ensure_utc(r.applied_at) for r in rows)
        obs_at: datetime | ObservedTimeRange = (
            obs_start if obs_start == obs_end else ObservedTimeRange(start=obs_start, end=obs_end)
        )
        retrieved_at = max(_ensure_utc(r.updated_at) for r in rows)
    else:
        obs_at = now_utc
        retrieved_at = now_utc

    assumptions = [
        "Irrigation depth conversion assumes uniform application across area_treated_ha (1 mm * 1 ha = 10 m3).",
        "Safety intervals (PHI/REI) reflect user-entered product catalog values.",
    ]
    if extra_assumptions:
        assumptions.extend(extra_assumptions)

    scope = f"parcel:{parcel_id}" if parcel_id is not None else f"farm:{farm_id}"
    return ProvenanceEnvelope(
        data_kind=DataKind.OBSERVED,
        epistemic_badge=EpistemicBadge.MEASURED,
        source_name="Farm Field Operations Ledger",
        source_identifier=f"{scope}:applications",
        source_citation="Operator-recorded field applications and label interval snapshots.",
        retrieved_at=retrieved_at,
        observed_at=obs_at,
        method_name=method_name,
        method_version=method_version,
        spatial_resolution_m=None,
        resampling_method=None,
        uncertainty=UncertaintySpec(
            metric="record_count",
            value=len(rows),
            unit="records",
            notes="Exact Decimal arithmetic applied to unit rates, inventory drawdowns, and irrigation mm.",
        ),
        assumptions=assumptions,
        missing_inputs=[],
        advisory_boundary_note=OPERATIONS_ADVISORY_NOTE,
    )


# ---------------------------------------------------------------------------
# Input Catalog CRUD
# ---------------------------------------------------------------------------


def list_catalog_items(
    db: Session,
    *,
    farm_id: uuid.UUID,
    category: InputCategory | None = None,
    limit: int = 50,
    offset: int = 0,
) -> InputCatalogListResponse:
    base_where = [
        InputCatalogItem.farm_id == farm_id,
        InputCatalogItem.archived_at.is_(None),
    ]
    if category is not None:
        base_where.append(InputCatalogItem.category == category)

    total = int(
        db.execute(select(func.count()).select_from(InputCatalogItem).where(*base_where)).scalar_one()
    )
    rows = list(
        db.execute(
            select(InputCatalogItem)
            .where(*base_where)
            .order_by(InputCatalogItem.name.asc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return InputCatalogListResponse(
        farm_id=farm_id,
        items=[_to_catalog_schema(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def create_catalog_item(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: CreateInputCatalogRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> InputCatalogItemSchema:
    clean_name = payload.name.strip()
    existing = db.execute(
        select(InputCatalogItem).where(
            InputCatalogItem.farm_id == farm.id,
            InputCatalogItem.archived_at.is_(None),
            func.lower(InputCatalogItem.name) == clean_name.lower(),
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="An active catalog input with this name already exists for this farm.",
        )

    item = InputCatalogItem(
        farm_id=farm.id,
        name=clean_name,
        category=payload.category,
        brand=payload.brand.strip() if payload.brand else None,
        active_ingredient=payload.active_ingredient.strip() if payload.active_ingredient else None,
        unit=payload.unit,
        n_pct=payload.n_pct,
        p2o5_pct=payload.p2o5_pct,
        k2o_pct=payload.k2o_pct,
        phi_days=payload.phi_days,
        rei_hours=payload.rei_hours,
        notes=payload.notes.strip() if payload.notes else None,
        created_by_user_id=actor.id,
    )
    db.add(item)
    db.flush()

    record_audit_event(
        db,
        action="input_catalog.create",
        resource_type="input_catalog",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(item.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"name": item.name, "category": item.category.value, "unit": item.unit.value},
    )
    db.commit()
    db.refresh(item)
    return _to_catalog_schema(item)


def update_catalog_item(
    db: Session,
    *,
    item: InputCatalogItem,
    actor: User,
    payload: UpdateInputCatalogRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> InputCatalogItemSchema:
    if payload.name is not None:
        clean_name = payload.name.strip()
        dup = db.execute(
            select(InputCatalogItem).where(
                InputCatalogItem.farm_id == item.farm_id,
                InputCatalogItem.archived_at.is_(None),
                InputCatalogItem.id != item.id,
                func.lower(InputCatalogItem.name) == clean_name.lower(),
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AppError(
                status_code=409,
                code="duplicate_or_state_conflict",
                message="An active catalog input with this name already exists for this farm.",
            )
        item.name = clean_name

    if payload.unit is not None and payload.unit != item.unit:
        active_lot_count = int(
            db.execute(
                select(func.count())
                .select_from(InventoryLot)
                .where(
                    InventoryLot.input_item_id == item.id,
                    InventoryLot.archived_at.is_(None),
                )
            ).scalar_one()
        )
        if active_lot_count > 0:
            raise AppError(
                status_code=409,
                code="duplicate_or_state_conflict",
                message="Cannot change canonical unit while active inventory lots reference this input.",
            )
        item.unit = payload.unit

    if payload.category is not None:
        item.category = payload.category
    if "brand" in payload.model_fields_set:
        item.brand = payload.brand.strip() if payload.brand else None
    if "active_ingredient" in payload.model_fields_set:
        item.active_ingredient = (
            payload.active_ingredient.strip() if payload.active_ingredient else None
        )
    if "n_pct" in payload.model_fields_set:
        item.n_pct = payload.n_pct
    if "p2o5_pct" in payload.model_fields_set:
        item.p2o5_pct = payload.p2o5_pct
    if "k2o_pct" in payload.model_fields_set:
        item.k2o_pct = payload.k2o_pct
    if "phi_days" in payload.model_fields_set:
        item.phi_days = payload.phi_days
    if "rei_hours" in payload.model_fields_set:
        item.rei_hours = payload.rei_hours
    if "notes" in payload.model_fields_set:
        item.notes = payload.notes.strip() if payload.notes else None

    record_audit_event(
        db,
        action="input_catalog.update",
        resource_type="input_catalog",
        actor_user_id=actor.id,
        farm_id=item.farm_id,
        resource_id=str(item.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"updated_fields": sorted(payload.model_fields_set)},
    )
    db.commit()
    db.refresh(item)
    return _to_catalog_schema(item)


def archive_catalog_item(
    db: Session,
    *,
    item: InputCatalogItem,
    actor: User,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ArchiveResourceResponse:
    now_utc = datetime.now(UTC)
    item.archived_at = now_utc
    record_audit_event(
        db,
        action="input_catalog.archive",
        resource_type="input_catalog",
        actor_user_id=actor.id,
        farm_id=item.farm_id,
        resource_id=str(item.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"name": item.name},
    )
    db.commit()
    return ArchiveResourceResponse(id=item.id, archived=True, archived_at=now_utc)


# ---------------------------------------------------------------------------
# Inventory Lots CRUD
# ---------------------------------------------------------------------------


def list_inventory_lots(
    db: Session,
    *,
    farm_id: uuid.UUID,
    input_item_id: uuid.UUID | None = None,
    include_empty: bool = True,
    limit: int = 50,
    offset: int = 0,
) -> InventoryLotListResponse:
    base_where = [
        InventoryLot.farm_id == farm_id,
        InventoryLot.archived_at.is_(None),
    ]
    if input_item_id is not None:
        base_where.append(InventoryLot.input_item_id == input_item_id)
    if not include_empty:
        base_where.append(InventoryLot.quantity_remaining > Decimal("0"))

    total = int(
        db.execute(select(func.count()).select_from(InventoryLot).where(*base_where)).scalar_one()
    )
    rows = db.execute(
        select(InventoryLot, InputCatalogItem)
        .join(InputCatalogItem, InputCatalogItem.id == InventoryLot.input_item_id)
        .where(*base_where)
        .order_by(InventoryLot.purchased_at.desc(), InventoryLot.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    return InventoryLotListResponse(
        farm_id=farm_id,
        items=[_to_lot_schema(lot, item) for lot, item in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def create_inventory_lot(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: CreateInventoryLotRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> InventoryLotSchema:
    item = db.get(InputCatalogItem, payload.input_item_id)
    if item is None or item.archived_at is not None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Input catalog item not found.",
        )
    if item.farm_id != farm.id:
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="Input catalog item does not belong to this farm.",
        )

    qty_init = quantize_qty(payload.quantity_initial)
    if qty_init <= Decimal("0"):
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="quantity_initial must be positive.",
        )
    unit_cost = quantize_qty(payload.unit_cost) if payload.unit_cost is not None else None
    currency_code = payload.currency_code.strip().upper()
    if len(currency_code) != 3 or not currency_code.isalpha():
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="currency_code must be a 3-letter ISO currency code.",
        )

    lot = InventoryLot(
        farm_id=farm.id,
        input_item_id=item.id,
        batch_code=payload.batch_code.strip(),
        supplier_name=payload.supplier_name.strip() if payload.supplier_name else None,
        quantity_initial=qty_init,
        quantity_remaining=qty_init,
        unit_cost=unit_cost,
        currency_code=currency_code,
        purchased_at=payload.purchased_at,
        expires_at=payload.expires_at,
        notes=payload.notes.strip() if payload.notes else None,
        created_by_user_id=actor.id,
    )
    db.add(lot)
    db.flush()

    record_audit_event(
        db,
        action="inventory_lot.create",
        resource_type="inventory_lot",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(lot.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "input_item_id": str(item.id),
            "batch_code": lot.batch_code,
            "quantity_initial": str(qty_init),
            "currency_code": currency_code,
        },
    )
    db.commit()
    db.refresh(lot)
    return _to_lot_schema(lot, item)


def update_inventory_lot(
    db: Session,
    *,
    lot: InventoryLot,
    item: InputCatalogItem,
    actor: User,
    payload: UpdateInventoryLotRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> InventoryLotSchema:
    locked_lot = (
        db.execute(
            select(InventoryLot)
            .where(InventoryLot.id == lot.id)
            .with_for_update()
        )
        .scalars()
        .first()
    )
    if locked_lot is None or locked_lot.archived_at is not None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Inventory lot not found.",
        )

    already_used = quantize_qty(locked_lot.quantity_initial - locked_lot.quantity_remaining)
    if payload.quantity_initial is not None:
        new_initial = quantize_qty(payload.quantity_initial)
        if new_initial <= Decimal("0"):
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="quantity_initial must be positive.",
            )
        if new_initial < already_used:
            raise AppError(
                status_code=409,
                code="duplicate_or_state_conflict",
                message=(
                    f"Cannot reduce quantity_initial ({new_initial}) below already consumed "
                    f"quantity ({already_used})."
                ),
                details={
                    "reason": "quantity_below_consumed",
                    "already_used": str(already_used),
                },
            )
        locked_lot.quantity_initial = new_initial
        locked_lot.quantity_remaining = quantize_qty(new_initial - already_used)

    if payload.batch_code is not None:
        locked_lot.batch_code = payload.batch_code.strip()
    if "supplier_name" in payload.model_fields_set:
        locked_lot.supplier_name = payload.supplier_name.strip() if payload.supplier_name else None
    if payload.quantity_remaining is not None:
        q_rem = quantize_qty(payload.quantity_remaining)
        if q_rem < Decimal("0") or q_rem > locked_lot.quantity_initial:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="quantity_remaining must be between 0 and quantity_initial.",
            )
        locked_lot.quantity_remaining = q_rem
    if "unit_cost" in payload.model_fields_set:
        locked_lot.unit_cost = quantize_qty(payload.unit_cost) if payload.unit_cost is not None else None
    if payload.currency_code is not None:
        code = payload.currency_code.strip().upper()
        if len(code) != 3 or not code.isalpha():
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="currency_code must be a 3-letter ISO currency code.",
            )
        locked_lot.currency_code = code
    if payload.purchased_at is not None:
        locked_lot.purchased_at = payload.purchased_at
    if "expires_at" in payload.model_fields_set:
        locked_lot.expires_at = payload.expires_at
    if "notes" in payload.model_fields_set:
        locked_lot.notes = payload.notes.strip() if payload.notes else None

    record_audit_event(
        db,
        action="inventory_lot.update",
        resource_type="inventory_lot",
        actor_user_id=actor.id,
        farm_id=locked_lot.farm_id,
        resource_id=str(locked_lot.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"updated_fields": sorted(payload.model_fields_set)},
    )
    db.commit()
    db.refresh(locked_lot)
    return _to_lot_schema(locked_lot, item)


def archive_inventory_lot(
    db: Session,
    *,
    lot: InventoryLot,
    actor: User,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ArchiveResourceResponse:
    now_utc = datetime.now(UTC)
    lot.archived_at = now_utc
    record_audit_event(
        db,
        action="inventory_lot.archive",
        resource_type="inventory_lot",
        actor_user_id=actor.id,
        farm_id=lot.farm_id,
        resource_id=str(lot.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"batch_code": lot.batch_code},
    )
    db.commit()
    return ArchiveResourceResponse(id=lot.id, archived=True, archived_at=now_utc)


# ---------------------------------------------------------------------------
# Application Logs, Row-Locked Inventory Drawdown & Live Irrigation Bridge
# ---------------------------------------------------------------------------


def _fetch_application_list(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID | None,
    season_id: uuid.UUID | None,
    operation_type: OperationType | None,
    limit: int,
    offset: int,
) -> ApplicationLogListResponse:
    base_where = [
        ApplicationLog.farm_id == farm_id,
        ApplicationLog.archived_at.is_(None),
    ]
    if parcel_id is not None:
        base_where.append(ApplicationLog.parcel_id == parcel_id)
    if season_id is not None:
        base_where.append(ApplicationLog.season_id == season_id)
    if operation_type is not None:
        base_where.append(ApplicationLog.operation_type == operation_type)

    total = int(
        db.execute(
            select(func.count()).select_from(ApplicationLog).where(*base_where)
        ).scalar_one()
    )
    rows = db.execute(
        select(
            ApplicationLog,
            Parcel.name,
            InputCatalogItem.name,
            InventoryLot.batch_code,
        )
        .join(Parcel, Parcel.id == ApplicationLog.parcel_id)
        .outerjoin(InputCatalogItem, InputCatalogItem.id == ApplicationLog.input_item_id)
        .outerjoin(InventoryLot, InventoryLot.id == ApplicationLog.inventory_lot_id)
        .where(*base_where)
        .order_by(ApplicationLog.applied_at.desc(), ApplicationLog.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    app_ids = [r[0].id for r in rows]
    auto_cost_by_app: dict[uuid.UUID, uuid.UUID] = {}
    if app_ids:
        cost_rows = db.execute(
            select(CostEntry.application_log_id, CostEntry.id).where(
                CostEntry.application_log_id.in_(app_ids),
                CostEntry.auto_generated.is_(True),
                CostEntry.archived_at.is_(None),
            )
        ).all()
        for app_id, cost_id in cost_rows:
            if app_id is not None:
                auto_cost_by_app[app_id] = cost_id

    items = [
        _to_application_schema(
            app_row,
            parcel_name=p_name,
            input_item_name=i_name,
            inventory_batch_code=b_code,
            auto_cost_entry_id=auto_cost_by_app.get(app_row.id),
        )
        for app_row, p_name, i_name, b_code in rows
    ]
    app_models = [r[0] for r in rows]
    alerts = get_farm_operations_alerts(db, farm_id=farm_id, parcel_id=parcel_id)
    return ApplicationLogListResponse(
        data=ApplicationLogListData(
            farm_id=farm_id,
            parcel_id=parcel_id,
            items=items,
            alerts=alerts,
            total=total,
            limit=limit,
            offset=offset,
        ),
        provenance=_application_provenance(
            farm_id=farm_id,
            parcel_id=parcel_id,
            rows=app_models,
            method_name="Parcel & farm agronomic application journal",
        ),
    )


def list_parcel_applications(
    db: Session,
    *,
    parcel: Parcel,
    season_id: uuid.UUID | None = None,
    operation_type: OperationType | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ApplicationLogListResponse:
    return _fetch_application_list(
        db,
        farm_id=parcel.farm_id,
        parcel_id=parcel.id,
        season_id=season_id,
        operation_type=operation_type,
        limit=limit,
        offset=offset,
    )


def list_farm_applications(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID | None = None,
    season_id: uuid.UUID | None = None,
    operation_type: OperationType | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ApplicationLogListResponse:
    return _fetch_application_list(
        db,
        farm_id=farm_id,
        parcel_id=parcel_id,
        season_id=season_id,
        operation_type=operation_type,
        limit=limit,
        offset=offset,
    )


def create_application_log(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: CreateApplicationLogRequest,
    dispatcher: JobDispatcher | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ApplicationLogResponse:
    applied_utc = _ensure_utc(payload.applied_at)
    tz = _safe_zoneinfo(farm.timezone)
    applied_local_date = applied_utc.astimezone(tz).date()

    # Validate season ownership if provided
    season: Season | None = None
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

    # Validate treated area against parcel area (+5% tolerance)
    parcel_area = quantize_qty(Decimal(str(parcel.area_ha)))
    area_treated = (
        quantize_qty(payload.area_treated_ha)
        if payload.area_treated_ha is not None
        else parcel_area
    )
    max_allowed_area = parcel_area * Decimal("1.05")
    if area_treated <= Decimal("0") or area_treated > max_allowed_area:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="area_treated_ha must be positive and within 105% of parcel area.",
        )

    # Validate catalog item ownership if supplied
    input_item: InputCatalogItem | None = None
    if payload.input_item_id is not None:
        input_item = db.get(InputCatalogItem, payload.input_item_id)
        if input_item is None or input_item.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Input catalog item not found.",
            )
        if input_item.farm_id != parcel.farm_id:
            raise AppError(
                status_code=403,
                code="insufficient_scope",
                message="Input catalog item does not belong to this farm.",
            )

    # Row-locked inventory lot drawdown when inventory_lot_id is supplied
    lot: InventoryLot | None = None
    lot_deducted = Decimal("0.0000")
    effective_unit: MeasurementUnit | None = payload.unit
    qty_total = quantize_qty(payload.quantity_total) if payload.quantity_total is not None else None

    if payload.inventory_lot_id is not None:
        lot = (
            db.execute(
                select(InventoryLot)
                .where(InventoryLot.id == payload.inventory_lot_id)
                .with_for_update()
            )
            .scalars()
            .first()
        )
        if lot is None or lot.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Inventory lot not found.",
            )
        if lot.farm_id != parcel.farm_id:
            raise AppError(
                status_code=403,
                code="insufficient_scope",
                message="Inventory lot does not belong to this farm.",
            )
        if input_item is not None and lot.input_item_id != input_item.id:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="inventory_lot_id does not match the specified input_item_id.",
            )
        if input_item is None:
            input_item = db.get(InputCatalogItem, lot.input_item_id)
            if input_item is None or input_item.archived_at is not None:
                raise AppError(
                    status_code=404,
                    code="not_found",
                    message="Input catalog item for inventory lot not found.",
                )

        if qty_total is None or qty_total <= Decimal("0"):
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="quantity_total must be positive when drawing from an inventory lot.",
            )

        if effective_unit is None:
            effective_unit = input_item.unit
        elif effective_unit != input_item.unit:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=(
                    f"Unit mismatch: inventory lot uses '{input_item.unit.value}', "
                    f"received '{effective_unit.value}'."
                ),
            )

        if lot.quantity_remaining < qty_total:
            raise AppError(
                status_code=409,
                code="insufficient_inventory",
                message=(
                    f"Insufficient stock in lot {lot.batch_code}: "
                    f"{lot.quantity_remaining} {input_item.unit.value} remaining, "
                    f"requested {qty_total} {input_item.unit.value}."
                ),
            )

        lot.quantity_remaining = quantize_qty(lot.quantity_remaining - qty_total)
        lot_deducted = qty_total

    # Rate per hectare & irrigation mm conversion
    rate_per_ha = quantize_qty(qty_total / area_treated) if qty_total is not None else None
    irrigation_mm: Decimal | None = None
    if payload.operation_type == OperationType.IRRIGATION:
        if qty_total is None or effective_unit is None:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Irrigation operations require quantity_total and unit ('mm', 'm3', or 'l').",
            )
        try:
            irrigation_mm = compute_irrigation_mm(qty_total, effective_unit.value, area_treated)
        except ValueError as exc:
            raise AppError(status_code=422, code="invalid_input", message=str(exc)) from exc

    # Label PHI / REI interval snapshots
    safety = compute_safety_intervals(
        applied_utc,
        applied_local_date,
        input_item.phi_days if input_item is not None else None,
        input_item.rei_hours if input_item is not None else None,
    )

    app_log = ApplicationLog(
        farm_id=parcel.farm_id,
        parcel_id=parcel.id,
        season_id=season.id if season is not None else None,
        operation_type=payload.operation_type,
        input_item_id=input_item.id if input_item is not None else None,
        inventory_lot_id=lot.id if lot is not None else None,
        applied_at=applied_utc,
        applied_local_date=applied_local_date,
        quantity_total=qty_total,
        unit=effective_unit,
        area_treated_ha=area_treated,
        rate_per_ha=rate_per_ha,
        irrigation_mm=irrigation_mm,
        earliest_safe_harvest_date=safety.earliest_safe_harvest_date,
        earliest_reentry_at=safety.earliest_reentry_at,
        lot_deducted_quantity=lot_deducted,
        weather_snapshot_note=(
            payload.weather_snapshot_note.strip() if payload.weather_snapshot_note else None
        ),
        notes=payload.notes.strip() if payload.notes else None,
        created_by_user_id=actor.id,
    )
    db.add(app_log)
    db.flush()

    # Auto-generated CostEntry on priced lot drawdown
    auto_cost_entry_id: uuid.UUID | None = None
    if (
        payload.auto_record_cost
        and lot is not None
        and lot.unit_cost is not None
        and qty_total is not None
    ):
        auto_amount = quantize_money(qty_total * lot.unit_cost)
        cost_desc = (
            f"{input_item.name if input_item else 'Input'} ({lot.batch_code}) — {parcel.name}"
        )[:200]
        cost_entry = CostEntry(
            farm_id=parcel.farm_id,
            parcel_id=parcel.id,
            season_id=season.id if season is not None else None,
            application_log_id=app_log.id,
            category=_map_cost_category(
                payload.operation_type,
                input_item.category if input_item is not None else None,
            ),
            description=cost_desc,
            incurred_on=applied_local_date,
            amount=auto_amount,
            currency_code=lot.currency_code,
            auto_generated=True,
            notes="Auto-generated from inventory lot application drawdown.",
            created_by_user_id=actor.id,
        )
        db.add(cost_entry)
        db.flush()
        auto_cost_entry_id = cost_entry.id

    # Live Phase 8.5 FAO-56 water balance bridge on irrigation applications
    if payload.operation_type == OperationType.IRRIGATION:
        target_season = season
        if target_season is None:
            target_season, _ = _resolve_target_season(db, parcel_id=parcel.id, season_id=None)
        if target_season is not None:
            recompute_parcel_season_water_balance(
                db,
                parcel=parcel,
                farm=farm,
                season=target_season,
                commit=False,
            )

    record_audit_event(
        db,
        action="application_log.create",
        resource_type="application_log",
        actor_user_id=actor.id,
        farm_id=parcel.farm_id,
        resource_id=str(app_log.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "parcel_id": str(parcel.id),
            "operation_type": app_log.operation_type.value,
            "lot_deducted_quantity": str(lot_deducted),
            "irrigation_mm": str(irrigation_mm) if irrigation_mm is not None else None,
            "auto_cost_entry_id": str(auto_cost_entry_id) if auto_cost_entry_id else None,
        },
    )
    should_eval_advisories = safety.earliest_safe_harvest_date is not None
    eval_parcel_id: str | None = str(parcel.id)
    if (
        lot is not None
        and lot.quantity_initial > Decimal("0")
        and (lot.quantity_remaining / lot.quantity_initial) <= Decimal("0.15")
    ):
        should_eval_advisories = True
        eval_parcel_id = None

    mark_season_rollup_stale(db, parcel.id, season.id if season is not None else None)
    db.commit()
    db.refresh(app_log)

    if should_eval_advisories:
        try:
            job_dispatcher = dispatcher or JobDispatcher()
            eval_job, existed = job_dispatcher.enqueue_unique(
                db,
                job_type="advisories.evaluate_farm",
                dedupe_key=f"advisories:{parcel.farm_id}:eval",
                payload={"farm_id": str(parcel.farm_id), "parcel_id": eval_parcel_id},
                farm_id=parcel.farm_id,
                resource_type="parcel" if eval_parcel_id is not None else "farm",
                resource_id=parcel.id if eval_parcel_id is not None else parcel.farm_id,
                triggered_by_user_id=actor.id,
                stage_label="queued",
            )
            if (
                existed
                and eval_parcel_id is None
                and eval_job.status == JobStatus.QUEUED
                and eval_job.payload.get("parcel_id") is not None
            ):
                eval_job.payload = {"farm_id": str(parcel.farm_id), "parcel_id": None}
                eval_job.resource_type = "farm"
                eval_job.resource_id = parcel.farm_id
            db.commit()
            job_dispatcher.dispatch_after_commit(eval_job)
        except Exception:  # noqa: BLE001
            db.rollback()

    schema = _to_application_schema(
        app_log,
        parcel_name=parcel.name,
        input_item_name=input_item.name if input_item is not None else None,
        inventory_batch_code=lot.batch_code if lot is not None else None,
        auto_cost_entry_id=auto_cost_entry_id,
    )
    return ApplicationLogResponse(
        data=schema,
        provenance=_application_provenance(
            farm_id=parcel.farm_id,
            parcel_id=parcel.id,
            rows=[app_log],
            method_name="Parcel application logging, lot drawdown, and irrigation depth conversion",
        ),
    )


def archive_application_log(
    db: Session,
    *,
    app_log: ApplicationLog,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ArchiveResourceResponse:
    now_utc = datetime.now(UTC)

    # Acquire row locks in consistent order: inventory_lots -> application_logs
    lot: InventoryLot | None = None
    if app_log.inventory_lot_id is not None:
        lot = (
            db.execute(
                select(InventoryLot)
                .where(InventoryLot.id == app_log.inventory_lot_id)
                .with_for_update()
            )
            .scalars()
            .first()
        )

    locked_app = (
        db.execute(
            select(ApplicationLog)
            .where(ApplicationLog.id == app_log.id)
            .with_for_update()
        )
        .scalars()
        .first()
    )
    if locked_app is None or locked_app.archived_at is not None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Application log not found.",
        )

    locked_app.archived_at = now_utc

    restored_qty = Decimal("0.0000")
    if locked_app.lot_deducted_quantity > Decimal("0") and lot is not None:
        lot.quantity_remaining = min(
            lot.quantity_initial,
            quantize_qty(lot.quantity_remaining + locked_app.lot_deducted_quantity),
        )
        restored_qty = locked_app.lot_deducted_quantity

    linked_auto_costs = list(
        db.execute(
            select(CostEntry).where(
                CostEntry.application_log_id == locked_app.id,
                CostEntry.auto_generated.is_(True),
                CostEntry.archived_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    for cost_row in linked_auto_costs:
        cost_row.archived_at = now_utc

    db.flush()

    if locked_app.operation_type == OperationType.IRRIGATION:
        target_season: Season | None = None
        if locked_app.season_id is not None:
            candidate = db.get(Season, locked_app.season_id)
            if candidate is not None and candidate.archived_at is None:
                target_season = candidate
        if target_season is None:
            target_season, _ = _resolve_target_season(db, parcel_id=parcel.id, season_id=None)
        if target_season is not None:
            recompute_parcel_season_water_balance(
                db,
                parcel=parcel,
                farm=farm,
                season=target_season,
                commit=False,
            )

    record_audit_event(
        db,
        action="application_log.archive",
        resource_type="application_log",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(locked_app.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "parcel_id": str(parcel.id),
            "restored_lot_quantity": str(restored_qty),
            "archived_auto_costs": len(linked_auto_costs),
        },
    )
    mark_season_rollup_stale(db, parcel.id, locked_app.season_id)
    db.commit()
    return ArchiveResourceResponse(id=locked_app.id, archived=True, archived_at=now_utc)


# ---------------------------------------------------------------------------
# Pre-Phase-14 Active Operations Safety & Inventory Alerts Summary
# ---------------------------------------------------------------------------


def get_farm_operations_alerts(
    db: Session,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID | None = None,
) -> OperationsAlertsSummary:
    """Summarize active PHI/REI windows and low-stock or soon-expiring inventory lots."""
    farm = db.get(Farm, farm_id)
    tz = _safe_zoneinfo(farm.timezone if farm is not None else "UTC")
    now_utc = datetime.now(UTC)
    farm_today = now_utc.astimezone(tz).date()

    phi_where = [
        ApplicationLog.farm_id == farm_id,
        ApplicationLog.archived_at.is_(None),
        ApplicationLog.earliest_safe_harvest_date.is_not(None),
        ApplicationLog.earliest_safe_harvest_date >= farm_today,
    ]
    rei_where = [
        ApplicationLog.farm_id == farm_id,
        ApplicationLog.archived_at.is_(None),
        ApplicationLog.earliest_reentry_at.is_not(None),
        ApplicationLog.earliest_reentry_at > now_utc,
    ]
    if parcel_id is not None:
        phi_where.append(ApplicationLog.parcel_id == parcel_id)
        rei_where.append(ApplicationLog.parcel_id == parcel_id)

    phi_rows = db.execute(
        select(ApplicationLog, Parcel.name, InputCatalogItem.name)
        .join(Parcel, Parcel.id == ApplicationLog.parcel_id)
        .outerjoin(InputCatalogItem, InputCatalogItem.id == ApplicationLog.input_item_id)
        .where(*phi_where)
        .order_by(ApplicationLog.earliest_safe_harvest_date.asc())
    ).all()

    active_phi: list[ActivePhiAlertItem] = []
    for app_row, p_name, item_name in phi_rows:
        if app_row.earliest_safe_harvest_date is None:
            continue
        active_phi.append(
            ActivePhiAlertItem(
                application_id=app_row.id,
                parcel_id=app_row.parcel_id,
                parcel_name=p_name,
                input_item_name=item_name,
                earliest_safe_harvest_date=app_row.earliest_safe_harvest_date,
                days_remaining=(app_row.earliest_safe_harvest_date - farm_today).days,
            )
        )

    rei_rows = db.execute(
        select(ApplicationLog, Parcel.name, InputCatalogItem.name)
        .join(Parcel, Parcel.id == ApplicationLog.parcel_id)
        .outerjoin(InputCatalogItem, InputCatalogItem.id == ApplicationLog.input_item_id)
        .where(*rei_where)
        .order_by(ApplicationLog.earliest_reentry_at.asc())
    ).all()

    active_rei: list[ActiveReiAlertItem] = []
    for app_row, p_name, item_name in rei_rows:
        if app_row.earliest_reentry_at is None:
            continue
        active_rei.append(
            ActiveReiAlertItem(
                application_id=app_row.id,
                parcel_id=app_row.parcel_id,
                parcel_name=p_name,
                input_item_name=item_name,
                earliest_reentry_at=_ensure_utc(app_row.earliest_reentry_at),
            )
        )

    lot_rows = db.execute(
        select(InventoryLot, InputCatalogItem)
        .join(InputCatalogItem, InputCatalogItem.id == InventoryLot.input_item_id)
        .where(
            InventoryLot.farm_id == farm_id,
            InventoryLot.archived_at.is_(None),
            InventoryLot.quantity_remaining > Decimal("0"),
        )
        .order_by(InventoryLot.purchased_at.asc())
    ).all()

    low_stock_lots: list[LowStockLotAlertItem] = []
    expiring_lots: list[ExpiringLotAlertItem] = []
    expiry_horizon = farm_today + timedelta(days=14)
    low_threshold = Decimal("0.15")

    for lot, item in lot_rows:
        if lot.quantity_initial > Decimal("0"):
            frac = quantize_qty(lot.quantity_remaining / lot.quantity_initial)
            if frac <= low_threshold:
                low_stock_lots.append(
                    LowStockLotAlertItem(
                        lot_id=lot.id,
                        input_item_id=item.id,
                        input_item_name=item.name,
                        batch_code=lot.batch_code,
                        quantity_remaining=lot.quantity_remaining,
                        quantity_initial=lot.quantity_initial,
                        unit=item.unit,
                        remaining_fraction=frac,
                    )
                )
        if lot.expires_at is not None and lot.expires_at <= expiry_horizon:
            expiring_lots.append(
                ExpiringLotAlertItem(
                    lot_id=lot.id,
                    input_item_id=item.id,
                    input_item_name=item.name,
                    batch_code=lot.batch_code,
                    expires_at=lot.expires_at,
                    days_until_expiry=(lot.expires_at - farm_today).days,
                    quantity_remaining=lot.quantity_remaining,
                    unit=item.unit,
                )
            )

    expiring_lots.sort(key=lambda item: item.expires_at)

    return OperationsAlertsSummary(
        active_phi=active_phi,
        active_rei=active_rei,
        low_stock_lots=low_stock_lots,
        expiring_lots=expiring_lots,
    )


# ---------------------------------------------------------------------------
# Applied NPK Bridge (for Phase 9 NutrientBalanceCard)
# ---------------------------------------------------------------------------


def get_parcel_applied_nutrients(
    db: Session,
    *,
    parcel: Parcel,
    season_id: uuid.UUID | None = None,
) -> AppliedNutrientsResponse:
    farm = db.get(Farm, parcel.farm_id)
    tz_name = farm.timezone if farm is not None else "UTC"
    tz = _safe_zoneinfo(tz_name)
    farm_today = datetime.now(UTC).astimezone(tz).date()

    resolved_season_id: uuid.UUID | None = None
    scope_note: str
    stmt = (
        select(ApplicationLog, InputCatalogItem)
        .outerjoin(InputCatalogItem, InputCatalogItem.id == ApplicationLog.input_item_id)
        .where(
            ApplicationLog.parcel_id == parcel.id,
            ApplicationLog.archived_at.is_(None),
        )
        .order_by(ApplicationLog.applied_at.asc())
    )

    if season_id is not None:
        season = db.get(Season, season_id)
        if season is None or season.archived_at is not None or season.parcel_id != parcel.id:
            raise AppError(status_code=404, code="not_found", message="Season not found.")
        resolved_season_id = season.id
        scope_note = f"Scoped to season {season.season_year} ({season.crop_name})."
        stmt = stmt.where(ApplicationLog.season_id == season.id)
    else:
        active_season = (
            db.execute(
                select(Season)
                .where(
                    Season.parcel_id == parcel.id,
                    Season.archived_at.is_(None),
                    Season.status == SeasonStatus.ACTIVE,
                )
                .order_by(Season.season_year.desc(), Season.created_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        if active_season is not None:
            resolved_season_id = active_season.id
            scope_note = (
                f"Scoped to active season {active_season.season_year} ({active_season.crop_name})."
            )
            stmt = stmt.where(ApplicationLog.season_id == active_season.id)
        else:
            current_year = farm_today.year
            year_start = date(current_year, 1, 1)
            year_end = date(current_year, 12, 31)
            scope_note = (
                f"No active season configured; scoped to current year {current_year} ({tz_name})."
            )
            stmt = stmt.where(
                ApplicationLog.applied_local_date >= year_start,
                ApplicationLog.applied_local_date <= year_end,
            )

    rows = db.execute(stmt).all()
    parcel_area_ha = quantize_qty(Decimal(str(parcel.area_ha)))
    total_n_kg = Decimal("0.0000")
    total_p_kg = Decimal("0.0000")
    total_k_kg = Decimal("0.0000")
    fert_count = 0
    spot_treatment_count = 0
    skipped: list[str] = []
    included_logs: list[ApplicationLog] = []

    for app_row, item in rows:
        is_fert_op = app_row.operation_type in (
            OperationType.FERTILIZATION,
            OperationType.AMENDMENT,
        )
        has_npk = item is not None and (
            item.n_pct is not None or item.p2o5_pct is not None or item.k2o_pct is not None
        )
        if not is_fert_op and not has_npk:
            continue

        item_label = item.name if item is not None else "Unlinked input"
        if not has_npk:
            skipped.append(
                f"{app_row.applied_local_date.isoformat()}: {item_label} (missing N-P2O5-K2O analysis %)"
            )
            continue
        if app_row.quantity_total is None or app_row.unit is None:
            skipped.append(
                f"{app_row.applied_local_date.isoformat()}: {item_label} (missing quantity or unit)"
            )
            continue
        if app_row.unit not in (MeasurementUnit.KG, MeasurementUnit.G):
            skipped.append(
                f"{app_row.applied_local_date.isoformat()}: {item_label} "
                f"(non-mass unit '{app_row.unit.value}' cannot be converted to kg/ha)"
            )
            continue

        assert item is not None
        mass_kg = (
            app_row.quantity_total
            if app_row.unit == MeasurementUnit.KG
            else (app_row.quantity_total / Decimal("1000"))
        )
        if item.n_pct is not None and item.n_pct > Decimal("0"):
            total_n_kg += mass_kg * (item.n_pct / Decimal("100"))
        if item.p2o5_pct is not None and item.p2o5_pct > Decimal("0"):
            total_p_kg += mass_kg * (item.p2o5_pct / Decimal("100"))
        if item.k2o_pct is not None and item.k2o_pct > Decimal("0"):
            total_k_kg += mass_kg * (item.k2o_pct / Decimal("100"))

        if app_row.area_treated_ha < parcel_area_ha:
            spot_treatment_count += 1
        fert_count += 1
        included_logs.append(app_row)

    applied_n = (
        quantize_qty(total_n_kg / parcel_area_ha)
        if parcel_area_ha > Decimal("0")
        else Decimal("0.0000")
    )
    applied_p = (
        quantize_qty(total_p_kg / parcel_area_ha)
        if parcel_area_ha > Decimal("0")
        else Decimal("0.0000")
    )
    applied_k = (
        quantize_qty(total_k_kg / parcel_area_ha)
        if parcel_area_ha > Decimal("0")
        else Decimal("0.0000")
    )

    extra_assumptions = [
        scope_note,
        "Whole-parcel nutrient delivery computed as total applied nutrient mass (kg) divided by parcel.area_ha.",
    ]
    if spot_treatment_count > 0:
        extra_assumptions.append(
            f"Spot-treatment disclosure: {spot_treatment_count} application(s) treated "
            f"area_treated_ha < parcel.area_ha ({parcel_area_ha} ha); reported kg/ha "
            "represents whole-parcel weighted nutrient delivery."
        )

    return AppliedNutrientsResponse(
        data=AppliedNutrientsData(
            parcel_id=parcel.id,
            season_id=resolved_season_id,
            scope_note=scope_note,
            applied_n_kg_ha=applied_n,
            applied_p2o5_kg_ha=applied_p,
            applied_k2o_kg_ha=applied_k,
            fertilizer_application_count=fert_count,
            skipped_non_mass_entries=skipped,
        ),
        provenance=_application_provenance(
            farm_id=parcel.farm_id,
            parcel_id=parcel.id,
            rows=included_logs,
            method_name="Logged fertilizer N-P2O5-K2O mass conversion to whole-parcel kg/ha",
            extra_assumptions=extra_assumptions,
        ),
    )
