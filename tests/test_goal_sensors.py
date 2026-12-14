"""Goal and remaining sensors, and the device they share. Invented data only."""

from datetime import timedelta

import pytest

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType

from custom_components.myfitnesspal.client import MfpUnavailable
from custom_components.myfitnesspal.const import DOMAIN
from custom_components.myfitnesspal.sensor import GOAL_SENSORS

from test_coordinator import (  # noqa: F401  (setup is a fixture)
    HOUR,
    USER,
    _client,
    _refresh,
    _state,
    setup,
)

MACRO_GOALS = {
    "energy": 2000,
    "carbohydrates": 250,
    "protein": 100,
    "fat": 70,
}


def _food(**nutrients):
    return [
        {
            "id": "f1",
            "meal_name": "Lunch",
            "food": {"description": "Example Stew"},
            "nutritional_contents": {
                key: {"value": value} for key, value in nutrients.items()
            },
        }
    ]


def _run(calories):
    return {
        "id": "e1",
        "exercise": {"description": "Example Jog", "type": "cardio"},
        "energy": {"value": calories, "unit": "calories"},
        "duration": 1800,
    }


def _client_with(food=None, exercise=None, goal=None):
    client = _client()
    client.diary.return_value = (
        _food(energy=300) if food is None else food,
        exercise or [],
    )
    client.goals.return_value = {"default_goal": goal or {"energy": 2000}}
    return client


def _value(hass, key):
    return _state(hass, key).state


async def test_goal_and_remaining_with_food_logged(hass, setup):
    await setup(_client_with())

    goal = _state(hass, "calorie_goal")
    assert float(goal.state) == 2000.0
    assert goal.attributes["unit_of_measurement"] == "kcal"
    assert goal.attributes["state_class"] == "measurement"
    remaining = _state(hass, "calories_remaining")
    assert float(remaining.state) == 1700.0
    assert remaining.attributes["unit_of_measurement"] == "kcal"
    assert remaining.attributes["state_class"] == "measurement"


async def test_an_empty_day_leaves_the_whole_goal(hass, setup):
    await setup(_client_with(food=[]))

    assert float(_value(hass, "calorie_goal")) == 2000.0
    assert float(_value(hass, "calories_remaining")) == 2000.0


async def test_remaining_is_negative_over_the_goal(hass, setup):
    await setup(_client_with(food=_food(energy=2500)))

    assert float(_value(hass, "calories_remaining")) == -500.0


async def test_exercise_raises_the_goal_and_the_remaining(hass, setup):
    goal = {"energy": 2000, "assign_exercise_energy": "on"}
    await setup(_client_with(exercise=[_run(400)], goal=goal))

    sensor = _state(hass, "calorie_goal")
    assert float(sensor.state) == 2400.0
    assert sensor.attributes["base_goal"] == 2000.0
    assert sensor.attributes["goal_adjustment"] == "applied"
    assert float(_value(hass, "calories_remaining")) == 2100.0


async def test_calorie_goal_attributes(hass, setup):
    entry = await setup(_client_with())

    attrs = _state(hass, "calorie_goal").attributes
    data = entry.runtime_data.data
    assert attrs["base_goal"] == 2000.0
    assert attrs["goal_adjustment"] == data.goal_adjustment_state
    assert attrs["goal_source"] == "default"
    assert attrs["date"] == "2026-03-10"
    assert set(_state(hass, "calories_remaining").attributes) >= {"date"}
    assert "base_goal" not in _state(hass, "calories_remaining").attributes
    assert "goal_source" not in _state(hass, "calories_remaining").attributes


async def test_goal_is_unavailable_when_goals_failed_and_nothing_is_kept(hass, setup):
    client = _client_with()
    client.goals.side_effect = MfpUnavailable("down")
    await setup(client)

    assert _value(hass, "calorie_goal") == "unavailable"
    assert _value(hass, "calories_remaining") == "unavailable"
    # The diary itself is still fine.
    assert _value(hass, "calories") == "300.0"


async def test_remaining_is_unavailable_when_the_diary_is_gone(hass, setup, freezer):
    client = _client_with()
    entry = await setup(client)
    client.diary.side_effect = MfpUnavailable("down")

    freezer.tick(HOUR + timedelta(seconds=1))
    await _refresh(hass, entry)

    assert _value(hass, "calories_remaining") == "unavailable"
    assert float(_value(hass, "calorie_goal")) == 2000.0


async def test_unknown_when_goals_lack_the_nutrient(hass, setup):
    entry = await setup(_client_with(food=_food(energy=300, protein=20)))
    registry = er.async_get(hass)
    for key in ("protein_goal", "protein_remaining"):
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{USER}_{key}")
        registry.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert _value(hass, "protein_goal") == "unknown"
    assert _value(hass, "protein_remaining") == "unknown"
    assert float(_value(hass, "calorie_goal")) == 2000.0


MACRO_KEYS = (
    "carbohydrates_goal",
    "carbohydrates_remaining",
    "protein_goal",
    "protein_remaining",
    "fat_goal",
    "fat_remaining",
)


async def test_macro_sensors_are_disabled_until_enabled(hass, setup):
    client = _client_with(
        food=_food(energy=300, carbohydrates=100, protein=30, fat=20),
        goal=MACRO_GOALS,
    )
    entry = await setup(client)
    registry = er.async_get(hass)

    for key in MACRO_KEYS:
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{USER}_{key}")
        assert entity_id is not None
        assert registry.async_get(entity_id).disabled_by is er.RegistryEntryDisabler.INTEGRATION
        assert hass.states.get(entity_id) is None
        registry.async_update_entity(entity_id, disabled_by=None)

    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    expected = {
        "carbohydrates_goal": 250.0,
        "carbohydrates_remaining": 150.0,
        "protein_goal": 100.0,
        "protein_remaining": 70.0,
        "fat_goal": 70.0,
        "fat_remaining": 50.0,
    }
    for key, value in expected.items():
        state = _state(hass, key)
        assert float(state.state) == value, key
        assert state.attributes["unit_of_measurement"] == "g"
        assert set(state.attributes) - {
            "unit_of_measurement",
            "state_class",
            "icon",
            "friendly_name",
        } == {"date"}


def test_goal_sensor_set_is_the_expected_one():
    assert {d.key for d in GOAL_SENSORS} == {
        "calorie_goal",
        "calories_remaining",
        *MACRO_KEYS,
    }
    enabled = {d.key for d in GOAL_SENSORS if d.entity_registry_enabled_default}
    assert enabled == {"calorie_goal", "calories_remaining"}


async def test_one_service_device_holds_the_button_and_the_sensors(hass, setup):
    entry = await setup(_client_with())

    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    device = dr.async_get(hass).async_get(entities[0].device_id)
    assert device is not None
    assert device.identifiers == {(DOMAIN, USER)}
    assert device.entry_type is DeviceEntryType.SERVICE
    assert device.name == "MyFitnessPal"
    assert device.manufacturer == "MyFitnessPal"

    assert {e.device_id for e in entities} == {device.id}
    assert any(e.domain == "button" for e in entities)
    assert sum(e.domain == "sensor" for e in entities) > len(GOAL_SENSORS)


@pytest.mark.parametrize(
    "key",
    ["calories", "carbohydrates", "protein", "fat", "water", "diary", "exercise_diary"],
)
async def test_existing_unique_ids_are_unchanged(hass, setup, key):
    entry = await setup(_client_with())

    unique_ids = {
        e.unique_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }
    assert f"{USER}_{key}" in unique_ids
    assert f"{USER}_refresh" in unique_ids
