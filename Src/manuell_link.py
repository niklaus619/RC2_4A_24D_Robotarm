"""Zustand für die serielle Steuerung und die Totmann-Verlängerung."""

from collections import deque
from dataclasses import dataclass
from secrets import randbelow
from threading import Lock
from time import monotonic

from achsprofil import INPUT_PINS


PATH_BUFFER_CAPACITY = 8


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
    supports_jobs: bool = False
    job_id: int = 0
    job_status: str = "IDLE"
    measurements: Measurements | None = None
    pose: tuple[tuple[int, int], ...] | None = None
    supports_measurements: bool = False
    position_rates: tuple[int, ...] | None = None
    supports_linear_path: bool = False
    path_started: int = 0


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
        pose = None
        position_rates = None
        job_id = 0
        job_status = "IDLE"
        linear_view = prefix == "RC2_VIEW/C"
        path_started = 0
        if linear_view:
            if len(drive_state) < 4:
                return None
            path_started = int(drive_state.pop(3))
            if not 0 <= path_started <= 1000:
                return None
        job_view = prefix in ("RC2_VIEW/A", "RC2_VIEW/B", "RC2_VIEW/C")
        if prefix == "RC2_VIEW/9" or job_view:
            idle_length = 19 if job_view else 9
            if prefix in ("RC2_VIEW/B", "RC2_VIEW/C") and len(drive_state) == idle_length + 5 and drive_state[2] == "DONE":
                position_rates = tuple(map(int, drive_state[idle_length:]))
                if any(rate < 0 for rate in position_rates):
                    return None
                drive_state = drive_state[:idle_length]
            if len(drive_state) not in (3, idle_length):
                return None
            job_id = int(drive_state[1])
            job_status = drive_state[2]
            if len(drive_state) == idle_length:
                measurements = parse_measurements(drive_state[-6:])
                if job_view:
                    pose = tuple((int(drive_state[i]), int(drive_state[i + 1])) for i in range(3, 13, 2))
            drive_state = drive_state[:1]
        elif prefix == "RC2_VIEW/8":
            measurements = parse_measurements(drive_state[1:])
            drive_state = drive_state[:1]
        fifth_supported = job_view or prefix in ("RC2_VIEW/5", "RC2_VIEW/6", "RC2_VIEW/7", "RC2_VIEW/8", "RC2_VIEW/9")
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
                        supports_switch_zero=fifth_supported and prefix != "RC2_VIEW/5",
                        supports_ramps=fifth_supported and prefix not in ("RC2_VIEW/5", "RC2_VIEW/6"),
                        supports_jobs=job_view, job_id=job_id, job_status=job_status,
                        measurements=measurements, pose=pose,
                        supports_measurements=job_view or prefix in ("RC2_VIEW/8", "RC2_VIEW/9"),
                        position_rates=position_rates, supports_linear_path=linear_view,
                        path_started=path_started)
    except (ValueError, UnicodeError):
        return None


class ManualLink:
    def __init__(self):
        self.lock = Lock()
        self.slot = 0
        self.motion: tuple[int, bytes] | None = None
        self.job: tuple[int, bytes] | None = None
        self.job_start = b""
        self.path_pending: deque[bytes] = deque()
        self.path_sent = self.path_started = 0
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
            self.job = None
            command_id = randbelow(2**31 - 1) + 1
            params = " ".join(map(str, (command_id, *arguments, *ramps)))
            self.motion = (command_id, f"RC2_RAMP {params}\n".encode("ascii"))
            self.refreshed_at = monotonic()
            return command_id

    def start_job(self, arguments: tuple[int, ...], *, positioning: bool = False) -> int:
        with self.lock:
            if self.drives_requested is not None:
                raise RuntimeError("Antriebsfreigabe wird noch umgeschaltet.")
            self.motion = None
            self.zero_requested = None
            self.path_pending.clear()
            command_id = randbelow(2**31 - 1) + 1
            params = " ".join(map(str, (command_id, *arguments)))
            command = "RC2_MOVEALL" if positioning else "RC2_HOMESTAGED"
            self.job_start = f"{command} {params}\n".encode("ascii")
            self.job = (command_id, f"RC2_KEEP {command_id}\n".encode("ascii"))
            self.refreshed_at = monotonic()
            return command_id

    def start_linear_path(self, segments: tuple[tuple[int, ...], ...]) -> int:
        with self.lock:
            if self.drives_requested is not None:
                raise RuntimeError("Antriebsfreigabe wird noch umgeschaltet.")
            if not 1 <= len(segments) <= 1000 or any(len(segment) != 60 for segment in segments):
                raise ValueError("Ungültige MoveL-Bahn.")
            command_id = randbelow(2**31 - 1) + 1
            pending = deque()
            for index, segment in enumerate(segments[1:], start=1):
                data = (value for base in range(0, 60, 15) for value in (segment[base + 12], segment[base + 2]))
                params = " ".join(map(str, (command_id, index, *data)))
                pending.append(f"RC2_SEG {params}\n".encode("ascii"))
            params = " ".join(map(str, (len(segments), command_id, *segments[0])))
            self.motion = None
            self.zero_requested = None
            self.job_start = f"RC2_PATH {params}\n".encode("ascii")
            self.job = (command_id, f"RC2_KEEP {command_id}\n".encode("ascii"))
            self.path_pending = pending
            self.path_sent = self.path_started = 1
            self.refreshed_at = monotonic()
            return command_id

    def report_path_progress(self, snapshot: Snapshot):
        with self.lock:
            if (self.path_pending and self.job is not None and snapshot.job_id == self.job[0] and
                    self.path_started < snapshot.path_started <= self.path_sent):
                self.path_started = snapshot.path_started

    def start_job_output(self, channel: int, enabled: bool) -> int:
        with self.lock:
            if self.drives_requested is not None:
                raise RuntimeError("Antriebsfreigabe wird noch umgeschaltet.")
            self.motion = None
            self.zero_requested = None
            self.path_pending.clear()
            command_id = randbelow(2**31 - 1) + 1
            stop = b"RC2_STOP\n"
            self.job_start = stop + f"RC2_DO {channel} {int(enabled)}\n".encode("ascii")
            self.job = (command_id, stop)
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
            if (self.motion is None and self.job is None) or now - self.refreshed_at >= .18:
                return False
            self.refreshed_at = now
            return True

    def stop(self):
        with self.lock:
            self.motion = None
            self.job = None
            self.zero_requested = None
            self.path_pending.clear()

    def switch(self, channel: int, value: bool):
        with self.lock:
            self.outputs[channel] = value

    def switch_drives(self, enabled: bool, *, include_fifth: bool = False):
        with self.lock:
            self.motion = None
            self.job = None
            self.zero_requested = None
            self.drives_requested = int(enabled) + int(enabled and include_fifth)

    def set_zero(self, slot: int, signature: int, sensor: int = 0):
        with self.lock:
            self.motion = None
            self.job = None
            self.zero_requested = (slot, signature, sensor)

    def take(self) -> tuple[int, bytes, int | None]:
        with self.lock:
            if monotonic() - self.refreshed_at >= .18:
                self.motion = None
                self.job = None
            request_id, data = self.motion or self.job or (None, b"RC2_STOP\n")
            if self.job is not None and self.job_start:
                data = self.job_start
            elif (self.job is not None and self.path_pending and
                  self.path_sent - self.path_started < PATH_BUFFER_CAPACITY):
                data += self.path_pending.popleft()
                self.path_sent += 1
            self.job_start = b""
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
