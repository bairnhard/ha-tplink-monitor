"""Sensors for the TP-Link Switch Bandwidth Monitor."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfDataRate
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_IP, CONF_PORT_NAMES, DOMAIN
from .coordinator import TPLinkConfigEntry, TPLinkCoordinator
from .tplink_monitor import LINK_STATUS


@dataclass(frozen=True, kw_only=True)
class TPLinkPortSensorDescription(SensorEntityDescription):
    """Describes a sensor that shows one value of the port statistics."""

    label: str
    value_fn: Callable[[dict[str, Any]], Any]


def _counter(
    key: str, label: str, source: str, *, enabled: bool
) -> TPLinkPortSensorDescription:
    """Describe a packet counter."""
    return TPLinkPortSensorDescription(
        key=key,
        label=label,
        native_unit_of_measurement="packets",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=enabled,
        value_fn=lambda port: port[source],
    )


PORT_SENSORS = (
    TPLinkPortSensorDescription(
        key="link_speed",
        label="Link Speed",
        device_class=SensorDeviceClass.ENUM,
        options=list(LINK_STATUS.values()),
        # A code that is not in LINK_STATUS is no valid option: show "unknown".
        value_fn=lambda port: (
            port["link_status"] if port["link_status"] in LINK_STATUS.values() else None
        ),
    ),
    _counter("rx_errors", "RX Errors", "rx_bad", enabled=True),
    _counter("tx_errors", "TX Errors", "tx_bad", enabled=True),
    _counter("rx_packets", "RX Packets", "rx_good", enabled=False),
    _counter("tx_packets", "TX Packets", "tx_good", enabled=False),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TPLinkConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the sensors for every port the switch reports."""
    coordinator = entry.runtime_data
    names = coordinator.settings.get(CONF_PORT_NAMES) or []
    entities: list[SensorEntity] = []
    for port in sorted(coordinator.data):
        name = names[port - 1].strip() if port <= len(names) else ""
        entities.append(TplinkPortSensor(coordinator, port, name))
        entities.extend(
            TplinkPortStatisticSensor(coordinator, port, name, description)
            for description in PORT_SENSORS
        )
    async_add_entities(entities)


class TplinkPortEntity(CoordinatorEntity[TPLinkCoordinator], SensorEntity):
    """Base class for the sensors of one switch port."""

    def __init__(
        self, coordinator: TPLinkCoordinator, port: int, port_name: str, label: str
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        info = coordinator.system_info
        mac = info["mac_address"]
        self._port = port
        self._port_name = port_name
        self._attr_name = (
            f"Port {port} - {port_name} {label}"
            if port_name
            else f"Port {port} - {label}"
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


class TplinkPortStatisticSensor(TplinkPortEntity):
    """One value of the port statistics, such as the link speed."""

    entity_description: TPLinkPortSensorDescription

    def __init__(
        self,
        coordinator: TPLinkCoordinator,
        port: int,
        port_name: str,
        description: TPLinkPortSensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, port, port_name, description.label)
        self.entity_description = description
        self._attr_unique_id = f"{self._attr_unique_id}_{description.key}"

    @property
    def native_value(self) -> str | int | None:
        """Return the value from the last poll."""
        return self.entity_description.value_fn(self.coordinator.data[self._port])


class TplinkPortSensor(TplinkPortEntity):
    """Estimated bandwidth of one switch port."""

    _attr_device_class = SensorDeviceClass.DATA_RATE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfDataRate.MEGABITS_PER_SECOND
    _attr_suggested_display_precision = 2

    def __init__(
        self, coordinator: TPLinkCoordinator, port: int, port_name: str
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, port, port_name, "Bandwidth")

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
