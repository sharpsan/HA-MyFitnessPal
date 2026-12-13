"""Import, manifest and strings consistency checks."""

import json
from pathlib import Path

import custom_components.myfitnesspal as integration
from custom_components.myfitnesspal import const
from custom_components.myfitnesspal.sensor import SENSORS

PKG = Path(integration.__file__).parent


def _load(name):
    return json.loads((PKG / name).read_text(encoding="utf-8"))


def test_domain_matches_manifest_and_directory():
    manifest = _load("manifest.json")
    assert manifest["domain"] == const.DOMAIN == PKG.name


def test_manifest_requirements_present():
    manifest = _load("manifest.json")
    assert any(r.startswith("mfp-api") for r in manifest["requirements"])


def test_strings_cover_every_sensor_translation_key():
    sensors = _load("strings.json")["entity"]["sensor"]
    keys = {d.translation_key for d in SENSORS}
    keys |= {"water", "diary", "exercise_calories", "exercise_duration", "exercise_diary"}
    assert keys <= set(sensors)
    assert all("name" in sensors[k] for k in keys)


def test_sensor_keys_unique():
    keys = [d.key for d in SENSORS]
    assert len(keys) == len(set(keys))
