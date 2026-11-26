"""
Zahlenprobe fuer das Star-CCM+-Makro (tools/makros/FseFall.java) - ohne Star-CCM+.

Was hier geprueft wird - und was nicht
--------------------------------------
Star-CCM+ steht nicht auf jedem Rechner, und eine Lizenz fuer eine Pruefung
zu belegen waere Verschwendung. Deshalb laeuft das Makro hier gegen eine
Attrappe (tools/makros/pruefung/attrappe/): kleine Ersatzklassen mit
denselben Befehlsnamen wie Star-CCM+, die so tun, als wuerde importiert,
vernetzt und gerechnet.

Nachgebildet ist die LEERE Basis-Simulation des Teams (seit 11.11.2026):
kein Profil, Operation "Transform" mit Verschiebung "Translate", Region
"Fluid_Master", Netz-Regel "Airfoil".

Damit laesst sich pruefen, was das MAKRO tut:
  * es ist gueltiges Java 8 (die Sprachstufe, die jede Star-CCM+-Version kann)
  * es haengt das Profil als "Airfoil_Master" in "Subtract" - ein altes
    Profil aus Handarbeit erst umhaengen, DANN loeschen
  * es stellt das Profil auf die Hoehe aus der Uebersicht
    (nase_ueber_strasse_mm -> Translate y) und misst danach nach, ob der
    tiefste Punkt auf dem Bodenabstand liegt
  * es ordnet das Profil dem Rand und der Netz-Regel "Airfoil" zu und
    vernetzt danach noch einmal
  * es loescht die alte Loesung, bevor es rechnet
  * es mittelt Cl und Cd richtig und dreht das Vorzeichen fuer den Abtrieb um
  * es erkennt flatternde Stroemung, Einheitenfehler, fehlende Raender,
    eine Transform-Operation, die das Profil nicht erfasst
  * es schreibt in JEDEM Fall eine ERGEBNIS.txt, die das Python-Werkzeug lesen
    kann - und nie eine halb geschriebene
  * fall.sim auf Wunsch, auch im Fehlerfall; die Basis-Sim nie

Was hier NICHT geprueft werden kann: ob es die Befehle in eurer
Star-CCM+-Version genau so gibt. Das prueft NetBeans mit den echten
Star-CCM+-Bibliotheken (siehe Anleitung "Makro einrichten"), und am Ende der
erste echte Lauf.

Ohne Java-Compiler (javac) wird diese Pruefung uebersprungen.

Aufruf:  python tools/pruefe_makro.py
"""

import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

MAKRO = WURZEL / "tools" / "makros" / "FseFall.java"
PRUEFUNG = WURZEL / "tools" / "makros" / "pruefung"

BESTANDEN = "  [ok]  "
DURCHGEFALLEN = "  [!!]  "
ergebnisse = []


def pruefe(beschreibung, bedingung, zusatz=""):
    ergebnisse.append(bool(bedingung))
    marke = BESTANDEN if bedingung else DURCHGEFALLEN
    print(f"{marke}{beschreibung}" + (f"  {zusatz}" if zusatz else ""))
    return bool(bedingung)


print("Star-CCM+-Makro gegen die Attrappe")
print("=" * 62)

def finde_jdk():
    """javac und java suchen - erst im PATH, unter Windows dann in den
    ueblichen Installationsordnern. NetBeans und Star-CCM+ bringen ein JDK
    mit, tragen es aber nicht in den PATH ein."""
    javac, java = shutil.which("javac"), shutil.which("java")
    if javac and java:
        return javac, java
    if sys.platform != "win32":
        return None, None
    import glob
    import os
    muster = []
    if os.environ.get("JAVA_HOME"):
        muster.append(os.path.join(os.environ["JAVA_HOME"], "bin", "javac.exe"))
    for basis in {os.environ.get("ProgramFiles", r"C:\Program Files"),
                  os.environ.get("ProgramW6432", r"C:\Program Files")}:
        for unter in ("Java\\*", "Eclipse Adoptium\\*", "Microsoft\\jdk-*",
                      "Zulu\\*", "Amazon Corretto\\*", "BellSoft\\*",
                      "NetBeans*\\jdk", "Apache NetBeans*\\jdk"):
            muster.append(os.path.join(basis, unter, "bin", "javac.exe"))
        muster.append(os.path.join(basis, "Siemens", "*", "STAR-CCM+*", "jdk",
                                   "**", "bin", "javac.exe"))
    treffer = []
    for m in muster:
        treffer += glob.glob(m, recursive=True)
    for kandidat in sorted(set(treffer), reverse=True):
        neben = os.path.join(os.path.dirname(kandidat), "java.exe")
        if os.path.exists(neben):
            return kandidat, neben
    return None, None


javac, java = finde_jdk()
if javac is None or java is None:
    print("Kein Java-Compiler (javac) gefunden - mit NetBeans kommt einer mit.")
    print("Uebersprungen")
    sys.exit(0)

from fse_aero import config, kern, parametrization, schleife, solidworks, wing  # noqa: E402

arbeit = Path(tempfile.mkdtemp(prefix="fse_makro_"))
bau = arbeit / "bau"
bau.mkdir()

# ----------------------------------------------------------------------
print("\n-- Uebersetzen")

quellen = [str(p) for p in sorted((PRUEFUNG / "attrappe").rglob("*.java"))]
quellen += [str(MAKRO), str(PRUEFUNG / "PruefeFseFall.java")]
print(f"  Java-Compiler: {javac}")
lauf = subprocess.run([javac, "--release", "8", "-encoding", "UTF-8",
                       "-Xlint:-options", "-d", str(bau)] + quellen,
                      capture_output=True, text=True, errors="replace")
if lauf.returncode != 0 and "release" in (lauf.stderr or "").lower():
    # Sehr neue JDKs koennen irgendwann nicht mehr fuer Java 8 uebersetzen.
    # Dann die naechste Stufe - die Attrappe braucht nichts Neueres.
    lauf = subprocess.run([javac, "--release", "11", "-encoding", "UTF-8",
                           "-Xlint:-options", "-d", str(bau)] + quellen,
                          capture_output=True, text=True, errors="replace")
meldung = [z for z in (lauf.stderr or "").splitlines()
           if z.strip() and "JAVA_TOOL_OPTIONS" not in z and "warning" not in z]
if not pruefe("FseFall.java ist gueltiges Java 8", lauf.returncode == 0,
              (meldung[0][:100] if meldung else "")):
    print("\n".join(meldung[:20]))
    sys.exit(1)

# ----------------------------------------------------------------------
# Ein echter Kandidatenordner, gebaut vom Werkzeug selbst - drei Elemente,
# Nase im Ursprung, tiefster Punkt 45 mm ueber der Strasse. Jedes Szenario
# bekommt eine frische Kopie.
from fse_aero import abgleich  # noqa: E402

cfg = config.load(WURZEL / "config" / "default.yaml")
dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
raum = wing.BuildSpace(depth_mm=580.0, floor_mm=45.0, height_mm=305.0)
elemente, haupt = wing.default_wing(dna, count=3, space=raum, inverted=True)
platziert = wing.assemble(dna, elemente, True, haupt)
vorlage = arbeit / "vorlage"
solidworks.export_solidworks(platziert, vorlage, main_index=haupt, inverted=True,
                             generation=3, kandidat=7, bodenabstand_mm=45.0)
kern.geometrie_aus_ordner(vorlage)
werte_vorlage = abgleich.lies_parameter(solidworks.finde_uebersicht(vorlage))
NASE = float(werte_vorlage["nase_ueber_strasse_mm"])
DURCHHANG = NASE - 45.0
print(f"  Vorlage: Nase {NASE:.2f} mm ueber der Strasse, tiefster Punkt "
      f"{DURCHHANG:.2f} mm darunter")


def fall(szenario, vorbereiten=None, mit_ordner=True, speichern=False, zusatz=(), name=None):
    """Makro gegen die Attrappe laufen lassen. Rueckgabe: (Ordner, Ausgabe, Werte)."""
    ordner = arbeit / ((name or szenario) + ("_speichern" if speichern else ""))
    shutil.copytree(vorlage, ordner)
    if vorbereiten:
        vorbereiten(ordner)
    aufruf = [java, "-cp", str(bau), f"-Dszenario={szenario}",
              f"-Ddurchhang_mm={DURCHHANG:.6f}", *zusatz]
    if mit_ordner:
        aufruf.append(f"-Dfse.fall={ordner}")
    if speichern:
        aufruf.append("-Dfse.speichern=1")
    aufruf.append("PruefeFseFall")
    lauf = subprocess.run(aufruf, capture_output=True, text=True,
                          errors="replace", timeout=120)
    ausgabe = lauf.stdout
    werte = {}
    datei = ordner / "ERGEBNIS.txt"
    if datei.exists():
        werte = schleife.lies_ergebnis(datei)
    return ordner, ausgabe, werte


def abschnitt(ausgabe, kopf):
    """Alle eingerueckten Zeilen unter einer Ueberschrift, bis zur naechsten."""
    zeilen = ausgabe.splitlines()
    if kopf not in zeilen:
        return []
    rest = []
    for z in zeilen[zeilen.index(kopf) + 1:]:
        if not z.startswith("  "):
            break
        rest.append(z.strip())
    return rest


def stellen(aufrufe, anfang):
    return [i for i, a in enumerate(aufrufe) if a.startswith(anfang)]


def stelle(aufrufe, anfang):
    s = stellen(aufrufe, anfang)
    return s[0] if s else -1


def grund(werte):
    return str(werte.get("grund", ""))[:100]


# ----------------------------------------------------------------------
print("\n-- Der Normalfall: leere Basis, ein Teil")

ordner, ausgabe, werte = fall("ok")
pruefe("ERGEBNIS.txt sagt status = ok", werte.get("status") == "ok",
       str(werte.get("status")) + (" - " + grund(werte) if werte.get("grund") else ""))
pruefe("der Abtrieb ist positiv und gleich -Cl", abs(float(werte.get("abtrieb", 0)) - 1.2) < 0.01
       and abs(float(werte.get("abtrieb", 0)) + float(werte.get("cl", 0))) < 1e-9,
       f"abtrieb = {werte.get('abtrieb')}, cl = {werte.get('cl')}")
pruefe("der Widerstand ist Cd", abs(float(werte.get("widerstand", 0)) - 0.085) < 0.001,
       f"widerstand = {werte.get('widerstand')}")
pruefe("gemittelt ueber die letzten 200 Schritte", werte.get("gemittelt_ueber") == 200,
       f"gemittelt_ueber = {werte.get('gemittelt_ueber')}")
pruefe("[V20] Makro-Version und Maximum Steps 4000 stehen in der Datei, Basis bleibt unberuehrt",
       werte.get("makro_version") == "V25" and werte.get("max_schritte") == 4000,
       f"makro_version {werte.get('makro_version')!r}, max_schritte {werte.get('max_schritte')!r}")
pruefe("konvergiert = ja, Abbruch standardabweichung",
       werte.get("konvergiert") == "ja" and werte.get("abbruch") == "standardabweichung")
pruefe("Generation und Kandidat stehen in der Datei",
       werte.get("generation") == 3 and werte.get("kandidat") == 7)
pruefe("y+ und Cp min stehen in der Datei",
       "yplus_max" in werte and "cp_min" in werte,
       f"yplus_max = {werte.get('yplus_max')}, cp_min = {werte.get('cp_min')}")
ziel = schleife.rechne_ziel("abtrieb - 0.46 * widerstand", werte) if werte.get("status") == "ok" else 0
pruefe("die Zielgroesse des Teams laesst sich daraus rechnen",
       abs(ziel - (1.2 - 0.46 * 0.085)) < 0.01, f"abtrieb - 0.46 * widerstand = {ziel:.4f}")
pruefe("keine halb geschriebene Datei bleibt liegen",
       not (ordner / "ERGEBNIS.txt.tmp").exists())
pruefe("der Verlauf von Cl und Cd liegt als CSV im Ordner",
       (ordner / "verlauf_cl.csv").exists() and (ordner / "verlauf_cd.csv").exists())
bilder = sorted(str(q.relative_to(ordner / "Bilder")).replace("\\", "/")
                for q in (ordner / "Bilder").rglob("*") if q.is_file() and "Netzdetails" not in str(q) and "Residuen" not in str(q))
pruefe("[V22] von jeder Szene zwei Bilder in Bilder/<Szene>/AoA_+0.0 (nah und Nachlauf), keine bild_*.png mehr",
       len(bilder) == 4 and sum("/nah." in n for n in bilder) == 2
       and sum("/nachlauf." in n for n in bilder) == 2 and not list(ordner.glob("bild_*.png"))
       and any(n.startswith("Netz/AoA_+0.0/") for n in bilder), ", ".join(bilder))

aufrufe = abschnitt(ausgabe, "AUFRUFE")
teile = abschnitt(ausgabe, "TEILE")

translate = [a for a in aufrufe if a.startswith("translate")]
pruefe("die Verschiebung steht auf der Nasenhoehe aus der Uebersicht",
       translate == [f"translate (5.0000, {NASE / 1000.0:.4f}, 0.0000)"],
       "; ".join(translate) + f" (Nase {NASE:.2f} mm)")
pruefe("x und z der Verschiebung bleiben, wie sie in der Basis-Sim stehen",
       bool(translate) and translate[0].startswith("translate (5.0000,") and translate[0].endswith("0.0000)"))
pruefe("nachgemessen: tiefster Punkt 45 mm ueber der Strasse",
       abs(float(werte.get("tiefster_punkt_mm", 0)) - 45.0) < 0.05,
       f"tiefster_punkt_mm = {werte.get('tiefster_punkt_mm')}")
pruefe("Bodenabstand und Nasenhoehe stehen zur Kontrolle in ERGEBNIS.txt",
       abs(float(werte.get("bodenabstand_mm", 0)) - 45.0) < 1e-6
       and abs(float(werte.get("nase_ueber_strasse_mm", 0)) - NASE) < 1e-3)

reihe = ["import", "subtract_eingaenge", "translate", "vernetzen", "rand_flaechen",
         "report_anlegen", "loesung_loeschen", "initialisieren", "rechnen"]
st = [stelle(aufrufe, s) for s in reihe]
pruefe("die Schritte kommen in der richtigen Reihenfolge",
       -1 not in st and st == sorted(st), " < ".join(reihe))
v = stellen(aufrufe, "vernetzen")
z = stellen(aufrufe, "rand_flaechen") + stellen(aufrufe, "regel Airfoil")
pruefe("nach dem Zuordnen wird noch einmal vernetzt (die Netz-Regel wirkt aufs Netz)",
       len(v) == 2 and z and max(z) < v[-1] < stelle(aufrufe, "report_anlegen"),
       f"{len(v)}x vernetzt")
pruefe("die Messungen (Hoehe, Bildausschnitt) werden danach wieder entfernt",
       stellen(aufrufe, "report_anlegen") and
       len(stellen(aufrufe, "report_anlegen")) == len(stellen(aufrufe, "report_entfernen FSE Profilmass")),
       f"{len(stellen(aufrufe, 'report_anlegen'))} angelegt")
bilder_auf = [a for a in aufrufe if a.startswith(("bild nah.", "bild nachlauf."))]
pruefe("Bilder in hoher Aufloesung: 3840 x 2160 (nah) und 3840 x 1280 (Nachlauf)",
       len(bilder_auf) == 4 and all(a.endswith("3840x2160") for a in bilder_auf if " nah." in a)
       and all(a.endswith("3840x1280") for a in bilder_auf if " nachlauf." in a), "; ".join(bilder_auf))
# Profil der Attrappe: x 5,0 bis 5,4 m (L = 0,4 m), y 0,045 bis 0,105 m.
# nah: x 4,94 .. 5,54 m, y -0,012 .. 0,205 m -> Breite 0,60 m bei 16:9 -> halbe Hoehe 0,16875
# Nachlauf: x 4,84 .. 6,60 m -> Breite 1,76 m bei 3:1 -> halbe Hoehe 0,29333
kamera = [a for a in aufrufe if a.startswith("kamera ")]
pruefe("Kamera: Blick von vorn, parallel, Ausschnitt um das Profil (nah) bzw. bis weit dahinter",
       any(a.endswith("massstab 0.1688") for a in kamera)
       and any(a.endswith("massstab 0.2933") for a in kamera)
       and any("ziel [5.24, " in a for a in kamera) and any("oben [0.0, 1.0, 0.0]" in a for a in kamera)
       and any(a.endswith(" parallel") for a in kamera),
       "; ".join(k for k in kamera if "massstab" in k or "ziel" in k)[:220])
pruefe("die Basis-Simulation wird nicht gespeichert",
       stelle(aufrufe, "speichern") == -1, "jeder Kandidat beginnt mit derselben Datei")
pruefe("das Profil haengt am Rand Airfoil (sonst waere Cl = 0)",
       "rand_flaechen [Airfoil_Master.Airfoil]" in aufrufe,
       "; ".join(a for a in aufrufe if a.startswith("rand")))
pruefe("die Netz-Regel Airfoil zeigt aufs Profil, Windtunnel bleibt unberuehrt",
       "regel Airfoil [Airfoil_Master.Airfoil]" in aufrufe
       and not any(a.startswith("regel Windtunnel") for a in aufrufe),
       "; ".join(a for a in aufrufe if a.startswith("regel")))
pruefe("danach gibt es genau einen Part 'Airfoil_Master' mit einer Flaeche 'Airfoil'",
       sum(1 for x in teile if x.startswith("Airfoil_Master")) == 1
       and "Airfoil_Master [Airfoil]" in teile, "; ".join(teile))
pruefe("Luftblock und Verfeinerungen sind unberuehrt",
       "Farfield [Inlet, Outlet, Top, Groud, Front, Back]" in teile
       and "Refinement_1 [Body 1]" in teile and "Refinement_2 [Body 1]" in teile)
pruefe("die Bezugswerte der Basis-Sim stehen in ERGEBNIS.txt (16 m/s, 1,225 kg/m^3, 1 m^2)",
       abs(float(werte.get("v_ref_m_s", 0)) - 16.0) < 1e-9
       and abs(float(werte.get("rho_ref_kg_m3", 0)) - 1.225) < 1e-9
       and abs(float(werte.get("a_ref_m2", 0)) - 1.0) < 1e-9 and "Basis geprueft" in ausgabe,
       f"v {werte.get('v_ref_m_s')}, rho {werte.get('rho_ref_kg_m3')}, A {werte.get('a_ref_m2')}")

# ----------------------------------------------------------------------
print("\n-- Mehrere Parts aus einem Import")

ordner, ausgabe, werte = fall("mehrteilig")
teile = abschnitt(ausgabe, "TEILE")
aufrufe = abschnitt(ausgabe, "AUFRUFE")
pruefe("drei importierte Parts werden alle verarbeitet", werte.get("status") == "ok", grund(werte))
pruefe("alle drei haengen an Subtract",
       any(a.startswith("subtract_eingaenge [Farfield, geometrie 1, geometrie 2, geometrie 3]")
           for a in aufrufe))
pruefe("alle drei Profilflaechen haengen am Rand Airfoil",
       "rand_flaechen [Airfoil_Master.Airfoil, Airfoil_Master 2.Airfoil, Airfoil_Master 3.Airfoil]"
       in aufrufe, "; ".join(a for a in aufrufe if a.startswith("rand")))
pruefe("sie heissen Airfoil_Master, Airfoil_Master 2, Airfoil_Master 3",
       all(any(x.startswith(n + " [") for x in teile)
           for n in ("Airfoil_Master", "Airfoil_Master 2", "Airfoil_Master 3")), "; ".join(teile))

# ----------------------------------------------------------------------
print("\n-- Ein Profil aus Handarbeit liegt schon in der Basis-Sim")

ordner, ausgabe, werte = fall("platzhalter")
aufrufe = abschnitt(ausgabe, "AUFRUFE")
teile = abschnitt(ausgabe, "TEILE")
pruefe("es wird ersetzt, der Kandidat rechnet normal", werte.get("status") == "ok", grund(werte))
pruefe("erst aus Subtract nehmen, DANN loeschen, dann erst den Namen vergeben",
       0 <= stelle(aufrufe, "subtract_eingaenge") < stelle(aufrufe, "loeschen Airfoil_Master")
       < stelle(aufrufe, "umbenennen geometrie -> Airfoil_Master"),
       "sonst haette Subtract kurz ein geloeschtes Teil oder es gaebe zwei Airfoil_Master")
pruefe("danach gibt es nur noch EIN Airfoil_Master",
       sum(1 for x in teile if x.startswith("Airfoil_Master")) == 1, "; ".join(teile))

# ----------------------------------------------------------------------
print("\n-- Wenn die Hoehe nicht stimmen kann")

ordner, ausgabe, werte = fall("abfrage_falsch")
pruefe("erfasst die Transform-Operation das Profil nicht, wird abgebrochen statt gerechnet",
       werte.get("status") == "fehler" and "7/12" in grund(werte)
       and "tiefster Punkt" in grund(werte) and "rechnen" not in abschnitt(ausgabe, "AUFRUFE"),
       grund(werte))
ordner, ausgabe, werte = fall("ohne_transform")
pruefe("fehlt die Operation Transform, sagt das Makro es beim Namen",
       werte.get("status") == "fehler" and "5/12" in grund(werte) and "Transform" in grund(werte),
       grund(werte))
ordner, ausgabe, werte = fall(
    "ohne_nasenhoehe",
    vorbereiten=lambda o: [f.write_text("".join(
        z for z in f.read_text(encoding="ascii").splitlines(keepends=True)
        if not z.startswith("nase_ueber_strasse_mm")), encoding="ascii")
        for f in [solidworks.finde_uebersicht(o)]])
pruefe("ein Ordner ohne nase_ueber_strasse_mm wird abgelehnt (altes Werkzeug)",
       werte.get("status") == "fehler" and "1/12" in grund(werte)
       and "nase_ueber_strasse_mm" in grund(werte), grund(werte))

# ----------------------------------------------------------------------
print("\n-- Region")

ordner, ausgabe, werte = fall("region_fluid")
pruefe("heisst die einzige Region anders (z. B. 'Fluid'), wird sie genommen",
       werte.get("status") == "ok", grund(werte))
ordner, ausgabe, werte = fall("region_unklar")
pruefe("bei mehreren Regionen ohne 'Fluid_Master' nennt das Makro sie",
       werte.get("status") == "fehler" and "Fluid_Master" in str(werte.get("grund"))
       and "Fluid_A" in str(werte.get("grund")), str(werte.get("grund"))[:160])

# ----------------------------------------------------------------------
print("\n-- fall.sim zum Ansehen")

ordner, ausgabe, werte = fall("ok", speichern=True)
pruefe("mit FSE_SIM_SPEICHERN=1 liegt fall.sim im Ordner (Erfolg)",
       werte.get("status") == "ok" and "speichern fall.sim" in abschnitt(ausgabe, "AUFRUFE"))
ordner, ausgabe, werte = fall("einheit", speichern=True)
pruefe("auch wenn es schiefgeht - gerade dann will man das Netz sehen",
       werte.get("status") == "fehler" and "speichern fall.sim" in abschnitt(ausgabe, "AUFRUFE"),
       grund(werte))

# ----------------------------------------------------------------------
print("\n-- Wenn die Rechnung nicht sauber endet")

ordner, ausgabe, werte = fall("notbremse")
pruefe("Notbremse bei 3000 Schritten, aber ruhig: status ok, konvergiert = nein",
       werte.get("status") == "ok" and werte.get("konvergiert") == "nein"
       and werte.get("abbruch") == "maximum_steps",
       f"status {werte.get('status')}, konvergiert {werte.get('konvergiert')}, "
       f"abbruch {werte.get('abbruch')}")
pruefe("[V20] an Maximum Steps gemittelt ueber die letzten 1000 Iterationen",
       werte.get("gemittelt_ueber") == 1000, f"gemittelt_ueber = {werte.get('gemittelt_ueber')}")
ordner, ausgabe, werte = fall("luecken")
pruefe("[V20] Export mit Luecken: gemittelt je Iteration (200), Mittelwert stimmt",
       werte.get("status") == "ok" and werte.get("gemittelt_ueber") == 200
       and abs(float(werte.get("abtrieb", 0)) - 1.2) < 0.01,
       f"status {werte.get('status')}, gemittelt_ueber {werte.get('gemittelt_ueber')}, "
       f"abtrieb {werte.get('abtrieb')}")
print("\n-- Abloesung erkennen (Rueckstroemung an der Wand)")
shutil.rmtree(arbeit / "ok", ignore_errors=True)
ordner, ausgabe, werte = fall("ok")
aufrufe = abschnitt(ausgabe, "AUFRUFE")
pruefe("Rueckstroemung gemessen: Formel mit $$WallShearStress[0], Wert in ERGEBNIS.txt",
       abs(float(werte.get("rueckstroemung", "nan")) - 0.03) < 1e-9
       and any("feldfunktion ($$WallShearStress[0] < 0) ? 1 : 0" in z for z in aufrufe),
       f"rueckstroemung {werte.get('rueckstroemung')!r}")
pruefe("Hilfs-Feldfunktion und Report danach wieder entfernt",
       any(z.startswith("feldfunktion_entfernen FSE Rueckstroemung") for z in aufrufe)
       and any(z.startswith("report_entfernen FSE Rueckstroemung") for z in aufrufe),
       "; ".join(z for z in aufrufe if "entfernen" in z))
ordner, ausgabe, werte = fall("abgeloest")
pruefe("abgeloester Fluegel: hoher Anteil (0.28), Kandidat trotzdem ok",
       werte.get("status") == "ok" and abs(float(werte.get("rueckstroemung", "nan")) - 0.28) < 1e-9, str(werte.get("rueckstroemung")))
ordner, ausgabe, werte = fall("rueck_kaputt")
pruefe("Messung scheitert: Kandidat bleibt ok, nur der Wert fehlt",
       werte.get("status") == "ok" and "rueckstroemung" not in werte
       and "Rueckstroemung nicht messbar" in ausgabe, grund(werte))

ordner, ausgabe, werte = fall("flattern")
pruefe("flatternde Stroemung: Rueckstroemung steht trotzdem in ERGEBNIS.txt",
       "rueckstroemung" in werte, str(sorted(werte)))
pruefe("flatternde Stroemung: status ok, stationaer = nein, Warnung im Log (seit 13.11.)",
       werte.get("status") == "ok" and werte.get("stationaer") == "nein"
       and werte.get("konvergiert") == "nein" and "WARNUNG Stroemung nicht zur Ruhe" in ausgabe,
       f"status {werte.get('status')}, stationaer {werte.get('stationaer')}")
pruefe("... und legt trotzdem die Bilder ab (zur Fehlersuche)",
       len(list(ordner.glob("bild_*_nah.png"))) > 0 or "bild " in ausgabe, ausgabe[-300:])
ordner, ausgabe, werte = fall("einheit")
pruefe("ein 1000-fach zu grosses Cl faellt als Einheitenfehler auf",
       werte.get("status") == "fehler" and "Einheiten" in grund(werte), grund(werte))

# ----------------------------------------------------------------------
print("\n-- Wenn in der Basis-Simulation etwas nicht stimmt")

ordner, ausgabe, werte = fall("rand_fehlt")
pruefe("ein fehlender Rand nach dem Vernetzen wird beim Namen genannt",
       werte.get("status") == "fehler" and "Ground" in str(werte.get("grund"))
       and "6/12" in grund(werte), grund(werte))
ordner, ausgabe, werte = fall("report_fehlt")
pruefe("ein fehlender Report nennt den Schritt und den Report",
       werte.get("status") == "fehler" and "10/12" in grund(werte)
       and "Cp Min" in grund(werte), grund(werte))


def basis_falsch(szenario, beschreibung, *woerter):
    """Fehler in der Basis-Sim: Abbruch in Schritt 1, vor Import und Vernetzen."""
    ordner, ausgabe, werte = fall(szenario)
    text = str(werte.get("grund", ""))
    aufrufe = abschnitt(ausgabe, "AUFRUFE")
    pruefe(beschreibung, werte.get("status") == "fehler" and "1/12" in text
           and all(w in text for w in woerter) and stelle(aufrufe, "import") == -1, text[:160])


ordner, ausgabe, werte = fall("cd_teile")
pruefe("Cd misst die Raender des Luftkastens mit (Basis 11./12.11.): wird auf den Profilrand gesetzt",
       werte.get("status") == "ok" and "Report Cd korrigiert" in ausgabe
       and "Ground" in ausgabe and "Parts setzen: Airfoil" in abschnitt(ausgabe, "AUFRUFE"),
       grund(werte))
basis_falsch("bezug_15", "Cl, Cd, Cp mit 15 m/s, Inlet mit 16 m/s (wie in der alten Basis)",
             "Inlet", "16.000", "15.000", "13.8 %")
for szenario, alt, setzen in (("cp_15", "15.000 m/s", "setze 16.0 m/s"),
                              ("cp_dichte", "1.1842 kg/m^3", "setze 1.225 kg/m^3")):
    ordner, ausgabe, werte = fall(szenario)
    aufrufe = abschnitt(ausgabe, "AUFRUFE")
    pruefe(f"Pressure Coefficient falsch ({alt}): wird auf die Werte von Cl gesetzt, Rechnung laeuft",
           werte.get("status") == "ok" and "Pressure Coefficient angeglichen" in ausgabe
           and alt in ausgabe and setzen in aufrufe, grund(werte))
shutil.rmtree(arbeit / "ok", ignore_errors=True)
ordner, ausgabe, werte = fall("ok")
pruefe("stimmt Pressure Coefficient schon, wird nichts gesetzt",
       werte.get("status") == "ok" and "angeglichen" not in ausgabe
       and "setze" not in abschnitt(ausgabe, "AUFRUFE"))
basis_falsch("cl_richtung", "Cl zeigt nach unten: Abtrieb = -Cl stimmte nicht mehr",
             "Richtung", "Cl")
ordner, ausgabe, werte = fall("sammelpart")
teile = abschnitt(ausgabe, "TEILE")
pruefe("STEP mit 4 Koerpern als Sammel-Part (wie Star-CCM+ beim Slat-Fluegel): Elemente nach oben, "
       "jedes ein Airfoil_Master",
       werte.get("status") == "ok" and "aufgeloest: 4 Element(e)" in ausgabe
       and sum(1 for z in teile if z.startswith("Airfoil_Master")) == 4
       and not any(z.startswith("geometrie") for z in teile), grund(werte) + " | " + "; ".join(teile)[:200])

ordner, ausgabe, werte = fall("aoa")
pruefe("zweiter Vernetzungspfad (AOA_1): nur die Netz-Regel am Subtract-Ergebnis bekommt das Profil",
       werte.get("status") == "ok" and "und 1 Netz-Regel(n)" in ausgabe, grund(werte))

ordner, ausgabe, werte = fall("inlet_tabelle")
pruefe("steht am Inlet keine feste Zahl, wird nur ein Hinweis geschrieben",
       werte.get("status") == "ok" and "keine feste Geschwindigkeit" in ausgabe, grund(werte))

ordner, ausgabe, werte = fall("bild_kaputt")
pruefe("ohne Bilder ist der Kandidat trotzdem bewertet",
       werte.get("status") == "ok" and "nicht moeglich" in ausgabe)

# ----------------------------------------------------------------------
print("\n-- Wenn der Kandidatenordner nicht stimmt")

ordner, ausgabe, werte = fall("ohne_step",
                              vorbereiten=lambda o: (o / "geometrie.step").unlink())
pruefe("fehlende geometrie.step wird gemeldet, ERGEBNIS.txt trotzdem geschrieben",
       werte.get("status") == "fehler" and "geometrie.step fehlt" in grund(werte), grund(werte))
ordner, ausgabe, werte = fall(
    "altes_ergebnis",
    vorbereiten=lambda o: (o / "ERGEBNIS.txt").write_text("status = ok\nabtrieb = 99\n"))
pruefe("eine alte ERGEBNIS.txt wird ersetzt, nicht weiterverwendet",
       werte.get("status") == "ok" and abs(float(werte.get("abtrieb", 99)) - 1.2) < 0.01,
       f"abtrieb = {werte.get('abtrieb')}")
ordner, ausgabe, werte = fall("ohne_fall", mit_ordner=False)
pruefe("ohne FSE_FALL tut das Makro nichts und sagt warum",
       not (ordner / "ERGEBNIS.txt").exists() and "FSE_FALL ist nicht gesetzt" in ausgabe)

# ----------------------------------------------------------------------
print("\n-- Anstellwinkel-Sweep: Konfigurationen in den Ketten der Basis (AOA_1, AOA_2)")

# Diese Pruefungen laufen mit der Hoehenregel "tiefster_punkt" (jede Kette
# wird nach dem Drehen wieder auf 45 mm geschoben) - sie prueft auch das
# Verschieben. Die Vorgabe "nase" (reine Drehung) wird weiter unten geprueft.
SWEEP = schleife.Laufkonfiguration(sweep_winkel=[2, -1, 0], bodenabstand_mm=45.0,
                                   sweep_hoehe="tiefster_punkt")
SWEEP_ZEILEN = schleife.sweep_fuer_uebersicht(platziert, SWEEP, haupt, NASE)
SW = {z.split("=")[0].strip(): z.split("=")[1].strip()
      for z in SWEEP_ZEILEN if "=" in z and not z.startswith("#")}
SW_NASE = [float(x) for x in SW["sweep_nase_mm"].split()]       # Winkel -1, 0, 2
# Ketten: AOA_1 = -1 Grad, AOA_2 = +2 Grad. Durchhang der Kopie unter ihre
# Nase so, dass der tiefste Punkt auf 45 mm landet, wenn das Makro richtig schiebt.
DURCHHANG_KETTEN = f"{SW_NASE[0] - 45.0:.6f} {SW_NASE[2] - 45.0:.6f}"


def sweep_eintragen(zeilen):
    def vorbereiten(ordner):
        u = solidworks.finde_uebersicht(ordner)
        u.write_text(u.read_text(encoding="utf-8").rstrip("\n") + "\n" + "\n".join(zeilen) + "\n",
                     encoding="utf-8")
    return vorbereiten


ordner, ausgabe, werte = fall("sweep", sweep_eintragen(SWEEP_ZEILEN),
                              zusatz=[f"-Ddurchhang_ketten_mm={DURCHHANG_KETTEN}"])
aufrufe = abschnitt(ausgabe, "AUFRUFE")
pruefe("status = ok, drei Konfigurationen", werte.get("status") == "ok"
       and werte.get("sweep_konfigurationen") == 3, grund(werte))
pruefe("Konfiguration 2 (0 Grad) = Master-Kette, Abtrieb 1,2",
       werte.get("konfig_2_winkel_grad") == 0 and abs(werte.get("konfig_2_abtrieb", 0) - 1.2) < 0.01)
pruefe("Konfiguration 1 (-1 Grad) aus AOA_1, 3 (+2 Grad) aus AOA_2",
       werte.get("konfig_1_status") == "ok" and abs(werte.get("konfig_1_abtrieb", 0) - 1.1) < 0.01
       and werte.get("konfig_3_status") == "ok" and abs(werte.get("konfig_3_abtrieb", 0) - 1.35) < 0.01,
       f"{werte.get('konfig_1_abtrieb')} / {werte.get('konfig_3_abtrieb')} "
       f"{werte.get('konfig_1_grund', '')}{werte.get('konfig_3_grund', '')}")
pruefe("y+ je Kette: AOA_1 aus 'YPlus Max copy', AOA_2 aus 'YPlus Max_AOA_2'",
       werte.get("konfig_1_yplus_max") == 1.1 and werte.get("konfig_3_yplus_max") == 1.3)
pruefe("Cp min und Rueckstroemung je Kette", "konfig_1_cp_min" in werte
       and "konfig_3_rueckstroemung" in werte)
pruefe("Drehung um z je Kette: -1 und +2 Grad, Achse z",
       "winkel[Transform_AOA_1] -1.0 deg" in aufrufe and "winkel[Transform_AOA_2] 2.0 deg" in aufrufe
       and "achse[Transform_AOA_1] (0.0000, 0.0000, 1.0000)" in aufrufe)
pruefe("Drehpunkt = Nase der Master-Kette (5 m, Nasenhoehe)",
       f"drehpunkt[Transform_AOA_1] (5.0000, {NASE / 1000:.4f}, 0.0000)" in aufrufe,
       str([a for a in aufrufe if a.startswith("drehpunkt")][:1]))
dy1 = (SW_NASE[0] - NASE) / 1000
pruefe("Verschiebung je Kette = Aenderung der Nasenhoehe",
       f"verschiebung[Transform_AOA_1] (0.0000, {dy1:.4f}, 0.0000)" in aufrufe,
       str([a for a in aufrufe if a.startswith("verschiebung")][:1]))
pruefe("Subtract_AOA_1 = Farfield + nur die gedrehten Kopien (nicht das Master-Profil)",
       any(a.startswith("eingaenge[Subtract_AOA_1] [Farfield, Airfoil_Master_Transform_AOA_1")
           and "Airfoil_Master," not in a and "Refinement" not in a for a in aufrufe),
       str([a for a in aufrufe if a.startswith("eingaenge[Subtract_AOA_1]")][:1])[:160])
pruefe("Hoehe je Kette nachgemessen", "tiefster Punkt" in ausgabe and "AOA_2) : tiefster" not in ausgabe
       and werte.get("konfig_3_tiefster_punkt_mm") is not None
       and abs(float(werte.get("konfig_3_tiefster_punkt_mm", 0)) - 45.0) < 0.5)
pruefe("Verlauf je Kette als CSV", (ordner / "verlauf_cl_AOA_1.csv").exists()
       and (ordner / "verlauf_cd_AOA_2.csv").exists())
rep = schleife.sweep_auswerten(werte)
pruefe("Python waehlt +2 Grad (hoechster Abtrieb) als repraesentativ",
       rep.get("repraesentant_winkel_grad") == 2.0 and abs(rep.get("abtrieb") - 1.35) < 0.01,
       schleife.kernwerte_text(rep))

ordner, ausgabe, werte = fall("sweep", sweep_eintragen(SWEEP_ZEILEN), name="sweep_falsch_hoch",
                              zusatz=["-Ddurchhang_ketten_mm=5 5"])
pruefe("Kopie auf falscher Hoehe -> Fehler, nennt die Kette",
       werte.get("status") == "fehler" and "Transform_AOA_1" in str(werte.get("grund")), grund(werte))
ordner, ausgabe, werte = fall("sweep_zu_wenig", sweep_eintragen(SWEEP_ZEILEN),
                              zusatz=[f"-Ddurchhang_ketten_mm={DURCHHANG_KETTEN}"])
pruefe("zu wenig Ketten in der Basis -> Fehler, nennt was fehlt",
       werte.get("status") == "fehler" and "Transform_AOA_2" in str(werte.get("grund"))
       and "Fluid_AOA_2" in str(werte.get("grund")), grund(werte))
ordner, ausgabe, werte = fall("sweep_ohne_neue_teile", sweep_eintragen(SWEEP_ZEILEN),
                              zusatz=[f"-Ddurchhang_ketten_mm={DURCHHANG_KETTEN}"])
pruefe("Ketten-Transform ohne 'neue Teile' -> Fehler (wuerde das Master-Profil drehen)",
       werte.get("status") == "fehler" and "Create New Output" in str(werte.get("grund")), grund(werte))
ohne0 = [z.replace("sweep_winkel_grad = -1 0 2", "sweep_winkel_grad = -1 1 2") for z in SWEEP_ZEILEN]
ordner, ausgabe, werte = fall("sweep", sweep_eintragen(ohne0), name="sweep_ohne_0",
                              zusatz=[f"-Ddurchhang_ketten_mm={DURCHHANG_KETTEN}"])
pruefe("Sweep ohne 0 Grad -> Fehler", werte.get("status") == "fehler"
       and "ohne 0 Grad" in str(werte.get("grund")), grund(werte))
ordner, ausgabe, werte = fall("sweep", name="sweep_basis_ohne_sweep")
pruefe("Basis mit Ketten, Kandidat ohne Sweep: rechnet wie bisher, keine konfig_*",
       werte.get("status") == "ok" and "sweep_konfigurationen" not in werte, grund(werte))

# ----------------------------------------------------------------------
print("\n-- Sweep mit der Vorgabe: reine Drehung um die Nase (Marco, 15.11.2026)")

SWEEP_N = schleife.Laufkonfiguration(sweep_winkel=[2, -1, 0], bodenabstand_mm=45.0)
pruefe("die Vorgabe fuer die Hoehe je Winkel ist 'nase'", SWEEP_N.sweep_hoehe == "nase")
ZEILEN_N = schleife.sweep_fuer_uebersicht(platziert, SWEEP_N, haupt, NASE)
SWN = {z.split("=")[0].strip(): z.split("=")[1].strip()
       for z in ZEILEN_N if "=" in z and not z.startswith("#")}
N_NASE = [float(x) for x in SWN["sweep_nase_mm"].split()]        # Winkel -1, 0, 2
N_TIEF = [float(x) for x in SWN["sweep_tiefster_mm"].split()]
pruefe("Uebersicht: die Nase steht bei jedem Winkel gleich hoch, der tiefste Punkt wandert",
       all(abs(h - NASE) < 1e-3 for h in N_NASE) and abs(N_TIEF[1] - 45.0) < 1e-6
       and abs(N_TIEF[0] - 45.0) > 0.05 and abs(N_TIEF[2] - 45.0) > 0.05,
       f"Nase {N_NASE}, tiefster {N_TIEF}")
# Durchhang der Kopie unter ihre Nase so, wie ihn die Geometrie nach reiner Drehung hat.
DURCHHANG_N = f"{NASE - N_TIEF[0]:.6f} {NASE - N_TIEF[2]:.6f}"
ordner, ausgabe, werte = fall("sweep", sweep_eintragen(ZEILEN_N), name="sweep_nase",
                              zusatz=[f"-Ddurchhang_ketten_mm={DURCHHANG_N}"])
aufrufe = abschnitt(ausgabe, "AUFRUFE")
pruefe("status = ok, drei Konfigurationen", werte.get("status") == "ok"
       and werte.get("sweep_konfigurationen") == 3, grund(werte))
pruefe("keine Kette wird verschoben - nur gedreht",
       "verschiebung[Transform_AOA_1] (0.0000, 0.0000, 0.0000)" in aufrufe
       and "verschiebung[Transform_AOA_2] (0.0000, 0.0000, 0.0000)" in aufrufe,
       str([a for a in aufrufe if a.startswith("verschiebung")]))
pruefe("gedreht wird um die Nase der Master-Kette",
       f"drehpunkt[Transform_AOA_2] (5.0000, {NASE / 1000:.4f}, 0.0000)" in aufrufe
       and "winkel[Transform_AOA_2] 2.0 deg" in aufrufe,
       str([a for a in aufrufe if a.startswith("drehpunkt")]))
pruefe("nachgemessen wird gegen den tiefsten Punkt, den die reine Drehung ergibt",
       abs(float(werte.get("konfig_1_tiefster_punkt_mm", 0)) - N_TIEF[0]) < 0.05
       and abs(float(werte.get("konfig_3_tiefster_punkt_mm", 0)) - N_TIEF[2]) < 0.05,
       f"{werte.get('konfig_1_tiefster_punkt_mm')} / {werte.get('konfig_3_tiefster_punkt_mm')} "
       f"(soll {N_TIEF[0]:.2f} / {N_TIEF[2]:.2f})")
ordner, ausgabe, werte = fall("sweep", sweep_eintragen(ZEILEN_N), name="sweep_nase_falsch",
                              zusatz=["-Ddurchhang_ketten_mm=5 5"])
pruefe("steht eine Kopie nicht dort, wo die reine Drehung sie hinstellt -> Fehler",
       werte.get("status") == "fehler" and "Transform_AOA_" in str(werte.get("grund")), grund(werte))

# ----------------------------------------------------------------------
print("\n-- Die neue Basis-Sim: Namen mit _Master (2D_Basis_Frontfluegel_v1, 15.11.2026)")

V1 = ["-Dbasis=v1"]
ordner, ausgabe, werte = fall("ok", name="v1_ok", zusatz=V1)
aufrufe = abschnitt(ausgabe, "AUFRUFE")
pruefe("neue Basis wird erkannt, status = ok",
       werte.get("status") == "ok" and "neuen Namen erkannt (Subtract_Master, Transform_Master, "
       "Cl_Master, Cd_Master, YPlusMax_Master, CpMin_Master)" in ausgabe, grund(werte))
pruefe("dieselben Zahlen wie auf der alten Basis: Abtrieb 1,2, Widerstand 0,085, y+, Cp min",
       abs(float(werte.get("abtrieb", 0)) - 1.2) < 0.01
       and abs(float(werte.get("widerstand", 0)) - 0.085) < 0.001
       and werte.get("yplus_max") == 0.93 and werte.get("cp_min") == -4.2,
       f"{werte.get('abtrieb')} / {werte.get('widerstand')} / {werte.get('yplus_max')} / {werte.get('cp_min')}")
pruefe("in ERGEBNIS.txt steht, welche Namen galten", werte.get("basis_namen") == "master",
       str(werte.get("basis_namen")))
st = [stelle(aufrufe, s) for s in reihe]
pruefe("dieselben Schritte in derselben Reihenfolge", -1 not in st and st == sorted(st),
       " < ".join(reihe))
pruefe("das Profil haengt in Subtract_Master, die Hoehe steht in Transform_Master",
       [a for a in aufrufe if a.startswith("translate")]
       == [f"translate (5.0000, {NASE / 1000.0:.4f}, 0.0000)"]
       and abs(float(werte.get("tiefster_punkt_mm", 0)) - 45.0) < 0.05,
       f"tiefster_punkt_mm = {werte.get('tiefster_punkt_mm')}")
ordner, ausgabe, werte = fall("ok", name="alt_ok")
pruefe("die alte Basis rechnet weiter wie bisher (alte Namen)",
       werte.get("status") == "ok" and "alten Namen (Subtract, Transform, Cl, Cd)" in ausgabe
       and werte.get("basis_namen") == "alt", grund(werte))
ordner, ausgabe, werte = fall("cd_teile", name="v1_cd_teile", zusatz=V1)
pruefe("neue Basis: ein falsch eingestellter Cd_Master wird genauso korrigiert",
       werte.get("status") == "ok" and "Report Cd_Master korrigiert" in ausgabe, grund(werte))
ordner, ausgabe, werte = fall("report_fehlt", name="v1_report_fehlt", zusatz=V1)
pruefe("neue Basis: ein fehlender Report wird mit dem neuen Namen genannt",
       werte.get("status") == "fehler" and "CpMin_Master" in grund(werte), grund(werte))
ordner, ausgabe, werte = fall("ohne_transform", name="v1_ohne_transform", zusatz=V1)
pruefe("neue Basis: fehlt Transform_Master, sagt der Fehler genau das",
       werte.get("status") == "fehler" and "Transform_Master" in str(werte.get("grund")),
       grund(werte))

# ----------------------------------------------------------------------
print("\n-- V18 Stufe 1: die Master-Kette je Winkel kopieren (neue Basis, nur vorbereiten)")


block = abschnitt


# Winkel -1, 0, +2 Grad -> Ketten AOA_01, AOA_02, AOA_03 (auch 0 Grad ist eine Kopie).
DURCHHANG_V18 = " ".join(f"{NASE - t:.6f}" for t in N_TIEF)
V18 = ["-Dbasis=v1", "-Dfse.vorbereiten=1", f"-Ddurchhang_ketten_mm={DURCHHANG_V18}"]
ordner, ausgabe, werte = fall("ok", sweep_eintragen(ZEILEN_N), name="v18", zusatz=V18)
aufrufe = block(ausgabe, "AUFRUFE")
draht = block(ausgabe, "VERDRAHTUNG")
teile = block(ausgabe, "TEILE")
pruefe("status = vorbereitet, drei Ketten angelegt",
       werte.get("status") == "vorbereitet" and werte.get("ketten_angelegt") == 3, grund(werte))
pruefe("es wird NICHT gerechnet, aber gespeichert",
       "rechnen" not in aufrufe and "initialisieren" not in aufrufe and "speichern fall.sim" in aufrufe)
pruefe("jeder Winkel bekommt eine Kopie - auch 0 Grad (AOA_02); die Vorlage bleibt",
       all(f"operation_kopieren {art} {name}_AOA_{k:02d}" in aufrufe for k in (1, 2, 3)
           for art, name in (("TransformPartsOperation", "Transform"), ("OffsetPartsOperation", "Offset"),
                             ("SubtractPartsOperation", "Subtract"), ("PrepareFor2dOperation", "Badge"),
                             ("AutoMeshOperation2d", "Mesh")))
       and any(z.startswith("op Transform_Master ") for z in draht)
       and werte.get("konfig_2_kette") == "AOA_02" and werte.get("konfig_2_winkel_grad") == 0)
pruefe("kopiert wird vor dem Import, verdrahtet nach dem Vernetzen",
       stelle(aufrufe, "operation_kopieren") < stelle(aufrufe, "import") < stelle(aufrufe, "vernetzen")
       < stelle(aufrufe, "eingabe_Offset_AOA_01") and len(stellen(aufrufe, "vernetzen")) == 3,
       f"{len(stellen(aufrufe, 'vernetzen'))}x vernetzt")
for k, winkel in ((1, "-1.0"), (2, "0.0"), (3, "2.0")):
    z = f"_AOA_{k:02d}"
    kopie = f"Airfoil_Master_Transform{z}"
    soll = [
        f"op Transform{z} <- [Airfoil_Master, Refinement_1, Refinement_2] ABFRAGE -> "
        f"[{kopie}, Refinement_1_Transform{z}, Refinement_2_Transform{z}] neue_teile=true",
        f"op Offset{z} <- [{kopie}] -> [Offset{z}] abstand=10.0 mm",
        f"op Subtract{z} <- [{kopie}, Farfield] -> [Subtract{z}]",
        f"regel Mesh{z}/Airfoil <- [Subtract{z}/{kopie}.Airfoil]",
        f"regel Mesh{z}/Windtunnel <- [Subtract{z}/Farfield.Inlet, Subtract{z}/Farfield.Outlet, "
        f"Subtract{z}/Farfield.Top]",
        f"regel Mesh{z}/Boden <- [Subtract{z}/Farfield.Groud]",
        f"regel Mesh{z}/Refinement_1 <- [Offset{z}, Refinement_1_Transform{z}]",
        f"regel Mesh{z}/Refinement_2 <- [Refinement_2_Transform{z}]",
        f"regel Mesh{z}/VC_Fluegel <- [Zone_Fluegel]",
        f"rand Fluid{z}/Inlet <- [Subtract{z}/Farfield.Inlet]",
        f"rand Fluid{z}/Outlet <- [Subtract{z}/Farfield.Outlet]",
        f"rand Fluid{z}/Top <- [Subtract{z}/Farfield.Top]",
        f"rand Fluid{z}/Ground <- [Subtract{z}/Farfield.Groud]",
        f"report Cl{z} [ForceCoefficientReport] <- [Airfoil@Fluid{z}]",
        f"report Cd{z} [ForceCoefficientReport] <- [Airfoil@Fluid{z}]",
        f"report CpMin{z} [MinReport] <- [Airfoil@Fluid{z}]",
        f"report YPlusMax{z} [MaxReport] <- [Airfoil@Fluid{z}]",
        f"monitor Cl{z} Monitor <- Cl{z}",
        f"plot Cd{z} Monitor Plot",
        f"kriterium Cl{z} Monitor Criterion <- Cl{z} Monitor std=0.001 n=200",
        f"kriterium Cd{z} Monitor Criterion <- Cd{z} Monitor std=1.0E-4 n=200",
    ]
    fehlt = [s for s in soll if s not in draht]
    anfang = [d for d in draht if d.startswith((f"op Badge{z} <- [Subtract{z}]", f"op Mesh{z} <- [Subtract{z}]",
                                                f"region Fluid{z} <- [Subtract{z}]",
                                                f"rand Fluid{z}/Airfoil <- [Subtract{z}/{kopie}.Airfoil]"))]
    pruefe(f"Kette AOA_{k:02d} ({winkel} Grad): Operationen, Netz-Regeln, Region, Raender, Reports, "
           "Monitor, Plot und Kriterien haengen an den EIGENEN Teilen",
           not fehlt and len(anfang) == 4, "fehlt: " + "; ".join(fehlt)[:300] + f" ({len(anfang)}/4)")
    pruefe(f"Kette AOA_{k:02d}: dreht {winkel} Grad um die Nase, schiebt nicht",
           f"winkel[Transform{z}] {winkel} deg" in aufrufe
           and f"drehpunkt[Transform{z}] (5.0000, {NASE / 1000:.4f}, 0.0000)" in aufrufe
           and f"verschiebung[Transform{z}] (0.0000, 0.0000, 0.0000)" in aufrufe)
fremd = [d for d in draht if d.startswith(("op ", "regel ", "region ", "rand "))
         and len({m for m in __import__("re").findall(r"_AOA_\d\d", d)}) > 1]
pruefe("keine Kette greift auf Teile einer anderen zu", not fremd, "; ".join(fremd)[:300])
master_zeilen = [d for d in draht if d.startswith(("op Transform_Master", "op Offset_Master",
                                                   "op Subtract_Master", "regel Mesh_Master/",
                                                   "region Fluid_Master", "rand Fluid_Master/"))]
pruefe("die Vorlage erfasst keine Teile der Kopien (ihre Abfragen sind eingegrenzt)",
       len(master_zeilen) >= 15 and not any("_AOA_" in d for d in master_zeilen),
       "; ".join(d for d in master_zeilen if "_AOA_" in d)[:300])
teilnamen = [z.split(" [")[0] for z in teile]
pruefe("die gedrehten Teile gibt es je Kette genau einmal (keine Kopien von Kopien)",
       sum(1 for n in teilnamen if "_Transform_AOA_" in n) == 9
       and not any(n.count("_Transform_AOA_") > 1 for n in teilnamen),
       ", ".join(n for n in teilnamen if "_Transform_AOA_" in n))
pruefe("Hoehe je Kette nachgemessen: reine Drehung, 0 Grad genau auf 45 mm",
       abs(werte.get("konfig_1_tiefster_punkt_mm", 0) - N_TIEF[0]) < 0.05
       and abs(werte.get("konfig_2_tiefster_punkt_mm", 0) - 45.0) < 0.05
       and abs(werte.get("konfig_3_tiefster_punkt_mm", 0) - N_TIEF[2]) < 0.05,
       f"{werte.get('konfig_1_tiefster_punkt_mm')} / {werte.get('konfig_2_tiefster_punkt_mm')} / "
       f"{werte.get('konfig_3_tiefster_punkt_mm')}")
pruefe("Zellen je Region stehen zur Kontrolle in ERGEBNIS.txt",
       werte.get("zellen_master") == 175000 and werte.get("konfig_3_zellen") == 175000)
pruefe("im Baum sortiert: je Kette ein Ordner",
       "ordner AOA_03 [Transform_AOA_03, Offset_AOA_03, Subtract_AOA_03, Badge_AOA_03, Mesh_AOA_03]" in aufrufe)

ordner, ausgabe, werte = fall("ok", sweep_eintragen(ZEILEN_N), name="v18_falsch_hoch",
                              zusatz=["-Dbasis=v1", "-Dfse.vorbereiten=1", "-Ddurchhang_ketten_mm=5 5 5"])
pruefe("stehen die Kopien falsch: Fehler nennt ALLE drei Ketten, die Datei wird trotzdem gespeichert",
       werte.get("status") == "fehler" and "3 Kette(n)" in str(werte.get("grund"))
       and "speichern fall.sim" in block(ausgabe, "AUFRUFE"), grund(werte))
ordner, ausgabe, werte = fall("ok", name="v18_ohne_winkel", zusatz=["-Dbasis=v1", "-Dfse.vorbereiten=1"])
aufrufe = block(ausgabe, "AUFRUFE")
pruefe("'nur vorbereiten' geht auch ohne Winkel: nur die Vorlage vernetzen, nicht rechnen, speichern",
       werte.get("status") == "vorbereitet" and werte.get("ketten_angelegt") == 0
       and werte.get("zellen_master") == 175000 and "rechnen" not in aufrufe
       and "speichern fall.sim" in aufrufe and stelle(aufrufe, "operation_kopieren") == -1, grund(werte))
netzbilder = sorted(q.name for q in (ordner / "Bilder" / "Netzdetails").glob("netz_*.png"))
pruefe("Nahaufnahmen des Netzes in Bilder/Netzdetails: gesamt, Nase, je Spalt eine, Hinterkante",
       netzbilder == ["netz_gesamt.png", "netz_hinterkante.png", "netz_nase.png", "netz_spalt_2.png",
                      "netz_spalt_2_nah.png", "netz_spalt_3.png", "netz_spalt_3_nah.png"]
       and "bild netz_spalt_2.png 2560x1440" in aufrufe,
       ", ".join(netzbilder))
ordner, ausgabe, werte = fall("sweep", sweep_eintragen(SWEEP_ZEILEN), name="v18_alte_basis",
                              zusatz=["-Dfse.vorbereiten=1", f"-Ddurchhang_ketten_mm={DURCHHANG_KETTEN}"])
pruefe("'nur vorbereiten' auf der alten Basis mit fertigen Ketten: vernetzt, misst nach, rechnet nicht",
       werte.get("status") == "vorbereitet" and werte.get("ketten_angelegt") == 3
       and "rechnen" not in block(ausgabe, "AUFRUFE"), grund(werte))
ordner, ausgabe, werte = fall("sweep", sweep_eintragen(SWEEP_ZEILEN), name="v18_alt_sweep_geht",
                              zusatz=[f"-Ddurchhang_ketten_mm={DURCHHANG_KETTEN}"])
pruefe("die alte Basis mit fertigen Ketten rechnet den Sweep weiter wie bisher",
       werte.get("status") == "ok" and werte.get("sweep_konfigurationen") == 3
       and abs(werte.get("konfig_3_abtrieb", 0) - 1.35) < 0.01, grund(werte))

# ----------------------------------------------------------------------
print("\n-- V19: Netz-Versuche ueber netzrezept.txt (ohne die Basis anzufassen)")


def rezept(zeilen):
    def schreiben(ordner):
        (ordner / "netzrezept.txt").write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    return schreiben


def rezept_und_sweep(zeilen, sweep):
    def beides(ordner):
        rezept(zeilen)(ordner)
        sweep_eintragen(sweep)(ordner)
    return beides


REZEPT = ["# Versuch: Kugeln statt Bloecke, feine Zone eng am Fluegel",
          "regel_aus = VC_Nachlauf",
          "regel_name.VC_Fluegel = Wandnah",
          "regel_teile.Wandnah = Offset",
          "regel_groesse_mm.Wandnah = 0.6",
          "regel_teile.Refinement_1 = Refinement_1",
          "regel_groesse_mm.Refinement_1 = 2.5",
          "regel_groesse_mm.Refinement_2 = 6",
          "offset_abstand_mm = 15",
          "regel_groesse_mm.Airfoil = 1.0",
          "regel_mindestgroesse_mm.Airfoil = 0,05"]
NUR_NETZ = ["-Dbasis=v1", "-Dfse.vorbereiten=1"]
ordner, ausgabe, werte = fall("ok", rezept(REZEPT), name="v19_rezept", zusatz=NUR_NETZ)
draht = block(ausgabe, "VERDRAHTUNG")
aufrufe = block(ausgabe, "AUFRUFE")
pruefe("das Rezept wird angewendet (10 Zeilen), danach vernetzt, nicht gerechnet",
       werte.get("status") == "vorbereitet" and werte.get("netzrezept_zeilen") == 10
       and "vernetzen" in aufrufe and "rechnen" not in aufrufe, grund(werte))
pruefe("Regel abschalten: VC_Nachlauf ist AUS, die anderen bleiben an",
       any(z.startswith("regel Mesh_Master/VC_Nachlauf") and z.endswith(" AUS") for z in draht)
       and sum(1 for z in draht if z.endswith(" AUS")) == 1, "; ".join(z for z in draht if "AUS" in z))
pruefe("Regel umbenennen und neue Teile geben: Wandnah <- [Offset] mit 0,6 mm",
       "regel Mesh_Master/Wandnah <- [Offset]" in draht
       and "groesse Mesh_Master/Wandnah VolumeControlSize=0.600" in draht
       and not any("VC_Fluegel" in z for z in draht), "; ".join(z for z in draht if "Wandnah" in z))
pruefe("Volumen-Regeln: Refinement_1 nur noch die Kugel (2,5 mm), Refinement_2 auf 6 mm",
       "regel Mesh_Master/Refinement_1 <- [Refinement_1]" in draht
       and "groesse Mesh_Master/Refinement_1 VolumeControlSize=2.500" in draht
       and "groesse Mesh_Master/Refinement_2 VolumeControlSize=6.000" in draht,
       "; ".join(z for z in draht if "Refinement" in z))
pruefe("Flaechen-Regel: Zielgroesse 1,0 mm und Mindestgroesse 0,05 mm (Komma als Dezimalzeichen geht)",
       "groesse Mesh_Master/Airfoil PartsTargetSurfaceSize=1.000 PartsMinimumSurfaceSize=0.050" in draht,
       "; ".join(z for z in draht if "Mesh_Master/Airfoil" in z))
pruefe("Abstand der Huelle: Offset_Master auf 15 mm",
       any(z.startswith("op Offset_Master") and z.endswith("abstand=15.0 mm") for z in draht),
       "; ".join(z for z in draht if "Offset_Master" in z))
pruefe("das Rezept steht im Lauf-Protokoll, Zeile fuer Zeile",
       ausgabe.count("Netzrezept: ") == 10 and "Netzrezept: offset_abstand_mm = 15" in ausgabe)

ordner, ausgabe, werte = fall("ok", rezept_und_sweep(REZEPT, ZEILEN_N), name="v19_rezept_winkel",
                              zusatz=NUR_NETZ + [f"-Ddurchhang_ketten_mm={DURCHHANG_V18}"])
# Ob eine Regel ihre Teile ueber eine Namens-Abfrage oder fest bekommt, ist
# hier gleich - es zaehlt, WELCHE Teile am Ende drin sind.
draht = [z.replace(" ABFRAGE", "") for z in block(ausgabe, "VERDRAHTUNG")]
aufrufe = block(ausgabe, "AUFRUFE")
pruefe("mit Winkeln: das Rezept wirkt VOR dem Kopieren",
       werte.get("status") == "vorbereitet" and werte.get("ketten_angelegt") == 3
       and ausgabe.index("Netzrezept: regel_aus") < ausgabe.index("operation_kopieren"), grund(werte))
for nr in (1, 2, 3):
    z = f"_AOA_{nr:02d}"
    pruefe(f"Kette AOA_{nr:02d} erbt das Rezept: feine Zone an der eigenen Huelle, Kugel faehrt mit, "
           f"Nachlauf-Block aus, Huelle 15 mm",
           f"regel Mesh{z}/Wandnah <- [Offset{z}]" in draht
           and f"groesse Mesh{z}/Wandnah VolumeControlSize=0.600" in draht
           and f"regel Mesh{z}/Refinement_1 <- [Refinement_1_Transform{z}]" in draht
           and f"groesse Mesh{z}/Refinement_1 VolumeControlSize=2.500" in draht
           and any(q.startswith(f"regel Mesh{z}/VC_Nachlauf") and q.endswith(" AUS") for q in draht)
           and any(q.startswith(f"op Offset{z} ") and q.endswith("abstand=15.0 mm") for q in draht),
           "; ".join(q for q in draht if f"Mesh{z}/" in q and ("Wandnah" in q or "Refinement_1" in q)))
pruefe("die Vorlage behaelt dabei ihre eigenen Teile (kein Uebersprechen)",
       "regel Mesh_Master/Wandnah <- [Offset]" in draht
       and "regel Mesh_Master/Refinement_1 <- [Refinement_1]" in draht,
       "; ".join(q for q in draht if "Mesh_Master/" in q and ("Wandnah" in q or "Refinement_1" in q)))

ordner, ausgabe, werte = fall("ok", rezept(["regel_grosse_mm.Airfoil = 1"]), name="v19_tippfehler",
                              zusatz=NUR_NETZ)
pruefe("Tippfehler im Schluessel -> klarer Fehler mit der Liste der erlaubten Zeilen",
       werte.get("status") == "fehler" and "kennt das Makro nicht" in str(werte.get("grund"))
       and "regel_groesse_mm" in str(werte.get("grund"))
       and "vernetzen" not in block(ausgabe, "AUFRUFE"), grund(werte))
ordner, ausgabe, werte = fall("ok", rezept(["regel_aus = VC_Nachlauff"]), name="v19_regel_fehlt",
                              zusatz=NUR_NETZ)
pruefe("eine Regel, die es nicht gibt -> Fehler nennt die vorhandenen Regeln",
       werte.get("status") == "fehler" and "'VC_Nachlauff' gibt es nicht" in str(werte.get("grund"))
       and "VC_Fluegel, VC_Nachlauf]" in str(werte.get("grund")), str(werte.get("grund")))
ordner, ausgabe, werte = fall("ok", rezept(["regel_groesse_mm.Airfoil = fein"]), name="v19_keine_zahl",
                              zusatz=NUR_NETZ)
pruefe("keine Zahl als Groesse -> klarer Fehler",
       werte.get("status") == "fehler" and "keine Zahl" in str(werte.get("grund")), grund(werte))
ordner, ausgabe, werte = fall("ok", rezept(["regel_teile.Airfoil = Offset"]), name="v19_teile_flaeche",
                              zusatz=NUR_NETZ)
pruefe("regel_teile an einer Flaechen-Regel -> klarer Fehler",
       werte.get("status") == "fehler" and "Volumen-Regeln" in str(werte.get("grund")), grund(werte))
ordner, ausgabe, werte = fall("ok", rezept(["regel_mindestgroesse_mm.Refinement_2 = 1"]),
                              name="v19_groesse_fehlt", zusatz=NUR_NETZ)
pruefe("eine Groesse, die in der Regel nicht eingeschaltet ist -> klarer Fehler",
       werte.get("status") == "fehler" and "nicht als eigene Einstellung" in str(werte.get("grund")),
       grund(werte))
ordner, ausgabe, werte = fall("ok", rezept(REZEPT), name="v19_rezept_rechnen", zusatz=["-Dbasis=v1"])
pruefe("das Rezept gilt auch fuer eine echte Rechnung; Netz-Nahaufnahmen liegen dabei",
       werte.get("status") == "ok" and werte.get("netzrezept_zeilen") == 10
       and (ordner / "Bilder" / "Netzdetails" / "netz_spalt_2.png").exists()
       and (ordner / "Bilder" / "Netzdetails" / "netz_nase.png").exists(), grund(werte))
PRISM = ["regel_prism_schichten.Airfoil = 26",
         "regel_prism_dicke_mm.Airfoil = 3,5",
         "regel_prism_streckung.Airfoil = 1.2",
         "regel_prism_spaltfuellung_prozent.Airfoil = 35",
         "regel_prism_mindestdicke_prozent.Airfoil = 5",
         "regel_prism_schichtabbau_prozent.Airfoil = 0"]
PRISM_SOLL = ("NumPrismLayers=26 PrismThickness=3.500 PrismLayerStretching=1.200 "
              "PrismLayerReductionPercentage=0.000 PrismLayerMinimumThickness=5.000 "
              "PrismLayerGapFillPercentage=35.000")
ordner, ausgabe, werte = fall("ok", name="v19_prism_basis", zusatz=NUR_NETZ)
draht = block(ausgabe, "VERDRAHTUNG")
pruefe("Wandschichten in der Basis: Airfoil 30 Schichten / 6 mm / 1,22, Gap Fill 25 %, Boden 10 / 3 mm / 1,3",
       "prism Mesh_Master/Airfoil NumPrismLayers=30 PrismThickness=6.000 PrismLayerStretching=1.220 "
       "PrismLayerReductionPercentage=50.000 PrismLayerMinimumThickness=10.000 "
       "PrismLayerGapFillPercentage=25.000" in draht
       and "prism Mesh_Master/Boden NumPrismLayers=10 PrismThickness=3.000 PrismLayerStretching=1.300" in draht,
       "; ".join(z for z in draht if z.startswith("prism ")))
pruefe("das Protokoll nennt je Regel Groessen und Wandschichten (zurueckgelesen aus der Simulation)",
       any("Regel Airfoil <- " in z and "PartsTargetSurfaceSize 1.5" in z and "Wandschichten: NumPrismLayers=30 "
           "PrismThickness=6.000 mm PrismLayerStretching=1.220" in z and "PrismLayerGapFillPercentage=25.00" in z
           for z in ausgabe.splitlines())
       and any("Regel VC_Nachlauf <- " in z and "VolumeControlSize 5.000 mm" in z for z in ausgabe.splitlines()),
       "; ".join(z.strip() for z in ausgabe.splitlines() if "Regel Airfoil <- " in z)[:300])
ordner, ausgabe, werte = fall("ok", rezept(PRISM), name="v19_prism", zusatz=NUR_NETZ)
draht = block(ausgabe, "VERDRAHTUNG")
pruefe("Wandschichten umstellen: 26 Schichten, 3,5 mm, 1,2, Gap Fill 35 %, Mindestdicke 5 %, Schichtabbau 0 %",
       werte.get("status") == "vorbereitet" and werte.get("netzrezept_zeilen") == 6
       and "prism Mesh_Master/Airfoil " + PRISM_SOLL in draht,
       grund(werte) + " " + "; ".join(z for z in draht if z.startswith("prism ")))
pruefe("jede Zeile wird zurueckgelesen und steht mit dem neuen Wert im Protokoll",
       "Netzrezept: regel_prism_schichten.Airfoil = 26  (steht jetzt auf 26)" in ausgabe
       and "Netzrezept: regel_prism_dicke_mm.Airfoil = 3,5  (steht jetzt auf 3.500 mm)" in ausgabe
       and "Netzrezept: regel_prism_spaltfuellung_prozent.Airfoil = 35  (steht jetzt auf 35.00)" in ausgabe,
       "; ".join(z.strip() for z in ausgabe.splitlines() if "steht jetzt" in z)[:400])
pruefe("der Boden bleibt, wie er ist",
       "prism Mesh_Master/Boden NumPrismLayers=10 PrismThickness=3.000 PrismLayerStretching=1.300" in draht)
ordner, ausgabe, werte = fall("ok", rezept_und_sweep(REZEPT + PRISM, ZEILEN_N), name="v19_prism_winkel",
                              zusatz=NUR_NETZ + [f"-Ddurchhang_ketten_mm={DURCHHANG_V18}"])
draht = block(ausgabe, "VERDRAHTUNG")
pruefe("die Winkel-Ketten erben auch die Wandschichten",
       werte.get("status") == "vorbereitet"
       and all(f"prism Mesh_AOA_{nr:02d}/Airfoil " + PRISM_SOLL in draht for nr in (1, 2, 3)),
       grund(werte) + " " + "; ".join(z for z in draht if z.startswith("prism Mesh_AOA_01")))
ordner, ausgabe, werte = fall("ok", rezept(["regel_prism_spaltfuellung_prozent.Boden = 40"]),
                              name="v19_prism_boden", zusatz=NUR_NETZ)
pruefe("Wandschicht-Einstellung, die in der Regel nicht eingeschaltet ist -> Fehler nennt, was da ist",
       werte.get("status") == "fehler" and "PrismLayerGapFillPercentage nicht als eigene Einstellung"
       in str(werte.get("grund")) and "[NumPrismLayers, PrismThickness, PrismLayerStretching]"
       in str(werte.get("grund")), str(werte.get("grund")))
ordner, ausgabe, werte = fall("ok", rezept(["regel_prism_schichten.Refinement_1 = 5"]),
                              name="v19_prism_volumen", zusatz=NUR_NETZ)
pruefe("Wandschichten an einer Volumen-Regel -> klarer Fehler",
       werte.get("status") == "fehler" and "nicht als eigene Einstellung" in str(werte.get("grund"))
       and "vorhanden: []" in str(werte.get("grund")), str(werte.get("grund")))
ordner, ausgabe, werte = fall("ok", rezept(["regel_prism_spaltfuellung_prozent.Airfoil = 120"]),
                              name="v19_prism_bereich", zusatz=NUR_NETZ)
pruefe("ein Wert, den Star-CCM+ ablehnt (120 %) -> Fehler, kein Netz",
       werte.get("status") == "fehler" and "120" in str(werte.get("grund"))
       and "vernetzen" not in block(ausgabe, "AUFRUFE"), str(werte.get("grund")))
ordner, ausgabe, werte = fall("ok", rezept(["block_ecken_m.Zone_Nachlauf = 5.7, 0, 6,8, 0.35"]),
                              name="v19_block_komma", zusatz=NUR_NETZ)
pruefe("block_ecken_m mit falscher Anzahl Zahlen -> klarer Fehler",
       werte.get("status") == "fehler" and "vier Zahlen" in str(werte.get("grund")), str(werte.get("grund")))
ordner, ausgabe, werte = fall("ok", rezept(["block_ecken_m.Zone_Fluegel = 4.85, 0, 5.75, 0.32",
                                            "block_ecken_m.Zone_Nachlauf = 5.75, 0, 6.8, 0.35"]),
                              name="v19_block", zusatz=NUR_NETZ)
draht = block(ausgabe, "VERDRAHTUNG")
pruefe("Quader neu zuschneiden: x und y aus dem Rezept, die Dicke in z bleibt",
       werte.get("status") == "vorbereitet"
       and "block Zone_Fluegel (4.850, 0.000, -0.010) - (5.750, 0.320, 0.060)" in draht
       and "block Zone_Nachlauf (5.750, 0.000, -0.010) - (6.800, 0.350, 0.060)" in draht,
       grund(werte) + " " + "; ".join(z for z in draht if z.startswith("block ")))
ordner, ausgabe, werte = fall("ok", rezept(["block_ecken_m.Refinement_1 = 4.8, 0, 6, 0.3"]),
                              name="v19_block_kugel", zusatz=NUR_NETZ)
pruefe("block_ecken_m an einem Teil, das kein Quader ist -> klarer Fehler",
       werte.get("status") == "fehler" and "nur bei Quader-Teilen" in str(werte.get("grund")),
       str(werte.get("grund")))
ordner, ausgabe, werte = fall("ok", rezept(["block_ecken_m.Zone_Fluegel = 5.7, 0, 4.9, 0.3"]),
                              name="v19_block_verdreht", zusatz=NUR_NETZ)
pruefe("block_ecken_m mit vertauschten Ecken -> klarer Fehler",
       werte.get("status") == "fehler" and "hinter und ueber" in str(werte.get("grund")), str(werte.get("grund")))
ordner, ausgabe, werte = fall("ok", rezept(["lauf_max_schritte = 4000", "lauf_kriterien = aus"]),
                              name="v19_lauf", zusatz=["-Dbasis=v1"])
aufrufe = block(ausgabe, "AUFRUFE")
pruefe("laenger rechnen fuer Netzvergleiche: Maximum Steps 4000, Kriterien an Cl und Cd aus",
       werte.get("status") == "ok" and "max_schritte 4000" in aufrufe
       and "kriterium_aus Cl Monitor Criterion" in aufrufe and "kriterium_aus Cd Monitor Criterion" in aufrufe
       and not any(a.startswith("kriterium_aus Maximum") for a in aufrufe)
       and stelle(aufrufe, "max_schritte 4000") < stelle(aufrufe, "rechnen"), grund(werte))
ordner, ausgabe, werte = fall("ok", rezept(["lauf_kriterien = nein"]), name="v19_lauf_falsch", zusatz=["-Dbasis=v1"])
pruefe("lauf_kriterien mit unbekanntem Wert -> klarer Fehler",
       werte.get("status") == "fehler" and "an oder aus" in str(werte.get("grund")), str(werte.get("grund")))
ordner, ausgabe, werte = fall("ok", rezept(["regel_naehe_punkte.Airfoil = 4", "regel_naehe_richtung.Airfoil = beide",
                                            "regel_naehe_untergrenze_mm.Airfoil = 0.2",
                                            "regel_prism_kernverhaeltnis.Airfoil = 0.5"]),
                              name="v19_naehe", zusatz=NUR_NETZ)
draht = block(ausgabe, "VERDRAHTUNG")
aufrufe = block(ausgabe, "AUFRUFE")
pruefe("Surface Proximity einschalten: 4 Punkte im Spalt, beide Richtungen, Untergrenze 0,2 mm",
       werte.get("status") == "vorbereitet"
       and "naehe Mesh_Master/Airfoil punkte=4 richtung=BOTH untergrenze=0.200 mm" in draht
       and aufrufe.count("naehe_schalter[Airfoil] CUSTOM_VALUES") == 1,
       grund(werte) + " " + "; ".join(z for z in draht if z.startswith("naehe ")))
pruefe("Near Core Layer Aspect Ratio 0,5 an der Regel Airfoil",
       any(z.startswith("prism Mesh_Master/Airfoil ") and z.endswith("PrismLayerCoreLayerAspectRatio=0.500")
           for z in draht), "; ".join(z for z in draht if z.startswith("prism Mesh_Master/Airfoil")))
pruefe("das Protokoll nennt Surface Proximity der Regel",
       any("Regel Airfoil <- " in z and "Surface Proximity: 4.000 Punkte, Untergrenze 0.2000 mm, Richtung BOTH" in z
           for z in ausgabe.splitlines()),
       "; ".join(z.strip() for z in ausgabe.splitlines() if "Regel Airfoil <- " in z)[:300])
ordner, ausgabe, werte = fall("ok", rezept(["regel_naehe_punkte.Wandnah = 4"]), name="v19_naehe_volumen",
                              zusatz=NUR_NETZ + [])
pruefe("Surface Proximity an einer Regel, die es nicht gibt bzw. keine Flaechen-Regel ist -> klarer Fehler",
       werte.get("status") == "fehler", str(werte.get("grund")))
ordner, ausgabe, werte = fall("ok", rezept(["regel_naehe_punkte.Refinement_2 = 4"]), name="v19_naehe_vol2",
                              zusatz=NUR_NETZ)
pruefe("Surface Proximity an einer Volumen-Regel -> klarer Fehler",
       werte.get("status") == "fehler" and "keinen Schalter" in str(werte.get("grund")), str(werte.get("grund")))
ordner, ausgabe, werte = fall("ok", rezept(["regel_naehe_richtung.Airfoil = oben"]), name="v19_naehe_richtung",
                              zusatz=NUR_NETZ)
pruefe("unbekannte Suchrichtung -> klarer Fehler",
       werte.get("status") == "fehler" and "innen, aussen oder beide" in str(werte.get("grund")),
       str(werte.get("grund")))
ordner, ausgabe, werte = fall("ok", rezept_und_sweep(["regel_naehe_punkte.Airfoil = 5",
                                                     "regel_naehe_richtung.Airfoil = innen"], ZEILEN_N),
                              name="v19_naehe_winkel", zusatz=NUR_NETZ + [f"-Ddurchhang_ketten_mm={DURCHHANG_V18}"])
draht = block(ausgabe, "VERDRAHTUNG")
pruefe("die Winkel-Ketten erben Surface Proximity",
       werte.get("status") == "vorbereitet"
       and all(any(z.startswith(f"naehe Mesh_AOA_{nr:02d}/Airfoil punkte=5 richtung=INSIDE") for z in draht)
               for nr in (1, 2, 3)), grund(werte) + " " + "; ".join(z for z in draht if z.startswith("naehe ")))
ordner, ausgabe, werte = fall("ok", name="v19_ohne_rezept", zusatz=["-Dbasis=v1"])
pruefe("ohne netzrezept.txt bleibt alles wie in der Basis (kein Eintrag im Ergebnis)",
       werte.get("status") == "ok" and "netzrezept_zeilen" not in werte, grund(werte))

# ----------------------------------------------------------------------
print("\n-- V18 Stufe 2: alle Winkel in einer Rechnung (neue Basis)")

V18R = ["-Dbasis=v1", f"-Ddurchhang_ketten_mm={DURCHHANG_V18}"]
ordner, ausgabe, werte = fall("ok", sweep_eintragen(ZEILEN_N), name="v18_rechnen", zusatz=V18R)
aufrufe = block(ausgabe, "AUFRUFE")
pruefe("status = ok, drei Konfigurationen, einmal gerechnet",
       werte.get("status") == "ok" and werte.get("sweep_konfigurationen") == 3
       and aufrufe.count("rechnen") == 1, grund(werte))
pruefe("kopiert wird vor dem Rechnen, gerechnet nach dem Nachmessen der Hoehen",
       -1 < stelle(aufrufe, "operation_kopieren") < stelle(aufrufe, "vernetzen")
       < stelle(aufrufe, "messung Centroid[1] min") < stelle(aufrufe, "rechnen"))
pruefe("je Winkel ein Ergebnis aus der eigenen Kette: -1 Grad 1,10 / 0 Grad 1,20 / +2 Grad 1,35",
       all(werte.get(f"konfig_{i}_status") == "ok" for i in (1, 2, 3))
       and abs(werte.get("konfig_1_abtrieb", 0) - 1.1) < 0.01 and werte.get("konfig_1_winkel_grad") == -1
       and abs(werte.get("konfig_2_abtrieb", 0) - 1.2) < 0.01 and werte.get("konfig_2_winkel_grad") == 0
       and abs(werte.get("konfig_3_abtrieb", 0) - 1.35) < 0.01 and werte.get("konfig_3_winkel_grad") == 2,
       f"{werte.get('konfig_1_abtrieb')} / {werte.get('konfig_2_abtrieb')} / {werte.get('konfig_3_abtrieb')} "
       + str(werte.get("konfig_1_grund", "")))
pruefe("Cp min, y+ und Rueckstroemung je Kette aus den kopierten Reports",
       all(werte.get(f"konfig_{i}_cp_min") == -4.2 and werte.get(f"konfig_{i}_yplus_max") == 0.93
           and f"konfig_{i}_rueckstroemung" in werte for i in (1, 2, 3)))
pruefe("Verlauf je Kette als CSV (aus dem Plot der Kette)",
       all((ordner / f"verlauf_c{x}_AOA_0{i}.csv").exists() for x in "ld" for i in (1, 2, 3))
       and not any(a.startswith("monitor_export") for a in aufrufe))
pruefe("die Zahlen ohne 'konfig_' sind die der Vorlage (0 Grad)",
       abs(float(werte.get("abtrieb", 0)) - 1.2) < 0.01 and abs(float(werte.get("widerstand", 0)) - 0.085) < 0.001)
pruefe("Kontrolle: Vorlage und Kopie bei 0 Grad (AOA_02) ergeben dasselbe",
       werte.get("kontrolle_0grad") == "ok" and werte.get("kontrolle_0grad_kette") == "AOA_02"
       and abs(werte.get("kontrolle_0grad_abtrieb_prozent", 9)) < 0.01 and "Kontrolle 0 Grad" in ausgabe,
       f"{werte.get('kontrolle_0grad')} {werte.get('kontrolle_0grad_abtrieb_prozent')} %")
rep = schleife.sweep_auswerten(werte)
pruefe("das Python-Werkzeug liest die Konfigurationen wie bisher (waehlt hier +2 Grad)",
       rep.get("repraesentant_winkel_grad") == 2.0 and abs(rep.get("abtrieb") - 1.35) < 0.01,
       schleife.kernwerte_text(rep))
ordner, ausgabe, werte = fall("kopie_anders", sweep_eintragen(ZEILEN_N), name="v18_kopie_anders", zusatz=V18R)
pruefe("rechnet die Kopie bei 0 Grad anders als die Vorlage: Warnung mit Prozentzahl, kein Abbruch",
       werte.get("status") == "ok" and werte.get("kontrolle_0grad") == "abweichung"
       and abs(werte.get("kontrolle_0grad_abtrieb_prozent", 0) - 2.0) < 0.05
       and "WARNUNG Kontrolle 0 Grad" in ausgabe,
       f"{werte.get('kontrolle_0grad')} {werte.get('kontrolle_0grad_abtrieb_prozent')} % {grund(werte)}")
ordner, ausgabe, werte = fall("plot_leer", sweep_eintragen(ZEILEN_N), name="v18_plot_leer", zusatz=V18R)
aufrufe = block(ausgabe, "AUFRUFE")
pruefe("liefert der Plot einer Kette nichts, kommt der Verlauf direkt aus dem Monitor",
       werte.get("status") == "ok" and abs(werte.get("konfig_3_abtrieb", 0) - 1.35) < 0.01
       and "monitor_export Cl_AOA_03 Monitor" in aufrufe and "Verlauf aus dem Monitor" in ausgabe,
       grund(werte) + str(werte.get("konfig_3_grund", "")))
pruefe("im Baum: je Kette genau ein Ordner", "ordner AOA_02 [Transform_AOA_02, Offset_AOA_02, "
       "Subtract_AOA_02, Badge_AOA_02, Mesh_AOA_02]" in aufrufe
       and not any(a.startswith("ordner AOA_02 2") for a in aufrufe))

# ----------------------------------------------------------------------
print("\n-- V21: Bilder je Anstellwinkel (Phis Ordnerstruktur)")


def winkelbilder(ordner):
    """Nur die Bilder je Winkel (ohne Netz-Szene, Netzdetails und Residuen, V22/V23)."""
    b = ordner / "Bilder"
    return sorted(n for n in (str(p.relative_to(b)).replace("\\", "/") for p in b.rglob("*") if p.is_file())
                  if not n.startswith(("Netz/", "Netzdetails/", "Residuen/"))) if b.is_dir() else []


ordner, ausgabe, werte = fall("ok", sweep_eintragen(ZEILEN_N), name="v21_winkel", zusatz=V18R)
aufrufe = block(ausgabe, "AUFRUFE")
liste = winkelbilder(ordner)
soll = [f"Velocity/AoA_{w}/{a}.jpg" for w in ("+0.0", "+2.0", "-1.0") for a in ("nachlauf", "nah")]
pruefe("je Winkel ein Ordner Bilder/Velocity/AoA_<Winkel> mit nah.jpg und nachlauf.jpg, Netz-Szene nicht",
       werte.get("status") == "ok" and liste == sorted(soll), ", ".join(liste))
zeigt = [a for a in aufrufe if a.startswith("zeigt AoA_") and ".jpg" in a]
pruefe("jedes Winkelbild zeigt die Region und den Rand Airfoil der eigenen Kette",
       len(zeigt) == 6 and all(("Fluid_AOA_0" + str(i)) in z and f"Fluid_AOA_0{i}.Airfoil" in z
                               for i, w in ((1, "-1.0"), (2, "+0.0"), (3, "+2.0"))
                               for z in zeigt if z.startswith(f"zeigt AoA_{w}/")), "; ".join(zeigt))
pruefe("danach zeigt die Szene wieder die Vorlage (Abfrage je Winkel zurueckgestellt)",
       aufrufe.count("Abfrage zurueck") == 3, f"{aufrufe.count('Abfrage zurueck')} mal zurueck")
pruefe("[V22] Winkelbilder in hoher Aufloesung: 3840 x 2160 und 3840 x 1280",
       sum(a in ("bild nah.jpg 3840x2160", "bild nachlauf.jpg 3840x1280") for a in aufrufe) == 6)
pruefe("[V22] Netz-Szene nur einmal (0 Grad, PNG), Nahaufnahmen in Bilder/Netzdetails, nichts lose im Ordner",
       (ordner / "Bilder" / "Netz" / "AoA_+0.0" / "nah.png").exists()
       and (ordner / "Bilder" / "Netzdetails" / "netz_nase.png").exists()
       and not list(ordner.glob("bild_*.png")) and not list(ordner.glob("netz_*.png")))
ordner, ausgabe, werte = fall("ok", name="v21_ohne_sweep")
pruefe("ohne Sweep: ein Satz Bilder der Vorlage bei 0 Grad",
       winkelbilder(ordner) == ["Velocity/AoA_+0.0/nachlauf.jpg", "Velocity/AoA_+0.0/nah.jpg"],
       ", ".join(winkelbilder(ordner)))
ordner, ausgabe, werte = fall("kein_jpeg", sweep_eintragen(ZEILEN_N), name="v21_kein_jpeg", zusatz=V18R)
liste = winkelbilder(ordner)
pruefe("kann Star kein JPEG, werden es PNG", werte.get("status") == "ok" and len(liste) == 6
       and all(n.endswith(".png") for n in liste), ", ".join(liste))
ordner, ausgabe, werte = fall("geometrie_szene", sweep_eintragen(ZEILEN_N), name="v21_geometrie", zusatz=V18R)
pruefe("eine Szene, die nichts aus der Vorlage zeigt, bekommt keine Winkelbilder (sonst saehen alle gleich aus)",
       werte.get("status") == "ok" and not any(n.startswith("Geometrie/") for n in winkelbilder(ordner))
       and "zeigt nichts aus Fluid_Master" in ausgabe, ", ".join(winkelbilder(ordner)))

print("\n-- [V23] Residuen (Wunsch Phi)")
ordner, ausgabe, werte = fall("ok", sweep_eintragen(ZEILEN_N), name="v23_residuen", zusatz=V18R)
pruefe("residuen.csv mit Iteration und 5 Gleichungen im Kandidatenordner",
       (ordner / "residuen.csv").exists()
       and (ordner / "residuen.csv").read_text(encoding="utf-8").splitlines()[0].count(",") == 5)
pruefe("ERGEBNIS.txt: Endwert je Gleichung, residuum_max und Name",
       werte.get("residuen") == "ok" and abs(float(werte.get("residuum_continuity", "nan")) - (2.0e-5 + (1 - 2.0e-5) * math.exp(-1350 / 120))) < 1e-9
       and "residuum_x_momentum" in werte and werte.get("residuum_max_name") == "sdr"
       and abs(float(werte.get("residuum_max", "nan")) - (1.5e-3 + (1 - 1.5e-3) * math.exp(-1350 / 120))) < 1e-8,
       ", ".join(f"{k}={v}" for k, v in werte.items() if k.startswith("residu")))
pruefe("Residuenbild Bilder/Residuen/residuen.png in 1920 x 1080",
       (ordner / "Bilder" / "Residuen" / "residuen.png").exists()
       and "plot_bild Residuals 1920x1080" in block(ausgabe, "AUFRUFE"))
pruefe("RESIDUUM_GRENZE = 0: 'konvergiert' haengt (noch) nicht an den Residuen",
       werte.get("status") == "ok" and werte.get("makro_version") == "V25")
ordner, ausgabe, werte = fall("ohne_residuen", sweep_eintragen(ZEILEN_N), name="v23_ohne", zusatz=V18R)
pruefe("ohne Residuenplot in der Basis: Hinweis, kein Fehler, residuen = fehlen",
       werte.get("status") == "ok" and werte.get("residuen") == "fehlen"
       and "kein Residuenplot" in ausgabe and not (ordner / "residuen.csv").exists(), grund(werte))

print("\n-- [V24] Wandwerte (Wunsch Marco 20.11.2026: Ort von y+ max, Abloesung)")
ordner, ausgabe, werte = fall("ok", sweep_eintragen(ZEILEN_N), name="v24_wand", zusatz=V18R)
aufrufe = block(ausgabe, "AUFRUFE")
_wand = sorted(p.name for p in ordner.glob("wand*.csv"))
pruefe("je Winkel eine Tabelle wand_AOA_k.csv, dazu wand.csv der Vorlage",
       werte.get("status") == "ok" and _wand == ["wand.csv", "wand_AOA_01.csv", "wand_AOA_02.csv",
                                                 "wand_AOA_03.csv"], ", ".join(_wand))
_kopf = (ordner / "wand_AOA_01.csv").read_text(encoding="utf-8").splitlines()[0] if _wand else ""
pruefe("Spalten: Lage x/y, Wall y+, Wandschubspannung x/y, Cp",
       all(t in _kopf for t in ("Centroid[0]", "Centroid[1]", "WallYplus", "WallShearStress[0]",
                                 "WallShearStress[1]", "Pressure Coefficient")), _kopf)
pruefe("jede Tabelle misst nur den Rand Airfoil ihrer Region und wird danach entfernt",
       aufrufe.count("tabelle_anlegen XyzInternalTable") == 4
       and aufrufe.count("tabelle_entfernen FSE Wandwerte") == 4
       and sum(a.startswith("Parts setzen: ") and a.endswith("Airfoil") for a in aufrufe) >= 4)
ordner, ausgabe, werte = fall("ohne_tabellen", sweep_eintragen(ZEILEN_N), name="v24_ohne", zusatz=V18R)
pruefe("geht der Export nicht: nur Hinweis, Kandidat bleibt ok",
       werte.get("status") == "ok" and "Wandwerte nicht ablegbar" in ausgabe
       and not list(ordner.glob("wand*.csv")), grund(werte))

print("\n-- [V25] Netzfehler 'vertex-connected source surfaces' (DD-Laeufe v2/v4, INITIAL_0007)")
ordner, ausgabe, werte = fall("vertex", name="v25_vertex", zusatz=V1)
pruefe("einmal 'vertex-connected': mit anderem Offset-Abstand neu vernetzt, status ok, netz_ausweg notiert",
       werte.get("status") == "ok" and werte.get("netz_ausweg") == "offset_x0.93"
       and "noch einmal mit Offset-Abstand x0.93" in ausgabe, f"{grund(werte)} {werte.get('netz_ausweg')}")
ordner, ausgabe, werte = fall("vertex_immer", name="v25_vertex_immer", zusatz=V1)
pruefe("geht es gar nicht: beide Abstaende versucht, dann der urspruengliche Fehler in Schritt 6",
       werte.get("status") == "fehler" and "vertex-connected" in grund(werte) and "6/12" in grund(werte)
       and "x0.93" in ausgabe and "x1.08" in ausgabe, grund(werte))
ordner, ausgabe, werte = fall("ok", name="v25_normal", zusatz=V1)
pruefe("ohne Fehler: kein netz_ausweg in ERGEBNIS.txt", werte.get("status") == "ok"
       and "netz_ausweg" not in werte, grund(werte))

shutil.rmtree(arbeit, ignore_errors=True)

# ----------------------------------------------------------------------
print("\n" + "=" * 62)
bestanden = sum(ergebnisse)
print(f"{bestanden} von {len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if bestanden == len(ergebnisse) else 1)
