"""MyFitnessPal integration."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import ConfigType

from .const import MIDNIGHT_REFRESH_AT
from .coordinator import MyFitnessPalCoordinator
from .entity import MyFitnessPalConfigEntry
from .websocket import (
    async_attach as async_attach_feed,
)
from .websocket import (
    async_register as async_register_websocket,
)

PLATFORMS = [Platform.SENSOR, Platform.BUTTON]

_FRONTEND_URL = "/myfitnesspal_static"
_FRONTEND_PATH = Path(__file__).parent / "frontend"
_LOADER_URL = f"{_FRONTEND_URL}/ha-myfitnesspal-loader.js?v=0.4.0"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up integration-level frontend resources."""
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                _FRONTEND_URL,
                str(_FRONTEND_PATH),
                cache_headers=False,
            )
        ]
    )
    add_extra_js_url(hass, _LOADER_URL)
    return True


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
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False

    coordinator: MyFitnessPalCoordinator = entry.runtime_data
    await hass.async_add_executor_job(coordinator.close)
    return True
