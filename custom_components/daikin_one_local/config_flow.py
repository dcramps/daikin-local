"""Config flow for a Daikin thermostat."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac

from .api import DaikinClient, DaikinConnectionError, DeviceInfo
from .constants import (
    CONF_SCAN_INTERVAL,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FALLBACK_PORTS,
    MIN_SCAN_INTERVAL,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

_LOGGER = logging.getLogger(__name__)

STEP_USER = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Optional(CONF_PORT): vol.Coerce(int),
    }
)


async def _probe(
    hass: HomeAssistant, host: str, port: int | None
) -> tuple[int, DeviceInfo] | None:
    """Try the given port, or the fallback list, and return the first hit."""
    session = async_get_clientsession(hass)
    for candidate in [port] if port else FALLBACK_PORTS:
        client = DaikinClient(session, host, candidate)
        try:
            return candidate, await client.async_get_device()
        except DaikinConnectionError:
            continue
    return None


class DaikinConfigFlow(ConfigFlow, domain=DOMAIN):
    """Manual/Zeroconf config."""

    VERSION = 1

    _discovered: ZeroconfServiceInfo

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Host/port config."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            result = await _probe(self.hass, host, user_input.get(CONF_PORT))
            if result is None:
                errors["base"] = "cannot_connect"
            else:
                port, device = result
                await self.async_set_unique_id(
                    f"{device.model}_{host}", raise_on_progress=False
                )
                self._abort_if_unique_id_configured(
                    updates={CONF_HOST: host, CONF_PORT: port}
                )
                return self.async_create_entry(
                    title=f"{device.brand.title()} {device.model}",
                    data={CONF_HOST: host, CONF_PORT: port},
                )

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER, errors=errors
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """MDNS for Daikin."""
        props = discovery_info.properties
        if "api_ver" not in props or "model" not in props:
            return self.async_abort(reason="not_daikin")

        mac = props.get("mac")
        unique = format_mac(mac) if mac else discovery_info.hostname
        await self.async_set_unique_id(unique)
        self._abort_if_unique_id_configured(
            updates={
                CONF_HOST: discovery_info.host,
                CONF_PORT: discovery_info.port or DEFAULT_PORT,
            }
        )

        self._discovered = discovery_info
        self.context["title_placeholders"] = {"name": discovery_info.name.split(".")[0]}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm action."""
        if user_input is not None:
            return self.async_create_entry(
                title=self.context["title_placeholders"]["name"],
                data={
                    CONF_HOST: self._discovered.host,
                    CONF_PORT: self._discovered.port or DEFAULT_PORT,
                },
            )
        self._set_confirm_only()
        return self.async_show_form(step_id="zeroconf_confirm")

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,  # noqa: ARG004
    ) -> DaikinOptionsFlow:
        """Options."""
        return DaikinOptionsFlow()


class DaikinOptionsFlow(OptionsFlow):
    """Polling interval."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Init interval."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_SCAN_INTERVAL, default=current): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=MIN_SCAN_INTERVAL, max=600),
                    )
                }
            ),
        )
