# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from loamgrid_core.soil.lab_csv_parser import (
    LAB_CSV_MAX_ROWS,
    parse_lab_csv,
    render_lab_csv_template,
)
from loamgrid_core.soil.nutrient_balance import (
    CROP_NUTRIENT_REMOVAL_TABLE,
    compute_partial_nutrient_balance,
)
from loamgrid_core.soil.soilgrids_units import (
    SOILGRIDS_DEPTHS,
    SOILGRIDS_PROPERTY_SPECS,
    classify_usda_soil_texture,
    parse_soilgrids_v2_payload,
)


def make_soilgrids_v2_fixture(*, masked_depths: set[str] | None = None) -> dict[str, Any]:
    """Build a realistic ISRIC SoilGrids v2.0 REST response across all 8 properties and 6 depths."""
    masked = masked_depths or set()
    base_mapped = {
        "phh2o": 74,  # -> 7.4 pH
        "soc": 145,  # -> 14.5 g/kg
        "nitrogen": 180,  # -> 1.80 g/kg
        "clay": 320,  # -> 32.0 %
        "sand": 410,  # -> 41.0 %
        "silt": 270,  # -> 27.0 %
        "bdod": 142,  # -> 1.42 g/cm3
        "cec": 215,  # -> 21.5 cmol(c)/kg
    }
    layers = []
    for prop_code, spec in SOILGRIDS_PROPERTY_SPECS.items():
        base_val = base_mapped[prop_code]
        depths_list = []
        for idx, (depth_label, top_cm, bottom_cm) in enumerate(SOILGRIDS_DEPTHS):
            if depth_label in masked:
                values = {
                    "mean": None,
                    "Q0.05": None,
                    "Q0.5": None,
                    "Q0.95": None,
                    "uncertainty": None,
                }
            else:
                offset = idx * 2
                values = {
                    "mean": base_val + offset,
                    "Q0.05": base_val + offset - 5,
                    "Q0.5": base_val + offset,
                    "Q0.95": base_val + offset + 5,
                    "uncertainty": 3,
                }
            depths_list.append(
                {
                    "label": depth_label,
                    "range": {"top_depth": top_cm, "bottom_depth": bottom_cm, "unit_depth": "cm"},
                    "values": values,
                }
            )
        layers.append(
            {
                "name": prop_code,
                "unit_measure": {
                    "mapped_units": spec.mapped_unit,
                    "target_units": spec.conventional_unit,
                    "d_factor": spec.d_factor,
                },
                "depths": depths_list,
            }
        )

    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [70.805, 22.305]},
        "properties": {"layers": layers},
    }


def test_soilgrids_d_factor_conversions_all_8_properties_and_6_depths() -> None:
    payload = make_soilgrids_v2_fixture()
    records = parse_soilgrids_v2_payload(payload)
    assert len(records) == 48

    topsoil = {r.property_code: r for r in records if r.depth_label == "0-5cm"}
    assert topsoil["phh2o"].mean_value == pytest.approx(7.4)
    assert topsoil["phh2o"].unit == "pH"
    assert topsoil["soc"].mean_value == pytest.approx(14.5)
    assert topsoil["soc"].unit == "g/kg"
    assert topsoil["clay"].mean_value == pytest.approx(32.0)
    assert topsoil["clay"].unit == "%"
    assert topsoil["sand"].mean_value == pytest.approx(41.0)
    assert topsoil["silt"].mean_value == pytest.approx(27.0)
    assert topsoil["bdod"].mean_value == pytest.approx(1.42)
    assert topsoil["bdod"].unit == "g/cm3"
    assert topsoil["cec"].mean_value == pytest.approx(21.5)
    assert topsoil["cec"].unit == "cmol(c)/kg"
    assert topsoil["nitrogen"].mean_value == pytest.approx(1.80)
    assert topsoil["nitrogen"].unit == "g/kg"
    assert all(r.status == "available" for r in records)

    # Check Q0.05 / Q0.5 / Q0.95 quantile conversions and dimensionless / 10.0 uncertainty scaling
    assert topsoil["phh2o"].q05_value == pytest.approx(6.9)
    assert topsoil["phh2o"].q50_value == pytest.approx(7.4)
    assert topsoil["phh2o"].q95_value == pytest.approx(7.9)
    assert topsoil["phh2o"].uncertainty_value == pytest.approx(0.3)
    # Critical SoilGrids v2.0 check: bdod and nitrogen have d_factor=100,
    # but uncertainty is ALWAYS divided by 10.0 (never 100.0).
    assert topsoil["bdod"].uncertainty_value == pytest.approx(0.3)
    assert topsoil["nitrogen"].uncertainty_value == pytest.approx(0.3)
    assert all(r.uncertainty_value == pytest.approx(0.3) for r in records)


def test_soilgrids_null_masked_pixels_emit_unavailable_masked_never_zero() -> None:
    payload = make_soilgrids_v2_fixture(masked_depths={"0-5cm", "100-200cm"})
    records = parse_soilgrids_v2_payload(payload)
    assert len(records) == 48

    masked_rows = [r for r in records if r.depth_label in {"0-5cm", "100-200cm"}]
    assert len(masked_rows) == 16
    for row in masked_rows:
        assert row.status == "unavailable_masked"
        assert row.mean_value is None
        assert row.q05_value is None
        assert row.q50_value is None
        assert row.q95_value is None

    avail_rows = [r for r in records if r.depth_label == "5-15cm"]
    assert all(r.status == "available" and r.mean_value is not None for r in avail_rows)


def test_usda_soil_texture_classifier() -> None:
    assert classify_usda_soil_texture(32.0, 41.0, 27.0) == "Clay Loam"
    assert classify_usda_soil_texture(15.0, 42.0, 43.0) == "Loam"
    assert classify_usda_soil_texture(55.0, 20.0, 25.0) == "Clay"
    assert classify_usda_soil_texture(5.0, 90.0, 5.0) == "Sand"
    assert classify_usda_soil_texture(None, 40.0, 30.0) is None
    # Sum outside [97, 103] returns None cleanly
    assert classify_usda_soil_texture(60.0, 60.0, 20.0) is None


def test_lab_csv_parser_valid_template_and_multi_row() -> None:
    template_csv = render_lab_csv_template()
    res = parse_lab_csv(template_csv, reference_date=date(2026, 4, 1))
    assert res.errors == []
    assert res.total_rows == 1
    assert len(res.valid_rows) == 1
    row = res.valid_rows[0]
    assert row.sample_code == "S-2026-01"
    assert row.depth_top_cm == 0
    assert row.depth_bottom_cm == 15
    assert row.analytes["ph"] == pytest.approx(7.4)
    assert row.analytes["organic_carbon_pct"] == pytest.approx(0.85)

    # UTF-8 BOM + multi-row partial analytes
    bom_csv = (
        "\ufeffsample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph,phosphorus_ppm\n"
        "A-01,2026-03-01,70.802,22.302,0,15,7.2,24.5\n"
        "A-02,2026-03-02,70.804,22.304,15,30,7.5,\n"
    )
    res2 = parse_lab_csv(bom_csv, reference_date=date(2026, 4, 1))
    assert res2.errors == []
    assert len(res2.valid_rows) == 2
    assert res2.valid_rows[1].analytes == {"ph": 7.5}


def test_lab_csv_parser_rejects_malformed_rows_with_exact_errors() -> None:
    bad_csv = (
        "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,"
        "ph,clay_pct,sand_pct,silt_pct\n"
        "B-01,2026-03-10,70.805,22.305,0,15,16.5,,,\n"  # row 2: invalid pH 16.5
        "B-02,2026-03-10,70.805,22.305,30,10,7.1,,,\n"  # row 3: inverted depth 30 -> 10
        "B-03,2026-03-10,70.805,22.305,0,15,,60,60,20\n"  # row 4: texture sum = 140%
        "B-01,2026-03-10,70.805,22.305,0,15,7.0,,,\n"  # row 5: duplicate sample_code
        "B-05,2026-03-10,70.805,22.305,0,15,,,,\n"  # row 6: missing all analytes
        "B-06,2026-05-01,70.805,22.305,0,15,7.0,,,\n"  # row 7: future date
    )
    res = parse_lab_csv(bad_csv, reference_date=date(2026, 4, 1))
    assert res.valid_rows == []
    assert res.total_rows == 6

    err_tuples = {(e.row_number, e.column, e.code) for e in res.errors}
    assert (2, "ph", "out_of_range") in err_tuples
    assert (3, "depth_bottom_cm", "inverted_depth") in err_tuples
    assert (4, "clay_pct", "invalid_texture_sum") in err_tuples
    assert (5, "sample_code", "duplicate_sample_code") in err_tuples
    assert (6, "analytes", "missing_analytes") in err_tuples
    assert (7, "sampled_at", "future_date") in err_tuples


def test_lab_csv_parser_enforces_header_and_row_limits() -> None:
    bad_header = "sample_code,sampled_at,ph\nS-1,2026-03-01,7.0\n"
    res = parse_lab_csv(bad_header, reference_date=date(2026, 4, 1))
    assert len(res.errors) >= 1
    assert any(e.code == "missing_required_column" for e in res.errors)

    # Row limit > 250
    header = "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph\n"
    rows = "\n".join(
        f"S-{i},2026-03-01,70.805,22.305,0,15,7.0" for i in range(LAB_CSV_MAX_ROWS + 2)
    )
    res_many = parse_lab_csv(header + rows, reference_date=date(2026, 4, 1))
    assert any(e.code == "too_many_rows" for e in res_many.errors)


def test_lab_csv_parser_blocks_formula_injection_while_allowing_negative_coords() -> None:
    malicious_csv = (
        "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,"
        "lab_name,lab_report_id,lab_method,notes,ph\n"
        "=CMD,2026-03-10,-93.625,-34.603,0,15,Good Lab,R-1,H2O,Valid note,7.1\n"
        "S-02,2026-03-10,-93.625,-34.603,0,15,+SUM(1;2),R-2,H2O,Note,7.1\n"
        "S-03,2026-03-10,-93.625,-34.603,0,15,Lab,-1+1,H2O,Note,7.1\n"
        "S-04,2026-03-10,-93.625,-34.603,0,15,Lab,R-4,@SUM(A1),Note,7.1\n"
        "S-05,2026-03-10,-93.625,-34.603,0,15,Lab,R-5,H2O,\t=HYPERLINK(),7.1\n"
        "S-06,2026-03-10,-93.625,-34.603,0,15,Lab,R-6,H2O, =1+1,7.1\n"
    )
    res = parse_lab_csv(malicious_csv, reference_date=date(2026, 4, 1))
    assert res.valid_rows == []
    err_cols = {(e.row_number, e.column, e.code) for e in res.errors}
    assert (2, "sample_code", "formula_injection") in err_cols
    assert (3, "lab_name", "formula_injection") in err_cols
    assert (4, "lab_report_id", "formula_injection") in err_cols
    assert (5, "lab_method", "formula_injection") in err_cols
    assert (6, "notes", "formula_injection") in err_cols
    assert (7, "notes", "formula_injection") in err_cols

    # Negative coordinates (South/West hemispheres) and hyphenated internal codes remain valid
    south_west_csv = (
        "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,lab_name,notes,ph\n"
        "S-2026-01,2026-03-10,-93.625,-34.603,0,15,Pampa Soil Lab,Topsoil core 1,6.8\n"
    )
    ok_res = parse_lab_csv(south_west_csv, reference_date=date(2026, 4, 1))
    assert ok_res.errors == []
    assert len(ok_res.valid_rows) == 1
    assert ok_res.valid_rows[0].longitude == pytest.approx(-93.625)
    assert ok_res.valid_rows[0].latitude == pytest.approx(-34.603)


def test_nutrient_balance_winter_wheat_and_soybean_and_insufficient_inputs() -> None:
    # Missing yield -> insufficient_inputs
    missing_res = compute_partial_nutrient_balance(
        crop_slug="winter_wheat",
        target_yield_t_ha=None,
        applied_n_kg_ha=120.0,
        applied_p2o5_kg_ha=40.0,
        applied_k2o_kg_ha=30.0,
        area_ha=4.0,
    )
    assert missing_res.status == "insufficient_inputs"
    assert "target_yield_t_ha" in missing_res.missing_inputs
    assert missing_res.lines == []

    # Hand-calculated Winter Wheat 5.0 t/ha over 2.5 ha
    wheat_coeff = CROP_NUTRIENT_REMOVAL_TABLE["winter_wheat"]
    assert wheat_coeff.n_kg_per_tonne == 21.0
    assert wheat_coeff.p2o5_kg_per_tonne == 9.0
    assert wheat_coeff.k2o_kg_per_tonne == 6.0

    wheat_res = compute_partial_nutrient_balance(
        crop_slug="winter_wheat",
        target_yield_t_ha=5.0,
        applied_n_kg_ha=120.0,
        applied_p2o5_kg_ha=40.0,
        applied_k2o_kg_ha=None,  # explicitly omitted -> must remain None, not 0.0
        area_ha=2.5,
    )
    assert wheat_res.status == "computed"
    assert wheat_res.nitrogen_fixing is False
    assert wheat_res.missing_inputs == ["applied_k2o_kg_ha"]

    by_nut = {line.nutrient: line for line in wheat_res.lines}
    # N: removal = 5 * 21 = 105 kg/ha; net = 120 - 105 = +15 kg/ha (+37.5 kg parcel)
    assert by_nut["N"].crop_removal_kg_ha == pytest.approx(105.0)
    assert by_nut["N"].crop_removal_parcel_kg == pytest.approx(262.5)
    assert by_nut["N"].net_balance_kg_ha == pytest.approx(15.0)
    assert by_nut["N"].net_balance_parcel_kg == pytest.approx(37.5)

    # P2O5: removal = 5 * 9 = 45 kg/ha; net = 40 - 45 = -5 kg/ha (-12.5 kg parcel)
    assert by_nut["P2O5"].crop_removal_kg_ha == pytest.approx(45.0)
    assert by_nut["P2O5"].net_balance_kg_ha == pytest.approx(-5.0)
    assert by_nut["P2O5"].net_balance_parcel_kg == pytest.approx(-12.5)

    # K2O: applied omitted -> net_balance remains None
    assert by_nut["K2O"].crop_removal_kg_ha == pytest.approx(30.0)
    assert by_nut["K2O"].applied_kg_ha is None
    assert by_nut["K2O"].net_balance_kg_ha is None

    # Soybean 3.0 t/ha with explicit 0.0 kg/ha across N, P2O5, K2O (never treated as missing!)
    soy_res = compute_partial_nutrient_balance(
        crop_slug="soybean",
        target_yield_t_ha=3.0,
        applied_n_kg_ha=0.0,
        applied_p2o5_kg_ha=0.0,
        applied_k2o_kg_ha=0.0,
        area_ha=1.0,
    )
    assert soy_res.status == "computed"
    assert soy_res.nitrogen_fixing is True
    assert soy_res.missing_inputs == []
    assert any("nitrogen-fixing legume" in a for a in soy_res.assumptions)
    soy_by_nut = {line.nutrient: line for line in soy_res.lines}
    assert soy_by_nut["N"].crop_removal_kg_ha == pytest.approx(180.0)
    assert soy_by_nut["N"].applied_kg_ha == pytest.approx(0.0)
    assert soy_by_nut["N"].net_balance_kg_ha == pytest.approx(-180.0)
    assert soy_by_nut["P2O5"].net_balance_kg_ha == pytest.approx(-40.5)
    assert soy_by_nut["K2O"].net_balance_kg_ha == pytest.approx(-63.0)
