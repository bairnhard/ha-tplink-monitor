"""Config flow for the TP-Link Switch Bandwidth Monitor."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_IP,
    CONF_MTU,
    CONF_PASSWORD,
    CONF_PORT_NAMES,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    DEFAULT_MTU,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_PORTS,
    MIN_SCAN_INTERVAL,
)
from .tplink_monitor import (
    SwitchAuthError,
    SwitchBusyError,
    SwitchConnectionError,
    SwitchDataError,
    fetch_port_statistics,
    fetch_system_info,
    normalize_host,
)

_LOGGER = logging.getLogger(__name__)

PORT_FIELDS = [f"port_name_{port}" for port in range(1, MAX_PORTS + 1)]

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

CONNECTION_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_IP): str,
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
    }
)
REAUTH_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
    }
)
# Port names have no default: a default would be filled in again whenever
# the user clears the field, so a name could never be removed.
OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.All(
            int, vol.Range(min=MIN_SCAN_INTERVAL)
        ),
        vol.Required(CONF_MTU, default=DEFAULT_MTU): vol.All(int, vol.Range(min=64)),
        **{vol.Optional(field): str for field in PORT_FIELDS},
    }
)
USER_SCHEMA = CONNECTION_SCHEMA.extend(OPTIONS_SCHEMA.schema)


def _settings_from_input(user_input: dict[str, Any]) -> dict[str, Any]:
    """Convert the form fields into the stored settings."""
    return {
        CONF_SCAN_INTERVAL: user_input[CONF_SCAN_INTERVAL],
        CONF_MTU: user_input[CONF_MTU],
        CONF_PORT_NAMES: [user_input.get(field, "").strip() for field in PORT_FIELDS],
    }


class TPLinkConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle setup, re-authentication and reconfiguration."""

    async def _async_validate(
        self, connection: dict[str, Any]
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Try the connection; return the system info and form errors."""
        args = (
            connection[CONF_IP],
            connection[CONF_USERNAME],
            connection[CONF_PASSWORD],
        )
        try:
            info = await self.hass.async_add_executor_job(fetch_system_info, *args)
            await self.hass.async_add_executor_job(fetch_port_statistics, *args)
        except SwitchAuthError:
            return {}, {"base": "auth_failed"}
        except SwitchBusyError:
            return {}, {"base": "too_many_sessions"}
        except SwitchConnectionError as err:
            _LOGGER.debug("Connection test failed: %s", err)
            return {}, {"base": "cannot_connect"}
        except SwitchDataError as err:
            _LOGGER.warning("Unsupported response from the switch: %s", err)
            return {}, {"base": "unsupported"}
        except Exception:
            _LOGGER.exception("Unexpected error during validation")
            return {}, {"base": "unknown"}
        return info, {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set up a new switch."""
        errors: dict[str, str] = {}
        if user_input is not None:
            connection = {
                CONF_IP: normalize_host(user_input[CONF_IP]),
                CONF_USERNAME: user_input[CONF_USERNAME],
                CONF_PASSWORD: user_input[CONF_PASSWORD],
            }
            info, errors = await self._async_validate(connection)
            if not errors:
                await self.async_set_unique_id(format_mac(info["mac_address"]))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="TP-Link Switch",
                    data={**connection, **_settings_from_input(user_input)},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start when the switch rejects the stored credentials."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for new credentials."""
        return await self._async_update_connection(
            "reauth_confirm", self._get_reauth_entry(), REAUTH_SCHEMA, user_input
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change address or credentials of an existing switch."""
        return await self._async_update_connection(
            "reconfigure", self._get_reconfigure_entry(), CONNECTION_SCHEMA, user_input
        )

    async def _async_update_connection(
        self,
        step_id: str,
        entry: ConfigEntry,
        schema: vol.Schema,
        user_input: dict[str, Any] | None,
    ) -> ConfigFlowResult:
        """Validate and store new connection data for an entry."""
        errors: dict[str, str] = {}
        if user_input is not None:
            connection = {**entry.data, **user_input}
            connection[CONF_IP] = normalize_host(connection[CONF_IP])
            info, errors = await self._async_validate(connection)
            if not errors:
                await self.async_set_unique_id(format_mac(info["mac_address"]))
                if entry.unique_id is not None:
                    self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(entry, data=connection)

        suggested = user_input or {
            CONF_IP: entry.data[CONF_IP],
            CONF_USERNAME: entry.data[CONF_USERNAME],
        }
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> TPLinkOptionsFlowHandler:
        """Return the options flow handler."""
        return TPLinkOptionsFlowHandler()


class TPLinkOptionsFlowHandler(OptionsFlowWithReload):
    """Change polling interval, MTU and port names."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(data=_settings_from_input(user_input))

        current = {**self.config_entry.data, **self.config_entry.options}
        suggested = {
            CONF_SCAN_INTERVAL: current.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            CONF_MTU: current.get(CONF_MTU, DEFAULT_MTU),
            **dict(zip(PORT_FIELDS, current.get(CONF_PORT_NAMES) or [])),
        }
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(OPTIONS_SCHEMA, suggested),
        )
