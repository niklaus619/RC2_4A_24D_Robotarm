"""Dialog für die Endschalterprüfung und Achskonfiguration."""

import tkinter as tk
from tkinter import messagebox, ttk

from achsprofil import (
    AXES, DIRECTIONS, DRIVE_FIELDS, EMPTY, ENDSTOP_LABELS, ENDSTOPS, FIELDS,
    INPUT_PINS, MAPPINGS, SEEK_DIRECTIONS, SLOT_IDS, SLOT_LABELS, UNITS,
    blank_profile, load_profile, profile_path, save_profile,
)


class AchsInbetriebnahme:
    def __init__(self, parent: tk.Tk, on_close):
        self.path = profile_path()
        self.window = tk.Toplevel(parent)
        self.window.title("RC2_4A · Einstellungen")
        self.window.protocol("WM_DELETE_WINDOW", on_close)
        self.live_levels = {}
        self.raw = {pin: tk.StringVar(master=self.window, value=EMPTY) for pin in INPUT_PINS}
        self.live_message = tk.StringVar(master=self.window)
        self.save_message = tk.StringVar(master=self.window)
        try:
            profile = load_profile(self.path)
        except (OSError, ValueError) as error:
            profile = blank_profile()
            self.save_message.set(f"Achsprofil konnte nicht geöffnet werden: {error}")

        content = ttk.Frame(self.window, padding=16)
        content.pack(fill="both", expand=True)
        live = ttk.LabelFrame(content, text="Endschalter-Eingänge live", padding=10)
        live.pack(fill="x", pady=(0, 12))
        for column, pin in enumerate(INPUT_PINS):
            live.columnconfigure(column, weight=1)
            ttk.Label(live, text=pin).grid(row=0, column=column)
            ttk.Label(live, textvariable=self.raw[pin], width=7, anchor="center").grid(row=1, column=column)
        ttk.Label(live, textvariable=self.live_message, wraplength=610).grid(
            row=2, column=0, columnspan=len(INPUT_PINS), sticky="w", pady=(8, 0)
        )

        axes = ttk.LabelFrame(content, text="Achsprofil", padding=10)
        axes.pack(fill="x")
        headings = ("Achse", *ENDSTOP_LABELS, "Einheit", "Software-Min.", "Software-Max.")
        for column, heading in enumerate(headings):
            ttk.Label(axes, text=heading).grid(row=0, column=column, sticky="w", padx=4)
        self.values = {}
        self.switch_states = {}
        for row, axis in enumerate(AXES, start=1):
            ttk.Label(axes, text="A5 · Greifer" if axis == "A5" else axis).grid(row=row, column=0, sticky="nw", padx=4)
            self.values[axis] = {
                field: tk.StringVar(master=self.window, value=profile[axis][field]) for field in FIELDS
            }
            self.values[axis]["steckplatz"].set(SLOT_LABELS[profile[axis]["steckplatz"]])
            for column, field in enumerate(ENDSTOPS, start=1):
                cell = ttk.Frame(axes)
                cell.grid(row=row, column=column, sticky="ew", padx=4, pady=3)
                value = self.values[axis][field]
                ttk.Combobox(cell, textvariable=value, values=MAPPINGS, width=13, state="readonly").pack(fill="x")
                state = tk.StringVar(master=self.window, value=EMPTY)
                ttk.Label(cell, textvariable=state).pack(anchor="w")
                self.switch_states[axis, field] = state
                value.trace_add("write", self.update_switch_states)
            ttk.Combobox(
                axes, textvariable=self.values[axis]["einheit"], values=UNITS, width=5, state="readonly"
            ).grid(row=row, column=4, sticky="nw", padx=4, pady=3)
            for column, field in enumerate(("minimum", "maximum"), start=5):
                ttk.Entry(axes, textvariable=self.values[axis][field], width=12).grid(
                    row=row, column=column, sticky="nw", padx=4, pady=3
                )

        drives = ttk.LabelFrame(content, text="Antrieb und Inbetriebnahme", padding=10)
        drives.pack(fill="x", pady=(10, 8))
        headers = ("Achse", "Treiberplatz", "Schritte / Einheit", "Jograte (Schr./s)", "Messweg", "Motor-DIR", "Ref.-Richtung")
        for column, heading in enumerate(headers):
            ttk.Label(drives, text=heading).grid(row=0, column=column, sticky="w", padx=4)
        choices = {"steckplatz": tuple(SLOT_LABELS.values()), "richtung": DIRECTIONS, "referenzrichtung": SEEK_DIRECTIONS}
        for row, axis in enumerate(AXES, start=1):
            ttk.Label(drives, text=axis).grid(row=row, column=0, sticky="w", padx=4)
            for column, field in enumerate(DRIVE_FIELDS, start=1):
                value = self.values[axis][field]
                if field in choices:
                    editor = ttk.Combobox(drives, textvariable=value, values=choices[field], width=10, state="readonly")
                else:
                    editor = ttk.Entry(drives, textvariable=value, width=12)
                editor.grid(row=row, column=column, sticky="w", padx=4, pady=2)
        ttk.Button(content, text="Achsprofil speichern", command=self.save).pack(anchor="w")
        ttk.Label(content, textvariable=self.save_message, wraplength=660).pack(anchor="w", pady=(6, 0))

    def show_inputs(self, bits: str):
        self.live_levels = dict(zip(INPUT_PINS, ("HIGH" if bit == "1" else "LOW" for bit in bits)))
        for pin, indicator in self.raw.items():
            indicator.set(self.live_levels.get(pin, EMPTY))
        if bits:
            self.live_message.set("Schalter einzeln von Hand drücken und loslassen. Den Pegel beim Drücken zuweisen.")
        else:
            self.live_message.set("Für Live-Werte die aktualisierte RC2_4A-Firmware aufspielen und verbinden.")
        self.update_switch_states()

    def update_switch_states(self, *_):
        for (axis, field), state in self.switch_states.items():
            pin, _, active_level = self.values[axis][field].get().partition(" ")
            actual = self.live_levels.get(pin)
            state.set(EMPTY if actual is None else "Betätigt" if actual == active_level else "Frei")

    def save(self):
        profile = {
            axis: {field: value.get().strip() for field, value in row.items()}
            for axis, row in self.values.items()
        }
        for row in profile.values():
            row["steckplatz"] = SLOT_IDS[row["steckplatz"]]
        try:
            save_profile(self.path, profile)
        except (OSError, ValueError) as error:
            messagebox.showerror("Achsprofil konnte nicht gespeichert werden", str(error), parent=self.window)
            return
        self.save_message.set(f"Gespeichert in {self.path}")
