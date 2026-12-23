"""Client for the web interface of TP-Link Easy Smart switches."""

from __future__ import annotations

import re
from typing import Any

import requests

REQUEST_TIMEOUT = 10

PORT_STATES = {0: "Disabled", 1: "Enabled"}
LINK_STATUS = {
    0: "Link Down",
    1: "Auto",
    2: "10M Half",
    3: "10M Full",
    4: "100M Half",
    5: "100M Full",
    6: "1000M Full",
}

# First value of the "logonInfo" array the switch returns after a login.
_LOGIN_BAD_CREDENTIALS = (1, 2)
_LOGIN_TOO_MANY_SESSIONS = (3, 4)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)


class SwitchError(Exception):
    """Base class for all switch errors."""


class SwitchConnectionError(SwitchError):
    """The switch cannot be reached or answered with an HTTP error."""


class SwitchAuthError(SwitchError):
    """The switch rejected the credentials."""


class SwitchBusyError(SwitchError):
    """The switch has no free login session."""


class SwitchDataError(SwitchError):
    """The switch returned a page that cannot be parsed."""


def normalize_host(value: str) -> str:
    """Reduce a pasted URL such as http://192.168.0.1/ to its host part."""
    host = re.sub(r"^\s*https?://", "", value, flags=re.IGNORECASE)
    return host.split("/", 1)[0].strip()


def fetch_port_statistics(
    ip: str, username: str, password: str
) -> dict[int, dict[str, Any]]:
    """Return the statistics of every port, keyed by port number."""
    return _fetch(
        ip, username, password, "PortStatisticsRpm.htm", parse_port_statistics
    )


def fetch_system_info(ip: str, username: str, password: str) -> dict[str, str]:
    """Return model, MAC address and versions of the switch."""
    return _fetch(ip, username, password, "SystemInfoRpm.htm", parse_system_info)


def _fetch(ip, username, password, page, parser):
    """Log in, load one page and parse it."""
    base_url = f"http://{ip}"
    try:
        with requests.Session() as session:
            # Some hardware revisions (e.g. TL-SG108E V4) answer 401 to
            # requests that do not look like they come from a browser.
            session.headers.update(
                {"User-Agent": _USER_AGENT, "Referer": f"{base_url}/"}
            )
            login = session.post(
                f"{base_url}/logon.cgi",
                data={"logon": "Login", "username": username, "password": password},
                headers={"Origin": base_url},
                timeout=REQUEST_TIMEOUT,
            )
            if login.status_code in (401, 403):
                raise SwitchAuthError(f"Login refused (HTTP {login.status_code})")
            if login.status_code != 200:
                raise SwitchConnectionError(f"Login failed (HTTP {login.status_code})")

            response = session.get(f"{base_url}/{page}", timeout=REQUEST_TIMEOUT)
    except requests.RequestException as err:
        raise SwitchConnectionError(f"Error talking to {ip}: {err}") from err

    try:
        if response.status_code != 200:
            raise SwitchConnectionError(f"{page} returned HTTP {response.status_code}")
        return parser(response.text)
    except SwitchError as err:
        # A failed login is also answered with HTTP 200. The login result is
        # only consulted when the page is unusable, so that firmware with
        # unknown result codes keeps working as long as it delivers data.
        result = _login_result(login.text)
        if result in _LOGIN_BAD_CREDENTIALS:
            raise SwitchAuthError("Wrong username or password") from err
        if result in _LOGIN_TOO_MANY_SESSIONS:
            raise SwitchBusyError("Too many users are logged in") from err
        raise


def _login_result(html: str) -> int | None:
    """Return the login result code, or None if the page has none."""
    match = re.search(r"logonInfo\s*=\s*(?:new\s+Array\s*\(|\[)\s*(\d+)", html)
    return int(match.group(1)) if match else None


def _int_array(html: str, name: str) -> list[int]:
    """Return a JavaScript integer array such as state:[1,1,0]."""
    match = re.search(rf"\b{name}\s*:\s*\[([^\]]*)\]", html)
    if not match:
        raise SwitchDataError(f"'{name}' not found in the port statistics")
    try:
        return [int(value) for value in match.group(1).split(",") if value.strip()]
    except ValueError as err:
        raise SwitchDataError(f"'{name}' contains unexpected values") from err


def parse_port_statistics(html: str) -> dict[int, dict[str, Any]]:
    """Parse PortStatisticsRpm.htm."""
    match = re.search(r"\bmax_port_num\s*=\s*(\d+)", html)
    if not match:
        raise SwitchDataError("'max_port_num' not found in the port statistics")
    port_count = int(match.group(1))

    states = _int_array(html, "state")
    links = _int_array(html, "link_status")
    packets = _int_array(html, "pkts")
    if min(len(states), len(links), len(packets) // 4) < port_count:
        raise SwitchDataError("The port statistics are incomplete")

    ports = {}
    for index in range(port_count):
        tx_good, tx_bad, rx_good, rx_bad = packets[index * 4 : index * 4 + 4]
        ports[index + 1] = {
            "state": PORT_STATES.get(states[index], "Unknown"),
            "link_status": LINK_STATUS.get(links[index], "Unknown"),
            "tx_good": tx_good,
            "tx_bad": tx_bad,
            "rx_good": rx_good,
            "rx_bad": rx_bad,
        }
    return ports


def parse_system_info(html: str) -> dict[str, str]:
    """Parse SystemInfoRpm.htm."""

    def extract(name: str) -> str:
        match = re.search(rf'\b{name}\s*:\s*\[\s*"([^"]+)"\s*\]', html)
        return match.group(1).strip() if match else "Unknown"

    info = {
        "device_model": extract("descriStr"),
        "mac_address": extract("macStr"),
        "firmware_version": extract("firmwareStr"),
        "hardware_version": extract("hardwareStr"),
    }
    if info["mac_address"] == "Unknown":
        raise SwitchDataError("MAC address not found in the system info")
    return info
