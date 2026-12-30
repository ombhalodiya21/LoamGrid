# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from decimal import Decimal

import pytest

from loamgrid_core.models.vra import VraRateUnit
from loamgrid_core.vra import (
    InventoryLotInput,
    IsoxmlPrescriptionMeta,
    IsoxmlZoneInput,
    build_taskdata_xml,
    compute_iso_pdv_value,
    compute_prescription_totals,
    evaluate_inventory_sanity,
    package_isoxml_zip,
    render_prescription_summary_txt,
)


def test_decimal_prescription_totals_and_incomplete_rate_gating() -> None:
    res = compute_prescription_totals(
        [
            (Decimal("3.3333"), Decimal("120.5000")),
            (Decimal("4.1667"), Decimal("185.2500")),
            (Decimal("2.5000"), Decimal("240.0000")),
        ],
        VraRateUnit.KG_HA,
    )
    assert res.total_area_ha == Decimal("10.0000")
    assert res.total_product_unit == "kg"
    assert res.zone_total_quantities == [
        Decimal("401.6627"),
        Decimal("771.8812"),
        Decimal("600.0000"),
    ]
    assert res.total_product_quantity == Decimal("1773.5439")
    assert res.weighted_avg_rate == Decimal("177.3544")

    incomplete = compute_prescription_totals(
        [
            (Decimal("3.5000"), Decimal("150.0000")),
            (Decimal("4.0000"), None),
        ],
        VraRateUnit.KG_HA,
    )
    assert incomplete.total_area_ha == Decimal("7.5000")
    assert incomplete.zone_total_quantities == [Decimal("525.0000"), None]
    assert incomplete.total_product_quantity is None
    assert incomplete.weighted_avg_rate is None


def test_inventory_sanity_conversions_shortfall_expiry_and_multi_currency() -> None:
    today = date(2026, 12, 30)

    # 1. Sufficient with kg <-> g conversion and expired lot exclusion
    lots_kg = [
        InventoryLotInput(
            lot_id="lot-expired",
            batch_code="B-EXP",
            quantity_remaining=Decimal("500.0000"),
            unit_cost=Decimal("1.0000"),
            currency_code="USD",
            purchased_at=date(2026, 1, 10),
            expires_at=date(2026, 12, 20),  # expired
        ),
        InventoryLotInput(
            lot_id="lot-1",
            batch_code="B-001",
            quantity_remaining=Decimal("100.0000"),
            unit_cost=Decimal("1.5000"),
            currency_code="USD",
            purchased_at=date(2026, 10, 1),
            expires_at=date(2027, 1, 5),  # expiring soon (<= 14d)
        ),
        InventoryLotInput(
            lot_id="lot-2",
            batch_code="B-002",
            quantity_remaining=Decimal("100.0000"),
            unit_cost=Decimal("1.8000"),
            currency_code="EUR",
            purchased_at=date(2026, 11, 1),
            expires_at=None,
        ),
    ]
    # Required 150000 g == 150 kg
    res_g = evaluate_inventory_sanity(
        required_quantity=Decimal("150000.0000"),
        total_unit="g",
        catalog_item_unit="kg",
        active_lots=lots_kg,
        today_local=today,
    )
    assert res_g.status == "sufficient"
    assert res_g.available_quantity == Decimal("200000.0000")
    assert res_g.shortfall_quantity == Decimal("0.0000")
    assert res_g.expiring_soon_lot_count == 1
    assert res_g.active_lot_count == 2
    # FIFO cost: 100 kg @ 1.50 USD = 150.00 USD; 50 kg @ 1.80 EUR = 90.00 EUR
    cost_map = {c.currency_code: c.estimated_cost for c in res_g.estimated_costs_by_currency}
    assert cost_map == {"EUR": Decimal("90.00"), "USD": Decimal("150.00")}

    # 2. Deficit with l <-> ml conversion (catalog in ml, prescription in l)
    lots_ml = [
        InventoryLotInput(
            lot_id="lot-ml",
            batch_code="B-ML",
            quantity_remaining=Decimal("50000.0000"),  # 50 L
            unit_cost=None,  # omitted from currency totals
            currency_code="INR",
            purchased_at=date(2026, 11, 15),
            expires_at=None,
        )
    ]
    res_deficit = evaluate_inventory_sanity(
        required_quantity=Decimal("190.0000"),
        total_unit="l",
        catalog_item_unit="ml",
        active_lots=lots_ml,
        today_local=today,
    )
    assert res_deficit.status == "deficit"
    assert res_deficit.available_quantity == Decimal("50.0000")
    assert res_deficit.shortfall_quantity == Decimal("140.0000")
    assert res_deficit.unpriced_lot_count == 1
    assert res_deficit.estimated_costs_by_currency == []

    # 3. Incompatible units (seeds/ha total_unit='unit' vs catalog_item_unit='bag')
    res_incompat = evaluate_inventory_sanity(
        required_quantity=Decimal("80000.0000"),
        total_unit="unit",
        catalog_item_unit="bag",
        active_lots=lots_kg,
        today_local=today,
    )
    assert res_incompat.status == "unit_incompatible"

    # 4. Unlinked input & incomplete rates
    res_unlinked = evaluate_inventory_sanity(
        required_quantity=Decimal("100.0000"),
        total_unit="kg",
        catalog_item_unit=None,
        active_lots=[],
        today_local=today,
    )
    assert res_unlinked.status == "unlinked_input"

    res_incomplete = evaluate_inventory_sanity(
        required_quantity=None,
        total_unit="kg",
        catalog_item_unit="kg",
        active_lots=lots_kg,
        today_local=today,
    )
    assert res_incomplete.status == "incomplete_rates"
    assert res_incomplete.available_quantity == Decimal("200.0000")


def test_isoxml_ddi_scaling_holes_and_roundtrip_validation() -> None:
    assert compute_iso_pdv_value(Decimal("220"), VraRateUnit.KG_HA) == 22_000
    assert compute_iso_pdv_value(Decimal("150"), VraRateUnit.L_HA) == 1_500_000
    assert compute_iso_pdv_value(Decimal("80000"), VraRateUnit.SEEDS_HA) == 8_000

    with pytest.raises(ValueError, match="int32 bounds"):
        compute_iso_pdv_value(Decimal("300000"), VraRateUnit.L_HA)

    parcel_boundary = {
        "type": "Polygon",
        "coordinates": [
            [
                [70.800, 22.300],
                [70.810, 22.300],
                [70.810, 22.310],
                [70.800, 22.310],
                [70.800, 22.300],
            ]
        ],
    }

    # Zone 1 includes an interior hole ring
    zone_1_geom = {
        "type": "MultiPolygon",
        "coordinates": [
            [
                [
                    [70.800, 22.300],
                    [70.806, 22.300],
                    [70.806, 22.310],
                    [70.800, 22.310],
                    [70.800, 22.300],
                ],
                [
                    [70.802, 22.302],
                    [70.804, 22.302],
                    [70.804, 22.304],
                    [70.802, 22.304],
                    [70.802, 22.302],
                ],
            ]
        ],
    }
    zone_2_geom = {
        "type": "MultiPolygon",
        "coordinates": [
            [
                [
                    [70.806, 22.300],
                    [70.810, 22.300],
                    [70.810, 22.310],
                    [70.806, 22.310],
                    [70.806, 22.300],
                ]
            ]
        ],
    }

    # Test 220 kg/ha -> DDI 0006 B="22000"
    xml_kg = build_taskdata_xml(
        IsoxmlPrescriptionMeta(
            farm_name="Gujarat Demo",
            parcel_name="North Block",
            parcel_area_ha=Decimal("10.0000"),
            title="Urea Topdress",
            operation_type="fertilization",
            product_name="Urea 46%",
            rate_unit=VraRateUnit.KG_HA,
            default_out_of_zone_rate=Decimal("0"),
        ),
        parcel_boundary,
        [
            IsoxmlZoneInput(1, "Z1", "Low", Decimal("220"), zone_1_geom),
            IsoxmlZoneInput(2, "Z2", "High", Decimal("140"), zone_2_geom),
        ],
    )
    root = ET.fromstring(xml_kg)
    assert root.tag == "ISO11783_TaskData"
    assert root.attrib["VersionMajor"] == "4"
    assert root.attrib["VersionMinor"] == "3"
    assert "xmlns" not in root.tag

    tzns = {el.attrib["A"]: el for el in root.findall("./TSK/TZN")}
    assert set(tzns.keys()) == {"0", "1", "2"}
    assert tzns["0"].find("PDV").attrib == {"A": "0006", "B": "0", "C": "PDT1", "E": "VPN1"}
    assert tzns["1"].find("PDV").attrib == {"A": "0006", "B": "22000", "C": "PDT1", "E": "VPN1"}

    z1_lsgs = tzns["1"].findall("./PLN/LSG")
    assert [el.attrib["A"] for el in z1_lsgs] == ["1", "2"]
    for lsg in z1_lsgs:
        pts = lsg.findall("PNT")
        assert len(pts) >= 4
        assert (pts[0].attrib["C"], pts[0].attrib["D"]) == (pts[-1].attrib["C"], pts[-1].attrib["D"])

    # Test 150 L/ha -> DDI 0001 B="1500000"
    xml_l = build_taskdata_xml(
        IsoxmlPrescriptionMeta(
            farm_name="Gujarat Demo",
            parcel_name="North Block",
            parcel_area_ha=Decimal("10.0000"),
            title="Foliar Spray",
            operation_type="spraying",
            product_name="Foliar Mix",
            rate_unit=VraRateUnit.L_HA,
            default_out_of_zone_rate=Decimal("0"),
        ),
        parcel_boundary,
        [IsoxmlZoneInput(1, "Z1", "Low", Decimal("150"), zone_1_geom)],
    )
    root_l = ET.fromstring(xml_l)
    assert root_l.find("./TSK/TZN[@A='1']/PDV").attrib["A"] == "0001"
    assert root_l.find("./TSK/TZN[@A='1']/PDV").attrib["B"] == "1500000"

    # Test 80000 seeds/ha -> DDI 000B B="8000"
    xml_seeds = build_taskdata_xml(
        IsoxmlPrescriptionMeta(
            farm_name="Gujarat Demo",
            parcel_name="North Block",
            parcel_area_ha=Decimal("10.0000"),
            title="Maize Seeding",
            operation_type="seeding",
            product_name="Hybrid Seed",
            rate_unit=VraRateUnit.SEEDS_HA,
            default_out_of_zone_rate=Decimal("0"),
        ),
        parcel_boundary,
        [IsoxmlZoneInput(1, "Z1", "Low", Decimal("80000"), zone_1_geom)],
    )
    root_seeds = ET.fromstring(xml_seeds)
    assert root_seeds.find("./TSK/TZN[@A='1']/PDV").attrib["A"] == "000B"
    assert root_seeds.find("./TSK/TZN[@A='1']/PDV").attrib["B"] == "8000"

    # Package ISOXML ZIP and verify deterministic contents
    summary = render_prescription_summary_txt(
        prescription_id="rx-1",
        title="Urea Topdress",
        farm_name="Gujarat Demo",
        parcel_name="North Block",
        zone_map_id="zm-1",
        operation_type="fertilization",
        product_name="Urea 46%",
        rate_unit=VraRateUnit.KG_HA,
        default_out_of_zone_rate=Decimal("0"),
        max_allowed_rate=Decimal("250"),
        total_area_ha=Decimal("10.0000"),
        total_product_quantity=Decimal("1800.0000"),
        weighted_avg_rate=Decimal("180.0000"),
        effective_native_resolution_m=20,
        source_scene_count=4,
        zone_rows=[
            ("Z1", "Low", Decimal("5.0000"), Decimal("220.0000"), Decimal("1100.0000"), "High vigor deficit"),
            ("Z2", "High", Decimal("5.0000"), Decimal("140.0000"), Decimal("700.0000"), None),
        ],
    )
    assert "20 m native Sentinel-2" in summary
    zip_bytes = package_isoxml_zip(xml_kg, summary, b'{"ok":true}', "Attribution text\n")
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        assert set(zf.namelist()) == {
            "TASKDATA/TASKDATA.XML",
            "PRESCRIPTION_SUMMARY.txt",
            "provenance_manifest.json",
            "ATTRIBUTIONS.txt",
        }
        assert ET.fromstring(zf.read("TASKDATA/TASKDATA.XML")).tag == "ISO11783_TaskData"


@pytest.mark.parametrize(
    ("rate_unit", "input_rate", "expected_ddi", "expected_pdv", "expected_vpn_c", "expected_display"),
    [
        (VraRateUnit.KG_HA, Decimal("220"), "0006", "22000", Decimal("0.01"), Decimal("220")),
        (VraRateUnit.G_HA, Decimal("500"), "0006", "50", Decimal("10"), Decimal("500")),
        (VraRateUnit.L_HA, Decimal("150"), "0001", "1500000", Decimal("0.0001"), Decimal("150")),
        (VraRateUnit.ML_HA, Decimal("250"), "0001", "2500", Decimal("0.1"), Decimal("250")),
        (VraRateUnit.SEEDS_HA, Decimal("80000"), "000B", "8000", Decimal("10"), Decimal("80000")),
        (VraRateUnit.UNITS_HA, Decimal("80000"), "000B", "8000", Decimal("10"), Decimal("80000")),
    ],
)
def test_isoxml_vpn_display_scale_all_six_units_lat_lon_and_32_char_designators(
    rate_unit: VraRateUnit,
    input_rate: Decimal,
    expected_ddi: str,
    expected_pdv: str,
    expected_vpn_c: Decimal,
    expected_display: Decimal,
) -> None:
    parcel_boundary = {
        "type": "Polygon",
        "coordinates": [
            [
                [70.800, 22.300],
                [70.810, 22.300],
                [70.810, 22.310],
                [70.800, 22.310],
                [70.800, 22.300],
            ]
        ],
    }
    long_str = "VeryLongFarmOrProductName\x00\nExceedingThirtyTwoCharacters12345"
    xml_bytes = build_taskdata_xml(
        IsoxmlPrescriptionMeta(
            farm_name=long_str,
            parcel_name=long_str,
            parcel_area_ha=Decimal("10.0000"),
            title=long_str,
            operation_type="fertilization_long_operation_name_over_32",
            product_name=long_str,
            rate_unit=rate_unit,
            default_out_of_zone_rate=Decimal("0"),
        ),
        parcel_boundary,
        [IsoxmlZoneInput(1, "Z1", "Very Long Zone Label Over 32 Characters\t!", input_rate, parcel_boundary)],
    )
    root = ET.fromstring(xml_bytes)
    vpn = root.find("./VPN")
    assert vpn is not None
    assert Decimal(vpn.attrib["C"]) == expected_vpn_c

    pdv = root.find("./TSK/TZN[@A='1']/PDV")
    assert pdv is not None
    assert pdv.attrib["A"] == expected_ddi
    assert pdv.attrib["B"] == expected_pdv
    assert Decimal(pdv.attrib["B"]) * Decimal(vpn.attrib["C"]) == expected_display

    # Strict <= 32-char XML designator bounds and zero control characters
    for tag, attr in (
        ("FRM", "B"),
        ("PFD", "C"),
        ("PGP", "B"),
        ("PDT", "B"),
        ("VPN", "E"),
        ("TSK", "B"),
        ("TZN", "B"),
    ):
        for el in root.iter(tag):
            val = el.attrib[attr]
            assert len(val) <= 32
            assert "\x00" not in val and "\n" not in val and "\t" not in val

    # Strict PNT C=lat (22.3x), PNT D=lon (70.8x)
    for pnt in root.iter("PNT"):
        lat_val = float(pnt.attrib["C"])
        lon_val = float(pnt.attrib["D"])
        assert 22.0 <= lat_val <= 23.0
        assert 70.0 <= lon_val <= 71.0


def test_isoxml_quantization_rounding_note_surfaced_in_summary() -> None:
    # 504 g/ha quantizes to PDV B="50" -> 50 * 10 = 500 g/ha (-4 g/ha delta)
    assert compute_iso_pdv_value(Decimal("504"), VraRateUnit.G_HA) == 50
    summary = render_prescription_summary_txt(
        prescription_id="rx-q",
        title="Micronutrient Foliar",
        farm_name="Gujarat Demo",
        parcel_name="North Block",
        zone_map_id="zm-1",
        operation_type="spraying",
        product_name="Chelated Zinc",
        rate_unit=VraRateUnit.G_HA,
        default_out_of_zone_rate=Decimal("0"),
        max_allowed_rate=Decimal("1000"),
        total_area_ha=Decimal("10.0000"),
        total_product_quantity=Decimal("5040.0000"),
        weighted_avg_rate=Decimal("504.0000"),
        effective_native_resolution_m=10,
        source_scene_count=3,
        zone_rows=[
            ("Z1", "Low", Decimal("10.0000"), Decimal("504.0000"), Decimal("5040.0000"), None),
        ],
    )
    assert "ISOXML INTEGER PDV QUANTIZATION NOTES" in summary
    assert "PDV B=50" in summary
    assert "500.0000 g/ha" in summary
