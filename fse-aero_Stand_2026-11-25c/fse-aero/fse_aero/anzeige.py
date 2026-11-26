"""
Die Farben der beiden Fenster - an einer Stelle, fuer beide gleich.

Warum ueberhaupt ein eigenes Modul
----------------------------------
Zwei Fenster mit jeweils eigenen Farbkonstanten driften auseinander. Beim
dritten Mal "nur schnell" eine Farbe ins Fenster schreiben, sieht die
Live-Ansicht anders aus als die Studie, und wer spaeter auf hell
zurueckstellen will, sucht die Werte an fuenf Stellen. Deshalb stehen sie
hier, einmal, und beide Fenster fragen danach.

Zwei Dinge sind dabei zu bedienen, und sie haben nichts miteinander zu tun:

    tkinter       die Bedienelemente rechts. Die klassischen Widgets
                  (Label, Frame, Entry) nehmen die Palette ueber
                  tk_setPalette an; die ttk-Widgets (Knopf, Regler,
                  Auswahlfeld) brauchen ein eigenes Thema.
    matplotlib    die Zeichenflaeche links. Dort zaehlen Hintergrund,
                  Achsen, Beschriftung und Gitter einzeln.

Zum Thema "clam"
----------------
ttk bringt je nach Betriebssystem ein eigenes Thema mit - unter Windows
"vista". Das zeichnet seine Knoepfe mit Bildern des Systems und laesst sich
nicht einfaerben: Man setzt die Farbe, und es passiert nichts. "clam" ist
auf allen Systemen dabei und zeichnet selbst, also gehorcht es auch. Es
sieht etwas schlichter aus als das Systemthema - dafuer sieht es auf
Marcos Rechner so aus wie auf dem des naechsten Jahrgangs.

Umstellen
---------
In config/default.yaml:

    ansicht:
      thema: dunkel        # oder hell
"""

from __future__ import annotations

from dataclasses import dataclass

STANDARD = "dunkel"

# Stilname der Regler - siehe anwenden().
REGLER = "FSE.Horizontal.TScale"


@dataclass(frozen=True)
class Palette:
    """Alle Farben eines Themas. Namen beschreiben die Rolle, nicht den Ton."""

    name: str

    # Flaechen und Schrift
    flaeche: str            # Hintergrund von Fenster und Zeichenflaeche
    feld: str               # Eingabefelder, Protokollfenster
    rand: str               # Linien zwischen Bereichen
    schrift: str            # normaler Text
    leise: str              # Nebensaechliches, Einheiten, Erklaerungen
    warnung: str            # Probleme
    gut: str                # alles in Ordnung
    auswahl: str            # Hintergrund markierter Eintraege

    # Geometrie
    kontur: str
    gewaehlt: str           # Kontur des gerade gewaehlten Elements
    woelbung: str
    sehne: str
    nase: str
    spalt: str
    stroemung: str

    # Diagramme der Studie
    bester: str
    mittel: str
    blass: str

    # Gitter im Diagramm
    gitter: str
    gitter_alpha: float


HELL = Palette(
    name="hell",
    flaeche="#fcfcfb", feld="#ffffff", rand="#d8e0de",
    schrift="#1f2328", leise="#6b7280", warnung="#b45309", gut="#15803d",
    auswahl="#d7e9e6",
    kontur="#0f766e", gewaehlt="#0b5f58", woelbung="#c2410c", sehne="#1d4ed8",
    nase="#7c3aed", spalt="#a16207", stroemung="#0f766e",
    bester="#1d4ed8", mittel="#c2410c", blass="#c7c9cc",
    gitter="#e3e3e0", gitter_alpha=0.25,
)

# Dunkel ist nicht "hell mit umgedrehten Werten": Auf dunklem Grund wirken
# gesaettigte Farben greller und dunkle Toene verschwinden. Die Linien sind
# deshalb heller und etwas blasser gewaehlt, das Gitter dezenter.
DUNKEL = Palette(
    name="dunkel",
    flaeche="#15191c", feld="#1f2529", rand="#2f383d",
    schrift="#e6ebe9", leise="#93a1a6", warnung="#fbbf24", gut="#4ade80",
    auswahl="#1b3a37",
    kontur="#2dd4bf", gewaehlt="#5eead4", woelbung="#fb923c", sehne="#60a5fa",
    nase="#c4a2f5", spalt="#fbbf24", stroemung="#2dd4bf",
    bester="#60a5fa", mittel="#fb923c", blass="#4b5560",
    gitter="#2b3338", gitter_alpha=0.6,
)

THEMEN = {"hell": HELL, "dunkel": DUNKEL}


def hole(name: str | None = None) -> Palette:
    """Die Palette zu einem Namen; bei Unsinn die Standardpalette."""
    return THEMEN.get(str(name or STANDARD).strip().lower(), THEMEN[STANDARD])


# ----------------------------------------------------------------------
# tkinter
# ----------------------------------------------------------------------


def anwenden(root, p: Palette) -> None:
    """Faerbt ein Fenster samt aller Bedienelemente ein.

    Muss aufgerufen werden, BEVOR die Widgets angelegt werden: Die klassischen
    tk-Widgets lesen die Palette beim Erzeugen, nicht laufend.
    """
    from tkinter import ttk

    # Die klassischen Widgets auf einen Schlag. Das erspart es, an jedes
    # einzelne Label ein bg= zu schreiben - und vor allem, eines zu vergessen.
    root.tk_setPalette(
        background=p.flaeche, foreground=p.schrift,
        activeBackground=p.auswahl, activeForeground=p.schrift,
        selectBackground=p.auswahl, selectForeground=p.schrift,
        highlightBackground=p.flaeche, highlightColor=p.rand,
        insertBackground=p.schrift)

    stil = ttk.Style(root)
    stil.theme_use("clam")

    stil.configure(".", background=p.flaeche, foreground=p.schrift,
                   fieldbackground=p.feld, bordercolor=p.rand,
                   darkcolor=p.flaeche, lightcolor=p.flaeche,
                   troughcolor=p.feld, arrowcolor=p.schrift,
                   focuscolor=p.kontur, insertcolor=p.schrift)
    stil.configure("TLabel", background=p.flaeche, foreground=p.schrift)
    stil.configure("TFrame", background=p.flaeche)
    stil.configure("TSeparator", background=p.rand)

    stil.configure("TButton", background=p.feld, foreground=p.schrift,
                   bordercolor=p.rand, relief="flat", padding=4)
    stil.map("TButton",
             background=[("active", p.auswahl), ("disabled", p.flaeche)],
             foreground=[("disabled", p.leise)])

    for art in ("TEntry", "TCombobox", "TSpinbox"):
        stil.configure(art, fieldbackground=p.feld, foreground=p.schrift,
                       background=p.feld, bordercolor=p.rand,
                       arrowcolor=p.schrift, insertcolor=p.schrift)
        stil.map(art,
                 fieldbackground=[("readonly", p.feld), ("disabled", p.flaeche)],
                 foreground=[("disabled", p.leise)])
    # Die aufgeklappte Liste eines Auswahlfelds ist KEIN ttk-Widget, sondern
    # eine gewoehnliche tk-Liste. Sie hoert nur auf diese Option.
    root.option_add("*TCombobox*Listbox.background", p.feld)
    root.option_add("*TCombobox*Listbox.foreground", p.schrift)
    root.option_add("*TCombobox*Listbox.selectBackground", p.auswahl)
    root.option_add("*TCombobox*Listbox.selectForeground", p.schrift)

    for art in ("TCheckbutton", "TRadiobutton"):
        stil.configure(art, background=p.flaeche, foreground=p.schrift,
                       indicatorcolor=p.feld)
        stil.map(art,
                 background=[("active", p.flaeche)],
                 indicatorcolor=[("selected", p.kontur)],
                 foreground=[("disabled", p.leise)])

    # Beim Regler ist "background" der Schieber selbst, nicht der
    # Hintergrund - ohne eigene Farbe verschwindet er in der Rille.
    # Der Regler bekommt einen eigenen Stilnamen. Auf die Klassennamen
    # "TScale" und "Horizontal.TScale" hoert die Rille unter dem Schieber
    # nicht - sie bleibt hell, obwohl die Farbe gesetzt ist. Auf einen
    # selbst benannten Stil hoert sie. Das ist eine Eigenheit von ttk und
    # kein Fehler hier: Deshalb steht der Name als Konstante da und wird in
    # beiden Fenstern benutzt, statt ihn jedes Mal neu zu erraten.
    stil.configure(REGLER, background=p.kontur, troughcolor=p.feld,
                   bordercolor=p.rand, lightcolor=p.kontur, darkcolor=p.kontur)
    stil.map(REGLER, background=[("active", p.gewaehlt)])
    stil.configure("Vertical.TScrollbar", background=p.feld,
                   troughcolor=p.flaeche, bordercolor=p.rand,
                   arrowcolor=p.schrift)
    stil.map("Vertical.TScrollbar", background=[("active", p.auswahl)])


# ----------------------------------------------------------------------
# matplotlib
# ----------------------------------------------------------------------


def achse_einfaerben(achse, p: Palette) -> None:
    """Hintergrund, Rahmen, Beschriftung und Gitter einer Achse."""
    achse.set_facecolor(p.flaeche)
    achse.grid(alpha=p.gitter_alpha, color=p.gitter)
    achse.tick_params(colors=p.leise)
    achse.xaxis.label.set_color(p.schrift)
    achse.yaxis.label.set_color(p.schrift)
    for seite, sichtbar in (("top", False), ("right", False),
                            ("bottom", True), ("left", True)):
        achse.spines[seite].set_visible(sichtbar)
        if sichtbar:
            achse.spines[seite].set_color(p.rand)
