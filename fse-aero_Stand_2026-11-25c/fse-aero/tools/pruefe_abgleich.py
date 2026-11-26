"""
Zahlenprobe fuer den Abgleich CAD gegen Skript (fse_aero/abgleich.py).

Der Abgleich soll einen bestimmten Fehler fangen: ein CAD-Modell, das anders
aussieht als das, was das Skript uebergeben hat. Ein Pruefprogramm, das nur
den Gutfall zeigt, beweist davon nichts. Deshalb werden hier absichtlich
falsche Modelle gebaut und nachgesehen, ob der Abgleich sie auch findet.

Der Gutfall wird nicht mit einer selbst geschriebenen STEP geprueft, sondern
mit einem Volumenkoerper, der mit OpenCascade aufgebaut und exportiert wird -
also so, wie die Datei spaeter aus SolidWorks kommt: extrudierter Koerper,
Spline statt Polygonzug, echte Flaechen.

Geprueft wird:
  * die Uebergabedateien beschreiben die Geometrie vollstaendig
  * ein richtig gebautes Modell wird als richtig erkannt
  * falsch skaliert  (erst versetzt, dann skaliert)  wird gefunden
  * falsch gedreht                                   wird gefunden
  * falsch verschoben                                wird gefunden
  * ein fehlendes Element                            wird gefunden
  * eine Delle in der Kontur                         wird gefunden
  * flache STEP aus dem eigenen Export ist lesbar
  * Bericht als Text und JSON

Aufruf:  python tools/pruefe_abgleich.py
"""

import dataclasses
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fse_aero import abgleich, config, export, parametrization, solidworks, wing  # noqa: E402

BESTANDEN = "  [ok]  "
DURCHGEFALLEN = "  [!!]  "
ergebnisse = []


def pruefe(beschreibung, bedingung, zusatz=""):
    ergebnisse.append(bool(bedingung))
    marke = BESTANDEN if bedingung else DURCHGEFALLEN
    print(f"{marke}{beschreibung}{('  ' + zusatz) if zusatz else ''}")
    return bool(bedingung)


# ----------------------------------------------------------------------
# Ein Ersatz-CAD: baut aus Konturen einen extrudierten Koerper und
# schreibt ihn als STEP. Das ist die Rolle, die spaeter SolidWorks spielt.
# ----------------------------------------------------------------------


def schreibe_koerper(konturen: list[np.ndarray], pfad: Path,
                     spannweite_mm: float = 250.0) -> Path:
    """Extrudiert jede Kontur zu einem Koerper und legt alles in eine STEP."""
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge,
                                    BRepBuilderAPI_MakeFace,
                                    BRepBuilderAPI_MakeWire)
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.BRep import BRep_Builder
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopoDS import TopoDS_Compound
    from OCP.gp import gp_Pnt, gp_Vec

    builder = BRep_Builder()
    verbund = TopoDS_Compound()
    builder.MakeCompound(verbund)

    for kontur in konturen:
        punkte = kontur[:-1] if np.allclose(kontur[0], kontur[-1]) else kontur
        draht = BRepBuilderAPI_MakeWire()
        for a, b in zip(punkte, np.vstack([punkte[1:], punkte[:1]])):
            if np.linalg.norm(b - a) < 1e-9:
                continue
            kante = BRepBuilderAPI_MakeEdge(
                gp_Pnt(float(a[0]), float(a[1]), 0.0),
                gp_Pnt(float(b[0]), float(b[1]), 0.0)).Edge()
            draht.Add(kante)
        flaeche = BRepBuilderAPI_MakeFace(draht.Wire()).Face()
        koerper = BRepPrimAPI_MakePrism(
            flaeche, gp_Vec(0.0, 0.0, float(spannweite_mm))).Shape()
        builder.Add(verbund, koerper)

    schreiber = STEPControl_Writer()
    schreiber.Transfer(verbund, STEPControl_AsIs)
    schreiber.Write(str(pfad))
    return pfad


def sollkonturen_aus(ordner: Path, sehne_faktor=None, dreh_zugabe=None,
                     versatz_faktor=None) -> list[np.ndarray]:
    """Baut die Konturen wie das Makro - wahlweise mit eingebautem Fehler."""
    werte = abgleich.lies_parameter(solidworks.finde_uebersicht(ordner))
    anzahl = int(float(werte["anzahl_elemente"]))
    konturen = []
    for n in range(1, anzahl + 1):
        roh = np.loadtxt(ordner / werte[f"element_{n}_datei"], usecols=(0, 1))
        sehne = float(werte[f"element_{n}_sehne_mm"])
        drehung = float(werte[f"element_{n}_drehung_grad"])
        versatz = np.array([float(werte[f"element_{n}_versatz_x_mm"]),
                            float(werte[f"element_{n}_versatz_y_mm"])])
        if sehne_faktor:
            sehne *= sehne_faktor(n)
        if dreh_zugabe:
            drehung += dreh_zugabe(n)
        if versatz_faktor:
            versatz = versatz * versatz_faktor(n)
        k = abgleich._drehen(roh * sehne, drehung) + versatz
        konturen.append(np.vstack([k, k[:1]]))
    return konturen


# ----------------------------------------------------------------------
print("\nAbgleich CAD gegen Skript")
print("=" * 62)

cfg = config.load()
dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
space = wing.BuildSpace(700.0, 0.0, 200.0)
elements, main_index = wing.default_wing(dna, count=3, space=space, inverted=True)
placed = wing.assemble(dna, elements, True, main_index)

arbeit = Path(tempfile.mkdtemp(prefix="fse_abgleich_"))
ordner = arbeit / "kandidat"
solidworks.export_solidworks(placed, ordner, main_index=main_index, inverted=True,
                             generation=3, kandidat=7)

print("\n-- Die Uebergabedateien beschreiben die Geometrie vollstaendig")

soll = abgleich.sollkonturen(ordner)
pruefe("drei Elemente aus der Uebersicht rekonstruiert", len(soll) == 3,
       f"{[e.name for e in soll]}")

# Die Uebergabedateien rechnen in ihrem eigenen Bezugssystem: die Nase des
# Hauptelements liegt im Ursprung. Das Skript rechnet dagegen im Bauraum.
# Zum Vergleichen wird der Bauraum auf die Nase des Hauptelements geschoben.
ursprung = placed[main_index].leading_edge

# Die aus den Dateien zurueckgerechnete Kontur muss auf der Kontur liegen,
# die das Skript berechnet hat. Sonst fehlt in der Uebergabe eine Groesse.
abweichungen = []
for element, gebaut in zip(soll, placed):
    d = abgleich._abstand_zu_linienzug(element.kontur, gebaut.contour - ursprung)
    abweichungen.append(float(np.max(d)))
pruefe("Rueckrechnung trifft die berechnete Kontur", max(abweichungen) < 0.05,
       f"groesste Abweichung {max(abweichungen):.4f} mm")

pruefe("Nase des Hauptelements liegt im Ursprung",
       float(np.linalg.norm(soll[main_index].nase_mm)) < 1e-9,
       f"({soll[main_index].nase_mm[0]:.6f} | {soll[main_index].nase_mm[1]:.6f})")

nasenfehler = max(float(np.linalg.norm(e.nase_mm - (p.leading_edge - ursprung)))
                  for e, p in zip(soll, placed))
pruefe("Nasenlagen stimmen", nasenfehler < 0.01, f"{nasenfehler:.5f} mm")

hinterkantenfehler = max(
    float(np.linalg.norm(e.hinterkante_mm - (p.trailing_edge - ursprung)))
    for e, p in zip(soll, placed))
pruefe("Hinterkanten stimmen - Sehne und Drehung passen zusammen",
       hinterkantenfehler < 0.01, f"{hinterkantenfehler:.5f} mm")

werte = abgleich.lies_parameter(solidworks.finde_uebersicht(ordner))
pruefe("genau zwei Sorten Datei im Ordner, nichts sonst",
       sorted(q.name for q in ordner.glob("*"))
       == ["gen_03_kandidat_07.txt", "profil_1.txt", "profil_2.txt", "profil_3.txt"],
       ", ".join(sorted(q.name for q in ordner.glob("*"))))
pruefe("die Uebersicht traegt die Generation im Namen",
       solidworks.finde_uebersicht(ordner).name == "gen_03_kandidat_07.txt")
pruefe("die Punktdatei hat genau zwei Spalten",
       all(len(z.split("\t")) == 2
           for z in (ordner / "profil_1.txt").read_text().strip().splitlines()),
       (ordner / "profil_1.txt").read_text().splitlines()[1])
pruefe("die Uebersicht nennt die Masse in ganzen Millimetern",
       "Sehnenlaenge" in (ordner / "gen_03_kandidat_07.txt").read_text(),
       next(z.strip() for z in (ordner / "gen_03_kandidat_07.txt").read_text().splitlines()
            if "Sehnenlaenge" in z))
# Der eine native Importweg in SolidWorks besteht auf drei Spalten. Dass die
# Schalter-Fassung dieselbe Geometrie liefert, muss geprueft sein - sonst
# haengt an zwei Dateiformaten stillschweigend eine zweite Wahrheit.
mit_z = arbeit / "mit_z"
solidworks.export_solidworks(placed, mit_z, main_index=main_index, inverted=True,
                             generation=3, kandidat=7, mit_z=True)
spalten = {len(z.split("\t"))
           for z in (mit_z / "profil_1.txt").read_text().strip().splitlines()}
pruefe("--mit-z haengt eine dritte Spalte an", spalten == {3},
       f"Spalten: {spalten}")
pruefe("die dritte Spalte ist durchgehend null",
       all(float(z.split("\t")[2]) == 0.0
           for z in (mit_z / "profil_1.txt").read_text().strip().splitlines()))
zwei = np.loadtxt(ordner / "profil_1.txt", usecols=(0, 1))
drei = np.loadtxt(mit_z / "profil_1.txt", usecols=(0, 1))
pruefe("beide Fassungen beschreiben dieselbe Kontur",
       zwei.shape == drei.shape and float(np.max(np.abs(zwei - drei))) == 0.0)
pruefe("der Abgleich kommt mit beiden zurecht",
       len(abgleich.sollkonturen(mit_z)) == 3)

pruefe("Drehung steht getrennt vom Anstellwinkel in der Datei",
       all(f"element_{n}_drehung_grad" in werte for n in (1, 2, 3)))
pruefe("Sehnenverhaeltnis in Prozent vom Hauptelement steht drin",
       abs(float(werte["element_2_sehne_prozent_vom_main"])
           - 100.0 * placed[1].element.chord_mm / placed[0].element.chord_mm) < 0.01,
       f"{float(werte['element_2_sehne_prozent_vom_main']):.2f} %")

print("\n-- Gutfall: ein richtig gebautes CAD-Modell")

gut = schreibe_koerper(sollkonturen_aus(ordner), arbeit / "gut.step")
bericht = abgleich.vergleiche(ordner, gut)
pruefe("richtig gebautes Modell wird bestanden", bericht.bestanden,
       "; ".join(bericht.meldungen) if bericht.meldungen else
       f"groesste Abweichung {bericht.abweichung_max_mm:.4f} mm")
pruefe("Kontur trifft auf besser als ein Zehntel Millimeter",
       bericht.abweichung_max_mm < 0.1, f"{bericht.abweichung_max_mm:.4f} mm")
pruefe("alle drei Elemente im Schnitt wiedergefunden",
       len(bericht.elemente) == 3 and all(e.punkte > 100 for e in bericht.elemente),
       f"{[e.punkte for e in bericht.elemente]} Punkte")
sehnenfehler = max(e.sehnenfehler_mm for e in bericht.elemente)
pruefe("gemessene Sehnen treffen die vorgegebenen", sehnenfehler < 0.2,
       f"groesster Fehler {sehnenfehler:.3f} mm")
pruefe("gemessene Spalte treffen die vorgegebenen",
       bericht.spaltfehler_max_mm < 0.2,
       "soll " + ", ".join(f"{s:.2f}" for s in bericht.spalte_soll_mm)
       + " / ist " + ", ".join(f"{s:.2f}" for s in bericht.spalte_ist_mm))

print("\n-- Fehlerfall: erst versetzt, dann skaliert")

# Der klassische Makro-Fehler. Das Modell sieht richtig aus, nur sind alle
# Abstaende mitskaliert - hier nachgestellt, indem die Versaetze mit dem
# Sehnenverhaeltnis multipliziert werden.
faktor = 0.75
falsch = schreibe_koerper(
    sollkonturen_aus(ordner, versatz_faktor=lambda n: faktor),
    arbeit / "versatz.step")
bericht_v = abgleich.vergleiche(ordner, falsch)
pruefe("mitskalierter Versatz faellt auf", not bericht_v.bestanden)
pruefe("der Hinweis nennt die vertauschte Reihenfolge",
       any("versetzt und dann skaliert" in m for m in bericht_v.meldungen),
       next((m for m in bericht_v.meldungen if "Spalt" in m), "keine Meldung"))

print("\n-- Fehlerfall: falscher Winkel")

schief = schreibe_koerper(
    sollkonturen_aus(ordner, dreh_zugabe=lambda n: 2.0 if n == 2 else 0.0),
    arbeit / "winkel.step")
bericht_w = abgleich.vergleiche(ordner, schief)
pruefe("zwei Grad zu viel am zweiten Element faellt auf", not bericht_w.bestanden)
pruefe("die Meldung zeigt auf Element 2",
       any(m.startswith("Element 2") for m in bericht_w.meldungen),
       "; ".join(bericht_w.meldungen[:2]))

print("\n-- Fehlerfall: falsche Groesse")

zu_gross = schreibe_koerper(
    sollkonturen_aus(ordner, sehne_faktor=lambda n: 1.03 if n == 1 else 1.0),
    arbeit / "groesse.step")
bericht_g = abgleich.vergleiche(ordner, zu_gross)
pruefe("drei Prozent zu grosses Hauptelement faellt auf", not bericht_g.bestanden)
pruefe("die Sehne wird als falsch gemeldet",
       any("falsch skaliert" in m for m in bericht_g.meldungen),
       "; ".join(m for m in bericht_g.meldungen if "Sehne" in m)[:90])

print("\n-- Fehlerfall: ein Element fehlt")

ohne = schreibe_koerper(sollkonturen_aus(ordner)[:2], arbeit / "fehlt.step")
bericht_f = abgleich.vergleiche(ordner, ohne)
pruefe("fehlendes drittes Element faellt auf", not bericht_f.bestanden)
pruefe("die Meldung nennt Element 3",
       any("Element 3" in m for m in bericht_f.meldungen),
       "; ".join(bericht_f.meldungen[:2])[:100])

print("\n-- Fehlerfall: Delle in der Kontur")

# Nur ein kleines Stueck der Oberseite eingedrueckt - Sehne, Lage und Spalte
# bleiben richtig. Das faengt nur die punktweise Messung.
dellig = sollkonturen_aus(ordner)
k = dellig[0].copy()
stelle = slice(len(k) // 4, len(k) // 4 + 6)
k[stelle, 1] += 0.8
dellig[0] = k
bericht_d = abgleich.vergleiche(ordner, schreibe_koerper(dellig, arbeit / "delle.step"))
pruefe("eine Delle von 0,8 mm faellt auf", not bericht_d.bestanden,
       f"gemessen {bericht_d.elemente[0].abweichung_max_mm:.3f} mm")
pruefe("Sehne und Spalte bleiben dabei unauffaellig",
       bericht_d.spaltfehler_max_mm < 0.3
       and max(e.sehnenfehler_mm for e in bericht_d.elemente) < 0.5,
       "die Delle wird nicht mit einem Skalierfehler verwechselt")

print("\n-- Flache STEP ohne Spannweite")

# Der allgemeine Export rechnet im Bauraum, die Uebergabedateien in der Nase
# des Hauptelements. Fuer den Vergleich wird er auf dasselbe System geschoben.
verschoben = [dataclasses.replace(
    p, contour=p.contour - ursprung, camber=p.camber - ursprung,
    leading_edge=p.leading_edge - ursprung,
    trailing_edge=p.trailing_edge - ursprung) for p in placed]
export.export_all(verschoben, space, arbeit / "flachexport", inverted=True,
                  main_index=main_index, span_mm=0.0)
flach_step = arbeit / "flachexport" / "anordnung.stp"
wolke = abgleich.lies_step(flach_step)
pruefe("flache STEP aus dem eigenen Export ist lesbar", len(wolke) > 500,
       f"{len(wolke)} Punkte")
bericht_e = abgleich.vergleiche(ordner, flach_step)
pruefe("der eigene Export haelt den Abgleich ein", bericht_e.bestanden,
       "; ".join(bericht_e.meldungen)[:120] if bericht_e.meldungen
       else f"groesste Abweichung {bericht_e.abweichung_max_mm:.4f} mm")

print("\n-- Bericht")

geschrieben = abgleich.schreibe_bericht(bericht, ordner)
pruefe("abgleich.txt und abgleich.json geschrieben",
       all(p.exists() for p in geschrieben))
text = (ordner / "abgleich.txt").read_text(encoding="utf-8")
pruefe("der Text nennt das Ergebnis in einem Wort",
       "BESTANDEN" in text, text.strip().splitlines()[-1][:70])
daten = json.loads((ordner / "abgleich.json").read_text(encoding="utf-8"))
pruefe("JSON enthaelt Elemente, Spalte und Urteil",
       daten["bestanden"] and len(daten["elemente"]) == 3
       and len(daten["spalte_soll_mm"]) == 2)

text_v = abgleich.als_text(bericht_v)
pruefe("ein durchgefallener Bericht sagt es auch so",
       "NICHT BESTANDEN" in text_v)

print("\n-- Robustheit")

try:
    abgleich.vergleiche(ordner, arbeit / "gibtsnicht.step")
    fehlt_gemeldet = False
except abgleich.AbgleichFehler:
    fehlt_gemeldet = True
pruefe("fehlende STEP gibt eine verstaendliche Meldung", fehlt_gemeldet)

kaputt = arbeit / "kaputt.step"
kaputt.write_text("das ist keine STEP-Datei\n", encoding="ascii")
try:
    abgleich.lies_step(kaputt)
    kaputt_gemeldet = False
except abgleich.AbgleichFehler:
    kaputt_gemeldet = True
pruefe("unlesbare STEP gibt eine verstaendliche Meldung", kaputt_gemeldet)

leer = arbeit / "leer"
leer.mkdir()
(leer / "uebersicht.txt").write_text("anzahl_elemente = 2\n", encoding="ascii")
try:
    abgleich.sollkonturen(leer)
    punkte_gemeldet = False
except abgleich.AbgleichFehler as f:
    punkte_gemeldet = "Punktdatei fehlt" in str(f)
pruefe("fehlende Punktdatei wird beim Namen genannt", punkte_gemeldet)

# ----------------------------------------------------------------------
print("\n-- Echte Faelle aus der Mini-Studie 13.11.2026")
# Drei Kandidaten, deren STEP in Ordnung war, die der Abgleich aber als
# "Sollkontur fehlt im CAD" verworfen hat: Der Schnitt mit Approximation
# lieferte bei einem Element nur die stumpfe Hinterkante.
import shutil as _shutil  # noqa: E402
from fse_aero import kern  # noqa: E402
daten = Path(__file__).resolve().parent / "pruefung_daten" / "abgleich_2026-11-13"
for quelle in sorted(daten.iterdir()):
    ordner = arbeit / ("studie_" + quelle.name)
    _shutil.copytree(quelle, ordner)
    step = kern.geometrie_aus_ordner(ordner)
    b = abgleich.vergleiche(ordner, step)
    pruefe(f"{quelle.name}: alle Elemente im Schnitt gefunden, Abgleich bestanden",
           not b.meldungen and all(e.luecke_max_mm < 0.2 for e in b.elemente),
           "; ".join(b.meldungen[:2]))

# ----------------------------------------------------------------------
print("\n" + "=" * 62)
bestanden = sum(ergebnisse)
print(f"{bestanden} von {len(ergebnisse)} Pruefungen bestanden")
print(f"Arbeitsordner: {arbeit}")
sys.exit(0 if bestanden == len(ergebnisse) else 1)
