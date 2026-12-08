"""Zustand für den seriellen Handbetrieb und die Totmann-Verlängerung."""

from dataclasses import dataclass
from secrets import randbelow
from threading import Lock
from time import monotonic

from achsprofil import INPUT_PINS


@dataclass(frozen=True)
class Measurements:
    voltage_mv: int | None
    temperatures_centi: tuple[int | None, ...]


def parse_measurements(tokens: list[str]) -> Measurements | None:
    if len(tokens) != 6:
        return None

    def reading(token: str, minimum: int, maximum: int) -> int | None:
        try:
            value = int(token)
        except ValueError:
            return None
        return value if minimum <= value <= maximum else None

    return Measurements(
        reading(tokens[0], 0, 36000),
        tuple(reading(token, -4000, 12500) for token in tokens[1:]),
    )


@dataclass(frozen=True)
class Snapshot:
    slot: int
    steps: int
    reference: int
    status: str
    inputs: str
    outputs: str
    drives_enabled: bool | None = None
    safe_drive_group: bool = False
    supports_manual_zero: bool = False
    request_id: int | None = None
    fifth_enabled: bool | None = None
    supports_switch_zero: bool = False
    supports_ramps: bool = False
    measurements: Measurements | None = None


def parse_snapshot(line: bytes, slot: int) -> Snapshot | None:
    try:
        prefix, reported_slot, steps, reference, status, inputs, outputs, *drive_state = line.decode("ascii").split()
        if int(reported_slot) != slot:
            return None
        if len(inputs) != len(INPUT_PINS) or len(outputs) != 3 or set(inputs + outputs) - {"0", "1"}:
            return None
        safe_drive_group = False
        fifth_enabled = None
        measurements = None
        if prefix == "RC2_VIEW/8":
            measurements = parse_measurements(drive_state[1:])
            drive_state = drive_state[:1]
        fifth_supported = prefix in ("RC2_VIEW/5", "RC2_VIEW/6", "RC2_VIEW/7", "RC2_VIEW/8")
        if (prefix in ("RC2_VIEW/3", "RC2_VIEW/4") or fifth_supported) and drive_state in (["0"], ["1"], ["2"]):
            enabled = drive_state[0] != "0"
            safe_drive_group = fifth_supported or drive_state[0] != "2"
            if fifth_supported:
                fifth_enabled = drive_state[0] == "2"
        elif prefix == "RC2_VIEW/2" and drive_state in (["0"], ["1"]):
            enabled = drive_state[0] == "1"
        elif prefix == "RC2_VIEW/1" and not drive_state:
            enabled = None
        else:
            return None
        return Snapshot(slot, int(steps), int(reference), status, inputs, outputs, enabled, safe_drive_group,
                        prefix == "RC2_VIEW/4" or fifth_supported, fifth_enabled=fifth_enabled,
                        supports_switch_zero=prefix in ("RC2_VIEW/6", "RC2_VIEW/7", "RC2_VIEW/8"),
                        supports_ramps=prefix in ("RC2_VIEW/7", "RC2_VIEW/8"), measurements=measurements)
    except (ValueError, UnicodeError):
        return None


class ManualLink:
    def __init__(self):
        self.lock = Lock()
        self.slot = 0
        self.motion: tuple[int, bytes] | None = None
        self.refreshed_at = 0.0
        self.outputs: dict[int, bool] = {}
        self.drives_requested: int | None = None
        self.zero_requested: tuple[int, int, int] | None = None

    def view(self, slot: int):
        with self.lock:
            self.slot = slot

    def start(self, arguments: tuple[int, ...], ramps: tuple[int, int]) -> int:
        with self.lock:
            self.zero_requested = None
            command_id = randbelow(2**31 - 1) + 1
            params = " ".join(map(str, (command_id, *arguments, *ramps)))
            self.motion = (command_id, f"RC2_RAMP {params}\n".encode("ascii"))
            self.refreshed_at = monotonic()
            return command_id

    def brake(self) -> int | None:
        with self.lock:
            now = monotonic()
            if self.motion is None or now - self.refreshed_at >= .18:
                self.motion = None
                return None
            command_id, _ = self.motion
            self.motion = (-command_id, f"RC2_BRAKE {command_id}\n".encode("ascii"))
            self.refreshed_at = now
            return -command_id

    def renew(self) -> bool:
        with self.lock:
            now = monotonic()
            if self.motion is None or now - self.refreshed_at >= .18:
                return False
            self.refreshed_at = now
            return True

    def stop(self):
        with self.lock:
            self.motion = None
            self.zero_requested = None

    def switch(self, channel: int, value: bool):
        with self.lock:
            self.outputs[channel] = value

    def switch_drives(self, enabled: bool, *, include_fifth: bool = False):
        with self.lock:
            self.motion = None
            self.zero_requested = None
            self.drives_requested = int(enabled) + int(enabled and include_fifth)

    def set_zero(self, slot: int, signature: int, sensor: int = 0):
        with self.lock:
            self.motion = None
            self.zero_requested = (slot, signature, sensor)

    def take(self) -> tuple[int, bytes, int | None]:
        with self.lock:
            if monotonic() - self.refreshed_at >= .18:
                self.motion = None
            request_id, data = self.motion or (None, b"RC2_STOP\n")
            if self.drives_requested is not None:
                data += f"RC2_EN {self.drives_requested}\n".encode("ascii")
                self.drives_requested = None
            if self.zero_requested is not None:
                slot, signature, sensor = self.zero_requested
                request = f"RC2_REF {slot} {signature} {sensor}" if sensor else f"RC2_ZERO {slot} {signature}"
                data += (request + "\n").encode("ascii")
                self.zero_requested = None
            for channel, value in self.outputs.items():
                data += f"RC2_DO {channel} {int(value)}\n".encode("ascii")
            self.outputs.clear()
            return self.slot, data, request_id
