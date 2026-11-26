"""
Studienfenster: viele Konstellationen, von der Simulation bewertet.

Warum ein zweites Fenster
-------------------------
Die Live-Ansicht (viewer.py) ist der Zeichentisch fuer EINE Anordnung: Man
schiebt einen Regler und sieht sofort, was passiert. Das ist genau das
Richtige, um ein Gefuehl fuer die Geometrie zu bekommen - und genau das
Falsche fuer eine Studie. Eine Studie hat keine Regler, an denen ein Mensch
dreht. Sie hat Grenzen, innerhalb derer ein Algorithmus dreht, und sie
laeuft Stunden bis Tage, waehrend die Simulation bewertet.

Deshalb zeigt dieses Fenster etwas ganz anderes:

    links   wie der Lauf vorankommt und wie der Beste gerade aussieht
    rechts  die Grenzen, in denen gesucht werden darf, und der Stand

Bedient wird damit derselbe Lauf, den auch tools/schleife.py faehrt -
derselbe Zustand in lauf.json, dieselben Flaggen, dieselbe Kette. Das
Fenster ist eine Sichtscheibe auf den Lauf, kein eigener Mechanismus. Man
kann einen Lauf hier starten, das Fenster zumachen, ihn auf dem
Rechenknoten weiterfahren und spaeter hier wieder hineinschauen.

Die Bewertung
-------------
Drei Moeglichkeiten, und nur die mittlere ist die richtige fuer eine
Studie, die etwas gilt:

    Panelverfahren   rechnet hier, in Sekunden, reibungsfrei. Beweist die
                     Kette, nicht den Fluegel. Zum Ausprobieren.
    auf die Simulation warten
                     Dieses Fenster rechnet gar nichts. CAD und CFD laufen
                     anderswo (Rechenknoten), hier wird nur zugesehen und
                     die naechste Generation gezeugt, sobald alle Flaggen
                     stehen. Das ist der Ernstfall.
    Programm         ein eigener Aufruf je Kandidat.

Aufruf:
    python -m fse_aero.cli studie

Benoetigt tkinter (bei Python unter Windows und macOS standardmaessig dabei;
unter Linux gegebenenfalls das Paket python3-tk nachinstallieren).
"""

from __future__ import annotations

import json
import queue
import threading
from pathlib import Path

import numpy as np

from . import anzeige, schleife, starccm, treiber, wing
from .parametrization import ProfileDNA


# Wie oft das Fenster nachsieht, ob der Lauf etwas Neues gemeldet hat.
TAKT_MS = 300




def winkel_lesen(text: str) -> list[float]:
    """'-2 -1 -0,5 0' oder '-2; -1; 0.5' -> [-2.0, -1.0, -0.5, 0.0].

    Getrennt wird mit Leerzeichen oder Semikolon; ein Komma ist ein
    Dezimalkomma (auch '-2, -1, 0' geht: '-2,' wird zu -2).
    """
    teile = [x.replace(",", ".") for x in text.replace(";", " ").split() if x]
    try:
        return [float(x) for x in teile]
    except ValueError as fehler:
        raise ValueError(f"Sweep-Winkel '{text}' sind keine Zahlen - mit Leerzeichen "
                         "trennen, z.B.  -2 -1 -0.5 0 0.5 1 2") from fehler


def winkeltext(winkel) -> str:
    return " ".join(f"{float(w):g}" for w in (winkel or []))

class StudienFenster:
    """Ein Studienlauf: anlegen, fahren, zusehen."""

    def __init__(self, dna: ProfileDNA, ordner: str | Path = "laeufe/studie",
                 vorgabe: schleife.Laufkonfiguration | None = None,
                 thema: str | None = None,
                 star: starccm.StarEinstellungen | None = None):
        import tkinter as tk
        from tkinter import ttk

        self.tk, self.ttk = tk, ttk
        self.f = anzeige.hole(thema)
        self.dna = dna
        self.vorgabe = vorgabe or schleife.Laufkonfiguration()
        # Wie Star-CCM+ gestartet wird - aus config/default.yaml, im Fenster
        # nicht einstellbar. Pfade gehoeren in die Konfigurationsdatei.
        self.star = star or starccm.StarEinstellungen()
        self.lauf: schleife.Lauf | None = None

        # Der Lauf laeuft in einem eigenen Faden, damit das Fenster waehrend
        # einer stundenlangen Simulation bedienbar bleibt. Zwischen beiden
        # liegt nur diese Warteschlange und ein Schalter - kein gemeinsamer
        # Zustand, an dem sich zwei Faeden in die Quere kommen koennten.
        self.meldungen: queue.Queue[str] = queue.Queue()
        self.arbeiter: threading.Thread | None = None
        self.anhalten = threading.Event()

        self.root = tk.Tk()
        anzeige.anwenden(self.root, self.f)
        self.root.title("FSE Aero - Studie")
        self.root.geometry("1500x920")
        self.root.minsize(1150, 720)

        self._takt_id: str | None = None
        self._build_plot()
        self._build_controls()
        self.ordner_var.set(str(ordner))
        self._lauf_laden(still=True)
        # Beim Schliessen den laufenden Takt abbestellen. Ohne das ruft Tk
        # nach dem Zerstoeren des Fensters noch einmal in eine Funktion, die
        # es nicht mehr gibt - und meldet das als Fehler, der nach einem
        # Programmfehler aussieht, aber keiner ist.
        self.root.protocol("WM_DELETE_WINDOW", self.schliessen)
        self.root.bind("<Destroy>", self._beim_zerstoeren)
        self._takt_id = self.root.after(TAKT_MS, self._takt)

    # ==================================================================
    # Zeichenflaeche
    # ==================================================================

    def _build_plot(self) -> None:
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure

        frame = self.tk.Frame(self.root, bg=self.f.flaeche)
        frame.pack(side="left", fill="both", expand=True)

        self.figure = Figure(figsize=(9.4, 8.4), dpi=100, facecolor=self.f.flaeche)
        self.ax_verlauf = self.figure.add_axes((0.10, 0.58, 0.86, 0.36))
        self.ax_form = self.figure.add_axes((0.10, 0.07, 0.86, 0.40))

        for achse in (self.ax_verlauf, self.ax_form):
            anzeige.achse_einfaerben(achse, self.f)

        (self.line_fuehrend,) = self.ax_verlauf.plot(
            [], [], color=self.f.bester, lw=2.4, label="Bester ueberhaupt")
        # Auf dunklem Grund verschwindet eine durchscheinende Linie fast -
        # deshalb duenn und etwas blasser statt stark durchscheinend.
        (self.line_gen,) = self.ax_verlauf.plot(
            [], [], color=self.f.bester, lw=1.0, alpha=0.75,
            label="Bester der Generation")
        (self.line_mittel,) = self.ax_verlauf.plot(
            [], [], color=self.f.mittel, lw=1.3, ls="--", label="Mittel der Bewerteten")
        self.ax_verlauf.set_xlabel("Generation")
        self.ax_verlauf.set_ylabel("Guete")
        legende = self.ax_verlauf.legend(loc="lower right", fontsize=8,
                                         facecolor=self.f.feld,
                                         edgecolor=self.f.rand)
        for text in legende.get_texts():
            text.set_color(self.f.schrift)

        self.form_linien = [
            self.ax_form.plot([], [], color=self.f.kontur, lw=1.8)[0] for _ in range(8)]
        self.ax_form.set_aspect("equal")
        self.ax_form.set_xlabel("x [mm]  (nach hinten, 0 = Nase des Hauptelements)")
        self.ax_form.set_ylabel("y [mm]")

        self.canvas = FigureCanvasTkAgg(self.figure, master=frame)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

    # ==================================================================
    # Bedienelemente
    # ==================================================================

    def _build_controls(self) -> None:
        tk, ttk = self.tk, self.ttk

        aussen = tk.Frame(self.root, width=470)
        aussen.pack(side="right", fill="y")
        aussen.pack_propagate(False)

        leinwand = tk.Canvas(aussen, highlightthickness=0, borderwidth=0)
        rollbalken = ttk.Scrollbar(aussen, orient="vertical", command=leinwand.yview)
        rollbalken.pack(side="right", fill="y")
        leinwand.pack(side="left", fill="both", expand=True)
        leinwand.configure(yscrollcommand=rollbalken.set)

        panel = tk.Frame(leinwand, padx=14, pady=10)
        fenster = leinwand.create_window((0, 0), window=panel, anchor="nw")
        panel.bind("<Configure>",
                   lambda e: leinwand.configure(scrollregion=leinwand.bbox("all")))
        leinwand.bind("<Configure>",
                      lambda e: leinwand.itemconfigure(fenster, width=e.width))

        def rad(event):
            schritt = -1 if getattr(event, "delta", 0) > 0 or event.num == 4 else 1
            leinwand.yview_scroll(schritt, "units")

        for widget in (leinwand, panel):
            for evt in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                widget.bind(evt, rad)

        # --- Lauf ---------------------------------------------------------
        self._heading(panel, "LAUF")
        self.ordner_var = tk.StringVar()
        ttk.Entry(panel, textvariable=self.ordner_var).pack(fill="x")
        tk.Label(panel, text="Ordner des Laufs - hier liegt alles, was entsteht",
                 font=("Segoe UI", 8), fg=self.f.leise, anchor="w").pack(fill="x")
        reihe = tk.Frame(panel)
        reihe.pack(fill="x", pady=(4, 0))
        ttk.Button(reihe, text="Oeffnen", command=self._on_oeffnen).pack(
            side="left", expand=True, fill="x", padx=(0, 3))
        ttk.Button(reihe, text="Neu anlegen", command=self._on_neu).pack(
            side="left", expand=True, fill="x", padx=(3, 0))

        # --- Aufbau -------------------------------------------------------
        self._heading(panel, "AUFBAU DER STUDIE")
        self.aufbau = {}
        for schluessel, text, wert in (
            ("elemente", "Anzahl Elemente", self.vorgabe.elemente),
            ("slats", "davon Slats (vorne)", self.vorgabe.slats),
            ("population", "Kandidaten je Generation", self.vorgabe.population),
            ("generationen", "Generationen hoechstens", self.vorgabe.generationen),
            ("zufallszahl", "Zufallszahl (Wiederholbarkeit)", self.vorgabe.zufallszahl),
        ):
            self.aufbau[schluessel] = self._zahl(panel, text, wert, 0)

        # Hoehe ueber der Strasse: gilt fuer jeden Kandidaten gleich und wird
        # nicht optimiert. Die Basis-Simulation hat die Strasse bei y = 0.
        self.boden = self._zahl(panel, "Bodenabstand tiefster Punkt [mm]",
                                self.vorgabe.bodenabstand_mm, 0)

        self.abtrieb_var = tk.BooleanVar(value=self.vorgabe.abtriebsrichtung)
        ttk.Checkbutton(panel, text="Abtriebsrichtung (Profile umgedreht)",
                        variable=self.abtrieb_var).pack(anchor="w", pady=(2, 0))

        # --- Anstellwinkel-Sweep -------------------------------------------
        self._heading(panel, "ANSTELLWINKEL-SWEEP")
        tk.Label(panel, text="Winkel in Grad, leer = kein Sweep",
                 font=("Segoe UI", 9), anchor="w").pack(fill="x")
        self.sweep_var = tk.StringVar(value=winkeltext(self.vorgabe.sweep_winkel))
        ttk.Entry(panel, textvariable=self.sweep_var).pack(fill="x")
        tk.Label(panel,
                 text=("z.B.  -2 -1 -0.5 0 0.5 1 2   (0 muss dabei sein)\n"
                       "Jeder Kandidat wird bei jedem Winkel gerechnet,\n"
                       "alle in einer Rechnung (je Winkel eine Region).\n"
                       "Ganzer Fluegel um die Main-Nase, + = mehr Abtrieb.\n"
                       "Die Basis-Sim braucht je Winkel ausser 0 eine\n"
                       "Kette wie AOA_1 (AOA_1, AOA_2, ...)."),
                 font=("Segoe UI", 8), fg=self.f.leise, justify="left",
                 anchor="w").pack(fill="x")
        self.sweep_ziel_var = self._zahl(
            panel, "Ziel-Abtrieb (leer = hoechster zaehlt)",
            "" if self.vorgabe.sweep_ziel_abtrieb is None
            else self.vorgabe.sweep_ziel_abtrieb, 3)
        tk.Label(panel,
                 text=("Mit Ziel (Phi): es zaehlt der Winkel mit dem\n"
                       "kleinsten Widerstand, der das Ziel erreicht\n"
                       "(zwischen den Winkeln interpoliert, 1,5 Grad\n"
                       "Abstand zur Abloesung). Dazu Zielgroesse\n"
                       "'widerstand' + minimieren waehlen."),
                 font=("Segoe UI", 8), fg=self.f.leise, justify="left",
                 anchor="w").pack(fill="x")

        # --- Bauraum ------------------------------------------------------
        # Kandidaten, die nicht hineinpassen, werden gar nicht erst gerechnet.
        self._heading(panel, "BAURAUM")
        self.bauraum = {}
        for schluessel, text in (
            ("bauraum_tiefe_mm", "Laenge hoechstens [mm]"),
            ("bauraum_unterkante_mm", "Mindesthoehe ueber Strasse [mm]"),
            ("bauraum_oberkante_mm", "Oberkante hoechstens [mm]"),
        ):
            self.bauraum[schluessel] = self._zahl(
                panel, text, getattr(self.vorgabe, schluessel), 0)
        self.bauraum_var = tk.BooleanVar(value=self.vorgabe.bauraum_pruefen)
        ttk.Checkbutton(panel, text="Bauraum einhalten (sonst nicht rechnen)",
                        variable=self.bauraum_var).pack(anchor="w", pady=(2, 0))
        tk.Label(panel,
                 text=("Hoehen ueber der Strasse. Der Fluegel sitzt mit\n"
                       "seinem tiefsten Punkt auf dem Bodenabstand oben\n"
                       "(45 = 30 Mindesthoehe + 15 Sicherheit fuer Nicken,\n"
                       "Wanken, Sturz). Nie unter der Mindesthoehe."),
                 font=("Segoe UI", 8), fg=self.f.leise, justify="left",
                 anchor="w").pack(fill="x")

        # --- Ziel ---------------------------------------------------------
        self._heading(panel, "ZIELGROESSE")
        tk.Label(panel, text="Schluessel aus ERGEBNIS.txt oder Formel darueber",
                 font=("Segoe UI", 9), anchor="w").pack(fill="x")
        self.ziel_var = tk.StringVar(value=self.vorgabe.zielgroesse)
        ttk.Entry(panel, textvariable=self.ziel_var).pack(fill="x")
        tk.Label(panel,
                 text=("Team-Vorgabe:  abtrieb - 0.46 * widerstand\n"
                       "(Tauschkurs aus der Rundenzeitsimulation)"),
                 font=("Consolas", 8), fg=self.f.leise, justify="left",
                 anchor="w").pack(fill="x")
        reihe = tk.Frame(panel)
        reihe.pack(fill="x", pady=(2, 0))
        tk.Label(reihe, text="Richtung", font=("Segoe UI", 9)).pack(side="left")
        self.richtung_box = ttk.Combobox(reihe, state="readonly", width=12,
                                         values=["maximieren", "minimieren"])
        self.richtung_box.set(self.vorgabe.richtung)
        self.richtung_box.pack(side="right")
        tk.Label(panel,
                 text=("Die Schluessel schreibt die Simulation in\n"
                       "ERGEBNIS.txt. Fehlt einer davon, gilt der\n"
                       "Kandidat als gescheitert."),
                 font=("Segoe UI", 8), fg=self.f.leise, justify="left",
                 anchor="w").pack(fill="x")

        self._heading(panel, "HARTE GRENZEN")
        tk.Label(panel,
                 text=("Eine Bedingung je Zeile. Wer eine davon reisst,\n"
                       "landet hinter jedem, der alle einhaelt - egal wie\n"
                       "gut seine Guete ist. Leer lassen heisst: keine."),
                 font=("Segoe UI", 8), fg=self.f.leise, justify="left",
                 anchor="w").pack(fill="x")
        self.bedingungen = tk.Text(panel, height=3, font=("Consolas", 9),
                                   wrap="none", bg=self.f.feld,
                                   fg=self.f.schrift,
                                   insertbackground=self.f.schrift,
                                   relief="flat")
        self.bedingungen.pack(fill="x", pady=(2, 0))
        tk.Label(panel, text="z.B.  widerstand < 0.7      cp_min > -8",
                 font=("Consolas", 8), fg=self.f.leise,
                 anchor="w").pack(fill="x")

        # --- Grenzen ------------------------------------------------------
        self._heading(panel, "GRENZEN DER SUCHE")
        tk.Label(panel,
                 text=("Der Bereich, in dem der Algorithmus drehen darf.\n"
                       "Eng gesetzt findet er schneller etwas, aber\n"
                       "vielleicht nicht das Beste."),
                 font=("Segoe UI", 8), fg=self.f.leise, justify="left",
                 anchor="w").pack(fill="x", pady=(0, 4))
        self.grenzen = {}
        for schluessel, text, wert, nachkomma in (
            ("haupt_sehne_min_mm", "Sehne Hauptelement von [mm]",
             self.vorgabe.haupt_sehne_min_mm, 0),
            ("haupt_sehne_max_mm", "                    bis [mm]",
             self.vorgabe.haupt_sehne_max_mm, 0),
            ("verhaeltnis_min_prozent", "Folgeelemente von [% vom Main]",
             self.vorgabe.verhaeltnis_min_prozent, 0),
            ("verhaeltnis_max_prozent", "                  bis [%]",
             self.vorgabe.verhaeltnis_max_prozent, 0),
            ("winkel_min_grad", "Anstellwinkel von [Grad]",
             self.vorgabe.winkel_min_grad, 1),
            ("winkel_max_grad", "                 bis [Grad]",
             self.vorgabe.winkel_max_grad, 1),
            ("overlap_von_mm", "Overlap von [mm]",
             self.vorgabe.overlap_von_mm, 1),
            ("overlap_bis_mm", "            bis [mm]",
             self.vorgabe.overlap_bis_mm, 1),
            ("spalt_von_mm", "Slot Gap von [mm]",
             self.vorgabe.spalt_von_mm, 1),
            ("spalt_bis_mm", "             bis [mm]",
             self.vorgabe.spalt_bis_mm, 1),
            ("min_spalt_mm", "Spalt nie enger als [mm]",
             self.vorgabe.min_spalt_mm, 1),
            ("min_verengung", "Schlitz verengt sich mind. [x]",
             self.vorgabe.min_verengung, 2),
        ):
            self.grenzen[schluessel] = self._zahl(panel, text, wert, nachkomma)

        # --- Ende ---------------------------------------------------------
        self._heading(panel, "WANN SCHLUSS IST")
        self.stillstand = {
            "generationen": self._zahl(panel, "Stillstand nach Generationen",
                                       self.vorgabe.stillstand_generationen, 0),
            "schwelle": self._zahl(panel, "was als Verbesserung zaehlt [%]",
                                   self.vorgabe.stillstand_schwelle * 100, 2),
        }
        self.zielwert_var = self._zahl(
            panel, "Zielwert (leer = keiner)",
            self.vorgabe.zielwert if self.vorgabe.zielwert is not None else "", 0)
        tk.Label(panel,
                 text=("0 Generationen schaltet den Abbruch ab. Sonst hoert\n"
                       "der Lauf von selbst auf, sobald sich der Beste so\n"
                       "lange kaum noch verbessert - das spart Rechenzeit."),
                 font=("Segoe UI", 8), fg=self.f.leise, justify="left",
                 anchor="w").pack(fill="x")

        # --- Bewertung ----------------------------------------------------
        self._heading(panel, "GEOMETRIE")
        tk.Label(panel,
                 text=("Die STEP baut dieses Programm selbst (OpenCascade),\n"
                       "direkt aus den Punktdateien. Kein CAD dazwischen."),
                 font=("Segoe UI", 8), fg=self.f.leise, justify="left",
                 anchor="w").pack(fill="x")
        # Der Weg ueber ein fremdes CAD (SolidWorks-Makro) ist im Programm
        # weiter vorhanden - tools/schleife.py --cad <befehl> -, steht aber
        # nicht mehr im Fenster. Fuer die Studie wird er nicht gebraucht,
        # und eine Wahl, die niemand trifft, ist nur eine Gelegenheit, sich
        # zu vertun.
        self.cad_var = tk.StringVar(value=treiber.CAD_PYTHON)
        self.cad_befehl = tk.StringVar(value="")

        self.abgleich_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(panel, text="STEP gegen die Vorgabe nachmessen",
                        variable=self.abgleich_var).pack(anchor="w", pady=(4, 0))
        self.toleranz = self._zahl(panel, "erlaubte Abweichung [mm]", 0.20, 2)

        self._heading(panel, "WER BEWERTET")
        self.bewertung_var = tk.StringVar(value=treiber.BEWERTUNG_STARCCM)
        for wert, text in (
            (treiber.BEWERTUNG_STARCCM, "Star-CCM+ (Makro, eine Rechnung nach der anderen)"),
            (treiber.BEWERTUNG_WARTEN, "auf die Simulation warten"),
            ("befehl", "dieses Programm je Kandidat aufrufen:"),
        ):
            ttk.Radiobutton(panel, text=text, value=wert,
                            variable=self.bewertung_var).pack(anchor="w")
        self.bewertung_befehl = tk.StringVar(value="tools/haken/cfd.sh")
        ttk.Entry(panel, textvariable=self.bewertung_befehl).pack(fill="x")
        tk.Label(panel,
                 text=("Star-CCM+: Das Programm startet Star-CCM+ fuer jeden\n"
                       "Kandidaten selbst. Pfade stehen in config/default.yaml\n"
                       "unter starccm:. Anhalten beendet auch eine laufende\n"
                       "Rechnung - die Lizenz ist dann sofort frei.\n\n"
                       "Warten: Das Programm baut die STEP und legt sie im\n"
                       "Kandidatenordner ab. Die Simulation laeuft anderswo\n"
                       "und hinterlegt dort ERGEBNIS.txt und die Flagge FERTIG.\n\n"
                       "Aufrufen: dasselbe, nur startet das Programm die\n"
                       "Simulation selbst. Der Kandidatenordner wird als\n"
                       "letztes Argument angehaengt."),
                 font=("Segoe UI", 8), fg=self.f.leise, justify="left",
                 anchor="w").pack(fill="x")

        # --- Knoepfe ------------------------------------------------------
        ttk.Separator(panel).pack(fill="x", pady=9)
        reihe = tk.Frame(panel)
        reihe.pack(fill="x")
        self.start_knopf = ttk.Button(reihe, text="Studie laufen lassen",
                                      command=self._on_start)
        self.start_knopf.pack(side="left", expand=True, fill="x", padx=(0, 3))
        self.stopp_knopf = ttk.Button(reihe, text="Anhalten",
                                      command=self._on_stopp, state="disabled")
        self.stopp_knopf.pack(side="left", expand=True, fill="x", padx=(3, 0))
        ttk.Button(panel, text="Abschlussbericht schreiben",
                   command=self._on_bericht).pack(fill="x", pady=(4, 0))

        # --- Stand --------------------------------------------------------
        self._heading(panel, "STAND")
        self.stand = tk.Label(panel, text="", justify="left", anchor="w",
                              font=("Consolas", 9), fg=self.f.schrift, wraplength=420)
        self.stand.pack(fill="x")
        self.protokoll = tk.Text(panel, height=9, font=("Consolas", 8),
                                 wrap="none", state="disabled",
                                 bg=self.f.feld, fg=self.f.schrift,
                                 insertbackground=self.f.schrift, relief="flat")
        self.protokoll.pack(fill="x", pady=(6, 0))

    def _heading(self, parent, text: str) -> None:
        tk = self.tk
        tk.Label(parent, text=text, font=("Segoe UI", 9, "bold"), fg=self.f.leise,
                 anchor="w").pack(fill="x", pady=(12, 3))
        self.ttk.Separator(parent).pack(fill="x", pady=(0, 5))

    def _zahl(self, parent, text: str, wert: float, nachkomma: int):
        """Eine Zeile mit Beschriftung links und Zahlenfeld rechts."""
        tk, ttk = self.tk, self.ttk
        reihe = tk.Frame(parent)
        reihe.pack(fill="x", pady=1)
        tk.Label(reihe, text=text, font=("Segoe UI", 9)).pack(side="left")
        if wert == "" or wert is None:
            text = ""
        elif nachkomma:
            text = f"{float(wert):.{nachkomma}f}"
        else:
            text = f"{int(wert)}"
        var = tk.StringVar(value=text)
        ttk.Entry(reihe, textvariable=var, width=9, justify="right").pack(side="right")
        return var

    def _lies_optional(self, var) -> float | None:
        """Ein leeres Feld heisst 'nicht gesetzt', nicht 'null'."""
        text = str(var.get()).strip().replace(",", ".")
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None

    def _lies(self, var, fallback: float) -> float:
        try:
            return float(str(var.get()).replace(",", "."))
        except ValueError:
            return float(fallback)

    # ==================================================================
    # Lauf anlegen, oeffnen, fahren
    # ==================================================================

    def _konfiguration(self) -> schleife.Laufkonfiguration:
        """Aus den Eingabefeldern die Konfiguration des Laufs bauen."""
        werte = {}
        for schluessel, var in self.aufbau.items():
            werte[schluessel] = int(self._lies(var, getattr(self.vorgabe, schluessel)))
        for schluessel, var in self.grenzen.items():
            werte[schluessel] = self._lies(var, getattr(self.vorgabe, schluessel))
        for schluessel, var in self.bauraum.items():
            werte[schluessel] = self._lies(var, getattr(self.vorgabe, schluessel))
        werte["bauraum_pruefen"] = bool(self.bauraum_var.get())
        return schleife.Laufkonfiguration(
            abtriebsrichtung=bool(self.abtrieb_var.get()),
            zielgroesse=self.ziel_var.get().strip() or "abtrieb",
            richtung=self.richtung_box.get(),
            stillstand_generationen=int(self._lies(
                self.stillstand["generationen"], 10)),
            stillstand_schwelle=self._lies(self.stillstand["schwelle"], 0.5) / 100.0,
            zielwert=self._lies_optional(self.zielwert_var),
            nebenbedingungen=[z.strip() for z
                              in self.bedingungen.get("1.0", "end").splitlines()
                              if z.strip()],
            # Das Panelverfahren sortiert hier nicht vor: In einer Studie, die
            # rein auf der Simulation beruht, darf kein zweites, gröberes
            # Verfahren Kandidaten aussortieren, bevor die Simulation sie
            # ueberhaupt gesehen hat.
            stroemung_vorfiltern=False,
            bodenabstand_mm=self._lies(self.boden, self.vorgabe.bodenabstand_mm),
            sweep_winkel=winkel_lesen(self.sweep_var.get()),
            sweep_ziel_abtrieb=self._lies_optional(self.sweep_ziel_var),
            **werte)

    def _einstellungen(self) -> treiber.Einstellungen:
        bewertung = self.bewertung_var.get()
        if bewertung == "befehl":
            bewertung = self.bewertung_befehl.get().strip()
        cad = self.cad_var.get()
        if cad == "befehl":
            cad = self.cad_befehl.get().strip()
        return treiber.Einstellungen(
            cad=cad, bewertung=bewertung,
            abgleich=bool(self.abgleich_var.get()),
            toleranz_mm=self._lies(self.toleranz, 0.20),
            star=self.star)

    def _on_neu(self) -> None:
        from tkinter import messagebox
        ordner = Path(self.ordner_var.get().strip() or "laeufe/studie")
        if (ordner / schleife.ZUSTANDSDATEI).exists():
            if not messagebox.askyesno(
                    "Lauf ueberschreiben?",
                    f"In {ordner} liegt bereits ein Lauf.\n\n"
                    "Neu anlegen loescht ihn mit allen Ergebnissen. "
                    "Wirklich?"):
                return
        try:
            konfiguration = self._konfiguration()
        except ValueError as fehler:
            messagebox.showerror("Eingabe unverstaendlich", str(fehler))
            return
        probleme = konfiguration.bauraum_probleme()
        if probleme:
            messagebox.showerror("Bauraum und Bodenabstand passen nicht",
                                 "\n\n".join(probleme))
            return
        probleme = konfiguration.sweep_probleme()
        if probleme:
            messagebox.showerror("Anstellwinkel-Sweep passt nicht",
                                 "\n\n".join(probleme))
            return
        for bedingung in konfiguration.nebenbedingungen:
            try:
                schleife.pruefe_bedingung(bedingung, {"status": "ok"})
            except schleife.ZielFehler as fehler:
                # "Schluessel gibt es nicht" ist hier normal - die Zahlen
                # kommen erst von der Simulation. Alles andere ist ein
                # Tippfehler, und den zeigt man besser jetzt als in
                # Generation 1, wenn schon zwoelf Faelle gerechnet sind.
                if "steht nicht in" not in str(fehler):
                    messagebox.showerror("Nebenbedingung unverstaendlich",
                                         f"{bedingung}\n\n{fehler}")
                    return
        try:
            lauf = schleife.Lauf(ordner, self.dna)
            lauf.start(konfiguration, ueberschreiben=True)
        except Exception as fehler:
            messagebox.showerror("Der Lauf liess sich nicht anlegen", str(fehler))
            return
        self.lauf = lauf
        self._melde(f"Neuer Lauf in {ordner}.")
        self._melde(f"{lauf.konfiguration.population} Kandidaten in "
                    "Generation 1 exportiert.")
        self._zeichnen()

    def _on_oeffnen(self) -> None:
        self._lauf_laden(still=False)

    def _lauf_laden(self, still: bool) -> None:
        from tkinter import messagebox
        ordner = Path(self.ordner_var.get().strip() or "laeufe/studie")
        if not (ordner / schleife.ZUSTANDSDATEI).exists():
            self.lauf = None
            if not still:
                messagebox.showinfo(
                    "Kein Lauf da",
                    f"In {ordner} liegt noch kein Lauf.\n\n"
                    "Mit 'Neu anlegen' einen anfangen.")
            self._zeichnen()
            return
        lauf = schleife.Lauf(ordner, self.dna)
        try:
            lauf.laden()
        except Exception as fehler:
            self.lauf = None
            if not still:
                messagebox.showerror("Der Lauf liess sich nicht lesen", str(fehler))
            return
        self.lauf = lauf
        self._felder_aus_lauf(lauf.konfiguration)
        if not still:
            self._melde(f"Lauf in {ordner} geoeffnet.")
        self._zeichnen()

    def _felder_aus_lauf(self, cfg: schleife.Laufkonfiguration) -> None:
        """Die Einstellungen eines vorhandenen Laufs in die Felder schreiben.

        Aendern laesst sich daran nichts mehr: Sie stehen in lauf.json und
        gelten fuer den ganzen Lauf. Haette Generation 12 andere Grenzen als
        Generation 1, waere der Verlauf nicht mehr zu deuten.
        """
        for schluessel, var in self.aufbau.items():
            var.set(str(int(getattr(cfg, schluessel))))
        for schluessel, var in self.grenzen.items():
            wert = float(getattr(cfg, schluessel))
            var.set(f"{wert:.3f}" if abs(wert) < 10 else f"{wert:.0f}")
        self.abtrieb_var.set(cfg.abtriebsrichtung)
        self.boden.set(f"{cfg.bodenabstand_mm:.0f}")
        self.sweep_var.set(winkeltext(getattr(cfg, "sweep_winkel", [])))
        ziel = getattr(cfg, "sweep_ziel_abtrieb", None)
        self.sweep_ziel_var.set("" if ziel is None else f"{ziel:g}")
        for schluessel, var in self.bauraum.items():
            var.set(f"{float(getattr(cfg, schluessel)):.0f}")
        self.bauraum_var.set(bool(cfg.bauraum_pruefen))
        self.ziel_var.set(cfg.zielgroesse)
        self.richtung_box.set(cfg.richtung)
        self.stillstand["generationen"].set(str(int(cfg.stillstand_generationen)))
        self.stillstand["schwelle"].set(f"{cfg.stillstand_schwelle * 100:.2f}")
        self.zielwert_var.set("" if cfg.zielwert is None else f"{cfg.zielwert:g}")
        self.bedingungen.delete("1.0", "end")
        self.bedingungen.insert("1.0", "\n".join(cfg.nebenbedingungen or []))

    def _on_start(self) -> None:
        from tkinter import messagebox
        if self.arbeiter is not None and self.arbeiter.is_alive():
            return
        if self.lauf is None:
            self._lauf_laden(still=True)
        if self.lauf is None:
            messagebox.showinfo("Kein Lauf da",
                                "Erst einen Lauf anlegen oder oeffnen.")
            return

        # Frisch von der Platte lesen. Der Arbeitsfaden hat den Zustand
        # vielleicht laengst weitergeschrieben, und die Kopie hier im
        # Fenster ist dann veraltet - ein abgeschlossener Lauf saehe noch
        # offen aus und wuerde ein zweites Mal losgeschickt.
        try:
            self.lauf.laden()
        except Exception as fehler:
            messagebox.showerror("Der Lauf liess sich nicht lesen", str(fehler))
            return
        if self.lauf.zustand.get("abgeschlossen"):
            self._melde("Dieser Lauf ist abgeschlossen: "
                        + str(self.lauf.zustand.get("abbruchgrund", "")))
            self._melde("Fuer eine neue Studie 'Neu anlegen'.")
            self._zeichnen()
            return

        einst = self._einstellungen()
        probleme = treiber.pruefe_einstellungen(einst)
        if probleme:
            for problem in probleme:
                self._melde(f"! {problem}")
            messagebox.showerror("Star-CCM+ ist noch nicht eingerichtet",
                                 "\n\n".join(probleme))
            return
        self.anhalten.clear()
        self.start_knopf.state(["disabled"])
        self.stopp_knopf.state(["!disabled"])
        self._melde(f"Los. CAD: {einst.cad}   Bewertung: {einst.bewertung}"
                    + ("" if einst.abgleich else "   Abgleich: aus"))

        # Der Arbeiter bekommt seine EIGENE Lauf-Instanz. Das Fenster liest
        # nur von der Platte - damit fasst kein Faden Daten des anderen an.
        arbeitslauf = schleife.Lauf(self.lauf.ordner, self.dna)
        arbeitslauf.laden()

        def arbeiten():
            try:
                treiber.fahre(arbeitslauf, einst,
                              melden=self._aus_faden,
                              abbrechen=self.anhalten.is_set)
            except Exception as fehler:          # niemals still verschwinden
                self._aus_faden(f"ABBRUCH: {type(fehler).__name__}: {fehler}")
            finally:
                self._aus_faden("__ENDE__")

        self.arbeiter = threading.Thread(target=arbeiten, daemon=True)
        self.arbeiter.start()

    def _on_stopp(self) -> None:
        self.anhalten.set()
        if self.bewertung_var.get() == treiber.BEWERTUNG_STARCCM:
            self._melde("Anhalten - Star-CCM+ wird beendet, der laufende "
                        "Kandidat beim Fortsetzen neu gerechnet.")
        else:
            self._melde("Anhalten - der laufende Kandidat wird noch fertig.")

    def _on_bericht(self) -> None:
        from tkinter import messagebox
        if self.lauf is None:
            messagebox.showinfo("Kein Lauf da", "Erst einen Lauf oeffnen.")
            return
        try:
            self.lauf.laden()
            dateien = self.lauf.abschlussbericht()
        except Exception as fehler:
            messagebox.showerror("Der Bericht liess sich nicht schreiben",
                                 str(fehler))
            return
        self._melde(f"Abschlussbericht geschrieben: {dateien[0].parent}")
        messagebox.showinfo(
            "Bericht geschrieben",
            f"{len(dateien)} Dateien und Ordner in:\n{dateien[0].parent}\n\n"
            "bericht.txt    was gelaufen ist, im Klartext\n"
            "verlauf.png    ob der Lauf konvergiert ist\n"
            "bestenliste.png  die besten Entwuerfe\n"
            "platz_1 ...    jeder fertig exportiert")

    # ==================================================================
    # Takt: Meldungen abholen, Bild nachfuehren
    # ==================================================================

    def _aus_faden(self, text: str) -> None:
        """Wird aus dem Arbeitsfaden gerufen - nur in die Schlange legen."""
        self.meldungen.put(text)

    def _melde(self, text: str) -> None:
        self.protokoll.configure(state="normal")
        self.protokoll.insert("end", text + "\n")
        self.protokoll.see("end")
        self.protokoll.configure(state="disabled")

    def _takt(self) -> None:
        if not self.root.winfo_exists():
            return
        neu = False
        while True:
            try:
                text = self.meldungen.get_nowait()
            except queue.Empty:
                break
            if text == "__ENDE__":
                self.start_knopf.state(["!disabled"])
                self.stopp_knopf.state(["disabled"])
                self._melde("Angehalten." if self.anhalten.is_set() else "Fertig.")
                neu = True
                continue
            self._melde(text)
            if text.startswith(("Generation", "Lauf abgeschlossen")):
                neu = True
        if neu:
            self._zeichnen()
        self._takt_id = self.root.after(TAKT_MS, self._takt)

    # ==================================================================
    # Anzeige
    # ==================================================================

    def _zustand(self) -> dict:
        """Den Stand von der Platte lesen - nie aus dem Arbeitsfaden."""
        if self.lauf is None:
            return {}
        datei = self.lauf.ordner / schleife.ZUSTANDSDATEI
        if not datei.exists():
            return {}
        try:
            return json.loads(datei.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # Genau in dem Moment gelesen, in dem der Lauf sie ersetzt.
            # Beim naechsten Takt steht sie wieder da.
            return {}

    def _zeichnen(self) -> None:
        zustand = self._zustand()
        self._verlauf_zeichnen(zustand)
        self._form_zeichnen(zustand)
        self._stand_schreiben(zustand)
        self.canvas.draw_idle()

    def _verlauf_zeichnen(self, zustand: dict) -> None:
        verlauf = zustand.get("verlauf") or []
        if not verlauf:
            for linie in (self.line_fuehrend, self.line_gen, self.line_mittel):
                linie.set_data([], [])
            self.ax_verlauf.set_title(
                "Noch keine Generation ausgewertet", loc="left",
                fontsize=10, color=self.f.leise)
            return

        gen = np.array([v["generation"] for v in verlauf], dtype=float)
        beste = np.array([v["bester"] for v in verlauf], dtype=float)
        mittel = np.array([v["mittel"] for v in verlauf], dtype=float)
        self.line_fuehrend.set_data(gen, np.maximum.accumulate(beste))
        self.line_gen.set_data(gen, beste)
        self.line_mittel.set_data(gen, mittel)
        self.ax_verlauf.relim()
        self.ax_verlauf.autoscale_view()

        cfg = zustand.get("konfiguration", {})
        self.ax_verlauf.set_ylabel(f"Guete ({cfg.get('zielgroesse', '?')})")
        self.ax_verlauf.set_title(
            f"{len(verlauf)} Generationen  ·  "
            f"{sum(int(v['bewertet']) for v in verlauf)} Bewertungen  ·  "
            f"{sum(int(v['gescheitert']) for v in verlauf)} Ausfaelle",
            loc="left", fontsize=10, color=self.f.schrift)

    def _form_zeichnen(self, zustand: dict) -> None:
        for linie in self.form_linien:
            linie.set_data([], [])
        bester = zustand.get("bester")
        if not bester or self.lauf is None:
            self.ax_form.set_title("Noch kein bewerteter Entwurf", loc="left",
                                   fontsize=10, color=self.f.leise)
            return
        try:
            erbgut = self.lauf._erbgut()
            elemente = erbgut.zu_elementen(np.array(bester["erbgut"], dtype=float))
            platziert = wing.assemble(self.dna, elemente,
                                      self.lauf.konfiguration.abtriebsrichtung,
                                      erbgut.main_index)
        except Exception:
            # Ein Entwurf, der sich nicht aufbauen laesst, ist kein Grund,
            # das ganze Fenster stehenzulassen.
            self.ax_form.set_title("Bester Entwurf liess sich nicht aufbauen",
                                   loc="left", fontsize=10, color=self.f.warnung)
            return

        punkte = []
        for linie, item in zip(self.form_linien, platziert):
            linie.set_data(item.contour[:, 0], item.contour[:, 1])
            punkte.append(item.contour)
        alle = np.vstack(punkte)
        rand = 0.08 * max(float(np.ptp(alle[:, 0])), 1.0)
        self.ax_form.set_xlim(alle[:, 0].min() - rand, alle[:, 0].max() + rand)
        self.ax_form.set_ylim(alle[:, 1].min() - rand, alle[:, 1].max() + rand)
        self.ax_form.set_title(
            f"Bester Entwurf  ·  Generation {bester['generation']}, "
            f"Kandidat {bester['nummer']}  ·  Guete {bester['guete']:.4f}",
            loc="left", fontsize=10, color=self.f.schrift)

    def _stand_schreiben(self, zustand: dict) -> None:
        if not zustand:
            self.stand.config(text="Kein Lauf geoeffnet.", fg=self.f.leise)
            return
        cfg = zustand.get("konfiguration", {})
        bevoelkerung = zustand.get("population") or []
        fertig = sum(1 for k in bevoelkerung if k["status"] == "fertig")
        hin = sum(1 for k in bevoelkerung if k["status"] == "gescheitert")
        offen = len(bevoelkerung) - fertig - hin

        zeilen = [
            f"Generation      {zustand.get('generation', 0):4d} von "
            f"{cfg.get('generationen', 0)}",
            f"bewertet        {fertig:4d}",
            f"gescheitert     {hin:4d}",
            f"offen           {offen:4d}",
        ]
        bester = zustand.get("bester")
        if bester:
            zeilen.append(f"Bester          {bester['guete']:8.4f}   "
                          f"(Gen {bester['generation']}, "
                          f"Kandidat {bester['nummer']})")
        farbe = self.f.schrift
        if zustand.get("abgeschlossen"):
            zeilen += ["", "Abgeschlossen:",
                       f"  {zustand.get('abbruchgrund', 'unbekannt')}"]
            farbe = self.f.gut
        self.stand.config(text="\n".join(zeilen), fg=farbe)

    def _takt_abbestellen(self) -> None:
        if self._takt_id is not None:
            try:
                self.root.after_cancel(self._takt_id)
            except Exception:
                pass
            self._takt_id = None

    def _beim_zerstoeren(self, ereignis) -> None:
        if ereignis.widget is self.root:
            self._takt_abbestellen()

    def schliessen(self) -> None:
        """Fenster zu - und den Lauf dabei ordentlich anhalten.

        Der Lauf selbst geht dabei nicht verloren: Sein Zustand steht in
        lauf.json, und derselbe Ordner laesst sich jederzeit wieder
        oeffnen und weiterfahren.
        """
        self.anhalten.set()
        self._takt_abbestellen()
        if self.arbeiter is not None and self.arbeiter.is_alive():
            # Kurz warten, damit der laufende Kandidat seine Dateien noch
            # zu Ende schreibt. Laenger nicht: Wer zumacht, will zumachen.
            self.arbeiter.join(timeout=3.0)
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def launch(model_path: str | Path, ordner: str | Path = "laeufe/studie",
           vorgabe: schleife.Laufkonfiguration | None = None,
           thema: str | None = None,
           star: starccm.StarEinstellungen | None = None) -> None:
    """Oeffnet das Studienfenster."""
    try:
        import tkinter  # noqa: F401
    except ImportError as exc:  # pragma: no cover
        raise SystemExit(
            "tkinter ist nicht verfuegbar. Unter Linux hilft:  "
            "sudo apt install python3-tk") from exc

    dna = ProfileDNA.load(model_path)
    StudienFenster(dna, ordner=ordner, vorgabe=vorgabe, thema=thema,
                   star=star).run()
