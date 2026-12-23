"""Tests for the switch client."""

import pytest
import requests

from custom_components.tplink_monitor.coordinator import packet_rate
from custom_components.tplink_monitor.tplink_monitor import (
    SwitchAuthError,
    SwitchBusyError,
    SwitchConnectionError,
    SwitchDataError,
    fetch_port_statistics,
    fetch_system_info,
    normalize_host,
    parse_port_statistics,
)

from .conftest import IP, MAC


def test_reads_switch(switch):
    ports = fetch_port_statistics(IP, "admin", "x")
    assert len(ports) == 8
    assert ports[1]["rx_good"] == 1000
    assert ports[1]["tx_good"] == 2000
    assert [ports[i]["link_status"] for i in (1, 2, 3, 4)] == [
        "1000M Full",
        "100M Full",
        "100M Half",
        "Link Down",
    ]
    assert fetch_system_info(IP, "admin", "x")["mac_address"] == MAC


@pytest.mark.parametrize(
    ("code", "error"),
    [(1, SwitchAuthError), (3, SwitchBusyError), (9, SwitchDataError)],
)
def test_login_errors(switch, code, error):
    switch.login_code = code
    with pytest.raises(error):
        fetch_port_statistics(IP, "admin", "x")


@pytest.mark.parametrize(
    "kwargs", [{"exc": requests.ConnectTimeout}, {"status_code": 500}]
)
def test_connection_errors(switch, kwargs):
    switch.fail(**kwargs)
    with pytest.raises(SwitchConnectionError):
        fetch_port_statistics(IP, "admin", "x")


def test_multiline_and_incomplete_pages():
    page = "var max_port_num = 1;x={state:[\n1],link_status:[\n6],pkts:[\n1,2,\n3,4]}"
    assert parse_port_statistics(page)[1]["rx_bad"] == 4
    with pytest.raises(SwitchDataError):
        parse_port_statistics(page.replace("num = 1", "num = 2"))


@pytest.mark.parametrize(
    "value", ["192.0.2.10", " http://192.0.2.10/ ", "HTTPS://192.0.2.10/Logon.htm"]
)
def test_normalize_host(value):
    assert normalize_host(value) == "192.0.2.10"


def test_packet_rate():
    assert packet_rate(100, 1600, 15) == 100
    assert packet_rate(2**32 - 500, 1000, 15) == 100  # 32-bit counter wrapped
    assert packet_rate(3_000_000_000, 1000, 15) is None  # switch restarted
