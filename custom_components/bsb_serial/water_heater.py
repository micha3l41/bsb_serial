"""Trinkwasser: Nennsollwert (1610) und Betriebsart (1600)."""
from __future__ import annotations

from homeassistant.components.water_heater import (
    WaterHeaterEntity, WaterHeaterEntityFeature)
from homeassistant.const import ATTR_TEMPERATURE, STATE_OFF, UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError

from .entity import BsbEntity

MODES = {0: STATE_OFF, 1: "gas", 2: "eco"}  # "gas" = Ein


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = entry.runtime_data["coordinator"]
    if 1600 in coordinator.pars and 1610 in coordinator.pars:
        async_add_entities([BsbWaterHeater(coordinator, entry.entry_id, "water_heater")])


class BsbWaterHeater(BsbEntity, WaterHeaterEntity):
    _attr_name = "Trinkwasser"
    # Ab HA 2026.12 heißen die Attribute native_*; ältere Versionen kennen nur die alten Namen
    _native = "native_" if hasattr(WaterHeaterEntity, "native_current_temperature") else ""

    def _current(self):
        return self.coordinator.number(8830)

    def _setpoint(self):
        return self.coordinator.number(1610)

    if _native:
        _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
        native_current_temperature = property(_current)
        native_target_temperature = property(_setpoint)
    else:
        _attr_temperature_unit = UnitOfTemperature.CELSIUS
        current_temperature = property(_current)
        target_temperature = property(_setpoint)

    _attr_target_temperature_step = 1
    _attr_operation_list = list(MODES.values())
    _attr_supported_features = (WaterHeaterEntityFeature.TARGET_TEMPERATURE
                                | WaterHeaterEntityFeature.OPERATION_MODE)

    @property
    def current_operation(self):
        value = self.coordinator.number(1600)
        return None if value is None else MODES.get(int(value))

    @property
    def min_temp(self):
        return max(self.coordinator.number(1612) or 40, 35)

    @property
    def max_temp(self):
        return min(self.coordinator.number(1614) or 60, 65)

    async def async_set_temperature(self, **kwargs) -> None:
        value = round(kwargs[ATTR_TEMPERATURE])
        if self.coordinator.number(1612) is None or self.coordinator.number(1614) is None:
            raise HomeAssistantError("Grenzwerte noch nicht gelesen")
        if not self.min_temp <= value <= self.max_temp:
            raise HomeAssistantError(f"Erlaubt: {self.min_temp}-{self.max_temp} °C")
        await self.coordinator.async_write(1610, value)

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        value = next(k for k, v in MODES.items() if v == operation_mode)
        await self.coordinator.async_write(1600, value)
