"""Dialog für die Endschalterprüfung und Achskonfiguration."""

import tkinter as tk
from tkinter import messagebox, ttk

from achsprofil import (
    AXES, DIRECTIONS, DRIVE_FIELDS, EMPTY, ENDSTOP_LABELS, ENDSTOPS, FIELDS,
    INPUT_PINS, MAPPINGS, MAX_JOG_RATE, MAX_PRODUCTION_RATE, RAMP_FIELDS, SEEK_DIRECTIONS, SLOT_IDS, SLOT_LABELS, UNITS,
    blank_profile, load_profile, profile_path, ramp_time, save_profile,
)
from oberflaeche import BACKGROUND, ScrollPage, add_signature, wrap_label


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

        page = ScrollPage(self.window)
        content = page.content
        ttk.Label(content, text="Einstellungen", style="Title.TLabel").pack(anchor="w", pady=(0, 10))
        live = ttk.LabelFrame(content, text="Endschalter-Eingänge live", padding=10)
        live.pack(fill="x", pady=(0, 12))
        for column, pin in enumerate(INPUT_PINS):
            live.columnconfigure(column, weight=1)
            ttk.Label(live, text=pin).grid(row=0, column=column)
            ttk.Label(live, textvariable=self.raw[pin], width=7, anchor="center",
                      style="Reading.TLabel").grid(row=1, column=column, sticky="ew", padx=3, pady=(3, 0))
        message = ttk.Label(live, textvariable=self.live_message, wraplength=610, style="Muted.TLabel")
        message.grid(row=2, column=0, columnspan=len(INPUT_PINS), sticky="ew", pady=(8, 0))
        wrap_label(message, 680, inset=20)

        axes = ttk.LabelFrame(content, text="Achsprofil", padding=10)
        axes.pack(fill="x")
        headings = ("Achse", *ENDSTOP_LABELS, "Einheit", "Software-Min.", "Software-Max.")
        for column, heading in enumerate(headings):
            axes.columnconfigure(column, weight=int(column > 0))
            ttk.Label(axes, text=heading, style="Strong.TLabel").grid(
                row=0, column=column, sticky="w", padx=4, pady=(0, 4)
            )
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
            ).grid(row=row, column=4, sticky="new", padx=4, pady=3)
            for column, field in enumerate(("minimum", "maximum"), start=5):
                ttk.Entry(axes, textvariable=self.values[axis][field], width=12).grid(
                    row=row, column=column, sticky="new", padx=4, pady=3
                )

        drives = ttk.LabelFrame(content, text="Antrieb und Inbetriebnahme", padding=10)
        drives.pack(fill="x", pady=(10, 8))
        jog_limit = f"{MAX_JOG_RATE:,}".replace(",", ".")
        production_limit = f"{MAX_PRODUCTION_RATE:,}".replace(",", ".")
        headers = ("Achse", "Treiberplatz", "Schritte /\nEinheit", f"Jograte\nmax. {jog_limit} Schr./s",
                   f"Produktionsgeschw.\nmax. {production_limit} Schr./s", "Messweg", "Motor-DIR",
                   "Ref.-Richtung", "Rampeneditor")
        for column, heading in enumerate(headers):
            drives.columnconfigure(column, weight=int(column > 0))
            ttk.Label(drives, text=heading, style="Strong.TLabel").grid(
                row=0, column=column, sticky="sw", padx=4, pady=(0, 4)
            )
        choices = {"steckplatz": tuple(SLOT_LABELS.values()), "richtung": DIRECTIONS, "referenzrichtung": SEEK_DIRECTIONS}
        self.ramp_labels = {}
        for row, axis in enumerate(AXES, start=1):
            ttk.Label(drives, text=axis).grid(row=row, column=0, sticky="w", padx=4)
            for column, field in enumerate(DRIVE_FIELDS, start=1):
                value = self.values[axis][field]
                if field in choices:
                    editor = ttk.Combobox(drives, textvariable=value, values=choices[field], width=9, state="readonly")
                else:
                    editor = ttk.Entry(drives, textvariable=value, width=8)
                editor.grid(row=row, column=column, sticky="ew", padx=4, pady=2)
            self.ramp_labels[axis] = tk.StringVar(master=self.window, value=self.ramp_summary(axis))
            ttk.Button(drives, textvariable=self.ramp_labels[axis], command=lambda selected=axis: self.edit_ramp(selected)).grid(
                row=row, column=len(headers) - 1, sticky="ew", padx=4, pady=2
            )
        footer = ttk.Frame(self.window, style="Page.TFrame", padding=(18, 8, 18, 12))
        footer.pack(side="bottom", before=page, fill="x")
        save = ttk.Button(footer, text="Achsprofil speichern", command=self.save, style="Primary.TButton")
        save.pack(side="left")
        message = ttk.Label(footer, textvariable=self.save_message, wraplength=300, style="Page.TLabel")
        message.pack(side="left", fill="x", expand=True, padx=(12, 0))
        wrap_label(message, 660, inset=save.winfo_reqwidth() + 48)
        page.fit()

    def ramp_summary(self, axis: str) -> str:
        rise, fall = (self.values[axis][field].get() for field in RAMP_FIELDS)
        return f"{rise} / {fall} ms"

    def edit_ramp(self, axis: str):
        dialog = tk.Toplevel(self.window)
        dialog.title(f"{axis} · Rampeneditor")
        dialog.transient(self.window)
        dialog.configure(background=BACKGROUND)
        add_signature(dialog)
        content = ttk.Frame(dialog, padding=16, style="Page.TFrame")
        content.pack(fill="both", expand=True)
        content.columnconfigure(1, weight=1)
        ttk.Label(content, text=f"{axis} · Rampeneditor", style="Title.TLabel").grid(
            row=0, columnspan=2, sticky="w", pady=(0, 10)
        )
        values = [tk.StringVar(master=dialog, value=self.values[axis][field].get()) for field in RAMP_FIELDS]
        for index, (label, value) in enumerate(zip(("Anfahrzeit (ms)", "Bremszeit (ms)"), values), start=1):
            ttk.Label(content, text=label, style="Page.TLabel").grid(
                row=index, column=0, sticky="w", padx=(0, 12), pady=4
            )
            ttk.Entry(content, textvariable=value, width=10).grid(row=index, column=1, sticky="ew", pady=4)
        ttk.Label(content, text="0 ms deaktiviert die jeweilige Rampe.", style="Page.TLabel").grid(
            row=3, columnspan=2, sticky="w", pady=4
        )

        def apply():
            try:
                times = [ramp_time(value.get()) for value in values]
            except ValueError as error:
                messagebox.showerror("Ungültige Rampenzeit", str(error), parent=dialog)
                return
            for field, value in zip(RAMP_FIELDS, times):
                self.values[axis][field].set(str(value))
            self.ramp_labels[axis].set(self.ramp_summary(axis))
            dialog.destroy()

        ttk.Button(content, text="Übernehmen", command=apply, style="Primary.TButton").grid(
            row=4, column=1, sticky="e", pady=(10, 0)
        )
        dialog.update_idletasks()
        dialog.minsize(dialog.winfo_reqwidth(), dialog.winfo_reqheight())
        dialog.grab_set()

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
