"""Startdatei der RC2_4A-Bedienoberfläche."""

from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from achs_ib import AchsInbetriebnahme
from inform_job import load_job
from manuell import Handbetrieb
from manuell_link import ManualLink, Snapshot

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


class Bedienung:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.events: Queue[tuple[str, str | Snapshot]] = Queue()
        self.stop: Event | None = None
        self.axis_dialog: AchsInbetriebnahme | None = None
        self.manual_dialog: Handbetrieb | None = None
        self.manual_link: ManualLink | None = None
        self.snapshot: Snapshot | None = None
        self.input_bits = ""
        root.title("RC2_4A · Bedienoberfläche")
        root.geometry("920x640")
        root.minsize(650, 420)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.port = tk.StringVar()
        self.firmware = tk.StringVar(value=FACTORY_MODE)
        self.connection_status = tk.StringVar(value="Getrennt")
        self.supply_voltage = tk.StringVar(value="Versorgungsspannung — V")
        self.job_summary = tk.StringVar(value="Keine INFORM-Datei geladen")
        self.job_path = tk.StringVar()

        layout = ttk.Frame(root, padding=20)
        layout.pack(fill="both", expand=True)
        ttk.Label(layout, text="RC2_4A", font=("Segoe UI", 23, "bold")).pack(anchor="w")

        connection = ttk.LabelFrame(layout, text="USB-Verbindung", padding=12)
        connection.pack(fill="x", pady=(12, 12))
        ttk.Label(connection, text="COM-Port").grid(row=0, column=0, padx=(0, 8))
        self.ports = ttk.Combobox(connection, textvariable=self.port, state="readonly", width=16)
        self.ports.grid(row=0, column=1, sticky="ew")
        self.refresh_button = ttk.Button(connection, text="Aktualisieren", command=self.refresh_ports)
        self.refresh_button.grid(row=0, column=2, padx=8)
        self.connect_button = ttk.Button(connection, text="Verbinden", command=self.connect)
        self.connect_button.grid(row=0, column=3)
        self.disconnect_button = ttk.Button(connection, text="Trennen", command=self.disconnect, state="disabled")
        self.disconnect_button.grid(row=0, column=4, padx=(8, 0))
        ttk.Label(connection, text="Firmware").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.firmware_choice = ttk.Combobox(
            connection, textvariable=self.firmware, values=(FACTORY_MODE, RC2_MODE), state="readonly"
        )
        self.firmware_choice.grid(row=1, column=1, columnspan=4, sticky="ew", pady=(8, 0))
        status_label = ttk.Label(connection, textvariable=self.connection_status, wraplength=550)
        status_label.grid(row=2, column=0, columnspan=5, sticky="w", pady=(10, 0))
        ttk.Label(connection, textvariable=self.supply_voltage).grid(
            row=3, column=0, columnspan=5, sticky="w", pady=(4, 0)
        )
        connection.columnconfigure(1, weight=1)
        self.ports.bind("<<ComboboxSelected>>", lambda _event: self.update_controls())
        ttk.Button(connection, text="Einstellungen …", command=self.open_axis_dialog).grid(
            row=2, column=5, sticky="e", padx=(10, 0), pady=(8, 0)
        )
        ttk.Button(connection, text="Handbetrieb …", command=self.open_manual_dialog).grid(
            row=0, column=5, sticky="e", padx=(10, 0)
        )

        jobs = ttk.LabelFrame(layout, text="INFORM-Job · Lokale Vorschau", padding=12)
        jobs.pack(fill="both", expand=True)
        header = ttk.Frame(jobs)
        header.pack(fill="x")
        ttk.Button(header, text="INFORM-Datei laden …", command=self.open_job).pack(side="right")
        ttk.Label(header, textvariable=self.job_summary, font=("Segoe UI", 10, "bold")).pack(side="left")
        ttk.Label(jobs, textvariable=self.job_path).pack(fill="x", pady=(4, 8))
        self.preview = ScrolledText(jobs, wrap="none", height=12, padx=10, pady=8, font="TkFixedFont")
        scrollbar = ttk.Scrollbar(jobs, orient="horizontal", command=self.preview.xview)
        scrollbar.pack(side="bottom", fill="x")
        self.preview.configure(state="disabled", xscrollcommand=scrollbar.set)
        self.preview.pack(fill="both", expand=True)

        self.refresh_ports()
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

    def connect(self):
        device = self.port.get()
        if not device or self.stop is not None:
            return
        self.stop = Event()
        factory = self.firmware.get() == FACTORY_MODE
        self.manual_link = None if factory else ManualLink()
        if self.manual_dialog is not None:
            self.manual_dialog.set_link(self.manual_link)
        self.connection_status.set(f"Prüfe {device} …")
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
                    self.snapshot = detail
                    voltage_mv = detail.measurements.voltage_mv if detail.measurements is not None else None
                    voltage = "—" if voltage_mv is None else f"{voltage_mv / 1000:.2f}".replace(".", ",")
                    self.supply_voltage.set(f"Versorgungsspannung {voltage} V")
                    self.show_inputs(detail.inputs)
                    if self.manual_dialog is not None:
                        self.manual_dialog.show(detail)
                else:
                    self.connection_status.set(detail)
        self.root.after(80, self.poll_connection)

    def show_inputs(self, bits: str):
        self.input_bits = bits
        if self.axis_dialog is not None:
            self.axis_dialog.show_inputs(bits)

    def open_axis_dialog(self):
        if self.manual_dialog is not None:
            self.close_manual_dialog()
        if self.axis_dialog is None:
            self.axis_dialog = AchsInbetriebnahme(self.root, self.close_axis_dialog)
            self.axis_dialog.show_inputs(self.input_bits)
        self.axis_dialog.window.lift()

    def close_axis_dialog(self):
        self.axis_dialog.window.destroy()
        self.axis_dialog = None

    def open_manual_dialog(self):
        if self.axis_dialog is not None:
            self.axis_dialog.window.lift()
            return
        if self.manual_dialog is None:
            self.manual_dialog = Handbetrieb(self.root, self.close_manual_dialog, self.manual_link, self.snapshot)
        self.manual_dialog.window.lift()

    def close_manual_dialog(self):
        self.manual_dialog.stop_motion()
        self.manual_dialog.window.destroy()
        self.manual_dialog = None

    def clear_manual_connection(self):
        if self.manual_link is not None:
            self.manual_link.stop()
        self.manual_link = None
        self.snapshot = None
        self.supply_voltage.set("Versorgungsspannung — V")
        if self.manual_dialog is not None:
            self.manual_dialog.set_link(None)

    def open_job(self):
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="INFORM-Job öffnen",
            filetypes=[("INFORM-Job", "*.jbi *.JBI *.inform"), ("Alle Dateien", "*")],
        )
        if not selected:
            return
        try:
            job = load_job(Path(selected))
        except (OSError, ValueError) as error:
            messagebox.showerror("INFORM-Datei konnte nicht geladen werden", str(error), parent=self.root)
            return
        self.job_summary.set(f"{job.name}  ·  {job.positions} Positionen  ·  {job.instructions} Anweisungen")
        self.job_path.set(str(job.path))
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", job.text)
        self.preview.configure(state="disabled")
        self.preview.see("1.0")

    def close(self):
        self.clear_manual_connection()
        if self.stop is not None:
            self.stop.set()
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Bedienung(window)
    window.mainloop()
