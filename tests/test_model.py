"""Static guard for the pure data-handling module."""

from __future__ import annotations

import ast
from pathlib import Path

MODEL = Path(__file__).parents[1] / "custom_components" / "myfitnesspal" / "model.py"


def test_model_imports_no_homeassistant_or_mfp_api() -> None:
    tree = ast.parse(MODEL.read_text(encoding="utf-8"))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            imported.append(node.module or "")
    for name in imported:
        root = name.split(".")[0]
        assert root not in {"homeassistant", "mfp_api"}, name


def test_every_nutrient_sensor_is_zeroed_on_an_empty_day() -> None:
    from custom_components.myfitnesspal import model
    from custom_components.myfitnesspal.sensor import PRIMARY_SENSORS, SECONDARY_SENSORS

    sensor_keys = {d.nutrient_key for d in (*PRIMARY_SENSORS, *SECONDARY_SENSORS)}
    assert set(model.SENSOR_NUTRIENT_KEYS) == sensor_keys
    assert model._day_totals([]) == dict.fromkeys(sensor_keys, 0.0)


def _food(energy=None, **extra):
    contents = dict(extra)
    if energy is not None:
        contents["energy"] = energy
    return {"id": "f", "nutritional_contents": contents}


def test_a_food_with_no_energy_value_does_not_make_the_total_unknown() -> None:
    from custom_components.myfitnesspal import model

    base = _food({"value": 300}, protein={"value": 10})
    for energy in ({"value": None}, {"value": None, "unit": "calories"}):
        totals = model._sum_totals([base, _food(energy, protein={"value": 5})])
        assert totals["energy"] == 300.0
        assert totals["protein"] == 15.0


def test_a_food_with_only_a_missing_energy_value_leaves_energy_out() -> None:
    from custom_components.myfitnesspal import model

    totals = model._sum_totals([_food({"value": None}, protein={"value": 5})])
    assert "energy" not in totals
    assert totals["protein"] == 5.0


def test_an_energy_with_an_unreadable_unit_still_makes_the_total_unknown() -> None:
    from custom_components.myfitnesspal import model

    unreadable = _food({"value": 100, "unit": "joules"})
    totals = model._sum_totals([_food({"value": 300}), unreadable])
    assert "energy" not in totals
