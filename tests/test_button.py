"""The Refresh button. Invented data only."""

from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.myfitnesspal.client import MfpUnavailable
from custom_components.myfitnesspal.const import DOMAIN
from tests.test_coordinator import USER, _asked, _client, _refresh, setup  # noqa: F401


def _button_id(hass):
    entity_id = er.async_get(hass).async_get_entity_id(
        "button", DOMAIN, f"{USER}_refresh"
    )
    assert entity_id is not None
    return entity_id


async def _press(hass):
    await hass.services.async_call(
        "button", "press", {"entity_id": _button_id(hass)}, blocking=True
    )
    await hass.async_block_till_done()


async def _after(hass, freezer, delta):
    """Move on, and let the refresh debouncer's short cooldown end."""
    freezer.tick(delta)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=11))
    await hass.async_block_till_done()


async def test_the_button_is_on_the_sensors_device(hass, setup):  # noqa: F811
    await setup()
    entity = er.async_get(hass).async_get(_button_id(hass))
    sensor = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{USER}_diary")

    assert entity.translation_key == "refresh"
    assert entity.entity_category is None
    assert entity.original_icon == "mdi:refresh"
    assert entity.device_id == er.async_get(hass).async_get(sensor).device_id
    assert dr.async_get(hass).async_get(entity.device_id) is not None


async def test_a_press_reads_the_goals_and_refreshes(hass, setup, freezer):  # noqa: F811
    client = _client()
    await setup(client)
    client.reset_mock()

    await _after(hass, freezer, timedelta(seconds=60))
    await _press(hass)

    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_a_press_just_after_setup_is_refused_without_a_request(hass, setup):  # noqa: F811
    client = _client()
    await setup(client)
    client.reset_mock()

    with pytest.raises(HomeAssistantError, match="try again"):
        await _press(hass)

    assert client.method_calls == []


async def test_a_press_after_a_scheduled_update_waits_a_minute_from_it(
    hass, setup, freezer  # noqa: F811
):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(minutes=15))
    await _refresh(hass, entry, spaced=False)
    client.reset_mock()

    # Pressed long after setup, but not a minute after the scheduled update.
    freezer.tick(timedelta(seconds=59))
    with pytest.raises(HomeAssistantError, match="try again"):
        await _press(hass)
    assert client.method_calls == []

    await _after(hass, freezer, timedelta(seconds=1))
    await _press(hass)
    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_a_second_press_within_a_minute_makes_no_request(hass, setup, freezer):  # noqa: F811
    client = _client()
    await setup(client)
    await _after(hass, freezer, timedelta(seconds=60))
    await _press(hass)
    client.reset_mock()

    freezer.tick(timedelta(seconds=59))
    with pytest.raises(HomeAssistantError, match="try again"):
        await _press(hass)

    assert client.method_calls == []


async def test_a_press_after_a_minute_goes_through(hass, setup, freezer):  # noqa: F811
    client = _client()
    await setup(client)
    await _after(hass, freezer, timedelta(seconds=60))
    await _press(hass)
    client.reset_mock()

    await _after(hass, freezer, timedelta(seconds=60))
    await _press(hass)

    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_a_refused_press_does_not_ask_for_the_goals(hass, setup, freezer):  # noqa: F811
    client = _client()
    entry = await setup(client)
    await _after(hass, freezer, timedelta(seconds=60))
    await _press(hass)

    freezer.tick(timedelta(seconds=30))
    with pytest.raises(HomeAssistantError):
        await _press(hass)
    client.reset_mock()

    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]


async def test_a_press_during_a_wait_is_refused_without_a_request(hass, setup, freezer):  # noqa: F811
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpUnavailable("down")
    client.water_ml.side_effect = MfpUnavailable("down")
    freezer.tick(timedelta(minutes=1))
    await _refresh(hass, entry, spaced=False)
    client.diary.side_effect = None
    client.water_ml.side_effect = None
    client.reset_mock()

    # The wait ends at 12:15, fourteen minutes after the update at 12:01.
    freezer.tick(timedelta(minutes=13))
    with pytest.raises(HomeAssistantError, match="updates resume at 12:15"):
        await _press(hass)
    assert client.method_calls == []

    # The refusal didn't use up the minute or ask for the goals.
    await _after(hass, freezer, timedelta(minutes=1))
    await _press(hass)
    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_the_button_stays_available_after_a_failed_update(hass, setup, freezer):  # noqa: F811
    client = _client()
    entry = await setup(client)
    # Long enough that nothing kept is left to show.
    freezer.tick(timedelta(hours=13))
    for name in ("diary", "goals", "water_ml"):
        getattr(client, name).side_effect = MfpUnavailable("down")
    await _refresh(hass, entry)

    assert entry.runtime_data.last_update_success is False
    assert hass.states.get(_button_id(hass)).state != "unavailable"
