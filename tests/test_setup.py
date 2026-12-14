"""Config-entry setup with the client fully mocked."""

import logging
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

import custom_components.myfitnesspal as integration
from custom_components.myfitnesspal.const import (
    CONF_DOMAIN_USER_ID,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from custom_components.myfitnesspal.sensor import PRIMARY_SENSORS


def _mock_client():
    client = MagicMock()
    food = [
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
    client.diary.return_value = (food, [])
    client.goals.return_value = {"default_goal": {"energy": 2000}}
    client.water_ml.return_value = 500.0
    client.refresh_token = "example-refresh-token"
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
        patch(
            "custom_components.myfitnesspal.coordinator.Client",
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


# The card's setup ------------------------------------------------------------


def _manifest_version():
    manifest = Path(integration.__file__).parent / "manifest.json"
    return re.search(r'"version":\s*"([^"]+)"', manifest.read_text("utf-8")).group(1)


async def test_async_setup_registers_the_card_and_adds_its_address(hass):
    register = AsyncMock()
    hass.http = SimpleNamespace(async_register_static_paths=register)

    with patch("custom_components.myfitnesspal.add_extra_js_url") as add:
        assert await integration.async_setup(hass, {}) is True

    register.assert_awaited_once()
    (configs,) = register.await_args.args
    assert [(c.url_path, Path(c.path).name) for c in configs] == [
        ("/myfitnesspal_static", "frontend")
    ]
    add.assert_called_once()
    assert add.call_args.args[0] is hass
    assert re.fullmatch(
        r"/myfitnesspal_static/ha-myfitnesspal-card\.js\?v="
        + re.escape(_manifest_version())
        + r"-[0-9a-f]+",
        add.call_args.args[1],
    )


@pytest.mark.parametrize("error", [ValueError, OSError, RuntimeError])
async def test_async_setup_survives_a_card_that_cannot_be_registered(
    hass, caplog, error
):
    register = AsyncMock(side_effect=error("/some/private/path secret detail"))
    hass.http = SimpleNamespace(async_register_static_paths=register)

    with (
        patch("custom_components.myfitnesspal.add_extra_js_url") as add,
        caplog.at_level(logging.DEBUG),
    ):
        assert await integration.async_setup(hass, {}) is True

    add.assert_not_called()
    errors = [
        r
        for r in caplog.records
        if r.name == "custom_components.myfitnesspal" and r.levelno >= logging.ERROR
    ]
    assert len(errors) == 1
    message = errors[0].getMessage()
    assert error.__name__ in message
    assert "secret detail" not in message and "/some/private/path" not in message
    assert errors[0].exc_info is None


async def test_async_setup_survives_a_failure_after_the_path_is_registered(
    hass, caplog
):
    hass.http = SimpleNamespace(async_register_static_paths=AsyncMock())

    with (
        patch(
            "custom_components.myfitnesspal.add_extra_js_url",
            side_effect=RuntimeError("secret detail"),
        ),
        caplog.at_level(logging.DEBUG),
    ):
        assert await integration.async_setup(hass, {}) is True

    assert "RuntimeError" in caplog.text
    assert "secret detail" not in caplog.text
