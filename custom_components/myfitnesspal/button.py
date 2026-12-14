"""Refresh button for MyFitnessPal."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MyFitnessPalCoordinator


async def async_setup_entry(
    hass,
    entry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the refresh button."""
    async_add_entities([MyFitnessPalRefreshButton(entry.runtime_data)])


class MyFitnessPalRefreshButton(CoordinatorEntity[MyFitnessPalCoordinator], ButtonEntity):
    """Read the diary and the goals now."""

    _attr_has_entity_name = True
    _attr_translation_key = "refresh"
    _attr_icon = "mdi:refresh"

    def __init__(self, coordinator: MyFitnessPalCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.domain_user_id}_refresh"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.domain_user_id)},
            name="MyFitnessPal",
            manufacturer="MyFitnessPal",
        )

    @property
    def available(self) -> bool:
        """Stay available after a failed update; that is when it is needed."""
        return True

    async def async_press(self) -> None:
        """Refresh now, unless that was done a minute ago or updates wait."""
        await self.coordinator.async_manual_refresh()
