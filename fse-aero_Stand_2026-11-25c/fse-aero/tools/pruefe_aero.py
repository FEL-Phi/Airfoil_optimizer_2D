"""
Zahlenprobe fuer das Panelverfahren (fse_aero/aero.py).

Ein Rechenverfahren ist erst dann etwas wert, wenn es Faelle trifft, deren
Antwort man unabhaengig kennt. Geprueft wird gegen:

  * die Theorie duenner Profile:      cl = 2*pi*alpha
  * bekannte reibungsfreie Werte:     NACA 0012 und NACA 4412
  * das Paradoxon von d'Alembert:     Druckwiderstand = 0
  * die Symmetrie:                    symmetrisches Profil bei 0 Grad -> cl = 0
  * den Kutta-Joukowski-Satz:         Auftrieb aus der Zirkulation
  * den Bodeneffekt:                  naeher am Boden -> mehr Abtrieb

Aufruf:  python tools/pruefe_aero.py
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fse_aero import aero  # noqa: E402

BESTANDEN = "  [ok]  "
DURCHGEFALLEN = "  [!!]  "
ergebnisse = []


def pruefe(beschreibung, wert, soll, toleranz):
    ok = abs(wert - soll) <= toleranz
    ergebnisse.append(ok)
    marke = BESTANDEN if ok else DURCHGEFALLEN
    print(f"{marke}{beschreibung}: {wert:+.4f}  (erwartet {soll:+.4f} "
          f"+/- {toleranz:.4f})")
    return ok


def cl_von(code, alpha, n=200, ground=False, hoehe=0.0):
    nodes = aero.naca4(code, n=n, chord=1.0, angle_deg=alpha, origin=(0.0, hoehe))
    data = aero.solve_bodies([nodes], ground=ground)
    geo = data["geos"][0]
    cp = data["cp"]
    # Gedreht wird das Profil, nicht die Anstroemung: die kommt immer aus -x.
    # Damit ist die x-Kraft der Widerstand und die y-Kraft der Auftrieb.
    drag = float(np.sum(-cp * geo.nx * geo.length))
    lift = float(np.sum(-cp * geo.ny * geo.length))
    circulation = float(data["gamma"][0] * geo.length.sum())
    return lift, drag, circulation, data["residual"]


print(__doc__.split("Aufruf")[0].strip())
print()

print("1) Symmetrisches Profil, keine Anstellung -> kein Auftrieb")
cl, cd, gamma, residuum = cl_von("0012", 0.0)
pruefe("NACA 0012, alpha = 0 Grad, cl", cl, 0.0, 1e-6)
pruefe("... Zirkulation", gamma, 0.0, 1e-6)
pruefe("... Durchstroemung der Oberflaeche", residuum, 0.0, 1e-10)
print()

print("2) Bekannte reibungsfreie Werte")
cl, cd, gamma, _ = cl_von("0012", 5.0)
pruefe("NACA 0012, alpha = 5 Grad, cl", cl, 0.604, 0.012)
cl4, _, _, _ = cl_von("4412", 0.0)
pruefe("NACA 4412, alpha = 0 Grad, cl", cl4, 0.512, 0.015)
cl8, _, _, _ = cl_von("0012", 8.0)
pruefe("NACA 0012, alpha = 8 Grad, cl", cl8, 0.967, 0.020)
print()

print("3) Theorie duenner Profile: cl = 2*pi*alpha, leicht erhoeht durch Dicke")
for alpha in (2.0, 4.0, 6.0):
    cl, _, _, _ = cl_von("0006", alpha)
    theorie = 2 * np.pi * np.radians(alpha) * (1 + 0.77 * 0.06)
    pruefe(f"NACA 0006, alpha = {alpha:.0f} Grad, cl", cl, theorie, 0.015)
print()

print("4) Paradoxon von d'Alembert: reibungsfrei kein Widerstand")
for code, alpha in (("0012", 5.0), ("4412", 3.0), ("2412", 8.0)):
    _, cd, _, _ = cl_von(code, alpha, n=260)
    pruefe(f"NACA {code}, alpha = {alpha:.0f} Grad, cd", cd, 0.0, 0.004)
print()

print("5) Kutta-Joukowski: Auftrieb steckt vollstaendig in der Zirkulation")
for code, alpha in (("0012", 5.0), ("4412", 2.0)):
    cl, _, gamma, _ = cl_von(code, alpha, n=260)
    pruefe(f"NACA {code}: cl aus Zirkulation", -2.0 * gamma, cl, 0.02)
print()

print("6) Netzunabhaengigkeit: das Ergebnis darf nicht an der Panelzahl haengen")
werte = []
for n in (60, 120, 240, 400):
    cl, _, _, _ = cl_von("4412", 4.0, n=n)
    werte.append(cl)
    print(f"         {2 * n - 2:4d} Panels: cl = {cl:.4f}")
pruefe("Abweichung grob gegen fein", werte[0] - werte[-1], 0.0, 0.02)
print()

print("7) Bodeneffekt")
frei = cl_von("4412", 4.0, hoehe=100.0, ground=True)[0]
pruefe("100 Sehnenlaengen ueber dem Boden = wie ohne Boden",
       frei, cl_von("4412", 4.0)[0], 0.002)

# Der Fall, auf den es ankommt: umgedrehtes Profil, Saugseite zum Boden -
# also ein Frontfluegel. Erzeugt wird dasselbe Profil mit negativem Winkel
# und gespiegelter Woelbung, indem die Knoten an y = Hoehe gespiegelt werden.
def abtrieb_in_hoehe(hoehe):
    nodes = aero.naca4("4412", n=200, angle_deg=4.0, origin=(0.0, 0.0))
    nodes = nodes[::-1].copy()
    nodes[:, 1] = -nodes[:, 1] + hoehe          # umdrehen und hochsetzen
    data = aero.solve_bodies([nodes], ground=True)
    geo, cp = data["geos"][0], data["cp"]
    return -float(np.sum(-cp * geo.ny * geo.length))   # positiv = Abtrieb

hoehen = [3.0, 1.0, 0.5, 0.3, 0.2, 0.15]
werte = [abtrieb_in_hoehe(h) for h in hoehen]
for h, cz in zip(hoehen, werte):
    print(f"         Nase {h:4.2f} Sehnenlaengen ueber Boden: cz = {cz:.4f}")
steigend = all(b > a for a, b in zip(werte, werte[1:]))
ergebnisse.append(steigend)
print(f"{BESTANDEN if steigend else DURCHGEFALLEN}"
      "Abtrieb des umgedrehten Profils steigt monoton mit der Bodennaehe")
print(f"         Zugewinn von 3,0 auf 0,15 Sehnenlaengen: "
      f"{100 * (werte[-1] / werte[0] - 1):+.0f} %")
print()

print("8) Spiegelung wirkt wirklich: am Boden keine Stroemung nach unten")
nodes = aero.naca4("4412", n=200, angle_deg=4.0, origin=(0.0, 0.5))
data = aero.solve_bodies([nodes], ground=True)
# Geschwindigkeit auf der Bodenlinie stichprobenartig nachrechnen
geo = data["geos"][0]
proben_x = np.linspace(-2.0, 3.0, 40)
proben_y = np.zeros_like(proben_x)
sx, sy, wx, wy = aero._influence(proben_x, proben_y, geo, mirrored=False)
sxm, sym, wxm, wym = aero._influence(proben_x, proben_y, geo, mirrored=True)
# Quellstaerken aus der Loesung rekonstruieren ist nicht noetig: es genuegt,
# dass Original und Spiegelbild an der Wand entgegengesetzte Normalanteile
# haben - und zwar fuer jede beliebige Belegung.
pruefe("Quellen: senkrechter Anteil hebt sich am Boden auf",
       float(np.max(np.abs(sy + sym))), 0.0, 1e-12)
pruefe("Wirbel: senkrechter Anteil hebt sich am Boden auf",
       float(np.max(np.abs(wy - wym))), 0.0, 1e-12)
print()

print("=" * 66)
if all(ergebnisse):
    print(f"Alle {len(ergebnisse)} Pruefungen bestanden.")
else:
    print(f"{sum(1 for e in ergebnisse if not e)} von {len(ergebnisse)} "
          "Pruefungen fehlgeschlagen.")
    sys.exit(1)
