"""Async client for the Daikin One local REST API."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any

import aiohttp

from .constants import DEFAULT_PORT

_LOGGER = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=10, connect=5)

# Bytes of a bad response body to include in the log.
PREVIEW_CHARS = 512

# Log a line when a request takes longer than this, as an early flakiness signal.
SLOW_REQUEST_SECONDS = 2.0


def _preview(raw: bytes) -> str:
    """Return a loggable excerpt of a response body."""
    text = raw[:PREVIEW_CHARS].decode("utf-8", "replace").strip()
    if len(raw) > PREVIEW_CHARS:
        return f"{text}... ({len(raw)} bytes)"
    return text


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

    def _log_failure(
        self, method: str, url: str, started: float, err: Exception
    ) -> None:
        """Log a transport failure with its class name and traceback."""
        _LOGGER.debug(
            "%s %s failed after %.3fs: %s",
            method,
            url,
            time.monotonic() - started,
            type(err).__name__,
            exc_info=err,
        )

    def _decode(
        self,
        method: str,
        path: str,
        status: int,
        raw: bytes,
    ) -> dict[str, Any] | None:
        """Turn a response body into a payload dict, logging what arrived."""
        if not raw.strip():
            _LOGGER.debug("%s %s -> HTTP %s, empty body", method, path, status)
            return None

        try:
            decoded: Any = json.loads(raw)
        except ValueError as err:
            _LOGGER.exception(
                "%s %s -> HTTP %s, non-JSON body: %s",
                method,
                path,
                status,
                _preview(raw),
            )
            # A 4xx with an HTML or plain-text body is a rejection by the
            # device, not a transport failure: do not report it as unreachable.
            if status >= HTTPStatus.BAD_REQUEST:
                msg = f"HTTP {status}: {_preview(raw)}"
                raise DaikinAPIError(msg) from err
            msg = f"{method} {path} returned non-JSON: {raw[:PREVIEW_CHARS]!r}"
            raise DaikinConnectionError(msg) from err

        if not isinstance(decoded, dict):
            _LOGGER.error(
                "%s %s -> HTTP %s, expected an object, got %s: %s",
                method,
                path,
                status,
                type(decoded).__name__,
                _preview(raw),
            )
            return None

        payload: dict[str, Any] = decoded

        # Failures are reported in the body and may carry any HTTP status,
        # including 200 OK.
        if payload.get("error"):
            reason = str(payload.get("reason") or "no reason given")
            _LOGGER.error(
                "%s %s -> HTTP %s, API error: %s | body=%s",
                method,
                path,
                status,
                reason,
                _preview(raw),
            )
            raise DaikinAPIError(reason)

        if status >= HTTPStatus.BAD_REQUEST:
            _LOGGER.error("%s %s -> HTTP %s: %s", method, path, status, _preview(raw))
            msg = f"HTTP {status}"
            raise DaikinAPIError(msg)

        _LOGGER.debug("%s %s -> HTTP %s, body=%s", method, path, status, _preview(raw))
        return payload

    async def _request(
        self, method: str, path: str, data: dict[str, Any] | None = None
    ) -> dict[str, Any] | None:
        """Perform one request and decode its body."""
        url = f"{self.base_url}{path}"
        if data is None:
            _LOGGER.debug("%s %s", method, url)
        else:
            _LOGGER.debug("%s %s body=%s", method, url, data)

        started = time.monotonic()
        try:
            async with self._session.request(
                method, url, data=data, timeout=TIMEOUT
            ) as resp:
                status = resp.status
                raw = await resp.read()
        except TimeoutError as err:
            self._log_failure(method, url, started, err)
            elapsed = time.monotonic() - started
            msg = f"{method} {path}: timed out after {elapsed:.1f}s"
            raise DaikinConnectionError(msg) from err
        except aiohttp.ClientError as err:
            self._log_failure(method, url, started, err)
            msg = f"{method} {path}: {type(err).__name__}: {err}"
            raise DaikinConnectionError(msg) from err

        elapsed = time.monotonic() - started
        _LOGGER.debug(
            "%s %s -> HTTP %s, %d bytes in %.3fs",
            method,
            url,
            status,
            len(raw),
            elapsed,
        )
        if elapsed > SLOW_REQUEST_SECONDS:
            _LOGGER.debug("%s %s was slow (%.1fs)", method, url, elapsed)

        payload = self._decode(method, path, status, raw)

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
            _LOGGER.debug("async_control called with no fields, skipping")
            return
        async with self._write_lock:
            await self._request("POST", "/control", body)

    async def async_settings(self, **fields: Any) -> None:
        """Update /settings."""
        body: dict[str, Any] = {k: v for k, v in fields.items() if v is not None}
        if not body:
            _LOGGER.debug("async_settings called with no fields, skipping")
            return
        async with self._write_lock:
            await self._request("POST", "/settings", body)
