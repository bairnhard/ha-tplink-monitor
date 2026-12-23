"""Sensors for the TP-Link Switch Bandwidth Monitor."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfDataRate
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_IP, CONF_PORT_NAMES, DOMAIN
from .coordinator import TPLinkConfigEntry, TPLinkCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TPLinkConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the sensors for every port the switch reports."""
    coordinator = entry.runtime_data
    names = coordinator.settings.get(CONF_PORT_NAMES) or []
    async_add_entities(
        TplinkPortSensor(
            coordinator, port, names[port - 1].strip() if port <= len(names) else ""
        )
        for port in sorted(coordinator.data)
    )


class TplinkPortSensor(CoordinatorEntity[TPLinkCoordinator], SensorEntity):
    """Estimated bandwidth of one switch port."""

    _attr_device_class = SensorDeviceClass.DATA_RATE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfDataRate.MEGABITS_PER_SECOND
    _attr_suggested_display_precision = 2

    def __init__(
        self, coordinator: TPLinkCoordinator, port: int, port_name: str
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        info = coordinator.system_info
        mac = info["mac_address"]
        self._port = port
        self._port_name = port_name
        self._attr_name = (
            f"Port {port} - {port_name} Bandwidth"
            if port_name
            else f"Port {port} - Bandwidth"
        )
        self._attr_unique_id = f"{mac}_port_{port}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, mac)},
            connections={(CONNECTION_NETWORK_MAC, mac)},
            name="TP-Link Smart Switch",
            manufacturer="TP-Link",
            model=info["device_model"],
            sw_version=info["firmware_version"],
            hw_version=info["hardware_version"],
            configuration_url=f"http://{coordinator.settings[CONF_IP]}",
        )

    @property
    def available(self) -> bool:
        """Return True if the last poll delivered this port."""
        return super().available and self._port in self.coordinator.data

    @property
    def native_value(self) -> float | None:
        """Return the sum of both directions."""
        port = self.coordinator.data[self._port]
        if port["rx_mbps"] is None or port["tx_mbps"] is None:
            return None
        return round(port["rx_mbps"] + port["tx_mbps"], 2)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the raw port statistics."""
        return {**self.coordinator.data[self._port], "port_name": self._port_name}
