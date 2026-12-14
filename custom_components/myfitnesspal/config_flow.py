"""Config flow for MyFitnessPal."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from . import client
from .const import (
    CONF_DOMAIN_USER_ID,
    CONF_REFRESH_TOKEN,
    CONF_SLOWER_OVERNIGHT,
    CONF_UPDATE_INTERVAL,
    DOMAIN,
    UPDATE_INTERVAL_CHOICES,
)
from .coordinator import read_options

_LOGGER = logging.getLogger(__name__)


async def _async_login(
    hass: HomeAssistant, username: str, password: str
) -> tuple[str, str]:
    """Sign in and return (domain_user_id, refresh_token).

    The password is passed on for this call only and is never kept.
    """
    return await hass.async_add_executor_job(client.login, username, password)


def _error_for(err: BaseException) -> str:
    """Map a sign-in failure to an error key; log anything unexpected."""
    if isinstance(err, client.MfpRejected):
        return "invalid_auth"
    if isinstance(err, client.MfpThrottled):
        return "throttled"
    if isinstance(err, (client.MfpUnavailable, client.MfpBadReply)):
        # The text is one of the client module's own fixed sentences.
        _LOGGER.warning("Signing in to MyFitnessPal failed: %s", err)
        return "cannot_connect"
    # Only the exception type and traceback are logged, never the credentials.
    _LOGGER.exception("Unexpected error while signing in to MyFitnessPal")
    return "unknown"


class MyFitnessPalConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for MyFitnessPal."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> MyFitnessPalOptionsFlow:
        """Return the options flow."""
        return MyFitnessPalOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Handle the initial setup step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]

            # An account that is already set up is turned away before
            # MyFitnessPal is asked anything.
            typed = username.casefold()
            for entry in self._async_current_entries():
                stored = entry.data.get(CONF_USERNAME)
                if isinstance(stored, str) and stored.casefold() == typed:
                    return self.async_abort(reason="already_configured")

            try:
                domain_user_id, refresh_token = await _async_login(
                    self.hass, username, password
                )
            except Exception as err:  # noqa: BLE001
                errors["base"] = _error_for(err)
            else:
                await self.async_set_unique_id(domain_user_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=username,
                    data={
                        CONF_USERNAME: username,
                        CONF_DOMAIN_USER_ID: domain_user_id,
                        CONF_REFRESH_TOKEN: refresh_token,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: dict[str, Any]):
        """Start reauthentication."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ):
        """Confirm reauthentication credentials."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()

        username = entry.data.get(CONF_USERNAME, entry.title)

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            try:
                domain_user_id, refresh_token = await _async_login(
                    self.hass, username, password
                )
            except Exception as err:  # noqa: BLE001
                errors["base"] = _error_for(err)
            else:
                if domain_user_id != entry.data[CONF_DOMAIN_USER_ID]:
                    errors["base"] = "wrong_account"
                else:
                    return self.async_update_reload_and_abort(
                        entry,
                        data_updates={
                            CONF_USERNAME: username,
                            CONF_REFRESH_TOKEN: refresh_token,
                        },
                    )

        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME, default=username): str,
                vol.Required(CONF_PASSWORD): str,
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=schema, errors=errors
        )


class MyFitnessPalOptionsFlow(config_entries.OptionsFlow):
    """Let the person choose how often MyFitnessPal is asked."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        """Show and save the options."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_UPDATE_INTERVAL: int(user_input[CONF_UPDATE_INTERVAL]),
                    CONF_SLOWER_OVERNIGHT: user_input[CONF_SLOWER_OVERNIGHT],
                }
            )

        minutes, slower = read_options(self.config_entry.options)
        schema = vol.Schema(
            {
                vol.Required(CONF_UPDATE_INTERVAL, default=str(minutes)): (
                    SelectSelector(
                        SelectSelectorConfig(
                            options=[str(m) for m in UPDATE_INTERVAL_CHOICES],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    )
                ),
                vol.Required(CONF_SLOWER_OVERNIGHT, default=slower): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
