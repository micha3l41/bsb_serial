"""Zyklische Abfrage der Sensorwerte und Übernahme mitgelesener Antworten."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import protocol as p
from .bus import Bus

_LOGGER = logging.getLogger(__name__)

LINES = (8700, 8310, 8311, 8314, 8743, 8744, 8773, 8774, 8830, 8831, 8740, 8770, 8000, 8001, 8003, 8005,
         8324, 8326, 8329, 8750, 8336, 8337, 8338, 8339,
         700, 710, 712, 716, 1000, 1010, 1011, 1012, 1600, 1610, 1612, 1614, 6700)


class BsbCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, bus: Bus) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name="bsb_serial",
                         update_interval=timedelta(seconds=60))
        self.bus = bus
        self.pars = {line: par for line in LINES if (par := bus.db.for_line(line))}
        self.data = {}

    async def _async_update_data(self) -> dict:
        answered = False
        for line, par in self.pars.items():
            result = await asyncio.wrap_future(self.bus.query(par))
            if result is None:
                self.data = {**self.data, line: None}
                if not answered:  # nicht alle Parameter in den Timeout laufen lassen
                    raise UpdateFailed("Keine Antwort vom Regler")
            else:
                answered = True
                # direkt übernehmen, damit ein gleichzeitiges Schreiben nicht überschrieben wird
                self.data = {**self.data, line: None if result[2] else result[1]}
        return self.data

    def number(self, line: int) -> float | None:
        """Erste Zahl eines dekodierten Werts ("22.5 °C", "1 - Automatik")."""
        try:
            return float(self.data[line].split()[0])
        except (KeyError, AttributeError, ValueError, IndexError):
            return None

    async def async_write(self, line: int, value: float) -> None:
        """Schreiben, Bestätigung abwarten und zur Kontrolle zurücklesen."""
        try:
            future = self.bus.write(line, value)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        confirmed = await asyncio.wrap_future(future)
        if not confirmed:
            reason = "keine Antwort" if confirmed is None else "abgelehnt (NACK)"
            raise HomeAssistantError(f"Parameter {line}: {reason}")
        result = await asyncio.wrap_future(self.bus.query(self.pars[line]))
        if result is None or result[2]:
            raise HomeAssistantError(f"Parameter {line}: Kontrolle nicht möglich")
        self.data = {**self.data, line: result[1]}
        self.async_update_listeners()
        if self.number(line) != value:
            raise HomeAssistantError(f"Parameter {line}: Regler meldet weiterhin {result[1]}")

    @callback
    def handle_frame(self, frame: bytes) -> None:
        """ANS des Reglers, egal an wen. Der Abfragetakt bleibt dabei unverändert."""
        if (len(frame) < 11 or frame[4] != p.ANS
                or frame[1] & 0x7F != self.bus.config["dest_address"]):
            return
        cmd = int.from_bytes(frame[5:9], "big")
        for line, par in self.pars.items():
            if par["c"] != cmd:
                continue
            value = self.bus.db.describe(frame, par)[2]
            if self.data.get(line) != value:
                self.data = {**self.data, line: value}
                self.async_update_listeners()
