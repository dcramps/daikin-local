"""Climate platform for a Daikin thermostat."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.climate import (
    ATTR_TARGET_TEMP_HIGH,
    ATTR_TARGET_TEMP_LOW,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import DaikinError, ThermostatInfo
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

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

MODEL_NAMES = {
    "oneplus": "One+",
    "onetouch": "One Touch",
}

HA_TO_DAIKIN: dict[HVACMode, int] = {
    HVACMode.OFF: MODE_OFF,
    HVACMode.HEAT: MODE_HEAT,
    HVACMode.COOL: MODE_COOL,
    HVACMode.HEAT_COOL: MODE_AUTO,
    HVACMode.FAN_ONLY: MODE_FAN,
    HVACMode.DRY: MODE_DRY,
}
DAIKIN_TO_HA: dict[int, HVACMode] = {v: k for k, v in HA_TO_DAIKIN.items()}

STATE_TO_ACTION: dict[int, HVACAction] = {
    1: HVACAction.COOLING,
    2: HVACAction.COOLING,  # overcooling to dehumidify
    3: HVACAction.HEATING,
    4: HVACAction.FAN,
    5: HVACAction.IDLE,
    6: HVACAction.IDLE,  # waiting to cool
    7: HVACAction.IDLE,  # waiting to heat
    8: HVACAction.HEATING,  # auxiliary heat
}


def _to_api_celsius(temp_c: float, temp_units: int) -> float:
    if temp_units != 0:  # panel already displays Celsius
        return round(temp_c, 1)
    fahrenheit = temp_c * 9 / 5 + 32
    return round((round(fahrenheit) - 32) * 5 / 9, 2)


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    entry: DaikinConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the climate."""
    coordinator = entry.runtime_data
    async_add_entities([DaikinClimate(coordinator, entry)])


class DaikinClimate(CoordinatorEntity[DaikinCoordinator], ClimateEntity):
    """Thermostat."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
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
        """Init entity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_climate"
        self._last_active_mode: int = MODE_HEAT

        device_model = coordinator.device.model if coordinator.device else None
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=MANUFACTURER,
            model=MODEL_NAMES.get((device_model or "").lower(), device_model),
            sw_version=coordinator.device.firmware if coordinator.device else None,
        )

    @property
    def _data(self) -> ThermostatInfo:
        data: ThermostatInfo = self.coordinator.data
        return data

    @property
    def hvac_mode(self) -> HVACMode:
        """Current HVAC mode."""
        return DAIKIN_TO_HA.get(self._data.mode, HVACMode.OFF)

    @property
    def hvac_modes(self) -> list[HVACMode]:
        """Available modes for thermostat."""
        modes = [
            DAIKIN_TO_HA[m] for m in self._data.available_modes if m in DAIKIN_TO_HA
        ]
        return modes or [HVACMode.OFF, HVACMode.HEAT, HVACMode.COOL]

    @property
    def hvac_action(self) -> HVACAction | None:
        """Current thermostat state."""
        if self._data.mode == MODE_OFF:
            return HVACAction.OFF
        return STATE_TO_ACTION.get(self._data.state, HVACAction.IDLE)

    @property
    def native_current_temperature(self) -> float | None:
        """Current thermostat temperature."""
        return self._data.space_temp

    @property
    def current_humidity(self) -> int | None:
        """Current thermostat humidity."""
        return self._data.humidity

    @property
    def native_target_temperature(self) -> float | None:
        """Current setpoint."""
        if self._data.mode == MODE_HEAT:
            return self._data.heat_setpoint
        if self._data.mode == MODE_COOL:
            return self._data.cool_setpoint
        return None

    @property
    def native_target_temperature_high(self) -> float | None:
        """Current cool setpoint."""
        if self._data.mode == MODE_AUTO:
            return self._data.cool_setpoint
        return None

    @property
    def native_target_temperature_low(self) -> float | None:
        """Current heat setpoint."""
        if self._data.mode == MODE_AUTO:
            return self._data.heat_setpoint
        return None

    @property
    def min_temp(self) -> float:
        """Minimum setpoint allowed."""
        values = [
            v for v in (self._data.heat_min, self._data.cool_min) if v is not None
        ]
        return min(values) if values else 10.0

    @property
    def max_temp(self) -> float:
        """Maximum setpoint allowed."""
        values = [
            v for v in (self._data.heat_max, self._data.cool_max) if v is not None
        ]
        return max(values) if values else 32.0

    @property
    def fan_mode(self) -> str | None:
        """Current fan mode."""
        return FAN_MODES.get(self._data.fan)

    @property
    def fan_modes(self) -> list[str]:
        """Available fan modes."""
        return list(FAN_MODES.values())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Daikin specific attributes."""
        return {
            "equipment_state": self._data.state,
            "fan_running": self._data.fan_state,
            "display_units": "fahrenheit" if self._data.temp_units == 0 else "celsius",
        }

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Change mode (heat/cool/auto/etc)."""
        daikin_mode = HA_TO_DAIKIN.get(hvac_mode)
        if daikin_mode is None:
            msg = f"Unsupported HVAC mode {hvac_mode}"
            raise HomeAssistantError(msg)
        if daikin_mode not in self._data.available_modes:
            msg = f"{hvac_mode} is not available on this thermostat"
            raise HomeAssistantError(msg)
        try:
            await self.coordinator.client.async_control(mode=daikin_mode)
        except DaikinError as err:
            msg = f"Could not set HVAC mode: {err}"
            raise HomeAssistantError(msg) from err

        if daikin_mode != MODE_OFF:
            self._last_active_mode = daikin_mode
        await self.coordinator.async_request_refresh()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Update setpoint."""
        low = kwargs.get(ATTR_TARGET_TEMP_LOW)
        high = kwargs.get(ATTR_TARGET_TEMP_HIGH)
        single = kwargs.get(ATTR_TEMPERATURE)
        units = self._data.temp_units
        payload: dict[str, float] = {}

        if low is not None and high is not None:
            heat = _to_api_celsius(low, units)
            cool = _to_api_celsius(high, units)
            if cool - heat < self._data.setpoint_delta:
                msg = (
                    "Cool setpoint must be at least "
                    f"{self._data.setpoint_delta:g} C above the heat setpoint"
                )
                raise HomeAssistantError(msg)
            payload = {"heatSetpoint": heat, "coolSetpoint": cool}

        elif single is not None:
            value = _to_api_celsius(single, units)
            if self._data.mode == MODE_AUTO:
                msg = "Auto mode needs both a high and a low target temperature"
                raise HomeAssistantError(msg)
            if self._data.mode == MODE_HEAT:
                payload = {"heatSetpoint": value}
            elif self._data.mode == MODE_COOL:
                payload = {"coolSetpoint": value}
            else:
                msg = f"Cannot set a target temperature in {self.hvac_mode} mode"
                raise HomeAssistantError(msg)
        else:
            return

        problems = self._check_limits(payload)
        if problems:
            raise HomeAssistantError("; ".join(problems))

        try:
            await self.coordinator.client.async_control(**payload)
        except DaikinError as err:
            msg = f"Could not set temperature: {err}"
            raise HomeAssistantError(msg) from err
        await self.coordinator.async_request_refresh()

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        """Update fan mode."""
        daikin_fan = FAN_MODES_INV.get(fan_mode)
        if daikin_fan is None:
            msg = f"Unknown fan mode {fan_mode}"
            raise HomeAssistantError(msg)
        try:
            await self.coordinator.client.async_control(fan=daikin_fan)
        except DaikinError as err:
            msg = f"Could not set fan mode: {err}"
            raise HomeAssistantError(msg) from err
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self) -> None:
        """Set last known state."""
        target = (
            self._last_active_mode
            if self._last_active_mode in self._data.available_modes
            else MODE_AUTO
            if MODE_AUTO in self._data.available_modes
            else MODE_HEAT
        )
        await self.async_set_hvac_mode(DAIKIN_TO_HA[target])

    async def async_turn_off(self) -> None:
        """Turn off thermostat."""
        await self.async_set_hvac_mode(HVACMode.OFF)

    def _check_limits(self, payload: dict[str, float]) -> list[str]:
        """Check limits based on /query/info."""
        problems: list[str] = []
        data = self._data
        heat = payload.get("heatSetpoint")
        cool = payload.get("coolSetpoint")

        h_min, h_max = data.heat_min, data.heat_max
        if (
            heat is not None
            and h_min is not None
            and h_max is not None
            and not (h_min <= heat <= h_max)
        ):
            problems.append(f"heat {heat:g} C outside {h_min:g}-{h_max:g} C")

        c_min, c_max = data.cool_min, data.cool_max
        if (
            cool is not None
            and c_min is not None
            and c_max is not None
            and not (c_min <= cool <= c_max)
        ):
            problems.append(f"cool {cool:g} C outside {c_min:g}-{c_max:g} C")

        return problems

    @callback
    def _handle_coordinator_update(self) -> None:
        if self._data.mode != MODE_OFF:
            self._last_active_mode = self._data.mode
        self.async_write_ha_state()
