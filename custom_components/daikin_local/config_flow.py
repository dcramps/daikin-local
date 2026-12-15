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

CONF_BRAND = "brand"
CONF_MODEL = "model"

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
                    updates={
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_MODEL: device.model,
                        CONF_BRAND: device.brand,
                    }
                )
                return self.async_create_entry(
                    title=f"{device.brand.title()} {device.model}",
                    data={
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_MODEL: device.model,
                        CONF_BRAND: device.brand,
                    },
                )

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER, errors=errors
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """MDNS for Daikin."""
        props = discovery_info.properties
        _LOGGER.debug(
            "Zeroconf: host=%s hostname=%s port=%s name=%s props=%s",
            discovery_info.host,
            discovery_info.hostname,
            discovery_info.port,
            discovery_info.name,
            props,
        )
        if "api_ver" not in props or "model" not in props:
            return self.async_abort(reason="not_daikin")

        mac = props.get("mac")
        unique = format_mac(str(mac)) if mac else discovery_info.hostname
        await self.async_set_unique_id(unique, raise_on_progress=False)

        self._abort_if_unique_id_configured(
            updates={
                CONF_HOST: discovery_info.host,
                CONF_PORT: discovery_info.port or DEFAULT_PORT,
            }
        )

        for entry in self._async_current_entries(include_ignore=False):
            if entry.data.get(CONF_HOST) == discovery_info.host:
                _LOGGER.debug(
                    "Zeroconf: host %s already configured", discovery_info.host
                )
                return self.async_abort(reason="already_configured")

        self._discovered = discovery_info
        self.context["title_placeholders"] = {"name": discovery_info.name.split(".")[0]}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm action."""
        name = self.context["title_placeholders"]["name"]
        if user_input is not None:
            return self.async_create_entry(
                title=name,
                data={
                    CONF_HOST: self._discovered.host,
                    CONF_PORT: self._discovered.port or DEFAULT_PORT,
                    CONF_MODEL: str(self._discovered.properties.get("model", "")),
                    CONF_BRAND: str(self._discovered.properties.get("brand", "")),
                },
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={"name": name},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Point the entry at a new address."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            result = await _probe(self.hass, host, user_input.get(CONF_PORT))
            if result is None:
                errors["base"] = "cannot_connect"
            else:
                port, device = result
                expected = entry.data.get(CONF_MODEL)
                if expected and device.model != expected:
                    return self.async_abort(reason="wrong_device")
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_MODEL: device.model,
                        CONF_BRAND: device.brand,
                    },
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(STEP_USER, entry.data),
            errors=errors,
        )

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
