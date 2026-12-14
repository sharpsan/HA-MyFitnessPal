"""The websocket data feed. Invented data only; nothing touches the network."""

from datetime import timedelta
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.myfitnesspal import websocket as feed
from custom_components.myfitnesspal.client import MfpThrottled, MfpUnavailable
from custom_components.myfitnesspal.const import (
    CONF_DOMAIN_USER_ID,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)

TOKEN = "example-refresh-token"
KEYS = {
    "version",
    "entry_id",
    "date",
    "ok",
    "waiting_until",
    "sources",
    "totals",
    "goals",
    "base_goals",
    "remaining",
    "goal_adjustment",
    "goal_source",
    "water_ml",
    "has_diary",
    "meals",
    "exercise",
}


def _food(meal, name, **nutrients):
    return {
        "id": f"id-{name}",
        "meal_name": meal,
        "food": {"description": name},
        "nutritional_contents": {
            key: {"value": value} for key, value in nutrients.items()
        },
    }


def _run(calories):
    return {
        "id": "e1",
        "exercise": {"description": "Example Jog", "type": "cardio"},
        "energy": {"value": calories, "unit": "calories"},
        "duration": 1800,
    }


def _client():
    client = MagicMock()
    client.diary.return_value = (
        [
            _food("Breakfast", "Example Oats", energy=300, protein=10),
            _food("Lunch", "Example Sauce", protein=5),
            _food("Breakfast", "Example Milk", energy=100),
            _food("  ", "Example Snack", energy=50),
            _food(None, "Example Crumb", energy=25),
        ],
        [_run(200)],
    )
    client.goals.return_value = {"default_goal": {"energy": 2000, "protein": 100}}
    client.water_ml.return_value = 500.0
    client.refresh_token = TOKEN
    return client


def _entry(title="Example account"):
    return MockConfigEntry(
        domain=DOMAIN,
        title=title,
        data={
            "username": "example@example.invalid",
            CONF_DOMAIN_USER_ID: "example-user-id",
            CONF_REFRESH_TOKEN: TOKEN,
        },
    )


@pytest.fixture
def setup(hass: HomeAssistant):
    """Return a function that sets the entry up against a given fake client."""
    patches = []

    async def _setup(client=None):
        client = client or _client()
        entry = _entry()
        entry.add_to_hass(hass)
        hass.config.components.add("frontend")
        for target, kwargs in (
            ("custom_components.myfitnesspal.coordinator.Client", {"return_value": client}),
            ("custom_components.myfitnesspal.async_setup", {"return_value": True}),
        ):
            p = patch(target, **kwargs)
            p.start()
            patches.append(p)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED
        return entry

    yield _setup
    for p in patches:
        p.stop()


async def _update(hass, entry):
    coordinator = entry.runtime_data
    coordinator._last_asked = None  # the minimum gap is tested elsewhere
    await coordinator.async_refresh()
    await hass.async_block_till_done()


async def _subscribe(ws, **extra):
    await ws.send_json_auto_id({"type": "myfitnesspal/subscribe", **extra})
    result = await ws.receive_json()
    assert result["success"], result
    event = await ws.receive_json()
    assert event["type"] == "event" and event["id"] == result["id"]
    return result["id"], event["event"]


async def _next_event(ws, sub_id):
    event = await ws.receive_json()
    assert event["type"] == "event" and event["id"] == sub_id
    return event["event"]


async def _nothing_pending(ws):
    """Assert no message is waiting: the next one is the answer to a new command."""
    await ws.send_json_auto_id({"type": "myfitnesspal/accounts"})
    reply = await ws.receive_json()
    assert reply["type"] == "result", reply


def _calls(client):
    return len(client.method_calls)


# Registration -----------------------------------------------------------------


async def test_commands_are_registered_once_when_an_entry_loads(hass, setup):
    await setup()
    handlers = hass.data["websocket_api"]
    assert "myfitnesspal/accounts" in handlers
    assert "myfitnesspal/subscribe" in handlers

    with patch(
        "custom_components.myfitnesspal.websocket.websocket_api.async_register_command"
    ) as register:
        feed.async_register(hass)
    register.assert_not_called()


# Accounts ---------------------------------------------------------------------


async def test_accounts_lists_loaded_entries_sorted_by_title(
    hass, setup, hass_ws_client
):
    entry = await setup()
    other = _entry("Another account")
    other.add_to_hass(hass)
    other.mock_state(hass, ConfigEntryState.LOADED)
    unloaded = _entry("A not loaded account")
    unloaded.add_to_hass(hass)
    unloaded.mock_state(hass, ConfigEntryState.NOT_LOADED)

    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "myfitnesspal/accounts"})
    reply = await ws.receive_json()
    assert reply["success"]
    assert reply["result"] == {
        "accounts": [
            {"entry_id": other.entry_id, "title": "Another account"},
            {"entry_id": entry.entry_id, "title": "Example account"},
        ]
    }


async def test_accounts_is_for_an_admin_only(
    hass, setup, hass_ws_client, hass_read_only_access_token
):
    await setup()
    ws = await hass_ws_client(hass, hass_read_only_access_token)
    await ws.send_json_auto_id({"type": "myfitnesspal/accounts"})
    reply = await ws.receive_json()
    assert reply["success"] is False
    assert reply["error"]["code"] == "unauthorized"
    assert "result" not in reply
    # Nothing about the accounts came back.
    assert "Example account" not in json.dumps(reply)


async def test_subscribing_is_open_to_a_user_who_is_not_an_admin(
    hass, setup, hass_ws_client, hass_read_only_access_token
):
    entry = await setup()
    ws = await hass_ws_client(hass, hass_read_only_access_token)
    sub_id, event = await _subscribe(ws, entry_id=entry.entry_id)
    assert event["ok"] is True
    assert event["entry_id"] == entry.entry_id
    # It carries the diary, so what it shows is meant for the people of the house.
    assert event["totals"]["energy"] == 475.0
    assert [meal["entries"] for meal in event["meals"]]
    assert event["exercise"]["calories"] == 200.0
    await _update(hass, entry)
    assert (await _next_event(ws, sub_id))["ok"] is True


# Subscribing ------------------------------------------------------------------


async def test_subscribe_without_entry_id_uses_the_only_entry(
    hass, setup, hass_ws_client
):
    entry = await setup()
    ws = await hass_ws_client(hass)
    _, event = await _subscribe(ws)
    assert event["entry_id"] == entry.entry_id


async def test_subscribe_with_entry_id(hass, setup, hass_ws_client):
    entry = await setup()
    ws = await hass_ws_client(hass)
    _, event = await _subscribe(ws, entry_id=entry.entry_id)
    assert event["entry_id"] == entry.entry_id


async def test_subscribe_with_no_loaded_entry_is_not_found(hass, hass_ws_client):
    feed.async_register(hass)
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "myfitnesspal/subscribe"})
    reply = await ws.receive_json()
    assert not reply["success"]
    assert reply["error"]["code"] == "not_found"


@pytest.mark.parametrize("entry_id", ["unknown-id", "not-loaded"])
async def test_subscribe_with_an_unknown_or_unloaded_entry_is_not_found(
    hass, setup, hass_ws_client, entry_id
):
    await setup()
    unloaded = _entry("A not loaded account")
    unloaded.add_to_hass(hass)
    unloaded.mock_state(hass, ConfigEntryState.NOT_LOADED)
    if entry_id == "not-loaded":
        entry_id = unloaded.entry_id

    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "myfitnesspal/subscribe", "entry_id": entry_id})
    reply = await ws.receive_json()
    assert not reply["success"]
    assert reply["error"]["code"] == "not_found"


async def test_subscribe_with_several_loaded_entries_is_ambiguous(
    hass, setup, hass_ws_client
):
    # The second entry's state is set by hand; the answer comes before its
    # data is touched. Two really loaded accounts are tested elsewhere.
    await setup()
    other = _entry("Another account")
    other.add_to_hass(hass)
    other.mock_state(hass, ConfigEntryState.LOADED)

    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "myfitnesspal/subscribe"})
    reply = await ws.receive_json()
    assert not reply["success"]
    assert reply["error"]["code"] == "ambiguous"
    assert "entry_id" in reply["error"]["message"]


def test_resolve_entry_with_stand_in_entries():
    one = SimpleNamespace(entry_id="one")
    two = SimpleNamespace(entry_id="two")

    assert feed.resolve_entry([one], None) == (one, None)
    assert feed.resolve_entry([one, two], "two") == (two, None)
    assert feed.resolve_entry([one, two], None)[0] is None
    assert feed.resolve_entry([one, two], None)[1][0] == "ambiguous"
    assert "entry_id" in feed.resolve_entry([one, two], None)[1][1]
    assert feed.resolve_entry([], None)[1][0] == "not_found"
    assert feed.resolve_entry([one], "nope")[1][0] == "not_found"


# Payload ----------------------------------------------------------------------


async def test_initial_event_describes_the_day(hass, setup, hass_ws_client):
    entry = await setup()
    ws = await hass_ws_client(hass)
    _, event = await _subscribe(ws)

    assert set(event) == KEYS
    assert event["version"] == 1
    assert event["entry_id"] == entry.entry_id
    assert event["date"] == dt_util.now().date().isoformat()
    assert event["ok"] is True
    assert event["waiting_until"] is None
    assert event["has_diary"] is True
    assert event["water_ml"] == 500.0

    assert [m["name"] for m in event["meals"]] == ["Breakfast", "Lunch", ""]
    breakfast, lunch, blank = event["meals"]
    assert breakfast["calories"] == 400.0
    assert [e["food"] for e in breakfast["entries"]] == ["Example Oats", "Example Milk"]
    assert lunch["calories"] is None
    assert [e["food"] for e in lunch["entries"]] == ["Example Sauce"]
    assert blank["calories"] == 75.0
    assert [e["food"] for e in blank["entries"]] == ["Example Snack", "Example Crumb"]
    # The entries are the ones the Nutrition diary sensor carries.
    flat = [e for meal in event["meals"] for e in meal["entries"]]
    assert sorted(flat, key=lambda e: e["id"]) == sorted(
        entry.runtime_data.data.entries, key=lambda e: e["id"]
    )

    assert event["totals"]["energy"] == 475.0
    assert event["goals"]["energy"] == 2000.0
    assert event["base_goals"]["protein"] == 100.0
    assert event["remaining"]["energy"] == 2000.0 - 475.0
    assert event["goal_source"] == "default"
    assert event["goal_adjustment"] == entry.runtime_data.data.goal_adjustment_state

    exercise = event["exercise"]
    assert set(exercise) == {
        "entries",
        "calorie_adjustments",
        "calories",
        "duration_minutes",
    }
    assert [e["name"] for e in exercise["entries"]] == ["Example Jog"]
    assert exercise["calorie_adjustments"] == []
    assert exercise["calories"] == 200.0
    assert exercise["duration_minutes"] == 30.0

    assert set(event["sources"]) == {"diary", "goals", "water"}
    for status in event["sources"].values():
        assert set(status) == {"ok", "stale", "error", "updated"}
        assert status["ok"] is True
        assert status["stale"] is False
        assert status["error"] is None
        assert status["updated"] is not None


async def test_payload_is_json_serializable_and_carries_no_account_details(
    hass, setup
):
    entry = await setup()
    message = feed.day_message(entry.runtime_data)
    text = json.dumps(message)
    for private in ("example@example.invalid", "example-user-id", TOKEN, "Example account"):
        assert private not in text


async def test_an_event_follows_each_update(hass, setup, hass_ws_client):
    client = _client()
    entry = await setup(client)
    ws = await hass_ws_client(hass)
    sub_id, first = await _subscribe(ws)
    assert first["water_ml"] == 500.0

    client.water_ml.return_value = 750.0
    await _update(hass, entry)
    assert (await _next_event(ws, sub_id))["water_ml"] == 750.0

    client.water_ml.return_value = 900.0
    await _update(hass, entry)
    assert (await _next_event(ws, sub_id))["water_ml"] == 900.0
    await _nothing_pending(ws)


async def test_no_event_after_unsubscribing(hass, setup, hass_ws_client):
    entry = await setup()
    ws = await hass_ws_client(hass)
    sub_id, _ = await _subscribe(ws)

    await ws.send_json_auto_id({"type": "unsubscribe_events", "subscription": sub_id})
    assert (await ws.receive_json())["success"]

    await _update(hass, entry)
    await _nothing_pending(ws)


async def test_subscribing_and_events_ask_myfitnesspal_nothing(
    hass, setup, hass_ws_client
):
    client = _client()
    entry = await setup(client)
    before = _calls(client)

    ws = await hass_ws_client(hass)
    sub_id, _ = await _subscribe(ws)
    entry.runtime_data.async_update_listeners()
    await hass.async_block_till_done()
    await _next_event(ws, sub_id)
    assert _calls(client) == before


async def test_a_failed_source_shows_as_stale(hass, setup, hass_ws_client):
    client = _client()
    entry = await setup(client)
    ws = await hass_ws_client(hass)
    sub_id, _ = await _subscribe(ws)

    client.diary.side_effect = MfpUnavailable("down")
    await _update(hass, entry)
    event = await _next_event(ws, sub_id)

    assert event["ok"] is True
    assert event["sources"]["diary"]["ok"] is False
    assert event["sources"]["diary"]["stale"] is True
    assert event["sources"]["diary"]["error"] == "unavailable"
    assert event["has_diary"] is True
    assert [m["name"] for m in event["meals"]] == ["Breakfast", "Lunch", ""]
    assert event["sources"]["water"]["stale"] is False


async def test_a_wait_is_reported(hass, setup, hass_ws_client):
    client = _client()
    entry = await setup(client)
    ws = await hass_ws_client(hass)
    sub_id, _ = await _subscribe(ws)

    client.diary.side_effect = MfpThrottled("slow down", retry_after=7200)
    await _update(hass, entry)
    event = await _next_event(ws, sub_id)

    until = entry.runtime_data.paused_until()
    assert until is not None
    assert event["waiting_until"] == until.isoformat()
    assert event["sources"]["diary"]["error"] == "throttled"


async def test_without_a_diary_value_there_are_no_meals(hass, setup, hass_ws_client):
    client = _client()
    client.diary.side_effect = MfpUnavailable("down")
    entry = await setup(client)
    ws = await hass_ws_client(hass)
    _, event = await _subscribe(ws)

    assert entry.state is ConfigEntryState.LOADED
    assert event["has_diary"] is False
    assert event["meals"] == []
    assert event["totals"] == {}
    assert event["exercise"] is None
    assert event["sources"]["diary"]["ok"] is False
    assert event["sources"]["diary"]["stale"] is False
    assert event["sources"]["diary"]["error"] == "unavailable"
    assert event["goals"]["energy"] == 2000.0


async def test_unloading_sends_an_empty_day_and_loading_again_carries_on(
    hass, setup, hass_ws_client, freezer
):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    ws = await hass_ws_client(hass)
    sub_id, first = await _subscribe(ws)
    assert first["ok"] is True

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not coordinator._listeners
    gone = await _next_event(ws, sub_id)
    assert set(gone) == KEYS
    assert gone["ok"] is False and gone["date"] is None
    assert gone["meals"] == [] and gone["sources"] == {}
    assert gone["entry_id"] == entry.entry_id

    coordinator.async_update_listeners()
    await _nothing_pending(ws)

    # More than a minute later, loading it again reads the day anew.
    freezer.tick(timedelta(minutes=2))
    client.water_ml.return_value = 750.0
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    back = await _next_event(ws, sub_id)
    assert back["ok"] is True and back["water_ml"] == 750.0
    await _nothing_pending(ws)

    # And the feed carries on with the updates after it.
    client.water_ml.return_value = 800.0
    freezer.tick(timedelta(minutes=2))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert (await _next_event(ws, sub_id))["water_ml"] == 800.0
    await _nothing_pending(ws)


async def test_loading_again_within_a_minute_sends_the_held_day_and_carries_on(
    hass, setup, hass_ws_client, freezer
):
    client = _client()
    entry = await setup(client)
    ws = await hass_ws_client(hass)
    sub_id, first = await _subscribe(ws)
    assert first["water_ml"] == 500.0

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert (await _next_event(ws, sub_id))["ok"] is False

    # Within the minute nothing is asked: the day read before is what is sent.
    client.reset_mock()
    client.water_ml.return_value = 750.0
    freezer.tick(timedelta(seconds=20))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    back = await _next_event(ws, sub_id)
    assert back["ok"] is True and back["water_ml"] == 500.0
    assert [
        c[0] for c in client.method_calls if c[0] in ("diary", "goals", "water_ml")
    ] == []
    await _nothing_pending(ws)

    # The feed still carries on once MyFitnessPal is asked again.
    freezer.tick(timedelta(minutes=2))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert (await _next_event(ws, sub_id))["water_ml"] == 750.0
    await _nothing_pending(ws)


async def test_subscribing_again_and_again_leaves_nothing_behind(
    hass, setup, hass_ws_client
):
    entry = await setup()
    listeners = len(entry.runtime_data._listeners)
    ws = await hass_ws_client(hass)
    for _ in range(5):
        sub_id, _event = await _subscribe(ws)
        await ws.send_json_auto_id(
            {"type": "unsubscribe_events", "subscription": sub_id}
        )
        assert (await ws.receive_json())["success"]
    assert not hass.data[DOMAIN]["feed_subscribers"][entry.entry_id]
    assert len(entry.runtime_data._listeners) == listeners


async def test_a_closed_connection_is_forgotten(hass, setup, hass_ws_client):
    entry = await setup()
    ws = await hass_ws_client(hass)
    await _subscribe(ws)
    assert hass.data[DOMAIN]["feed_subscribers"][entry.entry_id]
    await ws.close()
    await hass.async_block_till_done()
    assert not hass.data[DOMAIN]["feed_subscribers"][entry.entry_id]
    await _update(hass, entry)


async def test_a_connection_closed_after_its_account_was_removed_leaves_nothing(
    hass, setup, hass_ws_client
):
    entry = await setup()
    ws = await hass_ws_client(hass)
    await _subscribe(ws)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    await ws.close()
    await hass.async_block_till_done()
    assert entry.entry_id not in hass.data.get(DOMAIN, {}).get("feed_subscribers", {})


# day_message on its own -------------------------------------------------------


def _stand_in(data, *, ok=True, waiting=None):
    return SimpleNamespace(
        data=data,
        last_update_success=ok,
        entry=SimpleNamespace(entry_id="entry-1"),
        paused_until=lambda: waiting,
    )


def test_day_message_without_data():
    message = feed.day_message(_stand_in(None, ok=False))

    assert set(message) == KEYS
    assert message["entry_id"] == "entry-1"
    assert message["date"] is None
    assert message["ok"] is False
    assert message["sources"] == {}
    assert message["totals"] == message["goals"] == message["remaining"] == {}
    assert message["base_goals"] == {}
    assert message["goal_adjustment"] is None
    assert message["goal_source"] is None
    assert message["water_ml"] is None
    assert message["has_diary"] is False
    assert message["meals"] == []
    assert message["exercise"] is None
    json.dumps(message)


async def test_ok_is_false_when_the_last_update_failed(hass, setup):
    entry = await setup()
    coordinator = entry.runtime_data
    assert feed.day_message(coordinator)["ok"] is True
    coordinator.last_update_success = False
    assert feed.day_message(coordinator)["ok"] is False


@pytest.mark.parametrize(
    "bad",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        -60,
        -0.5,
        True,
        False,
        "1800",
        None,
        [1800],
        {"value": 1800},
        10**400,
    ],
)
async def test_an_unusable_exercise_duration_is_unknown_and_nothing_else_changes(
    hass, setup, hass_ws_client, bad
):
    client = _client()
    jog = _run(200)
    jog["duration"] = bad
    steady = {**_run(100), "id": "e2", "duration": 600}
    client.diary.return_value = (client.diary.return_value[0], [jog, steady])
    entry = await setup(client)
    ws = await hass_ws_client(hass)
    _sub, event = await _subscribe(ws)

    data = entry.runtime_data.data
    first, second = data.exercise_entries
    assert first["duration_seconds"] is None
    assert first["duration_minutes"] is None
    assert second["duration_minutes"] == 10.0
    # Only the usable entry adds to the total.
    assert data.exercise_duration_minutes == 10.0
    assert event["exercise"]["duration_minutes"] == 10.0
    assert event["exercise"]["calories"] == 300.0
    assert event["totals"]["energy"] == 475.0
    # Still plain JSON, the way the websocket sends it.
    json.dumps(event, allow_nan=False)

    registry = er.async_get(hass)
    duration = hass.states.get(
        registry.async_get_entity_id("sensor", DOMAIN, "example-user-id_exercise_duration")
    )
    assert float(duration.state) == 10.0
    calories = hass.states.get(
        registry.async_get_entity_id("sensor", DOMAIN, "example-user-id_calories")
    )
    assert float(calories.state) == 475.0


async def test_when_no_duration_is_usable_the_total_is_zero_not_a_bad_number(
    hass, setup
):
    client = _client()
    jog = {**_run(200), "duration": float("nan")}
    client.diary.return_value = (client.diary.return_value[0], [jog])
    entry = await setup(client)
    assert entry.runtime_data.data.exercise_duration_minutes == 0.0
    state = hass.states.get(
        er.async_get(hass).async_get_entity_id(
            "sensor", DOMAIN, "example-user-id_exercise_duration"
        )
    )
    assert float(state.state) == 0.0
