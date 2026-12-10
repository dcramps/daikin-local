"""Sensor platform for a Daikin thermostat."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .constants import DOMAIN, EQUIPMENT_STATES
from .coordinator import DaikinConfigEntry, DaikinCoordinator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

PARALLEL_UPDATES = 0

SPACE_TEMP = SensorEntityDescription(
    key="space_temp",
    translation_key="space_temp",
    device_class=SensorDeviceClass.TEMPERATURE,
    native_unit_of_measurement=UnitOfTemperature.CELSIUS,
    state_class=SensorStateClass.MEASUREMENT,
)

HUMIDITY = SensorEntityDescription(
    key="humidity",
    translation_key="humidity",
    device_class=SensorDeviceClass.HUMIDITY,
    native_unit_of_measurement=PERCENTAGE,
    state_class=SensorStateClass.MEASUREMENT,
)

EQUIPMENT = SensorEntityDescription(
    key="equipment_state",
    translation_key="equipment_state",
    name="State",
    device_class=SensorDeviceClass.ENUM,
    options=list(EQUIPMENT_STATES.values()),
)


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: DaikinConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensor."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        DaikinSensor(coordinator, entry, SPACE_TEMP),
        DaikinSensor(coordinator, entry, EQUIPMENT),
    ]
    if coordinator.data.humidity is not None:
        entities.append(DaikinSensor(coordinator, entry, HUMIDITY))
    async_add_entities(entities)


class DaikinSensor(CoordinatorEntity[DaikinCoordinator], SensorEntity):
    """A thermostat reading."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: DaikinCoordinator,
        entry: DaikinConfigEntry,
        description: SensorEntityDescription,
    ) -> None:
        """Sensor init."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
        }

    @property
    def native_value(self) -> float | int | str | None:
        """Current thermostat value."""
        data = self.coordinator.data
        match self.entity_description.key:
            case "space_temp":
                return data.space_temp
            case "humidity":
                return data.humidity
            case "equipment_state":
                return EQUIPMENT_STATES.get(data.state, "unknown")
        return None
