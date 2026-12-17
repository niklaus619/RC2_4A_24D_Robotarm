"""Gemeinsames Design und Fensterlayout der Tkinter-Bedienung."""

import tkinter as tk
from tkinter import font, ttk


BACKGROUND = "#171310"
PANEL = "#2C211B"
FIELD = "#1D1714"
BORDER = "#785640"
TEXT = "#FFF2E6"
MUTED = "#DAC0AA"
ORANGE = "#FFAA59"


def configure_theme(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
        font.nametofont(name, root).configure(family="Segoe UI", size=11)
    font.nametofont("TkFixedFont", root).configure(size=11)
    root.configure(background=BACKGROUND)
    style.configure(".", background=PANEL, foreground=TEXT, bordercolor=BORDER,
                    lightcolor=PANEL, darkcolor=PANEL, focuscolor=ORANGE)
    style.configure("Page.TFrame", background=BACKGROUND)
    style.configure("Title.TLabel", background=BACKGROUND, foreground=ORANGE,
                    font=("Segoe UI", 22, "bold"))
    style.configure("Page.TLabel", background=BACKGROUND, foreground=MUTED)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Strong.TLabel", font=("Segoe UI", 11, "bold"))
    style.configure("Reading.TLabel", background=FIELD, foreground=ORANGE,
                    font=("Segoe UI", 11, "bold"), padding=(3, 3))
    style.configure("Position.TLabel", foreground=ORANGE, font=("Segoe UI", 17, "bold"))
    style.configure("TLabelframe", relief="solid", borderwidth=1)
    style.configure("TLabelframe.Label", foreground=ORANGE, font=("Segoe UI", 12, "bold"))

    buttons = (
        ("TButton", "#533725", TEXT, "#6D492F", "#402A1D"),
        ("Primary.TButton", ORANGE, BACKGROUND, "#FFC284", "#DF8943"),
        ("Stop.TButton", "#783723", TEXT, "#90492F", "#5C291A"),
        ("Jog.TButton", "#654029", TEXT, "#805135", "#482C1D"),
    )
    for name, normal, foreground, hover, pressed in buttons:
        style.configure(name, background=normal, foreground=foreground, relief="flat",
                        padding=(10, 6), anchor="center")
        style.map(name,
                  background=[("disabled", "#382C25"), ("pressed", pressed), ("active", hover)],
                  foreground=[("disabled", "#C3AA98")],
                  bordercolor=[("focus", ORANGE)],
                  lightcolor=[("!disabled", normal)], darkcolor=[("!disabled", normal)])
    style.configure("Jog.TButton", font=("Segoe UI", 15, "bold"), padding=(10, 7))

    for name in ("TEntry", "TCombobox"):
        style.configure(name, fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT,
                        selectbackground=ORANGE, selectforeground=BACKGROUND, padding=(5, 4))
        style.map(name, fieldbackground=[("disabled", "#382C25"), ("readonly", FIELD)],
                  foreground=[("disabled", MUTED)], bordercolor=[("focus", ORANGE)])
    style.configure("TCombobox", arrowcolor=ORANGE, arrowsize=14)
    for option, value in {
        "background": FIELD, "foreground": TEXT, "selectBackground": ORANGE,
        "selectForeground": BACKGROUND, "font": "TkDefaultFont",
    }.items():
        root.option_add(f"*TCombobox*Listbox.{option}", value)
    style.configure("TRadiobutton", padding=(6, 5), indicatorbackground=FIELD,
                    indicatorforeground=ORANGE)
    style.map("TRadiobutton", background=[("active", "#533725")],
              indicatorbackground=[("selected", "#533725")])
    for orientation in ("Vertical", "Horizontal"):
        name = f"{orientation}.TScrollbar"
        style.configure(name, background="#78533C", troughcolor=FIELD, arrowcolor=TEXT)
        style.map(name, background=[("pressed", "#A26F4E"), ("active", "#926348")])
    style.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=TEXT,
                    rowheight=font.nametofont("TkDefaultFont", root).metrics("linespace") + 9)
    style.map("Treeview", background=[("selected", ORANGE)], foreground=[("selected", BACKGROUND)])
    style.configure("Treeview.Heading", background="#533725", foreground=TEXT,
                    font=("Segoe UI", 11, "bold"), padding=(6, 5))
    style.map("Treeview.Heading", background=[("active", "#6D492F")])


def add_signature(window):
    ttk.Label(window, text="17.12.2026 Niklaus Janett", style="Page.TLabel").pack(
        side="bottom", anchor="e", padx=16, pady=(4, 8)
    )


def wrap_label(label, maximum, inset=0):
    """Wrap text to the available row width, keeping a readable line length."""
    def resize(event):
        width = min(maximum, event.width - inset)
        if width >= 200 and int(label.cget("wraplength")) != width:
            label.configure(wraplength=width)

    label.master.bind("<Configure>", resize, add="+")


def scrollbar_feed(bar):
    """Hide a scrollbar when its entire range is visible without resizing the viewport."""
    grid = bar.grid_info()
    if str(bar.cget("orient")) == "vertical":
        bar.master.columnconfigure(grid["column"], minsize=bar.winfo_reqwidth())
    else:
        bar.master.rowconfigure(grid["row"], minsize=bar.winfo_reqheight())

    def update(first, last):
        bar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            bar.grid_remove()
        else:
            bar.grid()

    return update


class ScrollPage(ttk.Frame):
    """Resize to the viewport and scroll whenever the contents need more room."""

    def __init__(self, window, *, padding=18):
        super().__init__(window, style="Page.TFrame")
        add_signature(window)
        self.pack(fill="both", expand=True)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, background=BACKGROUND, highlightthickness=0, width=1, height=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        ybar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        ybar.grid(row=0, column=1, sticky="ns")
        xbar = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        xbar.grid(row=1, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=scrollbar_feed(ybar), xscrollcommand=scrollbar_feed(xbar))
        surface = ttk.Frame(self.canvas, style="Page.TFrame")
        self.content = ttk.Frame(surface, style="Page.TFrame", padding=padding)
        self.content.grid(row=0, column=0, sticky="nsew")
        surface.columnconfigure(0, weight=1)
        surface.rowconfigure(0, weight=1)
        self.canvas.create_window(0, 0, anchor="nw", window=surface)

        def fit_viewport(event):
            surface.columnconfigure(0, minsize=event.width)
            surface.rowconfigure(0, minsize=event.height)

        self.canvas.bind("<Configure>", fit_viewport)
        surface.bind("<Configure>", lambda event: self.canvas.configure(
            scrollregion=(0, 0, event.width, event.height)
        ))
        window.bind("<MouseWheel>", self.scroll, add="+")
        window.bind("<Button-4>", self.scroll, add="+")
        window.bind("<Button-5>", self.scroll, add="+")
        for sequence in ("<Tab>", "<Shift-Tab>", "<ISO_Left_Tab>"):
            window.bind(sequence, self.queue_focus_reveal, add="+")

    def scroll(self, event):
        if event.state & 0x100 or event.widget.winfo_class() in {"TCombobox", "Text", "Treeview"}:
            return
        wheel = -1 if event.num == 4 else 1 if event.num == 5 else -int(event.delta / 120)
        if wheel:
            view = self.canvas.xview_scroll if event.state & 0x1 else self.canvas.yview_scroll
            view(wheel, "units")

    def queue_focus_reveal(self, _event):
        self.after_idle(self.reveal_focus)

    def reveal_focus(self):
        widget = self.focus_get()
        if not str(widget).startswith(f"{self.content}."):
            return
        for axis, position, size, extent, view in (
            ("x", widget.winfo_rootx(), widget.winfo_width(), self.content.winfo_width(), self.canvas.xview_moveto),
            ("y", widget.winfo_rooty(), widget.winfo_height(), self.content.winfo_height(), self.canvas.yview_moveto),
        ):
            origin = getattr(self.canvas, f"winfo_root{axis}")()
            visible = self.canvas.winfo_width() if axis == "x" else self.canvas.winfo_height()
            offset = self.canvas.canvasx(0) if axis == "x" else self.canvas.canvasy(0)
            if size >= visible or extent <= visible:
                continue
            start = position - origin
            if start < 0:
                view((offset + start) / extent)
            elif start + size > visible:
                view((offset + start + size - visible) / extent)

    def fit(self, width=0, height=0):
        window = self.winfo_toplevel()
        window.update_idletasks()
        max_width = int(window.winfo_screenwidth() * 0.94)
        max_height = int(window.winfo_screenheight() * 0.85)
        extra_height = window.winfo_reqheight() - self.winfo_reqheight()
        width = min(max_width, max(width, self.content.winfo_reqwidth() + 22))
        height = min(max_height, max(height, self.content.winfo_reqheight() + extra_height + 22))
        window.geometry(f"{width}x{height}")
        window.minsize(min(520, width), min(360, height))
