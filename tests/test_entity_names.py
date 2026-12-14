"""Entities are named in the language Home Assistant is set to."""

from unittest.mock import MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.myfitnesspal.const import (
    CONF_DOMAIN_USER_ID,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)

USER = "example-user-id"


def _client():
    client = MagicMock()
    client.diary.return_value = (
        [
            {
                "id": "f1",
                "meal_name": "Breakfast",
                "food": {"description": "Example Oatmeal"},
                "nutritional_contents": {"energy": {"value": 300}},
            }
        ],
        [],
    )
    client.goals.return_value = {"default_goal": {"energy": 2000}}
    client.water_ml.return_value = 500.0
    client.refresh_token = "example-refresh-token"
    return client


async def _entities(hass: HomeAssistant, language: str):
    hass.config.language = language
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="example@example.invalid",
        data={
            "username": "example@example.invalid",
            CONF_DOMAIN_USER_ID: USER,
            CONF_REFRESH_TOKEN: "example-refresh-token",
        },
    )
    entry.add_to_hass(hass)
    hass.config.components.add("frontend")
    with (
        patch(
            "custom_components.myfitnesspal.coordinator.Client",
            new=MagicMock(return_value=_client()),
        ),
        patch("custom_components.myfitnesspal.async_setup", return_value=True),
        patch(
            "custom_components.myfitnesspal.async_track_time_change",
            return_value=lambda: None,
        ),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    registry = er.async_get(hass)

    def find(domain, unique_id):
        entity_id = registry.async_get_entity_id(domain, DOMAIN, unique_id)
        assert entity_id is not None
        return entity_id, hass.states.get(entity_id)

    return find


@pytest.mark.parametrize(
    ("language", "name", "refresh"),
    [("en", "Calories", "Refresh"), ("sv", "Kalorier", "Uppdatera")],
)
async def test_entities_are_named_in_the_homeassistant_language(
    hass, language, name, refresh
):
    find = await _entities(hass, language)

    entity_id, state = find("sensor", f"{USER}_calories")
    assert state.attributes["friendly_name"] == f"MyFitnessPal {name}"
    assert entity_id == f"sensor.myfitnesspal_{name.lower()}"

    entity_id, state = find("button", f"{USER}_refresh")
    assert state.attributes["friendly_name"] == f"MyFitnessPal {refresh}"
    assert entity_id == f"button.myfitnesspal_{refresh.lower()}"
