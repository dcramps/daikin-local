from __future__ import annotations

import logging

from homeassistant.components.climate import (
    ATTR_TARGET_TEMP_HIGH,
    ATTR_TARGET_TEMP_LOW,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import ThermostatInfo
from .constants import (
    DOMAIN,
    FAN_MODES,
    FAN_MODES_INV,
    MANUFACTURER,
    MODE_AUTO,
    MODE_COOL,
    MODE_DRY,
    MODE_FAN,
    MODE_HEAT,
    MODE_OFF,
)
from .coordinator import DaikinConfigEntry, DaikinCoordinator

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

HA_TO_DAIKIN: dict[HVACMode, int] = {
    HVACMode.OFF: MODE_OFF,
    HVACMode.HEAT: MODE_HEAT,
    HVACMode.COOL: MODE_COOL,
    HVACMode.HEAT_COOL: MODE_AUTO,
    HVACMode.FAN_ONLY: MODE_FAN,
    HVACMode.DRY: MODE_DRY,
}
DAIKIN_TO_HA = {v: k for k, v in HA_TO_DAIKIN.items()}

STATE_TO_ACTION: dict[int, HVACAction] = {
    1: HVACAction.COOLING,
    2: HVACAction.COOLING,  # overcooling for dehumidification
    3: HVACAction.HEATING,
    4: HVACAction.FAN,
    5: HVACAction.IDLE,
    6: HVACAction.IDLE,  # waiting to cool
    7: HVACAction.IDLE,  # waiting to heat
    8: HVACAction.HEATING,  # auxiliary heat
}


def _to_celsius_for_api(temp_c: float, temp_units: int) -> float:
    """
    Round trip through the thermostat's display unit.

    Home Assistant hands us Celsius. On a Fahrenheit thermostat the panel
    snaps to whole degrees, so 24.0 C would land as 75.2 F -> 76 F and read
    back as 24.4 C. Rounding in the panel's own unit makes the number you
    set the number you get.
    """
    if temp_units != 0:  # already Celsius
        return round(temp_c, 1)
    fahrenheit = temp_c * 9 / 5 + 32
    return round((round(fahrenheit) - 32) * 5 / 9, 2)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DaikinConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([DaikinClimate(coordinator, entry)])


class DaikinClimate(CoordinatorEntity[DaikinCoordinator], ClimateEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 0.5
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TARGET_TEMPERATURE_RANGE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(
        self, coordinator: DaikinCoordinator, entry: DaikinConfigEntry
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_climate"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=MANUFACTURER,
            model=coordinator.device.model if coordinator.device else None,
            sw_version=coordinator.device.firmware if coordinator.device else None,
            name=entry.title,
        )

    @property
    def _data(self) -> ThermostatInfo:
        return self.coordinator.data

    @property
    def hvac_mode(self) -> HVACMode:
        return DAIKIN_TO_HA.get(self._data.mode, HVACMode.OFF)

    @property
    def hvac_modes(self) -> list[HVACMode]:
        modes = [
            DAIKIN_TO_HA[m] for m in self._data.available_modes if m in DAIKIN_TO_HA
        ]
        return modes or [HVACMode.OFF, HVACMode.HEAT, HVACMode.COOL]

    @property
    def hvac_action(self) -> HVACAction | None:
        if self._data.mode == MODE_OFF:
            return HVACAction.OFF
        return STATE_TO_ACTION.get(self._data.state, HVACAction.IDLE)

    @property
    def current_temperature(self) -> float | None:
        return self._data.space_temp

    @property
    def current_humidity(self) -> int | None:
        return self._data.humidity

    @property
    def target_temperature(self) -> float | None:
        if self._data.mode == MODE_HEAT:
            return self._data.heat_setpoint
        if self._data.mode == MODE_COOL:
            return self._data.cool_setpoint
        return None

    @property
    def target_temperature_high(self) -> float | None:
        if self._data.mode == MODE_AUTO:
            return self._data.cool_setpoint
        return None

    @property
    def target_temperature_low(self) -> float | None:
        if self._data.mode == MODE_AUTO:
            return self._data.heat_setpoint
        return None

    @property
    def min_temp(self) -> float:
        values = [
            v for v in (self._data.heat_min, self._data.cool_min) if v is not None
        ]
        return min(values) if values else 10.0

    @property
    def max_temp(self) -> float:
        values = [
            v for v in (self._data.heat_max, self._data.cool_max) if v is not None
        ]
        return max(values) if values else 32.0

    @property
    def fan_mode(self) -> str | None:
        return FAN_MODES.get(self._data.fan)

    @property
    def fan_modes(self) -> list[str]:
        return list(FAN_MODES.values())

    @property
    def extra_state_attributes(self) -> dict[str, int]:
        # Handy for automations; not exposed as its own entity.
        return {
            "equipment_state": self._data.state,
            "fan_running": self._data.fan_state,
            "display_units": "fahrenheit" if self._data.temp_units == 0 else "celsius",
        }

    # -- commands ----------------------------------------------------------- #

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        daikin_mode = HA_TO_DAIKIN.get(hvac_mode)
        if daikin_mode is None or daikin_mode not in self._data.available_modes:
            raise ValueError(f"{hvac_mode} not supported by this thermostat")
        await self.coordinator.client.async_control(mode=daikin_mode)
        await self.coordinator.async_request_refresh()

    async def async_set_temperature(self, **kwargs) -> None:
        units = self._data.temp_units
        payload: dict[str, float] = {}

        low = kwargs.get(ATTR_TARGET_TEMP_LOW)
        high = kwargs.get(ATTR_TARGET_TEMP_HIGH)
        single = kwargs.get(ATTR_TEMPERATURE)

        if low is not None and high is not None:
            heat = _to_celsius_for_api(low, units)
            cool = _to_celsius_for_api(high, units)
            if cool - heat < self._data.setpoint_delta:
                raise ValueError(
                    f"cool setpoint must be at least "
                    f"{self._data.setpoint_delta} C above heat setpoint"
                )
            payload = {"heatSetpoint": heat, "coolSetpoint": cool}
        elif single is not None:
            key = "heatSetpoint" if self._data.mode == MODE_HEAT else "coolSetpoint"
            payload = {key: _to_celsius_for_api(single, units)}
        else:
            return

        await self.coordinator.client.async_control(**payload)
        await self.coordinator.async_request_refresh()

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        daikin_fan = FAN_MODES_INV.get(fan_mode)
        if daikin_fan is None:
            raise ValueError(f"unknown fan mode {fan_mode}")
        await self.coordinator.client.async_control(fan=daikin_fan)
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self) -> None:
        # Resume whatever mode makes sense for the current setpoints.
        await self.async_set_hvac_mode(
            HVACMode.HEAT_COOL
            if MODE_AUTO in self._data.available_modes
            else HVACMode.HEAT
        )

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()
