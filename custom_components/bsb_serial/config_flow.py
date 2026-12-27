from __future__ import annotations

import serial
import voluptuous as vol
from serial.tools import list_ports

from homeassistant.config_entries import ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .bus import open_port
from .const import DEFAULTS, DOMAIN, ROOM_SENSORS


NUMBERS = {"own_address": 127, "dest_address": 127, "device_family": 255,
           "device_variant": 255, "room_resend_minutes": 1440}


def _schema(values: dict, ports: list[str]) -> vol.Schema:
    def box(maximum: int):
        return selector.NumberSelector(selector.NumberSelectorConfig(
            min=0, max=maximum, step=1, mode=selector.NumberSelectorMode.BOX))

    checks = {"port": selector.SelectSelector(selector.SelectSelectorConfig(
        options=ports, custom_value=True)), "invert": bool,
        **{key: box(maximum) for key, maximum in NUMBERS.items()}, "scan_on_start": bool, "log_telegrams": bool}
    schema = {vol.Required(k, default=values[k]): v for k, v in checks.items()}
    sensor = selector.EntitySelector(selector.EntitySelectorConfig(
        domain="sensor", device_class="temperature"))
    for key in ROOM_SENSORS:  # optional und wieder löschbar
        schema[vol.Optional(key, description={"suggested_value": values.get(key)})] = sensor
    return vol.Schema(schema)


def _clean(user_input: dict) -> dict:
    """Zahlenfelder liefern float; ein geleerter Sensor muss als None gespeichert werden."""
    return {**user_input, **{k: int(user_input[k]) for k in NUMBERS},
            **{k: user_input.get(k) for k in ROOM_SENSORS}}


def _test(port: str) -> None:
    open_port(port).close()


class BsbConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                await self.hass.async_add_executor_job(_test, user_input["port"])
            except (serial.SerialException, OSError):
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(title="BSB Heizung", data=_clean(user_input))
        ports = await self.hass.async_add_executor_job(
            lambda: [port.device for port in list_ports.comports()])
        return self.async_show_form(
            step_id="user", data_schema=_schema(user_input or DEFAULTS, ports), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return BsbOptionsFlow()


class BsbOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=_clean(user_input))
        values = {**DEFAULTS, **self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(step_id="init", data_schema=_schema(values, [values["port"]]))
