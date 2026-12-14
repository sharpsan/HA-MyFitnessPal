"""How the coordinator reads, keeps, pauses and reports. Invented data only."""

import asyncio
from datetime import timedelta
import threading
import time
from unittest.mock import MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.myfitnesspal import async_unload_entry

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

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
from custom_components.myfitnesspal.coordinator import (
    GOALS_RETRY,
    MIN_REQUEST_GAP,
    OUTAGE_PAUSE,
    SHARED_WAIT,
    WATER_RETRY,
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
    _CLOCK["freezer"] = freezer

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


_CLOCK = {}


def _space_out(entry):
    """Move the frozen clock on so MyFitnessPal may be asked again."""
    last = entry.runtime_data._last_asked
    now = dt_util.utcnow()
    if last is not None and now - last < MIN_REQUEST_GAP:
        _CLOCK["freezer"].tick(last + MIN_REQUEST_GAP - now)


async def _refresh(hass, entry, *, spaced=True):
    """Update now; by default a minute after MyFitnessPal was last asked."""
    if spaced:
        _space_out(entry)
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


async def test_nothing_more_is_asked_after_a_rejection(hass, setup):
    client = _client()
    entry = await setup(client)
    client.reset_mock()
    client.diary.side_effect = MfpRejected("refused")
    _want_goals(entry)
    await _refresh(hass, entry)

    assert _asked(client) == ["diary"]
    assert _reauth_sources(hass) == [SOURCE_REAUTH]


async def test_a_refused_goals_read_after_a_good_diary_is_a_goals_failure(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    freezer.tick(timedelta(hours=7))
    client.reset_mock()
    client.goals.side_effect = MfpRejected("refused")
    await _refresh(hass, entry)

    # The goals read failed; the sign-in is not in question, so the water
    # read still goes ahead.
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert _reauth_sources(hass) == []
    assert coordinator.last_update_success is True
    assert coordinator._rejected_token is None
    goals = coordinator.data.sources["goals"]
    assert (goals.ok, goals.stale, goals.error) == (False, True, "rejected")
    assert coordinator.data.sources["diary"].ok is True
    assert _state(hass, "calorie_goal").state == "2000.0"

    # Retried after an hour, not at every update.
    freezer.tick(timedelta(minutes=30))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    assert coordinator.data.sources["goals"].error == "rejected"
    freezer.tick(timedelta(minutes=30))
    client.goals.side_effect = None
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert coordinator.data.sources["goals"].ok is True
    assert _reauth_sources(hass) == []


async def test_a_refused_goals_read_without_a_good_diary_is_a_refused_sign_in(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(hours=7))
    client.reset_mock()
    # The diary failed in a way that does not stop the reads.
    client.diary.side_effect = MfpBadReply("odd")
    client.goals.side_effect = MfpRejected("refused")
    await _refresh(hass, entry)

    assert _asked(client)[:2] == ["diary", "goals"]
    assert _reauth_sources(hass) == [SOURCE_REAUTH]
    assert entry.runtime_data._rejected_token == OLD_TOKEN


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
    # What was read before the throttle is still published, and a diary that
    # is throttled keeps its value from earlier in the hour.
    coordinator = entry.runtime_data
    assert coordinator.last_update_success is True
    sources = coordinator.data.sources
    assert sources["diary"].ok is (failing != "diary")
    name = "water" if failing == "water_ml" else failing
    assert sources[name].error == "throttled"
    assert sources[name].stale is True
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
    # The goals on hand keep the update successful; nothing was asked.
    assert entry.runtime_data.last_update_success is True
    assert entry.runtime_data.data.sources["diary"].error == "waiting"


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
    assert client.diary.call_count == 1
    # The diary from setup is still shown, as kept.
    assert entry.runtime_data.last_update_success is True
    assert entry.runtime_data.data.sources["diary"].error == "throttled"
    assert _state(hass, "calories").state == "300.0"

    client.diary.side_effect = None
    client.reset_mock()

    freezer.tick(timedelta(seconds=pause - 1))
    await _refresh(hass, entry)
    assert _asked(client) == []
    # Only the goals on hand are left to show (if they are under twelve
    # hours old, else nothing is), and the kept diary is over its hour.
    assert entry.runtime_data.last_update_success is (pause <= 12 * 3600)
    if pause <= 12 * 3600:
        assert entry.runtime_data.data.sources["diary"].error == "waiting"
    assert _state(hass, "calories").state == "unavailable"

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

    client.diary.side_effect = MfpRejected("refused")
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

    # Kept values from setup keep the updates successful.
    assert entry.runtime_data.last_update_success is True
    assert _reauth_sources(hass) == []
    assert entry.runtime_data._unsub_refresh is not None


async def test_an_outage_during_token_refresh_keeps_polling(hass, setup):
    client = _client()
    entry = await setup(client)
    # The sign-in has run out, so the diary read failed while renewing it.
    client.signed_in = False
    client.diary.side_effect = MfpUnavailable("sign-in unavailable")
    client.reset_mock()
    await _refresh(hass, entry)

    # The reads after it would only repeat the renewal: they are not made.
    assert _asked(client) == ["diary"]
    assert _reauth_sources(hass) == []
    assert entry.runtime_data.last_update_success is True
    assert entry.runtime_data.data.sources["diary"].error == "unavailable"
    assert entry.runtime_data.data.sources["water"].error == "skipped"
    assert entry.runtime_data._unsub_refresh is not None


async def test_a_data_read_failing_with_a_valid_sign_in_does_not_stop_the_rest(
    hass, setup
):
    client = _client()
    entry = await setup(client)
    client.signed_in = True
    client.diary.side_effect = MfpUnavailable("down")
    _want_goals(entry)
    client.reset_mock()
    await _refresh(hass, entry)

    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert entry.runtime_data.data.sources["goals"].ok is True
    assert entry.runtime_data.data.sources["water"].ok is True


async def test_a_failed_goals_read_without_a_sign_in_ends_the_update_too(
    hass, setup
):
    client = _client()
    entry = await setup(client)
    client.signed_in = False
    client.goals.side_effect = MfpUnavailable("down")
    _want_goals(entry)
    client.reset_mock()
    await _refresh(hass, entry)

    assert _asked(client) == ["diary", "goals"]


async def test_an_outage_waits_before_asking_again(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    for name in SOURCES:
        getattr(client, name).side_effect = MfpUnavailable("down")
    await _refresh(hass, entry)
    sources = entry.runtime_data.data.sources
    assert (sources["diary"].error, sources["diary"].stale) == ("unavailable", True)
    for name in SOURCES:
        getattr(client, name).side_effect = None
    client.reset_mock()

    freezer.tick(OUTAGE_PAUSE - timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == []
    assert entry.runtime_data.data.sources["diary"].error == "waiting"

    freezer.tick(timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    assert entry.runtime_data.last_update_success is True


async def test_a_round_of_unusable_replies_and_failures_waits_too(
    hass, setup, freezer
):
    """A reply that cannot be read is not an answer."""
    client = _client()
    entry = await setup(client)
    client.diary.return_value = 5
    client.water_ml.side_effect = MfpUnavailable("down")
    await _refresh(hass, entry)
    assert entry.runtime_data.data.sources["diary"].error == "bad_reply"
    client.reset_mock()

    freezer.tick(OUTAGE_PAUSE - timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == []
    assert entry.runtime_data.data.sources["diary"].error == "waiting"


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

    # The goals read failed in that first round, so it waits its own hour
    # too; the diary and water are asked as soon as the outage wait is over.
    freezer.tick(timedelta(minutes=1))
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert _asked(client) == ["diary", "water_ml"]
    assert entry.runtime_data.data.sources["goals"].error == "unavailable"
    assert _state(hass, "calories").state == "300.0"

    client.reset_mock()
    freezer.tick(GOALS_RETRY)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert _state(hass, "calorie_goal").state == "2000.0"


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
    # No outage wait; only the failed goals read waits, for its own hour.
    assert _asked(client) == ["diary", "water_ml"]


# Failure of the whole update ----------------------------------------------------


async def test_update_fails_only_when_nothing_is_left_to_show(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data

    client.diary.side_effect = MfpUnavailable("down")
    client.goals.side_effect = MfpBadReply("odd")
    _want_goals(entry)
    await _refresh(hass, entry)
    assert coordinator.last_update_success is True

    # With every read failing, kept values still count within their time.
    client.water_ml.side_effect = MfpUnavailable("down")
    freezer.tick(timedelta(minutes=20))
    await _refresh(hass, entry)
    assert coordinator.last_update_success is True

    # Once the kept diary, water and goals are all too old, the update fails.
    freezer.tick(timedelta(hours=13))
    await _refresh(hass, entry)
    assert coordinator.last_update_success is False


async def test_all_sources_failing_keeps_values_then_makes_sensors_unavailable(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    assert _state(hass, "calories").state == "300.0"

    for name in ("diary", "goals", "water_ml"):
        getattr(client, name).side_effect = MfpUnavailable("down")
    _want_goals(entry)
    await _refresh(hass, entry)

    coordinator = entry.runtime_data
    assert coordinator.last_update_success is True
    for source in ("diary", "goals", "water"):
        status = coordinator.data.sources[source]
        assert (status.ok, status.stale, status.error) == (False, True, "unavailable")
    assert _state(hass, "calories").state == "300.0"
    assert _state(hass, "water").state == "500.0"

    freezer.tick(timedelta(hours=13))
    await _refresh(hass, entry)
    assert coordinator.last_update_success is False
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


async def test_a_failed_goals_read_is_retried_after_an_hour(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.goals.side_effect = MfpUnavailable("down")

    freezer.tick(timedelta(hours=6))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    failed_at = dt_util.utcnow()
    status = entry.runtime_data.data.sources["goals"]
    assert (status.ok, status.stale, status.error) == (False, True, "unavailable")

    # Not on the next updates.
    for minutes in (15, 30, 59):
        freezer.move_to(failed_at + timedelta(minutes=minutes))
        client.reset_mock()
        await _refresh(hass, entry)
        assert _asked(client) == ["diary", "water_ml"]
        assert _state(hass, "calories").attributes["goal"] == 2000.0

    # Once the hour is over, once.
    client.goals.side_effect = None
    client.goals.return_value = {"default_goal": {"energy": 1800}}
    freezer.move_to(failed_at + GOALS_RETRY)
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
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


async def test_percent_of_goal_keeps_one_decimal(hass, setup):
    client = _client()
    client.goals.return_value = {"default_goal": {"energy": 900}}
    await setup(client)

    assert _state(hass, "calories").attributes["percent_of_goal"] == 33.3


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

    assert entry.runtime_data.last_update_success is True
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


async def _a_moment(hass):
    """Let a started task run (the frozen clock rules out asyncio.sleep)."""
    await hass.async_add_executor_job(time.sleep, 0.2)
    for _ in range(10):
        await asyncio.sleep(0)


async def _start_a_blocked_update(hass, setup, freezer):
    """Return the entry, its client and the events of an update held in flight."""
    client = _client()
    entry = await setup(client)
    entered, release = threading.Event(), threading.Event()
    day = _client().diary.return_value

    def blocked_diary(_day):
        entered.set()
        assert release.wait(10)
        # The library renews the sign-in on the way.
        client.refresh_token = "renewed-refresh-token"
        return day

    client.diary.side_effect = blocked_diary
    freezer.tick(timedelta(minutes=15))
    update = hass.async_create_task(entry.runtime_data.async_refresh())
    assert await hass.async_add_executor_job(entered.wait, 10)
    return entry, client, release, update


async def test_unload_waits_for_an_update_under_way_and_saves_its_token(
    hass, setup, freezer
):
    entry, client, release, update = await _start_a_blocked_update(
        hass, setup, freezer
    )
    unload = hass.async_create_task(hass.config_entries.async_unload(entry.entry_id))
    await _a_moment(hass)
    # The update has not finished, so the client is still open.
    assert not unload.done()
    client.close.assert_not_called()

    release.set()
    assert await unload
    await update
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    assert entry.data[CONF_REFRESH_TOKEN] == "renewed-refresh-token"
    client.close.assert_called_once_with()


async def test_nothing_is_written_to_the_memory_after_a_reload_took_over(
    hass, setup, freezer
):
    entry, client, release, update = await _start_a_blocked_update(
        hass, setup, freezer
    )
    old = entry.runtime_data
    reload = hass.async_create_task(hass.config_entries.async_reload(entry.entry_id))
    await _a_moment(hass)
    assert not reload.done()
    release.set()
    await reload
    await update
    await hass.async_block_till_done()

    assert entry.runtime_data is not old
    memory = hass.data[DOMAIN]["memory"][entry.entry_id]
    snapshot = dict(memory)
    # The old coordinator is finished: it writes nothing more, now or later.
    assert not old._update_lock.locked()
    await old.async_wait_idle()
    freezer.tick(timedelta(minutes=30))
    await hass.async_block_till_done()
    assert {k: v for k, v in memory.items() if k != "data"} == {
        k: v for k, v in snapshot.items() if k != "data"
    }
    assert entry.state is ConfigEntryState.LOADED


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

    # With nothing stored, the goals are still not asked on every update.
    for minutes in (1, 15, 59):
        _CLOCK["freezer"].move_to(
            dt_util.parse_datetime(START) + timedelta(minutes=minutes)
        )
        client.reset_mock()
        await _refresh(hass, entry)
        assert _asked(client) == ["diary", "water_ml"]

    # An hour after the failure, once.
    _CLOCK["freezer"].move_to(dt_util.parse_datetime(START) + GOALS_RETRY)
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_a_long_outage_leaves_only_the_goals(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    # Past the hour the diary and water are kept, within the goals' twelve.
    freezer.tick(timedelta(minutes=61))
    client.diary.side_effect = MfpUnavailable("down")
    client.water_ml.side_effect = MfpUnavailable("down")
    client.reset_mock()
    await _refresh(hass, entry)

    coordinator = entry.runtime_data
    assert _asked(client) == ["diary", "water_ml"]
    # The update still succeeds on the strength of the goals alone.
    assert coordinator.last_update_success is True
    sources = coordinator.data.sources
    assert sources["goals"].ok is True
    assert (sources["diary"].ok, sources["diary"].stale) == (False, False)
    assert (sources["water"].ok, sources["water"].stale) == (False, False)
    assert _state(hass, "calories").state == "unavailable"
    assert _state(hass, "protein").state == "unavailable"
    assert _state(hass, "diary").state == "unavailable"
    assert _state(hass, "exercise_diary").state == "unavailable"
    assert _state(hass, "exercise_calories").state == "unavailable"
    assert _state(hass, "water").state == "unavailable"
    assert _state(hass, "calories_remaining").state == "unavailable"
    assert float(_state(hass, "calorie_goal").state) == 2000.0

    # The outage wait applies as it does when all three fail.
    client.diary.side_effect = None
    client.water_ml.side_effect = None
    client.reset_mock()
    freezer.tick(OUTAGE_PAUSE - timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == []
    assert coordinator.last_update_success is True
    assert coordinator.data.sources["diary"].error == "waiting"
    assert _state(hass, "calorie_goal").state == "2000.0"
    freezer.tick(timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    assert coordinator.last_update_success is True
    assert _state(hass, "calories").state == "300.0"


async def test_reloading_the_entry_does_not_read_young_goals_again(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(minutes=15))
    client.reset_mock()

    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert _asked(client) == ["diary", "water_ml"]
    assert _state(hass, "calorie_goal").state == "2000.0"
    assert entry.runtime_data.data.sources["goals"].ok is True


async def test_reloading_the_entry_reads_goals_that_are_six_hours_old(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(hours=6) - timedelta(seconds=1))
    client.reset_mock()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _asked(client) == ["diary", "water_ml"]

    client.reset_mock()
    freezer.tick(MIN_REQUEST_GAP)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _asked(client) == ["diary", "goals", "water_ml"]


# At most one ask a minute ---------------------------------------------------------


async def test_an_update_within_a_minute_makes_no_request(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    held = coordinator.data
    client.reset_mock()

    for seconds in (0, 30, 59):
        freezer.move_to(dt_util.parse_datetime(START) + timedelta(seconds=seconds))
        await _refresh(hass, entry, spaced=False)
        assert client.method_calls == []
        assert coordinator.last_update_success is True
        assert coordinator.data is held

    # Updates that made no request did not move the minute on.
    freezer.move_to(dt_util.parse_datetime(START) + MIN_REQUEST_GAP)
    await _refresh(hass, entry, spaced=False)
    assert _asked(client) == ["diary", "water_ml"]


async def test_the_minute_runs_from_a_failed_round_too(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(minutes=15))
    client.diary.side_effect = MfpUnavailable("down")
    await _refresh(hass, entry, spaced=False)
    client.diary.side_effect = None
    client.reset_mock()

    freezer.tick(timedelta(seconds=59))
    await _refresh(hass, entry, spaced=False)
    assert client.method_calls == []


async def test_an_update_within_a_minute_fails_when_nothing_is_held(hass, setup):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    coordinator.data = None
    hass.data[DOMAIN]["memory"][entry.entry_id].pop("data")
    client.reset_mock()

    await _refresh(hass, entry, spaced=False)

    assert client.method_calls == []
    assert coordinator.last_update_success is False


async def test_an_update_within_a_minute_falls_back_on_what_a_reload_kept(
    hass, setup
):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    kept = hass.data[DOMAIN]["memory"][entry.entry_id]["data"]
    assert kept is coordinator.data
    coordinator.data = None
    client.reset_mock()

    await _refresh(hass, entry, spaced=False)

    assert client.method_calls == []
    assert coordinator.last_update_success is True
    assert coordinator.data is kept


async def _fail_everything_for_a_long_time(hass, setup, freezer):
    """Succeed once, then 13 hours of outage and a failed round.

    All within one day, so the day held from before is still today's.
    """
    client = _client()
    entry = await setup(client, start="2026-03-10 00:10:00+00:00")
    freezer.tick(timedelta(hours=13))
    for name in SOURCES:
        getattr(client, name).side_effect = MfpUnavailable("down")
    await _refresh(hass, entry, spaced=False)
    coordinator = entry.runtime_data
    assert coordinator.last_update_success is False
    assert _state(hass, "calories").state == "unavailable"
    assert _state(hass, "calorie_goal").state == "unavailable"
    client.reset_mock()
    return client, entry


async def test_old_data_is_not_current_again_within_the_minute_of_a_failed_round(
    hass, setup, freezer
):
    assert await async_setup_component(hass, "homeassistant", {})
    client, entry = await _fail_everything_for_a_long_time(hass, setup, freezer)
    coordinator = entry.runtime_data
    # The day's data that setup produced is still in memory.
    assert hass.data[DOMAIN]["memory"][entry.entry_id]["data"] is not None
    # What the sensors had is not what the failed round showed.
    for _ in range(2):
        freezer.tick(timedelta(seconds=20))
        await _refresh(hass, entry, spaced=False)
        assert _asked(client) == []
        assert coordinator.last_update_success is False
        assert _state(hass, "calories").state == "unavailable"

    entity_id = _state(hass, "calories").entity_id
    await hass.services.async_call(
        "homeassistant", "update_entity", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert _asked(client) == []
    assert coordinator.last_update_success is False
    assert _state(hass, "calories").state == "unavailable"


async def test_a_reload_within_a_minute_of_a_failed_round_does_not_bring_old_data_back(
    hass, setup, freezer
):
    client, entry = await _fail_everything_for_a_long_time(hass, setup, freezer)
    freezer.tick(timedelta(seconds=30))
    await _reload(hass, entry)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert _asked(client) == []
    assert _state(hass, "calories") is None or (
        _state(hass, "calories").state == "unavailable"
    )


async def test_a_reload_within_a_minute_of_a_good_round_still_brings_the_day_back(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(minutes=15))
    await _refresh(hass, entry, spaced=False)
    client.reset_mock()
    freezer.tick(timedelta(seconds=30))
    await _reload(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert _asked(client) == []
    assert _state(hass, "calories").state == "300.0"


async def test_an_update_within_a_minute_after_a_good_round_returns_what_is_held(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(minutes=15))
    await _refresh(hass, entry, spaced=False)
    held = entry.runtime_data.data
    client.reset_mock()
    freezer.tick(timedelta(seconds=30))
    await _refresh(hass, entry, spaced=False)
    assert _asked(client) == []
    assert entry.runtime_data.data is held
    assert entry.runtime_data.last_update_success is True


async def test_a_clock_set_back_does_not_freeze_updates(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.reset_mock()

    freezer.move_to(dt_util.parse_datetime(START) - timedelta(minutes=10))
    await _refresh(hass, entry, spaced=False)
    assert _asked(client) == ["diary", "water_ml"]

    # The Refresh button's path too.
    freezer.move_to(dt_util.parse_datetime(START) - timedelta(minutes=30))
    client.reset_mock()
    await entry.runtime_data.async_manual_refresh()
    await hass.async_block_till_done()
    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_the_first_update_of_a_new_day_asks_within_the_minute(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client, start="2026-03-10 23:59:40+00:00")
    assert entry.runtime_data.data.date == "2026-03-10"
    client.reset_mock()

    freezer.tick(timedelta(seconds=30))
    await _refresh(hass, entry, spaced=False)

    assert _asked(client) == ["diary", "water_ml"]
    assert client.diary.call_args.args[0].isoformat() == "2026-03-11"
    assert entry.runtime_data.data.date == "2026-03-11"

    # The rest of that day keeps the minute.
    client.reset_mock()
    freezer.tick(timedelta(seconds=30))
    await _refresh(hass, entry, spaced=False)
    assert client.method_calls == []


async def test_update_entity_cannot_beat_the_minute(hass, setup, freezer):
    assert await async_setup_component(hass, "homeassistant", {})
    client = _client()
    entry = await setup(client)
    entity_id = _state(hass, "calories").entity_id
    client.reset_mock()

    for _ in range(3):
        await hass.services.async_call(
            "homeassistant",
            "update_entity",
            {"entity_id": entity_id},
            blocking=True,
        )
        await hass.async_block_till_done()
    assert client.method_calls == []

    freezer.tick(timedelta(seconds=30))
    await hass.services.async_call(
        "homeassistant", "update_entity", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert client.method_calls == []
    assert entry.runtime_data.last_update_success is True


async def test_update_entity_asks_once_after_the_minute(hass, setup, freezer):
    assert await async_setup_component(hass, "homeassistant", {})
    client = _client()
    await setup(client)
    entity_id = _state(hass, "calories").entity_id
    freezer.tick(timedelta(minutes=2))
    client.reset_mock()

    for _ in range(3):
        await hass.services.async_call(
            "homeassistant",
            "update_entity",
            {"entity_id": entity_id},
            blocking=True,
        )
        await hass.async_block_till_done()

    assert client.diary.call_count == 1
    assert client.water_ml.call_count == 1


# One update at a time ------------------------------------------------------------


async def test_updates_started_together_make_one_round_of_requests(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    freezer.tick(timedelta(minutes=15))
    client.reset_mock()

    def slow_diary(day):
        time.sleep(0.2)
        return _client().diary.return_value

    client.diary.side_effect = slow_diary
    await asyncio.gather(coordinator.async_refresh(), coordinator.async_refresh())
    await hass.async_block_till_done()

    assert client.diary.call_count == 1
    assert client.water_ml.call_count == 1
    assert coordinator.last_update_success is True


# After a refusal -----------------------------------------------------------------


async def _reject(hass, setup, freezer, failing):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(minutes=1))
    getattr(client, failing).side_effect = MfpRejected("refused")
    _want_goals(entry)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert _reauth_sources(hass) == [SOURCE_REAUTH]
    assert entry.runtime_data.last_update_success is False
    client.reset_mock()
    return client, entry


async def test_nothing_is_asked_after_a_refusal_whatever_updates(
    hass, setup, freezer
):
    client, entry = await _reject(hass, setup, freezer, "diary")
    coordinator = entry.runtime_data
    client.diary.side_effect = None

    for minutes in (1, 15, 120):
        freezer.tick(timedelta(minutes=minutes))
        await _refresh(hass, entry)
        assert client.method_calls == []
        assert coordinator.last_update_success is False
        with pytest.raises(ConfigEntryAuthFailed):
            await coordinator._async_update_data()
        assert client.method_calls == []

    # The Refresh button's path.
    freezer.tick(timedelta(minutes=1))
    await coordinator.async_manual_refresh()
    await hass.async_block_till_done()
    assert client.method_calls == []
    assert coordinator.last_update_success is False


async def test_asking_resumes_when_the_stored_token_changes(hass, setup, freezer):
    client, entry = await _reject(hass, setup, freezer, "diary")
    client.diary.side_effect = None

    freezer.tick(timedelta(minutes=5))
    await _refresh(hass, entry)
    assert client.method_calls == []

    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_REFRESH_TOKEN: "example-new-token"}
    )
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=1))
    await _refresh(hass, entry)

    # The goals were wanted in the refused update and never asked there, so
    # they are still wanted.
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert entry.runtime_data.last_update_success is True


async def test_a_refusal_again_after_a_new_token_waits_for_the_next_one(
    hass, setup, freezer
):
    client, entry = await _reject(hass, setup, freezer, "diary")

    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_REFRESH_TOKEN: "example-new-token"}
    )
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=1))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary"]

    client.reset_mock()
    freezer.tick(timedelta(minutes=1))
    await _refresh(hass, entry)
    assert client.method_calls == []


# A failed goals read: once an hour --------------------------------------------------


@pytest.mark.parametrize("error", [MfpUnavailable("down"), MfpBadReply("odd")])
async def test_goals_failing_since_setup_are_asked_once_an_hour(
    hass, setup, freezer, error
):
    client = _client()
    client.goals.side_effect = error
    entry = await setup(client)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    start = dt_util.parse_datetime(START)

    for minutes in (1, 20, 40, 59):
        freezer.move_to(start + timedelta(minutes=minutes))
        client.reset_mock()
        await _refresh(hass, entry)
        assert _asked(client) == ["diary", "water_ml"]

    freezer.move_to(start + GOALS_RETRY)
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]

    # The hour starts again from that failure.
    freezer.tick(timedelta(minutes=59))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    freezer.tick(timedelta(minutes=1))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert entry.runtime_data.last_update_success is True


@pytest.mark.parametrize("goals_ok", [False, True])
async def test_a_goals_request_forces_one_attempt_and_is_then_cleared(
    hass, setup, freezer, goals_ok
):
    client = _client()
    entry = await setup(client)
    client.goals.side_effect = MfpUnavailable("down")
    freezer.tick(timedelta(hours=6))
    await _refresh(hass, entry)

    # Ten minutes into the wait the button forces an attempt.
    freezer.tick(timedelta(minutes=10))
    client.reset_mock()
    if goals_ok:
        client.goals.side_effect = None
        client.goals.return_value = {"default_goal": {"energy": 1700}}
    _want_goals(entry)
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]

    # The request is gone, whether or not the attempt worked.
    freezer.tick(timedelta(minutes=10))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    if goals_ok:
        assert _state(hass, "calories").attributes["goal"] == 1700.0


async def test_a_goals_request_is_cleared_by_a_failed_attempt_from_a_press(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    client.goals.side_effect = MfpUnavailable("down")
    freezer.tick(timedelta(minutes=2))
    await entry.runtime_data.async_manual_refresh()
    await hass.async_block_till_done()
    assert client.goals.call_count == 2

    freezer.tick(timedelta(minutes=2))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]


# A goals reply that cannot be parsed ---------------------------------------------


async def test_an_unreadable_goals_reply_is_not_stored(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data

    freezer.tick(timedelta(hours=7))
    client.goals.return_value = ["not", "a", "record"]
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    status = coordinator.data.sources["goals"]
    assert (status.ok, status.stale, status.error) == (False, True, "bad_reply")
    assert status.updated.isoformat().startswith("2026-03-10T12:00:00")
    assert coordinator.last_update_success is True
    assert _state(hass, "calories").attributes["goal"] == 2000.0

    # It counts as a failed read: not asked again within the hour.
    freezer.tick(timedelta(minutes=30))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]

    # Nor did it renew the record: twelve hours after the good read it is gone.
    freezer.tick(timedelta(hours=5))
    await _refresh(hass, entry)
    assert coordinator.data.goal_source == "unavailable"
    assert "goal" not in _state(hass, "calories").attributes


async def test_a_good_goals_reply_after_an_unreadable_one_is_used(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(hours=7))
    client.goals.return_value = "text"
    await _refresh(hass, entry)

    client.goals.return_value = {"default_goal": {"energy": 1500}}
    freezer.tick(GOALS_RETRY)
    await _refresh(hass, entry)

    status = entry.runtime_data.data.sources["goals"]
    assert (status.ok, status.stale, status.error) == (True, False, None)
    assert _state(hass, "calories").attributes["goal"] == 1500.0


# Water: an hour after a refusal or an unusable reply ------------------------------


@pytest.mark.parametrize(
    ("error", "kind"),
    [(MfpRejected("refused"), "rejected"), (MfpBadReply("odd"), "bad_reply")],
)
async def test_water_is_not_asked_for_an_hour_after_a_refusal_or_bad_reply(
    hass, setup, freezer, error, kind
):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    start = dt_util.parse_datetime(START)
    client.water_ml.side_effect = error

    freezer.move_to(start + timedelta(minutes=1))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    assert coordinator.data.sources["water"].error == kind
    assert _reauth_sources(hass) == []
    failed_at = dt_util.utcnow()

    client.water_ml.side_effect = None
    for minutes in (10, 30, 59):
        freezer.move_to(failed_at + timedelta(minutes=minutes) - timedelta(minutes=1))
        _want_goals(entry)
        client.reset_mock()
        await _refresh(hass, entry)
        # Diary and goals go on as usual.
        assert _asked(client) == ["diary", "goals"]
        assert coordinator.last_update_success is True
        assert coordinator.data.sources["water"].error == kind
        assert coordinator.data.sources["diary"].ok is True
        assert coordinator.data.sources["goals"].ok is True

    freezer.move_to(failed_at + WATER_RETRY)
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    assert coordinator.data.sources["water"].ok is True
    assert coordinator.data.sources["water"].error is None
    assert _state(hass, "water").state == "500.0"


async def test_water_is_asked_again_next_update_after_an_outage(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.water_ml.side_effect = MfpUnavailable("down")
    freezer.tick(timedelta(minutes=1))
    await _refresh(hass, entry)
    assert entry.runtime_data.data.sources["water"].error == "unavailable"

    client.water_ml.side_effect = None
    freezer.tick(timedelta(minutes=1))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    assert entry.runtime_data.data.sources["water"].ok is True


async def test_a_water_throttle_still_waits_as_it_did(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.water_ml.side_effect = MfpThrottled("slow down", 7200)
    freezer.tick(timedelta(minutes=1))
    await _refresh(hass, entry)
    assert entry.runtime_data.data.sources["water"].error == "throttled"
    client.water_ml.side_effect = None

    freezer.tick(timedelta(minutes=90))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary"]
    assert entry.runtime_data.data.sources["water"].error == "throttled"

    freezer.tick(timedelta(minutes=31))
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]


# Kept values while nothing answers or a wait is on ---------------------------------


async def test_a_wait_keeps_what_is_held_and_says_waiting(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    client.diary.side_effect = MfpThrottled("slow down", 10**9)
    freezer.tick(timedelta(minutes=1))
    await _refresh(hass, entry)
    assert coordinator.data.sources["diary"].error == "throttled"
    client.diary.side_effect = None
    client.reset_mock()

    freezer.tick(timedelta(minutes=30))
    await _refresh(hass, entry)
    assert client.method_calls == []
    assert coordinator.last_update_success is True
    sources = coordinator.data.sources
    for name in ("diary", "water"):
        assert (sources[name].ok, sources[name].stale) == (False, True)
        assert sources[name].error == "waiting"
    assert _state(hass, "calories").state == "300.0"
    assert _state(hass, "water").state == "500.0"

    # Past the hour the diary and water go, and the goals due during the wait
    # are shown from the record on hand.
    freezer.tick(timedelta(hours=6))
    await _refresh(hass, entry)
    assert client.method_calls == []
    assert coordinator.last_update_success is True
    goals = coordinator.data.sources["goals"]
    assert (goals.ok, goals.stale, goals.error) == (False, True, "waiting")
    assert _state(hass, "calories").state == "unavailable"
    assert _state(hass, "water").state == "unavailable"
    assert float(_state(hass, "calorie_goal").state) == 2000.0

    # Once the goals are too old as well, nothing is left and it fails.
    freezer.tick(timedelta(hours=6))
    await _refresh(hass, entry)
    assert coordinator.last_update_success is False
    assert _state(hass, "calorie_goal").state == "unavailable"


async def test_a_total_failure_at_setup_still_retries_setup(hass, setup):
    client = _client()
    for name in SOURCES:
        getattr(client, name).side_effect = MfpUnavailable("down")
    entry = await setup(client)

    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_a_long_outage_keeps_goal_sensors_only(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    for name in ("diary", "water_ml"):
        getattr(client, name).side_effect = MfpUnavailable("down")

    # The outage starts, then lasts past the hour.
    freezer.tick(timedelta(minutes=1))
    await _refresh(hass, entry)
    assert _state(hass, "calories").state == "300.0"
    for _ in range(5):
        freezer.tick(timedelta(minutes=15))
        await _refresh(hass, entry)
    assert entry.runtime_data.last_update_success is True
    assert _state(hass, "calories").state == "unavailable"
    assert _state(hass, "water").state == "unavailable"
    assert float(_state(hass, "calorie_goal").state) == 2000.0


async def test_goals_stay_marked_failed_until_the_retry(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.goals.side_effect = MfpUnavailable("down")
    freezer.tick(timedelta(hours=6))
    await _refresh(hass, entry)
    assert "goals" in _asked(client)
    client.reset_mock()

    freezer.tick(timedelta(minutes=15))
    await _refresh(hass, entry)
    assert "goals" not in _asked(client)
    status = entry.runtime_data.data.sources["goals"]
    assert (status.ok, status.stale, status.error) == (False, True, "unavailable")
    assert _state(hass, "calories").attributes["goal"] == 2000.0


# A reload does not forget what limits requests ----------------------------------


async def _reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


async def test_the_first_setup_has_no_memory_and_asks_everything(hass, setup):
    client = _client()
    assert DOMAIN not in hass.data or not hass.data[DOMAIN].get("memory")
    entry = await setup(client)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    kept = hass.data[DOMAIN]["memory"][entry.entry_id]
    assert kept["data"] is entry.runtime_data.data
    assert kept["_last_asked"] == dt_util.utcnow()
    assert kept["_goals_record"] is not None


async def test_reloading_within_a_minute_makes_no_request(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    held = entry.runtime_data.data
    client.reset_mock()

    freezer.tick(timedelta(seconds=30))
    await _reload(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert _asked(client) == []
    assert entry.runtime_data.last_update_success is True
    assert entry.runtime_data.data is held
    assert _state(hass, "calories").state == "300.0"
    assert _state(hass, "calorie_goal").state == "2000.0"
    assert _state(hass, "water").state == "500.0"


async def test_several_reloads_in_a_row_within_a_minute_make_no_request(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    client.reset_mock()

    for _ in range(4):
        freezer.tick(timedelta(seconds=10))
        await _reload(hass, entry)
        assert entry.state is ConfigEntryState.LOADED
    assert _asked(client) == []
    assert _state(hass, "calories").state == "300.0"

    # The minute still counts from the last request, not from the reloads.
    freezer.tick(timedelta(seconds=20))
    await _reload(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]


async def test_a_reload_after_a_minute_reads_diary_and_water_only(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    client.reset_mock()
    client.water_ml.return_value = 650.0

    freezer.tick(MIN_REQUEST_GAP)
    await _reload(hass, entry)

    assert _asked(client) == ["diary", "water_ml"]
    assert _state(hass, "water").state == "650.0"
    assert _state(hass, "calorie_goal").state == "2000.0"


async def test_a_reload_after_a_refusal_with_the_same_token_asks_nothing(
    hass, setup, freezer
):
    client, entry = await _reject(hass, setup, freezer, "diary")
    client.diary.side_effect = None

    await _reload(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert _reauth_sources(hass) == [SOURCE_REAUTH]
    assert _asked(client) == []

    # Neither does a reload long after.
    freezer.tick(timedelta(hours=2))
    await _reload(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert _reauth_sources(hass) == [SOURCE_REAUTH]
    assert _asked(client) == []


async def test_a_reload_after_a_refusal_with_a_new_token_asks(hass, setup, freezer):
    client, entry = await _reject(hass, setup, freezer, "diary")
    client.diary.side_effect = None

    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_REFRESH_TOKEN: "example-new-token"}
    )
    await hass.async_block_till_done()
    freezer.tick(MIN_REQUEST_GAP)
    await _reload(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert _asked(client) == ["diary", "water_ml"]


async def test_a_reload_during_the_goals_retry_wait_does_not_ask_goals(
    hass, setup, freezer
):
    client = _client()
    client.goals.side_effect = MfpUnavailable("down")
    entry = await setup(client)
    assert _asked(client) == ["diary", "goals", "water_ml"]

    for minutes in (2, 20, 30):
        client.reset_mock()
        freezer.tick(timedelta(minutes=minutes))
        await _reload(hass, entry)
        assert entry.state is ConfigEntryState.LOADED
        assert _asked(client) == ["diary", "water_ml"]
        assert entry.runtime_data.data.sources["goals"].error == "unavailable"

    # Past the hour it is tried again.
    client.reset_mock()
    freezer.tick(timedelta(minutes=10))
    await _reload(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]


async def test_a_reload_on_a_new_day_asks_even_within_the_minute(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client, start="2026-03-10 23:59:40+00:00")
    client.reset_mock()

    freezer.tick(timedelta(seconds=30))
    await _reload(hass, entry)

    assert _asked(client) == ["diary", "water_ml"]
    assert client.diary.call_args.args[0].isoformat() == "2026-03-11"
    assert entry.runtime_data.data.date == "2026-03-11"


async def test_a_reload_remembers_a_water_wait_and_its_kind(hass, setup, freezer):
    client = _client()
    client.water_ml.side_effect = MfpBadReply("odd")
    entry = await setup(client)
    assert entry.runtime_data.data.sources["water"].error == "bad_reply"
    client.reset_mock()

    freezer.tick(MIN_REQUEST_GAP)
    await _reload(hass, entry)
    assert _asked(client) == ["diary"]
    assert entry.runtime_data.data.sources["water"].error == "bad_reply"


async def test_a_reload_keeps_the_good_values_for_their_hour(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.diary.side_effect = MfpUnavailable("down")

    freezer.tick(timedelta(minutes=30))
    await _reload(hass, entry)

    sources = entry.runtime_data.data.sources
    assert (sources["diary"].error, sources["diary"].stale) == ("unavailable", True)
    assert _state(hass, "calories").state == "300.0"


async def test_a_reload_just_as_an_update_falls_due_asks_once(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    client.reset_mock()

    # The scheduled update is due at this very moment. Unloading stops it
    # from starting, so only the new setup asks.
    freezer.tick(timedelta(minutes=30))
    await _reload(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert _asked(client) == ["diary", "water_ml"]
    assert entry.runtime_data.last_update_success is True


async def test_removing_the_entry_deletes_what_was_kept_and_adding_it_asks(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    entry_id = entry.entry_id
    hass.data[DOMAIN]["feed_subscribers"] = {entry_id: {lambda message: None}}
    pauses = hass.data[DOMAIN].setdefault("paused_until", {})
    later = dt_util.utcnow() + timedelta(hours=3)
    pauses.update({entry_id: later, f"{entry_id}:water": later})
    pauses.update({"*": later, "*:water": later, "other": later})

    await hass.config_entries.async_remove(entry_id)
    await hass.async_block_till_done()

    assert entry_id not in hass.data[DOMAIN]["memory"]
    assert entry_id not in hass.data[DOMAIN]["feed_subscribers"]
    assert set(pauses) == {"*", "*:water", "other"}

    # The same account again starts fresh: it asks everything at once.
    pauses.clear()
    client.reset_mock()
    again = MockConfigEntry(
        domain=DOMAIN,
        title="example@example.invalid",
        data={
            "username": "example@example.invalid",
            CONF_DOMAIN_USER_ID: USER,
            CONF_REFRESH_TOKEN: OLD_TOKEN,
        },
    )
    again.add_to_hass(hass)
    freezer.tick(timedelta(seconds=5))
    await hass.config_entries.async_setup(again.entry_id)
    await hass.async_block_till_done()
    assert again.state is ConfigEntryState.LOADED
    assert _asked(client) == ["diary", "goals", "water_ml"]


# A huge Retry-After ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("retry_after", "seconds"),
    [
        (1e20, 86400),
        (10**30, 86400),
        (float("inf"), 86400),
        (86401, 86400),
        (3 * 3600, 3 * 3600),
        (7200.5, 7200.5),
        (0, 3600),
        (None, 3600),
        (-5, 3600),
        (1, 3600),
    ],
)
async def test_a_retry_after_is_bounded_by_the_shared_wait(
    hass, setup, freezer, retry_after, seconds
):
    client = _client()
    entry = await setup(client)
    freezer.tick(MIN_REQUEST_GAP)
    client.diary.side_effect = MfpThrottled("slow down", retry_after=retry_after)
    client.reset_mock()

    await _refresh(hass, entry)

    assert _asked(client) == ["diary"]
    until = hass.data[DOMAIN]["paused_until"][SHARED_WAIT]
    assert until == dt_util.utcnow() + timedelta(seconds=seconds)
    # It behaves like any throttle: held values stay, nothing more is asked.
    assert entry.runtime_data.data.sources["diary"].stale is True
    client.reset_mock()
    freezer.tick(timedelta(minutes=30))
    await _refresh(hass, entry)
    assert _asked(client) == []


# Goals that were due but never asked ---------------------------------------------


def _sign_in_failure():
    err = MfpUnavailable("sign-in failed")
    err.sign_in = True
    return err


def _stop_the_reads(client, kind):
    """Make the diary read fail in a way that ends the update's reads."""
    if kind == "sign_in":
        client.diary.side_effect = _sign_in_failure()
    elif kind == "not_signed_in":
        client.signed_in = False
        client.diary.side_effect = MfpUnavailable("down")
    else:
        client.diary.side_effect = MfpThrottled("slow down", None)


def _let_the_reads_through(client):
    client.signed_in = True
    client.diary.side_effect = None


STOPPERS = ["sign_in", "not_signed_in", "throttled"]


@pytest.mark.parametrize("kind", STOPPERS)
async def test_goals_never_asked_in_the_first_update_are_asked_in_the_next(
    hass, setup, freezer, kind
):
    client = _client()
    _stop_the_reads(client, kind)
    entry = await setup(client)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert _asked(client) == ["diary"]
    memory = hass.data[DOMAIN]["memory"][entry.entry_id]
    assert memory["_goals_failed_at"] is None

    _let_the_reads_through(client)
    client.reset_mock()
    freezer.tick(timedelta(minutes=30) if kind != "throttled" else timedelta(hours=2))
    await _reload(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert entry.runtime_data.data.sources["goals"].ok is True


@pytest.mark.parametrize("kind", STOPPERS)
async def test_goals_that_fell_due_but_were_not_asked_stay_due(
    hass, setup, freezer, kind
):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    freezer.tick(timedelta(hours=5, minutes=30))
    await _refresh(hass, entry, spaced=False)

    # The goals are six hours old now, and the diary ends the update.
    freezer.tick(timedelta(minutes=30))
    _stop_the_reads(client, kind)
    client.reset_mock()
    await _refresh(hass, entry)

    assert _asked(client) == ["diary"]
    assert coordinator._goals_failed_at is None
    assert coordinator.data.sources["goals"].error == "skipped"

    # No hour's wait: the next update that asks, asks the goals.
    _let_the_reads_through(client)
    client.reset_mock()
    freezer.tick(timedelta(hours=2) if kind == "throttled" else OUTAGE_PAUSE)
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]
    assert coordinator.data.sources["goals"].ok is True


@pytest.mark.parametrize("kind", STOPPERS)
async def test_a_goals_request_that_was_skipped_is_kept_for_the_next_update(
    hass, setup, freezer, kind
):
    client = _client()
    entry = await setup(client)
    freezer.tick(timedelta(minutes=2))
    _stop_the_reads(client, kind)
    client.reset_mock()
    _want_goals(entry)
    await _refresh(hass, entry)
    assert _asked(client) == ["diary"]

    _let_the_reads_through(client)
    client.reset_mock()
    freezer.tick(timedelta(hours=2) if kind == "throttled" else OUTAGE_PAUSE)
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "goals", "water_ml"]

    # Honoured once: the request is gone now.
    client.reset_mock()
    freezer.tick(timedelta(minutes=2))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]


# An unload that does not go through ---------------------------------------------


async def test_a_failed_platform_unload_leaves_the_integration_working(
    hass, setup, freezer
):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data

    with patch.object(
        hass.config_entries,
        "async_unload_platforms",
        return_value=False,
    ):
        assert await hass.config_entries.async_unload(entry.entry_id) is False
    await hass.async_block_till_done()
    client.close.assert_not_called()

    client.reset_mock()
    freezer.tick(timedelta(minutes=1))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _asked(client) == ["diary", "water_ml"]
    assert coordinator.last_update_success is True
    client.close.assert_not_called()

    # Leave no timer running behind the test.
    await coordinator.async_shutdown()


async def test_nothing_is_asked_while_an_unload_is_under_way(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data
    memory = hass.data[DOMAIN]["memory"][entry.entry_id]
    asked_at = coordinator._last_asked
    snapshot = dict(memory)

    await coordinator.async_wait_idle()
    assert coordinator._closing is True
    client.reset_mock()
    freezer.tick(timedelta(minutes=1))
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # Nothing is asked, and what is shown stays exactly as it was.
    held = coordinator.data
    assert client.method_calls == []
    assert coordinator.last_update_success is True
    assert coordinator.data is held
    assert coordinator._last_asked == asked_at
    assert dict(memory) == snapshot

    coordinator.resume()
    freezer.tick(timedelta(minutes=1))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _asked(client) == ["diary", "water_ml"]
    assert coordinator.last_update_success is True


async def test_a_failed_update_stays_failed_while_an_unload_is_under_way(
    hass, setup, freezer
):
    client, entry = await _fail_everything_for_a_long_time(hass, setup, freezer)
    coordinator = entry.runtime_data
    assert coordinator.data is not None

    await coordinator.async_wait_idle()
    client.reset_mock()
    freezer.tick(timedelta(minutes=1))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert client.method_calls == []
    assert coordinator.last_update_success is False


async def test_an_unload_that_raises_leaves_updates_running(hass, setup, freezer):
    client = _client()
    entry = await setup(client)
    coordinator = entry.runtime_data

    with (
        patch.object(
            hass.config_entries,
            "async_unload_platforms",
            side_effect=RuntimeError("boom"),
        ),
        pytest.raises(RuntimeError),
    ):
        await async_unload_entry(hass, entry)

    assert coordinator._closing is False
    client.reset_mock()
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]
    client.close.assert_not_called()


async def test_a_client_that_cannot_be_rebuilt_is_tried_again(hass, setup, freezer):
    old, new = _client(), _client()
    factory = MagicMock(side_effect=[old, MfpUnavailable("no client"), new])
    entry = await setup(old, factory=factory)
    coordinator = entry.runtime_data
    _sign_in_again(hass, entry)

    await _refresh(hass, entry)
    assert coordinator.last_update_success is False

    await _refresh(hass, entry)
    assert coordinator.last_update_success is True
    assert _asked(new) == ["diary", "water_ml"]
    assert factory.call_count == 3


# A newer sign-in is not replaced or blamed by an old client -------------------------

NEW_TOKEN = "example-new-token"


def _sign_in_again(hass, entry):
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_REFRESH_TOKEN: NEW_TOKEN}
    )


async def test_an_old_client_gives_way_to_a_newer_sign_in(hass, setup, freezer):
    old, new = _client(), _client()
    new.refresh_token = NEW_TOKEN
    factory = MagicMock(side_effect=[old, new])
    entry = await setup(old, factory=factory)
    old.refresh_token = "example-rotated-by-the-old-client"
    old.reset_mock()
    new.reset_mock()

    _sign_in_again(hass, entry)
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=1))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert factory.call_count == 2
    assert factory.call_args_list[1].args == (NEW_TOKEN, USER)
    old.close.assert_called_once_with()
    assert _asked(old) == []
    assert _asked(new) == ["diary", "water_ml"]
    assert entry.data[CONF_REFRESH_TOKEN] == NEW_TOKEN


async def test_a_token_renewed_by_an_update_does_not_replace_a_newer_sign_in(
    hass, setup, freezer
):
    entry, client, release, update = await _start_a_blocked_update(
        hass, setup, freezer
    )
    _sign_in_again(hass, entry)
    release.set()
    await update
    await hass.async_block_till_done()

    assert client.refresh_token == "renewed-refresh-token"
    assert entry.data[CONF_REFRESH_TOKEN] == NEW_TOKEN


async def test_a_refusal_of_a_replaced_sign_in_is_not_held_against_the_new_one(
    hass, setup, freezer
):
    old, new = _client(), _client()
    new.refresh_token = NEW_TOKEN
    factory = MagicMock(side_effect=[old, new])
    entry = await setup(old, factory=factory)
    coordinator = entry.runtime_data
    entered, release = threading.Event(), threading.Event()

    def refused_late(_day):
        entered.set()
        assert release.wait(10)
        raise MfpRejected("refused")

    old.diary.side_effect = refused_late
    freezer.tick(timedelta(minutes=15))
    update = hass.async_create_task(coordinator.async_refresh())
    assert await hass.async_add_executor_job(entered.wait, 10)
    _sign_in_again(hass, entry)
    release.set()
    await update
    await hass.async_block_till_done()

    # The refused sign-in had already been replaced: nothing is held against
    # the new one, and nobody is asked to sign in a second time.
    assert coordinator.last_update_success is False
    assert coordinator._rejected_token is None
    assert entry.data[CONF_REFRESH_TOKEN] == NEW_TOKEN
    assert _reauth_sources(hass) == []

    # The new sign-in is asked with.
    new.reset_mock()
    await _refresh(hass, entry)
    assert _asked(new) == ["diary", "water_ml"]
    assert coordinator.last_update_success is True


# A refused sign-in is a failed round --------------------------------------------


async def test_a_reload_within_a_minute_of_a_refused_sign_in_brings_no_old_day_back(
    hass, setup, freezer
):
    client, entry = await _reject(hass, setup, freezer, "diary")
    client.diary.side_effect = None
    assert hass.data[DOMAIN]["memory"][entry.entry_id]["_last_round_ok"] is False

    freezer.tick(timedelta(seconds=20))
    await _reload(hass, entry)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert _asked(client) == []
    state = _state(hass, "calories")
    assert state is None or state.state == "unavailable"
