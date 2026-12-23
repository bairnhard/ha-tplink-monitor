"""Constants for the TP-Link Switch Bandwidth Monitor integration."""

DOMAIN = "tplink_monitor"

CONF_IP = "ip"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_MTU = "mtu"
CONF_PORT_NAMES = "port_names"

DEFAULT_SCAN_INTERVAL = 15  # seconds
MIN_SCAN_INTERVAL = 5  # seconds
DEFAULT_MTU = 1500  # bytes, used to estimate traffic from packet counts
MAX_PORTS = 24
