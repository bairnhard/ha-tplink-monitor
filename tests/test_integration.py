"""Tests for setup, polling and the config flows."""

from datetime import timedelta

import pytest
import requests
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_USER, ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.tplink_monitor.const import DOMAIN

from .conftest import IP, MAC

DATA = {
    "ip": IP,
    "username": "admin",
    "password": "old",
    "scan_interval": 15,
    "mtu": 1500,
    "port_names": ["NAS"] + [""] * 23,
}


async def setup_entry(hass, **kwargs):
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, **kwargs)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def sensor(hass, port=1, key=""):
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{MAC}_port_{port}{key}"
    )
    return hass.states.get(entity_id)


async def poll(hass, clock, seconds=15):
    clock.now += seconds
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=clock.now))
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_bandwidth(hass, switch, clock):
    entry = await setup_entry(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.unique_id == MAC.lower()  # added to entries from older versions
    state = sensor(hass)
    assert state.state == "unknown"
    assert state.attributes["unit_of_measurement"] == "Mbit/s"
    assert state.attributes["state_class"] == "measurement"
    assert state.attributes["port_name"] == "NAS"
    assert state.name.endswith("Port 1 - NAS Bandwidth")

    switch.packets[1] = (2250, 2000)  # 1250 packets * 1500 B * 8 / 15 s
    await poll(hass, clock)
    assert float(sensor(hass).state) == 1.0
    assert float(sensor(hass, 2).state) == 0

    # Writing the state again must not change it.
    entity_id = sensor(hass).entity_id
    hass.data["entity_components"]["sensor"].get_entity(
        entity_id
    ).async_write_ha_state()
    assert float(sensor(hass).state) == 1.0


async def test_port_diagnostics(hass, switch, clock):
    switch.errors[1] = (7, 3)  # rx, tx
    await setup_entry(hass)
    link = sensor(hass, 1, "_link_speed")
    assert link.state == "1000M Full"
    assert link.name.endswith("Port 1 - NAS Link Speed")
    assert sensor(hass, 8, "_link_speed").state == "Link Down"
    assert sensor(hass, 1, "_rx_errors").state == "7"
    assert sensor(hass, 1, "_tx_errors").state == "3"
    assert sensor(hass, 1, "_rx_errors").attributes["state_class"] == "total_increasing"

    # The packet counters exist, but the user has to enable them.
    registry = er.async_get(hass)
    for key, disabled in (("rx_errors", False), ("rx_packets", True)):
        entity_id = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{MAC}_port_1_{key}"
        )
        assert registry.async_get(entity_id).disabled is disabled

    switch.links[1] = 5  # the port negotiated down
    switch.links[2] = 9  # a code this integration does not know
    switch.errors[1] = (9, 3)
    await poll(hass, clock)
    assert sensor(hass, 1, "_link_speed").state == "100M Full"
    assert sensor(hass, 2, "_link_speed").state == "unknown"
    assert sensor(hass, 1, "_rx_errors").state == "9"

    switch.fail(exc=requests.ConnectTimeout)
    await poll(hass, clock)
    assert sensor(hass, 1, "_link_speed").state == "unavailable"


async def test_recovers_from_outage_without_spike(hass, switch, clock):
    await setup_entry(hass)
    switch.fail(exc=requests.ConnectTimeout)
    await poll(hass, clock)
    assert sensor(hass).state == "unavailable"
    switch.serve()
    switch.packets[1] = (3500, 2000)  # 2500 packets, but over 30 s
    await poll(hass, clock)
    assert float(sensor(hass).state) == 1.0


async def test_switch_restart(hass, switch, clock):
    switch.packets[1] = (3_000_000_000, 5)
    await setup_entry(hass)
    switch.packets[1] = (10, 10)
    await poll(hass, clock)
    assert sensor(hass).state == "unknown"


async def test_unreachable_at_startup_is_retried(hass, switch):
    switch.fail(exc=requests.ConnectTimeout)
    entry = await setup_entry(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_password_change_starts_reauth(hass, switch, clock):
    entry = await setup_entry(hass)
    switch.login_code = 1
    await poll(hass, clock)
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == SOURCE_REAUTH

    credentials = {"username": "admin", "password": "new"}
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], credentials
    )
    assert result["errors"] == {"base": "auth_failed"}
    switch.login_code = 0
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], credentials
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data == {**DATA, "password": "new"}
    assert entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize(
    ("mac", "reason"),
    [(MAC, "reconfigure_successful"), ("AA:BB:CC:00:00:00", "wrong_device")],
)
async def test_reconfigure(hass, switch, mac, reason):
    entry = await setup_entry(hass)
    switch.mac = mac
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"ip": IP, "username": "admin", "password": "new"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == reason


async def test_user_flow(hass, switch):
    user_input = {
        "ip": f"http://{IP}/",
        "username": "admin",
        "password": "old",
        "port_name_1": "NAS",
    }
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input
    )
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    assert result["data"] == DATA

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data={**DATA, **user_input}
    )
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("code", "error"),
    [(1, "auth_failed"), (4, "too_many_sessions"), (9, "unsupported")],
)
async def test_user_flow_errors(hass, switch, code, error):
    switch.login_code = code
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"ip": IP, "username": "admin", "password": "x"}
    )
    assert result["errors"] == {"base": error}


async def test_options_apply_immediately_and_names_can_be_cleared(hass, switch):
    entry = await setup_entry(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    # The frontend leaves out fields that the user has emptied.
    await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 30, "mtu": 1500, "port_name_2": "TV"}
    )
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval == timedelta(seconds=30)
    assert sensor(hass, 1).attributes["port_name"] == ""
    assert sensor(hass, 2).attributes["port_name"] == "TV"


async def test_unload(hass, switch):
    entry = await setup_entry(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
