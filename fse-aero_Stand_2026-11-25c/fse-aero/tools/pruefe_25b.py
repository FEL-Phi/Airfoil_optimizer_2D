"""Pruefung Werkzeug 25b (Marco 25.11.2026: Cp-Plots beim Hineinzoomen unscharf).

  - Cp-Bilder der Werkstatt mit 3000 x 1875 px (vorher 1600 x 1000)
  - AeroTool haengt an selbst gezeichnete Grafiken (Cp-Verlauf, Wand, Profile)
    eine Vektorgrafik (SVG); beim Zoomen wird sie gezeichnet statt die Pixel
    zu vergroessern -> scharf; als SVG speicherbar
  - Cp-Verlauf: Wandtabelle (Vektor) vor dem fertigen PNG
"""
import os
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["FSE_AEROTOOL_PRUEFUNG"] = "1"

ergebnisse = []


def pruefe(text, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"  [{'ok' if ok else '!!'}] {text}" + (f"  ({info})" if info else ""))


# Probe-Wandtabelle wie in pruefe_wand.py (Hauptelement + Flap)
ns = {"__file__": str(WURZEL / "tools" / "pruefe_wand.py")}
quelle = (WURZEL / "tools" / "pruefe_wand.py").read_text(encoding="utf-8")
exec(quelle.split('arbeit = Path(tempfile.mkdtemp(prefix="fse_wand_"))')[0], ns)   # noqa: S102
arbeit = Path(tempfile.mkdtemp(prefix="fse_25b_"))
kopf = ["X (m)", "Y (m)", "Wall Y+", "Wall Shear Stress[i] (Pa)", "Wall Shear Stress[j] (Pa)",
        "Pressure Coefficient"]
kand = arbeit / "G001_K01"
(kand / "Daten").mkdir(parents=True)
ns["fall"](kand / "Daten", "wand_AOA_01.csv", kopf)
(kand / "Daten" / "sweep.csv").write_text("kette;winkel_grad;abtrieb\nAOA_01;0;3.0\n", encoding="utf-8")

from fse_aero import wand  # noqa: E402

print("-- Cp-Bild der Werkstatt")
bilder = wand.cp_bilder(kand)
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

qa = QApplication.instance() or QApplication([])
gr = QImage(str(bilder[0])).size() if bilder else None
pruefe("Cp-PNG mit 3000 x 1875 px (vorher 1600 x 1000)", gr is not None and (gr.width(), gr.height()) == (3000, 1875),
       str(gr))

print("\n-- Vektorgrafik im AeroTool")
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from fse_aero.aeroview import app as A  # noqa: E402

w = wand.auswerten(kand / "Daten" / "wand_AOA_01.csv")
fig = Figure(figsize=(9, 5.6), dpi=100)
FigureCanvasAgg(fig)
wand.cp_figur(w, fig, titel="Probe")
fig.canvas.draw()
p = fig.canvas.buffer_rgba()
bild = QImage(bytes(p), int(fig.bbox.width), int(fig.bbox.height), QImage.Format_RGBA8888).copy()
A._vektor_anhaengen(bild, fig)
pruefe("SVG haengt am Bild", getattr(bild, "vektor", None) is not None
       and getattr(bild, "vektor_daten", b"")[:100].lstrip().startswith((b"<?xml", b"<svg")))
ax = fig.axes[0]
px, py = ax.transData.transform((300.0, -1.0))
mx, my = px / fig.bbox.width, 1 - py / fig.bbox.height


def schaerfe(img: QImage) -> int:
    """Anzahl harter Kanten (Helligkeitssprung > 60 zwischen Nachbarpixeln)."""
    img = img.convertToFormat(QImage.Format_Grayscale8)
    b, h = img.width(), img.height()
    roh = bytes(img.constBits())[: img.bytesPerLine() * h]
    zeile = img.bytesPerLine()
    n = 0
    for y in range(20, h - 20, 3):
        for x in range(20, b - 21):
            if abs(roh[y * zeile + x] - roh[y * zeile + x + 1]) > 60:
                n += 1
    return n


f = A.Bildflaeche()
f.resize(900, 560)
f.show()
f.zeigen(bild, "")
f.set_blick(6.0, mx, my)
qa.processEvents()
scharf = schaerfe(f.grab().toImage())
f.zeigen(bild.copy(), "")                  # Kopie ohne Vektor = wie bisher
f.set_blick(6.0, mx, my)
qa.processEvents()
pixel = schaerfe(f.grab().toImage())
pruefe("bei 600 % deutlich schaerfer als die vergroesserten Pixel", scharf > 1.5 * pixel, f"{scharf} / {pixel} Kanten")

print("\n-- Speichern und Reihenfolge")
ziel = arbeit / "cp.svg"
ziel.write_bytes(bild.vektor_daten)
from PySide6.QtSvg import QSvgRenderer  # noqa: E402
pruefe("SVG-Datei laesst sich wieder oeffnen", QSvgRenderer(str(ziel)).isValid())
quelltext = (WURZEL / "fse_aero" / "aeroview" / "app.py").read_text(encoding="utf-8")
pruefe("Cp-Verlauf: Wandtabelle vor dem PNG", 'treffer.sort(key=lambda b: b.pfad.suffix.lower() != ".csv")'
       in quelltext)
pruefe("alle drei selbst gezeichneten Grafiken (Profile, Cp, Wand) bekommen den Vektor",
       quelltext.count("_vektor_anhaengen(bild, fig)") == 3)
pruefe("Rechtsklick-Menue: Als Vektorgrafik speichern", "Als Vektorgrafik speichern" in quelltext)

n_ok = sum(ergebnisse)
print(f"\n{n_ok}/{len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if n_ok == len(ergebnisse) else 1)
