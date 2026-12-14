"""MyFitnessPal integration."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import DOMAIN, MIDNIGHT_REFRESH_AT
from .coordinator import MyFitnessPalCoordinator
from .entity import MyFitnessPalConfigEntry
from .websocket import (
    async_attach as async_attach_feed,
)
from .websocket import (
    async_register as async_register_websocket,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BUTTON]

_FRONTEND_URL = "/myfitnesspal_static"
_FRONTEND_PATH = Path(__file__).parent / "frontend"
_CARD_FILE = "ha-myfitnesspal-card.js"


def card_url(version: str, stamp: int) -> str:
    """Return the card's address.

    It changes with the integration's version and with the file itself, so a
    browser never keeps an old card after an update.
    """
    return f"{_FRONTEND_URL}/{_CARD_FILE}?v={version}-{stamp:x}"


def _card_stamp() -> int:
    try:
        return int((_FRONTEND_PATH / _CARD_FILE).stat().st_mtime)
    except OSError:
        return 0


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up integration-level frontend resources."""
    try:
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    _FRONTEND_URL,
                    str(_FRONTEND_PATH),
                    cache_headers=False,
                )
            ]
        )
        # The version is written in one place, the manifest.
        integration = await async_get_integration(hass, DOMAIN)
        stamp = await hass.async_add_executor_job(_card_stamp)
        add_extra_js_url(hass, card_url(str(integration.version), stamp))
    except (OSError, RuntimeError, ValueError) as err:
        # The sensors do not depend on the card: carry on without it.
        _LOGGER.error("Could not set up the MyFitnessPal card: %s", type(err).__name__)
    return True


async def async_remove_entry(
    hass: HomeAssistant, entry: MyFitnessPalConfigEntry
) -> None:
    """Forget what was kept for an account that is removed."""
    store = hass.data.get(DOMAIN, {})
    store.get("memory", {}).pop(entry.entry_id, None)
    store.get("feed_subscribers", {}).pop(entry.entry_id, None)
    waits = store.get("paused_until", {})
    for key in (entry.entry_id, f"{entry.entry_id}:water"):
        waits.pop(key, None)


async def async_setup_entry(
    hass: HomeAssistant, entry: MyFitnessPalConfigEntry
) -> bool:
    """Set up MyFitnessPal from a config entry."""
    async_register_websocket(hass)
    coordinator = MyFitnessPalCoordinator(hass, entry)
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await hass.async_add_executor_job(coordinator.close)
        raise

    entry.runtime_data = coordinator

    async def _options_changed(
        hass: HomeAssistant, entry: MyFitnessPalConfigEntry
    ) -> None:
        # No reload and no request: the new interval applies from the next
        # scheduled update.
        coordinator.apply_options()

    async def _midnight(_now) -> None:
        # The normal refresh request, so any wait still applies.
        await coordinator.async_request_refresh()

    entry.async_on_unload(entry.add_update_listener(_options_changed))
    entry.async_on_unload(
        async_track_time_change(
            hass,
            _midnight,
            hour=MIDNIGHT_REFRESH_AT.hour,
            minute=MIDNIGHT_REFRESH_AT.minute,
            second=MIDNIGHT_REFRESH_AT.second,
        )
    )
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        await hass.async_add_executor_job(coordinator.close)
        raise
    async_attach_feed(hass, entry)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: MyFitnessPalConfigEntry
) -> bool:
    """Unload a MyFitnessPal config entry."""
    coordinator: MyFitnessPalCoordinator = entry.runtime_data
    unloaded = False
    try:
        await coordinator.async_wait_idle()
        unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    finally:
        # However the unload fell through, updates carry on.
        if not unloaded:
            coordinator.resume()
    if not unloaded:
        return False

    await hass.async_add_executor_job(coordinator.close)
    return True
