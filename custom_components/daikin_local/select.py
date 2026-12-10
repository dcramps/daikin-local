"""Fan circulate select for a Daikin thermostat."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import DaikinError
from .constants import DOMAIN, FAN_CIRCULATE, FAN_CIRCULATE_INV, MANUFACTURER
from .coordinator import DaikinConfigEntry, DaikinCoordinator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: DaikinConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the fan circulate select."""
    async_add_entities([DaikinFanCirculate(entry.runtime_data, entry)])


class DaikinFanCirculate(CoordinatorEntity[DaikinCoordinator], SelectEntity):
    """Circulate setting: off/on/schedule."""

    _attr_has_entity_name = True
    _attr_name = "Fan circulate"
    _attr_icon = "mdi:fan"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self, coordinator: DaikinCoordinator, entry: DaikinConfigEntry
    ) -> None:
        """Init entity."""
        super().__init__(coordinator)
        self._attr_options = list(FAN_CIRCULATE.values())
        self._attr_unique_id = f"{entry.entry_id}_fan_circulate"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=MANUFACTURER,
        )

    @property
    def current_option(self) -> str | None:
        """Current circulate option."""
        return FAN_CIRCULATE.get(self.coordinator.data.fan)

    async def async_select_option(self, option: str) -> None:
        """Set circulate setting."""
        value = FAN_CIRCULATE_INV.get(option)
        if value is None:
            msg = f"Unknown fan circulate option {option}"
            raise HomeAssistantError(msg)
        try:
            await self.coordinator.client.async_control(fan=value)
        except DaikinError as err:
            msg = f"Could not set fan circulate: {err}"
            raise HomeAssistantError(msg) from err
        await self.coordinator.async_request_refresh()
