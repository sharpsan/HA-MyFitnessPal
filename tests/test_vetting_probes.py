"""Probes that pin down what the integration does today, bugs included.

Each test reproduces one known defect and asserts the CURRENT behavior.
When a defect is fixed its probe must fail; flip or delete it in the same
change. All data is invented; nothing touches the network (the
mfp_api probes use httpx.MockTransport).
"""

import json
import time
from unittest.mock import MagicMock, patch

import httpx
from mfp_api import MfpApiError, MfpAuth, MfpAuthError, MfpClient, MfpSession, TokenInfo
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.json import json_bytes

from custom_components.myfitnesspal import coordinator as coord
from custom_components.myfitnesspal.const import (
    CONF_DOMAIN_USER_ID,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)

USER = "example-user-id"
OLD_TOKEN = "example-refresh-token"


def _client(**overrides):
    client = MagicMock()
    client.get_food_diary.return_value = [
        {
            "id": "f1",
            "meal_name": "Breakfast",
            "food": {"description": "Example Oatmeal"},
            "nutritional_contents": {"energy": {"value": 300}},
        }
    ]
    client.get_goals.return_value = {"default_goal": {"energy": 2000}}
    client.get_water.return_value = 500.0
    client.get_exercise_diary.return_value = []
    client._session.user_token.refresh_token = OLD_TOKEN
    for name, value in overrides.items():
        getattr(client, name).configure_mock(**value)
    return client


def _api_error(status):
    request = httpx.Request("GET", "https://example.invalid/")
    return MfpApiError(httpx.Response(status, request=request))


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
            ("custom_components.myfitnesspal.coordinator.MfpAuth", {}),
            (
                "custom_components.myfitnesspal.coordinator.MfpClient",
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
    client = _client(get_food_diary={"return_value": []})
    entry = await setup(client)
    assert entry.state is ConfigEntryState.LOADED

    calories = _state(hass, "calories")
    assert calories.state == "unknown"
    assert calories.attributes["goal"] == 2000.0
    assert "remaining" not in calories.attributes
    assert _state(hass, "diary").attributes["remaining"] == {}


# known defect: an identity-server outage is treated as an auth failure --------


def test_client_raises_auth_error_when_identity_server_is_down():
    """mfp_api reports a 503 from the token endpoint as an auth error."""

    def handler(request: httpx.Request) -> httpx.Response:
        if b"client_credentials" in request.content:
            return httpx.Response(200, json={"access_token": "x", "expires_in": 3600})
        return httpx.Response(503, text="unavailable")

    auth = MfpAuth(
        httpx.Client(
            transport=httpx.MockTransport(handler), base_url="https://example.invalid"
        )
    )
    session = MfpSession(
        user_token=TokenInfo(
            access_token="", refresh_token=OLD_TOKEN, id_token=None, expires_at=0
        ),
        domain_user_id=USER,
    )
    with pytest.raises(MfpAuthError, match="503"):
        auth.refresh(session)


async def test_outage_during_refresh_starts_reauth(hass, setup):
    client = _client()
    entry = await setup(client)
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)

    client.get_food_diary.side_effect = MfpAuthError(
        "refresh_token exchange failed: 503 unavailable"
    )
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]


# known defect: a rotated token is lost when a later request fails -------------


async def test_rotated_token_is_not_saved_when_a_later_request_fails(hass, setup):
    client = _client()
    entry = await setup(client)

    client._session.user_token.refresh_token = "rotated-token"
    client.get_goals.side_effect = _api_error(500)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert entry.runtime_data.last_update_success is False
    assert entry.data[CONF_REFRESH_TOKEN] == OLD_TOKEN


# known defect: a malformed water or goals reply fails the whole update --------


def _real_client(handler):
    session = MfpSession(
        user_token=TokenInfo(
            access_token="x",
            refresh_token=OLD_TOKEN,
            id_token=None,
            expires_at=time.time() + 3600,
        ),
        domain_user_id=USER,
    )
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return MfpClient(session, MagicMock(), http)


def test_client_water_read_raises_value_error_on_html():
    client = _real_client(lambda r: httpx.Response(200, text="<html>Log in</html>"))
    with pytest.raises(ValueError) as err:
        client.get_water("2026-01-01")
    assert not isinstance(err.value, (MfpApiError, httpx.HTTPError))


def test_client_goals_read_raises_index_error_when_empty():
    client = _real_client(lambda r: httpx.Response(200, json={"items": []}))
    with pytest.raises(IndexError):
        client.get_goals()


async def test_non_json_water_reply_fails_the_whole_update(hass, setup):
    client = _client()
    entry = await setup(client)
    assert _state(hass, "calories").state == "300.0"

    client.get_water.side_effect = json.JSONDecodeError("Expecting value", "<html>", 0)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert entry.runtime_data.last_update_success is False
    assert _state(hass, "calories").state == "unavailable"


# known defect: percentage and assign-value guesses in goal parsing ------------


def test_percentage_guess():
    assert coord._percentage_fraction(50) == 0.5
    assert coord._percentage_fraction(1) == 1  # 1 % read as 100 %
    assert coord._percentage_fraction(0.5) == 0.5  # 0.5 % read as 50 %


def test_unrecognized_assign_value_counts_as_on():
    assert coord._assigns_exercise_energy({"assign_exercise_energy": "anything"})
    assert not coord._assigns_exercise_energy({})


# known defect: a failed setup never closes the client -------------------------


async def test_failed_setup_never_closes_the_client(hass, setup):
    client = _client(get_food_diary={"side_effect": _api_error(500)})
    entry = await setup(client)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    client.close.assert_not_called()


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


async def test_exercise_failure_silently_drops_the_goal_adjustment(hass, setup):
    client = _client(
        get_goals={
            "return_value": {
                "default_goal": {"energy": 2000, "assign_exercise_energy": True}
            }
        },
        get_exercise_diary={
            "return_value": [
                {"id": "e1", "energy": {"value": 400}, "exercise": {"type": "cardio"}}
            ]
        },
    )
    entry = await setup(client)
    assert _state(hass, "calories").attributes["goal"] == 2400.0

    client.get_exercise_diary.side_effect = _api_error(503)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    calories = _state(hass, "calories")
    assert calories.state == "300.0"  # still available
    assert calories.attributes["goal"] == 2000.0  # adjustment gone, unflagged
    assert calories.attributes["remaining"] == 1700.0


async def test_polling_stops_after_an_auth_failure(hass, setup):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    assert coordinator._unsub_refresh is not None

    client.get_food_diary.side_effect = MfpAuthError("refresh failed: 503")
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
