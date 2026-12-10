from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
    UpdateFailedUnreachable,
)

from .api import (
    DaikinAPIError,
    DaikinClient,
    DaikinConnectionError,
    DeviceInfo,
    ThermostatInfo,
)
from .constants import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

type DaikinConfigEntry = ConfigEntry[DaikinCoordinator]


class DaikinCoordinator(DataUpdateCoordinator[ThermostatInfo]):
    config_entry: DaikinConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: DaikinConfigEntry, client: DaikinClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
            # ThermostatInfo is a frozen dataclass, so unchanged polls are
            # cheap: no state writes, no listener callbacks.
            always_update=False,
        )
        self.client = client
        self.device: DeviceInfo | None = None

    async def _async_setup(self) -> None:
        self.device = await self.client.async_get_device()

    async def _async_update_data(self) -> ThermostatInfo:
        try:
            return await self.client.async_get_info()
        except DaikinConnectionError as err:
            # Device asleep / rebooting / dropped off Wi-Fi: logged at info,
            # entities go unavailable, retried next interval.
            raise UpdateFailedUnreachable(
                translation_domain=DOMAIN,
                translation_key="unreachable",
                translation_placeholders={"error": str(err)},
            ) from err
        except DaikinAPIError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_error",
                translation_placeholders={"error": str(err)},
            ) from err
