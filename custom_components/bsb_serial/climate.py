"""Heizkreise: Komfortsollwert und Betriebsart."""
from __future__ import annotations

from homeassistant.components.climate import (
    PRESET_COMFORT, PRESET_ECO, ClimateEntity, ClimateEntityFeature, HVACMode)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError

from .entity import BsbEntity

# Name, Betriebsart, Komfortsollwert, Untergrenze (Reduziert), Obergrenze, Raumtemperatur
CIRCUITS = (("Heizkreis 1", 700, 710, 712, 716, 8740),
            ("Heizkreis 2", 1000, 1010, 1012, 1011, 8770))
PROTECT, AUTO, REDUCED, COMFORT = 0, 1, 2, 3


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = entry.runtime_data["coordinator"]
    async_add_entities(BsbClimate(coordinator, entry.entry_id, *c) for c in CIRCUITS
                       if c[1] in coordinator.pars and c[2] in coordinator.pars)


class BsbClimate(BsbEntity, ClimateEntity):
    # Ab HA 2026.12 heißen die Attribute native_*; ältere Versionen kennen nur die alten Namen
    _native = "native_" if hasattr(ClimateEntity, "native_current_temperature") else ""

    def _current(self):
        return self.coordinator.number(self._room)

    def _setpoint(self):
        return self.coordinator.number(self._target)

    if _native:
        _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
        native_current_temperature = property(_current)
        native_target_temperature = property(_setpoint)
    else:
        _attr_temperature_unit = UnitOfTemperature.CELSIUS
        current_temperature = property(_current)
        target_temperature = property(_setpoint)

    _attr_target_temperature_step = 0.5
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.AUTO, HVACMode.HEAT]
    _attr_preset_modes = [PRESET_COMFORT, PRESET_ECO]
    _attr_supported_features = (ClimateEntityFeature.TARGET_TEMPERATURE
                                | ClimateEntityFeature.PRESET_MODE)

    def __init__(self, coordinator, entry_id, name, mode, target, low, high, room) -> None:
        super().__init__(coordinator, entry_id, f"climate_{mode}")
        self._attr_name = name
        self._mode, self._target, self._low, self._high, self._room = mode, target, low, high, room

    def _operating(self) -> int | None:
        value = self.coordinator.number(self._mode)
        return None if value is None else int(value)

    @property
    def hvac_mode(self):
        return {PROTECT: HVACMode.OFF, AUTO: HVACMode.AUTO,
                REDUCED: HVACMode.HEAT, COMFORT: HVACMode.HEAT}.get(self._operating())

    @property
    def preset_mode(self):
        return {REDUCED: PRESET_ECO, COMFORT: PRESET_COMFORT}.get(self._operating())

    @property
    def min_temp(self):
        return self.coordinator.number(self._low) or 10

    @property
    def max_temp(self):
        return min(self.coordinator.number(self._high) or 30, 30)

    async def async_set_temperature(self, **kwargs) -> None:
        if (value := kwargs.get(ATTR_TEMPERATURE)) is None:
            return
        if self.coordinator.number(self._low) is None or self.coordinator.number(self._high) is None:
            raise HomeAssistantError("Grenzwerte noch nicht gelesen")
        value = round(value * 2) / 2
        if not self.min_temp <= value <= self.max_temp:
            raise HomeAssistantError(f"Erlaubt: {self.min_temp}-{self.max_temp} °C")
        await self.coordinator.async_write(self._target, value)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        value = {HVACMode.OFF: PROTECT, HVACMode.AUTO: AUTO, HVACMode.HEAT: COMFORT}[hvac_mode]
        await self.coordinator.async_write(self._mode, value)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        value = {PRESET_ECO: REDUCED, PRESET_COMFORT: COMFORT}[preset_mode]
        await self.coordinator.async_write(self._mode, value)
