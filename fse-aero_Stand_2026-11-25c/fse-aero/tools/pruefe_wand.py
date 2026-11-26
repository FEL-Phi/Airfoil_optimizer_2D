"""Pruefung: Wandwerte (Makro V24) - y+-Ort und Abloesung aus wand_AOA_k.csv."""
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import wand  # noqa: E402
from fse_aero.werkstatt import _DATEN_MUSTER  # noqa: E402

ergebnisse = []


def pruefe(text, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"  [{'ok' if ok else '!!'}] {text}" + (f"  ({info})" if info else ""))


def element(x0, y0, sehne, dicke, winkel_grad, n=400):
    """Ellipse als Profil, Nase vorn (kleines x), um die Nase gedreht."""
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    xl = sehne / 2 * (1 - np.cos(t))            # 0..sehne
    yl = dicke / 2 * np.sin(t)
    w = math.radians(winkel_grad)               # positiv = Hinterkante nach oben
    x = x0 + xl * math.cos(w) - yl * math.sin(w)
    y = y0 + xl * math.sin(w) + yl * math.cos(w)
    return x, y, xl / sehne, yl < 0


def schreiben(datei, kopf, teile):
    zeilen = [",".join(kopf)]
    for x, y, yp, tx, ty, cp in zip(*teile):
        zeilen.append(f"{x/1000:.7g},{y/1000:.7g},{yp:.5g},{tx:.5g},{ty:.5g},{cp:.4g}")
    datei.write_text("\n".join(zeilen) + "\n", encoding="utf-8")


def fall(ordner, name, kopf, abloesung_flap=0.6, spitze=12.0):
    """Hauptelement + Flap. Saugseite (unten) des Flaps ab x/c 0,6 mit Rueckstroemung,
    y+-Spitze auf der Flap-Saugseite bei x/c 0,1."""
    teile = [[] for _ in range(6)]
    for nr, (x0, y0, c, d, a) in enumerate(((0, 50, 220, 25, 3), (225, 60, 150, 16, 20))):
        x, y, xc, saug = element(x0, y0, c, d, a)
        yp = np.full_like(x, 0.4)
        richtung = np.array([math.cos(math.radians(a)), math.sin(math.radians(a))])
        tau = np.full_like(x, 2.0)
        if nr == 1:
            yp[saug & (np.abs(xc - 0.1) < 0.02)] = spitze
            if abloesung_flap is not None:
                tau[saug & (xc > abloesung_flap)] = -0.5
        for i, v in enumerate((x, y, yp, tau * richtung[0], tau * richtung[1], np.full_like(x, -1.0))):
            teile[i].extend(v)
    schreiben(ordner / name, kopf, teile)
    return ordner / name


arbeit = Path(tempfile.mkdtemp(prefix="fse_wand_"))
STAR = ["Centroid[0] (m)", "Centroid[1] (m)", "WallYplus", "WallShearStress[0] (Pa)",
        "WallShearStress[1] (Pa)", "Pressure Coefficient"]
ANDERS = ["X (m)", "Y (m)", "Wall Y+", "Wall Shear Stress[i] (Pa)", "Wall Shear Stress[j] (Pa)",
          "PressureCoefficient"]

print("-- Wandtabelle lesen und Elemente trennen")
d1 = fall(arbeit, "wand_AOA_01.csv", STAR)
w = wand.auswerten(d1, namen=["Hauptelement", "Flap 1"])
pruefe("Zwei Elemente erkannt, von vorn nach hinten", len(w.elemente) == 2
       and [e.name for e in w.elemente] == ["Hauptelement", "Flap 1"], [e.name for e in w.elemente])
pruefe("Sehnen ungefaehr 220 und 150 mm",
       abs(w.elemente[0].sehne_mm - 220) < 3 and abs(w.elemente[1].sehne_mm - 150) < 3,
       [round(e.sehne_mm, 1) for e in w.elemente])

print("\n-- y+")
f = w.elemente[1]
pruefe("Hoechstes y+ = 12 am Flap 1", abs(w.yplus_max - 12) < 1e-6 and w.yplus_max_element == 2,
       f"{w.yplus_max} {w.yplus_max_element}")
pruefe("... auf der Saugseite bei x/c um 0,1",
       f.yplus_max_seite == "Saugseite" and abs(f.yplus_max_xc - 0.1) < 0.03,
       f"{f.yplus_max_seite} {f.yplus_max_xc:.3f}")
pruefe("Nur ein kleiner Teil der Oberflaeche ueber y+ 1", 0 < w.anteil_yplus_ueber_1 < 0.02,
       f"{w.anteil_yplus_ueber_1:.4f}")

print("\n-- Abloesung")
pruefe("Hauptelement liegt an", w.elemente[0].abloesung_ab_xc is None
       and w.elemente[0].rueckstroemung_saugseite < 0.01)
pruefe("Flap 1 loest ab x/c ~0,6 ab", f.abloesung_ab_xc is not None
       and abs(f.abloesung_ab_xc - 0.6) <= 0.04, f.abloesung_ab_xc)
pruefe("Rueckstroemung Saugseite Flap ~42 % der Sehne (nach Laenge, nicht Punktzahl)",
       0.38 < f.rueckstroemung_saugseite < 0.46,
       f"{f.rueckstroemung_saugseite:.2f}")
zs = w.zusammenfassung()
pruefe("Zusammenfassung nennt y+-Ort und Abloesung (deutsches Komma)",
       "Flap 1" in zs and "Ablösung: Flap 1 ab x/c 0," in zs, zs)
werte = w.werte()
pruefe("Kennwerte fuer ERGEBNIS: wand_yplus_max usw.",
       abs(werte["wand_yplus_max"] - 12) < 1e-6
       and abs(werte["wand_element_2_abloesung_ab_xc"] - 0.6) <= 0.04
       and werte["wand_element_1_abloesung_ab_xc"] == 1.0, len(werte))

print("\n-- Ohne Abloesung, andere Spaltennamen")
d2 = fall(arbeit, "wand_AOA_02.csv", ANDERS, abloesung_flap=None, spitze=0.4)
w2 = wand.auswerten(d2)
pruefe("Andere Kopfzeile wird gelesen, 2 Elemente", len(w2.elemente) == 2)
pruefe("Keine Abloesung, y+ max 0,4", all(e.abloesung_ab_xc is None for e in w2.elemente)
       and abs(w2.yplus_max - 0.4) < 1e-6)
pruefe("Ohne Namen: Element 1/2 heissen trotzdem sinnvoll",
       all(e.name for e in w2.elemente), [e.name for e in w2.elemente])

print("\n-- Dateien finden, Werkstatt")
(arbeit / "Daten").mkdir()
(arbeit / "wand.csv").write_text((arbeit / "wand_AOA_01.csv").read_text(), encoding="utf-8")
gef = wand.dateien(arbeit)
pruefe("dateien(): AOA_01, AOA_02 und master", set(gef) >= {"AOA_01", "AOA_02", "master"}, sorted(gef))
pruefe("Werkstatt raeumt wand*.csv mit in Daten", "wand*.csv" in _DATEN_MUSTER)
kaputt = arbeit / "kaputt.csv"
kaputt.write_text("a,b\n1,2\n", encoding="utf-8")
try:
    wand.auswerten(kaputt)
    _ok = False
except Exception as fehler:   # noqa: BLE001
    _ok = "Spalte" in str(fehler) or "spalte" in str(fehler) or isinstance(fehler, (ValueError, KeyError))
pruefe("Tabelle ohne passende Spalten: klare Fehlermeldung statt Unsinn", _ok)

print("\n-- Druckverlauf (Cp-Bild) je Winkel, Wunsch Phi 20.11.2026")
kand = arbeit / "G001_K01"
(kand / "Daten").mkdir(parents=True)
import shutil as _sh
_sh.copy(arbeit / "wand_AOA_01.csv", kand / "Daten" / "wand_AOA_01.csv")
_sh.copy(arbeit / "wand_AOA_02.csv", kand / "Daten" / "wand_AOA_02.csv")
(kand / "Daten" / "sweep.csv").write_text("kette;winkel_grad;abtrieb\nAOA_01;-2;2.9\nAOA_02;0;3.0\n",
                                          encoding="utf-8")
bilder = wand.cp_bilder(kand, namen=["Hauptelement", "Flap 1"])
namen = sorted(str(b.relative_to(kand)).replace("\\", "/") for b in bilder)
pruefe("je Winkel ein Bild in Bilder/Cp-Verlauf/AoA_<Winkel>/nah.png",
       namen == ["Bilder/Cp-Verlauf/AoA_+0.0/nah.png", "Bilder/Cp-Verlauf/AoA_-2.0/nah.png"], namen)
pruefe("Bilder sind echte PNG", all(b.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and b.stat().st_size > 20000
                                    for b in bilder), [b.stat().st_size for b in bilder])
from fse_aero.aeroview import daten as _daten
gefunden = sorted((b.groesse, b.winkel) for b in _daten._winkelbilder(kand))
pruefe("AeroTool findet sie als Bildart Cp-Verlauf",
       gefunden == [("Cp-Verlauf", "+0.0"), ("Cp-Verlauf", "-2.0")] and "Cp-Verlauf" in _daten.BILDGROESSEN,
       gefunden)
ohne = arbeit / "G001_K02"
ohne.mkdir()
pruefe("ohne Wandtabellen: kein Bild, kein Fehler", wand.cp_bilder(ohne) == [])
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
_fig = Figure(figsize=(6, 4)); FigureCanvasAgg(_fig)
wand.cp_figur(w, _fig, farben={"grund": "#101418", "text": "#eeeeee"}, titel="Test")
_fig.canvas.draw()
pruefe("cp_figur zeichnet auch mit dunklen Farben (AeroTool)", len(_fig.axes) == 1)

print("\n" + "=" * 62)
print(f"{sum(ergebnisse)} von {len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if all(ergebnisse) else 1)
