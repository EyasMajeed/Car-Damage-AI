import csv
import os
import shutil

import pytest

import cost


@pytest.fixture
def data_dir(tmp_path):
    """Real prices.csv and part_mapping.csv, with a small known part_prices.csv."""
    for name in ("prices.csv", "part_mapping.csv"):
        shutil.copy(os.path.join(cost.DATA_DIR, name), tmp_path / name)
    with open(tmp_path / "part_prices.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["part_group", "car", "aftermarket_price_sar", "genuine_price_sar", "source", "url", "date", "notes"])
        w.writerow(["headlight", "Toyota Camry 2020", "715", "3,033", "Speero", "u1", "", ""])
        w.writerow(["headlight", "Hyundai Elantra 2020", "500", "2,000", "Speero", "u2", "", ""])
        w.writerow(["bumper", "Toyota Camry 2020", "300", "1,200", "Speero", "u3", "", ""])
        w.writerow(["rear_bumper", "Toyota Camry 2020", "200", "900", "Speero", "u4", "", ""])
        w.writerow(["windshield", "Toyota Camry 2020", "not found", "", "Speero", "", "", ""])
    cost._load.cache_clear()
    yield str(tmp_path)
    cost._load.cache_clear()


@pytest.mark.parametrize("area, expected", [(0, "minor"), (19.9, "minor"), (20, "moderate"),
                                            (50, "moderate"), (50.1, "severe"), (100, "severe")])
def test_severity_limits(area, expected):
    assert cost.severity_from_area(area) == expected


def test_minor_dent_on_bumper_uses_sama_light_damage(data_dir):
    r = cost.estimate("front_bumper", "dent", 10, data_dir)
    assert (r["severity"], r["action"], r["min_sar"], r["max_sar"]) == ("minor", "repair", 800, 800)


def test_moderate_scratch_on_rear_door(data_dir):
    r = cost.estimate("rear_door", "scratch", 35, data_dir)
    assert (r["action"], r["min_sar"]) == ("repair", 1000)


def test_severe_damage_adds_labour_and_part(data_dir):
    r = cost.estimate("front_bumper", "dent", 70, data_dir)
    assert r["action"] == "replace"
    assert (r["min_sar"], r["max_sar"]) == (700 + 300, 700 + 1200)


def test_rear_bumper_uses_its_own_part_price(data_dir):
    r = cost.estimate("rear_bumper", "dent", 70, data_dir)
    assert (r["min_sar"], r["max_sar"]) == (700 + 200, 700 + 900)


def test_severe_damage_without_part_price_is_labour_only(data_dir):
    r = cost.estimate("hood", "dent", 80, data_dir)
    assert (r["min_sar"], r["max_sar"]) == (1000, 1000)
    assert "Labour only" in r["note"]


def test_broken_lamp_is_replaced_with_part_price_range(data_dir):
    r = cost.estimate("headlight", "lamp_broken", 5, data_dir)
    assert (r["action"], r["min_sar"], r["max_sar"]) == ("replace", 500, 3033)


def test_minor_windshield_crack_is_repaired(data_dir):
    r = cost.estimate("windshield", "crack", 5, data_dir)
    assert (r["action"], r["min_sar"]) == ("repair", 180)


def test_large_windshield_crack_without_part_price_has_no_price(data_dir):
    r = cost.estimate("windshield", "crack", 60, data_dir)
    assert r["action"] == "no price available"
    assert r["min_sar"] is None


def test_flat_tire_uses_tire_price(data_dir):
    r = cost.estimate("front_wheel", "tire_flat", 40, data_dir)
    assert (r["action"], r["min_sar"], r["max_sar"]) == ("replace", 494.5, 641.24)


def test_part_without_own_price_uses_general_fallback(data_dir):
    r = cost.estimate("grille", "dent", 30, data_dir)
    assert (r["min_sar"], r["max_sar"]) == (700, 1650)
    assert "Fallback" in r["note"]


def test_priced_group_without_matching_row_falls_back(data_dir):
    r = cost.estimate("mirror", "dent", 10, data_dir)
    assert (r["min_sar"], r["max_sar"]) == (550, 1500)
    assert "general price" in r["note"]


def test_unknown_part_name_uses_general_fallback(data_dir):
    r = cost.estimate("unknown", "dent", 10, data_dir)
    assert (r["min_sar"], r["max_sar"]) == (550, 1500)


def test_license_plate_is_not_priced(data_dir):
    r = cost.estimate("license_plate", "scratch", 10, data_dir)
    assert r["action"] == "no price available"


def test_every_price_has_a_source(data_dir):
    for args in [("front_bumper", "dent", 10), ("headlight", "lamp_broken", 5), ("front_wheel", "tire_flat", 40)]:
        r = cost.estimate(*args, data_dir)
        assert r["sources"] and all(s["source"] for s in r["sources"])


def test_real_tables_load_and_answer():
    cost._load.cache_clear()
    r = cost.estimate("hood", "scratch", 10)
    assert r["min_sar"] == 1200
