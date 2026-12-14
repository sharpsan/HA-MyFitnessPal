"""Probes that pin down what the integration does today, bugs included.

Each test reproduces one known defect and asserts the CURRENT behavior.
When a defect is fixed its probe must fail; flip or delete it in the same
change. All data is invented; nothing touches the network (the login
probe uses httpx.MockTransport).
"""

from unittest.mock import MagicMock, patch

import httpx
from mfp_api import MfpAuth, MfpAuthError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.json import json_bytes

from custom_components.myfitnesspal import model as coord
from custom_components.myfitnesspal.client import MfpRejected
from custom_components.myfitnesspal.const import (
    CONF_DOMAIN_USER_ID,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)

USER = "example-user-id"
OLD_TOKEN = "example-refresh-token"


def _client(food=None, goals=None):
    client = MagicMock()
    if food is None:
        food = [
            {
                "id": "f1",
                "meal_name": "Breakfast",
                "food": {"description": "Example Oatmeal"},
                "nutritional_contents": {"energy": {"value": 300}},
            }
        ]
    client.diary.return_value = (food, [])
    client.goals.return_value = goals or {"default_goal": {"energy": 2000}}
    client.water_ml.return_value = 500.0
    client.refresh_token = OLD_TOKEN
    return client


@pytest.fixture
def setup(hass: HomeAssistant):
    """Return a function that sets the entry up against a given fake client."""
    patches = []

    async def _setup(client):
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="example@example.invalid",
            data={
                "username": "example@example.invalid",
                CONF_DOMAIN_USER_ID: USER,
                CONF_REFRESH_TOKEN: OLD_TOKEN,
            },
        )
        entry.add_to_hass(hass)
        hass.config.components.add("frontend")
        for target, kwargs in (
            (
                "custom_components.myfitnesspal.coordinator.Client",
                {"return_value": client},
            ),
            ("custom_components.myfitnesspal.async_setup", {"return_value": True}),
        ):
            p = patch(target, **kwargs)
            p.start()
            patches.append(p)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    yield _setup
    for p in patches:
        p.stop()


def _state(hass, suffix):
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{USER}_{suffix}")
    assert entity_id is not None
    return hass.states.get(entity_id)


# known defect: a day with no entries reads as unknown, not zero ---------------


async def test_empty_day_is_unknown_not_zero(hass, setup):
    client = _client(food=[])
    entry = await setup(client)
    assert entry.state is ConfigEntryState.LOADED

    calories = _state(hass, "calories")
    assert calories.state == "unknown"
    assert calories.attributes["goal"] == 2000.0
    assert "remaining" not in calories.attributes
    assert _state(hass, "diary").attributes["remaining"] == {}


# known defect: percentage and assign-value guesses in goal parsing ------------


def test_percentage_guess():
    assert coord._percentage_fraction(50) == 0.5
    assert coord._percentage_fraction(1) == 1  # 1 % read as 100 %
    assert coord._percentage_fraction(0.5) == 0.5  # 0.5 % read as 50 %


def test_unrecognized_assign_value_counts_as_on():
    assert coord._assigns_exercise_energy({"assign_exercise_energy": "anything"})
    assert not coord._assigns_exercise_energy({})


# known defect: diary attributes, recorder exclusions and goal handling --------

_NUTRIENTS = (
    "energy carbohydrates protein fat fiber sugar saturated_fat "
    "polyunsaturated_fat monounsaturated_fat trans_fat cholesterol sodium "
    "potassium added_sugars vitamin_a vitamin_c calcium iron"
).split()


def _invented_entry(i):
    return {
        "id": f"00000000-0000-4000-8000-{i:012d}",
        "meal_name": "Breakfast",
        "food": {"description": f"Example Food Number {i}", "brand_name": "Example"},
        "servings": 1.5,
        "serving_size": {"value": 100.0, "unit": "gram", "gram_weight": 100.0},
        "nutritional_contents": {
            name: {"value": 12.5, "unit": "x"} for name in _NUTRIENTS
        },
    }


def _diary_attr_bytes(count):
    raw = [_invented_entry(i) for i in range(count)]
    totals = coord._sum_totals(raw)
    return len(
        json_bytes(
            {
                "date": "2026-01-01",
                "entries": coord._normalize_entries(raw),
                "totals": totals,
                "base_goals": totals,
                "goals": totals,
                "goal_source": "default",
                "goal_adjustment_calories": 0.0,
                "remaining": totals,
                "water_ml": 500.0,
            }
        )
    )


def test_diary_attributes_pass_the_recorder_limit():
    from homeassistant.components.recorder.db_schema import MAX_STATE_ATTRS_BYTES

    first_over = next(
        n for n in range(1, 200) if _diary_attr_bytes(n) > MAX_STATE_ATTRS_BYTES
    )
    print(f"\nrecorder limit {MAX_STATE_ATTRS_BYTES} B passed at {first_over} entries")
    print(f"per entry: {_diary_attr_bytes(11) - _diary_attr_bytes(10)} B")
    assert 15 <= first_over <= 60


def test_diary_sensors_exclude_nothing_from_the_recorder():
    from custom_components.myfitnesspal import sensor

    for cls in (sensor.MyFitnessPalDiarySensor, sensor.MyFitnessPalExerciseDiarySensor):
        assert cls._unrecorded_attributes == frozenset()


# Found by the independent audit ----------------------------------------------


def test_goal_settings_leak_into_goals_as_nutrients():
    from datetime import date

    raw = {
        "default_goal": {
            "energy": {"value": 2000, "unit": "calories"},
            "assign_exercise_energy": True,
            "exercise_protein_percentage": 20,
        }
    }
    goals, _source, _config = coord._effective_goals(raw, date(2026, 1, 1))
    assert goals == {
        "energy": 2000.0,
        "assign_exercise_energy": 1.0,
        "exercise_protein_percentage": 20.0,
    }


async def test_polling_stops_after_an_auth_failure(hass, setup):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    assert coordinator._unsub_refresh is not None

    client.diary.side_effect = MfpRejected("refused")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert coordinator._unsub_refresh is None


def test_login_outage_is_reported_as_bad_credentials():
    """mfp_api raises MfpAuthError for a 503 at sign-in; the flow maps it to invalid_auth."""
    auth = MfpAuth(
        httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(503, text="down")),
            base_url="https://example.invalid",
        )
    )
    with pytest.raises(MfpAuthError):
        auth.login("example@example.invalid", "example-password")
