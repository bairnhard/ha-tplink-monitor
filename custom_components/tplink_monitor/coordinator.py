"""Data update coordinator for the TP-Link Switch Bandwidth Monitor."""

from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_IP,
    CONF_MTU,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    DEFAULT_MTU,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
)
from .tplink_monitor import (
    SwitchAuthError,
    SwitchError,
    fetch_port_statistics,
    fetch_system_info,
)

_LOGGER = logging.getLogger(__name__)

COUNTER_SIZE = 2**32
# Upper bound for believing that a counter wrapped instead of being reset.
# Gigabit Ethernet carries at most 1.49 million packets per second.
MAX_PACKETS_PER_SECOND = 1_500_000

type TPLinkConfigEntry = ConfigEntry[TPLinkCoordinator]


def packet_rate(previous: int, current: int, seconds: float) -> float | None:
    """Return packets per second, or None if the counter was reset."""
    if seconds <= 0:
        return None
    delta = current - previous
    if delta < 0:
        delta += COUNTER_SIZE
        if not 0 <= delta <= MAX_PACKETS_PER_SECOND * seconds:
            return None
    return delta / seconds


class TPLinkCoordinator(DataUpdateCoordinator[dict[int, dict[str, Any]]]):
    """Poll the switch and derive the bandwidth of each port."""

    config_entry: TPLinkConfigEntry
    system_info: dict[str, str]

    def __init__(self, hass: HomeAssistant, entry: TPLinkConfigEntry) -> None:
        """Initialize the coordinator."""
        self.settings = {**entry.data, **entry.options}
        interval = self.settings.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=max(interval, MIN_SCAN_INTERVAL)),
        )
        self._mtu = self.settings.get(CONF_MTU, DEFAULT_MTU)
        self._last_sample: float | None = None

    async def _async_call(self, func):
        """Run a blocking switch request and translate its errors."""
        try:
            return await self.hass.async_add_executor_job(
                func,
                self.settings[CONF_IP],
                self.settings[CONF_USERNAME],
                self.settings[CONF_PASSWORD],
            )
        except SwitchAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SwitchError as err:
            raise UpdateFailed(str(err)) from err

    async def _async_setup(self) -> None:
        """Load the data that does not change while running."""
        self.system_info = await self._async_call(fetch_system_info)

    async def _async_update_data(self) -> dict[int, dict[str, Any]]:
        """Fetch the port counters and compute the bandwidth since last time."""
        ports = await self._async_call(fetch_port_statistics)
        now = time.monotonic()
        # self.data and _last_sample keep the last successful poll, so the
        # average stays correct after failed or delayed polls.
        previous = self.data or {}
        elapsed = now - self._last_sample if self._last_sample is not None else 0.0
        self._last_sample = now

        for number, port in ports.items():
            for direction in ("rx", "tx"):
                key = f"{direction}_good"
                rate = (
                    packet_rate(previous[number][key], port[key], elapsed)
                    if number in previous
                    else None
                )
                port[f"{direction}_mbps"] = (
                    None if rate is None else round(rate * self._mtu * 8 / 1e6, 2)
                )
        return ports
