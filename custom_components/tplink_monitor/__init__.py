"""TP-Link Switch Bandwidth Monitor integration."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import format_mac

from .const import DOMAIN
from .coordinator import TPLinkConfigEntry, TPLinkCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: TPLinkConfigEntry) -> bool:
    """Set up a switch from a config entry."""
    coordinator = TPLinkCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    # Entries created before 1.1.0 have no unique ID.
    if entry.unique_id is None:
        unique_id = format_mac(coordinator.system_info["mac_address"])
        if not hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, unique_id):
            hass.config_entries.async_update_entry(entry, unique_id=unique_id)

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TPLinkConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
