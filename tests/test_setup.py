"""Config-entry setup with the mfp_api client fully mocked."""

from unittest.mock import MagicMock, patch

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.myfitnesspal.const import (
    CONF_DOMAIN_USER_ID,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from custom_components.myfitnesspal.sensor import PRIMARY_SENSORS


def _mock_client():
    client = MagicMock()
    client.get_food_diary.return_value = [
        {
            "id": "f1",
            "meal_name": "Breakfast",
            "food": {"description": "Example Oatmeal"},
            "nutritional_contents": {
                "energy": {"value": 300},
                "protein": {"value": 10},
                "fiber": {"value": 0},
            },
        }
    ]
    client.get_goals.return_value = {"default_goal": {"energy": 2000}}
    client.get_water.return_value = {"value": 500}
    client.get_exercise_diary.return_value = []
    client._session.user_token.refresh_token = "example-refresh-token"
    return client


async def test_setup_creates_sensors(hass: HomeAssistant):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="example@example.invalid",
        data={
            "username": "example@example.invalid",
            CONF_DOMAIN_USER_ID: "example-user-id",
            CONF_REFRESH_TOKEN: "example-refresh-token",
        },
    )
    entry.add_to_hass(hass)
    # The manifest depends on the frontend, whose assets aren't installed here.
    hass.config.components.add("frontend")

    with (
        patch("custom_components.myfitnesspal.coordinator.MfpAuth"),
        patch(
            "custom_components.myfitnesspal.coordinator.MfpClient",
            return_value=_mock_client(),
        ),
        patch("custom_components.myfitnesspal.async_setup", return_value=True),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        assert entry.state is ConfigEntryState.LOADED

        registry = er.async_get(hass)
        unique_ids = {
            e.unique_id
            for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        }
        assert "example-user-id_calories" in unique_ids
        assert "example-user-id_water" in unique_ids
        assert "example-user-id_diary" in unique_ids
        assert "example-user-id_exercise_diary" in unique_ids

        def state_of(suffix):
            # Look up by unique_id: entity_ids depend on translation loading.
            entity_id = registry.async_get_entity_id(
                "sensor", DOMAIN, f"example-user-id_{suffix}"
            )
            assert entity_id is not None
            return hass.states.get(entity_id)

        calories = state_of("calories")
        assert calories is not None and float(calories.state) == 300.0
        assert calories.attributes["goal"] == 2000.0
        assert calories.attributes["remaining"] == 1700.0
        assert state_of("water").state == "500.0"
        # Disabled-by-default secondary sensors are registered but have no state.
        sodium_id = registry.async_get_entity_id(
            "sensor", DOMAIN, "example-user-id_sodium"
        )
        assert sodium_id is not None
        assert hass.states.get(sodium_id) is None
        assert len(PRIMARY_SENSORS) == 6

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
