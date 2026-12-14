"""Shared pieces for the MyFitnessPal platforms."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import DOMAIN
from .coordinator import MyFitnessPalCoordinator

type MyFitnessPalConfigEntry = ConfigEntry[MyFitnessPalCoordinator]


def device_info(coordinator: MyFitnessPalCoordinator) -> DeviceInfo:
    """Return the one device every MyFitnessPal entity belongs to."""
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.domain_user_id)},
        name="MyFitnessPal",
        manufacturer="MyFitnessPal",
        entry_type=DeviceEntryType.SERVICE,
    )
