"""Störungsmelder."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .entity import BsbEntity
from .fault import fault_codes


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = entry.runtime_data["coordinator"]
    if 6700 in coordinator.pars:
        async_add_entities([BsbFault(coordinator, entry.entry_id, "fault")])


class BsbFault(BsbEntity, BinarySensorEntity):
    _attr_name = "Störung"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self):
        codes = fault_codes(self.coordinator.data.get(6700))
        return None if codes is None else bool(codes)
