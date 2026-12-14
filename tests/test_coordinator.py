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
from custom_components.myfitnesspal.coordinator import OUTAGE_PAUSE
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

    async def _setup(
        client=None,
        *,
        factory=None,
        start=START,
        tz="UTC",
        options=None,
        midnight=False,
    ):
        await hass.config.async_set_time_zone(tz)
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
            options=options or {},
        )
        entry.add_to_hass(hass)
        hass.config.components.add("frontend")
        for target, kwargs in (
            ("custom_components.myfitnesspal.coordinator.Client", {"new": factory}),
            ("custom_components.myfitnesspal.async_setup", {"return_value": True}),
        ) + (
            ()
            if midnight
            else (
                (
                    "custom_components.myfitnesspal.async_track_time_change",
                    {"return_value": lambda: None},
                ),
            )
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


def _want_goals(entry):
    """Make the next update read the goals, as a goals update would."""
    entry.runtime_data.request_goals()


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
    assert _asked(client) == ["diary", "water_ml"]
    assert client.diary.call_count == 1
    assert client.diary.call_args.args[0].isoformat() == "2026-03-10"
    assert client.water_ml.call_args.args[0].isoformat() == "2026-03-10"

    client.reset_mock()
    _want_goals(entry)
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert client.goals.call_count == 1


@pytest.mark.parametrize(
    ("failing", "later"),
    [("diary", ["goals", "water_ml"]), ("goals", ["water_ml"])],
)
async def test_nothing_more_is_asked_after_a_rejection(hass, setup, failing, later):
    client = _client()
    entry = await setup(client)
    client.reset_mock()
    getattr(client, failing).side_effect = MfpRejected("refused")
    _want_goals(entry)
    await _refresh(hass, entry)

    asked = _asked(client)
    assert failing in asked
    assert not set(later) & set(asked)
    assert _reauth_sources(hass) == [SOURCE_REAUTH]


async def test_a_rejection_from_water_alone_does_not_start_reauth(hass, setup):
    client = _client()
    entry = await setup(client)
    client.reset_mock()
    client.water_ml.side_effect = MfpRejected("refused")
    await _refresh(hass, entry)

    coordinator = entry.runtime_data
    assert _asked(client) == ["diary", "water_ml"]
    assert _reauth_sources(hass) == []
    assert coordinator.last_update_success is True
    assert coordinator.data.sources["water"].error == "rejected"
    assert coordinator.data.sources["diary"].ok is True


@pytest.mark.parametrize(
    ("failing", "later"),
    [("diary", ["goals", "water_ml"]), ("goals", ["water_ml"]), ("water_ml", [])],
)
async def test_nothing_more_is_asked_after_a_throttle(hass, setup, failing, later):
    client = _client()
    entry = await setup(client)
    client.reset_mock()
    getattr(client, failing).side_effect = MfpThrottled("slow down", 120)
    _want_goals(entry)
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
    client.goals.side_effect = MfpThrottled("slow down", None)
    _want_goals(entry)
    await _refresh(hass, entry)
    client.goals.side_effect = None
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


@pytest.mark.parametrize("failing", ["diary", "goals"])
async def test_a_failed_sign_in_stops_later_reads(hass, setup, failing):
    client = _client()
    entry = await setup(client)
    client.reset_mock()
    err = MfpUnavailable("down")
    err.sign_in = True
    getattr(client, failing).side_effect = err
    _want_goals(entry)
    await _refresh(hass, entry)

    asked = _asked(client)
    assert asked == (["diary"] if failing == "diary" else ["diary", "goals"])
    assert _reauth_sources(hass) == []


@pytest.mark.parametrize("error", [MfpUnavailable("down"), MfpBadReply("odd")])
async def test_other_failures_do_not_stop_later_reads(hass, setup, error):
    client = _client()
    entry = await setup(client)
    client.reset_mock()
    client.diary.side_effect = error
    _want_goals(entry)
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
    # A pause longer than six hours also makes the goals due.
    if pause > 6 * 3600:
        assert _asked(client) == ["diary", "goals", "water_ml"]
    else:
        assert _asked(client) == ["diary", "water_ml"]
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
    assert _asked(client) == ["diary", "water_ml"]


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


# Water on its own host ----------------------------------------------------------


@pytest.mark.parametrize(
    ("retry_after", "pause"), [(None, 3600), (7200, 7200), (10**9, 86400)]
)
async def test_a_water_throttle_pauses_only_water(
    hass, setup, freezer, retry_after, pause
):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    client.water_ml.side_effect = MfpThrottled("slow down", retry_after)
    client.reset_mock()
    _want_goals(entry)
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert coordinator.last_update_success is True
    assert coordinator.data.sources["water"].error == "throttled"
    # The kept value is still shown within the stale hour.
    assert _state(hass, "water").state == "500.0"

    client.water_ml.side_effect = None
    client.reset_mock()
    freezer.tick(timedelta(seconds=pause - 1))
    _want_goals(entry)
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals"]
    assert coordinator.last_update_success is True
    assert coordinator.data.sources["water"].error == "throttled"
    assert coordinator.data.sources["diary"].ok is True

    client.reset_mock()
    freezer.tick(timedelta(seconds=1))
    _want_goals(entry)
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert coordinator.data.sources["water"].error is None
    assert _state(hass, "water").state == "500.0"


async def test_a_paused_water_is_unavailable_once_the_kept_hour_is_over(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    client.water_ml.side_effect = MfpThrottled("slow down", 7200)
    await _refresh(hass, entry)
    client.reset_mock()

    freezer.tick(timedelta(minutes=61))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary"]
    assert entry.runtime_data.data.sources["water"].error == "throttled"
    assert _state(hass, "water").state == "unavailable"
    assert _state(hass, "calories").state == "300.0"


# Rejection, outages and polling -------------------------------------------------


async def test_rejection_starts_reauth(hass, setup):
    client = _client()
    entry = await setup(client)
    assert _reauth_sources(hass) == []

    client.goals.side_effect = MfpRejected("refused")
    _want_goals(entry)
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


async def test_an_outage_waits_before_asking_again(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    for name in SOURCES:
        getattr(client, name).side_effect = MfpUnavailable("down")
    await _refresh(hass, entry)
    assert entry.runtime_data.last_update_success is False
    for name in SOURCES:
        getattr(client, name).side_effect = None
    client.reset_mock()

    freezer.tick(OUTAGE_PAUSE - timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == []
    assert entry.runtime_data.last_update_success is False

    freezer.tick(timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    assert entry.runtime_data.last_update_success is True


async def test_the_outage_wait_is_fourteen_minutes():
    assert OUTAGE_PAUSE == timedelta(minutes=14)


async def test_a_retried_setup_waits_out_an_outage(hass, setup, freezer):
    client = _client()
    for name in SOURCES:
        getattr(client, name).side_effect = MfpUnavailable("down")
    entry = await setup(client)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert _asked(client) == ["diary", "goals", "water_ml"]
    for name in SOURCES:
        getattr(client, name).side_effect = None
    client.reset_mock()

    freezer.tick(timedelta(minutes=13))
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert _asked(client) == []

    freezer.tick(timedelta(minutes=1))
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_an_outage_does_not_shorten_a_throttle_pause(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpThrottled("slow down", None)
    await _refresh(hass, entry)
    client.diary.side_effect = None
    client.reset_mock()

    freezer.tick(timedelta(minutes=40))
    await _refresh(hass, entry)
    assert _asked(client) == []
    freezer.tick(timedelta(minutes=19))
    await _refresh(hass, entry)
    assert _asked(client) == []
    freezer.tick(timedelta(minutes=1))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]


async def test_a_partial_failure_sets_no_outage_wait(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpUnavailable("down")
    client.goals.side_effect = MfpUnavailable("down")
    _want_goals(entry)
    await _refresh(hass, entry)
    assert entry.runtime_data.last_update_success is True
    client.reset_mock()

    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]


# Failure of the whole update ----------------------------------------------------


async def test_update_fails_only_when_no_source_succeeded(hass, setup):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data

    client.diary.side_effect = MfpUnavailable("down")
    client.goals.side_effect = MfpBadReply("odd")
    _want_goals(entry)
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
    _want_goals(entry)
    await _refresh(hass, entry)

    assert _state(hass, "calories").state == "unavailable"
    assert _state(hass, "water").state == "unavailable"


async def test_source_statuses_after_a_partial_failure(hass, setup):
    client = _client()
    entry = await setup(client)
    client.goals.side_effect = MfpUnavailable("down")
    client.water_ml.side_effect = MfpBadReply("odd")
    _want_goals(entry)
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


async def test_goals_are_kept_for_twelve_hours_then_dropped(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.goals.side_effect = MfpBadReply("odd")

    freezer.tick(timedelta(hours=6))
    await _refresh(hass, entry)
    assert _state(hass, "calories").attributes["goal"] == 2000.0
    status = entry.runtime_data.data.sources["goals"]
    assert (status.ok, status.stale, status.error) == (False, True, "bad_reply")
    assert status.updated.isoformat().startswith("2026-03-10T12:00:00")

    freezer.tick(timedelta(hours=6))
    await _refresh(hass, entry)
    assert _state(hass, "calories").attributes["goal"] == 2000.0

    freezer.tick(timedelta(seconds=1))
    await _refresh(hass, entry)
    calories = _state(hass, "calories")
    assert calories.state == "300.0"
    assert "goal" not in calories.attributes
    assert "remaining" not in calories.attributes
    assert entry.runtime_data.data.goal_source == "unavailable"


async def test_a_failed_goals_read_is_retried_on_each_update(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.goals.side_effect = MfpUnavailable("down")

    freezer.tick(timedelta(hours=6))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]

    freezer.tick(timedelta(minutes=15))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]

    client.goals.side_effect = None
    client.goals.return_value = {"default_goal": {"energy": 1800}}
    freezer.tick(timedelta(minutes=15))
    await _refresh(hass, entry)
    assert _state(hass, "calories").attributes["goal"] == 1800.0
    status = entry.runtime_data.data.sources["goals"]
    assert (status.ok, status.stale, status.error) == (True, False, None)

    client.reset_mock()
    freezer.tick(timedelta(minutes=15))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]


async def test_goals_are_kept_across_midnight(hass, setup, freezer):
    client = _client()
    entry = await setup(client, start="2026-03-10 23:50:00+00:00")

    freezer.tick(timedelta(minutes=20))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    assert entry.runtime_data.data.date == "2026-03-11"
    assert _state(hass, "calories").attributes["goal"] == 2000.0


async def test_a_failed_goals_read_keeps_the_record_across_midnight(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client, start="2026-03-10 23:50:00+00:00")
    client.goals.side_effect = MfpUnavailable("down")

    freezer.tick(timedelta(minutes=20))
    _want_goals(entry)
    await _refresh(hass, entry)
    assert _state(hass, "calories").attributes["goal"] == 2000.0
    assert entry.runtime_data.data.sources["goals"].stale is True


async def test_water_is_kept_for_an_hour_then_unavailable(hass, setup, freezer):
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
    assert _state(hass, "water").state == "unavailable"


async def test_water_is_not_kept_across_midnight(hass, setup, freezer):
    client = _client()
    entry = await setup(client, start="2026-03-10 23:50:00+00:00")
    client.water_ml.side_effect = MfpUnavailable("down")

    freezer.tick(timedelta(minutes=20))
    await _refresh(hass, entry)
    assert _state(hass, "water").state == "unavailable"


async def test_a_successful_water_read_of_none_is_unknown(hass, setup):
    client = _client()
    client.water_ml.return_value = None
    await setup(client)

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
    _want_goals(entry)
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


async def test_an_empty_day_zeroes_every_nutrient_that_has_a_goal(hass, setup):
    client = _client()
    client.diary.return_value = ([], [])
    client.goals.return_value = {
        "default_goal": {
            "energy": {"value": 2000, "unit": "calories"},
            "vitamin_a": 900,
            "iron": 18,
            "assign_exercise_energy": "off",
            "exercise_fat_percentage": 20,
            "meal_goals": [],
        }
    }
    entry = await setup(client)

    data = entry.runtime_data.data
    assert data.totals["vitamin_a"] == 0 and data.totals["iron"] == 0
    assert data.remaining["vitamin_a"] == 900.0
    assert data.remaining["iron"] == 18.0
    assert set(data.remaining) == {"energy", "vitamin_a", "iron"}
    assert data.totals["fiber"] == 0  # sensor nutrients are still zeroed


# Goal adjustment ----------------------------------------------------------------

_RUN = {
    "id": "x1",
    "exercise": {"description": "Example Run", "type": "cardio"},
    "energy": {"value": 400, "unit": "calories"},
}


def _goals_client(assign, exercise, **extra):
    client = _client()
    client.diary.return_value = (client.diary.return_value[0], exercise)
    goal = {
        "energy": {"value": 2000, "unit": "calories"},
        "protein": 100,
        "exercise_protein_percentage": 50,
        "meal_goals": [{"meal_index": 0, "energy": {"value": 500, "unit": "calories"}}],
        **extra,
    }
    if assign is not None:
        goal["assign_exercise_energy"] = assign
    client.goals.return_value = {"default_goal": goal}
    return client


async def test_goals_are_adjusted_and_free_of_settings(hass, setup):
    entry = await setup(_goals_client("on", [_RUN]))

    calories = _state(hass, "calories")
    assert calories.attributes["goal"] == 2400.0
    assert calories.attributes["base_goal"] == 2000.0
    assert calories.attributes["goal_adjustment"] == "applied"
    assert _state(hass, "protein").attributes["goal"] == pytest.approx(100 + 400 * 0.5 / 4)

    diary = _state(hass, "diary").attributes
    assert diary["goal_adjustment"] == "applied"
    for key in ("goals", "base_goals", "remaining"):
        assert set(diary[key]) <= {"energy", "protein"}
    assert set(entry.runtime_data.data.base_goals) == {"energy", "protein"}


async def test_goals_are_the_base_goals_when_the_setting_is_off(hass, setup):
    await setup(_goals_client("off", [_RUN]))

    calories = _state(hass, "calories")
    assert calories.attributes["goal"] == 2000.0
    assert calories.attributes["goal_adjustment"] == "off"
    assert _state(hass, "diary").attributes["goal_adjustment"] == "off"


@pytest.mark.parametrize("assign", [None, "", 1])
async def test_an_unknown_setting_publishes_base_goals_as_unknown(hass, setup, assign):
    await setup(_goals_client(assign, [_RUN]))

    calories = _state(hass, "calories")
    assert calories.attributes["goal"] == 2000.0
    assert calories.attributes["goal_adjustment"] == "unknown"
    assert _state(hass, "diary").attributes["goal_adjustment"] == "unknown"


async def test_unknown_exercise_energy_is_unknown_not_zero(hass, setup):
    bare_run = {"id": "x2", "exercise": {"description": "Example Run", "type": "cardio"}}
    await setup(_goals_client("on", [_RUN, bare_run]))

    assert _state(hass, "calories").attributes["goal"] == 2000.0
    assert _state(hass, "calories").attributes["goal_adjustment"] == "unknown"
    assert _state(hass, "exercise_calories").state == "unknown"
    exercise = _state(hass, "exercise_diary")
    assert exercise.state == "2"
    assert exercise.attributes["goal_adjustment_calories"] is None
    assert exercise.attributes["exercise_calories"] is None


async def test_an_off_setting_stays_off_when_exercise_energy_is_unknown(hass, setup):
    bare_run = {"id": "x2", "exercise": {"description": "Example Run", "type": "cardio"}}
    await setup(_goals_client("off", [bare_run]))

    assert _state(hass, "calories").attributes["goal_adjustment"] == "off"


async def test_a_kilojoule_goal_and_exercise_reply(hass, setup):
    run = {**_RUN, "energy": {"value": 4184, "unit": "kilojoules"}}
    client = _goals_client("on", [run])
    client.goals.return_value["default_goal"]["energy"] = {
        "value": 8368,
        "unit": "kilojoules",
    }
    await setup(client)

    calories = _state(hass, "calories")
    assert calories.attributes["base_goal"] == pytest.approx(2000.0)
    assert calories.attributes["goal"] == pytest.approx(3000.0)
    assert _state(hass, "exercise_calories").state == "1000.0"


async def test_an_unknown_energy_unit_is_unknown_never_mislabeled(hass, setup):
    run = {**_RUN, "energy": {"value": 400, "unit": "joules"}}
    client = _goals_client("on", [run])
    client.diary.return_value = (
        [{**client.diary.return_value[0][0],
          "nutritional_contents": {"energy": {"value": 300, "unit": "joules"}}}],
        [run],
    )
    await setup(client)

    assert _state(hass, "calories").state == "unknown"
    assert _state(hass, "exercise_calories").state == "unknown"
    assert _state(hass, "calories").attributes["goal_adjustment"] == "unknown"


async def test_a_daily_goal_overrides_the_default_for_that_weekday(hass, setup):
    client = _goals_client("on", [_RUN])
    # START is a Tuesday.
    client.goals.return_value["daily_goals"] = [
        {"day_of_week": "monday", "group_id": "g", "energy": {"value": 1, "unit": "calories"}},
        {"day_of_week": "tuesday", "group_id": "g",
         "energy": {"value": 1500, "unit": "calories"}, "assign_exercise_energy": "off"},
    ]
    entry = await setup(client)

    assert entry.runtime_data.data.goal_source == "daily"
    calories = _state(hass, "calories")
    assert calories.attributes["base_goal"] == 1500.0
    assert calories.attributes["goal"] == 1500.0
    assert calories.attributes["goal_adjustment"] == "off"


async def test_an_adjusted_goal_is_clamped_at_zero(hass, setup):
    adjustment = {
        "id": "adj",
        "is_calorie_adjustment": True,
        "exercise": {"description": "Example Sync"},
        "energy": {"value": -2500, "unit": "calories"},
    }
    await setup(_goals_client("on", [adjustment]))

    assert _state(hass, "calories").attributes["goal"] == 0.0
    assert _state(hass, "protein").attributes["goal"] == 0.0


async def test_no_goals_means_no_adjustment_state(hass, setup):
    client = _client()
    client.goals.side_effect = MfpBadReply("none")
    entry = await setup(client)

    assert entry.runtime_data.data.goal_adjustment_state is None
    assert "goal_adjustment" not in _state(hass, "calories").attributes
    assert _state(hass, "diary").attributes["goal_adjustment"] is None


async def test_failed_diary_is_unavailable_not_zero(hass, setup):
    client = _client()
    client.diary.side_effect = MfpUnavailable("down")
    await setup(client)

    assert _state(hass, "calories").state == "unavailable"
    assert _state(hass, "diary").state == "unavailable"


@pytest.mark.parametrize(
    "suffix", ["exercise_calories", "exercise_duration", "exercise_diary"]
)
async def test_failed_diary_without_a_kept_value_hides_exercise_sensors(
    hass, setup, suffix
):
    client = _client()
    client.diary.side_effect = MfpUnavailable("down")
    await setup(client)

    assert _state(hass, suffix).state == "unavailable"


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
    _want_goals(entry)
    await _refresh(hass, entry)

    assert entry.runtime_data.last_update_success is True
    assert entry.data[CONF_REFRESH_TOKEN] == "rotated-token"


async def test_rotated_token_is_saved_when_every_source_fails(hass, setup):
    client = _client()
    entry = await setup(client)
    client.refresh_token = "rotated-token"
    for name in ("diary", "goals", "water_ml"):
        getattr(client, name).side_effect = MfpUnavailable("down")
    _want_goals(entry)
    await _refresh(hass, entry)

    assert entry.runtime_data.last_update_success is False
    assert entry.data[CONF_REFRESH_TOKEN] == "rotated-token"


async def test_rotated_token_is_saved_when_a_source_is_rejected(hass, setup):
    client = _client()
    entry = await setup(client)
    client.refresh_token = "rotated-token"
    client.diary.side_effect = MfpRejected("refused")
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


async def test_failed_platform_setup_closes_the_client(hass, setup):
    client = _client()
    with patch.object(
        hass.config_entries,
        "async_forward_entry_setups",
        side_effect=RuntimeError("platform failed"),
    ):
        entry = await setup(client)

    assert entry.state is not ConfigEntryState.LOADED
    client.close.assert_called_once_with()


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


# Reading the goals only now and then -----------------------------------------------


async def test_goals_are_read_again_after_six_hours(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.reset_mock()

    freezer.tick(timedelta(hours=6) - timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]

    client.goals.return_value = {"default_goal": {"energy": 1900}}
    client.reset_mock()
    freezer.tick(timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert _state(hass, "calories").attributes["goal"] == 1900.0

    # The six hours now run from that read.
    client.reset_mock()
    freezer.tick(timedelta(hours=5, minutes=59))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    client.reset_mock()
    freezer.tick(timedelta(minutes=1))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_a_goals_request_is_used_once_then_the_interval_resumes(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(hours=1))
    client.reset_mock()
    _want_goals(entry)
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]

    client.reset_mock()
    freezer.tick(timedelta(minutes=15))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]

    client.reset_mock()
    freezer.tick(timedelta(hours=5, minutes=45))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_goals_served_from_the_record_are_reported_as_ok(hass, setup, freezer):
    client = _client()
    entry = await setup(client)

    freezer.tick(timedelta(hours=2))
    await _refresh(hass, entry)
    status = entry.runtime_data.data.sources["goals"]
    assert status.ok is True
    assert status.stale is False
    assert status.error is None
    assert status.updated.isoformat().startswith("2026-03-10T12:00:00")
    assert _state(hass, "calories").attributes["goal"] == 2000.0


async def test_the_weekday_goal_follows_the_date_between_goals_reads(
    hass, setup, freezer
):
    client = _client()
    # 2026-03-10 is a Tuesday.
    client.goals.return_value = {
        "default_goal": {"energy": {"value": 2000, "unit": "calories"}},
        "daily_goals": [
            {"day_of_week": "tuesday", "group_id": "g",
             "energy": {"value": 1500, "unit": "calories"}},
            {"day_of_week": "wednesday", "group_id": "g",
             "energy": {"value": 1700, "unit": "calories"}},
        ],
    }
    entry = await setup(client, start="2026-03-10 23:50:00+00:00")
    assert _state(hass, "calories").attributes["goal"] == 1500.0

    freezer.tick(timedelta(minutes=20))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    assert entry.runtime_data.data.date == "2026-03-11"
    assert entry.runtime_data.data.goal_source == "daily"
    assert _state(hass, "calories").attributes["goal"] == 1700.0


async def test_a_failed_goals_read_at_setup_leaves_the_rest_working(hass, setup):
    client = _client()
    client.goals.side_effect = MfpUnavailable("down")
    entry = await setup(client)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.data.goal_source == "unavailable"
    calories = _state(hass, "calories")
    assert calories.state == "300.0"
    assert "goal" not in calories.attributes
    assert _state(hass, "water").state == "500.0"

    # With nothing stored, the next update asks again.
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_a_stored_goals_record_does_not_count_as_a_successful_read(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpUnavailable("down")
    client.water_ml.side_effect = MfpUnavailable("down")
    client.reset_mock()
    await _refresh(hass, entry)

    assert _asked(client) == ["diary", "water_ml"]
    assert entry.runtime_data.last_update_success is False
    assert _state(hass, "calories").state == "unavailable"

    # The outage wait applies as it does when all three fail.
    client.diary.side_effect = None
    client.water_ml.side_effect = None
    client.reset_mock()
    freezer.tick(OUTAGE_PAUSE - timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == []
    freezer.tick(timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    assert entry.runtime_data.last_update_success is True


async def test_reloading_the_entry_reads_the_goals_at_once(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(minutes=15))
    client.reset_mock()

    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert _asked(client) == ["diary", "goals", "water_ml"]
