"""Öffnet die USB-Verbindung zur Hersteller- oder RC2_4A-Firmware."""

from dataclasses import replace
from queue import Queue
from secrets import token_hex
from threading import Event
from time import monotonic

import serial

from achsprofil import FIFTH_DRIVER_INDEX, INPUT_PINS
from manuell_link import ManualLink, Snapshot, parse_snapshot

BAUD_RATE = 115200
MEGA_BOOT_DELAY = 1.5
PROBE_PREFIX = b"RC2_4A? "
REPLY_PREFIX = b"RC2_4A/1 "
FACTORY_BANNER = b"INFO: Connected, please calibrate the mechanical coordinates!"


def listen_to_factory(port: serial.Serial, device: str, stop: Event, events: Queue[tuple[str, str]]) -> None:
    events.put(("ready", f"{device} geöffnet · Warte auf die Startmeldung der Hersteller-Firmware"))
    received = b""
    verified = False
    while not stop.is_set():
        chunk = port.read(min(port.in_waiting or 1, 256))
        if not verified:
            received += chunk
            if FACTORY_BANNER in received:
                verified = True
                events.put(("ready", f"Verbunden mit {device} · Hersteller-Firmware meldet Kalibrierbedarf"))
            received = received[-(len(FACTORY_BANNER) - 1):]


def query(
    port: serial.Serial, stop: Event, timeout: float, *, inputs: bool = False
) -> bytes | None:
    token = token_hex(8).encode("ascii")
    request = (b"RC2_IO? " if inputs else PROBE_PREFIX) + token + b"\n"
    expected = (b"RC2_IO/1 " if inputs else REPLY_PREFIX) + token
    deadline = monotonic() + timeout
    next_probe = 0.0
    pending = bytearray()
    while not stop.is_set() and monotonic() < deadline:
        now = monotonic()
        if now >= next_probe:
            port.write(request)
            next_probe = now + 0.4
        pending.extend(port.read(min(port.in_waiting or 1, 256)))
        while b"\n" in pending:
            line, _, rest = pending.partition(b"\n")
            pending = rest
            line = line.rstrip(b"\r")
            if not inputs and line == expected:
                return b""
            if inputs and line.startswith(expected + b" "):
                levels = line[len(expected) + 1:]
                if len(levels) == len(INPUT_PINS) and all(level in b"01" for level in levels):
                    return bytes(levels)
        if len(pending) > 256:
            pending.clear()
    return None


def probe(port: serial.Serial, stop: Event, timeout: float) -> bool:
    return query(port, stop, timeout) is not None


def read_manual(port: serial.Serial, link: ManualLink, view: str, *, commands: bool) -> Snapshot | None:
    slot, request, request_id = link.take()
    if slot == FIFTH_DRIVER_INDEX and view not in (
        "RC2_VIEW5", "RC2_VIEW6", "RC2_VIEW7", "RC2_VIEW8", "RC2_VIEW9", "RC2_VIEWA"
    ):
        slot = 0
    port.write((request if commands else b"") + f"{view} {slot}\n".encode("ascii"))
    response = port.read_until(b"\n", size=256)
    snapshot = parse_snapshot(response, slot) if response.endswith(b"\n") else None
    if snapshot is not None and commands and request_id is not None:
        # Die Statusabfrage folgt dem Fahrbefehl im selben seriellen Datenstrom.
        return replace(snapshot, request_id=request_id)
    return snapshot


def monitor_connection(
    device: str, stop: Event, events: Queue[tuple[str, str | Snapshot]], *,
    factory: bool = True, manual: ManualLink | None = None,
) -> None:
    try:
        port = serial.Serial(baudrate=BAUD_RATE, timeout=0.12, write_timeout=0.5)
        port.port = device
        if not factory:
            port.dtr = False
            port.rts = False
        with port:
            if factory:
                listen_to_factory(port, device, stop, events)
                return
            # Die Pause deckt auch Reset-Impulse ab, die der USB-Treiber
            # beim Öffnen trotz inaktiver Steuersignale auslösen kann.
            if stop.wait(MEGA_BOOT_DELAY):
                return
            if not probe(port, stop, timeout=5):
                if not stop.is_set():
                    events.put(("error", "Keine Antwort der RC2_4A-Firmware. COM-Port und Firmware prüfen."))
                return
            if stop.is_set():
                return
            events.put(("ready", f"Verbunden mit {device} · RC2-Steuerkanal aktiv"))
            if manual is not None:
                for view in ("RC2_VIEWA", "RC2_VIEW9", "RC2_VIEW8", "RC2_VIEW7", "RC2_VIEW6", "RC2_VIEW5", "RC2_VIEW4", "RC2_VIEW3", "RC2_VIEW2", "RC2_VIEW"):
                    if stop.is_set():
                        return
                    snapshot = read_manual(port, manual, view, commands=False)
                    if snapshot is not None:
                        break
                if snapshot is not None:
                    try:
                        while snapshot is not None and not stop.is_set():
                            events.put(("snapshot", snapshot))
                            if stop.wait(.08):
                                break
                            snapshot = read_manual(port, manual, view, commands=True)
                            if snapshot is None and not stop.is_set():
                                manual.stop()
                                port.write(b"RC2_STOP\n")
                                events.put(("motion_interrupted", "Statusantwort unterbrochen. Fahrt abgebrochen."))
                                port.reset_input_buffer()
                                snapshot = read_manual(port, manual, view, commands=False)
                        if not stop.is_set():
                            events.put(("error", f"Live-Verbindung zu {device} unterbrochen."))
                    finally:
                        port.write(b"RC2_STOP\n")
                    return
            while not stop.wait(0.25):
                levels = query(port, stop, 0.55, inputs=True)
                if levels is not None:
                    events.put(("inputs", levels.decode("ascii")))
                    continue
                events.put(("inputs", ""))
                if not stop.is_set() and not probe(port, stop, timeout=1.5):
                    if not stop.is_set():
                        events.put(("error", f"Verbindung zu {device} verloren."))
                    return
    except (serial.SerialException, OSError) as error:
        if not stop.is_set():
            events.put(("error", f"USB-Verbindung zu {device} fehlgeschlagen: {error}"))
    finally:
        events.put(("closed", ""))
