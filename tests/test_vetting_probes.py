"""Probes that pin down what the integration does today, bugs included.

Each test reproduces one known defect and asserts the CURRENT behavior.
When a defect is fixed its probe must fail; flip or delete it in the same
change. All data is invented; nothing touches the network.
"""

from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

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


# Polling after a refusal -------------------------------------------------


async def test_polling_stops_after_an_auth_failure(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    assert coordinator._unsub_refresh is not None

    client.diary.side_effect = MfpRejected("refused")
    freezer.tick(timedelta(minutes=1))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert coordinator._unsub_refresh is None
