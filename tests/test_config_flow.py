"""Config flow tests with the sign-in call mocked; nothing touches the network."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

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

COMPONENT = Path(__file__).parent.parent / "custom_components" / "myfitnesspal"
LOGIN = "custom_components.myfitnesspal.config_flow._async_login"

USERNAME = "example@example.invalid"
PASSWORD = "example-password"
USER_ID = "example-user-id"
TOKEN = "example-refresh-token"

ERROR_CASES = [
    pytest.param(MfpRejected("rejected"), "invalid_auth", id="rejected"),
    pytest.param(MfpThrottled("slow down"), "throttled", id="throttled"),
    pytest.param(MfpUnavailable("down"), "cannot_connect", id="unavailable"),
    pytest.param(MfpBadReply("odd"), "cannot_connect", id="bad_reply"),
    pytest.param(RuntimeError("boom"), "unknown", id="unknown"),
]

# Error codes the cases below produce, compared with strings.json.
COVERED_ERRORS = {case.values[1] for case in ERROR_CASES} | {"wrong_account"}


def _session(user_id=USER_ID, refresh_token=TOKEN):
    return (user_id, refresh_token)


@pytest.fixture(autouse=True)
def _flow_environment():
    """Skip the frontend registration and the real entry setup."""
    with (
        patch("custom_components.myfitnesspal.async_setup", return_value=True),
        patch(
            "custom_components.myfitnesspal.async_setup_entry", return_value=True
        ),
    ):
        yield


@pytest.fixture(autouse=True)
def _frontend(hass: HomeAssistant):
    # The manifest depends on the frontend, whose assets aren't installed here.
    hass.config.components.add("frontend")


def _existing_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=USERNAME,
        unique_id=USER_ID,
        data={
            "username": USERNAME,
            CONF_DOMAIN_USER_ID: USER_ID,
            CONF_REFRESH_TOKEN: "example-old-token",
        },
    )
    entry.add_to_hass(hass)
    return entry


async def _start_user(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


def _credentials(username=USERNAME):
    return {"username": username, "password": PASSWORD}


# User step ---------------------------------------------------------------------


async def test_user_step_shows_form(hass: HomeAssistant):
    result = await _start_user(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {}


async def test_user_step_creates_entry_without_password(hass: HomeAssistant):
    result = await _start_user(hass)
    with patch(LOGIN, return_value=_session()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials()
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == USERNAME
    assert result["data"] == {
        "username": USERNAME,
        CONF_DOMAIN_USER_ID: USER_ID,
        CONF_REFRESH_TOKEN: TOKEN,
    }
    assert PASSWORD not in json.dumps(result["data"])
    assert PASSWORD not in result["title"]
    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].unique_id == USER_ID


async def test_user_step_strips_username(hass: HomeAssistant):
    result = await _start_user(hass)
    with patch(LOGIN, return_value=_session()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials(f"  {USERNAME} ")
        )
    assert result["data"]["username"] == USERNAME
    assert result["title"] == USERNAME


@pytest.mark.parametrize(("exc", "code"), ERROR_CASES)
async def test_user_step_errors_then_recovers(hass: HomeAssistant, exc, code):
    result = await _start_user(hass)
    with patch(LOGIN, side_effect=exc):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials()
        )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": code}

    with patch(LOGIN, return_value=_session()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials()
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_REFRESH_TOKEN] == TOKEN


# Existing entry ----------------------------------------------------------------


async def test_a_second_account_can_be_added_while_an_entry_exists(
    hass: HomeAssistant,
):
    """The manifest no longer limits the integration to one entry."""
    _existing_entry(hass)
    result = await _start_user(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    with patch(LOGIN, return_value=_session(user_id="other-user-id")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials("other@example.invalid")
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert len(hass.config_entries.async_entries(DOMAIN)) == 2


async def test_same_account_under_another_name_aborts_already_configured(
    hass: HomeAssistant,
):
    """The same account again is stopped by its unique id."""
    _existing_entry(hass)
    result = await _start_user(hass)
    with patch(LOGIN, return_value=_session()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials("example-other-name")
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


@pytest.mark.parametrize("typed", [USERNAME, USERNAME.upper(), f" {USERNAME} "])
async def test_a_name_that_is_already_set_up_is_turned_away_without_signing_in(
    hass: HomeAssistant, typed
):
    _existing_entry(hass)
    result = await _start_user(hass)
    with patch(LOGIN, return_value=_session()) as sign_in:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials(typed)
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    sign_in.assert_not_called()
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_adding_an_account_that_is_waiting_for_a_new_sign_in_is_stopped(
    hass: HomeAssistant,
):
    entry = _existing_entry(hass)
    await _start_reauth(hass, entry)
    result = await _start_user(hass)
    with patch(LOGIN, return_value=_session()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials("example-other-name")
        )
    assert result["type"] is FlowResultType.ABORT
    # Which of the two depends on the Home Assistant version; both have text.
    assert result["reason"] in ("already_in_progress", "already_configured")
    assert result["reason"] in _load("translations/en.json")["config"]["abort"]
    assert dict(entry.data)[CONF_REFRESH_TOKEN] == "example-old-token"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


# Reauth ------------------------------------------------------------------------


async def _start_reauth(hass: HomeAssistant, entry: MockConfigEntry):
    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    return result


async def test_reauth_form_defaults_to_stored_username(hass: HomeAssistant):
    entry = _existing_entry(hass)
    result = await _start_reauth(hass, entry)
    assert result["errors"] == {}
    key = next(k for k in result["data_schema"].schema if k == "username")
    assert key.default() == USERNAME


async def test_reauth_success_updates_entry(hass: HomeAssistant):
    entry = _existing_entry(hass)
    result = await _start_reauth(hass, entry)
    with patch(LOGIN, return_value=_session(refresh_token="example-new-token")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials("renamed@example.invalid")
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data == {
        "username": "renamed@example.invalid",
        CONF_DOMAIN_USER_ID: USER_ID,
        CONF_REFRESH_TOKEN: "example-new-token",
    }
    assert PASSWORD not in json.dumps(dict(entry.data))


async def test_reauth_strips_the_username(hass: HomeAssistant):
    entry = _existing_entry(hass)
    result = await _start_reauth(hass, entry)
    with patch(LOGIN, return_value=_session()) as sign_in:
        await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials(f"  {USERNAME} ")
        )
        await hass.async_block_till_done()

    assert sign_in.call_args.args[1] == USERNAME
    assert entry.data["username"] == USERNAME


async def test_reauth_wrong_account_leaves_entry_unchanged(hass: HomeAssistant):
    entry = _existing_entry(hass)
    before = dict(entry.data)
    result = await _start_reauth(hass, entry)
    with patch(
        LOGIN,
        return_value=_session(user_id="other-user-id", refresh_token="other-token"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials("other@example.invalid")
        )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "wrong_account"}
    assert dict(entry.data) == before


@pytest.mark.parametrize(("exc", "code"), ERROR_CASES)
async def test_reauth_errors_leave_entry_unchanged(hass: HomeAssistant, exc, code):
    entry = _existing_entry(hass)
    before = dict(entry.data)
    result = await _start_reauth(hass, entry)
    with patch(LOGIN, side_effect=exc):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials()
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": code}
    assert dict(entry.data) == before


# Text coverage -----------------------------------------------------------------


def _load(relative):
    return json.loads((COMPONENT / relative).read_text(encoding="utf-8"))


def test_every_error_key_in_strings_has_a_test():
    declared = set(_load("strings.json")["config"]["error"])
    assert declared == COVERED_ERRORS


def test_error_keys_match_in_both_languages():
    assert set(_load("strings.json")["config"]["error"]) == set(
        _load("translations/sv.json")["config"]["error"]
    )


@pytest.mark.parametrize(
    "path", ["strings.json", "translations/en.json", "translations/sv.json"]
)
def test_abort_reasons_have_text(path):
    abort = _load(path)["config"]["abort"]
    assert set(abort) == {
        "already_configured",
        "already_in_progress",
        "reauth_successful",
    }
    assert all(abort.values())


def test_config_texts_have_the_same_keys_in_both_languages():
    def keys(node, prefix=""):
        if not isinstance(node, dict):
            return {prefix}
        return {k for name, child in node.items() for k in keys(child, f"{prefix}/{name}")}

    assert keys(_load("strings.json")["config"]) == keys(
        _load("translations/sv.json")["config"]
    )


async def test_unexpected_error_is_logged_without_the_password(
    hass: HomeAssistant, caplog
):
    result = await _start_user(hass)
    with patch(LOGIN, side_effect=RuntimeError("boom")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials()
        )
    assert result["errors"] == {"base": "unknown"}
    assert PASSWORD not in caplog.text


async def test_a_sign_in_that_could_not_connect_is_logged_without_the_password(
    hass: HomeAssistant, caplog
):
    result = await _start_user(hass)
    with patch(LOGIN, side_effect=MfpUnavailable("example reason")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials()
        )
    assert result["errors"] == {"base": "cannot_connect"}
    assert "Signing in to MyFitnessPal failed: example reason" in caplog.text
    assert PASSWORD not in caplog.text
    assert USERNAME not in caplog.text
