# TP-Link Switch Bandwidth Monitor (Home Assistant Integration)
A Home Assistant integration to monitor bandwidth usage on TP-Link Easy Smart Switches.

## Features
- One bandwidth sensor per port, with long-term statistics
- Link speed and RX/TX error sensors per port, plus packet counters (disabled by default)
- Link status and packet counters as attributes of each bandwidth sensor
- Optional name for each port
- Setup and all settings in the Home Assistant UI

## Requirements
- Home Assistant 2025.8 or newer
- A switch with a fixed IP address and its web interface enabled

## Installation via HACS
1. Go to **HACS → Custom repositories**
2. Add `https://github.com/bairnhard/ha-tplink-monitor` as an **Integration**
3. Search for **TP-Link Switch Bandwidth Monitor** and install it
4. Restart Home Assistant
5. Add the integration in **Settings → Devices & services**

## Manual installation
1. Copy `custom_components/tplink_monitor/` to `/config/custom_components/`
2. Restart Home Assistant
3. Add the integration in **Settings → Devices & services**

## Supported switches
TP-Link Easy Smart Switches:
- TL-SG1016DE
- TL-SG108E
- TL-SG105E
- TL-SG1024DE

## How the bandwidth is measured
The switch counts packets, not bytes. The integration multiplies the packets
since the last poll by the configured MTU (1500 bytes by default). The result
is an estimate and an upper limit: ports with many small packets show more
bandwidth than they use. Lower the MTU in the options if your average packet
is smaller.

The first value appears after the second poll. After a switch restart the
sensor is `unknown` for one interval.

## Changing the password or IP address
If the switch rejects the stored password, Home Assistant asks for the new one.
To change the address or credentials yourself, open the integration in
**Settings → Devices & services** and choose **Reconfigure**.

## Troubleshooting
- **Login failed:** check the username and password in the web interface of the switch.
- **No free login session:** log out of the web interface and try again.
- **Pages could not be read:** please open an issue with your model, hardware and
  firmware version.

The switch only offers unencrypted HTTP, so the password is sent in plain text
on your network. Do not reuse it elsewhere.

## Dashboard
See [dashboard/README.md](dashboard/README.md) for a table of all ports.
