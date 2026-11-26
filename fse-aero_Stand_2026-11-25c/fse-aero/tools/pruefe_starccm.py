"""
Zahlenprobe fuer den Star-CCM+-Aufruf (fse_aero/starccm.py) - ohne Star-CCM+.

Statt Star-CCM+ wird ein kleines Ersatzprogramm gestartet, das sich nach
aussen genauso verhaelt: Es bekommt dieselben Argumente, liest den
Kandidatenordner aus FSE_FALL und schreibt ERGEBNIS.txt - oder haengt,
stuerzt ab, schreibt nichts, je nachdem, was geprueft werden soll.

Geprueft wird:
  * fehlende Pfade (Programm, Basis-Sim, Makro) fallen VOR dem Start auf
  * der Aufruf hat die richtige Form: -batch Makro -np Kerne ... basis.sim
  * der Kandidatenordner kommt ueber FSE_FALL beim Makro an
  * star.log landet im Kandidatenordner
  * endet Star-CCM+ ohne ERGEBNIS.txt, steht der letzte Schritt im Grund
  * eine haengende Rechnung wird nach dem Zeitlimit beendet - MIT allen
    Unterprozessen, damit die einzige Lizenz wieder frei wird
  * Anhalten beendet Star-CCM+ sofort; der Kandidat bleibt offen und wird
    beim Fortsetzen neu gerechnet, statt als gescheitert zu zaehlen
  * die ganze Schleife laeuft mit Star-CCM+ als Bewertung durch, ein
    Kandidat nach dem anderen
  * jeder Kandidat steht im richtigen Bodenabstand ueber der Strasse

Aufruf:  python tools/pruefe_starccm.py
"""

import dataclasses
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import config, parametrization, schleife, starccm, treiber  # noqa: E402

BESTANDEN = "  [ok]  "
DURCHGEFALLEN = "  [!!]  "
ergebnisse = []


def pruefe(beschreibung, bedingung, zusatz=""):
    ergebnisse.append(bool(bedingung))
    marke = BESTANDEN if bedingung else DURCHGEFALLEN
    print(f"{marke}{beschreibung}" + (f"  {zusatz}" if zusatz else ""))
    return bool(bedingung)


# ----------------------------------------------------------------------
# Das Ersatz-Star-CCM+
# ----------------------------------------------------------------------

ERSATZ = r'''
import os, subprocess, sys, time
from pathlib import Path

argv = sys.argv[1:]
fall = Path(os.environ.get("FSE_FALL", ""))
modus = os.environ.get("ERSATZ_MODUS", "ok")
(fall / "aufruf.txt").write_text("\n".join(argv), encoding="utf-8")
# Wie Star-CCM+: die Kommandozeile landet in der Ausgabe
print("Kommandozeile: " + " ".join(argv), flush=True)


def fse(text):
    print("[FSE] " + text, flush=True)


if len(argv) < 5 or argv[0] != "-batch" or argv[2] != "-np":
    fse("falscher Aufruf: " + " ".join(argv))
    sys.exit(2)
if not Path(argv[1]).is_file() or not Path(argv[-1]).is_file():
    fse("Makro oder Basis-Sim fehlt")
    sys.exit(2)
fse("Schritt 1/12 Kandidatenordner lesen")
werte = {}
for datei in fall.glob("*.txt"):
    for z in datei.read_text(encoding="utf-8", errors="replace").splitlines():
        z = z.split("#")[0]
        if "=" in z:
            k, v = z.split("=", 1)
            werte[k.strip()] = v.strip()
if not (fall / "geometrie.step").is_file():
    fse("geometrie.step fehlt")
    sys.exit(4)

if modus == "kein_ergebnis":
    fse("Schritt 6/12 Vernetzen")
    sys.exit(3)
if modus == "haengt":
    # Wie Star-CCM+: hinter dem Aufruf laeuft ein eigener Server-Prozess.
    kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    (fall / "kind.pid").write_text(str(kind.pid))
    fse("Schritt 7/12 Rechnen")
    time.sleep(600)
if modus == "langsam":
    fse("Schritt 7/12 Rechnen")
    time.sleep(3.0)
if modus == "parallel":
    # Wann gerechnet wurde und mit welcher Basis-Sim - fuer den Test, ob
    # wirklich mehrere gleichzeitig liefen und jeder seine Kopie hatte.
    beginn = time.time()
    fse("Schritt 7/12 Rechnen")
    time.sleep(2.0)
    (fall / "zeiten.txt").write_text(f"{beginn} {time.time()}\n{argv[-1]}\n", encoding="utf-8")

n = int(float(werte.get("anzahl_elemente", "1")))
sehnen = [float(werte.get(f"element_{i}_sehne_mm", 0)) / 1000 for i in range(1, n + 1)]
winkel = [float(werte.get(f"element_{i}_winkel_grad", 0)) for i in range(1, n + 1)]
abtrieb = sum(s * (1.0 + w / 40.0) for s, w in zip(sehnen, winkel))
widerstand = 0.02 + sum(s * (0.01 + (w / 100.0) ** 2) for s, w in zip(sehnen, winkel))
text = (f"status = ok\nabtrieb = {abtrieb:.6f}\nwiderstand = {widerstand:.6f}\n"
        f"konvergiert = ja\nbodenabstand_gelesen = {werte.get('bodenabstand_mm', '-')}\n")
if "sweep_anzahl" in werte:
    # Wie das Makro: je Konfiguration (Winkel) ein Satz konfig_<i>_...
    sweep_w = [float(x) for x in werte["sweep_winkel_grad"].split()]
    for i, w in enumerate(sweep_w, start=1):
        text += (f"konfig_{i}_winkel_grad = {w}\nkonfig_{i}_status = ok\n"
                 f"konfig_{i}_abtrieb = {abtrieb * (1 + w / 20.0):.6f}\n"
                 f"konfig_{i}_widerstand = {widerstand * (1 + w / 10.0):.6f}\n")
    text += f"sweep_konfigurationen = {len(sweep_w)}\n"
if modus == "fehler":
    text = "status = fehler\ngrund = 6/12 Vernetzen - Netz kaputt\n"
if modus == "unruhig":
    text += "cl_streuung = 0.07\ncd_streuung = 0.03\nstationaer = nein\n"
if modus == "ruhig":
    text += "cl_streuung = 0.001\ncd_streuung = 0.002\nstationaer = ja\n"
if modus == "fehler_mit_zahlen":
    text = ("status = fehler\ngrund = 10/12 Ergebnisse auslesen - Stroemung nicht zur Ruhe gekommen\n"
            "cl = -1.85\ncd = 0.36\nrueckstroemung = 0.28\n")
(fall / "ERGEBNIS.txt.tmp").write_text(text, encoding="utf-8")
os.replace(fall / "ERGEBNIS.txt.tmp", fall / "ERGEBNIS.txt")
fse("ERGEBNIS.txt geschrieben")
'''


def lebt(pid: int) -> bool:
    if sys.platform == "win32":
        # tasklist antwortet in der Konsolen-Codepage (Umlaute!). Mit
        # errors="replace" stoert ein unbekanntes Zeichen nicht mehr.
        aus = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                             capture_output=True, text=True,
                             errors="replace").stdout or ""
        return str(pid) in aus
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    # Ein beendeter, aber noch nicht abgeholter Prozess zaehlt nicht.
    try:
        status = Path(f"/proc/{pid}/status").read_text()
        return "zombie" not in status.lower()
    except OSError:
        return True


arbeit = Path(tempfile.mkdtemp(prefix="fse_star_"))
skript = arbeit / "ersatz_star.py"
skript.write_text(ERSATZ, encoding="utf-8")
if sys.platform == "win32":
    programm = arbeit / "starccm+.bat"
    programm.write_text(f'@"{sys.executable}" "{skript}" %*\r\n', encoding="ascii")
else:
    programm = arbeit / "starccm+"
    programm.write_text(f"#!/bin/sh\nexec \"{sys.executable}\" \"{skript}\" \"$@\"\n",
                        encoding="ascii")
    programm.chmod(0o755)
basis = arbeit / "basis.sim"
basis.write_text("Platzhalter", encoding="ascii")
makro = WURZEL / "tools" / "makros" / "FseFall.java"

einst = starccm.StarEinstellungen(programm=str(programm), simdatei=str(basis),
                                  makro=str(makro), kerne=2, zusatz=["-mesa"],
                                  zeitlimit_min=2.0)

print("Star-CCM+-Aufruf mit Ersatzprogramm")
print("=" * 62)

# ----------------------------------------------------------------------
print("\n-- Vor dem Start")

falsch = starccm.StarEinstellungen(programm=str(arbeit / "gibtsnicht"),
                                   simdatei=str(arbeit / "fehlt.sim"),
                                   makro=str(arbeit / "fehlt.java"))
probleme = starccm.pruefe_einrichtung(falsch)
pruefe("fehlendes Programm, Basis-Sim und Makro werden alle drei gemeldet",
       len(probleme) == 3 and "Star-CCM+ nicht gefunden" in probleme[0]
       and "Basis-Simulation" in probleme[1] and "Makro" in probleme[2],
       f"{len(probleme)} Meldungen")
pruefe("die Meldung sagt, wo man es eintraegt", "config/default.yaml" in probleme[0])
pruefe("mit richtigen Pfaden gibt es nichts zu meckern",
       starccm.pruefe_einrichtung(einst) == [])
pruefe("ohne Star-Einstellungen meldet der Treiber das vor dem Start",
       treiber.pruefe_einstellungen(treiber.Einstellungen(
           bewertung=treiber.BEWERTUNG_STARCCM, star=None)) != [])
pruefe("mit falschen Pfaden auch",
       len(treiber.pruefe_einstellungen(treiber.Einstellungen(
           bewertung=treiber.BEWERTUNG_STARCCM, star=falsch))) == 3)

aufruf = starccm.befehl(einst)
pruefe("der Aufruf hat die Form: Programm -batch Makro -np Kerne ... basis.sim",
       aufruf[1] == "-batch" and aufruf[2] == str(makro.resolve())
       and aufruf[3:5] == ["-np", "2"] and "-mesa" in aufruf
       and aufruf[-1] == str(basis.resolve()),
       " ".join(Path(a).name if os.sep in a else a for a in aufruf))

# ----------------------------------------------------------------------
# Ein Kandidatenordner aus einem echten Lauf
cfg = config.load(WURZEL / "config" / "default.yaml")
dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
lauf = schleife.Lauf(arbeit / "lauf", dna)
lauf.start(schleife.Laufkonfiguration(elemente=2, population=4, generationen=2,
                                      zufallszahl=3, bodenabstand_mm=60.0))
einzel = treiber.Einstellungen(bewertung=treiber.BEWERTUNG_STARCCM, star=einst)
erster = treiber.offene_kandidaten(lauf)[0]
treiber.geometrie_abarbeiten(erster, einzel)


def frisch(name):
    ziel = arbeit / name
    shutil.copytree(erster, ziel)
    return ziel


# ----------------------------------------------------------------------
print("\n-- Ein Kandidat")

os.environ["ERSATZ_MODUS"] = "ok"
ordner = frisch("fall_ok")
(ordner / "ERGEBNIS.txt").write_text("status = ok\nabtrieb = 99\n", encoding="utf-8")
ok, meldung = starccm.rechne_fall(ordner, einst)
werte = schleife.lies_ergebnis(ordner / "ERGEBNIS.txt")
pruefe("Star-CCM+ wird gestartet und liefert status = ok", ok and werte.get("status") == "ok",
       meldung)
pruefe("eine alte ERGEBNIS.txt wird vorher entfernt", werte.get("abtrieb") != 99,
       f"abtrieb = {werte.get('abtrieb')}")
pruefe("der Kandidatenordner kommt ueber FSE_FALL an",
       (ordner / "aufruf.txt").exists())
pruefe("die Uebersicht mit dem Bodenabstand ist dort lesbar",
       werte.get("bodenabstand_gelesen") == 60.0,
       f"bodenabstand_mm = {werte.get('bodenabstand_gelesen')}")
log = (ordner / "star.log").read_text(encoding="utf-8")
pruefe("star.log liegt im Kandidatenordner, mit Aufruf und [FSE]-Zeilen",
       "Aufruf:" in log and "[FSE] ERGEBNIS.txt geschrieben" in log)

KEY = "GEHEIMERKEY-1234-5678"
mit_key = dataclasses.replace(einst, zusatz=["-power", "-podkey", KEY,
                                             "-licpath", "1999@flex.cd-adapco.com"])
ordner = frisch("fall_lizenz")
ok, meldung = starccm.rechne_fall(ordner, mit_key)
log = (ordner / "star.log").read_text(encoding="utf-8")
uebergeben = (ordner / "aufruf.txt").read_text(encoding="utf-8").split("\n")
pruefe("der Power-on-Demand-Key geht an Star-CCM+, steht aber nicht in star.log",
       ok and KEY in uebergeben and KEY not in log
       and "-podkey *** -licpath 1999@flex.cd-adapco.com" in log
       and log.count("***") >= 2, "Aufruf-Zeile und Star-Ausgabe geschwaerzt")

os.environ["ERSATZ_MODUS"] = "kein_ergebnis"
ordner = frisch("fall_ohne")
ok, meldung = starccm.rechne_fall(ordner, einst)
werte = schleife.lies_ergebnis(ordner / "ERGEBNIS.txt")
pruefe("ohne ERGEBNIS.txt: Fehler mit dem letzten Schritt als Grund",
       not ok and werte.get("status") == "fehler"
       and "Schritt 6/12 Vernetzen" in str(werte.get("grund")),
       str(werte.get("grund"))[:90])

os.environ["ERSATZ_MODUS"] = "fehler"
ordner = frisch("fall_fehler")
ok, meldung = starccm.rechne_fall(ordner, einst)
pruefe("meldet das Makro selbst einen Fehler, kommt sein Grund durch",
       not ok and "Netz kaputt" in meldung, meldung)

# ----------------------------------------------------------------------
print("\n-- Wenn Star-CCM+ haengt")

os.environ["ERSATZ_MODUS"] = "haengt"
ordner = frisch("fall_haengt")
kurz = starccm.StarEinstellungen(**{**einst.__dict__, "zeitlimit_min": 0.1})
start = time.monotonic()
ok, meldung = starccm.rechne_fall(ordner, kurz)
dauer = time.monotonic() - start
pruefe("nach dem Zeitlimit wird abgebrochen", not ok and "Zeitlimit" in meldung
       and dauer < 30, f"{dauer:.1f} s fuer ein Limit von 6 s")
kind = int((ordner / "kind.pid").read_text()) if (ordner / "kind.pid").exists() else None
time.sleep(0.5)
pruefe("der Unterprozess (Star-Server) ist mit beendet - die Lizenz ist frei",
       kind is not None and not lebt(kind), f"PID {kind}")

ordner = frisch("fall_angehalten")
t0 = time.monotonic()
ok, meldung = starccm.rechne_fall(ordner, einst, abbrechen=lambda: time.monotonic() - t0 > 2.0)
kind = int((ordner / "kind.pid").read_text()) if (ordner / "kind.pid").exists() else None
time.sleep(0.5)
pruefe("Anhalten beendet die Rechnung sofort",
       meldung == starccm.ANGEHALTEN and time.monotonic() - t0 < 15,
       f"{time.monotonic() - t0:.1f} s")
pruefe("dabei bleibt keine ERGEBNIS.txt zurueck", not (ordner / "ERGEBNIS.txt").exists())
pruefe("und auch hier ist der Unterprozess beendet",
       kind is not None and not lebt(kind), f"PID {kind}")

# ----------------------------------------------------------------------
print("\n-- Die ganze Schleife, ein Kandidat nach dem anderen")

os.environ["ERSATZ_MODUS"] = "ok"
meldungen = []
ergebnis = treiber.fahre(lauf, einzel, melden=meldungen.append)
lauf.laden()
pruefe("der Lauf kommt mit Star-CCM+ als Bewertung bis zum Ende",
       ergebnis.get("fertig") is True, str(ergebnis.get("grund", ergebnis))[:80])
gen1 = sorted((arbeit / "lauf").glob("gen_001/kandidat_*"))
mit_log = [o for o in gen1 if (o / "star.log").exists()]
pruefe("jeder Kandidat hat sein eigenes star.log", len(mit_log) == len(gen1) == 4,
       f"{len(mit_log)} von {len(gen1)}")
gerechnet = [m for m in meldungen if ": fertig (" in m and "min)" in m]
pruefe("das Protokoll nennt die Rechendauer je Kandidat", len(gerechnet) >= 4,
       gerechnet[0].strip() if gerechnet else "-")
bester = lauf.zustand.get("bester") or {}
pruefe("der Algorithmus hat aus den Zahlen einen Besten bestimmt",
       float(bester.get("guete", 0)) > 0, f"Guete {bester.get('guete')}")

from OCP.Bnd import Bnd_Box                        # noqa: E402
from OCP.BRepBndLib import BRepBndLib              # noqa: E402
from OCP.STEPControl import STEPControl_Reader     # noqa: E402

from fse_aero import abgleich as _abgleich, solidworks as _solidworks  # noqa: E402


def schleife_werte(ordner):
    return _abgleich.lies_parameter(_solidworks.finde_uebersicht(ordner))


hoehen = []
for o in gen1:
    leser = STEPControl_Reader()
    leser.ReadFile(str(o / "geometrie.step"))
    leser.TransferRoots()
    k = Bnd_Box()
    BRepBndLib.Add_s(leser.OneShape(), k)
    # Die STEP behaelt die Nase im Ursprung; ueber der Strasse steht der
    # Fluegel, wenn das Makro ihn um nase_ueber_strasse_mm anhebt.
    nase = float(schleife_werte(o)["nase_ueber_strasse_mm"])
    hoehen.append(k.CornerMin().Y() + nase)
pruefe("jeder Kandidat steht mit seinem tiefsten Punkt 60 mm ueber der Strasse",
       all(abs(h - 60.0) < 0.1 for h in hoehen),
       ", ".join(f"{h:.2f}" for h in hoehen) + " mm")

# ----------------------------------------------------------------------
print("\n-- Mehrere Rechnungen gleichzeitig (HPC)")

zu_viel = dataclasses.replace(einst, gleichzeitig=4, kerne=(os.cpu_count() or 1))
pruefe("mehr Kerne verlangt, als der Rechner hat: Meldung vor dem Start",
       any("gleichzeitig 4" in p and "verkleinern" in p
           for p in starccm.pruefe_einrichtung(zu_viel)))
os.environ["ERSATZ_MODUS"] = "parallel"
treiber.STARTABSTAND_S = 0.3
zwei = treiber.Einstellungen(bewertung=treiber.BEWERTUNG_STARCCM,
                             star=dataclasses.replace(einst, gleichzeitig=2, kerne=1))
lauf3 = schleife.Lauf(arbeit / "lauf3", dna)
lauf3.start(schleife.Laufkonfiguration(elemente=1, population=4, generationen=1,
                                       zufallszahl=7, bodenabstand_mm=60.0))
meldungen = []
t0 = time.monotonic()
treiber.generation_abarbeiten(lauf3, zwei, melden=meldungen.append)
dauer = time.monotonic() - t0
k3 = sorted(lauf3.generationsordner().glob("kandidat_*"))
fertig = [o for o in k3 if (o / schleife.FLAGGE_FERTIG).exists()
          and schleife.lies_ergebnis(o / "ERGEBNIS.txt").get("status") == "ok"]
pruefe("alle 4 Kandidaten fertig und ok", len(fertig) == len(k3) == 4, f"{len(fertig)} von {len(k3)}")
spannen = []
benutzt = []
for o in k3:
    if (o / "zeiten.txt").exists():
        zeilen = (o / "zeiten.txt").read_text(encoding="utf-8").splitlines()
        a, e = map(float, zeilen[0].split())
        spannen.append((a, e))
        benutzt.append((o, Path(zeilen[1])))
hoechstens = max((sum(1 for a2, e2 in spannen if a2 <= a < e2) for a, _ in spannen), default=0)
pruefe("es rechnen wirklich zwei gleichzeitig - nie mehr als zwei",
       hoechstens == 2, f"hoechstens {hoechstens} gleichzeitig, {dauer:.1f} s fuer 4 x 2 s")
pruefe("jede Rechnung oeffnet ihre eigene Kopie der Basis-Sim",
       len(benutzt) == 4 and all(s.parent == o.resolve() and s.name == starccm.KOPIE_BASIS
                                 for o, s in benutzt),
       ", ".join(f"{o.name}/{s.name}" for o, s in benutzt[:2]))
pruefe("die Kopien sind danach wieder weg",
       not any((o / starccm.KOPIE_BASIS).exists() for o in k3))
pruefe("die Meldung nennt, wie viele gleichzeitig laufen",
       any("bis zu 2 gleichzeitig" in m for m in meldungen))

# ----------------------------------------------------------------------
print("\n-- Mehrere Lizenz-Schluessel (Lizenzdatei)")

lizenzen = arbeit / "lizenz_podkeys.txt"
lizenzen.write_text("# FSE Lizenzen\nKEYAAAA-1111\n\nKEYBBBB-2222  2   # darf zwei\n",
                    encoding="utf-8")
pruefe("Lizenzdatei gelesen: 2 Schluessel, 3 Plaetze, Kommentare ignoriert",
       starccm.lies_lizenzdatei(lizenzen) == [("KEYAAAA-1111", 1), ("KEYBBBB-2222", 2)])


class _Cfg:
    def __init__(self, werte):
        self.werte = werte

    def get(self, name, ersatz=None):
        return self.werte.get(name, ersatz)

    def path(self, name):
        return Path(self.werte[name])


_cpu = starccm.os.cpu_count
starccm.os.cpu_count = lambda: 64
auto = starccm.aus_config(_Cfg({"starccm.gleichzeitig": "auto", "starccm.kerne": 4,
                                "starccm.lizenz_datei": str(lizenzen)}))
pruefe("gleichzeitig: auto -> so viele wie Plaetze in der Datei (3)", auto.gleichzeitig == 3,
       str(auto.gleichzeitig))
starccm.os.cpu_count = lambda: 8
knapp = starccm.aus_config(_Cfg({"starccm.gleichzeitig": "auto", "starccm.kerne": 4,
                                 "starccm.lizenz_datei": str(lizenzen)}))
pruefe("gleichzeitig: auto -> aber nur so viele, wie Kerne reichen (8 / 4 = 2)",
       knapp.gleichzeitig == 2, str(knapp.gleichzeitig))
starccm.os.cpu_count = _cpu
ohne = starccm.aus_config(_Cfg({"starccm.gleichzeitig": "auto"}))
pruefe("gleichzeitig: auto ohne Lizenzdatei -> 1", ohne.gleichzeitig == 1, str(ohne.gleichzeitig))
zu_viele = dataclasses.replace(einst, gleichzeitig=5, kerne=1, lizenz_datei=str(lizenzen))
pruefe("mehr gleichzeitig als Plaetze: Meldung vor dem Start",
       any("nur 3 Platz" in p for p in starccm.pruefe_einrichtung(zu_viele)))
fehlt = dataclasses.replace(einst, lizenz_datei=str(arbeit / "gibtsnicht.txt"))
pruefe("Lizenzdatei fehlt: Meldung vor dem Start",
       any("Lizenzdatei nicht gefunden" in p for p in starccm.pruefe_einrichtung(fehlt)))
kaputt = arbeit / "lizenz_kaputt.txt"
kaputt.write_text("KEYCCCC-3333 viele\n", encoding="utf-8")
try:
    starccm.lies_lizenzdatei(kaputt)
    pruefe("Unsinn hinter dem Schluessel faellt auf", False)
except starccm.LizenzFehler as fehler:
    pruefe("Unsinn hinter dem Schluessel faellt auf - ohne den Schluessel zu nennen",
           "keine Zahl" in str(fehler) and "KEYCCCC" not in str(fehler), str(fehler))

os.environ["ERSATZ_MODUS"] = "parallel"
_cpu = starccm.os.cpu_count
starccm.os.cpu_count = lambda: 64     # dieser Testrechner hat evtl. nur 2 Kerne
drei = treiber.Einstellungen(bewertung=treiber.BEWERTUNG_STARCCM,
                             star=dataclasses.replace(einst, gleichzeitig=3, kerne=1,
                                                      zusatz=["-power", "-podkey", "ALTERKEY-9999",
                                                              "-licpath", "x@y", "-mesa"],
                                                      lizenz_datei=str(lizenzen)))
lauf5 = schleife.Lauf(arbeit / "lauf5", dna)
lauf5.start(schleife.Laufkonfiguration(elemente=1, population=6, generationen=1,
                                       zufallszahl=9, bodenabstand_mm=60.0))
treiber.generation_abarbeiten(lauf5, drei)
starccm.os.cpu_count = _cpu
k5 = sorted(lauf5.generationsordner().glob("kandidat_*"))
je_key = {}
logs_sauber = True
for o in k5:
    argv = (o / "aufruf.txt").read_text(encoding="utf-8").split("\n")
    key = argv[argv.index("-podkey") + 1]
    a, e = map(float, (o / "zeiten.txt").read_text(encoding="utf-8").splitlines()[0].split())
    je_key.setdefault(key, []).append((a, e))
    log = (o / "star.log").read_text(encoding="utf-8")
    logs_sauber &= ("KEY" not in log and "Lizenz: Schluessel" in log
                    and argv.count("-podkey") == 1 and "-mesa" in argv)
pruefe("alle 6 Kandidaten ok", all(schleife.lies_ergebnis(o / "ERGEBNIS.txt").get("status") == "ok"
                                   for o in k5) and len(k5) == 6)
pruefe("nur Schluessel aus der Datei benutzt (der alte aus zusatz nicht mehr)",
       set(je_key) <= {"KEYAAAA-1111", "KEYBBBB-2222"} and len(je_key) == 2, str(sorted(je_key)))


def _hoechstens(spannen):
    return max((sum(1 for a2, e2 in spannen if a2 <= a < e2) for a, _ in spannen), default=0)


pruefe("kein Schluessel traegt mehr Rechnungen als erlaubt (A: 1, B: 2)",
       _hoechstens(je_key.get("KEYAAAA-1111", [])) <= 1
       and _hoechstens(je_key.get("KEYBBBB-2222", [])) <= 2,
       f"A {_hoechstens(je_key.get('KEYAAAA-1111', []))}, B {_hoechstens(je_key.get('KEYBBBB-2222', []))}")
alle = [s for v in je_key.values() for s in v]
pruefe("es rechnen wirklich drei gleichzeitig", _hoechstens(alle) == 3, f"{_hoechstens(alle)}")
pruefe("star.log: Schluessel-Nummer statt Schluessel, andere Zusatzangaben bleiben", logs_sauber)

# ----------------------------------------------------------------------
print("\n-- Ablage (SharePoint): lokal rechnen, fertig ablegen")

os.environ["ERSATZ_MODUS"] = "ok"
ablageordner = arbeit / "sharepoint" / "06_Studien"
mit_ablage = treiber.Einstellungen(bewertung=treiber.BEWERTUNG_STARCCM,
                                   star=dataclasses.replace(einst, ablage=str(ablageordner)))
lauf6 = schleife.Lauf(arbeit / "lauf6", dna)
lauf6.start(schleife.Laufkonfiguration(elemente=1, population=3, generationen=1,
                                       zufallszahl=10, bodenabstand_mm=60.0))
gen6 = lauf6.generationsordner()
meldungen = []
treiber.eine_generation(lauf6, mit_ablage, melden=meldungen.append)
k6 = sorted(gen6.glob("kandidat_*"))
studie6 = ablageordner / f"{lauf6.zustand['begonnen'][:10]}_lauf6"
drueben = [studie6 / gen6.name / o.name for o in k6]
pruefe("jeder fertige Kandidat liegt vollstaendig in der Ablage (star.log, STEP, ERGEBNIS)",
       len(k6) == 3 and all((d / "star.log").exists() and (d / "geometrie.step").exists()
                            and (d / "ERGEBNIS.txt").exists() for d in drueben),
       str(drueben[0]) if drueben else "-")
pruefe("lokal bleiben nur die kleinen Dateien: ERGEBNIS.txt, Flaggen, Merker",
       all((o / "ERGEBNIS.txt").exists() and (o / schleife.FLAGGE_FERTIG).exists()
           and (o / "ABGELEGT.txt").exists() and not (o / "star.log").exists()
           and not (o / "geometrie.step").exists() for o in k6),
       ", ".join(sorted(x.name for x in k6[0].iterdir())) if k6 else "-")
pruefe("lauf.json und Auswertung des Laufs auch in der Ablage, Ordner JJJJ-MM-TT_Name",
       (studie6 / schleife.ZUSTANDSDATEI).exists(), str(studie6.name))
pruefe("die Schleife hat trotzdem alle Zahlen (aus dem lokalen ERGEBNIS.txt)",
       all(schleife.lies_ergebnis(o / "ERGEBNIS.txt").get("status") == "ok" for o in k6)
       and any("in der Ablage" in m for m in meldungen))

# Ablage nicht erreichbar: Kandidat bleibt lokal, nichts geht verloren
blockiert = arbeit / "keine_ablage.txt"
blockiert.write_text("ich bin eine Datei, kein Ordner", encoding="utf-8")
weg = treiber.Einstellungen(bewertung=treiber.BEWERTUNG_STARCCM,
                            star=dataclasses.replace(einst, ablage=str(blockiert / "x")))
lauf7 = schleife.Lauf(arbeit / "lauf7", dna)
lauf7.start(schleife.Laufkonfiguration(elemente=1, population=2, generationen=1,
                                       zufallszahl=11, bodenabstand_mm=60.0))
meldungen = []
treiber.generation_abarbeiten(lauf7, weg, melden=meldungen.append)
k7 = sorted(lauf7.generationsordner().glob("kandidat_*"))
pruefe("Ablage nicht erreichbar: Kandidat fertig, alles bleibt lokal, Meldung",
       all((o / schleife.FLAGGE_FERTIG).exists() and (o / "star.log").exists()
           and not (o / "ABGELEGT.txt").exists() for o in k7)
       and any("bleibt lokal" in m for m in meldungen), "; ".join(meldungen[-2:]))
from fse_aero import ablage as ablage_modul  # noqa: E402
nach = ablage_modul.nachholen(lauf7.ordner, arbeit / "ablage_spaeter")
pruefe("spaeter nachgeholt, sobald die Ablage da ist",
       nach == 2 and all((o / "ABGELEGT.txt").exists() for o in k7), f"{nach} nachgeholt")

# Gescheiterter Kandidat: Zahlen der Rechnung bleiben in ERGEBNIS.txt
os.environ["ERSATZ_MODUS"] = "fehler_mit_zahlen"
lauf8 = schleife.Lauf(arbeit / "lauf8", dna)
lauf8.start(schleife.Laufkonfiguration(elemente=1, population=1, generationen=1,
                                       zufallszahl=12, bodenabstand_mm=60.0))
treiber.generation_abarbeiten(lauf8, treiber.Einstellungen(bewertung=treiber.BEWERTUNG_STARCCM,
                                                           star=einst))
w8 = schleife.lies_ergebnis(sorted(lauf8.generationsordner().glob("kandidat_*"))[0] / "ERGEBNIS.txt")
pruefe("gescheitert (Stroemung unruhig): cl und rueckstroemung bleiben in ERGEBNIS.txt",
       w8.get("status") == "fehler" and w8.get("cl") == -1.85 and w8.get("rueckstroemung") == 0.28
       and "nicht zur Ruhe" in str(w8.get("grund")), str(w8)[:160])

# ----------------------------------------------------------------------
print("\n-- Stroemung, die nicht zur Ruhe kommt (seit 13.11.: Nebenbedingung)")

eins = treiber.Einstellungen(bewertung=treiber.BEWERTUNG_STARCCM, star=einst)
for modus, name in (("unruhig", "lauf9"), ("ruhig", "lauf10")):
    os.environ["ERSATZ_MODUS"] = modus
    lauf = schleife.Lauf(arbeit / name, dna)
    lauf.start(schleife.Laufkonfiguration(elemente=1, population=2, generationen=2,
                                          zufallszahl=13, bodenabstand_mm=60.0))
    treiber.generation_abarbeiten(lauf, eins)
    lauf.sammle_ergebnisse()
    pop = lauf.zustand["population"]
    if modus == "unruhig":
        pruefe("unruhig: Kandidat fertig (nicht gescheitert), aber unzulaessig wegen cl_streuung",
               all(e["status"] == "fertig" and e.get("zulaessig") is False
                   and "cl_streuung < 0.05" in e.get("verletzt", []) for e in pop),
               str([(e["status"], e.get("zulaessig"), e.get("verletzt")) for e in pop]))
    else:
        pruefe("ruhig: zulaessig", all(e["status"] == "fertig" and e.get("zulaessig") is True
                                       for e in pop), str([(e["status"], e.get("zulaessig")) for e in pop]))
alt = schleife.Laufkonfiguration(elemente=1, population=2, generationen=1, schwankung_max=None)
pruefe("schwankung_max = None schaltet es ab",
       schleife.Lauf._bedingungen_pruefen(alt, {"cl_streuung": 0.5}) == ([], 0.0))

# ----------------------------------------------------------------------
print("\n-- Gleiches Erbgut nicht zweimal rechnen (Elite)")

os.environ["ERSATZ_MODUS"] = "ok"
lauf11 = schleife.Lauf(arbeit / "lauf11", dna)
lauf11.start(schleife.Laufkonfiguration(elemente=1, population=4, generationen=3, elite=2,
                                        zufallszahl=14, bodenabstand_mm=60.0))
meldungen = []
treiber.eine_generation(lauf11, eins, melden=meldungen.append)
gen2 = lauf11.generationsordner()
elite = [e for e in lauf11.zustand["population"] if e["herkunft"].get("art") == "elite"]
el_ordner = [lauf11.kandidatenordner(int(e["nummer"])) for e in elite]
pruefe("Elite der naechsten Generation: Ergebnis sofort uebernommen (FERTIG, uebernommen_von)",
       len(elite) == 2 and all((o / schleife.FLAGGE_FERTIG).exists()
                               and str(schleife.lies_ergebnis(o / "ERGEBNIS.txt")
                                       .get("uebernommen_von", "")).startswith("G01-K")
                               for o in el_ordner)
       and any("Ergebnis uebernommen" in m for m in meldungen), "; ".join(meldungen[-1:]))
treiber.generation_abarbeiten(lauf11, eins)
gerechnet = [o.name for o in sorted(gen2.glob("kandidat_*")) if (o / "aufruf.txt").exists()]
pruefe("nur die neuen Kandidaten gehen durch Star-CCM+ (2 von 4)",
       len(gerechnet) == 2 and not any((o / "aufruf.txt").exists() for o in el_ordner),
       ", ".join(gerechnet))
lauf11.sammle_ergebnisse()
pruefe("uebernommene Kandidaten zaehlen normal mit (fertig, gleiche Guete wie das Vorbild)",
       all(e["status"] == "fertig" for e in lauf11.zustand["population"]))
aus = schleife.Lauf(arbeit / "lauf12", dna)
aus.start(schleife.Laufkonfiguration(elemente=1, population=4, generationen=3, elite=2,
                                     zufallszahl=14, bodenabstand_mm=60.0, wiederverwenden=False))
treiber.eine_generation(aus, eins)
pruefe("wiederverwenden=False: alles wird neu gerechnet",
       not any((o / schleife.FLAGGE_FERTIG).exists() for o in aus.generationsordner().glob("kandidat_*")))

os.environ["ERSATZ_MODUS"] = "langsam"
lauf4 = schleife.Lauf(arbeit / "lauf4", dna)
lauf4.start(schleife.Laufkonfiguration(elemente=1, population=3, generationen=1,
                                       zufallszahl=8, bodenabstand_mm=60.0))
t0 = time.monotonic()
weiter = treiber.generation_abarbeiten(lauf4, zwei, abbrechen=lambda: time.monotonic() - t0 > 1.5)
k4 = sorted(lauf4.generationsordner().glob("kandidat_*"))
pruefe("Anhalten beendet alle laufenden Rechnungen, keiner gilt als gescheitert",
       weiter is False and len(k4) == 3 and time.monotonic() - t0 < 2.9
       and not any((o / schleife.FLAGGE_FERTIG).exists() for o in k4),
       f"{time.monotonic() - t0:.1f} s")
os.environ["ERSATZ_MODUS"] = "ok"
treiber.generation_abarbeiten(lauf4, zwei)
pruefe("beim Fortsetzen werden alle drei gerechnet",
       len(k4) == 3 and all(schleife.lies_ergebnis(o / "ERGEBNIS.txt").get("status") == "ok" for o in k4))

# ----------------------------------------------------------------------
print("\n-- Anhalten mitten in der Schleife")

os.environ["ERSATZ_MODUS"] = "langsam"
lauf2 = schleife.Lauf(arbeit / "lauf2", dna)
lauf2.start(schleife.Laufkonfiguration(elemente=1, population=3, generationen=1,
                                       zufallszahl=5))
t0 = time.monotonic()
ergebnis = treiber.fahre(lauf2, einzel, abbrechen=lambda: time.monotonic() - t0 > 1.5)
k1 = arbeit / "lauf2" / "gen_001" / "kandidat_01"
pruefe("der Lauf meldet sich als angehalten", ergebnis.get("abgebrochen") is True)
pruefe("der unterbrochene Kandidat ist NICHT als gescheitert abgehakt",
       not (k1 / schleife.FLAGGE_FERTIG).exists() and not (k1 / "ERGEBNIS.txt").exists())
ergebnis = treiber.fahre(lauf2, einzel)
werte = schleife.lies_ergebnis(k1 / "ERGEBNIS.txt") if (k1 / "ERGEBNIS.txt").exists() else {}
pruefe("beim Fortsetzen wird er neu gerechnet", werte.get("status") == "ok",
       f"status = {werte.get('status')}")

# ----------------------------------------------------------------------
print("\n-- Anstellwinkel-Sweep: eine Rechnung je Variante, Konfigurationen darin")

os.environ["ERSATZ_MODUS"] = "ok"
ablage_sw = arbeit / "sharepoint_sweep"
sweep_einst = treiber.Einstellungen(
    bewertung=treiber.BEWERTUNG_STARCCM,
    star=dataclasses.replace(einst, ablage=str(ablage_sw), gleichzeitig=2, kerne=1))
lauf_sw = schleife.Lauf(arbeit / "lauf_sweep", dna)
lauf_sw.start(schleife.Laufkonfiguration(elemente=1, population=2, generationen=2,
                                         zufallszahl=14, bodenabstand_mm=60.0,
                                         sweep_winkel=[-1, 0, 1.5]))
gen_sw = lauf_sw.generationsordner()
meldungen = []
treiber.eine_generation(lauf_sw, sweep_einst, melden=meldungen.append)
k_sw = sorted(gen_sw.glob("kandidat_*"))
werte_sw = schleife.lies_ergebnis(k_sw[0] / "ERGEBNIS.txt")
pruefe("eine Rechnung je Kandidat, Makro-Ersatz las die Sweep-Zeilen der Uebersicht",
       werte_sw.get("sweep_konfigurationen") == 3 and "konfig_3_abtrieb" in werte_sw,
       str({k: v for k, v in werte_sw.items() if k.startswith("sweep")}))
pruefe("Kandidat: repraesentativ +1,5 Grad (hoechster Abtrieb), sweep.csv",
       werte_sw.get("repraesentant_winkel_grad") == 1.5 and (k_sw[0] / "sweep.csv").exists(),
       schleife.kernwerte_text(werte_sw))
studie_sw = ablage_sw / f"{lauf_sw.zustand['begonnen'][:10]}_lauf_sweep" / gen_sw.name
pruefe("Ablage: star.log und sweep.csv je Kandidat; sweep.csv bleibt auch lokal",
       all((studie_sw / k.name / "star.log").exists() and (studie_sw / k.name / "sweep.csv").exists()
           and (k / "sweep.csv").exists() for k in k_sw))
pruefe("naechste Generation angelegt", lauf_sw.generation == 2)

shutil.rmtree(arbeit, ignore_errors=True)

print("\n" + "=" * 62)
bestanden = sum(ergebnisse)
print(f"{bestanden} von {len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if bestanden == len(ergebnisse) else 1)
