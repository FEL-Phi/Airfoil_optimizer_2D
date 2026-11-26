"""
Zahlenprobe fuer die STEP aus Python (fse_aero/kern.py).

Hier wird die Geometrie nicht ueber die fertige Datei geprueft, sondern am
Objekt selbst: Wie weit liegt die Spline von den Stuetzpunkten weg, aus
welchen Kanten besteht der Drahtzug, wie gross ist die Flaeche. Das laesst
sich exakt beantworten - ueber eine abgetastete Punktwolke nicht.

Geprueft wird:
  * die Spline laeuft durch JEDEN der 199 Punkte, nicht nur in ihre Naehe
  * sie schwingt zwischen den Punkten nicht aus
  * die stumpfe Hinterkante ist eine Gerade, kein Bogen
  * an der Nase laeuft die Kontur glatt durch - kein Knick
  * die Flaeche ist eben, geschlossen und hat den richtigen Inhalt
  * die STEP nennt AP214 und Millimeter
  * der Abgleich besteht sie
  * mehrere Elemente landen als mehrere Koerper in einer Datei
  * fuer Star-CCM+: Koerper von z = -10 bis +60 mm, tiefster Punkt genau
    auf dem Bodenabstand - und der Abgleich merkt, wenn die Hoehe nicht stimmt
  * kaputte Eingaben geben eine verstaendliche Meldung

Aufruf:  python tools/pruefe_kern.py
"""

import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fse_aero import abgleich, config, kern, parametrization, solidworks, wing  # noqa: E402

BESTANDEN = "  [ok]  "
DURCHGEFALLEN = "  [!!]  "
ergebnisse = []


def pruefe(beschreibung, bedingung, zusatz=""):
    ergebnisse.append(bool(bedingung))
    marke = BESTANDEN if bedingung else DURCHGEFALLEN
    print(f"{marke}{beschreibung}{('  ' + zusatz) if zusatz else ''}")
    return bool(bedingung)


def kanten(form):
    """Alle Kanten einer Form, mit ihrer Art."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    gefunden = []
    sucher = TopExp_Explorer(form, TopAbs_EDGE)
    while sucher.More():
        kante = TopoDS.Edge(sucher.Current())
        sucher.Next()
        gefunden.append((kante, BRepAdaptor_Curve(kante).GetType()))
    return gefunden


def flaecheninhalt(form, toleranz: float = 1e-6) -> float:
    """Flaecheninhalt - mit ausdruecklicher Genauigkeitsvorgabe.

    Ohne die Vorgabe integriert OpenCascade mit einer festen, groben
    Gauss-Formel. Bei einer Flaeche, die von einer Spline mit 199 Knoten
    berandet ist, liegt sie damit knapp drei Prozent daneben - und zwar
    nicht, weil die Flaeche falsch waere, sondern weil die Messung zu grob
    ist. Das ist derselbe Fehler, den man macht, wenn man einen Messschieber
    an ein Gewinde haelt.
    """
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    eigenschaften = GProp_GProps()
    BRepGProp.SurfaceProperties_s(form, eigenschaften, toleranz)
    return float(eigenschaften.Mass())


def polygonflaeche(punkte: np.ndarray) -> float:
    """Gaussche Trapezformel - der Flaecheninhalt des Polygonzugs."""
    x, y = punkte[:, 0], punkte[:, 1]
    return abs(float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)) / 2.0)


# ----------------------------------------------------------------------
print("\nSTEP aus Python")
print("=" * 62)

cfg = config.load()
dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
space = wing.BuildSpace(700.0, 0.0, 200.0)
arbeit = Path(tempfile.mkdtemp(prefix="fse_kern_"))

elemente, main_index = wing.default_wing(dna, count=1, space=space, inverted=True)
platziert = wing.assemble(dna, elemente, True, main_index)
ordner = arbeit / "einzeln"
solidworks.export_solidworks(platziert, ordner, main_index=main_index,
                             inverted=True, generation=1, kandidat=1)

soll = abgleich.sollkonturen(ordner)[0]
# Die Kontur ohne den wiederholten Schlusspunkt - das sind die Stuetzstellen,
# durch die die Spline laufen muss.
stuetzpunkte = soll.kontur[:-1]
flaeche = kern.profil_flaeche(stuetzpunkte, solidworks.PUNKTE_JE_SEITE,
                              hinterkante_scharf=False)

print("\n-- Die Spline und die Stuetzpunkte")

from OCP.BRep import BRep_Tool                       # noqa: E402
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve  # noqa: E402
from OCP.GeomAbs import GeomAbs_CurveType            # noqa: E402
from OCP.gp import gp_Pnt                            # noqa: E402

from OCP.BRepAdaptor import BRepAdaptor_Curve       # noqa: E402

alle_kanten = kanten(flaeche)
spline = next(k for k, art in alle_kanten if art == GeomAbs_CurveType.GeomAbs_BSplineCurve)
# Die Bindung gibt nur die Kurve zurueck, der Parameterbereich kommt vom
# Adapter - er kennt den Zuschnitt der Kante, die Kurve selbst nicht.
kurve = BRep_Tool.Curve_s(spline, 0.0, 0.0)
adapter = BRepAdaptor_Curve(spline)
anfang, ende = adapter.FirstParameter(), adapter.LastParameter()

# Jeden Stuetzpunkt auf die Kurve projizieren. Das ist die exakte Antwort auf
# die Frage "laeuft sie wirklich durch den Punkt" - kein Abtasten, kein
# naechster Nachbar.
abstaende = []
for punkt in stuetzpunkte:
    projektion = GeomAPI_ProjectPointOnCurve(
        gp_Pnt(float(punkt[0]), float(punkt[1]), 0.0), kurve)
    abstaende.append(projektion.LowerDistance())
abstaende = np.asarray(abstaende)

pruefe("die Spline laeuft durch jeden einzelnen Stuetzpunkt",
       float(abstaende.max()) < 1e-6,
       f"groesster Abstand {abstaende.max() * 1000:.4f} Mikrometer")
pruefe("alle 199 Punkte sind erfasst", len(stuetzpunkte) == 199,
       f"{len(stuetzpunkte)} Punkte")

# Schwingt sie zwischen den Punkten aus? Die Kurve fein abtasten und gegen
# den Polygonzug messen. Eine ueberschwingende Spline faellt hier sofort auf,
# weil sie sich viel weiter vom Polygonzug entfernt als die Sehnenhoehe.
parameter = np.linspace(anfang, ende, 20000)
fein = np.array([[kurve.Value(t).X(), kurve.Value(t).Y()] for t in parameter])
ausschlag = abgleich._abstand_zu_linienzug(fein, soll.kontur)
pruefe("sie schwingt zwischen den Punkten nicht aus",
       float(ausschlag.max()) < 0.1,
       f"groesste Ausbauchung {ausschlag.max():.4f} mm bei {soll.sehne_mm:.0f} mm Sehne "
       f"({100 * ausschlag.max() / soll.sehne_mm:.4f} % der Sehne)")

print("\n-- Der Aufbau des Drahtzugs")

arten = sorted(str(art).split(".")[-1] for _, art in alle_kanten)
pruefe("zwei Kanten: eine Spline und eine Gerade", len(alle_kanten) == 2,
       ", ".join(arten))
pruefe("die stumpfe Hinterkante ist eine Gerade, kein Bogen",
       any(art == GeomAbs_CurveType.GeomAbs_Line for _, art in alle_kanten))

gerade = next(k for k, art in alle_kanten if art == GeomAbs_CurveType.GeomAbs_Line)
g = BRepAdaptor_Curve(gerade)
laenge = np.linalg.norm(
    np.array([g.Value(g.LastParameter()).X(), g.Value(g.LastParameter()).Y()])
    - np.array([g.Value(g.FirstParameter()).X(), g.Value(g.FirstParameter()).Y()]))
erwartet = 0.008 * soll.sehne_mm     # Hinterkantendicke der Voreinstellung
pruefe("sie ist so lang wie die Hinterkante dick ist",
       abs(laenge - erwartet) < 0.05 * erwartet,
       f"{laenge:.2f} mm gegen {erwartet:.2f} mm erwartet")

# An der Nase darf kein Knick sein. Die Tangente kurz davor und kurz danach
# muss in dieselbe Richtung zeigen. Die Nase liegt in der Mitte der Spline,
# weil die Punktfolge an der Hinterkante beginnt.
mitte = 0.5 * (anfang + ende)
schritt = (ende - anfang) * 1e-4
def tangente(t):
    a = np.array([kurve.Value(t - schritt).X(), kurve.Value(t - schritt).Y()])
    b = np.array([kurve.Value(t + schritt).X(), kurve.Value(t + schritt).Y()])
    v = b - a
    return v / np.linalg.norm(v)
knick = float(np.degrees(np.arccos(np.clip(
    np.dot(tangente(mitte - 20 * schritt), tangente(mitte + 20 * schritt)),
    -1.0, 1.0))))
pruefe("an der Nase laeuft die Kontur glatt durch",
       knick < 25.0,
       f"Richtungsaenderung ueber die Nase {knick:.1f} Grad - "
       "ein Knick waere ein Sprung, kein stetiger Bogen")

print("\n-- Die Flaeche")

inhalt = flaecheninhalt(flaeche)
polygon = polygonflaeche(stuetzpunkte)
pruefe("die Flaeche ist geschlossen und hat Inhalt", inhalt > 0.0,
       f"{inhalt:.1f} mm^2")
# Die Spline bauscht zwischen den Stuetzpunkten leicht nach aussen - das
# Polygon schneidet die Ecken ab. Der Unterschied gehoert also zulasten des
# Polygons, und er muss winzig und POSITIV sein. Waere er negativ, liefe die
# Spline innerhalb der Punkte, und dann waere etwas faul.
pruefe("ihr Inhalt stimmt mit dem Polygonzug ueberein",
       0.0 <= (inhalt - polygon) < 0.001 * polygon,
       f"{inhalt:.1f} gegen {polygon:.1f} mm^2 "
       f"({100 * (inhalt - polygon) / polygon:+.3f} %)")

print("\n-- Die Datei")

step = kern.geometrie_aus_ordner(ordner)
text = step.read_text(encoding="ascii", errors="replace")
pruefe("geometrie.step ist geschrieben", step.exists(),
       f"{step.stat().st_size} Byte")
pruefe("sie nennt AP214", "AUTOMOTIVE_DESIGN" in text,
       next((z.strip()[:60] for z in text.splitlines()
             if "FILE_SCHEMA" in z or "AUTOMOTIVE" in z), ""))
pruefe("sie nennt Millimeter", "MILLI" in text.upper())
pruefe("sie enthaelt eine B-Spline", "B_SPLINE_CURVE" in text)

bericht = abgleich.vergleiche(ordner, step)
pruefe("der Abgleich besteht sie", bericht.bestanden,
       "; ".join(bericht.meldungen)[:100] if bericht.meldungen
       else f"groesste Abweichung {bericht.abweichung_max_mm:.3f} mm")

print("\n-- Mehrere Elemente")

elemente3, main3 = wing.default_wing(dna, count=3, space=space, inverted=True)
platziert3 = wing.assemble(dna, elemente3, True, main3)
ordner3 = arbeit / "drei"
solidworks.export_solidworks(platziert3, ordner3, main_index=main3,
                             inverted=True, generation=2, kandidat=5)
step3 = kern.geometrie_aus_ordner(ordner3)

from OCP.Bnd import Bnd_Box                          # noqa: E402
from OCP.BRepBndLib import BRepBndLib                # noqa: E402
from OCP.BRepCheck import BRepCheck_Analyzer         # noqa: E402
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID     # noqa: E402
from OCP.TopExp import TopExp_Explorer               # noqa: E402
from OCP.STEPControl import STEPControl_Reader       # noqa: E402


def lies_form(pfad):
    leser = STEPControl_Reader()
    leser.ReadFile(str(pfad))
    leser.TransferRoots()
    return leser.OneShape()


def zaehle(form, art):
    sucher, n = TopExp_Explorer(form, art), 0
    while sucher.More():
        n += 1
        sucher.Next()
    return n


def kasten(form):
    k = Bnd_Box()
    BRepBndLib.Add_s(form, k)
    return k.CornerMin(), k.CornerMax()


form = lies_form(step3)
anzahl_koerper = zaehle(form, TopAbs_SOLID)
pruefe("drei Elemente ergeben drei Koerper in einer Datei",
       anzahl_koerper == 3, f"{anzahl_koerper} Koerper")
pruefe("die Koerper sind geometrisch gueltig", BRepCheck_Analyzer(form).IsValid())
unten, oben = kasten(form)
pruefe("sie reichen von z = -10 bis +60 mm, wie die Basis-Sim es braucht",
       abs(unten.Z() - kern.KOERPER_Z_UNTEN_MM) < 0.01
       and abs(oben.Z() - (kern.KOERPER_Z_UNTEN_MM + kern.KOERPER_TIEFE_MM)) < 0.01,
       f"z {unten.Z():.2f} bis {oben.Z():.2f} mm")

bericht3 = abgleich.vergleiche(ordner3, step3)
pruefe("auch die Anordnung besteht den Abgleich", bericht3.bestanden,
       "; ".join(bericht3.meldungen)[:100] if bericht3.meldungen
       else f"groesste Abweichung {bericht3.abweichung_max_mm:.3f} mm, "
            f"Spalte " + ", ".join(f"{g:.2f}" for g in bericht3.spalte_ist_mm))

print("\n-- Hoehe ueber der Strasse")

# Seit 11.11.2026: Die STEP behaelt IMMER die Nase des Hauptelements im
# Ursprung (0, 0, 0) - mit und ohne Bodenabstand. Die Hoehe ueber der Strasse
# steht als nase_ueber_strasse_mm in der Uebersicht; das Makro schiebt das
# Profil in Star-CCM+ um genau diesen Wert nach oben. Dann muss der tiefste
# Punkt auf dem Bodenabstand liegen.
ordner_boden = arbeit / "boden"
solidworks.export_solidworks(platziert3, ordner_boden, main_index=main3,
                             inverted=True, generation=2, kandidat=5,
                             bodenabstand_mm=55.0)
uebersicht = solidworks.finde_uebersicht(ordner_boden)
uebersicht_text = uebersicht.read_text(encoding="ascii")
pruefe("die Uebersicht nennt den Bodenabstand",
       "bodenabstand_mm = 55.0000" in uebersicht_text)
werte_b = abgleich.lies_parameter(uebersicht)
nase_hoehe = float(werte_b.get("nase_ueber_strasse_mm", "nan"))
pruefe("und die Hoehe der Nase ueber der Strasse",
       np.isfinite(nase_hoehe) and nase_hoehe > 55.0,
       f"nase_ueber_strasse_mm = {nase_hoehe:.2f}")
step_boden = kern.geometrie_aus_ordner(ordner_boden)
form_b = lies_form(step_boden)
unten_b, oben_b = kasten(form_b)
wolke_b = abgleich.lies_step(step_boden)
nah = float(np.min(np.linalg.norm(wolke_b, axis=1)))
pruefe("die Nase des Hauptelements liegt in der STEP im Ursprung",
       nah < 0.05 and abs(unten_b.X()) < 0.05,
       f"naechster Punkt {nah:.3f} mm vom Ursprung, x min = {unten_b.X():.3f} mm")
pruefe("um die Nasenhoehe angehoben laege der tiefste Punkt genau 55 mm hoch",
       abs(unten_b.Y() + nase_hoehe - 55.0) < 0.05,
       f"{unten_b.Y():.3f} + {nase_hoehe:.3f} = {unten_b.Y() + nase_hoehe:.3f} mm")
unten_o, oben_o = kasten(form)
pruefe("mit und ohne Bodenabstand ist die STEP dieselbe",
       max(abs(unten_o.X() - unten_b.X()), abs(unten_o.Y() - unten_b.Y()),
           abs(oben_o.X() - oben_b.X()), abs(oben_o.Y() - oben_b.Y())) < 0.01,
       f"y {unten_o.Y():.2f} ... {oben_o.Y():.2f} mm in beiden")
bericht_b = abgleich.vergleiche(ordner_boden, step_boden)
pruefe("der Abgleich besteht und rechnet die Hoehe selbst nach", bericht_b.bestanden
       and abs(bericht_b.hoehe.get("tiefster_punkt_ueber_strasse_mm", 0) - 55.0) < 0.05,
       "; ".join(bericht_b.meldungen)[:100] if bericht_b.meldungen
       else f"tiefster Punkt {bericht_b.hoehe['tiefster_punkt_ueber_strasse_mm']:.3f} mm "
            f"ueber der Strasse")

# Gegenprobe 1: eine STEP, die schon auf der Strasse steht (so wie bis
# 11.11.), liegt nicht mehr im Ursprung - der Abgleich muss sie ablehnen.
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.gp import gp_Trsf, gp_Vec
trafo = gp_Trsf()
trafo.SetTranslation(gp_Vec(0.0, nase_hoehe, 0.0))
falsch = ordner_boden / "falsche_lage.step"
kern.schreibe_step([BRepBuilderAPI_Transform(form_b, trafo, True).Shape()], falsch)
bericht_f = abgleich.vergleiche(ordner_boden, falsch)
pruefe("eine STEP, die schon angehoben ist, faellt beim Abgleich durch",
       not bericht_f.bestanden,
       "; ".join(bericht_f.meldungen)[:90] if bericht_f.meldungen else "bestanden?!")

# Gegenprobe 2: eine falsche Nasenhoehe in der Uebersicht - die Zahl, mit
# der das Makro schiebt. Die STEP ist richtig, die Zahl nicht.
original = uebersicht.read_text(encoding="ascii")
uebersicht.write_text(original.replace(
    f"nase_ueber_strasse_mm = {nase_hoehe:.4f}",
    f"nase_ueber_strasse_mm = {nase_hoehe - 10.0:.4f}"), encoding="ascii")
bericht_n = abgleich.vergleiche(ordner_boden, step_boden)
pruefe("eine falsche Nasenhoehe faellt beim Abgleich durch",
       not bericht_n.bestanden and any("Hoehe" in m for m in bericht_n.meldungen),
       "; ".join(bericht_n.meldungen)[:100] if bericht_n.meldungen else "bestanden?!")
kern.lage_eintragen(ordner_boden)
pruefe("lage_eintragen rueckt sie wieder gerade",
       abgleich.vergleiche(ordner_boden, step_boden).bestanden
       and f"nase_ueber_strasse_mm = {nase_hoehe:.4f}" in uebersicht.read_text(encoding="ascii"))

# Aeltere Ordner (vor dem 11.11.) kennen die Zeile noch nicht. Der
# Geometriebau traegt sie nach, statt das Makro ohne Hoehe loszuschicken.
uebersicht.write_text("\n".join(z for z in original.splitlines()
                                if not z.startswith("nase_ueber_strasse_mm")) + "\n",
                      encoding="ascii")
kern.geometrie_aus_ordner(ordner_boden)
pruefe("ein alter Ordner ohne Nasenhoehe bekommt sie beim Geometriebau",
       f"nase_ueber_strasse_mm = {nase_hoehe:.4f}" in uebersicht.read_text(encoding="ascii"))

# Gegenprobe 3: Die Nasenhoehe haengt wirklich an der Form. Ein Profil, das
# weiter unter die Nase durchhaengt, muss hoeher stehen.
konturen_b, _ = kern.konturen_aus_ordner(ordner_boden)
durchhang = kern.durchhang_mm([k for k, _, _ in konturen_b])
pruefe("Nasenhoehe = Bodenabstand + Durchhang unter der Nase",
       abs(nase_hoehe - (55.0 + durchhang)) < 1e-3 and durchhang > 0.0,
       f"55 + {durchhang:.2f} = {nase_hoehe:.2f} mm")

flach = kern.geometrie_aus_ordner(ordner_boden, arbeit / "flach.step",
                                  als_koerper=False)
form_flach = lies_form(flach)
unten_f, oben_f = kasten(form_flach)
pruefe("als_koerper=False liefert weiter ebene Flaechen bei z = 0",
       zaehle(form_flach, TopAbs_SOLID) == 0
       and zaehle(form_flach, TopAbs_FACE) == 3
       and abs(oben_f.Z() - unten_f.Z()) < 1e-6,
       f"{zaehle(form_flach, TopAbs_FACE)} Flaechen, "
       f"z-Ausdehnung {oben_f.Z() - unten_f.Z():.6f} mm")

print("\n-- Unabhaengigkeit")

# kern.py und abgleich.py rechnen Groesse, Drehung und Lage getrennt aus.
# Dass beide auf dasselbe kommen, ist der eigentliche Wert dieser Doppelung -
# ein Vorzeichenfehler in einem der beiden faellt genau hier auf.
sollkonturen = abgleich.sollkonturen(ordner3)
wolke = abgleich.lies_step(step3)
abstand = abgleich._abstand_zu_linienzug(
    np.vstack([e.kontur for e in sollkonturen]), np.vstack([wolke, wolke[:1]]))
pruefe("beide Wege zur Geometrie kommen auf dasselbe",
       float(np.median(abstand)) < 0.1,
       f"Median {np.median(abstand):.4f} mm ueber alle drei Elemente")

print("\n-- Kaputte Eingaben")

leer = arbeit / "leer"
leer.mkdir()
try:
    kern.geometrie_aus_ordner(leer)
    gemeldet = False
except kern.KernFehler as fehler:
    gemeldet = "Uebersichtsdatei" in str(fehler)
pruefe("fehlende Uebersicht gibt eine verstaendliche Meldung", gemeldet)

ohne_punkte = arbeit / "ohne_punkte"
ohne_punkte.mkdir()
(ohne_punkte / "uebersicht.txt").write_text(
    "anzahl_elemente = 1\nelement_1_sehne_mm = 300\n", encoding="ascii")
try:
    kern.geometrie_aus_ordner(ohne_punkte)
    gemeldet = False
except kern.KernFehler as fehler:
    gemeldet = "Punktdatei fehlt" in str(fehler)
pruefe("fehlende Punktdatei wird beim Namen genannt", gemeldet)

doppelt = np.vstack([stuetzpunkte[:50], stuetzpunkte[49:50], stuetzpunkte[50:]])
try:
    kern.profil_flaeche(doppelt, solidworks.PUNKTE_JE_SEITE, False)
    gemeldet = False
except kern.KernFehler:
    gemeldet = True
pruefe("zwei aufeinanderliegende Punkte werden gemeldet", gemeldet,
       "sonst entsteht eine Spline mit einer Singularitaet")

# ----------------------------------------------------------------------
print("\n" + "=" * 62)
bestanden = sum(ergebnisse)
print(f"{bestanden} von {len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if bestanden == len(ergebnisse) else 1)
