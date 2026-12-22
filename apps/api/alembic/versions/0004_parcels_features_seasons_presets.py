# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create parcels, farm_features, seasons, crop_presets, and seed FAO-56 presets.

Revision ID: 0004_parcels_features_seasons
Revises: 0003_farms_rbac_and_quotas
Create Date: 2026-12-21 11:00:00+00:00
"""

from __future__ import annotations

import json
import uuid

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0004_parcels_features_seasons"
down_revision = "0003_farms_rbac_and_quotas"
branch_labels = None
depends_on = None

FAO56_CITATION = (
    "FAO Irrigation and Drainage Paper No. 56 (Allen et al., 1998), "
    "Table 12; uncalibrated global baseline"
)

STARTER_CROP_PRESETS: tuple[dict[str, object], ...] = (
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000001"),
        "slug": "winter_wheat",
        "name": "Winter Wheat",
        "color_key": "wheat",
        "base_temp_c": 4.0,
        "upper_temp_c": 30.0,
        "kc_ini": 0.40,
        "kc_mid": 1.15,
        "kc_end": 0.25,
        "stage_days_json": {"ini": 30, "dev": 140, "mid": 40, "late": 30},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000002"),
        "slug": "maize_grain",
        "name": "Maize (Grain)",
        "color_key": "corn",
        "base_temp_c": 10.0,
        "upper_temp_c": 30.0,
        "kc_ini": 0.30,
        "kc_mid": 1.20,
        "kc_end": 0.35,
        "stage_days_json": {"ini": 25, "dev": 40, "mid": 45, "late": 30},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000003"),
        "slug": "soybean",
        "name": "Soybean",
        "color_key": "soy",
        "base_temp_c": 10.0,
        "upper_temp_c": 30.0,
        "kc_ini": 0.40,
        "kc_mid": 1.15,
        "kc_end": 0.50,
        "stage_days_json": {"ini": 20, "dev": 35, "mid": 60, "late": 25},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000004"),
        "slug": "rice_paddy",
        "name": "Rice (Paddy)",
        "color_key": "rice",
        "base_temp_c": 10.0,
        "upper_temp_c": 34.0,
        "kc_ini": 1.05,
        "kc_mid": 1.20,
        "kc_end": 0.75,
        "stage_days_json": {"ini": 30, "dev": 30, "mid": 60, "late": 30},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000005"),
        "slug": "cotton",
        "name": "Cotton",
        "color_key": "cotton",
        "base_temp_c": 15.0,
        "upper_temp_c": 32.0,
        "kc_ini": 0.35,
        "kc_mid": 1.15,
        "kc_end": 0.50,
        "stage_days_json": {"ini": 30, "dev": 50, "mid": 60, "late": 55},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000006"),
        "slug": "groundnut",
        "name": "Groundnut (Peanut)",
        "color_key": "pulse",
        "base_temp_c": 10.0,
        "upper_temp_c": 32.0,
        "kc_ini": 0.40,
        "kc_mid": 1.15,
        "kc_end": 0.60,
        "stage_days_json": {"ini": 25, "dev": 35, "mid": 45, "late": 25},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000007"),
        "slug": "sunflower",
        "name": "Sunflower",
        "color_key": "wheat",
        "base_temp_c": 8.0,
        "upper_temp_c": 30.0,
        "kc_ini": 0.35,
        "kc_mid": 1.15,
        "kc_end": 0.35,
        "stage_days_json": {"ini": 25, "dev": 35, "mid": 45, "late": 25},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000008"),
        "slug": "tomato_field",
        "name": "Tomato (Field)",
        "color_key": "pulse",
        "base_temp_c": 10.0,
        "upper_temp_c": 30.0,
        "kc_ini": 0.60,
        "kc_mid": 1.15,
        "kc_end": 0.80,
        "stage_days_json": {"ini": 30, "dev": 40, "mid": 45, "late": 30},
    },
)


def upgrade() -> None:
    parcel_status_enum = postgresql.ENUM(
        "active",
        "fallow",
        "archived",
        name="parcel_status",
        create_type=False,
    )
    parcel_status_enum.create(op.get_bind(), checkfirst=True)

    farm_feature_category_enum = postgresql.ENUM(
        "irrigation_pipe",
        "drain",
        "gate",
        "bore_well",
        "storage_shed",
        "access_track",
        "power_hazard",
        "other",
        name="farm_feature_category",
        create_type=False,
    )
    farm_feature_category_enum.create(op.get_bind(), checkfirst=True)

    feature_geometry_type_enum = postgresql.ENUM(
        "Point",
        "LineString",
        "Polygon",
        name="feature_geometry_type",
        create_type=False,
    )
    feature_geometry_type_enum.create(op.get_bind(), checkfirst=True)

    irrigation_method_enum = postgresql.ENUM(
        "rainfed",
        "drip",
        "sprinkler",
        "furrow",
        "flood",
        "pivot",
        "other",
        name="irrigation_method",
        create_type=False,
    )
    irrigation_method_enum.create(op.get_bind(), checkfirst=True)

    season_status_enum = postgresql.ENUM(
        "planned",
        "active",
        "harvested",
        "archived",
        name="season_status",
        create_type=False,
    )
    season_status_enum.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "crop_presets",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("color_key", sa.String(length=32), nullable=False),
        sa.Column("base_temp_c", sa.Float(), nullable=False),
        sa.Column("upper_temp_c", sa.Float(), nullable=False),
        sa.Column("kc_ini", sa.Float(), nullable=False),
        sa.Column("kc_mid", sa.Float(), nullable=False),
        sa.Column("kc_end", sa.Float(), nullable=False),
        sa.Column(
            "stage_days_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("source_citation", sa.String(length=255), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column(
            "region",
            sa.String(length=64),
            server_default=sa.text("'global'"),
            nullable=False,
        ),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_crop_presets")),
        sa.UniqueConstraint("slug", name=op.f("uq_crop_presets_slug")),
    )

    op.create_table(
        "parcels",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column(
            "boundary",
            Geometry(geometry_type="POLYGON", srid=4326, spatial_index=True),
            nullable=False,
        ),
        sa.Column("area_ha", sa.Float(), nullable=False),
        sa.Column("perimeter_m", sa.Float(), nullable=False),
        sa.Column("perimeter_crs_epsg", sa.Integer(), nullable=False),
        sa.Column(
            "centroid",
            Geometry(geometry_type="POINT", srid=4326, spatial_index=True),
            nullable=False,
        ),
        sa.Column(
            "status",
            parcel_status_enum,
            server_default=sa.text("'active'"),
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
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_parcels_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_parcels_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parcels")),
        sa.UniqueConstraint("farm_id", "parcel_code", name="uq_parcels_farm_parcel_code"),
    )
    op.create_index("ix_parcels_farm_id", "parcels", ["farm_id"], unique=False)
    op.create_index(
        "ix_parcels_farm_archived",
        "parcels",
        ["farm_id", "archived_at"],
        unique=False,
    )

    op.create_table(
        "farm_features",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("category", farm_feature_category_enum, nullable=False),
        sa.Column("geometry_type", feature_geometry_type_enum, nullable=False),
        sa.Column(
            "geometry",
            Geometry(geometry_type="GEOMETRY", srid=4326, spatial_index=True),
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
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_farm_features_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_farm_features_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_farm_features")),
    )
    op.create_index("ix_farm_features_farm_id", "farm_features", ["farm_id"], unique=False)
    op.create_index(
        "ix_farm_features_farm_archived",
        "farm_features",
        ["farm_id", "archived_at"],
        unique=False,
    )

    op.create_table(
        "seasons",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("season_year", sa.Integer(), nullable=False),
        sa.Column("crop_name", sa.String(length=100), nullable=False),
        sa.Column("variety", sa.String(length=100), nullable=True),
        sa.Column("crop_preset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("sowing_date", sa.Date(), nullable=True),
        sa.Column("expected_harvest_date", sa.Date(), nullable=True),
        sa.Column(
            "irrigation_method",
            irrigation_method_enum,
            server_default=sa.text("'rainfed'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            season_status_enum,
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_seasons_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_seasons_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["crop_preset_id"],
            ["crop_presets.id"],
            name=op.f("fk_seasons_crop_preset_id_crop_presets"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_seasons")),
    )
    op.create_index("ix_seasons_parcel_id", "seasons", ["parcel_id"], unique=False)
    op.create_index("ix_seasons_farm_id", "seasons", ["farm_id"], unique=False)
    op.create_index(
        "ix_seasons_parcel_year_created",
        "seasons",
        ["parcel_id", sa.literal_column("season_year DESC"), sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_seasons_farm_year",
        "seasons",
        ["farm_id", "season_year"],
        unique=False,
    )

    insert_stmt = sa.text(
        """
        INSERT INTO crop_presets (
            id, slug, name, color_key, base_temp_c, upper_temp_c,
            kc_ini, kc_mid, kc_end, stage_days_json,
            source_citation, version, region
        ) VALUES (
            :id, :slug, :name, :color_key, :base_temp_c, :upper_temp_c,
            :kc_ini, :kc_mid, :kc_end, CAST(:stage_days_json AS jsonb),
            :source_citation, :version, :region
        )
        ON CONFLICT (id) DO NOTHING
        """
    )
    bind = op.get_bind()
    for preset in STARTER_CROP_PRESETS:
        bind.execute(
            insert_stmt,
            {
                "id": str(preset["id"]),
                "slug": preset["slug"],
                "name": preset["name"],
                "color_key": preset["color_key"],
                "base_temp_c": preset["base_temp_c"],
                "upper_temp_c": preset["upper_temp_c"],
                "kc_ini": preset["kc_ini"],
                "kc_mid": preset["kc_mid"],
                "kc_end": preset["kc_end"],
                "stage_days_json": json.dumps(preset["stage_days_json"]),
                "source_citation": FAO56_CITATION,
                "version": "fao56-t12-v1.0.0",
                "region": "global",
            },
        )


def downgrade() -> None:
    op.drop_index("ix_seasons_farm_year", table_name="seasons")
    op.drop_index("ix_seasons_parcel_year_created", table_name="seasons")
    op.drop_index("ix_seasons_farm_id", table_name="seasons")
    op.drop_index("ix_seasons_parcel_id", table_name="seasons")
    op.drop_table("seasons")

    op.drop_index("ix_farm_features_farm_archived", table_name="farm_features")
    op.drop_index("ix_farm_features_farm_id", table_name="farm_features")
    op.drop_table("farm_features")

    op.drop_index("ix_parcels_farm_archived", table_name="parcels")
    op.drop_index("ix_parcels_farm_id", table_name="parcels")
    op.drop_table("parcels")

    op.drop_table("crop_presets")

    for enum_name in (
        "season_status",
        "irrigation_method",
        "feature_geometry_type",
        "farm_feature_category",
        "parcel_status",
    ):
        postgresql.ENUM(name=enum_name, create_type=False).drop(
            op.get_bind(),
            checkfirst=True,
        )
