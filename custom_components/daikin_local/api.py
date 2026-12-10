"""Async client for the Daikin One local REST API."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any

import aiohttp

from .constants import DEFAULT_PORT

TIMEOUT = aiohttp.ClientTimeout(total=10, connect=5)


class DaikinError(Exception):
    """Base error."""


class DaikinConnectionError(DaikinError):
    """Unable to connect."""


class DaikinAPIError(DaikinError):
    """Daikin internal error."""

    def __init__(self, reason: str) -> None:
        """Init with reason."""
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class ThermostatInfo:
    """/query/info response."""

    name: str
    mode: int
    available_modes: tuple[int, ...]
    state: int
    fan: int
    fan_state: int
    temp_units: int
    space_temp: float | None
    heat_setpoint: float | None
    cool_setpoint: float | None
    heat_min: float | None
    heat_max: float | None
    cool_min: float | None
    cool_max: float | None
    setpoint_delta: float
    humidity: int | None
    raw: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)

    @classmethod
    def from_payload(cls, d: dict[str, Any]) -> ThermostatInfo:
        """/query/info decoding."""
        return cls(
            name=d.get("name", "Thermostat"),
            mode=d.get("mode", 0),
            available_modes=tuple(d.get("availableModes") or [0, 1, 2, 3]),
            state=d.get("state", 5),
            fan=d.get("fan", 0),
            fan_state=d.get("fanState", 0),
            temp_units=d.get("tempUnits", 0),
            space_temp=d.get("spaceTemp"),
            heat_setpoint=d.get("heatSetpoint"),
            cool_setpoint=d.get("coolSetpoint"),
            heat_min=d.get("heatSetpointMin"),
            heat_max=d.get("heatSetpointMax"),
            cool_min=d.get("coolSetpointMin"),
            cool_max=d.get("coolSetpointMax"),
            setpoint_delta=d.get("setpointDelta", 2.0),
            humidity=d.get("spaceHum"),
            raw=d,
        )


@dataclass(frozen=True)
class DeviceInfo:
    """/ (root) response."""

    api_ver: int
    type: str
    model: str
    brand: str
    firmware: str

    @classmethod
    def from_payload(cls, d: dict[str, Any]) -> DeviceInfo:
        """/ (root) decoding."""
        return cls(
            api_ver=d.get("api_ver", 1),
            type=d.get("type", "residential"),
            model=d.get("model", "unknown"),
            brand=d.get("brand", "daikin"),
            firmware=d.get("firmware", "unknown"),
        )


class DaikinClient:
    """Network API for a thermostat."""

    def __init__(
        self, session: aiohttp.ClientSession, host: str, port: int = DEFAULT_PORT
    ) -> None:
        """Init client."""
        self._session = session
        self.host = host
        self.port = port
        self._write_lock = asyncio.Lock()

    @property
    def base_url(self) -> str:
        """Base URL (IP:port)."""
        return f"http://{self.host}:{self.port}"

    async def _request(
        self, method: str, path: str, data: dict[str, Any] | None = None
    ) -> dict[str, Any] | None:
        url = f"{self.base_url}{path}"
        try:
            async with self._session.request(
                method, url, data=data, timeout=TIMEOUT
            ) as resp:
                status = resp.status
                raw = await resp.read()
        except (TimeoutError, aiohttp.ClientError) as err:
            msg = f"{method} {path}: {err}"
            raise DaikinConnectionError(msg) from err

        payload: dict[str, Any] | None = None
        if raw.strip():
            try:
                decoded: Any = json.loads(raw)
            except ValueError as err:
                msg = f"{method} {path} returned non-JSON: {raw[:200]!r}"
                raise DaikinConnectionError(msg) from err
            if isinstance(decoded, dict):
                payload = decoded

        if payload is not None and payload.get("error"):
            raise DaikinAPIError(payload.get("reason", "unknown error"))
        if status >= HTTPStatus.BAD_REQUEST:
            msg = f"HTTP {status}"
            raise DaikinAPIError(msg)
        if method == "GET" and payload is None:
            msg = f"{method} {path} returned no JSON object"
            raise DaikinConnectionError(msg)

        return payload

    async def async_get_device(self) -> DeviceInfo:
        """Get device."""
        payload = await self._request("GET", "/")
        if payload is None:
            msg = "GET / returned no JSON object"
            raise DaikinConnectionError(msg)
        return DeviceInfo.from_payload(payload)

    async def async_get_info(self) -> ThermostatInfo:
        """Get /query/info."""
        payload = await self._request("GET", "/query/info")
        if payload is None:
            msg = "GET /query/info returned no JSON object"
            raise DaikinConnectionError(msg)
        return ThermostatInfo.from_payload(payload)

    async def async_control(self, **fields: Any) -> None:
        """Update /control."""
        body: dict[str, Any] = {k: v for k, v in fields.items() if v is not None}
        if not body:
            return
        async with self._write_lock:
            await self._request("POST", "/control", body)

    async def async_settings(self, **fields: Any) -> None:
        """Update /settings."""
        body: dict[str, Any] = {k: v for k, v in fields.items() if v is not None}
        if not body:
            return
        async with self._write_lock:
            await self._request("POST", "/settings", body)
