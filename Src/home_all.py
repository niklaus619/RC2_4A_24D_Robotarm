"""Gemeinsame Achsreihenfolge für Home All und Cube1."""

from decimal import Decimal

from achsprofil import AXES, FIFTH_DRIVER_INDEX, RAMP_FIELDS, limit_value, ramp_time
from manuell import motion_arguments, reference_signature
from manuell_link import Snapshot


TEACH_AXES = AXES[:4]
HOME_AXES = ("A4", "A1", "A2", "A3")
JOB_ACTIVE = ("HOME_A4", "HOME_A1_A3", "POSITION")


def home_all_arguments(profile, target: tuple[int, ...] | None = None, *,
                       production_percent: Decimal | None = None) -> tuple[int, ...]:
    targets = dict(zip(TEACH_AXES, target, strict=True)) if target is not None else {}
    arguments = []
    slots = set()
    for axis in HOME_AXES:
        values = profile[axis]
        try:
            motion = motion_arguments(axis, values, home=target is None, direction=1)
            rise, fall = (ramp_time(values[field]) for field in RAMP_FIELDS)
            slot, _, _, invert, rate, span, ref, lower, upper, minimum, maximum, signature, seek = motion
            if target is not None and production_percent is not None:
                production_rate = limit_value(values["production_rate"])
                if production_rate is None:
                    raise ValueError("Produktionsgeschwindigkeit in Einstellungen eintragen.")
                rate = max(1, int(int(production_rate) * production_percent / 100))
            if slot in slots:
                raise ValueError("Treiberplatz mehrfach belegt.")
            slots.add(slot)
            arguments.extend((slot, invert, rate, max(1, rate // 5), span, ref, lower, upper,
                              signature, seek, rise, fall))
            if target is not None:
                steps = targets[axis]
                if not minimum <= steps <= maximum:
                    raise ValueError("Teach-Punkt liegt ausserhalb der Softwaregrenzen.")
                arguments.extend((steps, minimum, maximum))
        except (ValueError, OverflowError) as error:
            raise ValueError(f"{axis}: {error}") from error
    return tuple(arguments)


def required_fifth(arguments: tuple[int, ...]) -> bool:
    return FIFTH_DRIVER_INDEX in arguments[::12]


def teach_references(profile) -> tuple[int, ...]:
    return tuple(reference_signature(axis, profile[axis]) for axis in TEACH_AXES)


def teach_pose(profile, snapshot: Snapshot) -> tuple[int, ...]:
    if snapshot.pose is None:
        raise ValueError("Keine stillstehende Achsposition empfangen.")
    steps = []
    for axis in TEACH_AXES:
        slot, *_, signature, _ = motion_arguments(axis, profile[axis], home=False, direction=1)
        current, reference = snapshot.pose[slot]
        if reference != signature:
            raise ValueError(f"{axis} zuerst mit dem aktuellen Achsprofil referenzieren.")
        steps.append(current)
    target = tuple(steps)
    home_all_arguments(profile, target)
    return target
