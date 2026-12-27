"""BSB-Telegramme, portiert aus BSB-LAN src/BSB/bsb.cpp (4800 Baud, 8O1)."""
from __future__ import annotations

SOF = (0xDC, 0xDE)
QINF, INF, SET, ACK, NACK, QUR, ANS, ERR, QRV = 1, 2, 3, 4, 5, 6, 7, 8, 0x0F
TYPES = {0: "T00", 1: "QINF", 2: "INF", 3: "SET", 4: "ACK", 5: "NACK", 6: "QUR", 7: "ANS",
         8: "ERR", 0x0F: "QRV", 0x10: "ARV", 0x11: "QRE", 0x12: "IQ1", 0x13: "IA1",
         0x14: "IQ2", 0x15: "IA2"}
ADDR = {0x00: "HEIZ", 0x03: "EM1", 0x04: "EM2", 0x06: "RGT1", 0x07: "RGT2", 0x08: "RGT3",
        0x0A: "DSP1", 0x0B: "SRVC", 0x0C: "DSP2", 0x0D: "DSP3", 0x31: "OZW", 0x32: "FUNK",
        0x36: "RC", 0x42: "LAN", 0x7F: "ALL"}


def invert(data: bytes) -> bytes:
    return bytes(b ^ 0xFF for b in data)


def crc16(data: bytes) -> int:
    """CRC16 XModem; über ein vollständiges Telegramm ergibt sich 0."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc


def swap(cmd: int) -> int:
    """Die ersten beiden Bytes der Command-ID tauschen."""
    return ((cmd & 0xFF000000) >> 8) | ((cmd & 0x00FF0000) << 8) | (cmd & 0xFFFF)


def build_query(cmd: int, src: int, dst: int) -> bytes:
    """Nur Abfragen (QUR). Diese Version schreibt bewusst nichts in den Regler."""
    frame = bytes([0xDC, src | 0x80, dst, 11, QUR]) + swap(cmd).to_bytes(4, "big")
    return frame + crc16(frame).to_bytes(2, "big")


ROOM_TEMP = (10000, 10001)


def build_inf(cmd: int, src: int, dst: int, temperature: float) -> bytes:
    """Raumtemperatur als INF, wie BSB-LAN bei FL_SPECIAL_INF: Wert*64, dann 0x00."""
    payload = int(temperature * 64).to_bytes(2, "big", signed=True) + b"\x00"
    frame = bytes([0xDC, src | 0x80, dst, 11 + len(payload), INF]) + swap(cmd).to_bytes(4, "big")
    frame += payload
    return frame + crc16(frame).to_bytes(2, "big")


def build_set(cmd: int, src: int, dst: int, value: bytes) -> bytes:
    """SET wie BSB-LAN: Freigabe-Byte 0x01, dann der Wert. Der Regler antwortet ACK/NACK."""
    payload = b"\x01" + value
    frame = bytes([0xDC, src | 0x80, dst, 11 + len(payload), SET]) + swap(cmd).to_bytes(4, "big")
    frame += payload
    return frame + crc16(frame).to_bytes(2, "big")


class Parser:
    """Zerlegt den (bereits invertierten) Bytestrom in geprüfte Telegramme."""

    def __init__(self) -> None:
        self.buf = bytearray()
        self.errors = 0

    def feed(self, data: bytes) -> list[bytes]:
        self.buf += data
        frames = []
        while self.buf:
            if self.buf[0] not in SOF:
                del self.buf[0]
                continue
            if len(self.buf) < 4:
                break
            length = self.buf[3]
            if not 7 <= length <= 32:
                del self.buf[0]
                continue
            if len(self.buf) < length:
                break
            frame = bytes(self.buf[:length])
            if crc16(frame):
                self.errors += 1
                del self.buf[0]
                continue
            del self.buf[:length]
            frames.append(frame)
        return frames

    def timeout(self) -> list[bytes]:
        """Nach einer Sendepause: unvollständigen Anfang verwerfen und neu suchen."""
        frames = []
        while self.buf:
            del self.buf[0]
            frames += self.feed(b"")
        return frames
