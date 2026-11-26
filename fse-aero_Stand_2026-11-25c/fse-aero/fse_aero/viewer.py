"""
Live-Ansicht: Mehrelement-Fluegel per Regler entwerfen und sofort sehen.

Links die Anordnung in Millimetern, rechts die Bedienung. Alle Laengen sind
Millimeter, alle Winkel Grad.

Aufbau der Bedienung:
    Fluegel    Anzahl der Elemente (1 bis 8) und die Wirkrichtung.
    Element    Lage und Form des gerade ausgewaehlten Elements.

Was hier NICHT mehr drin ist, und warum
---------------------------------------
Kein Bauraum und keine Umstroemung. Beides stand frueher hier und beides
war eine Aussage, die dieses Fenster gar nicht treffen kann: Der Bauraum
ist eine Regelwerksfrage, die am Fahrzeug entschieden wird, und das
Panelverfahren rechnet reibungsfrei - es liefert Abtrieb und Druck, aber
weder Widerstand noch Ablosung. Bewertet wird in dieser Studie
ausschliesslich mit CFD. Eine zweite Zahl daneben, die ungefaehr in
dieselbe Richtung zeigt, hilft dabei nicht, sondern lockt dazu, sich an
ihr zu orientieren.

Dieses Fenster ist also genau eines: der Zeichentisch fuer EINE
Konstellation. Der ganze Studienlauf - viele Konstellationen, von der
Simulation bewertet - hat ein eigenes Fenster, siehe studie.py.

Einen Boden gibt es hier nicht: y = 0 ist nur ein Bezugspunkt. Wie hoch der
Fluegel sitzt, entscheidet das Fahrwerk.

Faehrt man mit der Maus ueber ein Element oder einen Spalt, erscheinen die
zugehoerigen Werte; ein Klick haelt sie fest.

Aufruf:
    python -m fse_aero.cli ansehen

Benoetigt tkinter (bei Python unter Windows und macOS standardmaessig dabei;
unter Linux gegebenenfalls das Paket python3-tk nachinstallieren).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from . import anzeige, export, geometry, wing
from .dataset import Dataset
from .parametrization import ProfileDNA


HIT_TOLERANCE_PX = 14.0
MAX_ELEMENTS = 8


def _segment(start, end, count: int = 40) -> np.ndarray:
    """Strecke als dichte Punktfolge, damit sie auch mittig anklickbar ist."""
    t = np.linspace(0.0, 1.0, count).reshape(-1, 1)
    return np.asarray(start, dtype=float) * (1 - t) + np.asarray(end, dtype=float) * t


class WingViewer:
    """Fenster zum Entwerfen einer Mehrelement-Anordnung."""

    def __init__(self, dna: ProfileDNA, dataset: Dataset | None = None,
                 space: wing.BuildSpace | None = None, count: int = 3,
                 inverted: bool = True, thema: str | None = None):
        import tkinter as tk
        from tkinter import ttk

        self.tk, self.ttk = tk, ttk
        self.f = anzeige.hole(thema)
        self.dna = dna
        self.dataset = dataset
        # Der Bauraum wird hier nicht mehr angezeigt und nicht mehr geprueft.
        # Gebraucht wird er nur noch als Massstab fuer die Startanordnung -
        # ohne irgendeine Groessenangabe waere nicht zu sagen, wie lang das
        # erste Element sein soll.
        self.space = space or wing.BuildSpace()
        self.inverted = inverted

        self.elements, self.main_index = wing.default_wing(
            dna, count, self.space, inverted, slats=0)
        self.selected = 0
        self.placed: list[wing.PlacedElement] = []
        self.hotspots: list[dict] = []
        self.pinned: str | None = None
        self._ready = False

        self.root = tk.Tk()
        # Erst faerben, dann bauen: Die klassischen tk-Widgets lesen die
        # Palette beim Erzeugen und nicht laufend.
        anzeige.anwenden(self.root, self.f)
        self.root.title("FSE Aero - Fluegel-Live-Ansicht")
        self.root.geometry("1480x900")
        self.root.minsize(1100, 700)

        self._build_plot()
        self._build_controls()
        self._ready = True
        self._sync_element_controls()
        self._update()

    # ==================================================================
    # Zeichenflaeche
    # ==================================================================

    def _build_plot(self) -> None:
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure

        frame = self.tk.Frame(self.root, bg=self.f.flaeche)
        frame.pack(side="left", fill="both", expand=True)

        self.figure = Figure(figsize=(9.4, 8.4), dpi=100, facecolor=self.f.flaeche)
        self.ax = self.figure.add_axes((0.10, 0.40, 0.87, 0.55))
        self.ax_k = self.figure.add_axes((0.10, 0.07, 0.87, 0.22))

        self.ax.set_aspect("equal")
        self.ax.set_xlabel("x [mm]  (nach hinten, 0 = Nase Element 1)")
        self.ax.set_ylabel("y [mm]")

        (self.line_flow,) = self.ax.plot([], [], color=self.f.stroemung, lw=1.4, alpha=0.7, zorder=1)

        # Fuer jedes moegliche Element feste Linien anlegen und spaeter nur
        # die Daten austauschen - das ist deutlich schneller als neu zeichnen.
        self.el_lines, self.el_camber, self.el_chord = [], [], []
        for _ in range(MAX_ELEMENTS):
            self.el_lines.append(self.ax.plot([], [], color=self.f.kontur, lw=2.0, zorder=5)[0])
            self.el_camber.append(self.ax.plot([], [], color=self.f.woelbung, lw=1.2, zorder=4)[0])
            self.el_chord.append(self.ax.plot([], [], color=self.f.sehne, lw=1.0, ls="-.",
                                              alpha=0.8, zorder=3)[0])
        self.slot_lines = [
            self.ax.plot([], [], color=self.f.spalt, lw=1.6, zorder=6)[0]
            for _ in range(MAX_ELEMENTS - 1)
        ]
        (self.line_nose,) = self.ax.plot([], [], color=self.f.nase, lw=1.3, zorder=6)
        (self.line_thick,) = self.ax.plot([], [], color=self.f.schrift, lw=1.4, zorder=6)

        self.tip = self.ax.annotate(
            "", xy=(0, 0), xytext=(14, 14), textcoords="offset points",
            fontsize=9, family="monospace", color=self.f.schrift, zorder=20, visible=False,
            bbox=dict(boxstyle="round,pad=0.45", facecolor=self.f.feld,
                      edgecolor=self.f.rand, alpha=0.97))

        (self.line_k,) = self.ax_k.plot([], [], color=self.f.kontur, lw=1.6)
        self.ax_k.axhline(0.0, color=self.f.leise, lw=0.8, ls=":")
        self.ax_k.set_xlim(-0.03, 1.03)
        self.ax_k.set_ylim(-3.0, 1.0)
        self.ax_k.set_xlabel("x / Sehnenlaenge des gewaehlten Elements")
        self.ax_k.set_ylabel("Kruemmung")

        for axis in (self.ax, self.ax_k):
            anzeige.achse_einfaerben(axis, self.f)

        self.canvas = FigureCanvasTkAgg(self.figure, master=frame)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self.canvas.mpl_connect("button_press_event", self._on_click)

    # ==================================================================
    # Bedienelemente
    # ==================================================================

    def _build_controls(self) -> None:
        tk, ttk = self.tk, self.ttk

        outer = tk.Frame(self.root, width=460)
        outer.pack(side="right", fill="y")
        outer.pack_propagate(False)

        # Die Bedienung ist zu hoch fuer kleine Bildschirme - alles scrollbar.
        canvas = tk.Canvas(outer, highlightthickness=0, borderwidth=0)
        scroll = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        canvas.configure(yscrollcommand=scroll.set)

        panel = tk.Frame(canvas, padx=14, pady=10)
        window = canvas.create_window((0, 0), window=panel, anchor="nw")
        panel.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))

        def on_wheel(event):
            step = -1 if getattr(event, "delta", 0) > 0 or event.num == 4 else 1
            canvas.yview_scroll(step, "units")

        self._on_wheel = on_wheel
        for widget in (canvas, panel):
            for evt in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                widget.bind(evt, on_wheel)

        # --- Fluegel ------------------------------------------------------
        self._heading(panel, "FLUEGEL")
        row = tk.Frame(panel)
        row.pack(fill="x", pady=(0, 2))
        tk.Label(row, text="Anzahl Elemente", font=("Segoe UI", 9)).pack(side="left")
        self.count_var = tk.IntVar(value=len(self.elements))
        ttk.Spinbox(row, from_=1, to=MAX_ELEMENTS, width=4, textvariable=self.count_var,
                    command=self._on_count).pack(side="right")

        row = tk.Frame(panel)
        row.pack(fill="x", pady=(0, 2))
        tk.Label(row, text="davon Slats (vorne)", font=("Segoe UI", 9)).pack(side="left")
        self.slat_var = tk.IntVar(value=self.main_index)
        ttk.Spinbox(row, from_=0, to=MAX_ELEMENTS - 1, width=4, textvariable=self.slat_var,
                    command=self._on_slats).pack(side="right")

        self.inverted_var = tk.BooleanVar(value=self.inverted)
        ttk.Checkbutton(panel, text="Abtriebsrichtung (Profile umgedreht)",
                        variable=self.inverted_var,
                        command=self._on_inverted).pack(anchor="w")

        box = tk.Frame(panel)
        box.pack(fill="x", pady=(4, 0))
        box.columnconfigure(0, weight=1)
        box.columnconfigure(1, weight=1)
        self.show = {}
        for n, (key, text) in enumerate((("flow", "Anstroemung"),
                                         ("chord", "Sehnenlinien"), ("slots", "Spalte"),
                                         ("detail", "Nase + Dicke"),
                                         ("curvature", "Kruemmung"))):
            var = tk.BooleanVar(value=(key != "curvature"))
            self.show[key] = var
            ttk.Checkbutton(box, text=text, variable=var, command=self._update).grid(
                row=n // 2, column=n % 2, sticky="w", pady=1)

        ttk.Button(panel, text="Startanordnung neu berechnen",
                   command=self._on_reset_layout).pack(fill="x", pady=(8, 0))

        # --- Element ------------------------------------------------------
        self._heading(panel, "ELEMENT")
        row = tk.Frame(panel)
        row.pack(fill="x")
        self.element_box = ttk.Combobox(row, state="readonly", width=18)
        self.element_box.pack(side="left", fill="x", expand=True)
        self.element_box.bind("<<ComboboxSelected>>", self._on_select_element)

        self.pos = {}
        for key, label, low, high, unit, decimals in (
            ("chord", "Sehnenlaenge", 30.0, 900.0, "mm", 1),
            ("angle", "Anstellwinkel (AOA)", -20.0, 60.0, "°", 1),
            ("height", "Hoehe Hauptelement", 0.0, 1200.0, "mm", 1),
            ("overlap", "Overlap zum Nachbarn", -150.0, 250.0, "mm", 1),
            ("gap", "Slot Gap zum Nachbarn", 0.5, 80.0, "mm", 2),
        ):
            self.pos[key] = self._value_row(
                panel, label, "", low, high, unit,
                lambda v, k=key: self._on_position(k, v), decimals)

        # Auf welcher Seite des Nachbarn das Element liegt. Derselbe Spalt ist
        # zweimal erfuellbar, oberhalb wie unterhalb - welche Loesung gemeint
        # ist, entscheidet der Konstrukteur, nicht das Programm.
        row = tk.Frame(panel)
        row.pack(fill="x", pady=(4, 0))
        tk.Label(row, text="Lage zum Nachbarn", font=("Segoe UI", 9)).pack(side="left")
        self.side_box = ttk.Combobox(row, state="readonly", width=13,
                                     values=["automatisch", "oberhalb", "unterhalb"])
        self.side_box.pack(side="right")
        self.side_box.bind("<<ComboboxSelected>>", self._on_side)

        # Der Versatz wird nicht eingestellt, sondern ergibt sich aus dem Spalt.
        self.stagger_label = tk.Label(panel, text="", font=("Consolas", 8),
                                      fg=self.f.leise, anchor="w")
        self.stagger_label.pack(fill="x")

        # --- Profil des Elements -------------------------------------------
        if self.dataset is not None:
            head = tk.Frame(panel)
            head.pack(fill="x", pady=(8, 0))
            tk.Label(head, text="Profil laden", font=("Segoe UI", 9)).pack(side="left")
            self.preset_count = tk.Label(head, text="", font=("Consolas", 8), fg=self.f.leise)
            self.preset_count.pack(side="right")

            self.preset_names = self._preset_list()
            self.search_var = tk.StringVar()
            ttk.Entry(panel, textvariable=self.search_var).pack(fill="x", pady=(2, 0))
            self.search_var.trace_add("write", self._on_search)
            tk.Label(panel, text="Suchen, z.B. naca24 oder e42", font=("Segoe UI", 8),
                     fg=self.f.leise, anchor="w").pack(fill="x")
            self.preset_box = ttk.Combobox(panel, state="readonly",
                                           values=[n for n, _ in self.preset_names])
            self.preset_box.pack(fill="x", pady=(2, 0))
            self.preset_box.bind("<<ComboboxSelected>>", self._on_preset)
            self.preset_count.config(text=f"{len(self.preset_names)} Profile")

        # --- Formparameter ---------------------------------------------------
        self._heading(panel, "FORM DES ELEMENTS")
        names = self.dna.parameter_names
        self.shape = []
        for i in range(self.dna.n_modes):
            low, high = self.dna.latent_limits[i]
            self.shape.append(self._value_row(
                panel, f"{i + 1:02d}  {names[i]}",
                f"{self.dna.explained_variance_ratio[i] * 100:.1f} % der Formvielfalt",
                float(low), float(high), "",
                lambda v, i=i: self._on_shape(i, v, False), 3))
        self.shape.append(self._value_row(
            panel, f"{self.dna.n_modes + 1:02d}  {names[-1]}",
            "Prozent der Sehne (Fertigung)",
            float(self.dna.te_bounds[0]) * 100, float(self.dna.te_bounds[1]) * 100, "%",
            lambda v: self._on_shape(self.dna.n_modes, v, True), 2))

        # --- Kennwerte -------------------------------------------------------
        ttk.Separator(panel).pack(fill="x", pady=9)
        self.readout = tk.Label(panel, text="", justify="left", anchor="w",
                                font=("Consolas", 9), fg=self.f.schrift, wraplength=410)
        self.readout.pack(fill="x")
        self.problems = tk.Label(panel, text="", justify="left", anchor="w",
                                 font=("Consolas", 9), fg=self.f.warnung, wraplength=400)
        self.problems.pack(fill="x", pady=(4, 0))

        buttons = tk.Frame(panel)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Zufallsprofil", command=self._on_random).pack(
            side="left", expand=True, fill="x", padx=(0, 4))
        ttk.Button(buttons, text="Profil auf alle", command=self._on_copy_shape).pack(
            side="left", expand=True, fill="x", padx=(4, 0))

        # --- Export ----------------------------------------------------------
        self._heading(panel, "EXPORT")
        row = tk.Frame(panel)
        row.pack(fill="x", pady=(0, 2))
        tk.Label(row, text="Spannweite (0 = nur Kurven)",
                 font=("Segoe UI", 9)).pack(side="left")
        tk.Label(row, text="mm", font=("Segoe UI", 9), fg=self.f.leise).pack(side="right")
        self.span_var = tk.StringVar(value="0")
        ttk.Entry(row, textvariable=self.span_var, width=7,
                  justify="right").pack(side="right", padx=(0, 4))
        tk.Label(panel,
                 text=("Ueber null extrudiert das Programm die Profile zu Flaechen,\n"
                       "dann hast du im CAD sofort einen Koerper statt Linien."),
                 font=("Segoe UI", 8), fg=self.f.leise, justify="left",
                 anchor="w").pack(fill="x")
        ttk.Button(panel, text="Exportieren (STEP fuers CAD)",
                   command=self._on_export).pack(fill="x", pady=(6, 0))

        self._refresh_element_box()

    def _value_row(self, parent, label: str, subtitle: str, low: float, high: float,
                   unit: str, on_change, decimals: int = 1):
        """Ein Regler mit Zahlenfeld daneben.

        Der Regler ist zum Ausprobieren da, das Feld zum genauen Setzen -
        beide schreiben denselben Wert und halten sich gegenseitig aktuell.
        """
        tk, ttk = self.tk, self.ttk
        block = tk.Frame(parent, pady=2)
        block.pack(fill="x")
        for evt in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            block.bind(evt, self._on_wheel)

        head = tk.Frame(block)
        head.pack(fill="x")
        name = tk.Label(head, text=label, font=("Segoe UI", 9))
        name.pack(side="left")
        tk.Label(head, text=unit, font=("Segoe UI", 8), fg=self.f.leise).pack(side="right")
        text = tk.StringVar()
        entry = ttk.Entry(head, textvariable=text, width=8, justify="right")
        entry.pack(side="right", padx=(0, 4))

        if subtitle:
            tk.Label(block, text=subtitle, font=("Segoe UI", 8), fg=self.f.leise,
                     anchor="w").pack(fill="x")

        state = {"busy": False}

        def apply(value: float, from_entry: bool) -> None:
            if state["busy"]:
                return
            state["busy"] = True
            value = float(min(max(value, low), high))
            if from_entry:
                scale.set(value)
            text.set(f"{value:.{decimals}f}")
            state["busy"] = False
            on_change(value)

        scale = ttk.Scale(block, from_=low, to=high, orient="horizontal",
                          style=anzeige.REGLER,
                          command=lambda v: apply(float(v), False))
        scale.pack(fill="x")

        def from_entry(_event=None):
            try:
                value = float(text.get().replace(",", "."))
            except ValueError:
                value = scale.get()
            apply(value, True)

        entry.bind("<Return>", from_entry)
        entry.bind("<FocusOut>", from_entry)

        def show(value: float) -> None:
            """Von aussen setzen, ohne eine Aenderung auszuloesen."""
            state["busy"] = True
            scale.set(value)
            text.set(f"{value:.{decimals}f}")
            state["busy"] = False

        return {"scale": scale, "entry": entry, "name": name, "show": show,
                "text": text, "commit": from_entry}

    def _heading(self, parent, text: str) -> None:
        self.ttk.Separator(parent).pack(fill="x", pady=(10, 6))
        self.tk.Label(parent, text=text, font=("Segoe UI", 9, "bold"),
                      fg=self.f.leise).pack(anchor="w")

    # ==================================================================
    # Zustand
    # ==================================================================

    @property
    def element(self) -> wing.Element:
        return self.elements[self.selected]

    def _preset_list(self) -> list[tuple[str, int]]:
        wanted = ["naca0012", "naca2412", "naca4412", "s1223", "e423",
                  "e325", "e186", "clarkys", "ah81131", "n63412"]
        found: list[tuple[str, int]] = []
        for name in wanted:
            try:
                found.append((name, self.dataset.index_of(name)))
            except (KeyError, AttributeError):
                continue
        seen = {i for _, i in found}
        rest = [(Path(self.dataset.files[i]).stem, i)
                for i in range(len(self.dataset)) if i not in seen]
        rest.sort(key=lambda pair: pair[0].lower())
        return found + rest

    def _refresh_element_box(self) -> None:
        labels = [f"{i + 1}  {e.name}" for i, e in enumerate(self.elements)]
        self.element_box["values"] = labels
        self.element_box.current(min(self.selected, len(labels) - 1))

    def _sync_element_controls(self) -> None:
        """Regler und Zahlenfelder auf das gewaehlte Element setzen."""
        element = self.element
        is_main = self.selected == self.main_index
        values = {"chord": element.chord_mm, "angle": element.angle_deg,
                  "height": element.height_mm, "overlap": element.overlap_mm,
                  "gap": element.gap_mm}
        for key, widgets in self.pos.items():
            widgets["show"](values[key])
            # Hoehe gilt nur fuers Hauptelement, Overlap und Spalt nur fuer
            # die Nachbarn - beim Hauptelement gibt es keinen Nachbarn davor.
            active = True
            if key == "height":
                active = is_main
            elif key in ("overlap", "gap"):
                active = not is_main
            widgets["scale"].state(["!disabled"] if active else ["disabled"])
            widgets["entry"].state(["!disabled"] if active else ["disabled"])
            widgets["name"].config(fg=self.f.schrift if active else self.f.leise)

        for i in range(self.dna.n_modes):
            self.shape[i]["show"](element.parameters[i])
        self.shape[-1]["show"](element.parameters[-1] * 100)

        labels = {"auto": "automatisch", "oben": "oberhalb", "unten": "unterhalb"}
        self.side_box.set(labels.get(getattr(element, "side", "auto"), "automatisch"))
        self.side_box.state(["disabled"] if is_main else ["!disabled"])

    def _on_count(self) -> None:
        target = max(1, min(int(self.count_var.get()), MAX_ELEMENTS))
        if target == len(self.elements):
            return
        slats = min(self.main_index, target - 1)
        self._rebuild(target, slats)

    def _on_slats(self) -> None:
        slats = max(0, min(int(self.slat_var.get()), len(self.elements) - 1))
        if slats == self.main_index:
            return
        self._rebuild(len(self.elements), slats)

    def _rebuild(self, count: int, slats: int) -> None:
        """Anordnung neu aufbauen; vorhandene Formen bleiben erhalten."""
        previous = [e.copy() for e in self.elements]
        self.elements, self.main_index = wing.default_wing(
            self.dna, count, self.space, self.inverted, slats)
        # Formen der bisherigen Elemente uebernehmen, soweit vorhanden.
        for new, old in zip(self.elements, previous):
            new.parameters = np.array(old.parameters, dtype=float)
        self.count_var.set(len(self.elements))
        self.slat_var.set(self.main_index)
        self.selected = min(self.selected, len(self.elements) - 1)
        self._refresh_element_box()
        self._sync_element_controls()
        self._update()

    def _on_inverted(self) -> None:
        self.inverted = bool(self.inverted_var.get())
        self._update()

    def _on_reset_layout(self) -> None:
        self.elements, self.main_index = wing.default_wing(
            self.dna, len(self.elements), self.space, self.inverted, self.main_index)
        self.selected = 0
        self.slat_var.set(self.main_index)
        self._refresh_element_box()
        self._sync_element_controls()
        self._update()

    def _on_select_element(self, _event=None) -> None:
        self.selected = self.element_box.current()
        self._sync_element_controls()
        self._update()

    def _on_position(self, key: str, value: float) -> None:
        if not self._ready:
            return
        setattr(self.element, {"chord": "chord_mm", "angle": "angle_deg",
                               "height": "height_mm", "overlap": "overlap_mm",
                               "gap": "gap_mm"}[key], value)
        if key == "height":
            # Die Hoehe gehoert zum Hauptelement und verschiebt die ganze Kette.
            for other in self.elements:
                other.height_mm = value
        self._update()

    def _on_shape(self, index: int, value: float, is_te: bool) -> None:
        if not self._ready:
            return
        if is_te:
            self.element.parameters[-1] = value / 100.0
        else:
            self.element.parameters[index] = value
        self._update()

    def _on_search(self, *_args) -> None:
        term = self.search_var.get().strip().lower()
        names = [n for n, _ in self.preset_names]
        if term:
            names = [n for n in names if term in n.lower()]
        self.preset_box["values"] = names
        self.preset_count.config(text=f"{len(names)} von {len(self.preset_names)}")

    def _on_preset(self, _event=None) -> None:
        index = dict(self.preset_names).get(self.preset_box.get())
        if index is None:
            return
        self.element.parameters = self.dna.parameters_of(
            self.dataset.vectors[index], self.dataset.te[index])
        self._sync_element_controls()
        self._update()

    def _on_random(self) -> None:
        latent, _ = self.dna.sample_valid(1)
        self.element.parameters = np.concatenate([
            self.dna.clip_to_bounds(latent[0]), [self.element.parameters[-1]]])
        self._sync_element_controls()
        self._update()

    def _on_side(self, _event=None) -> None:
        """Seite umschalten, auf der das Element neben dem Nachbarn sitzt."""
        keys = {"automatisch": "auto", "oberhalb": "oben", "unterhalb": "unten"}
        self.element.side = keys.get(self.side_box.get(), "auto")
        self._update()

    def _on_copy_shape(self) -> None:
        """Die Form des gewaehlten Elements auf alle uebrigen uebertragen.

        Lage, Winkel und Sehnenlaenge bleiben unberuehrt - nur die 13
        Formparameter werden kopiert. Beim Ausprobieren will man meistens
        genau das: ein Profil, verschieden eingebaut.
        """
        shape = np.array(self.element.parameters, dtype=float)
        for element in self.elements:
            element.parameters = shape.copy()
        self._update()

    def _on_export(self) -> None:
        """Kompletter Export fuer CAD, Simulation und Dokumentation."""
        from tkinter import filedialog, messagebox

        folder = filedialog.askdirectory(title="Ordner fuer den Export waehlen")
        if not folder:
            return

        try:
            span = float(self.span_var.get().replace(",", ".").strip() or 0.0)
        except ValueError:
            span = 0.0
        span = float(np.clip(span, 0.0, 10000.0))
        self.span_var.set(f"{span:.0f}")

        written = export.export_all(
            self.placed, self.space, folder, inverted=self.inverted,
            main_index=self.main_index, span_mm=span)

        # Die STEP ist die einzige Datei, die den CAD-Kern braucht. Fehlt er,
        # entsteht statt ihrer eine Notiz - dann soll hier auch nicht stehen,
        # sie sei geschrieben worden.
        fehlt = folder / "ANORDNUNG_STP_FEHLT.txt"
        if fehlt.exists():
            messagebox.showwarning(
                "Exportiert - ohne STEP",
                f"{len(written)} Dateien gespeichert in:\n{folder}\n\n"
                "Die STEP fuer das CAD fehlt. Alles andere ist vollstaendig.\n\n"
                + fehlt.read_text(encoding="utf-8").split("\n\n", 1)[-1])
            return

        messagebox.showinfo(
            "Exportiert",
            f"anordnung.stp gespeichert in:\n{folder}\n\n"
            "Das ist die Datei fuers CAD. Beim Import Millimeter einstellen.")

    # ==================================================================
    # Maus
    # ==================================================================

    def _hit(self, event) -> dict | None:
        if event.inaxes is not self.ax or not self.hotspots:
            return None
        cursor = np.array([event.x, event.y], dtype=float)
        best, best_score = None, HIT_TOLERANCE_PX
        for spot in self.hotspots:
            pixels = self.ax.transData.transform(spot["points"])
            distance = float(np.min(np.linalg.norm(pixels - cursor, axis=1)))
            if distance > HIT_TOLERANCE_PX:
                continue
            score = distance - spot.get("vorrang", 0.0)
            if score < best_score:
                best, best_score = spot, score
        return best

    def _show_tip(self, spot: dict | None) -> None:
        if spot is None:
            self.tip.set_visible(False)
        else:
            self.tip.set_text(spot["text"])
            self.tip.xy = spot["anchor"]
            self.tip.set_visible(True)
        self.canvas.draw_idle()

    def _on_motion(self, event) -> None:
        if self.pinned is not None:
            return
        spot = self._hit(event)
        label = spot["label"] if spot else None
        if label != getattr(self, "_hover_label", None):
            self._hover_label = label
            self._show_tip(spot)

    def _on_click(self, event) -> None:
        spot = self._hit(event)
        if spot is None:
            self.pinned = None
            self._hover_label = None
            self._show_tip(None)
            return
        # Klick auf ein Element waehlt es zusaetzlich aus.
        if spot.get("element") is not None and spot["element"] != self.selected:
            self.selected = spot["element"]
            self.element_box.current(self.selected)
            self._sync_element_controls()
            self._update()
        self.pinned = None if self.pinned == spot["label"] else spot["label"]
        self._show_tip(spot if self.pinned else None)

    # ==================================================================
    # Neuzeichnen
    # ==================================================================

    def _update(self) -> None:
        if not self._ready:
            return

        self.placed = wing.assemble(self.dna, self.elements, self.inverted, self.main_index)
        info = wing.summary(self.placed)
        self.hotspots = []

        for i in range(MAX_ELEMENTS):
            if i < len(self.placed):
                item = self.placed[i]
                chosen = i == self.selected
                self.el_lines[i].set_data(item.contour[:, 0], item.contour[:, 1])
                self.el_lines[i].set_color(self.f.gewaehlt if chosen else self.f.kontur)
                self.el_lines[i].set_linewidth(2.6 if chosen else 1.7)
                self.el_camber[i].set_data(item.camber[:, 0], item.camber[:, 1])
                if self.show["chord"].get():
                    chord_line = _segment(item.leading_edge, item.trailing_edge)
                    self.el_chord[i].set_data(chord_line[:, 0], chord_line[:, 1])
                else:
                    self.el_chord[i].set_data([], [])
                self._add_element_hotspot(item)
            else:
                self.el_lines[i].set_data([], [])
                self.el_camber[i].set_data([], [])
                self.el_chord[i].set_data([], [])

        self._draw_slots()
        self._draw_flow()
        self._draw_detail()
        self._draw_curvature()
        self._layout_axes()
        self._set_limits()
        self._write_readout(info)

        self.stagger_label.config(
            text=(f"daraus folgender Hoehenversatz: {self.element.stagger_mm:+.1f} mm"
                  if self.selected != self.main_index else
                  "Hauptelement - Bezugspunkt der Anordnung"))

        self.ax.set_title(
            f"{len(self.placed)} Element(e)  ·  "
            f"{'Abtriebsrichtung' if self.inverted else 'Auftriebsrichtung'}  ·  "
            f"Gesamttiefe {info['gesamttiefe_mm']:.0f} mm",
            fontsize=10, loc="left", color=self.f.schrift)

        if self.pinned is not None:
            spot = next((s for s in self.hotspots if s["label"] == self.pinned), None)
            self._show_tip(spot)
            if spot is None:
                self.pinned = None
        else:
            self.canvas.draw_idle()

    def _add_element_hotspot(self, item: wing.PlacedElement) -> None:
        e = item.element
        foil = item.profile
        radius = geometry.leading_edge_radius(foil)
        thickness = foil.max_thickness * e.chord_mm

        self.hotspots.append({
            "label": f"el{item.index}", "element": item.index,
            "points": item.contour, "anchor": tuple(item.contour[len(item.contour) // 4]),
            "text": (f"Element {item.index + 1} — {e.name}\n"
                     f"Sehne        {e.chord_mm:8.1f} mm\n"
                     f"Anstellwinkel{e.angle_deg:+8.1f} °\n"
                     f"Dicke        {thickness:8.2f} mm  ({foil.max_thickness * 100:.2f} %)\n"
                     f"Nasenradius  {radius * e.chord_mm:8.2f} mm\n"
                     f"Hinterkante  {foil.te_thickness * e.chord_mm:8.2f} mm\n"
                     f"Nase       ({item.leading_edge[0]:7.1f} |{item.leading_edge[1]:7.1f}) mm\n"
                     f"Hinterkante({item.trailing_edge[0]:7.1f} |{item.trailing_edge[1]:7.1f}) mm"),
        })

    def _draw_slots(self) -> None:
        show = self.show["slots"].get()
        for n, line in enumerate(self.slot_lines):
            if show and n < len(self.placed) - 1:
                gap, point_a, point_b = wing.slot_gap(self.placed[n], self.placed[n + 1])
                bridge = _segment(point_a, point_b, 20)
                line.set_data(bridge[:, 0], bridge[:, 1])
                self.hotspots.append({
                    "label": f"slot{n}", "element": None, "vorrang": 8.0,
                    "points": bridge, "anchor": tuple(bridge[len(bridge) // 2]),
                    "text": (f"Spalt {n + 1} → {n + 2}\n"
                             f"engste Stelle {gap:7.2f} mm\n"
                             f"{'zu eng fuer die Fertigung' if gap < wing.MIN_SLOT_MM else ''}"),
                })
            else:
                line.set_data([], [])

    def _draw_flow(self) -> None:
        """Nur der Pfeil, der zeigt, wo vorne ist."""
        if self.show["flow"].get() and self.placed:
            punkte = np.vstack([i.contour for i in self.placed])
            pfeil_y = float(punkte[:, 1].mean())
            vorn = float(punkte[:, 0].min())
            spanne = max(float(np.ptp(punkte[:, 0])), 1.0)
            arrow = _segment([vorn - 0.22 * spanne, pfeil_y],
                             [vorn - 0.04 * spanne, pfeil_y], 20)
            self.line_flow.set_data(arrow[:, 0], arrow[:, 1])
            self.hotspots.append({
                "label": "flow", "element": None, "points": arrow,
                "anchor": (float(arrow[0, 0]), pfeil_y),
                "text": "Anstroemung\nkommt von vorne, laeuft nach hinten (+x)",
            })
        else:
            self.line_flow.set_data([], [])

    def _draw_detail(self) -> None:
        """Nasenkreis und groesste Dicke des gewaehlten Elements."""
        if not self.show["detail"].get() or not self.placed:
            self.line_nose.set_data([], [])
            self.line_thick.set_data([], [])
            return

        item = self.placed[self.selected]
        e, foil = item.element, item.profile
        turn = wing._turn(e.angle_deg, self.inverted)

        radius = geometry.leading_edge_radius(foil) * e.chord_mm
        angle = np.linspace(0, 2 * np.pi, 80)
        near = (foil.x > 0) & (foil.x <= 0.02)
        slope = (float(np.sum(foil.x[near] * foil.camber[near]) /
                       np.sum(foil.x[near] ** 2)) if np.any(near) else 0.0)
        direction = np.array([1.0, slope]) / np.hypot(1.0, slope)
        centre = radius * direction
        circle = centre + radius * np.column_stack([np.cos(angle), np.sin(angle)])
        circle = geometry.rotate(circle, turn) + item.leading_edge
        self.line_nose.set_data(circle[:, 0], circle[:, 1])

        i_t = int(np.argmax(foil.thickness))
        seg = _segment([foil.x[i_t], foil.y_lower[i_t]],
                       [foil.x[i_t], foil.y_upper[i_t]]) * e.chord_mm
        seg = geometry.rotate(seg, turn) + item.leading_edge
        self.line_thick.set_data(seg[:, 0], seg[:, 1])

        self.hotspots.append({
            "label": "thick", "element": None, "vorrang": 8.0,
            "points": seg, "anchor": tuple(seg.mean(axis=0)),
            "text": (f"Groesste Dicke (Element {self.selected + 1})\n"
                     f"Dicke    {foil.max_thickness * e.chord_mm:7.2f} mm"
                     f"  ({foil.max_thickness * 100:.2f} %)\n"
                     f"Position {foil.x[i_t] * e.chord_mm:7.2f} mm"
                     f"  ({foil.x[i_t] * 100:.1f} % der Sehne)"),
        })
        self.hotspots.append({
            "label": "nose", "element": None, "vorrang": 8.0,
            "points": circle, "anchor": tuple(circle[len(circle) // 4]),
            "text": (f"Nasenkreis (Element {self.selected + 1})\n"
                     f"Radius {radius:7.2f} mm"
                     f"  ({geometry.leading_edge_radius(foil) * 100:.2f} % der Sehne)"),
        })

    def _draw_curvature(self) -> None:
        if not self.show["curvature"].get():
            return
        foil = self.placed[self.selected].profile
        k = geometry.curvature(foil.x, foil.y_upper)
        mask = (foil.x > 0.02) & (foil.x < 0.98)
        self.line_k.set_data(foil.x[mask], np.clip(k[mask], -50, 50))

    def _layout_axes(self) -> None:
        """Verteilt die Hoehe auf Hauptbild und die zugeschalteten Diagramme."""
        zeigen = self.show["curvature"].get()
        self.ax_k.set_visible(zeigen)
        if zeigen:
            self.ax.set_position((0.10, 0.40, 0.87, 0.55))
            self.ax_k.set_position((0.10, 0.07, 0.87, 0.22))
        else:
            self.ax.set_position((0.10, 0.12, 0.87, 0.82))

    def _set_limits(self) -> None:
        if not self.placed:
            return
        all_points = np.vstack([i.contour for i in self.placed])
        margin = 0.08 * max(np.ptp(all_points[:, 0]), 1.0)
        self.ax.set_xlim(all_points[:, 0].min() - 2 * margin, all_points[:, 0].max() + margin)
        self.ax.set_ylim(all_points[:, 1].min() - margin, all_points[:, 1].max() + margin)

    def _write_readout(self, info: dict) -> None:
        gaps = "  ".join(f"{g:.1f}" for g in info["spalte_mm"]) or "-"
        self.readout.config(text=(
            f"Elemente        {info['elemente']:8d}\n"
            f"Gesamttiefe     {info['gesamttiefe_mm']:8.1f} mm\n"
            f"Bauhoehe        {info['bauhoehe_mm']:8.1f} mm\n"
            f"tiefster Punkt  {info['tiefste_stelle_mm']:8.1f} mm\n"
            f"hoechster Punkt {info['hoechste_stelle_mm']:8.1f} mm\n"
            f"Sehnensumme     {info['sehnensumme_mm']:8.1f} mm\n"
            f"Spalte [mm]     {gaps}"))
        problems = info["probleme"]
        self.problems.config(
            text=("\n".join("! " + p for p in problems) if problems
                  else "Geometrie in Ordnung - nichts durchdringt sich, "
                       "kein Spalt zu eng."),
            fg=self.f.warnung if problems else self.f.gut)

    def run(self) -> None:
        self.root.mainloop()


def launch(model_path: str | Path, dataset_path: str | Path | None = None,
           depth_mm: float = 700.0, floor_mm: float = 300.0, height_mm: float = 200.0,
           count: int = 3, inverted: bool = True, thema: str | None = None) -> None:
    """Startet die Live-Ansicht."""
    try:
        import tkinter  # noqa: F401
    except ImportError as exc:  # pragma: no cover
        raise SystemExit(
            "tkinter ist nicht verfuegbar. Unter Linux hilft:  sudo apt install python3-tk"
        ) from exc

    dna = ProfileDNA.load(model_path)
    dataset = None
    if dataset_path is not None and Path(dataset_path).exists():
        dataset = Dataset.load(dataset_path)
    space = wing.BuildSpace(depth_mm=depth_mm, floor_mm=floor_mm, height_mm=height_mm)
    WingViewer(dna, dataset, space=space, count=count, inverted=inverted,
               thema=thema).run()
