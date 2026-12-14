"""The diagnostics file: useful for a bug report, nothing personal in it."""

from datetime import timedelta
import json
from unittest.mock import MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.myfitnesspal.client import MfpThrottled, MfpUnavailable
from custom_components.myfitnesspal.const import (
    CONF_DOMAIN_USER_ID,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from custom_components.myfitnesspal.diagnostics import (
    async_get_config_entry_diagnostics,
)

START = "2026-03-10 12:00:00+00:00"
SHOWN_DATE = "2026-03-10"
USERNAME = "marker-user@example.invalid"
TOKEN = "MARKER-TOKEN-1"
USER_ID = "MARKER-USER-ID"
TITLE = "Marker Title"
UNIQUE_ID = "marker-unique-id"

# Strings that must never appear, and numbers that must never appear as text.
MARKER_TEXT = (
    USERNAME,
    TOKEN,
    USER_ID,
    TITLE,
    UNIQUE_ID,
    "Marker",
    "marker",
    "MARKER",
    "marker-entry-id",
)
MARKER_NUMBERS = ("1234.5", "2345", "678.9", "456.7", "30.5", "2.5", "98.7")


def _client():
    client = MagicMock()
    client.diary.return_value = (
        [
            {
                "id": "marker-entry-id",
                "meal_name": "Marker Meal",
                "food": {"description": "Marker Oats", "brand_name": "Marker Brand"},
                "servings": 2.5,
                "serving_size": {"value": 98.7, "unit": "Marker Unit"},
                "nutritional_contents": {
                    "energy": {"value": 1234.5, "unit": "calories"},
                    "protein": 98.7,
                },
            },
            {
                "id": "marker-entry-id-2",
                "meal_name": "Marker Other Meal",
                "food": {"description": "Marker Oats"},
                "nutritional_contents": {"energy": 100},
            },
            {
                "id": "marker-entry-id-3",
                "meal_name": "Marker Meal",
                "food": {"description": "Marker Oats"},
                "nutritional_contents": {"energy": 100},
            },
        ],
        [
            {
                "id": "marker-entry-id-4",
                "date": SHOWN_DATE,
                "exercise": {"description": "Marker Run", "type": "cardio"},
                "duration": 1830,
                "energy": {"value": 456.7, "unit": "calories"},
            },
            {
                "id": "marker-entry-id-5",
                "is_calorie_adjustment": True,
                "exercise": {"description": "Marker Partner"},
                "energy": {"value": -12, "unit": "calories"},
            },
        ],
    )
    client.goals.return_value = {
        "default_goal": {"energy": 2345, "protein": 150},
    }
    client.water_ml.return_value = 678.9
    client.refresh_token = TOKEN
    return client


@pytest.fixture
def setup(hass: HomeAssistant, freezer):
    patches = []

    async def _setup(client=None, *, options=None):
        await hass.config.async_set_time_zone("UTC")
        freezer.move_to(START)
        client = client or _client()
        entry = MockConfigEntry(
            domain=DOMAIN,
            title=TITLE,
            unique_id=UNIQUE_ID,
            data={
                "username": USERNAME,
                CONF_DOMAIN_USER_ID: USER_ID,
                CONF_REFRESH_TOKEN: TOKEN,
            },
            options=options or {},
        )
        entry.add_to_hass(hass)
        hass.config.components.add("frontend")
        for target, kwargs in (
            (
                "custom_components.myfitnesspal.coordinator.Client",
                {"new": MagicMock(return_value=client)},
            ),
            ("custom_components.myfitnesspal.async_setup", {"return_value": True}),
            (
                "custom_components.myfitnesspal.async_track_time_change",
                {"return_value": lambda: None},
            ),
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


async def _diagnostics(hass, entry):
    result = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(result)  # must be serializable
    return result, text


def _assert_nothing_personal(text):
    for marker in MARKER_TEXT:
        assert marker not in text, marker
    for number in MARKER_NUMBERS:
        assert number not in text, number
    # Update times are real times and fall on today's date, which is the
    # date shown; the description of the data must not carry it.
    assert SHOWN_DATE not in json.dumps(json.loads(text)["entry_data"])
    data = json.loads(text).get("coordinator", {}) or {}
    assert SHOWN_DATE not in json.dumps(data.get("data"))


async def test_nothing_personal_is_in_the_output(hass, setup):
    entry = await setup()

    _, text = await _diagnostics(hass, entry)

    _assert_nothing_personal(text)


async def test_output_describes_the_integration_and_options(hass, setup):
    entry = await setup(options={"update_interval": 30, "slower_overnight": False})

    result, _ = await _diagnostics(hass, entry)

    assert result["integration"]["version"]
    assert any(r.startswith("mfp-api") for r in result["integration"]["requirements"])
    assert result["options"] == {
        "update_interval_minutes": 30,
        "slower_overnight": False,
    }
    assert result["coordinator"]["update_interval_seconds"] == 30 * 60
    # Only the names of the stored fields, never their values.
    assert set(result["entry_data"]) == {
        "username",
        CONF_DOMAIN_USER_ID,
        CONF_REFRESH_TOKEN,
    }
    assert set(result["entry_data"].values()) == {"**REDACTED**"}


async def test_output_describes_a_good_update(hass, setup):
    entry = await setup()

    result, _ = await _diagnostics(hass, entry)
    coordinator = result["coordinator"]

    assert coordinator["last_update_success"] is True
    assert coordinator["latest_source_update"] == "2026-03-10T12:00:00+00:00"
    assert coordinator["updates_waiting"] is False
    assert coordinator["updates_waiting_until"] is None
    assert coordinator["water_waiting"] is False
    assert coordinator["sources"] == {
        name: {
            "ok": True,
            "stale": False,
            "error": None,
            "updated": "2026-03-10T12:00:00+00:00",
        }
        for name in ("diary", "goals", "water")
    }
    data = coordinator["data"]
    assert data["shown_date_is_today"] is True
    assert data["food_entries"] == {
        "count": 3,
        "keys": [
            "brand",
            "food",
            "id",
            "meal",
            "nutrients",
            "serving_size",
            "servings",
        ],
        "per_meal": {"meal 1": 2, "meal 2": 1},
    }
    assert data["exercise_entries"] == 1
    assert data["calorie_adjustments"] == 1
    assert data["total_keys"] == ["energy", "protein"]
    assert data["goal_keys"] == ["energy", "protein"]
    assert data["remaining_keys"] == ["energy", "protein"]
    assert data["goal_source"] == "default"
    assert data["has_water_ml"] is True
    assert data["has_exercise_calories"] is True
    assert data["has_exercise_duration_minutes"] is True
    assert data["has_goal_adjustment_calories"] is True


async def test_a_failed_source_shows_its_error_and_that_it_is_stale(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    client.water_ml.side_effect = MfpUnavailable("down")
    freezer.tick(timedelta(minutes=1))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    result, text = await _diagnostics(hass, entry)

    water = result["coordinator"]["sources"]["water"]
    assert water == {
        "ok": False,
        "stale": True,
        "error": "unavailable",
        "updated": "2026-03-10T12:00:00+00:00",
    }
    assert result["coordinator"]["sources"]["diary"]["ok"] is True
    assert result["coordinator"]["data"]["has_water_ml"] is True
    _assert_nothing_personal(text)


async def test_a_waiting_water_read_is_reported(hass, setup):
    client = _client()
    client.water_ml.side_effect = MfpThrottled("slow down", 7200)
    entry = await setup(client)

    result, text = await _diagnostics(hass, entry)
    coordinator = result["coordinator"]

    assert coordinator["water_waiting"] is True
    assert coordinator["water_waiting_until"] == "2026-03-10T14:00:00+00:00"
    assert coordinator["updates_waiting"] is False
    assert coordinator["sources"]["water"]["error"] == "throttled"
    assert coordinator["data"]["has_water_ml"] is False
    _assert_nothing_personal(text)


async def test_a_wait_on_all_updates_is_reported(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpThrottled("slow down", 7200)
    freezer.tick(timedelta(minutes=1))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    result, text = await _diagnostics(hass, entry)
    coordinator = result["coordinator"]

    assert coordinator["updates_waiting"] is True
    assert coordinator["updates_waiting_until"] == "2026-03-10T14:01:00+00:00"
    # The diary from setup is kept while the wait lasts.
    assert coordinator["last_update_success"] is True
    assert coordinator["sources"]["diary"]["error"] == "throttled"
    _assert_nothing_personal(text)

    freezer.tick(timedelta(hours=3))
    result, _ = await _diagnostics(hass, entry)
    assert result["coordinator"]["updates_waiting"] is False


async def test_goals_that_are_absent_are_reported_as_such(hass, setup):
    client = _client()
    client.goals.side_effect = MfpUnavailable("down")
    entry = await setup(client)

    result, text = await _diagnostics(hass, entry)
    coordinator = result["coordinator"]

    assert coordinator["sources"]["goals"]["ok"] is False
    assert coordinator["sources"]["goals"]["stale"] is False
    assert coordinator["sources"]["goals"]["error"] == "unavailable"
    assert coordinator["sources"]["goals"]["updated"] is None
    data = coordinator["data"]
    assert data["goal_keys"] == []
    assert data["remaining_keys"] == []
    assert data["goal_source"] == "unavailable"
    assert data["goal_adjustment_state"] is None
    _assert_nothing_personal(text)


async def test_the_shown_date_is_reported_only_as_whether_it_is_today(
    hass, setup, freezer
):
    entry = await setup()
    freezer.tick(timedelta(days=1))

    result, text = await _diagnostics(hass, entry)

    assert result["coordinator"]["data"]["shown_date_is_today"] is False
    _assert_nothing_personal(text)


async def test_it_works_after_every_read_failed(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    # Long enough that no kept value is left to show.
    freezer.tick(timedelta(hours=13))
    for name in ("diary", "water_ml"):
        getattr(client, name).side_effect = MfpUnavailable("down")
    entry.runtime_data.request_goals()
    client.goals.side_effect = MfpUnavailable("down")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    result, text = await _diagnostics(hass, entry)

    assert result["coordinator"]["last_update_success"] is False
    _assert_nothing_personal(text)


async def test_it_works_when_the_entry_never_loaded(hass, setup):
    client = _client()
    client.diary.side_effect = MfpUnavailable("down")
    client.goals.side_effect = MfpUnavailable("down")
    client.water_ml.side_effect = MfpUnavailable("down")
    entry = await setup(client)
    assert entry.state is ConfigEntryState.SETUP_RETRY

    result, text = await _diagnostics(hass, entry)

    assert result["coordinator"] is None
    assert result["options"]["update_interval_minutes"] == 15
    _assert_nothing_personal(text)


async def test_it_works_when_the_coordinator_has_no_data(hass, setup):
    entry = await setup()
    entry.runtime_data.data = None

    result, text = await _diagnostics(hass, entry)

    assert result["coordinator"]["data"] is None
    assert result["coordinator"]["sources"] == {}
    assert result["coordinator"]["latest_source_update"] is None
    _assert_nothing_personal(text)
