"""More than one account: each has its own state, throttling is shared.

Invented data only; every account gets its own fake client and nothing
touches the network.
"""

from datetime import timedelta
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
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
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
)
from custom_components.myfitnesspal.coordinator import (
    MIN_REQUEST_GAP,
    OUTAGE_PAUSE,
    SHARED_WAIT,
    SHARED_WATER_WAIT,
    WATER_RETRY,
)
from custom_components.myfitnesspal.diagnostics import (
    async_get_config_entry_diagnostics,
)
from tests.test_coordinator import _asked, _reauth_sources
from tests.test_websocket import _next_event, _nothing_pending, _subscribe

START = "2026-03-10 12:00:00+00:00"
LOGIN = "custom_components.myfitnesspal.config_flow._async_login"
FACTORY = "custom_components.myfitnesspal.coordinator.Client"

ACCOUNTS = {
    "a": SimpleNamespace(
        user="first-user-id",
        token="first-token",
        name="first@example.invalid",
        energy=300,
        goal=2000,
        water=500.0,
    ),
    "b": SimpleNamespace(
        user="second-user-id",
        token="second-token",
        name="second@example.invalid",
        energy=700,
        goal=2500,
        water=900.0,
    ),
}
A, B = ACCOUNTS["a"], ACCOUNTS["b"]


def _fake(account):
    client = MagicMock()
    client.diary.return_value = (
        [
            {
                "id": f"entry-{account.energy}",
                "meal_name": "Breakfast",
                "food": {"description": f"Example Food {account.energy}"},
                "nutritional_contents": {"energy": {"value": account.energy}},
            }
        ],
        [],
    )
    client.goals.return_value = {"default_goal": {"energy": account.goal}}
    client.water_ml.return_value = account.water
    client.refresh_token = account.token
    return client


@pytest.fixture
def accounts(hass: HomeAssistant, freezer):
    """Return what is needed to set the two accounts up, each on its own client."""
    clients = {account.user: _fake(account) for account in ACCOUNTS.values()}
    factory = MagicMock(side_effect=lambda token, user_id: clients[user_id])
    patches = [
        patch(FACTORY, new=factory),
        patch("custom_components.myfitnesspal.async_setup", return_value=True),
        patch(
            "custom_components.myfitnesspal.async_track_time_change",
            return_value=lambda: None,
        ),
    ]
    for p in patches:
        p.start()
    started = []

    async def _add(account, *, options=None, load=True):
        if not started:
            await hass.config.async_set_time_zone("UTC")
            freezer.move_to(START)
            hass.config.components.add("frontend")
            started.append(True)
        entry = MockConfigEntry(
            domain=DOMAIN,
            title=account.name,
            unique_id=account.user,
            data={
                "username": account.name,
                CONF_DOMAIN_USER_ID: account.user,
                CONF_REFRESH_TOKEN: account.token,
            },
            options=options or {},
        )
        entry.add_to_hass(hass)
        if load:
            await hass.config_entries.async_setup(entry.entry_id)
            await hass.async_block_till_done()
            assert entry.state is ConfigEntryState.LOADED
        return entry

    async def _both(**options):
        first = await _add(A, options=options.get("a"))
        second = await _add(B, options=options.get("b"))
        return first, second

    yield SimpleNamespace(
        add=_add,
        both=_both,
        clients=clients,
        factory=factory,
        a=clients[A.user],
        b=clients[B.user],
    )
    for p in patches:
        p.stop()


async def _refresh(hass, freezer, *entries, gap=MIN_REQUEST_GAP):
    """Move on a minute and update each of the entries now."""
    freezer.tick(gap)
    for entry in entries:
        await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


def _unique(hass, platform, user, suffix):
    return er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{user}_{suffix}"
    )


def _state(hass, account, suffix):
    entity_id = _unique(hass, "sensor", account.user, suffix)
    assert entity_id is not None
    return hass.states.get(entity_id)


def _entity_ids(hass, entry):
    registry = er.async_get(hass)
    return {
        e.unique_id: e.entity_id
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }


def _device(hass, entry):
    found = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert len(found) == 1
    return found[0]


def _record(hass):
    return hass.data[DOMAIN]["paused_until"]


async def _press(hass, account):
    entity_id = _unique(hass, "button", account.user, "refresh")
    assert entity_id is not None
    await hass.services.async_call(
        "button", "press", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()


async def _diagnostics(hass, entry):
    result = await async_get_config_entry_diagnostics(hass, entry)
    json.dumps(result)
    return result["coordinator"]


# 1. Adding accounts ---------------------------------------------------------------


def test_the_manifest_allows_more_than_one_entry():
    from pathlib import Path

    manifest = json.loads(
        (
            Path(__file__).parent.parent
            / "custom_components"
            / "myfitnesspal"
            / "manifest.json"
        ).read_text(encoding="utf-8")
    )
    assert "single_config_entry" not in manifest


async def test_a_second_account_is_added_through_the_flow(hass, accounts):
    first = await accounts.add(A)
    flows = hass.config_entries.flow

    result = await flows.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    with patch(LOGIN, return_value=(B.user, B.token)):
        result = await flows.async_configure(
            result["flow_id"], {"username": B.name, "password": "example-password"}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    entries = hass.config_entries.async_entries(DOMAIN)
    assert [e.entry_id for e in entries][0] == first.entry_id
    second = entries[1]
    assert second.unique_id == B.user
    assert second.state is ConfigEntryState.LOADED
    assert first.state is ConfigEntryState.LOADED
    assert _state(hass, B, "calories").state == "700.0"


async def test_the_same_account_again_is_already_configured(hass, accounts):
    await accounts.both()
    flows = hass.config_entries.flow

    for account in (A, B):
        result = await flows.async_init(DOMAIN, context={"source": "user"})
        with patch(LOGIN, return_value=(account.user, "another-token")):
            result = await flows.async_configure(
                result["flow_id"],
                {"username": account.name, "password": "example-password"},
            )
        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 2


# 2. Each account on its own ------------------------------------------------------


async def test_each_account_has_its_own_entities_and_device(hass, accounts):
    first, second = await accounts.both()

    ids_a, ids_b = _entity_ids(hass, first), _entity_ids(hass, second)
    assert ids_a and ids_b
    assert all(key.startswith(f"{A.user}_") for key in ids_a)
    assert all(key.startswith(f"{B.user}_") for key in ids_b)
    assert set(ids_a) == {k.replace(B.user, A.user) for k in ids_b}
    assert not set(ids_a.values()) & set(ids_b.values())
    assert f"{A.user}_refresh" in ids_a and f"{B.user}_refresh" in ids_b

    device_a = _device(hass, first)
    device_b = _device(hass, second)
    assert device_a is not None and device_b is not None
    assert device_a.id != device_b.id
    registry = er.async_get(hass)
    for unique_id, entity_id in ids_a.items():
        assert registry.async_get(entity_id).device_id == device_a.id
    for unique_id, entity_id in ids_b.items():
        assert registry.async_get(entity_id).device_id == device_b.id


async def test_the_clients_are_built_from_each_accounts_own_credentials(
    hass, accounts
):
    await accounts.both()

    assert sorted(c.args for c in accounts.factory.call_args_list) == sorted(
        [(A.token, A.user), (B.token, B.user)]
    )


# 3. Device names ----------------------------------------------------------------


async def test_the_first_account_keeps_the_plain_name_and_ids(hass, accounts):
    first = await accounts.add(A)
    alone = _entity_ids(hass, first)
    # Named from the plain device name, with no account in them.
    assert all(
        entity_id.split(".")[1].startswith("myfitnesspal")
        and "example" not in entity_id
        for entity_id in alone.values()
    )

    second = await accounts.add(B)

    # Adding the second account changes nothing about the first.
    assert _entity_ids(hass, first) == alone
    assert _device(hass, first).name == "MyFitnessPal"
    assert _device(hass, second).name == "MyFitnessPal 2"
    ids_b = _entity_ids(hass, second)
    # Numbered, never named after the sign-in.
    assert all(e.split(".")[1].startswith("myfitnesspal_2") for e in ids_b.values())
    assert not set(ids_b.values()) & set(alone.values())
    assert hass.states.get(alone[f"{A.user}_calories"]).state == "300.0"
    assert hass.states.get(ids_b[f"{B.user}_calories"]).state == "700.0"


async def test_the_first_entry_of_the_domain_is_the_plain_one(hass, accounts):
    """The name follows the order of the entries, not the order of loading."""
    first = await accounts.add(A, load=False)
    second = await accounts.add(B, load=False)
    # Setting one up sets the integration up, and every entry with it.
    await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()
    assert first.state is ConfigEntryState.LOADED
    assert second.state is ConfigEntryState.LOADED

    assert _device(hass, first).name == "MyFitnessPal"
    assert _device(hass, second).name == "MyFitnessPal 2"


async def test_a_third_account_is_numbered_by_its_position(hass, accounts):
    first, second = await accounts.both()
    third_account = SimpleNamespace(
        user="third-user-id",
        token="third-token",
        name="third@example.invalid",
        energy=900,
        goal=1800,
        water=100.0,
    )
    accounts.clients[third_account.user] = _fake(third_account)
    third = await accounts.add(third_account)

    assert _device(hass, third).name == "MyFitnessPal 3"
    names = [
        _device(hass, entry).name for entry in (first, second, third)
    ]
    assert names == ["MyFitnessPal", "MyFitnessPal 2", "MyFitnessPal 3"]
    # Nothing a person can see carries the sign-in name.
    for entry in (first, second, third):
        for entity_id in _entity_ids(hass, entry).values():
            assert "example" not in entity_id
            state = hass.states.get(entity_id)
            if state is not None:
                assert "example" not in state.attributes.get("friendly_name", "")
    # Looked up per entry: iterating the registry itself differs between
    # Home Assistant versions.
    assert "example" not in "".join(
        d.name or ""
        for entry in (first, second, third)
        for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    )


# 2. No cross-talk, own options, own minute limit, own goals ---------------------------


async def test_each_account_shows_only_its_own_data(hass, accounts, freezer):
    first, second = await accounts.both()
    assert _state(hass, A, "calories").state == "300.0"
    assert _state(hass, B, "calories").state == "700.0"
    assert _state(hass, A, "water").state == "500.0"
    assert _state(hass, B, "water").state == "900.0"
    assert float(_state(hass, A, "calorie_goal").state) == 2000.0
    assert float(_state(hass, B, "calorie_goal").state) == 2500.0

    accounts.a.reset_mock()
    accounts.b.reset_mock()
    accounts.b.water_ml.return_value = 950.0
    await _refresh(hass, freezer, second)

    assert _asked(accounts.a) == []
    assert _asked(accounts.b) == ["diary", "water_ml"]
    assert _state(hass, A, "water").state == "500.0"
    assert _state(hass, B, "water").state == "950.0"
    assert first.runtime_data.data.entries != second.runtime_data.data.entries
    assert first.runtime_data.data.water_ml == 500.0


async def test_each_account_has_its_own_options(hass, accounts):
    first, second = await accounts.both(a={"update_interval": 30})

    assert first.runtime_data.update_interval == timedelta(minutes=30)
    assert second.runtime_data.update_interval == DEFAULT_UPDATE_INTERVAL

    coordinator_a = await _diagnostics(hass, first)
    coordinator_b = await _diagnostics(hass, second)
    assert coordinator_a["update_interval_seconds"] == 30 * 60
    assert coordinator_b["update_interval_seconds"] == DEFAULT_UPDATE_INTERVAL.total_seconds()


async def test_each_account_has_its_own_goals_record(hass, accounts, freezer):
    first, second = await accounts.both()
    accounts.a.reset_mock()
    accounts.b.reset_mock()

    # Only one account is told to read its goals again.
    first.runtime_data.request_goals()
    await _refresh(hass, freezer, first, second)

    assert _asked(accounts.a) == ["diary", "goals", "water_ml"]
    assert _asked(accounts.b) == ["diary", "water_ml"]


async def test_each_account_has_its_own_minute_limit_and_button(
    hass, accounts, freezer
):
    await accounts.both()
    freezer.tick(timedelta(seconds=61))
    await _press(hass, A)
    accounts.a.reset_mock()
    accounts.b.reset_mock()

    freezer.tick(timedelta(seconds=30))
    with pytest.raises(HomeAssistantError, match="try again"):
        await _press(hass, A)
    assert accounts.a.method_calls == []

    # The other account's own last request was long ago.
    await _press(hass, B)
    assert _asked(accounts.b) == ["diary", "goals", "water_ml"]
    assert accounts.a.method_calls == []


# 4. Shared throttle ---------------------------------------------------------------


@pytest.mark.parametrize(("thrower", "other"), [("a", "b"), ("b", "a")])
@pytest.mark.parametrize("failing", ["diary", "goals"])
async def test_a_throttle_stops_every_account_and_ends_for_all(
    hass, accounts, freezer, thrower, other, failing
):
    entries = dict(zip("ab", await accounts.both()))
    clients = {"a": accounts.a, "b": accounts.b}
    people = {"a": A, "b": B}
    for client in clients.values():
        client.reset_mock()

    getattr(clients[thrower], failing).side_effect = MfpThrottled("slow down", 7200)
    entries[thrower].runtime_data.request_goals()
    await _refresh(hass, freezer, entries[thrower])
    started = dt_util.utcnow()
    end = started + timedelta(seconds=7200)
    assert _record(hass)[SHARED_WAIT] == end
    for name in "ab":
        assert entries[name].runtime_data.paused_until() == end
    assert entries[thrower].runtime_data.data.sources[failing].error == "throttled"

    # The other account makes no call and holds on to what it has.
    clients[other].reset_mock()
    await _refresh(hass, freezer, entries[other])
    freezer.tick(timedelta(minutes=30))
    await _refresh(hass, freezer, entries[other])
    assert clients[other].method_calls == []
    coordinator = entries[other].runtime_data
    assert coordinator.last_update_success is True
    for name in ("diary", "water"):
        status = coordinator.data.sources[name]
        assert (status.ok, status.stale, status.error) == (False, True, "waiting")
    assert _state(hass, people[other], "calories").state == str(
        float(people[other].energy)
    )

    # Its Refresh button refuses without a request.
    freezer.tick(timedelta(seconds=61))
    with pytest.raises(HomeAssistantError, match="updates resume"):
        await _press(hass, people[other])
    assert clients[other].method_calls == []

    # Diagnostics of both report the wait.
    for name in "ab":
        report = await _diagnostics(hass, entries[name])
        assert report["updates_waiting"] is True
        assert report["updates_waiting_until"] == end.isoformat()

    # Not one second early, then both ask again.
    for client in clients.values():
        client.reset_mock()
    freezer.move_to(end - timedelta(seconds=1))
    await _refresh(hass, freezer, *entries.values(), gap=timedelta(0))
    assert clients["a"].method_calls == [] and clients["b"].method_calls == []

    getattr(clients[thrower], failing).side_effect = None
    freezer.move_to(end)
    await _refresh(hass, freezer, *entries.values(), gap=timedelta(0))
    assert "diary" in _asked(clients["a"]) and "diary" in _asked(clients["b"])
    assert SHARED_WAIT not in _record(hass)
    for name in "ab":
        assert entries[name].runtime_data.paused_until() is None
        assert entries[name].runtime_data.data.sources["diary"].ok is True


@pytest.mark.parametrize(
    ("retry_after", "pause"), [(None, 3600), (7200, 7200), (10**9, 86400)]
)
async def test_the_shared_wait_is_between_one_and_twenty_four_hours(
    hass, accounts, freezer, retry_after, pause
):
    first, second = await accounts.both()
    accounts.b.diary.side_effect = MfpThrottled("slow down", retry_after)
    await _refresh(hass, freezer, second)
    started = dt_util.utcnow()

    assert first.runtime_data.paused_until() == started + timedelta(seconds=pause)
    assert second.runtime_data.paused_until() == started + timedelta(seconds=pause)

    accounts.a.reset_mock()
    freezer.move_to(started + timedelta(seconds=pause - 1))
    await _refresh(hass, freezer, first, gap=timedelta(0))
    assert accounts.a.method_calls == []
    freezer.move_to(started + timedelta(seconds=pause))
    await _refresh(hass, freezer, first, gap=timedelta(0))
    assert {"diary", "water_ml"} <= set(_asked(accounts.a))


async def test_a_throttle_of_a_second_account_does_not_extend_the_wait(
    hass, accounts, freezer
):
    first, second = await accounts.both()
    accounts.a.diary.side_effect = MfpThrottled("slow down", 7200)
    await _refresh(hass, freezer, first)
    end = _record(hass)[SHARED_WAIT]

    freezer.tick(timedelta(minutes=30))
    await _refresh(hass, freezer, second)
    assert _record(hass)[SHARED_WAIT] == end


async def test_a_water_throttle_is_shared_but_pauses_only_water(
    hass, accounts, freezer
):
    first, second = await accounts.both()
    accounts.a.water_ml.side_effect = MfpThrottled("slow down", 7200)
    await _refresh(hass, freezer, first)
    end = dt_util.utcnow() + timedelta(seconds=7200)

    assert _record(hass)[SHARED_WATER_WAIT] == end
    assert SHARED_WAIT not in _record(hass)
    for entry in (first, second):
        assert entry.runtime_data.water_paused_until() == end
        assert entry.runtime_data.paused_until() is None
    assert first.runtime_data.data.sources["water"].error == "throttled"

    accounts.b.reset_mock()
    await _refresh(hass, freezer, second)
    assert _asked(accounts.b) == ["diary"]
    assert second.runtime_data.last_update_success is True
    assert second.runtime_data.data.sources["diary"].ok is True
    assert second.runtime_data.data.sources["water"].error == "throttled"
    assert _state(hass, B, "water").state == "900.0"

    for entry in (first, second):
        report = await _diagnostics(hass, entry)
        assert report["water_waiting"] is True
        assert report["water_waiting_until"] == end.isoformat()
        assert report["updates_waiting"] is False

    accounts.a.water_ml.side_effect = None
    for client in (accounts.a, accounts.b):
        client.reset_mock()
    freezer.move_to(end - timedelta(seconds=61))
    await _refresh(hass, freezer, first, second, gap=timedelta(0))
    assert _asked(accounts.a) == ["diary"] and _asked(accounts.b) == ["diary"]

    freezer.move_to(end)
    await _refresh(hass, freezer, first, second, gap=timedelta(0))
    assert "water_ml" in _asked(accounts.a) and "water_ml" in _asked(accounts.b)
    assert SHARED_WATER_WAIT not in _record(hass)


async def test_the_shared_water_wait_is_reported_as_throttled_whatever_the_own_failure(
    hass, accounts, freezer
):
    first, second = await accounts.both()
    accounts.b.water_ml.side_effect = MfpRejected("refused")
    await _refresh(hass, freezer, second)
    assert second.runtime_data.data.sources["water"].error == "rejected"

    # Another account is told to slow down: the wait is everyone's.
    accounts.a.water_ml.side_effect = MfpThrottled("slow down", 7200)
    await _refresh(hass, freezer, first)
    assert SHARED_WATER_WAIT in _record(hass)
    await _refresh(hass, freezer, second)
    assert second.runtime_data.data.sources["water"].error == "throttled"
    assert first.runtime_data.data.sources["water"].error == "throttled"


# 4. What stays per account --------------------------------------------------------


async def test_an_outage_wait_is_not_shared(hass, accounts, freezer):
    first, second = await accounts.both()
    for name in ("diary", "goals", "water_ml"):
        getattr(accounts.a, name).side_effect = MfpUnavailable("down")
    await _refresh(hass, freezer, first)
    down_at = dt_util.utcnow()
    assert first.runtime_data.paused_until() == down_at + OUTAGE_PAUSE
    assert second.runtime_data.paused_until() is None
    assert SHARED_WAIT not in _record(hass)
    assert SHARED_WATER_WAIT not in _record(hass)

    for client in (accounts.a, accounts.b):
        client.reset_mock()
    await _refresh(hass, freezer, second, first)
    assert _asked(accounts.b) == ["diary", "water_ml"]
    assert _asked(accounts.a) == []
    assert first.runtime_data.data.sources["diary"].error == "waiting"
    assert second.runtime_data.data.sources["diary"].ok is True

    for name in ("diary", "goals", "water_ml"):
        getattr(accounts.a, name).side_effect = None
    accounts.a.reset_mock()
    freezer.move_to(down_at + OUTAGE_PAUSE)
    await _refresh(hass, freezer, first, gap=timedelta(0))
    assert _asked(accounts.a) == ["diary", "water_ml"]


@pytest.mark.parametrize("error", [MfpRejected("refused"), MfpBadReply("odd")])
async def test_the_hourly_water_retry_is_not_shared(
    hass, accounts, freezer, error
):
    first, second = await accounts.both()
    accounts.a.water_ml.side_effect = error
    await _refresh(hass, freezer, first)
    failed_at = dt_util.utcnow()
    record = _record(hass)
    assert record[f"{first.entry_id}:water"] == failed_at + WATER_RETRY
    assert SHARED_WATER_WAIT not in record
    assert _reauth_sources(hass) == []
    assert second.runtime_data.water_paused_until() is None

    accounts.a.water_ml.side_effect = None
    for client in (accounts.a, accounts.b):
        client.reset_mock()
    await _refresh(hass, freezer, first, second)
    assert _asked(accounts.a) == ["diary"]
    assert _asked(accounts.b) == ["diary", "water_ml"]
    assert second.runtime_data.data.sources["water"].ok is True


async def test_a_refusal_is_not_shared(hass, accounts, freezer):
    first, second = await accounts.both()
    accounts.a.diary.side_effect = MfpRejected("refused")
    await _refresh(hass, freezer, first)

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["entry_id"] for f in flows] == [first.entry_id]
    assert SHARED_WAIT not in _record(hass)
    assert second.runtime_data.paused_until() is None

    # The other account goes on polling, and no second flow starts.
    accounts.a.reset_mock()
    accounts.b.reset_mock()
    accounts.b.water_ml.return_value = 777.0
    await _refresh(hass, freezer, second, first)
    await _refresh(hass, freezer, second, first)
    assert _asked(accounts.b) == ["diary", "water_ml"] * 2
    assert accounts.a.method_calls == []
    assert second.runtime_data.last_update_success is True
    assert _state(hass, B, "water").state == "777.0"
    assert second.state is ConfigEntryState.LOADED
    assert len(hass.config_entries.flow.async_progress_by_handler(DOMAIN)) == 1


async def test_reauth_of_one_account_with_the_others_credentials_is_refused(
    hass, accounts, freezer
):
    first, second = await accounts.both()
    accounts.a.diary.side_effect = MfpRejected("refused")
    await _refresh(hass, freezer, first)
    (flow,) = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    before = dict(first.data)

    with patch(LOGIN, return_value=(B.user, "borrowed-token")):
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"username": B.name, "password": "example-password"}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "wrong_account"}
    assert dict(first.data) == before
    assert dict(second.data)[CONF_REFRESH_TOKEN] == B.token

    # Its own credentials do reconnect it, and the other one is untouched.
    accounts.a.diary.side_effect = None
    accounts.a.refresh_token = "renewed-token"
    # Signing in again takes a while: the reload that follows is not within a
    # minute of the refused round, which would be retried instead.
    freezer.tick(MIN_REQUEST_GAP + timedelta(seconds=1))
    with patch(LOGIN, return_value=(A.user, "renewed-token")):
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"username": A.name, "password": "example-password"}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert first.data[CONF_REFRESH_TOKEN] == "renewed-token"
    assert first.state is ConfigEntryState.LOADED
    assert second.data[CONF_REFRESH_TOKEN] == B.token
    assert second.state is ConfigEntryState.LOADED


# 5. The reported waits ---------------------------------------------------------------


async def test_a_waiting_account_reports_the_later_of_its_own_and_the_shared_wait(
    hass, accounts, freezer
):
    first, second = await accounts.both()
    coordinator = first.runtime_data
    now = dt_util.utcnow()

    _record(hass)[first.entry_id] = now + timedelta(hours=3)
    _record(hass)[SHARED_WAIT] = now + timedelta(hours=1)
    assert coordinator.paused_until() == now + timedelta(hours=3)
    assert second.runtime_data.paused_until() == now + timedelta(hours=1)

    _record(hass)[first.entry_id] = now + timedelta(minutes=14)
    assert coordinator.paused_until() == now + timedelta(hours=1)

    _record(hass)[f"{first.entry_id}:water"] = now + timedelta(hours=1)
    _record(hass)[SHARED_WATER_WAIT] = now + timedelta(hours=2)
    assert coordinator.water_paused_until() == now + timedelta(hours=2)
    _record(hass)[f"{first.entry_id}:water"] = now + timedelta(hours=5)
    assert coordinator.water_paused_until() == now + timedelta(hours=5)
    assert second.runtime_data.water_paused_until() == now + timedelta(hours=2)

    freezer.tick(timedelta(hours=6))
    assert coordinator.paused_until() is None
    assert coordinator.water_paused_until() is None


# 6. The websocket feed ---------------------------------------------------------------


async def test_the_feed_lists_both_accounts(hass, accounts, hass_ws_client):
    ws = await hass_ws_client(hass)
    first, second = await accounts.both()
    await ws.send_json_auto_id({"type": "myfitnesspal/accounts"})
    reply = await ws.receive_json()

    assert reply["result"] == {
        "accounts": [
            {"entry_id": first.entry_id, "title": A.name},
            {"entry_id": second.entry_id, "title": B.name},
        ]
    }


async def test_subscribing_without_an_entry_id_is_ambiguous_with_two_loaded(
    hass, accounts, hass_ws_client
):
    ws = await hass_ws_client(hass)
    await accounts.both()
    await ws.send_json_auto_id({"type": "myfitnesspal/subscribe"})
    reply = await ws.receive_json()

    assert not reply["success"]
    assert reply["error"]["code"] == "ambiguous"
    assert "entry_id" in reply["error"]["message"]


async def test_each_subscription_gets_only_its_own_accounts_data_and_events(
    hass, accounts, freezer, hass_ws_client
):
    ws = await hass_ws_client(hass)
    first, second = await accounts.both()
    sub_a, event_a = await _subscribe(ws, entry_id=first.entry_id)
    sub_b, event_b = await _subscribe(ws, entry_id=second.entry_id)

    assert event_a["entry_id"] == first.entry_id
    assert event_b["entry_id"] == second.entry_id
    assert event_a["water_ml"] == 500.0 and event_b["water_ml"] == 900.0
    assert event_a["totals"]["energy"] == 300.0
    assert event_b["totals"]["energy"] == 700.0
    assert event_a["goals"]["energy"] == 2000.0
    assert event_b["goals"]["energy"] == 2500.0
    flat = json.dumps([event_a, event_b])
    for private in (A.user, B.user, A.token, B.token, A.name, B.name):
        assert private not in flat

    accounts.b.water_ml.return_value = 910.0
    await _refresh(hass, freezer, second)
    event = await _next_event(ws, sub_b)
    assert event["entry_id"] == second.entry_id and event["water_ml"] == 910.0
    await _nothing_pending(ws)

    accounts.a.water_ml.return_value = 510.0
    await _refresh(hass, freezer, first)
    event = await _next_event(ws, sub_a)
    assert event["entry_id"] == first.entry_id and event["water_ml"] == 510.0
    await _nothing_pending(ws)


async def test_a_shared_wait_shows_in_the_other_accounts_feed(
    hass, accounts, freezer, hass_ws_client
):
    ws = await hass_ws_client(hass)
    first, second = await accounts.both()
    sub_a, _ = await _subscribe(ws, entry_id=first.entry_id)

    accounts.b.diary.side_effect = MfpThrottled("slow down", 7200)
    await _refresh(hass, freezer, second)
    await _nothing_pending(ws)

    accounts.a.reset_mock()
    await _refresh(hass, freezer, first)
    event = await _next_event(ws, sub_a)
    assert accounts.a.method_calls == []
    assert event["waiting_until"] == second.runtime_data.paused_until().isoformat()
    assert event["sources"]["diary"]["error"] == "waiting"
    assert event["totals"]["energy"] == 300.0


# 7. Unloading and removing -------------------------------------------------------------


@pytest.mark.parametrize("how", ["unload", "remove"])
async def test_unloading_or_removing_one_account_leaves_the_other_working(
    hass, accounts, freezer, hass_ws_client, how
):
    ws = await hass_ws_client(hass)
    first, second = await accounts.both()
    sub_a, _ = await _subscribe(ws, entry_id=first.entry_id)
    sub_b, _ = await _subscribe(ws, entry_id=second.entry_id)

    if how == "unload":
        assert await hass.config_entries.async_unload(first.entry_id)
    else:
        await hass.config_entries.async_remove(first.entry_id)
    await hass.async_block_till_done()

    gone = await _next_event(ws, sub_a)
    assert gone["entry_id"] == first.entry_id
    assert gone["ok"] is False
    assert gone["date"] is None
    assert gone["totals"] == {} and gone["meals"] == []
    await _nothing_pending(ws)
    accounts.a.close.assert_called()
    accounts.b.close.assert_not_called()

    # The other account keeps its entities, its feed and its button.
    assert second.state is ConfigEntryState.LOADED
    assert _state(hass, B, "calories").state == "700.0"
    accounts.b.water_ml.return_value = 920.0
    await _refresh(hass, freezer, second)
    event = await _next_event(ws, sub_b)
    assert event["entry_id"] == second.entry_id and event["water_ml"] == 920.0
    freezer.tick(timedelta(seconds=61))
    accounts.b.reset_mock()
    await _press(hass, B)
    assert _asked(accounts.b) == ["diary", "goals", "water_ml"]
    assert (await _next_event(ws, sub_b))["entry_id"] == second.entry_id
    await _nothing_pending(ws)

    # With one account loaded again, no entry_id is needed.
    await ws.send_json_auto_id({"type": "myfitnesspal/accounts"})
    reply = await ws.receive_json()
    assert [a["entry_id"] for a in reply["result"]["accounts"]] == [second.entry_id]
    _, sole = await _subscribe(ws)
    assert sole["entry_id"] == second.entry_id


async def test_removing_one_account_forgets_only_its_own_memory(
    hass, accounts, freezer
):
    first, second = await accounts.both()
    memory = hass.data[DOMAIN]["memory"]
    assert set(memory) == {first.entry_id, second.entry_id}
    ids = {first.entry_id: A, second.entry_id: B}
    hass.data[DOMAIN].setdefault("paused_until", {}).update(
        {
            first.entry_id: dt_util.utcnow() + timedelta(hours=1),
            f"{first.entry_id}:water": dt_util.utcnow() + timedelta(hours=1),
            SHARED_WAIT: dt_util.utcnow() + timedelta(hours=1),
            SHARED_WATER_WAIT: dt_util.utcnow() + timedelta(hours=1),
        }
    )
    assert ids

    await hass.config_entries.async_remove(first.entry_id)
    await hass.async_block_till_done()

    assert set(memory) == {second.entry_id}
    assert set(_record(hass)) == {SHARED_WAIT, SHARED_WATER_WAIT}
    # The account that stays still has what it kept.
    accounts.b.reset_mock()
    freezer.tick(timedelta(seconds=10))
    await hass.config_entries.async_reload(second.entry_id)
    await hass.async_block_till_done()
    assert _asked(accounts.b) == []
    assert _state(hass, B, "calories").state == "700.0"
