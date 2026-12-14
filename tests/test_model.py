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
