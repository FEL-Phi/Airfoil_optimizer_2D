"""
Wandwerte eines Kandidaten auswerten (Makro V24, Wunsch Marco 20.11.2026).

Das Makro legt je Winkel eine Tabelle wand_AOA_k.csv ab (bei nur einem
Winkel wand.csv): je Flaechenelement des Randes Airfoil die Lage, Wall y+,
die Wandschubspannung (x, y) und Cp. Hier wird daraus:

  * wo das hoechste y+ liegt - an welchem Element, Saug- oder Druckseite,
    bei welchem x/c - und wie viel der Oberflaeche ueber y+ 1 bzw. 5 liegt
    (eine einzelne Ecke ist harmlos, eine ganze Saugseite nicht);
  * wo die Stroemung abloest: Auf der Saugseite zeigt die Schubspannung
    normalerweise von der Nase zur Hinterkante. Zeigt sie dagegen, liegt dort
    Rueckstroemung - reicht die bis zur Hinterkante, ist das die Abloesung
    ("ab x/c 0,62").

Die Elemente werden aus der Punktwolke selbst getrennt (Punkte, die naeher
als ein paar Millimeter beieinander liegen, gehoeren zum selben Element;
der kleinste Spalt ist 3 mm) und von vorn nach hinten nummeriert.
Abtriebsfluegel: Saugseite = unter der Sehne.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

YPLUS_GRENZE = 1.0          # bis hier liegt die erste Zelle in der zaehen Unterschicht
YPLUS_PUFFER = 5.0          # ab hier der "Uebergangsbereich" (5 bis 30)
NASE_XC = 0.05              # um die Nase herum ist die Richtung der Schubspannung kein Massstab
BIN_XC = 0.02               # Abschnitte entlang der Sehne fuer die Abloesung


@dataclass
class Element:
    nummer: int                       # 1 = vorderstes
    name: str
    punkte: int
    sehne_mm: float
    yplus_max: float
    yplus_max_xc: float
    yplus_max_seite: str              # "Saugseite" / "Druckseite"
    anteil_yplus_ueber_1: float
    rueckstroemung_saugseite: float   # Anteil der Saugseite (ohne Nase) mit Rueckstroemung
    abloesung_ab_xc: float | None     # None = liegt bis zur Hinterkante an
    # fuer Bilder: je Punkt
    xc: np.ndarray = field(repr=False, default=None)
    saug: np.ndarray = field(repr=False, default=None)
    tau_sehne: np.ndarray = field(repr=False, default=None)
    yplus: np.ndarray = field(repr=False, default=None)
    cp: np.ndarray = field(repr=False, default=None)


@dataclass
class Wand:
    datei: Path
    x_mm: np.ndarray = field(repr=False)
    y_mm: np.ndarray = field(repr=False)
    yplus: np.ndarray = field(repr=False)
    elemente: list[Element]
    gruppe: np.ndarray = field(repr=False)      # Elementnummer je Punkt (1 ...)
    yplus_max: float
    yplus_max_ort_mm: tuple[float, float]
    yplus_max_element: int
    anteil_yplus_ueber_1: float
    anteil_yplus_ueber_5: float

    def zusammenfassung(self) -> str:
        """Ein Satz fuer Menschen."""
        e = self.elemente[self.yplus_max_element - 1]
        t = (f"y+ max {self.yplus_max:.1f} am {e.name} ({e.yplus_max_seite}, x/c {e.yplus_max_xc:.2f}); "
             f"y+ > 1 an {100 * self.anteil_yplus_ueber_1:.1f} % der Oberfläche")
        abl = [f"{x.name} ab x/c {x.abloesung_ab_xc:.2f}" for x in self.elemente
               if x.abloesung_ab_xc is not None]
        t += " · Ablösung: " + (", ".join(abl) if abl else "keine bis zur Hinterkante")
        return t.replace(".", ",")

    def werte(self, praefix: str = "wand_") -> dict:
        """Kennwerte zum Ablegen (key = value)."""
        w = {f"{praefix}yplus_max": self.yplus_max,
             f"{praefix}yplus_max_element": self.yplus_max_element,
             f"{praefix}yplus_max_x_mm": self.yplus_max_ort_mm[0],
             f"{praefix}yplus_max_y_mm": self.yplus_max_ort_mm[1],
             f"{praefix}anteil_yplus_ueber_1": self.anteil_yplus_ueber_1,
             f"{praefix}anteil_yplus_ueber_5": self.anteil_yplus_ueber_5}
        for e in self.elemente:
            p = f"{praefix}element_{e.nummer}_"
            w[p + "yplus_max"] = e.yplus_max
            w[p + "rueckstroemung_saugseite"] = e.rueckstroemung_saugseite
            w[p + "abloesung_ab_xc"] = e.abloesung_ab_xc if e.abloesung_ab_xc is not None else 1.0
        return w


# ----------------------------------------------------------------------
# Lesen
# ----------------------------------------------------------------------

def _spalte(kopf: list[str], *muster: str) -> int | None:
    for i, k in enumerate(kopf):
        n = re.sub(r"\s+", "", k.lower())
        if all(m in n for m in muster):
            return i
    return None


def _faktor_mm(name: str) -> float:
    n = name.lower()
    if "(mm)" in n:
        return 1.0
    if "(cm)" in n:
        return 10.0
    return 1000.0                      # Star exportiert in m


def lesen(datei: Path) -> dict[str, np.ndarray]:
    """Spalten der Tabelle: x_mm, y_mm, yplus, tau_x, tau_y, cp (cp kann fehlen).
    Die Spaltennamen sucht es tolerant (Star schreibt je nach Version
    'Centroid[0] (m)' oder 'X (m)', 'Wall Y+' oder 'WallYplus' ...)."""
    with open(datei, encoding="utf-8-sig", newline="") as f:
        zeilen = list(csv.reader(f))
    if len(zeilen) < 2:
        raise ValueError(f"{Path(datei).name}: keine Werte")
    kopf = zeilen[0]
    ix = _spalte(kopf, "centroid", "[0]")
    iy = _spalte(kopf, "centroid", "[1]")
    if ix is None:
        ix = next((i for i, k in enumerate(kopf) if re.match(r"^\s*x\s*\(", k.lower())), None)
        iy = next((i for i, k in enumerate(kopf) if re.match(r"^\s*y\s*\(", k.lower())), None)
    iyp = _spalte(kopf, "yplus")
    if iyp is None:
        iyp = _spalte(kopf, "y+")
    itx = _spalte(kopf, "shear", "[0]")
    if itx is None:
        itx = _spalte(kopf, "shear", "[i]")
    ity = _spalte(kopf, "shear", "[1]")
    if ity is None:
        ity = _spalte(kopf, "shear", "[j]")
    icp = _spalte(kopf, "pressurecoefficient")
    fehlt = [n for n, i in (("x", ix), ("y", iy), ("y+", iyp), ("Schubspannung x", itx),
                            ("Schubspannung y", ity)) if i is None]
    if fehlt:
        raise ValueError(f"{Path(datei).name}: Spalten fehlen ({', '.join(fehlt)}) - Kopf: {kopf}")
    werte = []
    for z in zeilen[1:]:
        try:
            werte.append([float(z[i]) for i in (ix, iy, iyp, itx, ity)]
                         + [float(z[icp]) if icp is not None else np.nan])
        except (ValueError, IndexError):
            continue
    a = np.array(werte, dtype=float)
    if len(a) == 0:
        raise ValueError(f"{Path(datei).name}: keine lesbaren Zeilen")
    return {"x_mm": a[:, 0] * _faktor_mm(kopf[ix]), "y_mm": a[:, 1] * _faktor_mm(kopf[iy]),
            "yplus": a[:, 2], "tau_x": a[:, 3], "tau_y": a[:, 4], "cp": a[:, 5]}


# ----------------------------------------------------------------------
# Auswerten
# ----------------------------------------------------------------------

def _gruppen(x: np.ndarray, y: np.ndarray, abstand_mm: float) -> np.ndarray:
    """Zusammenhaengende Punktgruppen (je Element eine), 1 = vorderste.

    Verbunden wird jeder Punkt mit seinen zwei naechsten Nachbarn (auf einer
    geschlossenen Kontur sind das die Nachbarn entlang der Kontur - egal wie
    grob die Wand vernetzt ist) und mit allen Punkten naeher als abstand_mm.
    Kleine Splittergruppen (unter 3 % der Punkte, z. B. ein fein vernetzter
    Hinterkantenstumpf) kommen zur naechsten grossen Gruppe."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    pkt = np.column_stack([x, y])
    n = len(pkt)
    baum = cKDTree(pkt)
    zeilen, spalten = [], []
    if n > 2:
        _d, nb = baum.query(pkt, k=3)
        for j in (1, 2):
            zeilen.append(np.arange(n))
            spalten.append(nb[:, j])
    paare = baum.query_pairs(abstand_mm, output_type="ndarray")
    if len(paare):
        zeilen.append(paare[:, 0])
        spalten.append(paare[:, 1])
    if zeilen:
        z, sp = np.concatenate(zeilen), np.concatenate(spalten)
        m = coo_matrix((np.ones(len(z)), (z, sp)), shape=(n, n))
    else:
        m = coo_matrix((n, n))
    _anz, marke = connected_components(m, directed=False)
    groesse = np.bincount(marke)
    gross = [g for g in range(len(groesse)) if groesse[g] >= max(3, 0.03 * n)]
    if gross and len(gross) < len(groesse):
        im_gross = np.isin(marke, gross)
        baum_gross = cKDTree(pkt[im_gross])
        ziel = marke[im_gross]
        for g in range(len(groesse)):
            if g not in gross:
                klein = marke == g
                _d, i = baum_gross.query(pkt[klein])
                marke[klein] = ziel[i]
    # nach vorderstem Punkt sortieren
    reihe = sorted(set(marke.tolist()), key=lambda g: x[marke == g].min())
    neu = np.zeros(n, dtype=int)
    for i, g in enumerate(reihe, start=1):
        neu[marke == g] = i
    return neu


def _sehne(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(Nase, Hinterkante): die beiden Punkte mit dem groessten Abstand;
    die Hinterkante ist der weiter hinten liegende."""
    pkt = np.column_stack([x, y])
    if len(pkt) > 600:                 # fuer die Suche reicht jede n-te Stelle
        pkt_s = pkt[:: max(1, len(pkt) // 600)]
    else:
        pkt_s = pkt
    d = ((pkt_s[:, None, :] - pkt_s[None, :, :]) ** 2).sum(-1)
    i, j = np.unravel_index(np.argmax(d), d.shape)
    a, b = pkt_s[i], pkt_s[j]
    return (a, b) if a[0] <= b[0] else (b, a)


def _anteil_sehne(xc: np.ndarray, rueck: np.ndarray) -> float:
    """Anteil der Sehne (ohne Nase) mit Rueckstroemung - nach Laenge, nicht nach
    Punktzahl (an Nase und Hinterkante liegen die Zellen dichter)."""
    kanten = np.arange(NASE_XC, 1.0 + BIN_XC, BIN_XC)
    belegt, zurueck = 0, 0.0
    for a, b in zip(kanten[:-1], kanten[1:]):
        im = (xc >= a) & (xc < b)
        if im.any():
            belegt += 1
            zurueck += float(rueck[im].mean())
    return zurueck / belegt if belegt else 0.0


def _abloesung(xc: np.ndarray, rueck: np.ndarray) -> float | None:
    """Beginn der Rueckstroemung, die bis zur Hinterkante reicht (x/c), sonst None."""
    kanten = np.arange(NASE_XC, 1.0 + BIN_XC, BIN_XC)
    zurueck = []
    for a, b in zip(kanten[:-1], kanten[1:]):
        im = (xc >= a) & (xc < b)
        zurueck.append(bool(im.any() and rueck[im].mean() > 0.5) if im.any() else None)
    # leere Abschnitte erben den Nachbarn
    for i in range(len(zurueck)):
        if zurueck[i] is None:
            zurueck[i] = zurueck[i - 1] if i > 0 and zurueck[i - 1] is not None else False
    if not zurueck or not zurueck[-1]:
        return None
    i = len(zurueck) - 1
    while i > 0 and zurueck[i - 1]:
        i -= 1
    return float(kanten[i])


def auswerten(datei: Path, namen: list[str] | None = None, abtrieb: bool = True,
              abstand_mm: float = 2.5) -> Wand:
    """Eine Wandtabelle auswerten (siehe Modulbeschreibung)."""
    d = lesen(Path(datei))
    x, y, yp = d["x_mm"], d["y_mm"], d["yplus"]
    gruppe = _gruppen(x, y, abstand_mm)
    elemente = []
    for g in range(1, gruppe.max() + 1):
        im = gruppe == g
        nase, kante = _sehne(x[im], y[im])
        richtung = kante - nase
        sehne = float(np.hypot(*richtung))
        e_r = richtung / max(sehne, 1e-9)
        rel = np.column_stack([x[im], y[im]]) - nase
        xc = (rel @ e_r) / max(sehne, 1e-9)
        quer = e_r[0] * rel[:, 1] - e_r[1] * rel[:, 0]     # > 0 = ueber der Sehne
        saug = quer < 0 if abtrieb else quer > 0
        tau = d["tau_x"][im] * e_r[0] + d["tau_y"][im] * e_r[1]
        yp_e = yp[im]
        k = int(np.nanargmax(yp_e))
        auswahl = saug & (xc > NASE_XC)
        rueck = tau < 0
        name = namen[g - 1] if namen and len(namen) >= g else f"Element {g}"
        elemente.append(Element(
            nummer=g, name=name, punkte=int(im.sum()), sehne_mm=sehne,
            yplus_max=float(yp_e[k]), yplus_max_xc=float(xc[k]),
            yplus_max_seite="Saugseite" if saug[k] else "Druckseite",
            anteil_yplus_ueber_1=float((yp_e > YPLUS_GRENZE).mean()),
            rueckstroemung_saugseite=_anteil_sehne(xc[auswahl], rueck[auswahl]) if auswahl.any() else 0.0,
            abloesung_ab_xc=_abloesung(xc[auswahl], rueck[auswahl]) if auswahl.any() else None,
            xc=xc, saug=saug, tau_sehne=tau, yplus=yp_e, cp=d["cp"][im]))
    k = int(np.nanargmax(yp))
    return Wand(datei=Path(datei), x_mm=x, y_mm=y, yplus=yp, elemente=elemente, gruppe=gruppe,
                yplus_max=float(yp[k]), yplus_max_ort_mm=(float(x[k]), float(y[k])),
                yplus_max_element=int(gruppe[k]),
                anteil_yplus_ueber_1=float((yp > YPLUS_GRENZE).mean()),
                anteil_yplus_ueber_5=float((yp > YPLUS_PUFFER).mean()))


def dateien(ordner: Path) -> dict[str, Path]:
    """Wandtabellen eines Kandidaten: {'AOA_01': ..., 'master': ...} (auch in Daten/)."""
    gefunden = {}
    for o in (Path(ordner), Path(ordner) / "Daten"):
        try:
            for d in sorted(o.glob("wand*.csv")):
                m = re.match(r"^wand(?:_(AOA_\d+))?\.csv$", d.name, re.IGNORECASE)
                if m:
                    gefunden.setdefault(m.group(1) or "master", d)
        except OSError:
            continue
    return gefunden


# ----------------------------------------------------------------------
# Druckverlauf (Cp-Plot) je Element - Wunsch Phi/Marco 20./21.11.2026
# ----------------------------------------------------------------------

CP_ORDNER = "Cp-Verlauf"             # Bilder/Cp-Verlauf/AoA_<Winkel>/nah.png
CP_DPI = 300                         # 10 x 6,25 Zoll -> 3000 x 1875 px (bis 25.11.2026: 160)

LESEHILFE = ("So liest man das: Cp = 1 ist der Staupunkt an der Nase. Je negativer Cp, desto schneller "
             "die Strömung (Saugseite, beim Abtriebsflügel unten). Die Fläche zwischen Druck- und "
             "Saugseite eines Elements ist sein Abtrieb. Steile Abschnitte = starker Druckanstieg; "
             "ein flacher, unruhiger Verlauf zur Hinterkante hin deutet auf Ablösung "
             "(rote Kreuze = Rückströmung laut Wandschubspannung). Im Gap sinkt Cp auf der "
             "Druckseite des vorderen Elements, weil die Luft dort beschleunigt.")

_FARBEN_HELL = {"grund": "#ffffff", "text": "#1f2328", "text_3": "#6e7781", "linie": "#d0d7de",
                "elemente": ["#3b6fb6", "#c0504d", "#2e8b57", "#8064a2", "#d08a1d"],
                "rueck": "#d62728"}


def winkel_schluessel(winkel) -> str:
    """Wie aeroview.daten.winkel_schluessel: -1 -> '-1.0', 0 -> '+0.0'."""
    w = float(winkel)
    if abs(w) < 0.05:
        w = 0.0
    return f"{w:+.1f}"


def cp_figur(w: Wand, fig, farben: dict | None = None, titel: str = "",
             lesehilfe: bool = True) -> None:
    """Cp ueber x (Stroemungsrichtung) fuer alle Elemente in eine matplotlib-Figure
    zeichnen - wie Phis "CpS_Distribution" aus Star-CCM+."""
    f = dict(_FARBEN_HELL, **(farben or {}))
    fig.patch.set_facecolor(f["grund"])
    unten = 0.20 if lesehilfe else 0.10
    a = fig.add_axes([0.08, unten, 0.89, 0.86 - unten])
    a.set_facecolor(f["grund"])
    a.tick_params(colors=f["text_3"], labelsize=7)
    for sp in a.spines.values():
        sp.set_color(f["linie"])
    a.grid(True, color=f["linie"], linewidth=0.4)
    rueck_gezeigt = False
    for e in w.elemente:
        im = w.gruppe == e.nummer
        farbe = f["elemente"][(e.nummer - 1) % len(f["elemente"])]
        xs = w.x_mm[im]
        a.scatter(xs[e.saug], e.cp[e.saug], s=7, facecolors="none", edgecolors=farbe,
                  linewidths=0.6, label=f"{e.name} – Saugseite")
        a.scatter(xs[~e.saug], e.cp[~e.saug], s=7, marker="s", facecolors="none", edgecolors=farbe,
                  linewidths=0.4, alpha=0.6, label=f"{e.name} – Druckseite")
        zu = e.saug & (e.tau_sehne < 0) & (e.xc > NASE_XC)
        if zu.any():
            a.scatter(xs[zu], e.cp[zu], s=10, marker="x", color=f["rueck"], linewidths=0.7,
                      label="Rückströmung" if not rueck_gezeigt else None)
            rueck_gezeigt = True
    a.axhline(1.0, color=f["text_3"], linewidth=0.6, linestyle=":")
    a.axhline(0.0, color=f["text_3"], linewidth=0.5)
    a.set_xlabel("x in mm (Strömungsrichtung)", color=f["text_3"], fontsize=7)
    a.set_ylabel("Druckbeiwert Cp", color=f["text_3"], fontsize=7)
    leg = a.legend(fontsize=6, frameon=False, loc="lower right", ncol=2)
    for t in leg.get_texts():
        t.set_color(f["text"])
    abl = [f"{x.name} ab x/c {x.abloesung_ab_xc:.2f}" for x in w.elemente if x.abloesung_ab_xc is not None]
    zeile2 = "Ablösung: " + (", ".join(abl) if abl else "keine bis zur Hinterkante")
    fig.text(0.08, 0.975, titel or "Druckverlauf je Element", color=f["text"], fontsize=9,
             ha="left", va="top", weight="bold")
    fig.text(0.08, 0.935, zeile2.replace(".", ","), color=f["text"], fontsize=7, ha="left", va="top")
    if lesehilfe:
        import textwrap
        fig.text(0.08, 0.075, "\n".join(textwrap.wrap(LESEHILFE, 190)), color=f["text_3"],
                 fontsize=5.8, ha="left", va="center")


def cp_bilder(ordner: Path, namen: list[str] | None = None, abtrieb: bool = True) -> list[Path]:
    """Je Wandtabelle eines Kandidaten ein Cp-Bild schreiben:
    Bilder/Cp-Verlauf/AoA_<Winkel>/nah.png (gleiche Struktur wie die Bilder des
    Makros, das AeroTool zeigt sie als Bildart "Cp-Verlauf"). Die Winkel stehen
    in sweep.csv (Zeile k = wand_AOA_k). Rueckgabe: geschriebene Dateien."""
    import matplotlib
    matplotlib.use("Agg", force=False)
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    ordner = Path(ordner)
    winkel = []
    for s in (ordner / "sweep.csv", ordner / "Daten" / "sweep.csv"):
        if s.exists():
            with open(s, encoding="utf-8-sig", newline="") as fh:
                for z in csv.DictReader(fh, delimiter=";"):
                    try:
                        winkel.append(float(z.get("winkel_grad", "")))
                    except (TypeError, ValueError):
                        winkel.append(None)
            break
    geschrieben = []
    gefunden = dateien(ordner)
    for kette, datei in gefunden.items():
        if kette == "master":
            if len(gefunden) > 1:
                continue
            w_grad = winkel[0] if len(winkel) == 1 and winkel[0] is not None else 0.0
        else:
            k = int(kette.split("_")[1])
            w_grad = winkel[k - 1] if 0 < k <= len(winkel) else None
            if w_grad is None:
                continue
        try:
            w = auswerten(datei, namen=namen, abtrieb=abtrieb)
        except Exception:                  # noqa: BLE001 - ein Bild darf nie den Lauf stoppen
            continue
        ziel = ordner / "Bilder" / CP_ORDNER / f"AoA_{winkel_schluessel(w_grad)}" / "nah.png"
        ziel.parent.mkdir(parents=True, exist_ok=True)
        # 25.11.2026 (Marco: beim Hineinzoomen unscharf): 3000 x 1875 statt 1600 x 1000 px.
        # Im AeroTool wird der Cp-Verlauf ohnehin aus der Wandtabelle als Vektorgrafik
        # gezeichnet (scharf in jeder Zoomstufe); das PNG ist fuer ausserhalb.
        fig = Figure(figsize=(10, 6.25), dpi=CP_DPI)
        FigureCanvasAgg(fig)
        cp_figur(w, fig, titel=f"{ordner.name} · Druckverlauf bei {w_grad:+g}°".replace("+0°", "0°"))
        fig.savefig(ziel, facecolor=fig.get_facecolor())
        geschrieben.append(ziel)
    return geschrieben
