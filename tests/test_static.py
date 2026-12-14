"""Import, manifest and strings consistency checks."""

import json
import re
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


def test_only_client_imports_the_library():
    offenders = [
        path.name
        for path in PKG.glob("*.py")
        if path.name != "client.py"
        and re.search(r"^\s*(?:from|import)\s+mfp_api\b", path.read_text(encoding="utf-8"), re.M)
    ]
    assert offenders == []


def _paths(node, prefix=()):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _paths(value, (*prefix, key))
    else:
        yield prefix


def test_entity_translations_match_strings():
    strings = set(_paths(_load("strings.json")["entity"]))
    swedish = set(_paths(_load("translations/sv.json")["entity"]))
    assert strings - swedish == set()
    assert swedish - strings == set()


def test_the_card_address_carries_the_version_and_a_file_stamp():
    from custom_components.myfitnesspal import card_url

    first = card_url("1.2.3", 0x1F)
    assert first == "/myfitnesspal_static/ha-myfitnesspal-card.js?v=1.2.3-1f"
    assert card_url("1.2.3", 0x20) != first
    assert card_url("1.2.4", 0x1F) != first


def test_english_translations_are_a_copy_of_strings():
    # Home Assistant loads only translations/<language>.json for a custom
    # integration, so English names come from this copy.
    assert _load("translations/en.json") == _load("strings.json")
