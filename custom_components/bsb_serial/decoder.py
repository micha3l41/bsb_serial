"""Dekodierung nach BSB-LAN include/print_telegram.h."""
from __future__ import annotations

import json
from pathlib import Path

from . import protocol as p

RONLY, WONLY, NO_CMD, SPECIAL_INF = 1, 2, 4, 16

# Ein Byte ohne Skalierung
BYTE = {"VT_LITER", "VT_POWER_SHORT", "VT_POWER_SHORT_N", "VT_MONTHS", "VT_MONTHS_N", "VT_DAYS",
        "VT_GRADIENT_SHORT", "VT_HOURS_SHORT", "VT_HOURS_SHORT_N", "VT_MINUTES_SHORT",
        "VT_MINUTES_SHORT_N", "VT_SECONDS_SHORT", "VT_SECONDS_SHORT_N", "VT_PERCENT",
        "VT_PERCENT_NN", "VT_PERCENT1", "VT_BYTE", "VT_BYTE_N"}
SIGNED_BYTE = ("VT_SECONDS_SHORT2", "VT_SECONDS_SHORT4", "VT_SECONDS_SHORT5", "VT_TEMP_SHORT64",
               "VT_TEMP_SHORT5", "VT_TEMP_SHORT5_N", "VT_TEMP_SHORT", "VT_TEMP_PER_MIN",
               "VT_VOLTAGE", "VT_VOLTAGE_N", "VT_SECONDS_SHORT2_N")
UNSIGNED_WORD = ("VT_MONTHS_WORD", "VT_DAYS_WORD", "VT_HOURS_WORD", "VT_MINUTES_WORD",
                 "VT_MINUTES_WORD10", "VT_MSECONDS_WORD", "VT_SECONDS_WORD", "VT_GRADIENT",
                 "VT_UINT")


def hexs(data: bytes) -> str:
    return data.hex(" ").upper()


class Database:
    def __init__(self, family: int, variant: int) -> None:
        raw = json.loads((Path(__file__).parent / "params.json").read_text(encoding="utf-8"))
        self.types, self.family, self.variant = raw["types"], family, variant
        self.lines: dict[float, list[dict]] = {}
        self.cmds: dict[int, list[dict]] = {}
        self.masked: dict[int, list[dict]] = {}
        for par in raw["params"]:
            self.lines.setdefault(par["n"], []).append(par)
            if not par["f"] & NO_CMD:
                self.cmds.setdefault(par["c"], []).append(par)
                self.masked.setdefault(par["c"] & 0xFF00FFFF, []).append(par)

    def _score(self, par: dict) -> int:
        if par["fam"] == self.family:
            return 3 if par["var"] == self.variant else 2 if par["var"] == 255 else 0
        return 1 if par["fam"] == 255 else 0

    def for_line(self, line: float) -> dict | None:
        """Passenden, abfragbaren Eintrag für eine Parameternummer wählen."""
        entries = self.lines.get(line, [])
        blocked = {e["c"] for e in entries if e["f"] & NO_CMD and self._score(e) >= 2}
        usable = [e for e in entries
                  if self._score(e) and not e["f"] & (NO_CMD | WONLY) and e["c"] not in blocked]
        return max(reversed(usable), key=self._score) if usable else None

    def for_room_temp(self, line: int) -> dict | None:
        """Nur schreibbare Raumtemperatur-Parameter 10000/10001."""
        if line not in p.ROOM_TEMP:
            return None
        found = [e for e in self.lines.get(line, [])
                 if self._score(e) and e["f"] & SPECIAL_INF and not e["f"] & NO_CMD]
        return max(found, key=self._score) if found else None

    def for_cmd(self, cmd: int) -> dict | None:
        found = self.cmds.get(cmd) or self.masked.get(cmd & 0xFF00FFFF)
        return max(found, key=self._score) if found else None

    def decode_value(self, par: dict, data: bytes, msg_type: int) -> str:
        """data = Nutzdaten ohne Kopf und CRC (bei normalen Werten: Flag + Wert)."""
        t = par["t"]
        info = self.types.get(t, {})
        op = info.get("operand") or 1
        unit = f" {info['unit']}" if info.get("unit") else ""
        enum = dict(par.get("e", []))
        if par["n"] in (8000, 8001):
            enum.setdefault(25, "Aus")  # fehlt in der Liste; Anzeige am Regler der WBS 22
        raw = f"(roh: {hexs(data)})"
        n = len(data)

        def named(value: int) -> str:
            return f"{value} - {enum.get(value, 'unbekannter Wert')}"

        def number(value: float) -> str:
            return f"{value:.{info.get('precision', 0)}f}{unit}"

        if t == "VT_UNKNOWN":  # wie BSB-LAN: unbekannter Aufbau wird als Hex ausgegeben
            return raw
        if t == "VT_STRING":
            return data.split(b"\0")[0].decode("latin-1") or "-"
        if par["f"] & SPECIAL_INF and msg_type == p.INF and n >= 2:
            return number(int.from_bytes(data[:2], "big", signed=True) / op)
        if t == "VT_CUSTOM_ENUM" and par.get("i") and par["i"][0] < n:
            return named(data[par["i"][0]])
        if t == "VT_CUSTOM_BIT" and par.get("i") and par["i"][0] < n:
            return f"{data[par['i'][0]]:08b}"
        if t == "VT_CUSTOM_BYTE" and len(par.get("i", [])) == 2:
            start, size = par["i"]
            return number(int.from_bytes(data[start:start + size], "big"))
        if t == "VT_TIMEPROG" and n == 12:
            slots = [data[i:i + 4] for i in (0, 4, 8)]
            return " ".join(f"{a:02}:{b:02}-{c:02}:{d:02}" if a < 24 else "##:##-##:##"
                            for a, b, c, d in slots)
        if n < 2:
            return raw
        # SET: 0x00/0x05 = deaktiviert. Sonst: erstes Byte != 0 heißt "kein Wert".
        if msg_type == p.SET:
            if data[0] in (0x00, 0x05):
                return "--- (deaktiviert)"
        elif data[0] and t != "VT_BIT":
            return "---"
        v = data[1:]
        if t in ("VT_DATETIME", "VT_TIME", "VT_YEAR", "VT_DAYMONTH", "VT_VACATIONPROG"):
            if n != 9:
                return raw
            year, month, day, hour, minute, sec = v[0] + 1900, v[1], v[2], v[4], v[5], v[6]
            return {"VT_DATETIME": f"{day:02}.{month:02}.{year} {hour:02}:{minute:02}:{sec:02}",
                    "VT_TIME": f"{hour:02}:{minute:02}:{sec:02}", "VT_YEAR": str(year)
                    }.get(t, f"{day:02}.{month:02}.")
        if t in ("VT_ENUM", "VT_WEEKDAY", "VT_ERRORCODE"):
            return named(int.from_bytes(v, "big")) if n in (2, 3) else raw
        if t in ("VT_BINARY_ENUM", "VT_ONOFF", "VT_YESNO", "VT_CLOSEDOPEN", "VT_VOLTAGEONOFF"):
            return named(v[0] & 1) if n == 2 else raw
        if t == "VT_BIT":
            bits = data[-1]
            # Schlüssel: hohes Byte = erwarteter Wert, niedriges Byte = Maske
            names = [text for key, text in enum.items() if bits & (key & 0xFF) == key >> 8]
            return f"{bits:08b} {', '.join(names)}".strip()
        if t == "VT_LPBADDR" and n == 2:
            return f"{v[0] >> 4:02}.{(v[0] & 15) + 1:02}"
        if t.startswith("VT_HOUR_MINUTES") and n == 3:
            return f"{v[0]:02}:{v[1]:02}"
        if t in BYTE:
            return number(v[0]) if n == 2 else raw
        if n not in (2, 3, 5):
            return raw
        base = t.removesuffix("_N")
        signed = t in SIGNED_BYTE if n == 2 else not (n == 3 and base in UNSIGNED_WORD)
        value = int.from_bytes(v, "big", signed=signed)
        return number(value * op if t.startswith("VT_SINT") and t != "VT_SINT1000" else value / op)

    def describe(self, frame: bytes, par: dict | None = None) -> tuple[str, dict | None, str]:
        """Liefert (Logzeile, Parameter, Wert)."""
        src, dst = frame[1] & 0x7F, frame[2]
        head = f"{p.ADDR.get(src, f'{src:02X}')}->{p.ADDR.get(dst, f'{dst:02X}')}"
        if len(frame) < 11:
            return f"{head} {p.TYPES.get(frame[4], frame[4])} [{hexs(frame)}]", None, ""
        msg_type, cmd, data = frame[4], int.from_bytes(frame[5:9], "big"), frame[9:-2]
        head += f" {p.TYPES.get(msg_type, f'{msg_type:02X}')}"
        if msg_type in (p.QUR, p.SET, p.QRV, p.QINF) or (msg_type == p.INF and dst != 0x7F):
            cmd = p.swap(cmd)
        if par is None:
            par = self.for_cmd(cmd)
            if par is None and msg_type == p.INF:
                par = self.for_cmd(p.swap(cmd))
        if par is None:
            value = hexs(data)
            label = f"unbekannt 0x{cmd:08X}"
        else:
            label = f"{par['n']:g} {par['d']}"
            if msg_type == p.ERR:
                value = f"Fehler {data[0] if data else '?'}" + (" (nicht unterstützt)" if data[:1] == b"\x07" else "")
            elif not data:
                value = ""
            else:
                try:
                    value = self.decode_value(par, data, msg_type)
                except (IndexError, ValueError, ZeroDivisionError):
                    value = f"(roh: {hexs(data)})"
        text = f"{head} {label}" + (f": {value}" if value else "")
        return f"{text}  [{hexs(frame)}]", par, value
