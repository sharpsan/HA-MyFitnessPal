"""Config flow tests with the sign-in call mocked; nothing touches the network."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
from mfp_api import MfpAuthError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import AbortFlow, FlowResultType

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
    pytest.param(MfpAuthError("rejected"), "invalid_auth", id="invalid_auth"),
    pytest.param(
        httpx.ConnectError("unreachable"), "cannot_connect", id="cannot_connect"
    ),
    pytest.param(RuntimeError("boom"), "unknown", id="unknown"),
]

# Error codes the cases below produce, compared with strings.json.
COVERED_ERRORS = {case.values[1] for case in ERROR_CASES} | {
    "no_refresh_token",
    "wrong_account",
}


def _session(user_id=USER_ID, refresh_token=TOKEN):
    session = MagicMock()
    session.domain_user_id = user_id
    session.user_token.refresh_token = refresh_token
    return session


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


@pytest.mark.parametrize("token", [None, ""])
async def test_user_step_no_refresh_token_then_recovers(hass: HomeAssistant, token):
    result = await _start_user(hass)
    with patch(LOGIN, return_value=_session(refresh_token=token)):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials()
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "no_refresh_token"}
    assert not hass.config_entries.async_entries(DOMAIN)

    with patch(LOGIN, return_value=_session()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials()
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY


# Existing entry ----------------------------------------------------------------


async def test_second_flow_is_aborted_while_an_entry_exists(hass: HomeAssistant):
    """manifest.json sets single_config_entry, so Home Assistant stops the flow
    before the integration's own already_configured check can run."""
    _existing_entry(hass)
    result = await _start_user(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_same_account_aborts_already_configured(hass: HomeAssistant):
    """Drive the step directly, to reach the integration's own unique-id check
    that the manifest's single-entry limit otherwise pre-empts."""
    _existing_entry(hass)
    integration_flow = _flow_without_single_entry_limit(hass)
    with (
        patch(LOGIN, return_value=_session()),
        pytest.raises(AbortFlow) as raised,
    ):
        await integration_flow.async_step_user(_credentials())
    assert raised.value.reason == "already_configured"


def _flow_without_single_entry_limit(hass: HomeAssistant):
    from custom_components.myfitnesspal.config_flow import MyFitnessPalConfigFlow

    flow = MyFitnessPalConfigFlow()
    flow.hass = hass
    flow.context = {"source": config_entries.SOURCE_USER}
    flow.handler = DOMAIN
    return flow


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


@pytest.mark.parametrize("token", [None, ""])
async def test_reauth_no_refresh_token(hass: HomeAssistant, token):
    entry = _existing_entry(hass)
    before = dict(entry.data)
    result = await _start_reauth(hass, entry)
    with patch(LOGIN, return_value=_session(refresh_token=token)):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _credentials()
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "no_refresh_token"}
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


# known defect: these abort reasons are raised but have no text in either language
@pytest.mark.parametrize("path", ["strings.json", "translations/sv.json"])
def test_abort_reasons_reauth_successful_and_single_instance_allowed_have_no_text(
    path,
):
    abort = _load(path)["config"]["abort"]
    assert "reauth_successful" not in abort
    assert "single_instance_allowed" not in abort
    assert set(abort) == {"already_configured"}
