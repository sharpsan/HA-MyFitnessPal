"""How the coordinator reads, keeps, pauses and reports. Invented data only."""

from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.myfitnesspal.client import (
    MfpBadReply,
    MfpRejected,
    MfpThrottled,
    MfpUnavailable,
)
from custom_components.myfitnesspal.const import (
    CONF_DOMAIN_USER_ID,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from custom_components.myfitnesspal.model import SENSOR_NUTRIENT_KEYS

USER = "example-user-id"
OLD_TOKEN = "example-refresh-token"
HOUR = timedelta(hours=1)
START = "2026-03-10 12:00:00+00:00"
SOURCES = ("diary", "goals", "water_ml")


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
    client.refresh_token = OLD_TOKEN
    return client


def _asked(client):
    """Names of the data reads made since the last reset, in order."""
    return [c[0] for c in client.method_calls if c[0] in SOURCES]


@pytest.fixture
def setup(hass: HomeAssistant, freezer):
    """Return a function that sets the entry up against a given fake client."""
    patches = []

    async def _setup(client=None, *, factory=None, start=START):
        await hass.config.async_set_time_zone("UTC")
        freezer.move_to(start)
        client = client or _client()
        factory = factory or MagicMock(return_value=client)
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
            ("custom_components.myfitnesspal.coordinator.Client", {"new": factory}),
            ("custom_components.myfitnesspal.async_setup", {"return_value": True}),
        ):
            p = patch(target, **kwargs)
            p.start()
            patches.append(p)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        _setup.factory = factory
        return entry

    yield _setup
    for p in patches:
        p.stop()


async def _refresh(hass, entry):
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


def _state(hass, suffix):
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{USER}_{suffix}")
    assert entity_id is not None
    return hass.states.get(entity_id)


def _reauth_sources(hass):
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    return [f["context"]["source"] for f in flows]


# Requests -----------------------------------------------------------------------


async def test_client_is_built_once_from_the_stored_credentials(hass, setup):
    entry = await setup()
    await _refresh(hass, entry)
    await _refresh(hass, entry)

    setup.factory.assert_called_once_with(OLD_TOKEN, USER)


async def test_each_update_asks_diary_then_goals_then_water(hass, setup):
    client = _client()
    entry = await setup(client)
    assert _asked(client) == ["diary", "goals", "water_ml"]

    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert client.diary.call_count == 1
    assert client.diary.call_args.args[0].isoformat() == "2026-03-10"
    assert client.water_ml.call_args.args[0].isoformat() == "2026-03-10"


@pytest.mark.parametrize(
    ("failing", "later"),
    [("diary", ["goals", "water_ml"]), ("goals", ["water_ml"]), ("water_ml", [])],
)
async def test_nothing_more_is_asked_after_a_rejection(hass, setup, failing, later):
    client = _client()
    entry = await setup(client)
    client.reset_mock()
    getattr(client, failing).side_effect = MfpRejected("refused")
    await _refresh(hass, entry)

    asked = _asked(client)
    assert failing in asked
    assert not set(later) & set(asked)
    assert _reauth_sources(hass) == [SOURCE_REAUTH]


@pytest.mark.parametrize(
    ("failing", "later"),
    [("diary", ["goals", "water_ml"]), ("goals", ["water_ml"]), ("water_ml", [])],
)
async def test_nothing_more_is_asked_after_a_throttle(hass, setup, failing, later):
    client = _client()
    entry = await setup(client)
    client.reset_mock()
    getattr(client, failing).side_effect = MfpThrottled("slow down", 120)
    await _refresh(hass, entry)

    asked = _asked(client)
    assert failing in asked
    assert not set(later) & set(asked)
    assert _reauth_sources(hass) == []
    # What was read before the throttle is still published.
    coordinator = entry.runtime_data
    assert coordinator.last_update_success is (failing != "diary")
    if failing != "diary":
        sources = coordinator.data.sources
        assert sources["diary"].ok is True
        name = "water" if failing == "water_ml" else failing
        assert sources[name].error == "throttled"
        for skipped in later:
            assert sources["water" if skipped == "water_ml" else skipped].error == "skipped"
        assert _state(hass, "calories").state == "300.0"


async def test_a_throttle_on_a_later_read_still_pauses(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.water_ml.side_effect = MfpThrottled("slow down", None)
    await _refresh(hass, entry)
    client.water_ml.side_effect = None
    client.reset_mock()

    freezer.tick(timedelta(minutes=59))
    await _refresh(hass, entry)
    assert _asked(client) == []
    assert entry.runtime_data.last_update_success is False


async def test_a_retried_setup_waits_out_the_pause(hass, setup, freezer):
    client = _client()
    client.diary.side_effect = MfpThrottled("slow down", None)
    entry = await setup(client)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert _asked(client) == ["diary"]
    client.diary.side_effect = None
    client.reset_mock()

    freezer.tick(timedelta(minutes=59))
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert _asked(client) == []

    freezer.tick(timedelta(minutes=1))
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert _asked(client) == ["diary", "goals", "water_ml"]


@pytest.mark.parametrize("error", [MfpUnavailable("down"), MfpBadReply("odd")])
async def test_other_failures_do_not_stop_later_reads(hass, setup, error):
    client = _client()
    entry = await setup(client)
    client.reset_mock()
    client.diary.side_effect = error
    await _refresh(hass, entry)

    assert _asked(client) == ["diary", "goals", "water_ml"]


# Throttle pause -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("retry_after", "pause"),
    [
        (None, 3600),
        (120, 3600),
        (7200, 7200),
        (10**9, 86400),
    ],
)
async def test_throttle_pauses_all_requests(
    hass, setup, freezer, retry_after, pause
):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpThrottled("slow down", retry_after)
    client.reset_mock()
    await _refresh(hass, entry)
    assert entry.runtime_data.last_update_success is False
    assert client.diary.call_count == 1

    client.diary.side_effect = None
    client.reset_mock()

    freezer.tick(timedelta(seconds=pause - 1))
    await _refresh(hass, entry)
    assert entry.runtime_data.last_update_success is False
    assert _asked(client) == []

    freezer.tick(timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert entry.runtime_data.last_update_success is True


async def test_updates_during_a_pause_do_not_extend_it(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpThrottled("slow down", None)
    await _refresh(hass, entry)
    client.diary.side_effect = None
    client.reset_mock()

    freezer.tick(timedelta(minutes=30))
    await _refresh(hass, entry)
    freezer.tick(timedelta(minutes=30))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_a_throttle_after_the_pause_pauses_again(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpThrottled("slow down", None)
    await _refresh(hass, entry)
    freezer.tick(HOUR)
    await _refresh(hass, entry)
    client.reset_mock()

    freezer.tick(timedelta(minutes=59))
    await _refresh(hass, entry)
    assert _asked(client) == []


# Rejection, outages and polling -------------------------------------------------


async def test_rejection_starts_reauth(hass, setup):
    client = _client()
    entry = await setup(client)
    assert _reauth_sources(hass) == []

    client.goals.side_effect = MfpRejected("refused")
    await _refresh(hass, entry)
    assert _reauth_sources(hass) == [SOURCE_REAUTH]


@pytest.mark.parametrize("error", [MfpUnavailable("down"), MfpBadReply("odd")])
async def test_an_outage_never_starts_reauth(hass, setup, error):
    client = _client()
    entry = await setup(client)
    for name in ("diary", "goals", "water_ml"):
        getattr(client, name).side_effect = error
    await _refresh(hass, entry)
    await _refresh(hass, entry)

    assert entry.runtime_data.last_update_success is False
    assert _reauth_sources(hass) == []
    assert entry.runtime_data._unsub_refresh is not None


async def test_an_outage_during_token_refresh_keeps_polling(hass, setup):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpUnavailable("sign-in unavailable")
    await _refresh(hass, entry)

    assert _reauth_sources(hass) == []
    assert entry.runtime_data._unsub_refresh is not None


# Failure of the whole update ----------------------------------------------------


async def test_update_fails_only_when_no_source_succeeded(hass, setup):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data

    client.diary.side_effect = MfpUnavailable("down")
    client.goals.side_effect = MfpBadReply("odd")
    await _refresh(hass, entry)
    assert coordinator.last_update_success is True

    client.water_ml.side_effect = MfpUnavailable("down")
    await _refresh(hass, entry)
    assert coordinator.last_update_success is False


async def test_all_sources_failing_makes_sensors_unavailable(hass, setup):
    client = _client()
    entry = await setup(client)
    assert _state(hass, "calories").state == "300.0"

    for name in ("diary", "goals", "water_ml"):
        getattr(client, name).side_effect = MfpUnavailable("down")
    await _refresh(hass, entry)

    assert _state(hass, "calories").state == "unavailable"
    assert _state(hass, "water").state == "unavailable"


async def test_source_statuses_after_a_partial_failure(hass, setup):
    client = _client()
    entry = await setup(client)
    client.goals.side_effect = MfpUnavailable("down")
    client.water_ml.side_effect = MfpBadReply("odd")
    await _refresh(hass, entry)

    sources = entry.runtime_data.data.sources
    assert set(sources) == {"diary", "goals", "water"}
    assert sources["diary"].ok is True
    assert sources["diary"].error is None
    assert sources["diary"].stale is False
    assert sources["diary"].updated is not None
    # Both failures are within the hour, so the setup values are kept.
    assert sources["goals"].ok is False
    assert sources["goals"].error == "unavailable"
    assert sources["goals"].stale is True
    assert sources["water"].ok is False
    assert sources["water"].error == "bad_reply"
    assert sources["water"].stale is True


@pytest.mark.parametrize(
    ("error", "kind"),
    [(MfpUnavailable("down"), "unavailable"), (MfpBadReply("odd"), "bad_reply")],
)
async def test_failed_source_without_a_kept_value_is_reported(
    hass, setup, error, kind
):
    client = _client()
    client.goals.side_effect = error
    entry = await setup(client)

    status = entry.runtime_data.data.sources["goals"]
    assert (status.ok, status.error, status.stale, status.updated) == (
        False,
        kind,
        False,
        None,
    )


@pytest.mark.parametrize(
    ("name", "reply", "source"),
    [
        ("diary", 5, "diary"),
        ("diary", (None, None), "diary"),
        ("goals", ["not", "a", "record"], "goals"),
        ("goals", "text", "goals"),
    ],
)
async def test_a_reply_the_parsers_cannot_use_fails_only_that_source(
    hass, setup, name, reply, source
):
    client = _client()
    getattr(client, name).return_value = reply
    entry = await setup(client)

    assert entry.state is ConfigEntryState.LOADED
    sources = entry.runtime_data.data.sources
    assert sources[source].error == "bad_reply"
    assert sources[source].ok is False
    others = [s for n, s in sources.items() if n != source]
    assert all(s.ok for s in others)
    assert _reauth_sources(hass) == []


# Keeping the last good value ---------------------------------------------------


async def test_diary_is_kept_for_an_hour(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpUnavailable("down")

    freezer.tick(timedelta(minutes=59))
    await _refresh(hass, entry)
    assert _state(hass, "calories").state == "300.0"
    status = entry.runtime_data.data.sources["diary"]
    assert (status.ok, status.stale, status.error) == (False, True, "unavailable")
    assert status.updated.isoformat().startswith("2026-03-10T12:00:00")


async def test_diary_kept_for_exactly_an_hour_and_dropped_after(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpUnavailable("down")

    freezer.tick(HOUR)
    await _refresh(hass, entry)
    assert _state(hass, "calories").state == "300.0"

    freezer.tick(timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _state(hass, "calories").state == "unavailable"
    status = entry.runtime_data.data.sources["diary"]
    assert (status.ok, status.stale) == (False, False)
    assert status.updated is not None


async def test_the_kept_hour_is_counted_from_the_last_good_read(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpUnavailable("down")

    freezer.tick(timedelta(minutes=40))
    await _refresh(hass, entry)
    freezer.tick(timedelta(minutes=40))
    await _refresh(hass, entry)
    assert _state(hass, "calories").state == "unavailable"


async def test_diary_is_not_kept_across_midnight(hass, setup, freezer):
    client = _client()
    entry = await setup(client, start="2026-03-10 23:50:00+00:00")
    assert _state(hass, "calories").state == "300.0"
    client.diary.side_effect = MfpUnavailable("down")

    freezer.tick(timedelta(minutes=20))
    await _refresh(hass, entry)
    assert entry.runtime_data.data.date == "2026-03-11"
    assert _state(hass, "calories").state == "unavailable"


async def test_goals_are_kept_for_an_hour_then_dropped(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.goals.side_effect = MfpBadReply("odd")

    freezer.tick(timedelta(minutes=30))
    await _refresh(hass, entry)
    assert _state(hass, "calories").attributes["goal"] == 2000.0

    freezer.tick(timedelta(minutes=31))
    await _refresh(hass, entry)
    calories = _state(hass, "calories")
    assert calories.state == "300.0"
    assert "goal" not in calories.attributes
    assert "remaining" not in calories.attributes


async def test_goals_are_not_kept_across_midnight(hass, setup, freezer):
    client = _client()
    entry = await setup(client, start="2026-03-10 23:50:00+00:00")
    client.goals.side_effect = MfpUnavailable("down")

    freezer.tick(timedelta(minutes=20))
    await _refresh(hass, entry)
    assert "goal" not in _state(hass, "calories").attributes


async def test_water_is_kept_for_an_hour_then_unknown(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.water_ml.side_effect = MfpBadReply("not json")

    freezer.tick(timedelta(minutes=30))
    await _refresh(hass, entry)
    assert _state(hass, "calories").state == "300.0"
    assert _state(hass, "water").state == "500.0"

    freezer.tick(timedelta(minutes=31))
    await _refresh(hass, entry)
    assert _state(hass, "calories").state == "300.0"
    assert _state(hass, "water").state == "unknown"


async def test_water_is_not_kept_across_midnight(hass, setup, freezer):
    client = _client()
    entry = await setup(client, start="2026-03-10 23:50:00+00:00")
    client.water_ml.side_effect = MfpUnavailable("down")

    freezer.tick(timedelta(minutes=20))
    await _refresh(hass, entry)
    assert _state(hass, "water").state == "unknown"


async def test_a_kept_value_is_replaced_by_the_next_good_read(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.water_ml.side_effect = MfpUnavailable("down")
    await _refresh(hass, entry)
    assert entry.runtime_data.data.sources["water"].stale is True

    client.water_ml.side_effect = None
    client.water_ml.return_value = 750.0
    await _refresh(hass, entry)
    assert _state(hass, "water").state == "750.0"
    assert entry.runtime_data.data.sources["water"].stale is False


async def test_goals_with_no_goals_reply_do_not_fail_the_update(hass, setup):
    client = _client()
    entry = await setup(client)
    client.goals.side_effect = MfpBadReply("no goals record")
    await _refresh(hass, entry)

    assert entry.runtime_data.last_update_success is True
    assert _state(hass, "calories").state == "300.0"


async def test_failed_diary_without_a_kept_value_hides_calories(hass, setup):
    """No diary read means no calories, not a goal with exercise dropped."""
    client = _client()
    client.goals.return_value = {
        "default_goal": {"energy": 2000, "assign_exercise_energy": True}
    }
    client.diary.side_effect = MfpUnavailable("down")
    entry = await setup(client)

    assert entry.state is ConfigEntryState.LOADED
    calories = _state(hass, "calories")
    assert calories.state == "unavailable"
    assert "goal" not in calories.attributes
    assert _state(hass, "diary").state == "unavailable"
    assert _state(hass, "exercise_diary").state == "unavailable"
    assert _state(hass, "water").state == "500.0"


# Empty day ----------------------------------------------------------------------


async def test_a_day_with_nothing_logged_reads_zero_with_the_goal_remaining(
    hass, setup
):
    client = _client()
    client.diary.return_value = ([], [])
    client.goals.return_value = {"default_goal": {"energy": 2000, "protein": 100}}
    entry = await setup(client)

    calories = _state(hass, "calories")
    assert float(calories.state) == 0
    assert calories.attributes["remaining"] == 2000.0
    assert calories.attributes["percent_of_goal"] == 0.0
    assert float(_state(hass, "protein").state) == 0
    assert _state(hass, "protein").attributes["remaining"] == 100.0

    diary = _state(hass, "diary")
    assert diary.state == "0"
    assert diary.attributes["totals"]["energy"] == 0
    assert diary.attributes["totals"]["protein"] == 0
    assert diary.attributes["remaining"] == {"energy": 2000.0, "protein": 100.0}

    totals = entry.runtime_data.data.totals
    assert set(totals) == set(SENSOR_NUTRIENT_KEYS)
    assert all(value == 0 for value in totals.values())
    assert totals["fiber"] == 0
    assert totals["added_sugars"] == 0


async def test_failed_diary_is_unavailable_not_zero(hass, setup):
    client = _client()
    client.diary.side_effect = MfpUnavailable("down")
    await setup(client)

    assert _state(hass, "calories").state == "unavailable"
    assert _state(hass, "diary").state == "unavailable"


async def test_a_nutrient_no_entry_provided_stays_unknown(hass, setup):
    entry = await setup()

    totals = entry.runtime_data.data.totals
    assert totals == {"energy": 300.0}
    assert "fiber" not in totals
    assert float(_state(hass, "calories").state) == 300


# Refresh token ------------------------------------------------------------------


async def test_rotated_token_is_saved_after_a_good_update(hass, setup):
    client = _client()
    entry = await setup(client)
    client.refresh_token = "rotated-token"
    await _refresh(hass, entry)

    assert entry.data[CONF_REFRESH_TOKEN] == "rotated-token"


async def test_rotated_token_is_saved_when_one_source_fails(hass, setup):
    client = _client()
    entry = await setup(client)
    client.refresh_token = "rotated-token"
    client.goals.side_effect = MfpUnavailable("down")
    await _refresh(hass, entry)

    assert entry.runtime_data.last_update_success is True
    assert entry.data[CONF_REFRESH_TOKEN] == "rotated-token"


async def test_rotated_token_is_saved_when_every_source_fails(hass, setup):
    client = _client()
    entry = await setup(client)
    client.refresh_token = "rotated-token"
    for name in ("diary", "goals", "water_ml"):
        getattr(client, name).side_effect = MfpUnavailable("down")
    await _refresh(hass, entry)

    assert entry.runtime_data.last_update_success is False
    assert entry.data[CONF_REFRESH_TOKEN] == "rotated-token"


async def test_rotated_token_is_saved_when_a_source_is_rejected(hass, setup):
    client = _client()
    entry = await setup(client)
    client.refresh_token = "rotated-token"
    client.water_ml.side_effect = MfpRejected("refused")
    await _refresh(hass, entry)

    assert _reauth_sources(hass) == [SOURCE_REAUTH]
    assert entry.data[CONF_REFRESH_TOKEN] == "rotated-token"


async def test_rotated_token_is_saved_when_throttled(hass, setup):
    client = _client()
    entry = await setup(client)
    client.refresh_token = "rotated-token"
    client.diary.side_effect = MfpThrottled("slow down", None)
    await _refresh(hass, entry)

    assert entry.data[CONF_REFRESH_TOKEN] == "rotated-token"


async def test_an_unchanged_token_does_not_touch_the_entry(hass, setup):
    client = _client()
    entry = await setup(client)
    with patch.object(hass.config_entries, "async_update_entry") as update:
        await _refresh(hass, entry)
    update.assert_not_called()


# Closing and setup failures -----------------------------------------------------


async def test_failed_setup_closes_the_client(hass, setup):
    client = _client()
    for name in ("diary", "goals", "water_ml"):
        getattr(client, name).side_effect = MfpUnavailable("down")
    entry = await setup(client)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    client.close.assert_called_once_with()


async def test_rejected_setup_closes_the_client(hass, setup):
    client = _client()
    client.diary.side_effect = MfpRejected("refused")
    entry = await setup(client)

    assert entry.state is not ConfigEntryState.LOADED
    client.close.assert_called_once_with()
    assert _reauth_sources(hass) == [SOURCE_REAUTH]


async def test_unload_closes_the_client(hass, setup):
    client = _client()
    entry = await setup(client)
    client.close.assert_not_called()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    client.close.assert_called_once_with()


@pytest.mark.parametrize(
    "error", [MfpUnavailable("down"), MfpBadReply("odd"), MfpRejected("refused")]
)
async def test_client_construction_failure_retries_setup(hass, setup, error):
    factory = MagicMock(side_effect=error)
    entry = await setup(factory=factory)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    factory.assert_called_once_with(OLD_TOKEN, USER)
