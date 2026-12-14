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
    further account is numbered, so the two can be told apart. The number,
    not the sign-in name, because the name ends up in entity IDs that every
    user of this Home Assistant can see.
    """
    entry = coordinator.entry
    entries = coordinator.hass.config_entries.async_entries(DOMAIN)
    for position, other in enumerate(entries):
        if other.entry_id == entry.entry_id and position > 0:
            return f"MyFitnessPal {position + 1}"
    return "MyFitnessPal"


def device_info(coordinator: MyFitnessPalCoordinator) -> DeviceInfo:
    """Return the one device every entity of an account belongs to."""
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.domain_user_id)},
        name=device_name(coordinator),
        manufacturer="MyFitnessPal",
        entry_type=DeviceEntryType.SERVICE,
    )
