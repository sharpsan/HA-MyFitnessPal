"""Shared pieces for the MyFitnessPal platforms."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import DOMAIN
from .coordinator import MyFitnessPalCoordinator

type MyFitnessPalConfigEntry = ConfigEntry[MyFitnessPalCoordinator]


def device_name(coordinator: MyFitnessPalCoordinator) -> str:
    """Name the account's device.

    The first account set up is plain "MyFitnessPal", as it always was; any
    further account carries its title, so the two can be told apart.
    """
    entry = coordinator.entry
    entries = coordinator.hass.config_entries.async_entries(DOMAIN)
    if not entries or entries[0].entry_id == entry.entry_id:
        return "MyFitnessPal"
    return f"MyFitnessPal {entry.title}"


def device_info(coordinator: MyFitnessPalCoordinator) -> DeviceInfo:
    """Return the one device every entity of an account belongs to."""
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.domain_user_id)},
        name=device_name(coordinator),
        manufacturer="MyFitnessPal",
        entry_type=DeviceEntryType.SERVICE,
    )
