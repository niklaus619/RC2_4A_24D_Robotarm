"""Teach-Fenster mit Achs-Jog, kartesischem Jog und Punktaufnahme."""

from time import monotonic
import tkinter as tk
from tkinter import font, messagebox, ttk

from achsprofil import SLOTS, limit_value
from home_all import JOB_ACTIVE, TEACH_AXES, teach_pose
from inform_job import JobMove, JobOutput, JobWait, OUTPUT_LABELS
from kinematik import jog_arguments, load_geometry
from manuell import Handbetrieb, job_fault_text
from oberflaeche import scrollbar_feed, wrap_label


class TeachBetrieb(Handbetrieb):
    title = "Teach-Betrieb"

    def __init__(self, parent, on_close, link, snapshot, job, open_job, capture, delete_point):
        self.open_job = open_job
        self.capture_point = capture
        self.delete_point = delete_point
        self.job = job
        self.cart_jog = None
        self.cart_request = None
        self.cart_message = ""
        self.snapshot_at = 0.0
        super().__init__(parent, on_close, link, snapshot)
        self.update_job(job)

    def build_extras(self, content):
        modes = ttk.LabelFrame(content, text="Koordinatensystem", padding=(10, 4))
        modes.pack(fill="x", before=self.jog, pady=(0, 8))
        self.mode = tk.StringVar(master=self.window, value="Achsen")
        for name in ("Achsen", "Global", "TCP"):
            ttk.Radiobutton(modes, text=name, value=name, variable=self.mode,
                            command=self.change_mode).pack(side="left", padx=(0, 12))
        for button in self.capture_buttons:
            button.grid_remove()

        self.cartesian = ttk.LabelFrame(content, text="Kartesisch verfahren", padding=10)
        self.cartesian.columnconfigure((1, 2), weight=1, uniform="cartesian")
        self.step = tk.StringVar(master=self.window, value="1")
        self.cart_position = tk.StringVar(master=self.window)
        self.cart_status = tk.StringVar(master=self.window)
        position = ttk.Label(self.cartesian, textvariable=self.cart_position, style="Position.TLabel", wraplength=480)
        position.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 6))
        wrap_label(position, 660, inset=20)
        ttk.Label(self.cartesian, text="Schrittweite (mm)").grid(row=1, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(self.cartesian, textvariable=self.step, width=7).grid(row=1, column=1, sticky="w", padx=3)
        ttk.Button(self.cartesian, text="Stopp", command=self.stop_motion, style="Stop.TButton").grid(
            row=1, column=2, sticky="ew", padx=3
        )
        self.cart_buttons = []
        for axis, name in enumerate("XYZ"):
            ttk.Label(self.cartesian, text=name).grid(row=axis + 2, column=0, sticky="w")
            for column, sign in enumerate((-1, 1), start=1):
                button = ttk.Button(self.cartesian, text="−" if sign < 0 else "+", style="Jog.TButton")
                button.grid(row=axis + 2, column=column, padx=3, pady=2, sticky="ew")
                button.bind("<ButtonPress-1>", lambda event, i=axis, d=sign: self.start_cartesian(event, i, d))
                button.bind("<ButtonRelease-1>", self.release_cartesian)
                button.bind("<Leave>", self.release_cartesian)
                self.cart_buttons.append(button)
        status = ttk.Label(self.cartesian, textvariable=self.cart_status, wraplength=480)
        status.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        wrap_label(status, 560, inset=20)

        points = self.points = ttk.LabelFrame(content, text="Teach-Punkte", padding=10)
        points.pack(fill="both", expand=True, pady=(10, 0))
        self.job_title = tk.StringVar(master=self.window)
        self.point_status = tk.StringVar(master=self.window)
        title = ttk.Label(points, textvariable=self.job_title, style="Strong.TLabel", wraplength=480)
        title.pack(fill="x")
        wrap_label(title, 560, inset=20)
        actions = ttk.Frame(points)
        actions.pack(fill="x", pady=(4, 6))
        ttk.Button(actions, text="INFORM-Datei laden …", command=self.choose_job).pack(side="left")
        self.record_button = ttk.Button(actions, text="Teach-Punkt speichern", command=self.record,
                                        style="Primary.TButton")
        self.record_button.pack(side="right")
        self.move_type = ttk.Combobox(actions, values=("MoveJ", "MoveL"), width=7, state="readonly")
        self.move_type.current(0)
        self.move_type.pack(side="right", padx=6)
        outputs = ttk.Frame(points)
        outputs.pack(fill="x", pady=(0, 6))
        self.output_choice = ttk.Combobox(outputs, values=(*OUTPUT_LABELS.values(), "Pause"), width=9, state="readonly")
        self.output_choice.current(0)
        self.output_choice.pack(side="left")
        self.output_choice.bind("<<ComboboxSelected>>", self.update_action_fields)
        self.output_action = ttk.Combobox(outputs, values=("Ein", "Aus"), width=5, state="readonly")
        self.output_action.current(0)
        self.output_action.pack(side="left", padx=6)
        self.pause_fields = ttk.Frame(outputs)
        self.pause_ms = tk.StringVar(master=self.window, value="1000")
        ttk.Entry(self.pause_fields, textvariable=self.pause_ms, width=7).pack(side="left")
        ttk.Label(self.pause_fields, text="ms").pack(side="left", padx=(4, 0))
        self.record_output_button = ttk.Button(outputs, text="Schaltpunkt hinzufügen", command=self.record_action)
        self.record_output_button.pack(side="left")
        self.delete_button = ttk.Button(outputs, text="Teach-Punkt löschen", command=self.delete_selected)
        self.delete_button.pack(side="right")
        hint = ttk.Label(points, text="Nach der markierten Zeile einfügen oder ans Ende anhängen.",
                         wraplength=480, style="Muted.TLabel")
        hint.pack(fill="x", pady=(0, 6))
        wrap_label(hint, 560, inset=20)
        listing = ttk.Frame(points)
        listing.pack(fill="both", expand=True)
        self.table = ttk.Treeview(listing, columns=("aktion", *TEACH_AXES), show="tree headings", height=4,
                                  selectmode="browse")
        measure = font.nametofont("TkDefaultFont", self.window).measure
        self.table.heading("#0", text="Punkt")
        self.table.column("#0", width=measure("Punkt") + 24, stretch=False)
        self.table.heading("aktion", text="Aktion")
        action_width = measure("Warten 5000 ms") + 18
        self.table.column("aktion", width=action_width, minwidth=action_width)
        axis_width = measure("−999.999 mm") + 16
        for axis in TEACH_AXES:
            self.table.heading(axis, text=axis)
            self.table.column(axis, width=axis_width, minwidth=axis_width, anchor="e")
        scroll = ttk.Scrollbar(listing, orient="vertical", command=self.table.yview)
        xbar = ttk.Scrollbar(listing, orient="horizontal", command=self.table.xview)
        listing.rowconfigure(0, weight=1)
        listing.columnconfigure(0, weight=1)
        scroll.grid(row=0, column=1, sticky="ns")
        xbar.grid(row=1, column=0, sticky="ew")
        self.table.configure(yscrollcommand=scrollbar_feed(scroll), xscrollcommand=scrollbar_feed(xbar))
        self.table.grid(row=0, column=0, sticky="nsew")
        self.table.bind("<<TreeviewSelect>>", self.refresh_delete_button)
        status = ttk.Label(points, textvariable=self.point_status, wraplength=480)
        status.pack(fill="x", pady=(4, 0))
        wrap_label(status, 560, inset=20)
        self.geometry = None
        try:
            self.geometry = load_geometry(self.profile)
            self.geometry_error = ""
        except (OSError, ValueError, OverflowError) as error:
            self.geometry_error = str(error)

    def update_job(self, job):
        self.job = job
        self.job_title.set(job.name if job else "Keine INFORM-Datei geladen")
        self.table.delete(*self.table.get_children())
        if job is not None:
            for index, step in enumerate(job.steps, start=1):
                if isinstance(step, JobMove):
                    values = ("MoveL" if step.linear else "MoveJ", *(self.axis_value(axis, steps)
                                                                   for axis, steps in zip(TEACH_AXES, step.steps)))
                else:
                    values = (step.label,)
                item = self.table.insert("", "end", text=str(index), values=values)
                self.table.see(item)
        self.refresh_controls()
        self.refresh_delete_button()

    def axis_value(self, axis, steps):
        values = self.profile[axis]
        conversion = limit_value(values["schritte_pro_einheit"])
        return f"{steps / conversion:.3f} {values['einheit']}" if conversion else str(steps)

    def choose_job(self):
        self.stop_motion()
        self.open_job(parent=self.window)

    def change_mode(self):
        self.stop_motion()
        self.cart_message = ""
        if self.mode.get() == "Achsen":
            self.cartesian.pack_forget()
            self.jog.pack(fill="x", before=self.points)
        else:
            self.jog.pack_forget()
            self.cartesian.pack(fill="x", before=self.points)
        self.refresh_controls()

    def idle_pose(self):
        state = self.snapshot
        if (
            self.link is None or state is None or not state.supports_jobs or not state.drives_enabled or
            not state.safe_drive_group or
            self.drive_pending is not None or state.pose is None or state.job_status in JOB_ACTIVE or
            self.held or self.reference_request is not None or self.brake_request is not None or
            self.cart_request is not None or monotonic() < self.capture_after or
            monotonic() - self.snapshot_at >= .4
        ):
            raise ValueError("Für die Punktaufnahme oder kartesische Fahrt müssen die Antriebe freigegeben sein und alle Achsen stillstehen.")
        if not state.fifth_enabled and any(self.profile[axis]["steckplatz"] == SLOTS[-1] for axis in TEACH_AXES):
            raise ValueError("Steller 5 für die zugewiesene Achse freigeben.")
        return teach_pose(self.profile, state)

    def show(self, snapshot):
        self.snapshot_at = monotonic() if snapshot is not None else 0
        super().show(snapshot)
        if self.cart_request is not None:
            if snapshot is None or not snapshot.drives_enabled or not snapshot.safe_drive_group:
                self.stop_motion()
                self.cart_message = "Kartesische Fahrt abgebrochen. Antriebsfreigabe oder Status fehlt."
            elif snapshot.job_id == self.cart_request and snapshot.job_status == "DONE":
                self.cart_request = None
                self.move_cartesian()
            elif snapshot.job_id == self.cart_request and snapshot.job_status not in JOB_ACTIVE:
                self.stop_motion()
                self.cart_message = job_fault_text(snapshot.job_status, self.profile)
            elif snapshot.request_id == self.cart_request and snapshot.job_id != self.cart_request:
                self.stop_motion()
                self.cart_message = "Die Steuerung hat den kartesischen Start nicht bestätigt."
        self.refresh_controls()

    def update_action_fields(self, _event=None):
        if self.output_choice.get() == "Pause":
            self.output_action.pack_forget()
            self.pause_fields.pack(side="left", padx=6, before=self.record_output_button)
            self.record_output_button.configure(text="Pause hinzufügen")
        else:
            self.pause_fields.pack_forget()
            self.output_action.pack(side="left", padx=6, before=self.record_output_button)
            self.record_output_button.configure(text="Schaltpunkt hinzufügen")

    def record_action(self):
        if self.job is None or not self.job.home_all:
            return
        if self.output_choice.get() == "Pause":
            duration = self.pause_ms.get().strip()
            try:
                if not duration.isascii() or not duration.isdecimal():
                    raise ValueError()
                action = JobWait(int(duration))
            except ValueError:
                messagebox.showerror("Ungültige Pause", "Eine ganze Anzahl Millisekunden ab 0 eingeben.",
                                     parent=self.window)
                return
        else:
            channel = tuple(OUTPUT_LABELS)[self.output_choice.current()]
            action = JobOutput(channel, self.output_action.current() == 0)
        selection = self.table.selection()
        after = self.table.index(selection[0]) if selection else None
        self.capture_point(self.job, self.profile, action, after=after)

    def refresh_delete_button(self, _event=None):
        can_delete = self.job is not None and self.job.home_all and self.table.selection()
        self.delete_button.configure(state="normal" if can_delete else "disabled")

    def delete_selected(self):
        job = self.job
        selection = self.table.selection()
        if job is None or not job.home_all or not selection:
            return
        index = self.table.index(selection[0])
        if messagebox.askyesno("Teach-Punkt löschen", f"Punkt {index + 1} aus {job.name} löschen?",
                               default=messagebox.NO, parent=self.window):
            self.delete_point(job, index)

    def refresh_controls(self):
        try:
            pose = self.idle_pose()
            reason = ""
        except ValueError as error:
            pose, reason = None, str(error)
        job_loaded = self.job is not None and self.job.home_all
        can_record = job_loaded and pose is not None
        self.record_button.configure(state="normal" if can_record else "disabled")
        self.record_output_button.configure(state="normal" if job_loaded else "disabled")
        self.point_status.set(
            f"{len(self.job.steps)} Punkte gespeichert." if can_record else
            "Eine RC2-Jobdatei laden, um Punkte aufzunehmen." if not job_loaded else reason
        )
        position = "TCP-Position · —"
        if self.geometry is not None and pose is not None:
            angles = tuple(steps / limit_value(self.profile[axis]["schritte_pro_einheit"])
                           for axis, steps in zip(TEACH_AXES, pose))
            xyz, _ = self.geometry.forward(angles)
            position = "TCP im Weltsystem   " + "   ".join(f"{name} {v:.2f} mm" for name, v in zip("XYZ", xyz))
        self.cart_position.set(position)
        for button in self.cart_buttons:
            enabled = button is self.active_motion_button or (self.geometry is not None and pose is not None)
            button.configure(state="normal" if enabled else "disabled")
        self.cart_status.set(self.geometry_error or self.cart_message or reason or
                             "− oder + gedrückt halten. A4 bleibt für XYZ auf ihrem aktuellen Gelenkwinkel.")

    def record(self):
        try:
            pose = self.idle_pose()
        except ValueError as error:
            self.point_status.set(str(error))
            return
        self.capture_point(self.job, self.profile, pose, linear=self.move_type.get() == "MoveL")

    def start_cartesian(self, event, axis, sign):
        if (
            self.geometry is None or self.mode.get() == "Achsen" or self.cart_jog is not None or
            event.widget.instate(["disabled"])
        ):
            return "break"
        distance = limit_value(self.step.get())
        if distance is None or distance <= 0:
            self.cart_message = "Eine positive kartesische Schrittweite eingeben."
        else:
            self.cart_jog = (axis, sign * distance, self.mode.get() == "TCP")
            self.active_motion_button = event.widget
            self.active_motion_button.state(["pressed"])
            self.move_cartesian()
        self.refresh_controls()
        return "break"

    def release_cartesian(self, event):
        if self.cart_jog is not None and event.widget is self.active_motion_button:
            self.stop_motion()
            self.refresh_controls()
        return "break"

    def move_cartesian(self):
        axis, distance, tool = self.cart_jog
        try:
            pose = self.idle_pose()
            arguments = jog_arguments(self.geometry, self.profile, pose, axis, distance, tool=tool)
            self.cart_request = self.link.start_job(arguments, positioning=True)
        except (ValueError, RuntimeError) as error:
            self.stop_motion()
            self.cart_message = str(error)
        else:
            self.cart_message = "Kartesische Fahrt läuft. Zum Stoppen Taste loslassen."
            if self.lease_timer is None:
                self.renew_motion()

    def renew_motion(self):
        if self.cart_request is None:
            super().renew_motion()
        else:
            self.lease_timer = None
            if monotonic() - self.snapshot_at < .4 and self.link is not None and self.link.renew():
                self.lease_timer = self.window.after(60, self.renew_motion)
            else:
                self.stop_motion()
                self.cart_message = "Fahrfreigabe abgelaufen."
                self.refresh_controls()

    def stop_motion(self, _event=None):
        if self.cart_jog is not None:
            self.capture_after = monotonic() + .35
            self.cart_message = "Kartesische Fahrt gestoppt."
            self.cart_jog = None
            self.cart_request = None
        return super().stop_motion(_event)
