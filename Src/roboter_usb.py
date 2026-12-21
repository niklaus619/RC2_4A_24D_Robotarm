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
COMMAND_INTERVAL = .06
STATUS_INTERVAL = .08
JOB_STATUS_INTERVAL = .20
STATUS_TIMEOUT = .12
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


def probe_view(port: serial.Serial, view: str) -> Snapshot | None:
    port.write(f"{view} 0\n".encode("ascii"))
    response = port.read_until(b"\n", size=256)
    return parse_snapshot(response, 0) if response.endswith(b"\n") else None


def monitor_manual(port: serial.Serial, stop: Event, events: Queue, link: ManualLink, view: str) -> bool:
    next_command = next_status = 0.0
    slot = 0
    job_motion = False
    request_id = None
    pending: tuple[int, int | None, float] | None = None
    response = bytearray()
    original_timeout = port.timeout
    port.timeout = 0
    try:
        while not stop.is_set():
            now = monotonic()
            if now >= next_command:
                slot, command, command_id = link.take()
                port.write(command)
                next_command = now + COMMAND_INTERVAL
                if command_id != request_id:
                    next_status = now
                request_id = command_id
                job_motion = command.startswith((b"RC2_HOMESTAGED ", b"RC2_MOVEALL ", b"RC2_PATH ", b"RC2_KEEP "))
            if pending is not None:
                status_slot, status_request_id, deadline = pending
                response.extend(port.read(256))
                if b"\n" in response:
                    snapshot = parse_snapshot(response.partition(b"\n")[0], status_slot)
                    if snapshot is None:
                        return False
                    link.report_path_progress(snapshot)
                    events.put(("snapshot", replace(snapshot, request_id=status_request_id)))
                    response.clear()
                    pending = None
                elif now >= deadline or len(response) >= 256:
                    return False
            if pending is None and now >= next_status:
                status_slot = slot
                if slot == FIFTH_DRIVER_INDEX and view in ("RC2_VIEW", "RC2_VIEW2", "RC2_VIEW3", "RC2_VIEW4"):
                    status_slot = 0
                port.write(f"{view} {status_slot}\n".encode("ascii"))
                # Die Antwort gehört zu dem Befehl vor dieser Abfrage.
                pending = status_slot, request_id, monotonic() + STATUS_TIMEOUT
                next_status = now + (JOB_STATUS_INTERVAL if job_motion else STATUS_INTERVAL)
            stop.wait(.005)
        return True
    finally:
        port.timeout = original_timeout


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
                for view in ("RC2_VIEWC", "RC2_VIEWB", "RC2_VIEWA", "RC2_VIEW9", "RC2_VIEW8", "RC2_VIEW7", "RC2_VIEW6",
                             "RC2_VIEW5", "RC2_VIEW4", "RC2_VIEW3", "RC2_VIEW2", "RC2_VIEW"):
                    if stop.is_set():
                        return
                    snapshot = probe_view(port, view)
                    if snapshot is not None:
                        break
                if snapshot is not None:
                    try:
                        while snapshot is not None and not stop.is_set():
                            events.put(("snapshot", snapshot))
                            if monitor_manual(port, stop, events, manual, view) or stop.is_set():
                                break
                            manual.stop()
                            port.write(b"RC2_STOP\n")
                            events.put(("motion_interrupted", "Statusantwort unterbrochen. Fahrt abgebrochen."))
                            port.reset_input_buffer()
                            snapshot = probe_view(port, view)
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
