"""Raumtemperatur aus Home-Assistant-Sensoren an den Regler senden."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, UnitOfTemperature
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.util.unit_conversion import TemperatureConverter

from .bus import Bus
from .const import ROOM_SENSORS

_LOGGER = logging.getLogger(__name__)
MINIMUM, MAXIMUM = 5.0, 45.0  # außerhalb (auch 0 bei Sensorfehler): nicht senden


def temperature(state: State | None) -> float | None:
    if state is None:
        return None
    try:
        value = float(state.state)
    except ValueError:  # unknown / unavailable
        return None
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if unit in (UnitOfTemperature.FAHRENHEIT, UnitOfTemperature.KELVIN):
        value = TemperatureConverter.convert(value, unit, UnitOfTemperature.CELSIUS)
    if not MINIMUM <= value <= MAXIMUM:  # filtert auch nan/inf
        _LOGGER.warning("%s: %s °C ist unplausibel und wird nicht gesendet", state.entity_id, value)
        return None
    return value


@callback
def async_setup_room(hass: HomeAssistant, entry: ConfigEntry, bus: Bus, config: dict) -> None:
    last: dict[int, int] = {}  # Parameter -> zuletzt gesendeter Rohwert

    async def send(entity: str, line: int, force: bool = False) -> None:
        value = temperature(hass.states.get(entity))
        if value is None or (not force and last.get(line) == int(value * 64)):
            return
        last[line] = int(value * 64)
        if not await asyncio.wrap_future(bus.send_room_temp(line, value)):
            last.pop(line, None)  # beim nächsten Ereignis erneut versuchen

    # Zwei Sensoren dürfen identisch sein (gleicher Fühler für beide Heizkreise)
    pairs = [(config[key], line) for key, line in ROOM_SENSORS.items() if config.get(key)]
    if not pairs:
        return

    def schedule(entity: str | None = None, force: bool = False) -> None:
        for sensor, line in pairs:
            if entity in (None, sensor):
                entry.async_create_task(hass, send(sensor, line, force), "bsb_serial_room")

    @callback
    def changed(event) -> None:
        schedule(event.data["entity_id"])

    entry.async_on_unload(async_track_state_change_event(
        hass, [sensor for sensor, _ in pairs], changed))
    if minutes := config["room_resend_minutes"]:
        entry.async_on_unload(async_track_time_interval(
            hass, callback(lambda now: schedule(force=True)), timedelta(minutes=minutes)))
    schedule()  # aktuellen Wert einmal beim Start senden
