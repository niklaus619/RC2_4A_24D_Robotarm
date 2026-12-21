"""Handbetrieb für eine einzelne Achse und die drei Digitalausgänge."""

from math import ceil, floor, isclose
from time import monotonic
from zlib import crc32
import tkinter as tk
from tkinter import messagebox, ttk

from oberflaeche import ScrollPage, wrap_label

from achsprofil import (
    AXES, EMPTY, FIFTH_DRIVER_INDEX, INPUT_PINS, RAMP_FIELDS, SLOTS, blank_profile, limit_value,
    load_profile, profile_path, ramp_time, save_profile,
)
from manuell_link import ManualLink, Snapshot


STATUS_TEXT = {
    "BEREIT": "Bereit", "FAEHRT": "Achse fährt", "STOPP": "Angehalten",
    "BREMST": "Achse bremst", "FREIFAHREN": "Schalter wird freigefahren",
    "REFERENZ_FEIN": "Zweiter Schalterkontakt wird gesucht",
    "REFERENZ_FEHLT": "Achse zuerst referenzieren", "REFERENZ_OK": "Referenz übernommen · Position 0",
    "NULLPUNKT_OK": "Manueller Nullpunkt gesetzt",
    "REFERENZSCHALTER_FREI": "Referenzschalter beim Übernehmen nicht betätigt",
    "ENDSCHALTER": "Am Endschalter gestoppt", "SOFTWAREGRENZE": "An der Softwaregrenze gestoppt",
    "JOB_ABBRUCH": "Gruppenfahrt gestoppt. Ursache steht oben.",
    "MESSWEG": "Eingestellter Messweg erreicht", "ZEITUEBERWACHUNG": "Fahrfreigabe abgelaufen",
    "PARAMETER": "Firmware hat die Fahrparameter abgelehnt",
    "BAHNPUFFER": "MoveL-Teilstücke wurden in falscher Reihenfolge empfangen oder der Bahnpuffer war voll",
    "BAHNPUFFER_LEER": "Der Bahnpuffer war leer. MoveL wurde gestoppt",
    "ANTRIEBE_AUS": "Antriebe vor dem Verfahren einschalten",
    "STELLER_5_AUS": "Steller 5 ist nicht freigegeben",
}
REFERENCE_ACTIVE = ("FAEHRT", "FREIFAHREN", "REFERENZ_FEIN")
MOTION_ACTIVE = (*REFERENCE_ACTIVE, "BREMST")


def job_fault_text(status: str, profile) -> str:
    fields = status.split(":")
    if len(fields) == 3 and fields[0] == "ENDSCHALTER":
        try:
            slot, sensor = map(int, fields[1:])
        except ValueError:
            pass
        else:
            if 0 <= slot < len(SLOTS) - 1 and 1 <= abs(sensor) <= len(INPUT_PINS):
                connector = SLOTS[slot + 1]
                axis = next((axis for axis, values in profile.items() if values["steckplatz"] == connector),
                            f"Steller {slot + 1}")
                pin = INPUT_PINS[abs(sensor) - 1]
                return f"{axis} · Endschalter {pin} {'HIGH' if sensor > 0 else 'LOW'} war aktiv."
    return STATUS_TEXT.get(fields[0], status)


def reference_signature(axis: str, values: dict[str, str]) -> int:
    keys = ("steckplatz", "referenz", "einheit", "schritte_pro_einheit", "richtung")
    if not uses_manual_zero(axis, values):
        keys += ("referenzrichtung",)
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


def uses_manual_zero(axis: str, values: dict[str, str]) -> bool:
    return axis == "A5" and values["steckplatz"] != EMPTY


def motion_arguments(axis: str, values: dict[str, str], *, home: bool, direction: int) -> tuple[int, ...]:
    scale = limit_value(values["schritte_pro_einheit"])
    rate = limit_value(values["jog_rate"])
    distance = limit_value(values["messweg"])
    manual_zero = uses_manual_zero(axis, values)
    if home and axis == "A5":
        raise ValueError("A5 im Stillstand am gewählten mechanischen Nullpunkt nullen.")
    if values["steckplatz"] == EMPTY or values["einheit"] == EMPTY:
        raise ValueError("Treiberplatz und Einheit in Einstellungen zuweisen.")
    if values["referenz"] == EMPTY and (not manual_zero or home):
        raise ValueError("Für die Referenzfahrt einen Referenzschalter in Einstellungen zuweisen.")
    if scale is None or rate is None or distance is None:
        raise ValueError("Schritte pro Einheit, Jograte und Messweg in Einstellungen eintragen.")
    if values["richtung"] == EMPTY:
        raise ValueError("Motor-DIR in Einstellungen festlegen.")
    if not manual_zero and values["referenzrichtung"] == EMPTY:
        raise ValueError("Motor-DIR und Referenzrichtung in Einstellungen festlegen.")
    span = floor(scale * distance)
    low = limit_value(values["minimum"])
    high = limit_value(values["maximum"])
    minimum = limit_steps(low, scale, minimum=True) if low is not None and not home else -span
    maximum = limit_steps(high, scale, minimum=False) if high is not None and not home else span
    minimum = max(minimum, -span)
    maximum = min(maximum, span)
    if minimum >= maximum:
        raise ValueError("Softwaregrenzen und Messweg ergeben keinen gemeinsamen Verfahrbereich.")
    return (
        SLOTS.index(values["steckplatz"]) - 1, 1 if home else 2, direction,
        int(values["richtung"] == "Invertiert"), int(rate), span, 0 if manual_zero else switch_code(values["referenz"]),
        switch_code(values["min_schalter"]), switch_code(values["max_schalter"]), minimum, maximum,
        reference_signature(axis, values), -1 if values["referenzrichtung"] == "−" else 1,
    )


class Handbetrieb:
    title = "Handbetrieb"

    def __init__(self, parent: tk.Tk, on_close, link: ManualLink | None, snapshot: Snapshot | None, *,
                 home_all=None, stop_home=None, home_status=None):
        self.window = tk.Toplevel(parent)
        self.window.title(f"RC2_4A · {self.title}")
        self.window.protocol("WM_DELETE_WINDOW", on_close)
        self.window.bind("<Escape>", self.stop_motion)
        self.window.bind("<FocusOut>", self.stop_motion)
        self.link = link
        self.stop_home = stop_home
        self.home_running = False
        self.snapshot = snapshot
        self.held = False
        self.reference_request: int | None = None
        self.brake_request: int | None = None
        self.active_motion_button: ttk.Button | None = None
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

        page = ScrollPage(self.window)
        content = page.content
        ttk.Label(content, text=self.title, style="Title.TLabel").pack(anchor="w", pady=(0, 10))
        drives = ttk.LabelFrame(content, text="Antriebe", padding=10)
        drives.pack(fill="x", pady=(0, 8))
        self.drive_action = tk.StringVar(master=self.window, value="Antriebe ein")
        self.drive_status = tk.StringVar(master=self.window)
        self.drive_button = ttk.Button(
            drives, textvariable=self.drive_action, command=self.toggle_drives, width=15
        )
        self.drive_button.grid(row=0, column=0, sticky="w")
        drives.columnconfigure(1, weight=1)
        status = ttk.Label(drives, textvariable=self.drive_status, wraplength=390, style="Muted.TLabel")
        status.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        wrap_label(status, 560, inset=20)
        if home_all is not None:
            self.home_button = ttk.Button(drives, text="Home All", command=home_all)
            self.home_button.grid(row=0, column=2, sticky="e", padx=(8, 0))
            status = ttk.Label(drives, textvariable=home_status, wraplength=430, style="Muted.TLabel")
            status.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(4, 0))
            wrap_label(status, 560, inset=20)
        jog = self.jog = ttk.LabelFrame(content, text="Achse verfahren", padding=10)
        jog.pack(fill="x")
        jog.columnconfigure((1, 2), weight=1)
        chooser = self.axis_chooser = ttk.Combobox(jog, textvariable=self.axis, values=AXES, width=8, state="readonly")
        chooser.grid(row=0, column=0, sticky="w")
        chooser.bind("<<ComboboxSelected>>", self.select_axis)
        ttk.Label(jog, textvariable=self.position, style="Position.TLabel").grid(
            row=0, column=1, columnspan=3, sticky="w", padx=8
        )
        self.reference_button = ttk.Button(jog, text="Referenzfahrt", command=lambda: self.start_motion(True, 1))
        self.reference_button.grid(row=1, column=0, columnspan=3, sticky="ew", padx=(0, 6), pady=6)
        self.zero_button = ttk.Button(jog, text="Position als Nullpunkt setzen", command=self.set_manual_zero)
        self.zero_button.grid(row=1, column=0, columnspan=3, sticky="ew", padx=(0, 6), pady=6)
        ttk.Button(jog, text="Stopp", command=self.stop_motion, style="Stop.TButton").grid(
            row=1, column=3, sticky="ew"
        )

        directions = ttk.Frame(jog)
        directions.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(0, 4))
        self.jog_buttons = tuple(ttk.Button(directions, text=sign, style="Jog.TButton") for sign in ("−", "+"))
        for column, button in enumerate(self.jog_buttons):
            directions.columnconfigure(column, weight=1, uniform="jog")
            button.grid(row=0, column=column, sticky="ew", padx=(0, 3) if column == 0 else (3, 0))
        for button, direction in zip(self.jog_buttons, (-1, 1)):
            button.bind("<ButtonPress-1>", lambda _event, d=direction: self.start_motion(False, d))
            button.bind("<ButtonRelease-1>", self.release_jog)
            button.bind("<Leave>", self.stop_jog)

        self.jog_hint = tk.StringVar(master=self.window)
        hint = ttk.Label(jog, textvariable=self.jog_hint, wraplength=500, style="Muted.TLabel")
        hint.grid(row=3, column=0, columnspan=4, sticky="ew")
        wrap_label(hint, 560, inset=20)
        self.capture_buttons = []
        for column, (caption, field) in enumerate((("Als Software-Min. speichern", "minimum"), ("Als Software-Max. speichern", "maximum"))):
            button = ttk.Button(jog, text=caption, command=lambda name=field: self.capture(name))
            button.grid(row=4, column=2 * column, columnspan=2, sticky="ew", padx=(0, 6), pady=4)
            self.capture_buttons.append(button)
        for row, variable in enumerate((self.bounds, self.status, self.report), start=5):
            label = ttk.Label(jog, textvariable=variable, wraplength=500)
            label.grid(row=row, column=0, columnspan=4, sticky="ew", pady=(3, 0))
            wrap_label(label, 560, inset=20)

        self.temperatures = []
        self.temperature_status = tk.StringVar(master=self.window)
        self.inputs = []
        self.outputs = []
        self.output_buttons = []
        self.build_extras(content)
        self.select_axis()
        page.fit(690)

    def build_extras(self, content):
        temperatures = ttk.LabelFrame(content, text="Motorgehäuse · Temperatur in °C", padding=10)
        temperatures.pack(fill="x", pady=(10, 0))
        for column, axis in enumerate(AXES):
            temperatures.columnconfigure(column, weight=1)
            ttk.Label(temperatures, text=axis).grid(row=0, column=column)
            value = tk.StringVar(master=self.window, value=EMPTY)
            ttk.Label(temperatures, textvariable=value, width=10, anchor="center", style="Reading.TLabel").grid(
                row=1, column=column, sticky="ew", padx=3, pady=(3, 0)
            )
            self.temperatures.append(value)
        status = ttk.Label(temperatures, textvariable=self.temperature_status, wraplength=500, style="Muted.TLabel")
        status.grid(row=2, column=0, columnspan=len(AXES), sticky="ew", pady=(6, 0))
        wrap_label(status, 610, inset=20)

        inputs = ttk.LabelFrame(content, text="Digitale Eingänge", padding=10)
        inputs.pack(fill="x", pady=10)
        for column, pin in enumerate(INPUT_PINS):
            inputs.columnconfigure(column, weight=1)
            ttk.Label(inputs, text=pin).grid(row=0, column=column)
            value = tk.StringVar(master=self.window, value=EMPTY)
            ttk.Label(inputs, textvariable=value, width=5, anchor="center", style="Reading.TLabel").grid(
                row=1, column=column, sticky="ew", padx=3, pady=(3, 0)
            )
            self.inputs.append(value)

        outputs = ttk.LabelFrame(content, text="Digitale Ausgänge", padding=10)
        outputs.pack(fill="x")
        outputs.columnconfigure(0, weight=1)
        for index, label in enumerate(("DO 1 · D8 · Ventil", "DO 2 · D9 · Lüfter", "DO 3 · D10 · Pumpe")):
            ttk.Label(outputs, text=label).grid(row=index, column=0, sticky="w", padx=(0, 8))
            value = tk.StringVar(master=self.window, value=EMPTY)
            ttk.Label(outputs, textvariable=value, width=8, anchor="center", style="Reading.TLabel").grid(
                row=index, column=1, padx=4
            )
            self.outputs.append(value)
            for column, enabled in enumerate((True, False), start=2):
                button = ttk.Button(
                    outputs, text="Ein" if enabled else "Aus",
                    command=lambda channel=index, level=enabled: self.switch_output(channel, level)
                )
                button.grid(row=index, column=column, padx=4, pady=2)
                self.output_buttons.append(button)

    def select_axis(self, _event=None):
        self.stop_motion()
        self.snapshot = None
        self.set_link(self.link)

    def set_link(self, link: ManualLink | None):
        if self.link is not link:
            self.stop_motion()
            self.snapshot = None
            self.link = link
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
            state is not None and state.drives_enabled is True and state.safe_drive_group and
            not self.home_running and self.drive_pending is None and
            (state.slot != FIFTH_DRIVER_INDEX or state.fifth_enabled is True)
        )

    def set_home_running(self, running: bool):
        if self.home_running != running:
            self.home_running = running
            self.axis_chooser.configure(state="disabled" if running else "readonly")
            self.show(self.snapshot)

    def show_temperatures(self, snapshot: Snapshot | None):
        readings = (None,) * len(AXES)
        if snapshot is None:
            status = "Mit der RC2_4A-Firmware verbinden."
        elif snapshot.measurements is not None:
            readings = snapshot.measurements.temperatures_centi
            status = "Kein Messwert für Achsen ohne erreichbaren MCP9808." if None in readings else ""
        elif snapshot.supports_measurements:
            status = "Temperaturmessung im Stillstand."
        else:
            status = "Diese Firmware liefert keine Temperaturdaten."
        for indicator, reading in zip(self.temperatures, readings):
            indicator.set("Kein Wert" if reading is None else f"{reading / 100:.1f}".replace(".", ","))
        self.temperature_status.set(status)

    def show(self, snapshot: Snapshot | None):
        self.snapshot = snapshot
        if self.temperatures:
            self.show_temperatures(snapshot)
        values = self.profile[self.axis.get()]
        manual_zero = uses_manual_zero(self.axis.get(), values)
        self.bounds.set(f"Softwaregrenzen  {values['minimum'] or EMPTY}  bis  {values['maximum'] or EMPTY}  {values['einheit']}")
        drives_enabled = snapshot.drives_enabled if snapshot is not None else None
        safe_drive_group = snapshot is not None and snapshot.safe_drive_group
        if (
            drives_enabled is None or self.drive_pending == drives_enabled or
            monotonic() >= self.drive_deadline
        ):
            self.drive_pending = None
        can_move = (
            self.axis_drive_ready() and self.link is not None and snapshot.supports_ramps and
            snapshot.slot == SLOTS.index(values["steckplatz"]) - 1
        )
        if self.reference_request is not None and (
            not can_move or
            (snapshot.request_id == self.reference_request and snapshot.status not in REFERENCE_ACTIVE)
        ):
            self.stop_motion()
        if self.brake_request is not None and (
            not can_move or (snapshot.request_id == self.brake_request and snapshot.status != "BREMST")
        ):
            self.stop_motion()
        self.drive_action.set("Antriebe aus" if drives_enabled else "Antriebe ein")
        self.drive_button.configure(
            state="normal" if (safe_drive_group or drives_enabled is True) and
            self.link is not None and self.drive_pending is None
            else "disabled"
        )
        if self.drive_pending is not None:
            self.drive_status.set("Schaltbefehl läuft …")
        elif not safe_drive_group:
            self.drive_status.set("Antriebe ausschalten · ältere Firmware" if drives_enabled else
                                  "Für die Antriebsfreigabe aktualisierte Firmware verbinden")
        elif drives_enabled:
            self.drive_status.set("Antriebe ein")
        else:
            self.drive_status.set("Antriebe aus · Haltemoment freigegeben")
        referenced = self.referenced()
        if referenced:
            scale = limit_value(values["schritte_pro_einheit"])
            self.position.set(f"{snapshot.steps / scale:.8g} {values['einheit']} · aus Schritten")
        else:
            self.position.set("Keine referenzierte Position")
        self.status.set(STATUS_TEXT.get(snapshot.status, snapshot.status) if snapshot else "Mit der aktualisierten RC2_4A-Firmware verbinden.")
        moving = snapshot is not None and snapshot.status in MOTION_ACTIVE
        idle_for_zero = (
            can_move and not moving and not self.held and self.reference_request is None and self.brake_request is None
        )
        if self.axis.get() == "A5":
            self.reference_button.grid_remove()
            self.zero_button.grid(column=0, columnspan=3)
            self.zero_button.configure(text="Position als Nullpunkt setzen")
            supports_manual_zero = snapshot is not None and snapshot.supports_manual_zero
            can_zero = manual_zero and idle_for_zero and supports_manual_zero
            self.zero_button.configure(state="normal" if can_zero else "disabled")
            if snapshot is not None and not supports_manual_zero:
                self.status.set("Für den manuellen Nullpunkt die aktualisierte Firmware aufspielen.")
            elif can_zero and not referenced:
                self.status.set("A5 im Stillstand am gewählten mechanischen Nullpunkt nullen.")
        else:
            self.zero_button.grid_remove()
            self.reference_button.grid(columnspan=3)
            self.reference_button.configure(
                state="normal" if idle_for_zero else "disabled"
            )
        can_jog = can_move and referenced and self.reference_request is None and self.brake_request is None
        for button in self.jog_buttons:
            button.configure(state="normal" if can_jog else "disabled")
        if self.reference_request is not None:
            self.jog_hint.set("Referenzfahrt läuft. Mit Stopp abbrechen.")
        elif self.brake_request is not None:
            self.jog_hint.set("Achse bremst. Stopp unterbricht die Schrittausgabe sofort.")
        elif can_jog:
            self.jog_hint.set(f"{self.axis.get()} mit − oder + verfahren. Taste gedrückt halten.")
        elif snapshot is None:
            self.jog_hint.set("Für den Handbetrieb zuerst den Controller verbinden.")
        elif not snapshot.supports_ramps:
            self.jog_hint.set("Für den Handbetrieb mit Rampen die aktualisierte Firmware aufspielen.")
        elif values["steckplatz"] == EMPTY:
            self.jog_hint.set("In Einstellungen einen Treiberplatz für die gewählte Achse zuweisen.")
        elif values["steckplatz"] == "E1" and snapshot.fifth_enabled is None:
            self.jog_hint.set("Für Steller 5 die aktualisierte Firmware aufspielen.")
        elif drives_enabled is False:
            self.jog_hint.set("Für − und + zuerst Antriebe ein wählen.")
        elif values["steckplatz"] == "E1" and snapshot.fifth_enabled is False:
            self.jog_hint.set("Steller 5 ist aus. Nach der Zuweisung die Antriebe neu freigeben.")
        elif can_move:
            if manual_zero:
                self.jog_hint.set("Für − und + zuerst den Nullpunkt setzen.")
            else:
                self.jog_hint.set("Referenzfahrt starten. Der zweite Schalterkontakt setzt die Position auf 0.")
        else:
            self.jog_hint.set("Die Fahrfreigabe der gewählten Achse steht aus.")
        for button in self.capture_buttons:
            button.configure(
                state="normal" if can_jog and not moving and not self.held and monotonic() >= self.capture_after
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

    def set_manual_zero(self):
        axis = self.axis.get()
        values = self.profile[axis]
        state = self.snapshot
        if (
            state is None or self.link is None or self.held or self.reference_request is not None or
            self.brake_request is not None or state.status in MOTION_ACTIVE or
            not uses_manual_zero(axis, values) or not state.supports_manual_zero or
            not self.axis_drive_ready() or state.slot != SLOTS.index(values["steckplatz"]) - 1
        ):
            return
        try:
            motion_arguments(axis, values, home=False, direction=1)
        except (ValueError, OverflowError) as error:
            self.report.set(str(error))
            return
        self.report.set("")
        self.link.set_zero(state.slot, reference_signature(axis, values))

    def start_motion(self, home: bool, direction: int):
        if (
            self.link is None or self.snapshot is None or self.held or self.reference_request is not None or
            self.brake_request is not None or not self.snapshot.supports_ramps or
            (not home and not self.referenced())
        ):
            return "break"
        if self.snapshot.status in MOTION_ACTIVE:
            return "break"
        if not self.axis_drive_ready():
            return "break"
        axis = self.axis.get()
        if self.snapshot.slot != SLOTS.index(self.profile[axis]["steckplatz"]) - 1:
            return "break"
        try:
            arguments = motion_arguments(axis, self.profile[axis], home=home, direction=direction)
            rise, fall = (ramp_time(self.profile[axis][field]) for field in RAMP_FIELDS)
        except (ValueError, OverflowError) as error:
            self.report.set(str(error))
            return "break"
        self.report.set("")
        request_id = self.link.start(arguments, (rise, fall))
        if home:
            self.reference_request = request_id
            self.show(self.snapshot)
        else:
            self.held = True
            self.active_motion_button = self.jog_buttons[int(direction > 0)]
            self.active_motion_button.state(["pressed"])
        self.renew_motion()
        return "break"

    def renew_motion(self):
        self.lease_timer = None
        if not self.held and self.reference_request is None and self.brake_request is None:
            return
        if self.link is not None and self.link.renew():
            self.lease_timer = self.window.after(60, self.renew_motion)
        else:
            self.stop_motion()
            self.report.set("Fahrfreigabe abgelaufen.")

    def stop_jog(self, _event=None):
        if self.held:
            return self.stop_motion()

    def release_jog(self, _event=None):
        if not self.held or self.link is None:
            return "break"
        self.brake_request = self.link.brake()
        if self.brake_request is None:
            return self.stop_motion()
        self.held = False
        self.active_motion_button.state(["!pressed"])
        self.active_motion_button = None
        self.show(self.snapshot)
        return "break"

    def stop_motion(self, _event=None):
        if self.home_running:
            if _event is not None and _event.type == tk.EventType.FocusOut:
                self.window.after_idle(self.stop_home_on_focus_loss)
            else:
                self.stop_home()
            return "break"
        if self.held or self.reference_request is not None or self.brake_request is not None:
            self.capture_after = monotonic() + .35
        self.held = False
        self.reference_request = None
        self.brake_request = None
        if self.active_motion_button is not None:
            self.active_motion_button.state(["!pressed"])
            self.active_motion_button = None
        if self.lease_timer is not None:
            self.window.after_cancel(self.lease_timer)
            self.lease_timer = None
        if self.link is not None:
            self.link.stop()
        return "break"

    def stop_home_on_focus_loss(self):
        if self.home_running:
            focus = self.window.focus_displayof()
            if focus is None or focus.winfo_toplevel() != self.window:
                self.stop_home()

    def capture(self, field: str):
        if (
            not self.referenced() or self.held or self.reference_request is not None or
            self.brake_request is not None or self.snapshot.status in MOTION_ACTIVE or
            monotonic() < self.capture_after
        ):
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
        if enabled is None or (enabled is False and not self.snapshot.safe_drive_group):
            return
        self.stop_motion()
        self.drive_pending = not enabled
        self.drive_deadline = monotonic() + 1.0
        include_fifth = self.snapshot.fifth_enabled is not None and any(
            values["steckplatz"] == "E1" for values in self.profile.values()
        )
        self.link.switch_drives(self.drive_pending, include_fifth=include_fifth)
        self.show(self.snapshot)
