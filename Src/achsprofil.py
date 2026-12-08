"""Endschalter-Zuordnung und Verfahrgrenzen als lokales Achsprofil."""

import json
from math import isfinite
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


INPUT_PINS = ("D3", "D2", "D14", "D15", "D18", "D19", "A13", "A14", "A15")
AXES = ("A1", "A2", "A3", "A4", "A5")
ENDSTOPS = ("referenz", "min_schalter", "max_schalter")
ENDSTOP_LABELS = ("Referenzschalter", "Min-Schalter", "Max-Schalter")
LIMIT_FIELDS = (*ENDSTOPS, "einheit", "minimum", "maximum")
DRIVE_FIELDS = ("steckplatz", "schritte_pro_einheit", "jog_rate", "messweg", "richtung", "referenzrichtung")
FIELDS = (*LIMIT_FIELDS, *DRIVE_FIELDS)
EMPTY = "—"
MAPPINGS = (EMPTY, *(f"{pin} {level}" for pin in INPUT_PINS for level in ("LOW", "HIGH")))
UNITS = (EMPTY, "°", "mm")
SLOTS = (EMPTY, "X", "Y", "Z", "E0", "E1")
SLOT_LABELS = {slot: f"Steller {number}" if number else EMPTY for number, slot in enumerate(SLOTS)}
SLOT_IDS = {label: slot for slot, label in SLOT_LABELS.items()}
DIRECTIONS = (EMPTY, "Normal", "Invertiert")
SEEK_DIRECTIONS = (EMPTY, "−", "+")


def profile_path() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".config") / "RC2_4A" / "achsen.json"


def blank_profile() -> dict[str, dict[str, str]]:
    defaults = dict.fromkeys(FIELDS, EMPTY) | {
        "minimum": "", "maximum": "", "schritte_pro_einheit": "", "jog_rate": "", "messweg": "",
    }
    return {axis: defaults.copy() for axis in AXES}


def limit_value(text: str) -> float | None:
    if not text:
        return None
    value = float(text.replace(",", "."))
    if not isfinite(value):
        raise ValueError
    return value


def validate_profile(profile: dict[str, dict[str, str]]) -> None:
    used: dict[str, tuple[str, str]] = {}
    slots = set()
    for axis in AXES:
        values = profile[axis]
        slot = values["steckplatz"]
        if slot not in SLOTS or values["richtung"] not in DIRECTIONS or values["referenzrichtung"] not in SEEK_DIRECTIONS:
            raise ValueError(f"{axis}: ungültige Antriebseinstellung.")
        if slot != EMPTY:
            if slot in slots:
                raise ValueError(f"{axis}: Der Treiberplatz {SLOT_LABELS[slot]} ist bereits zugewiesen.")
            slots.add(slot)
        try:
            scale, rate, span = (limit_value(values[field]) for field in DRIVE_FIELDS[1:4])
            if (scale is not None and scale <= 0) or (span is not None and span <= 0):
                raise ValueError
            if rate is not None and (not rate.is_integer() or not 1 <= rate <= 400):
                raise ValueError
            if scale is not None and span is not None and not 1 <= scale * span <= 1000000:
                raise ValueError
        except ValueError:
            raise ValueError(f"{axis}: Schritte/Einheit und Messweg müssen positiv sein. Die Jograte muss zwischen 1 und 400 Schritten/s liegen. Der Messweg muss 1 bis 1 000 000 Schritte umfassen.") from None
        for field in ENDSTOPS:
            mapping = values[field]
            if mapping not in MAPPINGS:
                raise ValueError(f"{axis}: unbekannte Schalterzuordnung.")
            if mapping == EMPTY:
                continue
            pin, level = mapping.split()
            if pin in used and used[pin] != (axis, level):
                owner, level = used[pin]
                raise ValueError(f"{axis}: {pin} ist bereits für {owner} mit Pegel {level} belegt.")
            used[pin] = (axis, level)
        if values["min_schalter"] == values["max_schalter"] != EMPTY:
            raise ValueError(f"{axis}: Min- und Max-Schalter brauchen verschiedene Eingänge.")
        reference = values["referenz"]
        seek = values["referenzrichtung"]
        if reference != EMPTY and (
            (seek == "−" and reference == values["max_schalter"]) or
            (seek == "+" and reference == values["min_schalter"])
        ):
            raise ValueError(f"{axis}: Referenzrichtung und zugewiesenes Wegende passen nicht zusammen.")
        if values["einheit"] not in UNITS:
            raise ValueError(f"{axis}: unbekannte Einheit.")
        try:
            low = limit_value(values["minimum"])
            high = limit_value(values["maximum"])
        except ValueError:
            raise ValueError(f"{axis}: Verfahrgrenzen müssen gültige Zahlen sein.") from None
        if (low is not None or high is not None) and values["einheit"] == EMPTY:
            raise ValueError(f"{axis}: bitte die Einheit für die Verfahrgrenzen wählen.")
        if low is not None and high is not None and low >= high:
            raise ValueError(f"{axis}: Minimum muss kleiner als Maximum sein.")


def load_profile(path: Path) -> dict[str, dict[str, str]]:
    try:
        profile = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return blank_profile()
    if not isinstance(profile, dict) or set(profile) != set(AXES) or any(
        not isinstance(values, dict) or not set(LIMIT_FIELDS) <= set(values) <= set(FIELDS) or
        any(not isinstance(value, str) for value in values.values())
        for values in profile.values()
    ):
        raise ValueError("Das Achsprofil hat ein unbekanntes Dateiformat.")
    merged = {axis: defaults | profile[axis] for axis, defaults in blank_profile().items()}
    validate_profile(merged)
    return merged


def save_profile(path: Path, profile: dict[str, dict[str, str]]) -> None:
    validate_profile(profile)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    pending = Path(temp.name)
    try:
        with temp:
            json.dump(profile, temp, ensure_ascii=False, indent=2)
            temp.write("\n")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
