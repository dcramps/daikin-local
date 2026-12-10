"""Setpoint delta number for a Daikin thermostat."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import DaikinError
from .constants import DOMAIN, MANUFACTURER
from .coordinator import DaikinConfigEntry, DaikinCoordinator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: DaikinConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Init."""
    async_add_entities([DaikinSetpointDelta(entry.runtime_data, entry)])


class DaikinSetpointDelta(CoordinatorEntity[DaikinCoordinator], NumberEntity):
    """Minimum heat/cool separation."""

    _attr_has_entity_name = True
    _attr_name = "Setpoint delta"
    _attr_icon = "mdi:thermometer-plus"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = 1.0
    _attr_native_max_value = 5.0
    _attr_native_step = 0.5
    _attr_mode = NumberMode.BOX

    def __init__(
        self, coordinator: DaikinCoordinator, entry: DaikinConfigEntry
    ) -> None:
        """Init."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_setpoint_delta"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=MANUFACTURER,
        )

    @property
    def native_value(self) -> float:
        """Current delta."""
        return self.coordinator.data.setpoint_delta

    async def async_set_native_value(self, value: float) -> None:
        """Set delta."""
        try:
            await self.coordinator.client.async_settings(setpointDelta=round(value, 1))
        except DaikinError as err:
            msg = f"Could not set setpoint delta: {err}"
            raise HomeAssistantError(msg) from err
        await self.coordinator.async_request_refresh()
