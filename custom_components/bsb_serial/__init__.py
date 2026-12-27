"""BSB direkt an der seriellen Schnittstelle. Schreibt Raumtemperatur (INF) und wenige Einstellungen (SET)."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import serial
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .bus import Bus
from .const import DEFAULTS, DOMAIN
from .coordinator import BsbCoordinator
from .decoder import Database
from .room import async_setup_room

_LOGGER = logging.getLogger(__name__)
PLATFORMS = ["sensor", "binary_sensor", "climate", "water_heater"]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _runtime(hass: HomeAssistant) -> dict:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    raise HomeAssistantError("BSB seriell ist nicht geladen")


async def _query(bus: Bus, line: float):
    par = bus.db.for_line(line)
    if par is None:
        return None
    return await asyncio.wrap_future(bus.query(par))


async def _scan(hass: HomeAssistant, bus: Bus, start: float, end: float) -> None:
    lines = [n for n in sorted(bus.db.lines) if start <= n <= end and bus.db.for_line(n)]
    target = Path(hass.config.path("bsb_scan.txt"))
    await hass.async_add_executor_job(target.write_text, "", "utf-8")
    _LOGGER.warning("Abfrage von %d Parametern gestartet, Ergebnis in %s", len(lines), target)

    def append(text: str) -> None:
        with target.open("a", encoding="utf-8") as file:
            file.write(text + "\n")

    found, silent = 0, 0
    for index, line in enumerate(lines, 1):
        result = await _query(bus, line)
        if result is None:
            silent += 1
            if silent >= 5 and not found:
                _LOGGER.error("Abfrage abgebrochen: Regler antwortet nicht (Senderichtung prüfen)")
                return
        elif not result[2]:
            found += 1
            await hass.async_add_executor_job(append, result[0])
        if index % 100 == 0:
            _LOGGER.warning("Abfrage: %d/%d, %d Werte", index, len(lines), found)
    _LOGGER.warning("Abfrage fertig: %d Werte in %s", found, target)


def _start_scan(hass: HomeAssistant, entry: ConfigEntry, start: float, end: float) -> None:
    data = entry.runtime_data
    if data["scan"] and not data["scan"].done():
        raise HomeAssistantError("Eine Abfrage läuft bereits")
    data["scan"] = entry.async_create_background_task(
        hass, _scan(hass, data["bus"], start, end), "bsb_serial_scan")


async def async_setup(hass: HomeAssistant, config) -> bool:
    async def query(call: ServiceCall):
        result = await _query(_runtime(hass)["bus"], call.data["parameter"])
        if result is None:
            raise HomeAssistantError("Unbekannter Parameter oder keine Antwort")
        return {"wert": result[1], "telegramm": result[0]}

    async def scan(call: ServiceCall) -> None:
        _runtime(hass)
        entry = hass.config_entries.async_loaded_entries(DOMAIN)[0]
        _start_scan(hass, entry, call.data["start"], call.data["end"])

    async def stop_scan(call: ServiceCall) -> None:
        if task := _runtime(hass)["scan"]:
            task.cancel()

    hass.services.async_register(
        DOMAIN, "query", query, vol.Schema({vol.Required("parameter"): vol.Coerce(float)}),
        supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(
        DOMAIN, "scan", scan, vol.Schema({vol.Optional("start", default=0): vol.Coerce(float),
                                          vol.Optional("end", default=9999): vol.Coerce(float)}))
    hass.services.async_register(DOMAIN, "stop_scan", stop_scan)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    config = {**DEFAULTS, **entry.data, **entry.options}
    db = await hass.async_add_executor_job(
        Database, config["device_family"], config["device_variant"])
    try:
        bus = await hass.async_add_executor_job(Bus, config, db)
    except (serial.SerialException, OSError) as err:
        raise ConfigEntryNotReady(f"{config['port']}: {err}") from err
    coordinator = BsbCoordinator(hass, entry, bus)
    bus.listener = lambda frame: hass.loop.call_soon_threadsafe(coordinator.handle_frame, frame)
    bus.start()
    entry.runtime_data = {"bus": bus, "scan": None, "coordinator": coordinator}
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    async_setup_room(hass, entry, bus, config)

    async def startup() -> None:
        # Geräteidentifikation: 6224-6227
        answered = False
        for line in (6224, 6225, 6226, 6227):
            result = await _query(bus, line)
            if result and not result[2]:
                answered = True
                _LOGGER.warning("Regler %g: %s", line, result[1])
                expected = {6225: config["device_family"], 6226: config["device_variant"]}
                if line in expected and result[1] != str(expected[line]):
                    _LOGGER.warning("Abweichung: konfiguriert ist %s, Regler meldet %s",
                                    expected[line], result[1])
        if not answered:
            _LOGGER.error("Keine Antwort vom Regler. Mitlesen läuft weiter")
        elif config["scan_on_start"]:
            _start_scan(hass, entry, 0, 9999)

    entry.async_create_background_task(hass, startup(), "bsb_serial_startup")
    entry.async_create_background_task(hass, coordinator.async_refresh(), "bsb_serial_refresh")
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    entry.runtime_data["bus"].listener = None
    await hass.async_add_executor_job(entry.runtime_data["bus"].stop)
    return True
