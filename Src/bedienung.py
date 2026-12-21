"""Startdatei der RC2_4A-Bedienoberfläche."""

from collections import deque
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic, monotonic_ns
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from achs_ib import AchsInbetriebnahme
from achsprofil import SLOTS, load_profile, profile_path
from home_all import HOME_AXES, JOB_ACTIVE, TEACH_AXES, home_all_arguments, required_fifth, teach_pose, teach_references
from inform_job import (
    InformJob, JobMove, JobOutput, JobWait, append_cube_waypoint, delete_job_step, insert_job_output, insert_job_wait,
    load_job,
)
from kinematik import linear_segments, load_geometry
from manuell import Handbetrieb, job_fault_text
from manuell_link import ManualLink, Snapshot
from oberflaeche import BACKGROUND, FIELD, ORANGE, TEXT, ScrollPage, configure_theme, scrollbar_feed, wrap_label
from teach_betrieb import TeachBetrieb

try:
    from serial.tools.list_ports import comports
except ModuleNotFoundError as error:
    if error.name != "serial":
        raise
    comports = None
else:
    from roboter_usb import monitor_connection


FACTORY_MODE = "Hersteller-Firmware (passiv)"
RC2_MODE = "RC2_4A-Firmware"


@dataclass(frozen=True)
class LinearMove:
    start: tuple[int, ...]
    segments: tuple[tuple[int, ...], ...]


PreparedStep = tuple[int, ...] | LinearMove | JobOutput | JobWait


def prepare_job_steps(job, profile, geometry, start=(0, 0, 0, 0)) -> deque[PreparedStep]:
    steps = deque()
    segment_count = 0
    for index, step in enumerate(job.steps, start=1):
        if not isinstance(step, JobMove):
            steps.append(step)
            continue
        if step.linear:
            try:
                segments = linear_segments(geometry, profile, start, step.steps)
            except (ValueError, OverflowError) as error:
                raise ValueError(f"MoveL bei Punkt {index}: {error}") from error
            segment_count += len(segments)
            if segment_count > 10_000:
                raise ValueError("Der Job enthält zu viele MoveL-Teilstücke.")
            if segments:
                steps.append(LinearMove(start, tuple(segment.arguments for segment in segments)))
        else:
            steps.append(home_all_arguments(profile, step.steps, production_percent=step.speed_percent))
        start = step.steps
    return steps


class Bedienung:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.events: Queue[tuple[str, str | Snapshot]] = Queue()
        self.stop: Event | None = None
        self.axis_dialog: AchsInbetriebnahme | None = None
        self.manual_dialog: Handbetrieb | None = None
        self.teach_dialog: TeachBetrieb | None = None
        self.manual_link: ManualLink | None = None
        self.snapshot: Snapshot | None = None
        self.snapshot_at = 0.0
        self.current_job: InformJob | None = None
        self.active_job_id: int | None = None
        self.job_name = ""
        self.job_profile = {}
        self.job_steps: deque[PreparedStep] = deque()
        self.job_repeat_steps: tuple[PreparedStep, ...] = ()
        self.job_pending_output: JobOutput | None = None
        self.job_wait_until: int | None = None
        self.job_stopping = False
        self.job_lease_timer = None
        self.input_bits = ""
        root.title("RC2_4A · Bedienoberfläche")
        configure_theme(root)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.port = tk.StringVar()
        self.firmware = tk.StringVar(value=FACTORY_MODE)
        self.connection_status = tk.StringVar(value="Getrennt")
        self.supply_voltage = tk.StringVar(value="Lastversorgung · USB getrennt")
        self.job_summary = tk.StringVar(value="Keine INFORM-Datei geladen")
        self.job_path = tk.StringVar()
        self.job_execution_status = tk.StringVar(value="INFORM-Datei laden, um einen Job auszuführen.")
        self.job_rate_status = tk.StringVar()
        self.home_status = tk.StringVar(value="Home All referenziert A4, danach A1–A3.")

        page = ScrollPage(root, padding=20)
        layout = page.content
        ttk.Label(layout, text="RC2_4A", style="Title.TLabel").pack(anchor="w")

        connection = ttk.LabelFrame(layout, text="USB-Verbindung", padding=12)
        connection.pack(fill="x", pady=(12, 12))
        ttk.Label(connection, text="COM-Port").grid(row=0, column=0, padx=(0, 8))
        self.ports = ttk.Combobox(connection, textvariable=self.port, state="readonly", width=8)
        self.ports.grid(row=0, column=1, sticky="ew")
        self.refresh_button = ttk.Button(connection, text="Aktualisieren", command=self.refresh_ports)
        self.refresh_button.grid(row=0, column=2, padx=8)
        self.connect_button = ttk.Button(connection, text="Verbinden", command=self.connect, style="Primary.TButton")
        self.connect_button.grid(row=0, column=3)
        self.disconnect_button = ttk.Button(connection, text="Trennen", command=self.disconnect, state="disabled")
        self.disconnect_button.grid(row=0, column=4, padx=(8, 0))
        ttk.Label(connection, text="Firmware").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.firmware_choice = ttk.Combobox(
            connection, textvariable=self.firmware, values=(FACTORY_MODE, RC2_MODE), state="readonly", width=1
        )
        self.firmware_choice.grid(row=1, column=1, columnspan=4, sticky="ew", pady=(8, 0))
        status_label = ttk.Label(connection, textvariable=self.connection_status, wraplength=550)
        status_label.grid(row=2, column=0, columnspan=5, sticky="ew", pady=(10, 0))
        wrap_label(status_label, 740, inset=24)
        voltage_label = ttk.Label(connection, textvariable=self.supply_voltage, style="Muted.TLabel", wraplength=500)
        voltage_label.grid(row=3, column=0, columnspan=5, sticky="ew", pady=(4, 0))
        wrap_label(voltage_label, 700, inset=24)
        connection.columnconfigure(1, weight=1)
        self.ports.bind("<<ComboboxSelected>>", lambda _event: self.update_controls())
        modes = ttk.Frame(connection)
        modes.grid(row=4, column=0, columnspan=5, sticky="e", pady=(8, 0))
        self.settings_button = ttk.Button(modes, text="Einstellungen …", command=self.open_axis_dialog)
        self.manual_button = ttk.Button(modes, text="Handbetrieb …", command=self.open_manual_dialog)
        self.teach_button = ttk.Button(modes, text="Teach-Betrieb …", command=self.open_teach_dialog)
        for button in (self.settings_button, self.manual_button, self.teach_button):
            button.pack(side="left", padx=(8, 0))

        jobs = ttk.LabelFrame(layout, text="RC2-Job · Vorschau und Ausführung", padding=12)
        jobs.pack(fill="both", expand=True)
        header = ttk.Frame(jobs)
        header.pack(fill="x")
        self.load_job_button = ttk.Button(header, text="INFORM-Datei laden …", command=self.open_job)
        self.load_job_button.pack(side="right")
        summary = ttk.Label(header, textvariable=self.job_summary, style="Strong.TLabel", wraplength=340)
        summary.pack(side="left", fill="x", expand=True, padx=(0, 8))
        wrap_label(summary, 590, inset=self.load_job_button.winfo_reqwidth() + 8)
        path = ttk.Label(jobs, textvariable=self.job_path, style="Muted.TLabel", wraplength=550)
        path.pack(fill="x", pady=(4, 8))
        wrap_label(path, 850, inset=24)
        preview = ttk.Frame(jobs)
        preview.columnconfigure(0, weight=1)
        preview.rowconfigure(0, weight=1)
        self.preview = tk.Text(preview, wrap="none", height=6, width=1, padx=10, pady=8, font="TkFixedFont",
                               background=FIELD, foreground=TEXT, selectbackground=ORANGE,
                               selectforeground=BACKGROUND, highlightbackground=FIELD,
                               highlightcolor=ORANGE, highlightthickness=1, relief="flat")
        xbar = ttk.Scrollbar(preview, orient="horizontal", command=self.preview.xview)
        ybar = ttk.Scrollbar(preview, orient="vertical", command=self.preview.yview)
        xbar.grid(row=1, column=0, sticky="ew")
        ybar.grid(row=0, column=1, sticky="ns")
        self.preview.configure(state="disabled", xscrollcommand=scrollbar_feed(xbar), yscrollcommand=scrollbar_feed(ybar))
        self.preview.grid(row=0, column=0, sticky="nsew")
        actions = ttk.Frame(jobs)
        actions.pack(fill="x", pady=(0, 8))
        status = ttk.Label(jobs, textvariable=self.job_execution_status, wraplength=520)
        status.pack(fill="x", pady=(0, 8))
        wrap_label(status, 850, inset=24)
        rate_status = ttk.Label(jobs, textvariable=self.job_rate_status, style="Muted.TLabel", wraplength=520)
        rate_status.pack(fill="x", pady=(0, 8))
        wrap_label(rate_status, 850, inset=24)
        self.run_job_button = ttk.Button(actions, text="RC2-Job ausführen", command=self.execute_job,
                                         state="disabled", style="Primary.TButton")
        self.run_job_button.pack(side="right")
        self.repeat_job_button = ttk.Button(actions, text="Dauerlauf starten",
                                            command=lambda: self.execute_job(repeat=True), state="disabled")
        self.repeat_job_button.pack(side="right", padx=(0, 8))
        self.stop_job_button = ttk.Button(actions, text="Job stoppen", command=self.stop_job,
                                          state="disabled", style="Stop.TButton")
        self.stop_job_button.pack(side="right", padx=(0, 8))
        preview.pack(fill="both", expand=True)

        self.refresh_ports()
        page.fit(940, 680)
        root.after(80, self.poll_connection)

    def refresh_ports(self):
        if comports is None:
            self.connection_status.set("Für USB fehlt pySerial. Installation siehe Src/README.md.")
            self.update_controls()
            return
        try:
            devices = [port.device for port in sorted(comports())]
        except OSError as error:
            self.connection_status.set(f"COM-Ports konnten nicht gelesen werden: {error}")
            devices = []
        else:
            self.connection_status.set("Getrennt" if devices else "Kein COM-Port gefunden")
        self.ports.configure(values=devices)
        if self.port.get() not in devices:
            self.port.set(devices[0] if len(devices) == 1 else "")
        self.update_controls()

    def update_controls(self):
        busy = self.stop is not None
        available = comports is not None
        self.ports.configure(state="readonly" if available and not busy else "disabled")
        self.firmware_choice.configure(state="readonly" if available and not busy else "disabled")
        self.refresh_button.configure(state="normal" if available and not busy else "disabled")
        self.connect_button.configure(state="normal" if self.port.get() and not busy else "disabled")
        self.disconnect_button.configure(state="normal" if busy and not self.stop.is_set() else "disabled")
        self.update_job_controls()

    def connect(self):
        device = self.port.get()
        if not device or self.stop is not None:
            return
        self.stop = Event()
        factory = self.firmware.get() == FACTORY_MODE
        self.manual_link = None if factory else ManualLink()
        if self.manual_dialog is not None:
            self.manual_dialog.set_link(self.manual_link)
        if self.teach_dialog is not None:
            self.teach_dialog.set_link(self.manual_link)
        self.connection_status.set(f"Prüfe {device} …")
        self.supply_voltage.set(
            "Lastversorgung · keine Messdaten im Herstellermodus" if factory
            else "Lastversorgung · warte auf Messdaten"
        )
        self.update_controls()
        Thread(
            target=monitor_connection,
            args=(device, self.stop, self.events),
            kwargs={"factory": factory, "manual": self.manual_link},
            daemon=True,
        ).start()

    def disconnect(self):
        if self.stop is not None:
            self.clear_manual_connection()
            self.stop.set()
            self.show_inputs("")
            self.connection_status.set("Verbindung wird getrennt …")
            self.update_controls()

    def poll_connection(self):
        while True:
            try:
                kind, detail = self.events.get_nowait()
            except Empty:
                break
            if kind == "closed":
                self.clear_manual_connection()
                self.show_inputs("")
                if self.stop.is_set():
                    self.connection_status.set("Getrennt")
                self.stop = None
                self.update_controls()
            elif not self.stop.is_set():
                if kind == "inputs":
                    self.show_inputs(detail)
                elif kind == "snapshot":
                    if self.snapshot is None and not detail.supports_jobs:
                        self.job_execution_status.set("Für Home All und Cube1 die RC2-Firmware aktualisieren.")
                    self.snapshot = detail
                    self.snapshot_at = monotonic()
                    self.handle_job_snapshot(detail)
                    self.show_voltage(detail)
                    self.show_inputs(detail.inputs)
                    if self.manual_dialog is not None:
                        self.manual_dialog.show(detail)
                    if self.teach_dialog is not None:
                        self.teach_dialog.show(detail)
                elif kind == "motion_interrupted":
                    if self.active_job_id is not None:
                        self.finish_job(f"{self.job_name} abgebrochen. {detail}")
                    if self.teach_dialog is not None:
                        self.teach_dialog.stop_motion()
                else:
                    self.connection_status.set(detail)
        self.update_job_controls()
        self.root.after(80, self.poll_connection)

    def show_inputs(self, bits: str):
        self.input_bits = bits
        if self.axis_dialog is not None:
            self.axis_dialog.show_inputs(bits)

    def show_voltage(self, snapshot: Snapshot):
        if snapshot.measurements is not None:
            voltage_mv = snapshot.measurements.voltage_mv
            if voltage_mv is None:
                reading = "kein Messwert vom INA226 (0x40)"
            else:
                reading = f"{voltage_mv / 1000:.2f} V".replace(".", ",")
        elif snapshot.supports_measurements:
            reading = "Messung im Stillstand"
        else:
            reading = "Firmware liefert keine Messdaten"
        self.supply_voltage.set(f"Lastversorgung · {reading}")

    def open_axis_dialog(self):
        if self.active_job_id is not None:
            return
        if self.manual_dialog is not None:
            self.close_manual_dialog()
        if self.teach_dialog is not None:
            self.close_teach_dialog()
        if self.axis_dialog is None:
            self.axis_dialog = AchsInbetriebnahme(self.root, self.close_axis_dialog)
            self.axis_dialog.show_inputs(self.input_bits)
        self.axis_dialog.window.lift()

    def close_axis_dialog(self):
        self.axis_dialog.window.destroy()
        self.axis_dialog = None

    def open_manual_dialog(self):
        if self.active_job_id is not None:
            return
        if self.axis_dialog is not None:
            self.axis_dialog.window.lift()
            return
        if self.teach_dialog is not None:
            self.close_teach_dialog()
        if self.manual_dialog is None:
            self.manual_dialog = Handbetrieb(self.root, self.close_manual_dialog, self.manual_link, self.snapshot,
                                             home_all=self.start_home_all, stop_home=self.stop_job,
                                             home_status=self.home_status)
        self.manual_dialog.window.lift()

    def close_manual_dialog(self):
        self.manual_dialog.stop_motion()
        self.manual_dialog.window.destroy()
        self.manual_dialog = None
        self.snapshot_at = 0.0

    def open_teach_dialog(self):
        if self.active_job_id is not None:
            return
        if self.axis_dialog is not None:
            self.axis_dialog.window.lift()
            return
        if self.manual_dialog is not None:
            self.close_manual_dialog()
        if self.teach_dialog is None:
            self.teach_dialog = TeachBetrieb(self.root, self.close_teach_dialog, self.manual_link, None,
                                            self.current_job, self.open_job, self.save_teach_point,
                                            self.delete_teach_point)
        self.teach_dialog.window.lift()
        self.update_job_controls()

    def close_teach_dialog(self):
        self.teach_dialog.stop_motion()
        self.teach_dialog.window.destroy()
        self.teach_dialog = None
        self.snapshot_at = 0.0

    def clear_manual_connection(self):
        if self.manual_link is not None:
            self.manual_link.stop()
        if self.active_job_id is not None:
            self.set_job_status("Verbindung beendet. Fahrfreigabe wird gestoppt.")
            self.active_job_id = None
        self.cancel_job_lease()
        self.job_steps.clear()
        self.job_repeat_steps = ()
        self.job_pending_output = None
        self.job_wait_until = None
        self.job_stopping = False
        self.manual_link = None
        self.snapshot = None
        self.supply_voltage.set("Lastversorgung · USB getrennt")
        if self.manual_dialog is not None:
            self.manual_dialog.set_home_running(False)
            self.manual_dialog.set_link(None)
        if self.teach_dialog is not None:
            self.teach_dialog.set_link(None)

    def open_job(self, parent=None):
        if self.active_job_id is not None:
            return
        selected = filedialog.askopenfilename(
            parent=parent or self.root,
            title="INFORM-Job öffnen",
            filetypes=[("INFORM-Job", "*.jbi *.JBI *.inform"), ("Alle Dateien", "*")],
        )
        if not selected:
            return
        try:
            job = load_job(Path(selected))
        except (OSError, ValueError) as error:
            messagebox.showerror("INFORM-Datei konnte nicht geladen werden", str(error), parent=parent or self.root)
            return
        self.show_job(job)

    def show_job(self, job: InformJob):
        self.job_summary.set(f"{job.name}  ·  {job.positions} Positionen  ·  {job.instructions} Anweisungen")
        self.job_path.set(str(job.path))
        self.current_job = job
        self.job_rate_status.set("")
        self.job_execution_status.set(
            f"{len(job.steps)} Teach-Punkte gespeichert." if job.steps else
            f"{job.name} geladen. Teach-Punkte im Teach-Betrieb aufnehmen." if job.home_all else
            "Nur Vorschau: keine ausführbare RC2-Anweisung erkannt."
        )
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", job.text)
        self.preview.configure(state="disabled")
        self.preview.see("1.0")
        if self.teach_dialog is not None:
            self.teach_dialog.update_job(job)
        self.update_job_controls()

    def update_job_controls(self):
        idle = self.active_job_id is None
        for button in (self.manual_button, self.settings_button, self.load_job_button, self.teach_button):
            button.configure(state="normal" if idle else "disabled")
        ready = self.job_ready()
        job_loaded = self.current_job is not None and self.current_job.home_all
        if self.manual_dialog is not None:
            self.manual_dialog.set_home_running(not idle and self.job_name == "Home All")
        run_state = "normal" if ready and job_loaded and self.current_job.steps else "disabled"
        self.run_job_button.configure(state=run_state)
        self.repeat_job_button.configure(state=run_state)
        self.stop_job_button.configure(state="disabled" if idle or self.job_stopping else "normal")

    def job_ready(self, manual: Handbetrieb | None = None):
        state = self.snapshot
        return (
            self.active_job_id is None and self.manual_link is not None and
            self.axis_dialog is None and self.manual_dialog is manual and self.teach_dialog is None and
            (manual is None or (not manual.held and manual.reference_request is None and
                               manual.brake_request is None and manual.drive_pending is None)) and
            self.stop is not None and not self.stop.is_set() and state is not None and
            state.supports_jobs and state.drives_enabled is True and state.safe_drive_group and
            state.pose is not None and state.job_status not in JOB_ACTIVE and monotonic() - self.snapshot_at < .4
        )

    def save_teach_point(self, job, profile, point, *, after=None, linear=False):
        if self.teach_dialog is None or job is not self.current_job or job is None or not job.home_all:
            return
        try:
            if isinstance(point, JobOutput):
                saved = insert_job_output(job, point, after=after)
            elif isinstance(point, JobWait):
                saved = insert_job_wait(job, point, after=after)
            else:
                saved = append_cube_waypoint(job, point, teach_references(profile), linear=linear)
        except (OSError, ValueError) as error:
            messagebox.showerror("Teach-Punkt konnte nicht gespeichert werden", str(error),
                                 parent=self.teach_dialog.window)
            return
        self.show_job(saved)

    def delete_teach_point(self, job, step_index):
        if self.teach_dialog is None or job is not self.current_job or job is None or not job.home_all:
            return
        try:
            saved = delete_job_step(job, step_index)
        except (OSError, ValueError) as error:
            messagebox.showerror("Teach-Punkt konnte nicht gelöscht werden", str(error),
                                 parent=self.teach_dialog.window)
            return
        self.show_job(saved)

    def start_home_all(self):
        manual = self.manual_dialog
        if manual is None:
            return
        state = self.snapshot
        if self.active_job_id is not None:
            return
        if self.manual_link is None or state is None:
            self.home_status.set("Für Home All zuerst mit der RC2_4A-Firmware verbinden.")
        elif not state.supports_jobs:
            self.home_status.set("Für Home All die RC2-Firmware aktualisieren.")
        elif not state.drives_enabled:
            self.home_status.set("Für Home All zuerst Antriebe ein wählen.")
        elif not self.job_ready(manual):
            self.home_status.set("Auf den Stillstand und eine aktuelle Statusmeldung warten.")
        else:
            self.start_job("Home All", manual=manual)

    def execute_job(self, *, repeat=False):
        if self.current_job is not None and self.current_job.steps:
            self.start_job(self.current_job.name, self.current_job, repeat=repeat)

    def start_job(self, name: str, job: InformJob | None = None, *, manual: Handbetrieb | None = None, repeat=False):
        if not self.job_ready(manual):
            return
        link = self.manual_link
        parent = manual.window if manual is not None else self.root
        status = self.home_status if manual is not None else self.job_execution_status
        try:
            profile = load_profile(profile_path())
            arguments = home_all_arguments(profile)
            steps = deque()
            repeat_steps = ()
            if job is not None:
                if job.references and job.references != teach_references(profile):
                    raise ValueError("Die Teach-Punkte gehören zu einem anderen Achsprofil.")
                waypoints = job.waypoints
                has_linear = any(move.linear for move in waypoints)
                if has_linear and not self.snapshot.supports_linear_path:
                    raise ValueError("Für durchgehendes MoveL die RC2-Firmware aktualisieren.")
                geometry = load_geometry(profile) if has_linear else None
                steps = prepare_job_steps(job, profile, geometry)
                if repeat:
                    if waypoints and waypoints[0].linear and any(waypoints[-1].steps):
                        repeat_steps = tuple(prepare_job_steps(job, profile, geometry, start=waypoints[-1].steps))
                    else:
                        repeat_steps = tuple(steps)
        except (OSError, ValueError, OverflowError) as error:
            messagebox.showerror(f"{name} kann nicht ausgeführt werden", str(error), parent=parent)
            return
        if required_fifth(arguments) and not self.snapshot.fifth_enabled:
            status.set("Steller 5 im Handbetrieb freigeben.")
            return
        followup = f" Anschliessend werden {len(job.steps)} Teach-Punkte ausgeführt." if job and job.steps else ""
        if repeat:
            followup += " Die Punktfolge wird bis zum Stopp wiederholt."
        confirmed = messagebox.askyesno(
            f"{name} im Dauerlauf starten" if repeat else f"{name} starten",
            "A4 referenziert zuerst, danach A1–A3 gleichzeitig. Jede Achse tastet ihren Schalter zweimal an."
            f"{followup}\n\n"
            "Arbeitsbereich räumen, Achsen sichern und den unabhängigen Not-Aus prüfen. "
            "Soll der Job jetzt starten?",
            parent=parent,
        )
        if not confirmed or link is not self.manual_link or not self.job_ready(manual):
            return
        try:
            self.active_job_id = link.start_job(arguments)
        except RuntimeError as error:
            status.set(str(error))
            return
        self.job_steps = steps
        self.job_repeat_steps = repeat_steps
        if job is not None:
            self.job_rate_status.set("")
        self.job_pending_output = None
        self.job_name = name
        self.job_profile = profile
        self.job_stopping = False
        self.set_job_status(f"{name} startet die Referenzfahrt mit Jograte.")
        self.renew_job_lease()
        self.update_job_controls()

    def renew_job_lease(self):
        self.job_lease_timer = None
        if self.active_job_id is None:
            return
        if self.manual_link is None or not self.manual_link.renew():
            self.finish_job(f"{self.job_name} abgebrochen. Fahrfreigabe abgelaufen.")
            return
        self.job_lease_timer = self.root.after(60, self.renew_job_lease)

    def cancel_job_lease(self):
        if self.job_lease_timer is not None:
            self.root.after_cancel(self.job_lease_timer)
            self.job_lease_timer = None

    def stop_job(self):
        if self.active_job_id is None or self.manual_link is None or self.job_stopping:
            return
        if self.job_wait_until is not None:
            self.finish_job(f"{self.job_name} gestoppt.")
            return
        self.cancel_job_lease()
        self.manual_link.stop()
        self.job_stopping = True
        self.job_steps.clear()
        self.job_repeat_steps = ()
        self.set_job_status("Stopp angefordert …")
        self.update_job_controls()

    def handle_job_snapshot(self, snapshot: Snapshot):
        if self.active_job_id is None:
            return
        if self.job_wait_until is not None:
            if snapshot.drives_enabled is not True or snapshot.pose is None or snapshot.job_status in JOB_ACTIVE:
                self.finish_job(f"{self.job_name} abgebrochen. Stillstand oder Antriebsfreigabe fehlen.")
            elif monotonic_ns() >= self.job_wait_until:
                self.job_wait_until = None
                self.advance_job(snapshot)
            return
        if self.job_pending_output is not None:
            if self.job_stopping:
                if snapshot.request_id is None and snapshot.pose is not None:
                    self.finish_job(f"{self.job_name} gestoppt.")
            elif snapshot.request_id == self.active_job_id:
                output = self.job_pending_output
                if snapshot.outputs[output.channel] == str(int(output.enabled)):
                    self.job_pending_output = None
                    self.advance_job(snapshot)
                else:
                    self.finish_job(f"{self.job_name} abgebrochen. {output.label} wurde nicht bestätigt.")
            return
        if snapshot.job_id != self.active_job_id:
            if snapshot.request_id == self.active_job_id:
                self.finish_job(f"{self.job_name} abgebrochen. Steuerung hat den Start nicht bestätigt.")
            elif self.job_stopping and snapshot.request_id is None and snapshot.pose is not None:
                self.finish_job(f"{self.job_name} gestoppt.")
            return
        phase = snapshot.job_status
        if phase in JOB_ACTIVE:
            if not self.job_stopping and phase != "POSITION":
                description = "A4 referenziert" if phase == "HOME_A4" else "A1–A3 referenzieren"
                self.set_job_status(f"{self.job_name} · {description} mit Jograte.")
            return
        if self.job_stopping or phase == "STOP":
            self.finish_job(f"{self.job_name} gestoppt.")
        elif phase == "DONE":
            if snapshot.position_rates is not None and self.job_name != "Home All":
                rates = []
                for axis in TEACH_AXES:
                    slot = SLOTS.index(self.job_profile[axis]["steckplatz"]) - 1
                    rate = snapshot.position_rates[slot]
                    rates.append(f"{axis} {rate:,}".replace(",", " "))
                self.job_rate_status.set(f"Letzter Teach-Punkt · Ø Schrittimpulse/s · {', '.join(rates)}")
            self.advance_job(snapshot)
        else:
            description = job_fault_text(phase, self.job_profile).rstrip(".")
            self.finish_job(f"{self.job_name} abgebrochen. {description}.")

    def advance_job(self, snapshot: Snapshot):
        if not self.job_steps:
            if not self.job_repeat_steps:
                message = ("Home All abgeschlossen · Referenzpositionen A1–A4 übernommen." if self.job_name == "Home All"
                           else f"{self.job_name} abgeschlossen.")
                self.finish_job(message)
                return
            self.job_steps.extend(self.job_repeat_steps)
        if snapshot.pose is None or snapshot.drives_enabled is not True:
            self.finish_job(f"{self.job_name} abgebrochen. Stillstand oder Antriebsfreigabe fehlen.")
            return
        step = self.job_steps.popleft()
        if isinstance(step, JobWait):
            self.cancel_job_lease()
            self.manual_link.stop()
            self.job_wait_until = monotonic_ns() + step.milliseconds * 1_000_000
            self.set_job_status(f"{self.job_name} · {step.label}.")
            return
        try:
            if isinstance(step, JobOutput):
                self.active_job_id = self.manual_link.start_job_output(step.channel, step.enabled)
                self.job_pending_output = step
                self.set_job_status(f"{self.job_name} · {step.label}.")
            else:
                if isinstance(step, LinearMove):
                    if teach_pose(self.job_profile, snapshot) != step.start:
                        raise ValueError("Die Istposition stimmt nicht mit der geplanten MoveL-Bahn überein.")
                    self.active_job_id = self.manual_link.start_linear_path(step.segments)
                    self.job_rate_status.set("")
                    self.set_job_status(f"{self.job_name} · MoveL läuft.")
                else:
                    self.start_job_move(step)
        except (RuntimeError, ValueError) as error:
            self.finish_job(f"{self.job_name} abgebrochen. {error}")
        else:
            if self.job_lease_timer is None:
                self.renew_job_lease()

    def start_job_move(self, arguments):
        self.active_job_id = self.manual_link.start_job(arguments, positioning=True)
        rates = ", ".join(
            f"{axis} {rate:,}".replace(",", " ")
            for axis, rate in zip(HOME_AXES, arguments[2::15], strict=True)
        )
        self.set_job_status(
            f"{self.job_name} · Teach-Punkt wird angefahren. Produktions-Sollrate in Schritten/s · {rates}"
        )

    def finish_job(self, status: str):
        self.job_repeat_steps = ()
        self.set_job_status(status)
        self.cancel_job_lease()
        if self.manual_link is not None:
            self.manual_link.stop()
        self.active_job_id = None
        self.job_steps.clear()
        self.job_pending_output = None
        self.job_wait_until = None
        self.job_stopping = False
        self.update_job_controls()

    def set_job_status(self, text: str):
        status = self.home_status if self.job_name == "Home All" else self.job_execution_status
        status.set(f"Dauerlauf · {text}" if self.job_repeat_steps else text)

    def close(self):
        self.clear_manual_connection()
        if self.stop is not None:
            self.stop.set()
        self.root.destroy()


def main():
    window = tk.Tk()
    Bedienung(window)
    window.mainloop()


if __name__ == "__main__":
    main()
