"""Sensoren."""
from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass)

from .entity import BsbEntity
from .fault import fault_codes, fault_text

MEASURE, TOTAL = SensorStateClass.MEASUREMENT, SensorStateClass.TOTAL_INCREASING


def _temp(line: int, name: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=str(line), name=name, native_unit_of_measurement="°C",
        device_class=SensorDeviceClass.TEMPERATURE, state_class=MEASURE)


def _num(line: int, name: str, unit: str | None, state_class=MEASURE, **kwargs):
    return SensorEntityDescription(
        key=str(line), name=name, native_unit_of_measurement=unit,
        state_class=state_class, **kwargs)


def _text(line: int, name: str) -> SensorEntityDescription:
    return SensorEntityDescription(key=str(line), name=name)


HOURS = {"device_class": SensorDeviceClass.DURATION}
SENSORS = (
    _temp(8700, "Außentemperatur"),
    _temp(8310, "Kesseltemperatur"),
    _temp(8311, "Kesselsollwert"),
    _temp(8314, "Kesselrücklauftemperatur"),
    _temp(8740, "Raumtemperatur HK1"),
    _temp(8770, "Raumtemperatur HK2"),
    _temp(8743, "Vorlauftemperatur HK1"),
    _temp(8744, "Vorlaufsollwert HK1"),
    _temp(8773, "Vorlauftemperatur HK2"),
    _temp(8774, "Vorlaufsollwert HK2"),
    _temp(8830, "Trinkwassertemperatur"),
    _temp(8831, "Trinkwassersollwert"),
    _text(8000, "Status Heizkreis 1"),
    _text(8001, "Status Heizkreis 2"),
    _text(8003, "Status Trinkwasser"),
    _text(8005, "Status Kessel"),
    _num(8324, "Gebläsesollwert", "U/min"),
    _num(8326, "Brennermodulation", "%"),
    _num(8329, "Ionisationsstrom", "µA"),
    _num(8750, "Pumpensollwert", "%"),
    _num(8336, "Betriebsstunden Brenner", "h", TOTAL, **HOURS),
    _num(8337, "Brennerstarts", None, TOTAL),
    _num(8338, "Betriebsstunden Heizbetrieb", "h", TOTAL, **HOURS),
    _num(8339, "Betriebsstunden Trinkwasser", "h", TOTAL, **HOURS),
)


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = entry.runtime_data["coordinator"]
    async_add_entities(BsbSensor(coordinator, entry.entry_id, d)
                       for d in SENSORS if int(d.key) in coordinator.pars)
    if 6700 in coordinator.pars:
        async_add_entities([BsbFaultText(coordinator, entry.entry_id, "fault_text")])


class BsbSensor(BsbEntity, SensorEntity):
    def __init__(self, coordinator, entry_id: str, description) -> None:
        super().__init__(coordinator, entry_id, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        value = self.coordinator.data.get(int(self.entity_description.key))
        if not value:
            return None
        if value.startswith("---"):  # Zahl: kein Wert; Status: nichts zu melden
            return "Keine Meldung" if self.entity_description.state_class is None else None
        if self.entity_description.state_class is None:  # Status: "114 - Text"
            text = value.partition(" - ")[2] or value
            return "Keine Meldung" if text == "---" else text
        try:
            return float(value.split()[0])
        except ValueError:
            return None


class BsbFaultText(BsbEntity, SensorEntity):
    _attr_name = "Störungsmeldung"

    @property
    def native_value(self):
        codes = fault_codes(self.coordinator.data.get(6700))
        if codes is None:
            return None
        return fault_text(self.coordinator.bus.db, codes) if codes else "Keine Störung"
