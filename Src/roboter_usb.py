"""Prüft eine USB-Verbindung zur RC2_4A-Firmware."""

from queue import Queue
from secrets import token_hex
from threading import Event
from time import monotonic

import serial


BAUD_RATE = 115200
PROBE_PREFIX = b"RC2_4A? "
REPLY_PREFIX = b"RC2_4A/1 "


def probe(port: serial.Serial, stop: Event, timeout: float) -> bool:
    token = token_hex(8).encode("ascii")
    request = PROBE_PREFIX + token + b"\n"
    expected = REPLY_PREFIX + token
    deadline = monotonic() + timeout
    next_probe = 0.0
    pending = bytearray()
    while not stop.is_set() and monotonic() < deadline:
        now = monotonic()
        if now >= next_probe:
            port.write(request)
            next_probe = now + 0.4
        pending.extend(port.read(port.in_waiting or 1))
        while b"\n" in pending:
            line, _, rest = pending.partition(b"\n")
            pending = rest
            if line.rstrip(b"\r") == expected:
                return True
        if len(pending) > 256:
            pending.clear()
    return False


def monitor_connection(device: str, stop: Event, events: Queue[tuple[str, str]]) -> None:
    try:
        with serial.Serial(device, BAUD_RATE, timeout=0.12, write_timeout=0.5) as port:
            if not probe(port, stop, timeout=5):
                if not stop.is_set():
                    events.put(("error", "Keine Antwort der RC2_4A-Firmware. COM-Port und Firmware prüfen."))
                return
            if stop.is_set():
                return
            events.put(("ready", f"Verbunden mit {device} · Firmware-Protokoll 1"))
            while not stop.wait(1.0):
                if not probe(port, stop, timeout=1.5):
                    if not stop.is_set():
                        events.put(("error", f"Verbindung zu {device} verloren."))
                    return
    except (serial.SerialException, OSError) as error:
        if not stop.is_set():
            events.put(("error", f"USB-Verbindung zu {device} fehlgeschlagen: {error}"))
    finally:
        events.put(("closed", ""))
