"""
Zahlenprobe fuer die ganze Kette - Python, CAD, Abgleich, Simulation, zurueck.

Die einzelnen Glieder sind anderswo geprueft. Hier geht es um das, was keine
Einzelpruefung zeigt: ob die Kette als Ganzes laeuft, ob eine falsch gebaute
Geometrie unterwegs aussortiert wird und ob der Algorithmus danach trotzdem
weiterkommt.

An der Stelle von SolidWorks und Star-CCM+ stehen dabei zwei Platzhalter:

    Ersatz-CAD   liest die Uebergabedateien genauso, wie das Makro es tun
                 soll, baut daraus mit OpenCascade einen Koerper und legt
                 geometrie.step ab. Ein Kandidat wird absichtlich falsch
                 gebaut - versetzt vor dem Skalieren.

    Ersatz-Sim   wuerfelt eine Zahl und schreibt ERGEBNIS.txt.

Gefahren wird ueber tools/schleife.sh, also ueber dasselbe Treiberskript,
das spaeter auf dem Rechenknoten laeuft. Damit ist auch die Verdrahtung
geprueft und nicht nur die Python-Seite.

Geprueft wird:
  * die Schleife laeuft ueber zwei Generationen durch
  * jeder Kandidat bekommt einen Abgleichsbericht
  * ein richtig gebauter Kandidat besteht
  * der absichtlich falsch gebaute wird aussortiert
  * er wird VOR der Simulation aussortiert
  * der Grund steht in ERGEBNIS.txt und in lauf.json
  * die naechste Generation entsteht trotzdem

Aufruf:  python tools/pruefe_kette.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import solidworks  # noqa: E402

BESTANDEN = "  [ok]  "
DURCHGEFALLEN = "  [!!]  "
ergebnisse = []


def pruefe(beschreibung, bedingung, zusatz=""):
    ergebnisse.append(bool(bedingung))
    marke = BESTANDEN if bedingung else DURCHGEFALLEN
    print(f"{marke}{beschreibung}{('  ' + zusatz) if zusatz else ''}")
    return bool(bedingung)


# ----------------------------------------------------------------------
# Das Ersatz-CAD. Es tut genau das, was das Makro tun soll - nur eben in
# Python, damit es sich hier ohne SolidWorks pruefen laesst.
# ----------------------------------------------------------------------

ERSATZ_CAD = '''
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, r"{wurzel}")
from fse_aero import abgleich, solidworks

ordner = Path(sys.argv[1])
# Der Kandidat mit dieser Nummer wird absichtlich falsch gebaut.
falsch = "{falsch}" in ordner.name

werte = abgleich.lies_parameter(solidworks.finde_uebersicht(ordner))
anzahl = int(float(werte["anzahl_elemente"]))
konturen = []
for n in range(1, anzahl + 1):
    roh = np.loadtxt(ordner / werte[f"element_{{n}}_datei"], usecols=(0, 1))
    sehne = float(werte[f"element_{{n}}_sehne_mm"])
    drehung = float(werte[f"element_{{n}}_drehung_grad"])
    versatz = np.array([float(werte[f"element_{{n}}_versatz_x_mm"]),
                        float(werte[f"element_{{n}}_versatz_y_mm"])])
    if falsch:
        # Der klassische Fehler: erst versetzt, dann skaliert. Die Spalte
        # schrumpfen mit, der Fluegel sieht trotzdem richtig aus.
        versatz = versatz * 0.6
    k = abgleich._drehen(roh * sehne, drehung) + versatz
    konturen.append(np.vstack([k, k[:1]]))

# Seit 11.11.2026: Die Nase des Hauptelements - sein vorderster Punkt -
# liegt im Ursprung (0, 0, 0). Auf die Hoehe ueber der Strasse stellt erst
# Star-CCM+ den Fluegel (nase_ueber_strasse_mm). Ein CAD, das ihn woanders
# hinlegt, faellt beim Abgleich durch.
haupt = int(float(werte.get("hauptelement", "1"))) - 1
vorne = konturen[haupt]
schub = -vorne[int(np.argmin(vorne[:, 0]))]
konturen = [k + schub for k in konturen]

from OCP.BRep import BRep_Builder
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge,
                                BRepBuilderAPI_MakeFace,
                                BRepBuilderAPI_MakeWire)
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopoDS import TopoDS_Compound
from OCP.gp import gp_Pnt, gp_Vec

builder = BRep_Builder()
verbund = TopoDS_Compound()
builder.MakeCompound(verbund)
for kontur in konturen:
    punkte = kontur[:-1]
    draht = BRepBuilderAPI_MakeWire()
    for a, b in zip(punkte, np.vstack([punkte[1:], punkte[:1]])):
        if np.linalg.norm(b - a) < 1e-9:
            continue
        draht.Add(BRepBuilderAPI_MakeEdge(
            gp_Pnt(float(a[0]), float(a[1]), 0.0),
            gp_Pnt(float(b[0]), float(b[1]), 0.0)).Edge())
    flaeche = BRepBuilderAPI_MakeFace(draht.Wire()).Face()
    builder.Add(verbund, BRepPrimAPI_MakePrism(
        flaeche, gp_Vec(0.0, 0.0, 250.0)).Shape())

schreiber = STEPControl_Writer()
schreiber.Transfer(verbund, STEPControl_AsIs)
schreiber.Write(str(ordner / "geometrie.step"))
print("[ersatz-cad] geometrie.step geschrieben")
'''

CAD_HAKEN = """#!/usr/bin/env bash
set -euo pipefail
ORDNER="${1:?}"
python "CAD_PY" "$ORDNER" >/dev/null 2>&1
[[ -f "$ORDNER/geometrie.step" ]]
"""

# Die Ersatz-Simulation vermerkt, dass sie gelaufen ist. Daran laesst sich
# hinterher ablesen, ob der aussortierte Kandidat wirklich VOR der
# Simulation herausgefallen ist - genau darum geht es bei der Reihenfolge.
CFD_HAKEN = """#!/usr/bin/env bash
set -euo pipefail
ORDNER="${1:?}"
[[ -f "$ORDNER/geometrie.step" ]] || exit 1
date -Iseconds > "$ORDNER/SIM_GELAUFEN"
NUMMER=$(basename "$ORDNER" | tr -dc '0-9')
printf 'status = ok\\nabtrieb = %s.%s\\nwiderstand = 0.4%s\\n' \\
    "$((2 + NUMMER % 3))" "$((NUMMER * 7 % 100))" "$((NUMMER % 9))" \\
    > "$ORDNER/ERGEBNIS.txt"
"""


# ----------------------------------------------------------------------
print("\nDie ganze Kette")
print("=" * 62)

arbeit_py = Path(tempfile.mkdtemp(prefix="fse_kette_py_"))
lauf_py = arbeit_py / "probe"

print("\n-- Die ganze Kette in Python, ohne Bash und ohne CAD")
print("   (CAD ueber den eingebauten Kern, Bewertung ueber das Panelverfahren)")

# Dieser Teil laeuft auf jedem Rechner - auch dort, wo es kein Bash gibt.
# Geprueft wird damit dasselbe wie unten, nur ueber den Python-Treiber:
# Export, Geometrie, Abgleich, Bewertung, naechste Generation.
vorgang_py = subprocess.run(
    [sys.executable, str(WURZEL / "tools" / "schleife.py"), str(lauf_py),
     "--cad", "python", "--cfd", "panel",
     "--elemente", "1", "--population", "4", "--generationen", "3"],
    cwd=WURZEL, capture_output=True, text=True, timeout=1800)

pruefe("der Python-Treiber faehrt die Schleife durch",
       vorgang_py.returncode == 0,
       (vorgang_py.stderr or vorgang_py.stdout).strip().splitlines()[-1][:90]
       if vorgang_py.returncode else "")

zustand_py = json.loads((lauf_py / "lauf.json").read_text(encoding="utf-8"))
verlauf = zustand_py.get("verlauf", [])
pruefe("er kommt ueber alle drei Generationen", len(verlauf) >= 3,
       f"{len(verlauf)} Generationen im Verlauf")
pruefe("kein Kandidat ist unterwegs verlorengegangen",
       all(g.get("gescheitert", 0) == 0 for g in verlauf),
       ", ".join(f"Gen {i+1}: {g.get('bewertet')} bewertet"
                 for i, g in enumerate(verlauf)))

steps = sorted((lauf_py).glob("gen_*/kandidat_*/geometrie.step"))
berichte_py = sorted((lauf_py).glob("gen_*/kandidat_*/abgleich.json"))
# Seit 13.11.2026 bekommt die unveraenderte Elite keine neue STEP: Ihr
# Ergebnis wird aus der Vorgeneration uebernommen (uebernommen_von).
kandidaten_py = sorted(lauf_py.glob("gen_*/kandidat_*"))
uebernommen = [k for k in kandidaten_py
               if "uebernommen_von" in (k / "ERGEBNIS.txt").read_text(encoding="utf-8")]
pruefe("jeder Kandidat bekam eine STEP und einen Abgleich - ausser der uebernommenen Elite",
       len(kandidaten_py) >= 12 and len(berichte_py) == len(steps)
       and len(steps) + len(uebernommen) == len(kandidaten_py) and uebernommen,
       f"{len(steps)} STEP-Dateien, {len(berichte_py)} Berichte, "
       f"{len(uebernommen)} uebernommen, {len(kandidaten_py)} Kandidaten")
pruefe("alle Abgleiche bestanden",
       all(json.loads(b.read_text(encoding="utf-8"))["bestanden"]
           for b in berichte_py))

# Der eigentliche Punkt: Wird der Algorithmus besser? Ein Lauf, der nur
# durchlaeuft, aber nichts findet, waere eine teure Maschine im Leerlauf.
beste = [g["bester"] for g in verlauf]
mittel = [g["mittel"] for g in verlauf]
pruefe("der beste Kandidat wird ueber die Generationen nicht schlechter",
       all(b >= beste[0] - 1e-9 for b in beste),
       " -> ".join(f"{b:.4f}" for b in beste))
pruefe("das Mittel der Population steigt",
       mittel[-1] > mittel[0],
       " -> ".join(f"{m:.4f}" for m in mittel))

ergebnis_datei = next(iter(sorted((lauf_py).glob("gen_001/kandidat_01/ERGEBNIS.txt"))), None)
pruefe("die Bewertung sagt dazu, womit sie gerechnet hat",
       ergebnis_datei is not None
       and "panelverfahren" in ergebnis_datei.read_text(encoding="utf-8"),
       "reibungsfrei - das darf niemand mit einer CFD-Zahl verwechseln")

shutil.rmtree(arbeit_py, ignore_errors=True)

# Das Original-Treiberskript ist ein Bash-Skript. Auf dem Rechenknoten ist
# das selbstverstaendlich, auf einem Windows-Arbeitsplatz nicht. Ohne Bash
# wird der Rest uebersprungen - geprueft ist die Kette oben ja bereits.
# Unter Windows wird der Teil immer ausgelassen: Dort findet sich oft ein
# "bash", das nur der Starter fuer das Linux-Subsystem (WSL) ist - ohne
# eingerichtetes Linux laeuft damit gar nichts.
if sys.platform == "win32" or shutil.which("bash") is None:
    print()
    print("  Der Rest wird uebersprungen: kein brauchbares bash auf diesem Rechner.")
    print()
    print("  tools/schleife.sh ist das Treiberskript fuer den Rechenknoten,")
    print("  und das ist Bash. Die Kette selbst ist oben schon geprueft -")
    print("  ueber tools/schleife.py, der dasselbe in Python tut.")
    print()
    print("=" * 62)
    bestanden = sum(ergebnisse)
    print(f"{bestanden} von {len(ergebnisse)} Pruefungen bestanden")
    print("Uebersprungen - der Bash-Treiber braucht bash")
    sys.exit(0 if bestanden == len(ergebnisse) else 1)

arbeit = Path(tempfile.mkdtemp(prefix="fse_kette_"))
haken = arbeit / "haken"
haken.mkdir()
lauf = arbeit / "lauf"

FALSCHER = "kandidat_02"

cad_py = arbeit / "ersatz_cad.py"
cad_py.write_text(ERSATZ_CAD.format(wurzel=WURZEL, falsch=FALSCHER), encoding="utf-8")
(haken / "cad.sh").write_text(CAD_HAKEN.replace("CAD_PY", str(cad_py)), encoding="utf-8")
(haken / "cfd.sh").write_text(CFD_HAKEN, encoding="utf-8")
(haken / "cad.sh").chmod(0o755)
(haken / "cfd.sh").chmod(0o755)

umgebung = dict(os.environ)
umgebung.update({"HAKEN": str(haken), "WARTE_SEKUNDEN": "1",
                 "PYTHONPATH": str(WURZEL)})

print("\n-- Zwei Generationen durchfahren")
print("   (baut je Kandidat eine STEP und misst sie nach - das dauert)")

# Die Grenzen stehen hier ausdruecklich, obwohl es Vorgaben gibt. Diese
# Pruefung baut einen Kandidaten absichtlich falsch und sieht nach, ob der
# Abgleich genau DEN Fehler meldet. Haengt sie an den Vorgaben, aendert
# sich ihr Ergebnis, sobald jemand die Suchgrenzen weiter oder enger
# stellt - und der naechste Jahrgang sucht den Fehler in der Kette statt
# in der Konfiguration.
GRENZEN = ["--sehne-min", "80", "--sehne-max", "600",
           "--verhaeltnis-min", "15", "--verhaeltnis-max", "120",
           "--winkel-min", "-5", "--winkel-max", "45",
           "--overlap-min", "0", "--overlap-max", "40",
           "--spalt-min", "3", "--spalt-max", "20"]

vorgang = subprocess.run(
    ["bash", str(WURZEL / "tools" / "schleife.sh"), str(lauf),
     "--elemente", "2", "--population", "4", "--generationen", "2"] + GRENZEN,
    cwd=WURZEL, env=umgebung, capture_output=True, text=True, timeout=1800)

pruefe("die Schleife lief ohne Abbruch durch", vorgang.returncode == 0,
       (vorgang.stderr or vorgang.stdout).strip().splitlines()[-1][:90]
       if vorgang.returncode else "")

zustand = json.loads((lauf / "lauf.json").read_text(encoding="utf-8"))
generationen = sorted(p for p in lauf.glob("gen_*") if p.is_dir())
pruefe("der Lauf ist bei der zweiten Generation angekommen",
       zustand["generation"] >= 2, f"Generation {zustand['generation']}")
pruefe("es gibt einen Ordner je Generation", len(generationen) >= 2,
       ", ".join(p.name for p in generationen))

print("\n-- Der Abgleich hat jeden Kandidaten angefasst")

gen0 = generationen[0]
kandidaten = sorted(p for p in gen0.glob("kandidat_*") if p.is_dir())
mit_step = [k for k in kandidaten if (k / "geometrie.step").exists()]
pruefe("jeder gebaute Kandidat hat einen Abgleichsbericht",
       all((k / "abgleich.txt").exists() for k in mit_step),
       f"{len(mit_step)} von {len(kandidaten)} Kandidaten gebaut")

berichte = {k.name: json.loads((k / "abgleich.json").read_text(encoding="utf-8"))
            for k in mit_step if (k / "abgleich.json").exists()}
gute = {n: b for n, b in berichte.items() if n != FALSCHER}
pruefe("die richtig gebauten Kandidaten bestehen alle",
       bool(gute) and all(b["bestanden"] for b in gute.values()),
       "groesste Abweichung "
       + f"{max(b['abweichung_max_mm'] for b in gute.values()):.3f} mm"
       if gute else "keiner gebaut")

print("\n-- Der falsch gebaute Kandidat")

schlecht = berichte.get(FALSCHER)
pruefe(f"{FALSCHER} wurde ueberhaupt gebaut", schlecht is not None)
if schlecht:
    pruefe("er faellt beim Abgleich durch", not schlecht["bestanden"])
    pruefe("gemeldet wird der Spalt, nicht die Form",
           any("Spalt" in m for m in schlecht["meldungen"]),
           next((m for m in schlecht["meldungen"] if "Spalt" in m), "")[:88])
    pruefe("und der Hinweis auf die vertauschte Reihenfolge steht dabei",
           any("versetzt und dann skaliert" in m for m in schlecht["meldungen"]))

    # Der Kern der Sache: aussortiert, BEVOR die Simulation lief.
    pruefe("die Simulation wurde fuer ihn gar nicht erst gestartet",
           not (gen0 / FALSCHER / "SIM_GELAUFEN").exists(),
           "das ist der Sinn der Reihenfolge - Stunden Rechenzeit gespart")
    andere = [k for k in mit_step if k.name != FALSCHER]
    pruefe("fuer die anderen lief sie dagegen",
           all((k / "SIM_GELAUFEN").exists() for k in andere),
           f"{sum((k / 'SIM_GELAUFEN').exists() for k in andere)} von {len(andere)}")

    ergebnis = (gen0 / FALSCHER / "ERGEBNIS.txt").read_text(encoding="utf-8")
    pruefe("ERGEBNIS.txt nennt den Grund", "status = fehler" in ergebnis
           and "CAD weicht" in ergebnis, ergebnis.strip().splitlines()[-1][:88])

    # Und der Algorithmus hat ihn als gescheitert verbucht statt zu warten.
    verlauf = zustand.get("verlauf", [])
    erste = verlauf[0] if verlauf else {}
    pruefe("der Algorithmus verbucht genau einen Ausfall in Generation 1",
           erste.get("gescheitert") == 1,
           f"bewertet {erste.get('bewertet')}, gescheitert {erste.get('gescheitert')}")

print("\n-- Trotzdem weiter")

gen1 = sorted(p for p in generationen[1].glob("kandidat_*") if p.is_dir())
pruefe("die zweite Generation wurde vollstaendig erzeugt", len(gen1) >= 3,
       f"{len(gen1)} Kandidaten")
pruefe("sie enthaelt wieder Punktdatei und Uebersicht",
       all((k / "profil_1.txt").exists()
           and solidworks.finde_uebersicht(k).name.startswith("gen_")
           for k in gen1),
       solidworks.finde_uebersicht(gen1[0]).name)

protokoll = (lauf / "schleife.log").read_text(encoding="utf-8")
pruefe("das Protokoll haelt den Abgleich als eigenen Schritt fest",
       "Abgleich" in protokoll)
pruefe("und nennt den aussortierten Kandidaten beim Namen",
       "weicht ab" in protokoll,
       next((z.strip() for z in protokoll.splitlines() if "weicht ab" in z),
            "")[-88:])

print("\n-- Dieselbe Kette, aber ohne CAD")

# Der zweite Durchlauf nimmt den echten Haken aus dem Projekt - den, der die
# STEP in Python baut. Damit ist nicht mehr ein Platzhalter geprueft, sondern
# der Weg, den die Schleife auf dem Rechenknoten tatsaechlich geht.
lauf2 = arbeit / "lauf_ohne_cad"
haken2 = arbeit / "haken_ohne_cad"
haken2.mkdir()
shutil.copy(WURZEL / "tools" / "haken" / "cad_python.sh", haken2 / "cad.sh")
(haken2 / "cfd.sh").write_text(CFD_HAKEN, encoding="utf-8")
(haken2 / "cad.sh").chmod(0o755)
(haken2 / "cfd.sh").chmod(0o755)

umgebung2 = dict(umgebung)
umgebung2["HAKEN"] = str(haken2)
vorgang2 = subprocess.run(
    ["bash", str(WURZEL / "tools" / "schleife.sh"), str(lauf2),
     "--elemente", "1", "--population", "4", "--generationen", "2"],
    cwd=WURZEL, env=umgebung2, capture_output=True, text=True, timeout=1800)

pruefe("die Schleife laeuft auch ohne jedes CAD durch",
       vorgang2.returncode == 0,
       (vorgang2.stderr or vorgang2.stdout).strip().splitlines()[-1][:90]
       if vorgang2.returncode else "")

gen_ohne = sorted(p for p in lauf2.glob("gen_*") if p.is_dir())
kandidaten2 = [k for g in gen_ohne for k in sorted(g.glob("kandidat_*"))
               if (k / "geometrie.step").exists()]
pruefe("jeder Kandidat hat eine STEP bekommen", len(kandidaten2) >= 6,
       f"{len(kandidaten2)} STEP-Dateien in {len(gen_ohne)} Generationen")

berichte2 = [json.loads((k / "abgleich.json").read_text(encoding="utf-8"))
             for k in kandidaten2 if (k / "abgleich.json").exists()]
pruefe("alle bestehen den Abgleich",
       bool(berichte2) and all(b["bestanden"] for b in berichte2),
       f"groesste Abweichung ueber alle: "
       f"{max(b['abweichung_max_mm'] for b in berichte2):.3f} mm")
pruefe("die STEP enthaelt eine echte Spline, keinen Polygonzug",
       all("B_SPLINE_CURVE" in (k / "geometrie.step").read_text(
           encoding="ascii", errors="replace") for k in kandidaten2[:3]))

groessen = [(k / "geometrie.step").stat().st_size for k in kandidaten2]
pruefe("die Dateien bleiben klein", max(groessen) < 200_000,
       f"{min(groessen) // 1024} bis {max(groessen) // 1024} kB - "
       "ein Polygonzug aus 199 Geraden waere ein Vielfaches davon")

# ----------------------------------------------------------------------
print("\n" + "=" * 62)
bestanden = sum(ergebnisse)
print(f"{bestanden} von {len(ergebnisse)} Pruefungen bestanden")
if bestanden == len(ergebnisse):
    shutil.rmtree(arbeit, ignore_errors=True)
else:
    print(f"Arbeitsordner bleibt stehen: {arbeit}")
sys.exit(0 if bestanden == len(ergebnisse) else 1)
