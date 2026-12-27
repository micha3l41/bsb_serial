"""Aktuelle Störung aus Parameter 6700.

Aufbau nach Kommentar in BSB-LAN (Command 0x053D009A): 12 Byte, Fehlercode in Byte 0-1 und 6-7.
"""


def fault_codes(value: str | None) -> list[int] | None:
    if not value or not value.startswith("(roh: "):
        return None
    try:
        data = bytes.fromhex(value[6:-1])
    except ValueError:
        return None
    if len(data) != 12:
        return None
    return [code for i in (0, 6) if (code := int.from_bytes(data[i:i + 2], "big"))]


def fault_text(database, codes: list[int]) -> str:
    par = database.for_line(6801)
    names = dict(par.get("e", [])) if par else {}
    return "; ".join(f"{c} - {names.get(c, 'unbekannter Fehler')}" for c in codes)[:255]
