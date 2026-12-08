"""Startdatei der RC2_4A-Bedienoberfläche."""

from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from inform_job import load_job

try:
    from serial.tools.list_ports import comports
except ModuleNotFoundError as error:
    if error.name != "serial":
        raise
    comports = None
else:
    from roboter_usb import monitor_connection


class Bedienung:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.events: Queue[tuple[str, str]] = Queue()
        self.stop: Event | None = None
        root.title("RC2_4A · Bedienoberfläche")
        root.geometry("920x640")
        root.minsize(650, 420)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.port = tk.StringVar()
        self.connection_status = tk.StringVar(value="Getrennt")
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
        status_label = ttk.Label(connection, textvariable=self.connection_status, wraplength=550)
        status_label.grid(row=1, column=0, columnspan=5, sticky="w", pady=(10, 0))
        connection.columnconfigure(1, weight=1)
        self.ports.bind("<<ComboboxSelected>>", lambda _event: self.update_controls())

        jobs = ttk.LabelFrame(layout, text="INFORM-Job", padding=12)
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
        self.refresh_button.configure(state="normal" if available and not busy else "disabled")
        self.connect_button.configure(state="normal" if self.port.get() and not busy else "disabled")
        self.disconnect_button.configure(state="normal" if busy and not self.stop.is_set() else "disabled")

    def connect(self):
        device = self.port.get()
        if not device or self.stop is not None:
            return
        self.stop = Event()
        self.connection_status.set(f"Prüfe {device} …")
        self.update_controls()
        Thread(target=monitor_connection, args=(device, self.stop, self.events), daemon=True).start()

    def disconnect(self):
        if self.stop is not None:
            self.stop.set()
            self.connection_status.set("Verbindung wird getrennt …")
            self.update_controls()

    def poll_connection(self):
        while True:
            try:
                kind, detail = self.events.get_nowait()
            except Empty:
                break
            if kind == "closed":
                if self.stop.is_set():
                    self.connection_status.set("Getrennt")
                self.stop = None
                self.update_controls()
            elif not self.stop.is_set():
                self.connection_status.set(detail)
        self.root.after(80, self.poll_connection)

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
        if self.stop is not None:
            self.stop.set()
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Bedienung(window)
    window.mainloop()
