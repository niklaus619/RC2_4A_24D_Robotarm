"""Zustand für den seriellen Handbetrieb und die Totmann-Verlängerung."""

from dataclasses import dataclass
from secrets import randbelow
from threading import Lock
from time import monotonic

from achsprofil import INPUT_PINS


@dataclass(frozen=True)
class Snapshot:
    slot: int
    steps: int
    reference: int
    status: str
    inputs: str
    outputs: str
    drives_enabled: bool | None = None
    e1_enabled: bool | None = None


def parse_snapshot(line: bytes, slot: int) -> Snapshot | None:
    try:
        prefix, reported_slot, steps, reference, status, inputs, outputs, *drive_state = line.decode("ascii").split()
        if int(reported_slot) != slot:
            return None
        if len(inputs) != len(INPUT_PINS) or len(outputs) != 3 or set(inputs + outputs) - {"0", "1"}:
            return None
        e1_enabled = None
        if prefix == "RC2_VIEW/3" and drive_state in (["0"], ["1"], ["2"]):
            enabled = drive_state[0] != "0"
            e1_enabled = drive_state[0] == "2"
        elif prefix == "RC2_VIEW/2" and drive_state in (["0"], ["1"]):
            enabled = drive_state[0] == "1"
        elif prefix == "RC2_VIEW/1" and not drive_state:
            enabled = None
        else:
            return None
        return Snapshot(slot, int(steps), int(reference), status, inputs, outputs, enabled, e1_enabled)
    except (ValueError, UnicodeError):
        return None


class ManualLink:
    def __init__(self):
        self.lock = Lock()
        self.slot = 0
        self.motion: bytes | None = None
        self.refreshed_at = 0.0
        self.outputs: dict[int, bool] = {}
        self.drives_requested: int | None = None

    def view(self, slot: int):
        with self.lock:
            self.slot = slot

    def start(self, arguments: tuple[int, ...]):
        with self.lock:
            command_id = randbelow(2**31 - 1) + 1
            params = " ".join(map(str, (command_id, *arguments)))
            self.motion = f"RC2_RUN {params}\n".encode("ascii")
            self.refreshed_at = monotonic()

    def renew(self):
        with self.lock:
            if self.motion is not None and monotonic() - self.refreshed_at < .18:
                self.refreshed_at = monotonic()

    def stop(self):
        with self.lock:
            self.motion = None

    def switch(self, channel: int, value: bool):
        with self.lock:
            self.outputs[channel] = value

    def switch_drives(self, enabled: bool, *, include_e1: bool = False):
        with self.lock:
            self.motion = None
            self.drives_requested = int(enabled) + int(enabled and include_e1)

    def take(self) -> tuple[int, bytes]:
        with self.lock:
            if monotonic() - self.refreshed_at >= .18:
                self.motion = None
            data = self.motion or b"RC2_STOP\n"
            if self.drives_requested is not None:
                data += f"RC2_EN {self.drives_requested}\n".encode("ascii")
                self.drives_requested = None
            for channel, value in self.outputs.items():
                data += f"RC2_DO {channel} {int(value)}\n".encode("ascii")
            self.outputs.clear()
            return self.slot, data
