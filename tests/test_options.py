"""Options, the update interval and the midnight refresh. Invented data only."""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.util import dt as dt_util

from custom_components.myfitnesspal.client import (
    MfpRejected,
    MfpThrottled,
    MfpUnavailable,
)
from custom_components.myfitnesspal.const import (
    CONF_SLOWER_OVERNIGHT,
    CONF_UPDATE_INTERVAL,
)
from custom_components.myfitnesspal.coordinator import (
    OUTAGE_PAUSE,
    MyFitnessPalCoordinator,
    read_options,
)
from tests.test_coordinator import _asked, _client, _refresh, setup  # noqa: F401

STOCKHOLM = "Europe/Stockholm"  # UTC+1 on the dates below
# 23:58 in Stockholm, two and a half minutes before the midnight refresh.
BEFORE_MIDNIGHT = "2026-03-10 22:58:00+00:00"


def _minutes(td):
    return td.total_seconds() / 60


# Reading the stored options ------------------------------------------------------


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        ({}, (15, True)),
        ({CONF_UPDATE_INTERVAL: 15}, (15, True)),
        ({CONF_UPDATE_INTERVAL: 30, CONF_SLOWER_OVERNIGHT: False}, (30, False)),
        ({CONF_UPDATE_INTERVAL: 60, CONF_SLOWER_OVERNIGHT: True}, (60, True)),
        # Anything that isn't 15, 30 or 60 falls back; nothing faster than 15.
        ({CONF_UPDATE_INTERVAL: 1}, (15, True)),
        ({CONF_UPDATE_INTERVAL: 0}, (15, True)),
        ({CONF_UPDATE_INTERVAL: -30}, (15, True)),
        ({CONF_UPDATE_INTERVAL: 14}, (15, True)),
        ({CONF_UPDATE_INTERVAL: 45}, (15, True)),
        ({CONF_UPDATE_INTERVAL: 30.0}, (15, True)),
        ({CONF_UPDATE_INTERVAL: "30"}, (15, True)),
        ({CONF_UPDATE_INTERVAL: True}, (15, True)),
        ({CONF_UPDATE_INTERVAL: None}, (15, True)),
        ({CONF_SLOWER_OVERNIGHT: "no"}, (15, True)),
        ({CONF_SLOWER_OVERNIGHT: 0}, (15, True)),
        ({CONF_SLOWER_OVERNIGHT: None}, (15, True)),
    ],
)
def test_stored_options_fall_back_to_the_defaults(stored, expected):
    assert read_options(stored) == expected


@pytest.mark.parametrize("bad", [5, 0, -15, "15", True, 14, None, 90])
async def test_a_hand_edited_interval_is_never_used(hass, setup, bad):  # noqa: F811
    entry = await setup(options={CONF_UPDATE_INTERVAL: bad})

    assert entry.runtime_data.update_interval == timedelta(minutes=15)


# The interval at different local times ---------------------------------------------

# (start, options, seconds until the next update). Starts are UTC; Stockholm is
# an hour ahead, so 22:50 UTC is 23:50 there.
INTERVAL_CASES = [
    pytest.param("2026-03-10 22:50:00+00:00", {}, 900, id="2350-on"),
    pytest.param(
        "2026-03-10 22:50:00+00:00",
        {CONF_SLOWER_OVERNIGHT: False},
        900,
        id="2350-off",
    ),
    pytest.param("2026-03-10 23:10:00+00:00", {}, 3600, id="0010-on"),
    pytest.param(
        "2026-03-10 23:10:00+00:00",
        {CONF_SLOWER_OVERNIGHT: False},
        900,
        id="0010-off",
    ),
    # Half an hour to 06:00: wait until then (plus a second's allowance),
    # not an hour.
    pytest.param("2026-03-11 04:30:00+00:00", {}, 1801, id="0530-on"),
    pytest.param(
        "2026-03-11 04:30:00+00:00",
        {CONF_SLOWER_OVERNIGHT: False},
        900,
        id="0530-off",
    ),
    pytest.param("2026-03-11 04:59:59+00:00", {}, 900, id="055959-on"),
    pytest.param("2026-03-11 04:50:00+00:00", {}, 900, id="0550-on"),
    pytest.param("2026-03-11 05:00:00+00:00", {}, 900, id="0600-on"),
    pytest.param("2026-03-11 11:00:00+00:00", {}, 900, id="noon-on"),
    pytest.param(
        "2026-03-11 11:00:00+00:00",
        {CONF_SLOWER_OVERNIGHT: False},
        900,
        id="noon-off",
    ),
    pytest.param(
        "2026-03-10 23:10:00+00:00",
        {CONF_UPDATE_INTERVAL: 30},
        3600,
        id="0010-on-30",
    ),
    pytest.param(
        "2026-03-11 04:50:00+00:00",
        {CONF_UPDATE_INTERVAL: 30},
        1800,
        id="0550-on-30",
    ),
    pytest.param(
        "2026-03-11 11:00:00+00:00",
        {CONF_UPDATE_INTERVAL: 30},
        1800,
        id="noon-on-30",
    ),
    # An hourly daytime interval is already as slow as the night one.
    pytest.param(
        "2026-03-11 04:30:00+00:00",
        {CONF_UPDATE_INTERVAL: 60},
        3600,
        id="0530-on-60",
    ),
    pytest.param(
        "2026-03-10 23:10:00+00:00",
        {CONF_UPDATE_INTERVAL: 60},
        3600,
        id="0010-on-60",
    ),
]


@pytest.mark.parametrize(("start", "options", "seconds"), INTERVAL_CASES)
async def test_interval_by_local_time(hass, setup, start, options, seconds):  # noqa: F811
    entry = await setup(start=start, tz=STOCKHOLM, options=options)

    assert entry.runtime_data.update_interval == timedelta(seconds=seconds)


async def test_interval_by_local_time_in_utc(hass, setup):  # noqa: F811
    entry = await setup(start="2026-03-10 05:30:00+00:00")

    assert entry.runtime_data.update_interval == timedelta(seconds=1801)


async def test_the_night_wait_ends_after_six_local_not_utc(hass, setup):  # noqa: F811
    """Behind UTC, 05:30 local is not 05:30 UTC."""
    entry = await setup(start="2026-03-10 10:30:00+00:00", tz="America/New_York")
    # 06:30 in New York (UTC-4 after the clocks change on 8 March): daytime.
    assert entry.runtime_data.update_interval == timedelta(minutes=15)

    now = dt_util.now()
    assert now.utcoffset() == timedelta(hours=-4)
    coordinator = entry.runtime_data
    assert coordinator.interval_at(now.replace(hour=5, minute=30)) == timedelta(
        seconds=1801
    )
    assert coordinator.interval_at(now.replace(hour=0, minute=10)) == timedelta(
        minutes=60
    )


async def test_the_update_listener_sets_the_interval_without_a_request(
    hass,
    setup,  # noqa: F811
):
    client = _client()
    entry = await setup(client, start="2026-03-10 12:00:00+00:00")
    client.reset_mock()

    hass.config_entries.async_update_entry(
        entry, options={CONF_UPDATE_INTERVAL: 30, CONF_SLOWER_OVERNIGHT: False}
    )
    await hass.async_block_till_done()

    assert entry.runtime_data.update_interval == timedelta(minutes=30)
    assert client.method_calls == []
    assert setup.factory.call_count == 1
    assert entry.state is ConfigEntryState.LOADED


async def test_the_outage_wait_stays_fourteen_minutes(hass, setup, freezer):  # noqa: F811
    assert OUTAGE_PAUSE == timedelta(minutes=14)
    client = _client()
    entry = await setup(client, options={CONF_UPDATE_INTERVAL: 60})
    client.diary.side_effect = MfpUnavailable("down")
    client.water_ml.side_effect = MfpUnavailable("down")
    await _refresh(hass, entry)
    assert entry.runtime_data.data.sources["diary"].error == "unavailable"
    client.reset_mock()

    freezer.tick(timedelta(minutes=13, seconds=59))
    await _refresh(hass, entry)
    assert _asked(client) == []

    freezer.tick(timedelta(seconds=1))
    await _refresh(hass, entry)
    assert _asked(client) == ["diary", "water_ml"]


# The options flow ----------------------------------------------------------------


def _defaults(result):
    return {key.schema: key.default() for key in result["data_schema"].schema}


async def test_the_form_shows_the_defaults(hass, setup):  # noqa: F811
    entry = await setup()

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    assert _defaults(result) == {CONF_UPDATE_INTERVAL: "15", CONF_SLOWER_OVERNIGHT: True}


async def test_the_form_shows_the_current_values(hass, setup):  # noqa: F811
    entry = await setup(
        options={CONF_UPDATE_INTERVAL: 30, CONF_SLOWER_OVERNIGHT: False}
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert _defaults(result) == {
        CONF_UPDATE_INTERVAL: "30",
        CONF_SLOWER_OVERNIGHT: False,
    }


async def test_the_form_shows_defaults_for_invalid_stored_values(hass, setup):  # noqa: F811
    entry = await setup(options={CONF_UPDATE_INTERVAL: 3, CONF_SLOWER_OVERNIGHT: "x"})

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert _defaults(result) == {CONF_UPDATE_INTERVAL: "15", CONF_SLOWER_OVERNIGHT: True}


async def test_saving_changes_the_interval_without_a_reload_or_request(hass, setup):  # noqa: F811
    client = _client()
    entry = await setup(client)
    client.reset_mock()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_UPDATE_INTERVAL: "60", CONF_SLOWER_OVERNIGHT: False},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_UPDATE_INTERVAL: 60, CONF_SLOWER_OVERNIGHT: False}
    assert entry.state is ConfigEntryState.LOADED
    assert setup.factory.call_count == 1
    assert client.method_calls == []
    assert entry.runtime_data.update_interval == timedelta(minutes=60)


async def test_a_value_that_is_not_offered_is_refused(hass, setup):  # noqa: F811
    entry = await setup()
    result = await hass.config_entries.options.async_init(entry.entry_id)

    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"],
            {CONF_UPDATE_INTERVAL: "5", CONF_SLOWER_OVERNIGHT: True},
        )


# The midnight refresh ------------------------------------------------------------


def _local_midnight_utc(offset_hours=1):
    """00:00:30 local on 11 March 2026 in a zone this far ahead of UTC."""
    return datetime(2026, 3, 10, 24 - offset_hours, 0, 30, tzinfo=dt_util.UTC)


async def _fire(hass, freezer, when):
    freezer.move_to(when)
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()


async def test_one_refresh_is_requested_at_half_past_midnight_local(
    hass,
    setup,  # noqa: F811
    freezer,
):
    entry = await setup(tz=STOCKHOLM, start=BEFORE_MIDNIGHT, midnight=True)
    request = AsyncMock()
    with patch.object(MyFitnessPalCoordinator, "async_request_refresh", request):
        # 23:00:29 UTC is 00:00:29 in Stockholm.
        await _fire(hass, freezer, _local_midnight_utc() - timedelta(seconds=1))
        assert request.await_count == 0

        await _fire(hass, freezer, _local_midnight_utc())
        assert request.await_count == 1

        await _fire(hass, freezer, _local_midnight_utc() + timedelta(seconds=1))
        await _fire(hass, freezer, _local_midnight_utc() + timedelta(minutes=5))
        assert request.await_count == 1

        # Not at 00:00:30 UTC, which is 01:00:30 here.
        await _fire(hass, freezer, datetime(2026, 3, 11, 0, 0, 30, tzinfo=dt_util.UTC))
        assert request.await_count == 1

        # The next night, again once.
        await _fire(hass, freezer, _local_midnight_utc() + timedelta(days=1))
        assert request.await_count == 2
    assert entry.state is ConfigEntryState.LOADED


async def test_the_midnight_refresh_reads_through_the_normal_path(
    hass,
    setup,  # noqa: F811
    freezer,
):
    client = _client()
    await setup(client, tz=STOCKHOLM, start=BEFORE_MIDNIGHT, midnight=True)
    client.reset_mock()

    await _fire(hass, freezer, _local_midnight_utc())

    assert client.diary.call_count == 1
    assert client.diary.call_args.args[0].isoformat() == "2026-03-11"


async def test_the_midnight_refresh_respects_a_wait(hass, setup, freezer):  # noqa: F811
    client = _client()
    entry = await setup(client, tz=STOCKHOLM, start=BEFORE_MIDNIGHT, midnight=True)
    client.diary.side_effect = MfpThrottled("slow down", None)
    await _refresh(hass, entry)
    client.diary.side_effect = None
    client.reset_mock()

    await _fire(hass, freezer, _local_midnight_utc())

    assert client.method_calls == []


async def test_the_midnight_refresh_asks_nothing_after_a_refusal(hass, setup, freezer):  # noqa: F811
    client = _client()
    entry = await setup(client, tz=STOCKHOLM, start=BEFORE_MIDNIGHT, midnight=True)
    client.diary.side_effect = MfpRejected("refused")
    await _refresh(hass, entry)
    client.diary.side_effect = None
    client.reset_mock()

    await _fire(hass, freezer, _local_midnight_utc())

    assert client.method_calls == []
    assert entry.runtime_data.last_update_success is False


async def test_the_midnight_refresh_is_removed_on_unload(hass, setup, freezer):  # noqa: F811
    entry = await setup(tz=STOCKHOLM, start=BEFORE_MIDNIGHT, midnight=True)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    request = AsyncMock()
    with patch.object(MyFitnessPalCoordinator, "async_request_refresh", request):
        await _fire(hass, freezer, _local_midnight_utc())

    assert request.await_count == 0
