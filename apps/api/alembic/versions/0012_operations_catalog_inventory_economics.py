# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create input_catalog, inventory_lots, application_logs, cost_entries, and harvest_records.

Revision ID: 0012_operations_inventory_econ
Revises: 0011_field_events_attachments
Create Date: 2026-12-26 10:35:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012_operations_inventory_econ"
down_revision = "0011_field_events_attachments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    input_category_enum = postgresql.ENUM(
        "seed",
        "fertilizer",
        "crop_protection",
        "soil_amendment",
        "irrigation_water",
        "fuel_energy",
        "other",
        name="input_category",
        create_type=False,
    )
    measurement_unit_enum = postgresql.ENUM(
        "kg",
        "g",
        "l",
        "ml",
        "m3",
        "mm",
        "bag",
        "unit",
        name="measurement_unit",
        create_type=False,
    )
    operation_type_enum = postgresql.ENUM(
        "fertilization",
        "spraying",
        "irrigation",
        "seeding",
        "tillage",
        "amendment",
        "other",
        name="operation_type",
        create_type=False,
    )
    cost_category_enum = postgresql.ENUM(
        "seed",
        "fertilizer",
        "crop_protection",
        "irrigation",
        "labor",
        "machinery",
        "fuel",
        "land_lease",
        "harvest_transport",
        "other",
        name="cost_category",
        create_type=False,
    )

    bind = op.get_bind()
    input_category_enum.create(bind, checkfirst=True)
    measurement_unit_enum.create(bind, checkfirst=True)
    operation_type_enum.create(bind, checkfirst=True)
    cost_category_enum.create(bind, checkfirst=True)

    op.create_table(
        "input_catalog",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("category", input_category_enum, nullable=False),
        sa.Column("brand", sa.String(length=100), nullable=True),
        sa.Column("active_ingredient", sa.String(length=160), nullable=True),
        sa.Column("unit", measurement_unit_enum, nullable=False),
        sa.Column("n_pct", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("p2o5_pct", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("k2o_pct", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("phi_days", sa.Integer(), nullable=True),
        sa.Column("rei_hours", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "n_pct IS NULL OR (n_pct >= 0 AND n_pct <= 100)",
            name=op.f("ck_input_catalog_n_pct_range"),
        ),
        sa.CheckConstraint(
            "p2o5_pct IS NULL OR (p2o5_pct >= 0 AND p2o5_pct <= 100)",
            name=op.f("ck_input_catalog_p2o5_pct_range"),
        ),
        sa.CheckConstraint(
            "k2o_pct IS NULL OR (k2o_pct >= 0 AND k2o_pct <= 100)",
            name=op.f("ck_input_catalog_k2o_pct_range"),
        ),
        sa.CheckConstraint(
            "phi_days IS NULL OR phi_days >= 0",
            name=op.f("ck_input_catalog_phi_days_nonneg"),
        ),
        sa.CheckConstraint(
            "rei_hours IS NULL OR rei_hours >= 0",
            name=op.f("ck_input_catalog_rei_hours_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_input_catalog_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_input_catalog_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_input_catalog")),
    )
    op.create_index(
        op.f("ix_input_catalog_farm_id"),
        "input_catalog",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        "uq_input_catalog_active_farm_name",
        "input_catalog",
        ["farm_id", sa.literal_column("lower(name)")],
        unique=True,
        postgresql_where=sa.text("archived_at IS NULL"),
    )

    op.create_table(
        "inventory_lots",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("input_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("batch_code", sa.String(length=64), nullable=False),
        sa.Column("supplier_name", sa.String(length=140), nullable=True),
        sa.Column("quantity_initial", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("quantity_remaining", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("unit_cost", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column(
            "currency_code",
            sa.String(length=3),
            server_default=sa.text("'USD'"),
            nullable=False,
        ),
        sa.Column("purchased_at", sa.Date(), nullable=False),
        sa.Column("expires_at", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "quantity_initial > 0 AND quantity_remaining >= 0 AND quantity_remaining <= quantity_initial",
            name=op.f("ck_inventory_lots_quantities_bounds"),
        ),
        sa.CheckConstraint(
            "unit_cost IS NULL OR unit_cost >= 0",
            name=op.f("ck_inventory_lots_unit_cost_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_inventory_lots_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["input_item_id"],
            ["input_catalog.id"],
            name=op.f("fk_inventory_lots_input_item_id_input_catalog"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_inventory_lots_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inventory_lots")),
    )
    op.create_index(
        op.f("ix_inventory_lots_farm_id"),
        "inventory_lots",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inventory_lots_input_item_id"),
        "inventory_lots",
        ["input_item_id"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_lots_farm_item_archived",
        "inventory_lots",
        ["farm_id", "input_item_id", "archived_at"],
        unique=False,
    )

    op.create_table(
        "application_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("season_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("operation_type", operation_type_enum, nullable=False),
        sa.Column("input_item_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("inventory_lot_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applied_local_date", sa.Date(), nullable=False),
        sa.Column("quantity_total", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("unit", measurement_unit_enum, nullable=True),
        sa.Column("area_treated_ha", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("rate_per_ha", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("irrigation_mm", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("earliest_safe_harvest_date", sa.Date(), nullable=True),
        sa.Column("earliest_reentry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "lot_deducted_quantity",
            sa.Numeric(precision=14, scale=4),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("weather_snapshot_note", sa.String(length=200), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "area_treated_ha > 0",
            name=op.f("ck_application_logs_area_treated_pos"),
        ),
        sa.CheckConstraint(
            "quantity_total IS NULL OR quantity_total > 0",
            name=op.f("ck_application_logs_qty_total_pos"),
        ),
        sa.CheckConstraint(
            "lot_deducted_quantity >= 0",
            name=op.f("ck_application_logs_lot_deducted_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_application_logs_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_application_logs_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["season_id"],
            ["seasons.id"],
            name=op.f("fk_application_logs_season_id_seasons"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["input_item_id"],
            ["input_catalog.id"],
            name=op.f("fk_application_logs_input_item_id_input_catalog"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["inventory_lot_id"],
            ["inventory_lots.id"],
            name=op.f("fk_application_logs_inventory_lot_id_inventory_lots"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_application_logs_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_application_logs")),
    )
    op.create_index(
        op.f("ix_application_logs_farm_id"),
        "application_logs",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_application_logs_parcel_id"),
        "application_logs",
        ["parcel_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_application_logs_season_id"),
        "application_logs",
        ["season_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_application_logs_inventory_lot_id"),
        "application_logs",
        ["inventory_lot_id"],
        unique=False,
    )
    op.create_index(
        "ix_application_logs_parcel_date_archived",
        "application_logs",
        ["parcel_id", sa.literal_column("applied_local_date DESC"), "archived_at"],
        unique=False,
    )
    op.create_index(
        "ix_application_logs_parcel_season_type_archived",
        "application_logs",
        ["parcel_id", "season_id", "operation_type", "archived_at"],
        unique=False,
    )

    op.create_table(
        "cost_entries",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("season_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("application_log_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("category", cost_category_enum, nullable=False),
        sa.Column("description", sa.String(length=200), nullable=False),
        sa.Column("incurred_on", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("currency_code", sa.String(length=3), nullable=False),
        sa.Column(
            "auto_generated",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "amount >= 0",
            name=op.f("ck_cost_entries_amount_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_cost_entries_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_cost_entries_parcel_id_parcels"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["season_id"],
            ["seasons.id"],
            name=op.f("fk_cost_entries_season_id_seasons"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["application_log_id"],
            ["application_logs.id"],
            name=op.f("fk_cost_entries_application_log_id_application_logs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_cost_entries_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cost_entries")),
    )
    op.create_index(
        op.f("ix_cost_entries_farm_id"),
        "cost_entries",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_cost_entries_parcel_id"),
        "cost_entries",
        ["parcel_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_cost_entries_season_id"),
        "cost_entries",
        ["season_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_cost_entries_application_log_id"),
        "cost_entries",
        ["application_log_id"],
        unique=False,
    )
    op.create_index(
        "ix_cost_entries_farm_incurred_archived",
        "cost_entries",
        ["farm_id", sa.literal_column("incurred_on DESC"), "archived_at"],
        unique=False,
    )

    op.create_table(
        "harvest_records",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("season_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("harvested_at", sa.Date(), nullable=False),
        sa.Column("crop_name", sa.String(length=100), nullable=False),
        sa.Column("harvested_area_ha", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("gross_quantity_kg", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("moisture_pct", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("standard_moisture_pct", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("dry_quantity_kg", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("yield_t_ha", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("sale_price_per_kg", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("gross_revenue", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("currency_code", sa.String(length=3), nullable=True),
        sa.Column("buyer_or_lot_note", sa.String(length=160), nullable=True),
        sa.Column(
            "phi_warning_flag",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "harvested_area_ha > 0",
            name=op.f("ck_harvest_records_area_pos"),
        ),
        sa.CheckConstraint(
            "gross_quantity_kg > 0",
            name=op.f("ck_harvest_records_gross_kg_pos"),
        ),
        sa.CheckConstraint(
            "moisture_pct IS NULL OR (moisture_pct >= 0 AND moisture_pct <= 95)",
            name=op.f("ck_harvest_records_moisture_range"),
        ),
        sa.CheckConstraint(
            "standard_moisture_pct IS NULL OR (standard_moisture_pct >= 0 AND standard_moisture_pct <= 95)",
            name=op.f("ck_harvest_records_std_moisture_range"),
        ),
        sa.CheckConstraint(
            "sale_price_per_kg IS NULL OR sale_price_per_kg >= 0",
            name=op.f("ck_harvest_records_sale_price_nonneg"),
        ),
        sa.CheckConstraint(
            "gross_revenue IS NULL OR gross_revenue >= 0",
            name=op.f("ck_harvest_records_gross_revenue_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_harvest_records_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_harvest_records_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["season_id"],
            ["seasons.id"],
            name=op.f("fk_harvest_records_season_id_seasons"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_harvest_records_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_harvest_records")),
    )
    op.create_index(
        op.f("ix_harvest_records_farm_id"),
        "harvest_records",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_harvest_records_parcel_id"),
        "harvest_records",
        ["parcel_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_harvest_records_season_id"),
        "harvest_records",
        ["season_id"],
        unique=False,
    )
    op.create_index(
        "ix_harvest_records_parcel_harvested_archived",
        "harvest_records",
        ["parcel_id", sa.literal_column("harvested_at DESC"), "archived_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_harvest_records_parcel_harvested_archived", table_name="harvest_records")
    op.drop_index(op.f("ix_harvest_records_season_id"), table_name="harvest_records")
    op.drop_index(op.f("ix_harvest_records_parcel_id"), table_name="harvest_records")
    op.drop_index(op.f("ix_harvest_records_farm_id"), table_name="harvest_records")
    op.drop_table("harvest_records")

    op.drop_index("ix_cost_entries_farm_incurred_archived", table_name="cost_entries")
    op.drop_index(op.f("ix_cost_entries_application_log_id"), table_name="cost_entries")
    op.drop_index(op.f("ix_cost_entries_season_id"), table_name="cost_entries")
    op.drop_index(op.f("ix_cost_entries_parcel_id"), table_name="cost_entries")
    op.drop_index(op.f("ix_cost_entries_farm_id"), table_name="cost_entries")
    op.drop_table("cost_entries")

    op.drop_index("ix_application_logs_parcel_season_type_archived", table_name="application_logs")
    op.drop_index("ix_application_logs_parcel_date_archived", table_name="application_logs")
    op.drop_index(op.f("ix_application_logs_inventory_lot_id"), table_name="application_logs")
    op.drop_index(op.f("ix_application_logs_season_id"), table_name="application_logs")
    op.drop_index(op.f("ix_application_logs_parcel_id"), table_name="application_logs")
    op.drop_index(op.f("ix_application_logs_farm_id"), table_name="application_logs")
    op.drop_table("application_logs")

    op.drop_index("ix_inventory_lots_farm_item_archived", table_name="inventory_lots")
    op.drop_index(op.f("ix_inventory_lots_input_item_id"), table_name="inventory_lots")
    op.drop_index(op.f("ix_inventory_lots_farm_id"), table_name="inventory_lots")
    op.drop_table("inventory_lots")

    op.drop_index("uq_input_catalog_active_farm_name", table_name="input_catalog")
    op.drop_index(op.f("ix_input_catalog_farm_id"), table_name="input_catalog")
    op.drop_table("input_catalog")

    bind = op.get_bind()
    postgresql.ENUM(name="cost_category", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="operation_type", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="measurement_unit", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="input_category", create_type=False).drop(bind, checkfirst=True)
