"""Ein Thread liest mit und sendet Abfragen nacheinander."""
from __future__ import annotations

import logging
import queue
import random
import threading
import time
from concurrent.futures import Future

import serial

from . import protocol as p
from .const import WRITABLE_ENUM, WRITABLE_TEMP
from .decoder import Database, hexs

_LOGGER = logging.getLogger(__name__)
TIMEOUT, TRIES = 1.5, 3


def open_port(port: str) -> serial.Serial:
    return serial.Serial(port, 4800, bytesize=8, parity=serial.PARITY_ODD, stopbits=1,
                         timeout=0.01, write_timeout=1, exclusive=True)


class Bus(threading.Thread):
    def __init__(self, config: dict, db: Database) -> None:
        super().__init__(name="bsb_serial", daemon=True)
        self.config, self.db = config, db
        self.serial = open_port(config["port"])
        self.parser = p.Parser()
        self.jobs: queue.Queue = queue.Queue()
        self.listener = None  # wird mit jedem gültigen Telegramm aufgerufen
        self.stopping = threading.Event()
        self.job: dict | None = None
        self.last_rx, self.gap = time.monotonic(), 0.07
        self.received, self.frames, self.hinted = 0, 0, False

    def query(self, par: dict) -> Future:
        """Future liefert (Logzeile, Wert) oder None, wenn keine Antwort kam."""
        future: Future = Future()
        self.jobs.put({"par": par, "future": future, "tries": 0, "deadline": 0.0})
        return future

    def send_room_temp(self, line: int, temperature: float) -> Future:
        """Future liefert True (Echo gesehen), False (kein Echo) oder None (abgebrochen)."""
        future: Future = Future()
        par = self.db.for_room_temp(line)
        if par is None:
            future.set_result(None)
        else:
            self.jobs.put({"par": par, "future": future, "tries": 0, "deadline": 0.0,
                           "value": temperature})
        return future

    def write(self, line: int, value: float) -> Future:
        """Future liefert True (ACK), False (NACK/Fehler) oder None (keine Antwort)."""
        par = self.db.for_line(line)
        if par is None or par["f"] & 1:
            raise ValueError(f"Parameter {line} ist nicht schreibbar")
        if line in WRITABLE_TEMP and par["t"] == "VT_TEMP":
            low, high = WRITABLE_TEMP[line]
            if not low <= value <= high:
                raise ValueError(f"{value} °C liegt außerhalb {low}-{high} °C")
            payload = int(value * 64).to_bytes(2, "big")
        elif line in WRITABLE_ENUM and value in dict(par.get("e", [])):
            payload = bytes([int(value)])
        else:
            raise ValueError(f"Wert {value} für Parameter {line} nicht erlaubt")
        future: Future = Future()
        _LOGGER.info("Schreibe %g %s = %g", line, par["d"], value)
        self.jobs.put({"par": par, "future": future, "tries": 0, "deadline": 0.0, "set": payload})
        return future

    def stop(self) -> None:
        self.stopping.set()
        self.join(timeout=3)
        self.serial.close()

    def run(self) -> None:
        while not self.stopping.is_set():
            try:
                self._receive()
                self._send()
            except (serial.SerialException, OSError) as err:
                _LOGGER.error("Serieller Fehler: %s - neuer Versuch in 5 s", err)
                self.serial.close()
                if self.stopping.wait(5):
                    break
                try:
                    self.serial = open_port(self.config["port"])
                except (serial.SerialException, OSError):
                    pass
            except Exception:  # der Thread soll nie still sterben
                _LOGGER.exception("Fehler bei der Telegrammverarbeitung")
        self._finish(None)
        while not self.jobs.empty():
            future = self.jobs.get()["future"]
            if future.set_running_or_notify_cancel():
                future.set_result(None)

    def _receive(self) -> None:
        data = self.serial.read(self.serial.in_waiting or 1)
        now = time.monotonic()
        if data:
            if self.config["invert"]:
                data = p.invert(data)
            self.last_rx = now
            self.received += len(data)
            _LOGGER.debug("RX %s", hexs(data))
            frames = self.parser.feed(data)
        elif now - self.last_rx > 0.05 and self.parser.buf:
            frames = self.parser.timeout()
        else:
            return
        for frame in frames:
            self._handle(frame)
        if not self.hinted and not self.frames and self.received > 100:
            self.hinted = True
            _LOGGER.warning("%d Bytes empfangen, aber kein gültiges Telegramm: Invertierung, "
                            "Port und Verkabelung prüfen", self.received)

    def _handle(self, frame: bytes) -> None:
        self.frames += 1
        job, own = self.job, self.config["own_address"]
        if job and frame == job["frame"]:
            if "value" in job:  # INF bekommt keine Antwort, das Echo ist die Bestätigung
                _LOGGER.info(self.db.describe(frame)[0])
                self._finish(True)
            if "set" in job:
                _LOGGER.info(self.db.describe(frame)[0])
            return  # eigenes Echo
        answer = bool(
            job and len(frame) >= 11 and frame[2] == own
            and frame[1] & 0x7F == self.config["dest_address"]
            and frame[4] in ((p.ACK, p.NACK, p.ERR) if "set" in job else (p.ANS, p.ERR))
            and int.from_bytes(frame[5:9], "big") == job["par"]["c"])
        text, _, value = self.db.describe(frame, job["par"] if answer else None)
        written = answer and "set" in job
        level = logging.INFO if written or self.config["log_telegrams"] else logging.DEBUG
        _LOGGER.log(level, text)
        if self.listener:
            self.listener(frame)
        if answer:
            self._finish(frame[4] == p.ACK if written else (text, value, frame[4] == p.ERR))

    def _send(self) -> None:
        now = time.monotonic()
        if self.job and now < self.job["deadline"]:
            return
        if self.job and self.job["tries"] >= TRIES:
            par = self.job["par"]
            if "value" in self.job:
                _LOGGER.info("%g %s gesendet, aber kein Echo empfangen", par["n"], par["d"])
                self._finish(False)
            else:
                _LOGGER.info("Keine Antwort auf %g %s", par["n"], par["d"])
                self._finish(None)
        if not self.job:
            try:
                job = self.jobs.get_nowait()
            except queue.Empty:
                return
            # Abgebrochene Abfragen überspringen. Ab hier ist kein cancel() mehr möglich.
            if not job["future"].set_running_or_notify_cancel():
                return
            self.job = job
        # Mindestpause auf dem Bus (63-82 ms wie BSB-LAN) abwarten
        if now - self.last_rx < self.gap or self.serial.in_waiting:
            self.job.setdefault("frame", b"")
            self.job["deadline"] = 0.0
            return
        job = self.job
        address = (job["par"]["c"], self.config["own_address"], self.config["dest_address"])
        if "value" in job:
            job["frame"] = p.build_inf(*address, job["value"])
        elif "set" in job:
            job["frame"] = p.build_set(*address, job["set"])
        else:
            job["frame"] = p.build_query(*address)
        wire = p.invert(job["frame"]) if self.config["invert"] else job["frame"]
        _LOGGER.debug("TX %s", hexs(job["frame"]))
        self.serial.write(wire)
        self.serial.flush()
        job["tries"] += 1
        job["deadline"] = time.monotonic() + TIMEOUT
        self.gap = random.uniform(0.063, 0.082)

    def _finish(self, result) -> None:
        job, self.job = self.job, None
        if job:
            job["future"].set_result(result)
