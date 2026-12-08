"""Handbetrieb für eine einzelne Achse und die drei Digitalausgänge."""

from math import ceil, floor, isclose
from time import monotonic
from zlib import crc32
import tkinter as tk
from tkinter import messagebox, ttk

from achsprofil import (
    AXES, EMPTY, INPUT_PINS, SLOTS, blank_profile, limit_value, load_profile, profile_path, save_profile,
)
from manuell_link import ManualLink, Snapshot


STATUS_TEXT = {
    "BEREIT": "Bereit", "FAEHRT": "Achse fährt", "STOPP": "Angehalten",
    "REFERENZ_FEHLT": "Achse zuerst referenzieren", "REFERENZ_OK": "Referenzpunkt bei 0 gesetzt",
    "ENDSCHALTER": "Am Endschalter gestoppt", "SOFTWAREGRENZE": "An der Softwaregrenze gestoppt",
    "MESSWEG": "Eingestellter Messweg erreicht", "ZEITUEBERWACHUNG": "Fahrfreigabe abgelaufen",
    "PARAMETER": "Firmware hat die Fahrparameter abgelehnt",
    "ANTRIEBE_AUS": "Antriebe vor dem Verfahren einschalten",
    "E1_AUS": "Der Treiber E1 ist ausgeschaltet",
}


def reference_signature(axis: str, values: dict[str, str]) -> int:
    keys = ("steckplatz", "referenz", "einheit", "schritte_pro_einheit", "richtung", "referenzrichtung")
    data = "|".join((axis, *(values[key] for key in keys)))
    return (crc32(data.encode("utf-8")) & 0x7fffffff) or 1


def switch_code(mapping: str) -> int:
    if mapping == EMPTY:
        return 0
    pin, level = mapping.split()
    return (INPUT_PINS.index(pin) + 1) * (1 if level == "HIGH" else -1)


def limit_steps(value: float, scale: float, *, minimum: bool) -> int:
    steps = value * scale
    nearest = round(steps)
    if isclose(steps, nearest, rel_tol=0, abs_tol=1e-8):
        return nearest
    return ceil(steps) if minimum else floor(steps)


def motion_arguments(axis: str, values: dict[str, str], *, home: bool, direction: int) -> tuple[int, ...]:
    scale = limit_value(values["schritte_pro_einheit"])
    rate = limit_value(values["jog_rate"])
    distance = limit_value(values["messweg"])
    if values["steckplatz"] == EMPTY or values["einheit"] == EMPTY or values["referenz"] == EMPTY:
        raise ValueError("Treiberplatz, Einheit und Referenzschalter in Einstellungen zuweisen.")
    if scale is None or rate is None or distance is None:
        raise ValueError("Schritte pro Einheit, Jograte und Messweg in Einstellungen eintragen.")
    if values["richtung"] == EMPTY or values["referenzrichtung"] == EMPTY:
        raise ValueError("Motor-DIR und Referenzrichtung in Einstellungen festlegen.")
    span = floor(scale * distance)
    low = limit_value(values["minimum"])
    high = limit_value(values["maximum"])
    minimum = limit_steps(low, scale, minimum=True) if low is not None and not home else -span
    maximum = limit_steps(high, scale, minimum=False) if high is not None and not home else span
    if minimum < -span or maximum > span or minimum >= maximum:
        raise ValueError("Die Softwaregrenzen müssen innerhalb des Messwegs liegen und mindestens einen Schritt Abstand haben.")
    return (
        SLOTS.index(values["steckplatz"]) - 1, 1 if home else 2, direction,
        int(values["richtung"] == "Invertiert"), int(rate), span, switch_code(values["referenz"]),
        switch_code(values["min_schalter"]), switch_code(values["max_schalter"]), minimum, maximum,
        reference_signature(axis, values), -1 if values["referenzrichtung"] == "−" else 1,
    )


class Handbetrieb:
    def __init__(self, parent: tk.Tk, on_close, link: ManualLink | None, snapshot: Snapshot | None):
        self.window = tk.Toplevel(parent)
        self.window.title("RC2_4A · Handbetrieb")
        self.window.protocol("WM_DELETE_WINDOW", on_close)
        self.window.bind("<Escape>", self.stop_motion)
        self.window.bind("<FocusOut>", self.stop_motion)
        self.link = link
        self.snapshot = snapshot
        self.held = False
        self.capture_after = 0.0
        self.drive_pending: bool | None = None
        self.drive_deadline = 0.0
        self.lease_timer = None
        self.path = profile_path()
        self.axis = tk.StringVar(master=self.window, value=AXES[0])
        self.position = tk.StringVar(master=self.window, value=EMPTY)
        self.status = tk.StringVar(master=self.window)
        self.report = tk.StringVar(master=self.window)
        self.bounds = tk.StringVar(master=self.window)
        try:
            self.profile = load_profile(self.path)
        except (OSError, ValueError) as error:
            self.profile = blank_profile()
            self.report.set(f"Achsprofil konnte nicht geöffnet werden: {error}")

        content = ttk.Frame(self.window, padding=16)
        content.pack(fill="both", expand=True)
        drives = ttk.Frame(content)
        drives.pack(fill="x", pady=(0, 8))
        self.drive_action = tk.StringVar(master=self.window, value="Antriebe ein")
        self.drive_status = tk.StringVar(master=self.window)
        self.include_e1 = tk.BooleanVar(master=self.window, value=False)
        self.drive_button = ttk.Button(
            drives, textvariable=self.drive_action, command=self.toggle_drives, width=15
        )
        self.drive_button.pack(side="left")
        self.e1_checkbox = ttk.Checkbutton(drives, text="E1 mitbestromen", variable=self.include_e1)
        self.e1_checkbox.pack(side="left", padx=(8, 0))
        ttk.Label(drives, textvariable=self.drive_status).pack(side="left", padx=(8, 0))
        jog = ttk.LabelFrame(content, text="Achse verfahren", padding=10)
        jog.pack(fill="x")
        chooser = ttk.Combobox(jog, textvariable=self.axis, values=AXES, width=8, state="readonly")
        chooser.grid(row=0, column=0, sticky="w")
        chooser.bind("<<ComboboxSelected>>", self.select_axis)
        ttk.Label(jog, textvariable=self.position, font=("Segoe UI", 17, "bold")).grid(
            row=0, column=1, columnspan=3, sticky="w", padx=8
        )
        self.moves = []
        for column, (caption, home, direction) in enumerate(
            (("Referenzfahrt halten", True, 1), ("− halten", False, -1), ("+ halten", False, 1))
        ):
            button = ttk.Button(jog, text=caption)
            button.grid(row=1, column=column, sticky="ew", padx=(0, 6), pady=6)
            button.bind("<ButtonPress-1>", lambda event, h=home, d=direction: self.start_motion(h, d))
            button.bind("<ButtonRelease-1>", self.stop_motion)
            button.bind("<Leave>", self.stop_motion)
            button.bind("<FocusOut>", self.stop_motion)
            self.moves.append(button)
        ttk.Button(jog, text="Stopp", command=self.stop_motion).grid(row=1, column=3, sticky="ew")
        self.capture_buttons = []
        for column, (caption, field) in enumerate((("Als Software-Min. speichern", "minimum"), ("Als Software-Max. speichern", "maximum"))):
            button = ttk.Button(jog, text=caption, command=lambda name=field: self.capture(name))
            button.grid(row=2, column=2 * column, columnspan=2, sticky="ew", padx=(0, 6), pady=4)
            self.capture_buttons.append(button)
        ttk.Label(jog, textvariable=self.bounds).grid(row=3, column=0, columnspan=4, sticky="w")
        ttk.Label(jog, textvariable=self.status, wraplength=600).grid(row=4, column=0, columnspan=4, sticky="w", pady=(5, 0))
        ttk.Label(jog, textvariable=self.report, wraplength=600).grid(row=5, column=0, columnspan=4, sticky="w")

        inputs = ttk.LabelFrame(content, text="Digitale Eingänge", padding=10)
        inputs.pack(fill="x", pady=10)
        self.inputs = []
        for column, pin in enumerate(INPUT_PINS):
            inputs.columnconfigure(column, weight=1)
            ttk.Label(inputs, text=pin).grid(row=0, column=column)
            value = tk.StringVar(master=self.window, value=EMPTY)
            ttk.Label(inputs, textvariable=value, width=7, anchor="center").grid(row=1, column=column)
            self.inputs.append(value)

        outputs = ttk.LabelFrame(content, text="Digitale Ausgänge", padding=10)
        outputs.pack(fill="x")
        self.outputs = []
        self.output_buttons = []
        for index, label in enumerate(("DO 1 · D8 · Ventil", "DO 2 · D9 · Lüfter", "DO 3 · D10 · Pumpe")):
            ttk.Label(outputs, text=label).grid(row=index, column=0, sticky="w", padx=(0, 8))
            value = tk.StringVar(master=self.window, value=EMPTY)
            ttk.Label(outputs, textvariable=value, width=8).grid(row=index, column=1)
            self.outputs.append(value)
            for column, enabled in enumerate((True, False), start=2):
                button = ttk.Button(
                    outputs, text="Ein" if enabled else "Aus",
                    command=lambda channel=index, level=enabled: self.switch_output(channel, level)
                )
                button.grid(row=index, column=column, padx=4, pady=2)
                self.output_buttons.append(button)
        self.select_axis()

    def select_axis(self, _event=None):
        self.stop_motion()
        self.snapshot = None
        self.set_link(self.link)

    def set_link(self, link: ManualLink | None):
        if self.link is not link:
            self.stop_motion()
            self.snapshot = None
            self.link = link
            self.include_e1.set(False)
        slot = SLOTS.index(self.profile[self.axis.get()]["steckplatz"]) - 1
        if link is not None:
            link.view(max(slot, 0))
        self.show(self.snapshot)

    def referenced(self) -> bool:
        axis = self.axis.get()
        values = self.profile[axis]
        return self.snapshot is not None and self.snapshot.slot == SLOTS.index(values["steckplatz"]) - 1 and (
            self.snapshot.reference == reference_signature(axis, values)
        )

    def axis_drive_ready(self) -> bool:
        state = self.snapshot
        return (
            state is not None and state.drives_enabled is True and state.e1_enabled is not None and
            (state.slot != SLOTS.index("E1") - 1 or state.e1_enabled) and self.drive_pending is None
        )

    def show(self, snapshot: Snapshot | None):
        self.snapshot = snapshot
        values = self.profile[self.axis.get()]
        self.bounds.set(f"Softwaregrenzen  {values['minimum'] or EMPTY}  bis  {values['maximum'] or EMPTY}  {values['einheit']}")
        drives_enabled = snapshot.drives_enabled if snapshot is not None else None
        e1_enabled = snapshot.e1_enabled if snapshot is not None else None
        if (
            drives_enabled is None or self.drive_pending == drives_enabled or
            monotonic() >= self.drive_deadline
        ):
            self.drive_pending = None
        can_move = (
            self.axis_drive_ready() and self.link is not None and
            snapshot.slot == SLOTS.index(values["steckplatz"]) - 1
        )
        self.drive_action.set("Antriebe aus" if drives_enabled else "Antriebe ein")
        self.drive_button.configure(
            state="normal" if (e1_enabled is not None or drives_enabled is True) and
            self.link is not None and self.drive_pending is None
            else "disabled"
        )
        self.e1_checkbox.configure(
            state="normal" if e1_enabled is not None and drives_enabled is False and
            self.link is not None and self.drive_pending is None else "disabled"
        )
        if self.drive_pending is not None:
            self.drive_status.set("Schaltbefehl läuft …")
        elif e1_enabled is None:
            self.drive_status.set("Für getrennte E1-Freigabe aktualisierte Firmware verbinden")
        elif drives_enabled:
            self.drive_status.set("Antriebe ein · E1 ein" if e1_enabled else "Antriebe ein · E1 aus")
        else:
            self.drive_status.set("Antriebe aus · Haltemoment freigegeben")
        referenced = self.referenced()
        if referenced:
            scale = limit_value(values["schritte_pro_einheit"])
            self.position.set(f"{snapshot.steps / scale:.8g} {values['einheit']} · aus Schritten")
        else:
            self.position.set("Keine referenzierte Position")
        self.status.set(STATUS_TEXT.get(snapshot.status, snapshot.status) if snapshot else "Mit der aktualisierten RC2_4A-Firmware verbinden.")
        moving = snapshot is not None and snapshot.status == "FAEHRT"
        for index, button in enumerate(self.moves):
            enabled = can_move and (index == 0 or referenced)
            button.configure(state="normal" if enabled else "disabled")
        for button in self.capture_buttons:
            button.configure(
                state="normal" if can_move and referenced and not moving and not self.held and monotonic() >= self.capture_after
                else "disabled"
            )
        for indicators, bits, names in (
            (self.inputs, snapshot.inputs if snapshot else "", ("LOW", "HIGH")),
            (self.outputs, snapshot.outputs if snapshot else "", ("Aus", "Ein")),
        ):
            for index, indicator in enumerate(indicators):
                indicator.set(names[int(bits[index])] if bits else EMPTY)
        for button in self.output_buttons:
            button.configure(state="normal" if snapshot is not None and self.link is not None else "disabled")

    def start_motion(self, home: bool, direction: int):
        if self.link is None or self.snapshot is None or self.held or (not home and not self.referenced()):
            return "break"
        if not self.axis_drive_ready():
            return "break"
        axis = self.axis.get()
        if self.snapshot.slot != SLOTS.index(self.profile[axis]["steckplatz"]) - 1:
            return "break"
        try:
            arguments = motion_arguments(axis, self.profile[axis], home=home, direction=direction)
        except (ValueError, OverflowError) as error:
            self.report.set(str(error))
            return "break"
        self.report.set("")
        self.held = True
        self.link.start(arguments)
        self.renew_motion()
        return "break"

    def renew_motion(self):
        if self.held and self.link is not None:
            self.link.renew()
            self.lease_timer = self.window.after(60, self.renew_motion)

    def stop_motion(self, _event=None):
        if self.held:
            self.capture_after = monotonic() + .35
        self.held = False
        if self.lease_timer is not None:
            self.window.after_cancel(self.lease_timer)
            self.lease_timer = None
        if self.link is not None:
            self.link.stop()
        return "break"

    def capture(self, field: str):
        if not self.referenced() or self.held or self.snapshot.status == "FAEHRT" or monotonic() < self.capture_after:
            return
        if not self.axis_drive_ready():
            return
        axis = self.axis.get()
        values = self.profile[axis]
        position = self.snapshot.steps / limit_value(values["schritte_pro_einheit"])
        previous = values[field]
        values[field] = f"{position:.15g}"
        try:
            save_profile(self.path, self.profile)
        except (OSError, ValueError) as error:
            values[field] = previous
            messagebox.showerror("Grenze konnte nicht gespeichert werden", str(error), parent=self.window)
            return
        self.report.set(f"{axis} · Grenze gespeichert bei {values[field]} {values['einheit']}")
        self.show(self.snapshot)

    def switch_output(self, channel: int, value: bool):
        if self.link is not None and self.snapshot is not None:
            self.link.switch(channel, value)

    def toggle_drives(self):
        if self.link is None or self.snapshot is None or self.drive_pending is not None:
            return
        enabled = self.snapshot.drives_enabled
        if enabled is None or (enabled is False and self.snapshot.e1_enabled is None):
            return
        self.stop_motion()
        self.drive_pending = not enabled
        self.drive_deadline = monotonic() + 1.0
        self.link.switch_drives(self.drive_pending, include_e1=self.include_e1.get())
        self.show(self.snapshot)
