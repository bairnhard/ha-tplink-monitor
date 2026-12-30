"""Fixtures: a simulated switch behind requests-mock."""

import pytest

from custom_components.tplink_monitor import coordinator as coordinator_module

IP = "192.0.2.10"
MAC = "AA:BB:CC:DD:EE:FF"


class FakeSwitch:
    """Serve the three pages the integration uses."""

    def __init__(self, mocker):
        self.mocker = mocker
        self.login_code = 0
        self.mac = MAC
        self.packets = {port: (1000, 2000) for port in range(1, 9)}
        self.errors = {}
        self.links = {1: 6, 2: 5, 3: 4}
        self.serve()

    def serve(self):
        """(Re)register the pages; also ends a simulated outage."""
        self.mocker.post(f"http://{IP}/logon.cgi", text=self._login)
        self.mocker.get(f"http://{IP}/SystemInfoRpm.htm", text=self._info)
        self.mocker.get(f"http://{IP}/PortStatisticsRpm.htm", text=self._stats)

    def fail(self, **kwargs):
        """Make every request fail."""
        self.mocker.post(f"http://{IP}/logon.cgi", **kwargs)

    @property
    def _login_page(self):
        return f"<script>var logonInfo = new Array(\n{self.login_code},\n0,0);</script>"

    def _login(self, request, context):
        if "Mozilla" not in request.headers["User-Agent"] or not all(
            header in request.headers for header in ("Origin", "Referer")
        ):
            context.status_code = 401
        return self._login_page

    def _info(self, request, context):
        if self.login_code:
            return self._login_page
        return f"""<script>
var info_ds = {{
descriStr:[
"TL-SG108E"
],
macStr:[
"{self.mac}"
],
ipStr:["{IP}"],
firmwareStr:["1.0.0 Build 20200101"],
hardwareStr:["TL-SG108E 4.0"]
}};</script>"""

    def _stats(self, request, context):
        if self.login_code:
            return self._login_page
        count = len(self.packets)
        pkts = ",".join(
            f"{tx},{self.errors.get(port, (0, 0))[1]},"
            f"{rx},{self.errors.get(port, (0, 0))[0]}"
            for port, (rx, tx) in self.packets.items()
        )
        links = ",".join(str(self.links.get(port, 0)) for port in self.packets)
        return f"""<script>
var max_port_num = {count};
var port_middle_num = 16;
var all_info = {{
state:[{",".join(["1"] * count)},0,0],
link_status:[{links},0,0],
pkts:[{pkts},0,0]
}};</script>"""


class Clock:
    """Controllable replacement for time.monotonic."""

    now = 1000.0

    def monotonic(self):
        return self.now


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Load the integration from this repository."""


@pytest.fixture
def switch(requests_mock):
    return FakeSwitch(requests_mock)


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(coordinator_module, "time", clock)
    return clock
