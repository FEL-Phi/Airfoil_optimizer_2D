"""Pruefung Werkzeug 25a (Wuensche Marco 25.11.2026).

  GUI   AeroTool passt sich dem Bildschirm an (Startgroesse, schmale Kopfzeile,
        umbrechende Leisten, Seitenspalten, Rollbereich) - Fenster muss auf
        1024 x 600 passen, ohne dass etwas rechts herausragt
  BAT   Startdateien ohne Pfade in (...)-Bloecken (WS0X: "OneDrive - stud.phwt.de (1)"),
        Fenster bleibt offen, neue Aufgabe_starten.bat
  TESTS Reiter "Tests": Aufgaben finden Laeufe, bauen den richtigen Befehl,
        laufen (Schnellbewertung ohne Star-CCM+) durch, Anhalten, Netzstudie N1
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(WURZEL / "tools"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["FSE_AEROTOOL_PRUEFUNG"] = "1"

arbeit = Path(tempfile.mkdtemp(prefix="fse_25a_"))
os.environ["FSE_ARBEIT"] = str(arbeit / "FSE_Testlauf")
os.environ["FSE_PROJEKTE"] = str(arbeit / "lokal" / "02_Projekte")
os.environ["FSE_LIZENZDATEI"] = str(arbeit / "FSE_Testlauf" / "lizenz_podkey.txt")
# SharePoint nachgebaut - mit Klammern im Pfad wie auf WS0X
sp = arbeit / "OneDrive - stud.phwt.de (1)" / "Saison_2027" / "03_Simulation"
testlauf = sp / "02_ML-Werkzeug" / "04_Testlauf_ML"
testlauf.mkdir(parents=True)
os.environ["FSE_TESTLAUF"] = str(testlauf)
for name in ("DD_Lauf_starten.bat", "Aufgabe_starten.bat"):
    shutil.copy(WURZEL / "start_dateien" / "04_Testlauf_ML" / name, testlauf / name)

ergebnisse = []


def pruefe(text, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"  [{'ok' if ok else '!!'}] {text}" + (f"  ({info})" if info else ""))


# ----------------------------------------------------------------------
print("-- BAT: Startdateien")
import bat_pruefen  # noqa: E402

ordner = WURZEL / "start_dateien" / "04_Testlauf_ML"
funde = [f for d in sorted(ordner.glob("*.bat")) for f in bat_pruefen.pruefen(d)]
pruefe("keine Pfad-Variablen in (...)-Bloecken, nur CRLF", not funde, "; ".join(funde[:3]))
probe = arbeit / "probe.bat"
probe.write_bytes(b'@echo off\r\nif not defined X (\r\n    echo Fehlt in %PROJEKTORDNER%.\r\n)\r\n')
pruefe("Gegenprobe: der alte Fehler aus _projekt_finden.bat wird erkannt",
       any("PROJEKTORDNER" in f for f in bat_pruefen.pruefen(probe)))
pf = (ordner / "_projekt_finden.bat").read_text(encoding="cp1252")
pruefe("_projekt_finden.bat: Sprungmarken statt Bloecke", "goto :pf_projekt_da" in pf
       and "if not defined LAUF (" not in pf)
fenster = [d.name for d in ordner.glob("*.bat")
           if d.name in ("HPC_Tests_starten.bat", "HPC_einrichten.bat", "Mehrfachbewertung_starten.bat",
                         "Statistik_erstellen.bat", "Stufe2_anlegen.bat", "Unruhe_nachrechnen.bat",
                         "Ergebnistabelle_erstellen.bat")
           and 'cmd /k call "%~f0" --im-fenster' in d.read_text(encoding="cp1252")]
pruefe("Doppelklick-Dateien halten das Fenster offen (cmd /k)", len(fenster) == 7, ", ".join(fenster))
ab = (ordner / "Aufgabe_starten.bat").read_text(encoding="cp1252")
pruefe("Aufgabe_starten.bat: Lizenz, config, Basis-Sim, start.log, tools\\aufgabe.py",
       all(t in ab for t in ('call "%~dp0_lizenz.bat"', "_config_setzen.py", 'basis.sim"',
                             "start.log", 'tools\\aufgabe.py "%AUFTRAG%"', "FSE_SIM_NAME")))

# ----------------------------------------------------------------------
print("\n-- GUI: Groesse aus dem Bildschirm")
from PySide6.QtCore import QRect, QSize  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QWidget  # noqa: E402
from fse_aero.aeroview import anpassung  # noqa: E402

r, maxi = anpassung.startgeometrie(QRect(0, 0, 1366, 728))
pruefe("Laptop 1366 x 768 (Taskleiste ab): maximiert, ganzer freier Bereich", maxi and r == QRect(0, 0, 1366, 728))
r, maxi = anpassung.startgeometrie(QRect(0, 0, 2560, 1400))
pruefe("grosser Bildschirm: 1560 x 940, mittig", not maxi and r.size() == QSize(1560, 940)
       and r.center().x() in (1279, 1280))
r, maxi = anpassung.startgeometrie(QRect(0, 0, 1920, 1040), gemerkt=QRect(100, 80, 1200, 800))
pruefe("gemerkte Groesse, wenn sie auf den Bildschirm passt", not maxi and r == QRect(100, 80, 1200, 800))
r, maxi = anpassung.startgeometrie(QRect(0, 0, 1366, 728), gemerkt=QRect(100, 80, 1700, 1000))
pruefe("gemerkte Groesse vom grossen Monitor gilt auf dem Laptop nicht", maxi)
b = anpassung.SeitenTeiler.breiten(1500, (210, 290), (330, 380), 360)
pruefe("Seitenspalten: genug Platz -> Wunschbreiten, Bild den Rest", b == [290, 830, 380], str(b))
b = anpassung.SeitenTeiler.breiten(900, (210, 290), (330, 380), 360)
pruefe("wenig Platz -> Seitenspalten schmaler, nie unter Minimum, Bild >= 360",
       b[0] >= 210 and b[2] >= 330 and b[1] >= 360 and sum(b) == 900, str(b))

qa = QApplication.instance() or QApplication([])
feld = QWidget()
fl = anpassung.FlussLayout(feld, abstand=10, zeilenabstand=6)
for t in ("Velocity", "Nah", "Als Vergleich A merken", "Nachrechnen (.sim) ..."):
    fl.addWidget(QPushButton(t))
breit = fl.hoehe_fuer(2000)
schmal = fl.hoehe_fuer(200)
pruefe("Knopfleiste bricht um: schmal mehr Zeilen, Mindestbreite = breitester Knopf",
       schmal > 2 * breit and fl.minimumSize().width() == max(
           fl.itemAt(i).minimumSize().width() for i in range(fl.count())), f"{breit} / {schmal}")

from fse_aero.aeroview import app as aero  # noqa: E402

fenster_ = aero.AeroTool(None)
fenster_.show()
qa.processEvents()
pruefe("Fenster laesst sich schmal machen (unter 900 px statt 1617)",
       fenster_.minimumSizeHint().width() < 900, str(fenster_.minimumSizeHint()))
ragt = []
for (w, h) in ((1024, 600), (1280, 680)):
    fenster_.resize(w, h)
    qa.processEvents()
    for i, name in enumerate(aero.SEITEN):
        fenster_._seite(i)
        qa.processEvents()
        rolle = fenster_.seiten.widget(i)
        seite = rolle.widget()
        if seite.width() > rolle.viewport().width() + 1:
            ragt.append(f"{name}@{w}: {seite.width()} > {rolle.viewport().width()}")
pruefe("Alle Seiten passen bei 1024 x 600 und 1280 x 680 in die Breite", not ragt, "; ".join(ragt))
fenster_.resize(1024, 600)
qa.processEvents()
pruefe("Kopfzeile schmal: ohne Untertitel und Wortmarke, kurze Knoepfe",
       not fenster_.untertitel.isVisible() and not fenster_.wortmarke.isVisible()
       and fenster_.neuknopf.text() == "↻")
fenster_.resize(1600, 960)
qa.processEvents()
pruefe("breit: alles wieder da", fenster_.untertitel.isVisible() and fenster_.neuknopf.text() == "↻  Neu laden")
pruefe("Reiter 'Tests' vorhanden", aero.SEITEN[aero.SEITE_TESTS] == "Tests")

# ----------------------------------------------------------------------
print("\n-- TESTS: Probelauf mit Phis Framework (Schnellbewertung)")
fw = arbeit / "fw"
projekte = fw / "02_Projekte"
r = subprocess.run([sys.executable, str(WURZEL / "tools" / "dd_projekt_anlegen.py"), "Probe",
                    "--bewertung", "panel", "--optimierung", "ziel", "--ziel-cl", "2",
                    "--population", "4", "--kinder", "2", "--generationen", "1",
                    "--projekte", str(projekte)], capture_output=True, text=True)
pruefe("Projekt angelegt", r.returncode == 0, (r.stderr or "")[-300:])
from fse_aero import aufgaben as A, dd_lauf  # noqa: E402

sg = dd_lauf.Startgeneration(projekte / "Probe")
sg.erzeugen()
sg.speichern()
shutil.copytree(WURZEL / "dd_framework" / "01_Framework", fw / "01_Framework",
                ignore=shutil.ignore_patterns("__pycache__"))
r = subprocess.run([sys.executable, "01_Framework/main.py", "--config", "02_Projekte/Probe/config.json"],
                   cwd=fw, capture_output=True, text=True, timeout=1200)
pruefe("Probelauf gerechnet", r.returncode == 0, (r.stdout + r.stderr)[-300:])
# wie v5: das Projekt liegt im SharePoint (Pfad mit Klammern)
(sp / "03_Studien").mkdir(parents=True)
shutil.copytree(projekte / "Probe", sp / "03_Studien" / "Probe")
laeufe = A.laeufe_finden(testlauf)
pruefe("Lauf im SharePoint gefunden (Pfad mit '(1)')", len(laeufe) == 1 and laeufe[0].ort == "SharePoint"
       and "(1)" in str(laeufe[0].lauf), str([l.anzeige for l in laeufe]))
lauf = laeufe[0]
zeilen = list(csv.DictReader(open(lauf.lauf / "03_Ergebnisse" / "evaluations.csv", encoding="utf-8-sig"),
                             delimiter=";"))
erster = zeilen[0]["candidate_id"]


def warten(auftrag, sekunden=300):
    # Schnellbewertung: jede Aufgabe ist in Sekunden fertig. Hat aufgabe.py nach
    # 60 s noch nicht einmal zustand.json geschrieben, startet es gar nicht -
    # dann nicht minutenlang weiterwarten (WS0X 25.11.2026: Pruefung hing).
    beginn = time.time()
    while time.time() - beginn < sekunden:
        st = auftrag.status()
        if st in ("fertig", "fehler", "angehalten", "abgebrochen"):
            return st
        if st == "wartet" and time.time() - beginn > 60:
            return "startet nicht (kein zustand.json nach 60 s)"
        time.sleep(1.0)
    return f"nach {sekunden} s nicht fertig"


a = A.aufgabe("hpc_test")
w = {"test": "B0", "lauf": lauf, "kandidaten": "", "beste": 1, "winkel": "", "parallel": 1,
     "bewertung": "panel", "basis_ordner": str(sp)}
befehl = a.befehl(w)
pruefe("Befehl Test B0: hpc_tests.py mit aufbau, lauf, --beste, --bewertung panel",
       befehl[:3] == ["tools/hpc_tests.py", "--test", "B0"] and "--beste" in befehl
       and str(lauf.projekt / "aufbau.json") in befehl and befehl[-2:] == ["--bewertung", "panel"],
       " ".join(befehl[-6:]))
pruefe("Startbereit, Schaetzung 1 Rechnung", not A.fehlt(a, w) and a.rechnungen(w) == 1)
# Echte Rechnung (Star-CCM+) hier NIE wirklich starten: unter Windows wuerde sonst
# Aufgabe_starten.bat in einem minimierten Fenster laufen (WS0X 25.11.2026) -
# geprueft wird nur die Ablehnung: Linux -> nur Windows; Windows -> ohne Startdatei.
ohne_bat = arbeit / "ohne_startdatei"
ohne_bat.mkdir()
vorher = len(A.auftraege())
try:
    A.starten(a, dict(w, bewertung="starccm"), testlauf=ohne_bat)
    abgelehnt = False
except RuntimeError as f:
    abgelehnt = ("Windows" in str(f)) if os.name != "nt" else (A.START_BAT in str(f))
pruefe("Echte Rechnung: klare Meldung (Linux: nur Windows; Windows: Startdatei fehlt), kein leerer Auftrag",
       abgelehnt and len(A.auftraege()) == vorher)
au = A.starten(a, w, testlauf=testlauf)
st = warten(au)
erg = Path(au.daten["ergebnis"])
pruefe("B0 laeuft durch (Zustand fertig, Ergebnis_B0.txt im Lauf)", st == "fertig"
       and (erg / "Ergebnis_B0.txt").exists(), f"{st}: {au.protokoll()[-400:]}")
pruefe("Protokoll mitgeschrieben (Befehl, Fertig.)", "hpc_tests.py" in au.protokoll() and "Fertig." in au.protokoll())

print("\n-- TESTS: Netzstudie N1")
n1 = A.aufgabe("netzstudie")
w1 = {"lauf": lauf, "kandidaten": erster, "beste": 1, "winkel": "0", "rezepte": "", "parallel": 2,
      "bewertung": "panel", "basis_ordner": str(sp)}
pruefe("N1: 4 Stufen = 4 Rechnungen, Befehl mit --test N1 --winkel 0",
       n1.rechnungen(w1) == 4 and n1.befehl(w1)[1:3] == ["--test", "N1"]
       and "--winkel" in n1.befehl(w1))
au1 = A.starten(n1, w1, testlauf=testlauf)
st1 = warten(au1)
txt = Path(au1.daten["ergebnis"], "Ergebnis_N1.txt")
inhalt = txt.read_text(encoding="utf-8") if txt.exists() else ""
pruefe("N1 laeuft durch, vergleicht mit seiner Stufe 2_basis, Spalte Zellen",
       st1 == "fertig" and "Stufe 2_basis" in inhalt and "Zellen" in inhalt, f"{st1}: {au1.protokoll()[-300:]}")
rezepte = arbeit / "rezepte"
rezepte.mkdir()
(rezepte / "a_basis.txt").write_text("lauf_max_schritte = 5000\n", encoding="utf-8")
(rezepte / "b_fein.txt").write_text("# fein\nregel_groesse_mm.Airfoil = 1.2\n", encoding="utf-8")
import hpc_tests  # noqa: E402

t = hpc_tests.mit_rezepten(hpc_tests.TESTS["N1"], rezepte)
pruefe("eigene Rezepte: je Datei eine Stufe, 'basis' ist Referenz, Bemerkungen weg",
       list(t.varianten) == ["a_basis", "b_fein"] and t.vergleich_variante == "a_basis"
       and t.varianten["b_fein"]["netzrezept"] == ["regel_groesse_mm.Airfoil = 1.2"])
pruefe("--winkel 0 gilt fuer alle Stufen",
       all(v["winkel"] == [0.0] for v in hpc_tests.mit_winkeln(t, "0").varianten.values()))
pruefe("Rezept-Ordner fehlt -> nicht startbereit",
       bool(A.fehlt(n1, dict(w1, rezepte=str(arbeit / "gibtsnicht")))))

print("\n-- TESTS: Mehrfachbewertung, Unruhe, Stufe 2, Anhalten")
m = A.aufgabe("mehrfach")
wm = {"lauf": lauf, "anzahl": 1, "kandidaten": "", "hoehen": "40, 45", "winkel": "0",
      "hoehe_je_winkel": "tiefster_punkt", "kipppunkt": False, "parallel": 2, "bewertung": "panel"}
bm = m.befehl(wm)
pruefe("Mehrfachbewertung: Hoehen/Winkel sauber, 2 Rechnungen",
       "--hoehen" in bm and bm[bm.index("--hoehen") + 1] == "40,45" and m.rechnungen(wm) == 2)
aum = A.starten(m, wm, testlauf=testlauf)
stm = warten(aum)
pruefe("Mehrfachbewertung laeuft durch", stm == "fertig", f"{stm}: {aum.protokoll()[-300:]}")
u = A.aufgabe("unruhe")
auu = A.starten(u, {"lauf": lauf}, testlauf=testlauf)
stu = warten(auu, 300)
pruefe("Unruhe nachrechnen (ohne Star-CCM+) laeuft", stu == "fertig", f"{stu}: {auu.protokoll()[-300:]}")
s2 = A.aufgabe("stufe2")
ws = {"lauf": lauf, "anzahl": 2, "kandidaten": "", "name": "Probe Stufe2!", "population": 4, "kinder": 2,
      "generationen": 1, "seed": 1, "bodenabstand": 0}
pruefe("Stufe 2: Name bereinigt, Ziel unter den lokalen Projekten",
       s2.ergebnis(ws) == Path(os.environ["FSE_PROJEKTE"]) / "Probe_Stufe2_")
aus2 = A.starten(s2, ws, testlauf=testlauf)
st2 = warten(aus2, 300)
pruefe("Stufe 2 legt das Projekt an", st2 == "fertig" and (s2.ergebnis(ws) / "aufbau.json").exists(),
       f"{st2}: {aus2.protokoll()[-300:]}")
pruefe("neues Projekt erscheint bei den Laeufen nicht (noch kein Lauf)",
       len(A.laeufe_finden(testlauf)) == 1)

# Anhalten: ein langer Auftrag (Python-Schleife) wird samt Kind beendet
lang = A.auftrag_anlegen(A.Aufgabe("probe", "Probe lang", "x", "", [],
                                   lambda w: ["-c", "import time; print('start', flush=True); time.sleep(600)"],
                                   star=False), {})
daten = lang.daten
daten["befehl"] = ["tools/_schlafen.py"]
(WURZEL / "tools" / "_schlafen.py").write_text("import time\nprint('start', flush=True)\ntime.sleep(600)\n",
                                              encoding="utf-8")
(lang.ordner / A.AUFTRAG).write_text(json.dumps(daten), encoding="utf-8")
try:
    A._direkt(lang)
    for _ in range(50):
        if lang.status() == "laeuft" and lang.zustand.get("kind_pid"):
            break
        time.sleep(0.2)
    kind = lang.zustand.get("kind_pid")
    pruefe("langer Auftrag laeuft", lang.status() == "laeuft" and kind)
    A.anhalten(lang)
    time.sleep(1.5)
    pruefe("Anhalten beendet Auftrag UND Kind (Star-CCM+)", lang.status() == "angehalten"
           and not A._pid_lebt(kind) and not A._pid_lebt(lang.zustand.get("pid")))
finally:
    (WURZEL / "tools" / "_schlafen.py").unlink(missing_ok=True)

liste = A.auftraege()
pruefe("Auftragsliste: neueste zuerst, alle 6", len(liste) == 6 and liste[0].ordner == lang.ordner)

print("\n-- TESTS: Reiter im AeroTool")
from fse_aero.aeroview.aufgaben_seite import AufgabenSeite  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402

seite = AufgabenSeite(lambda: {}, QSettings("DeefholtDynamics", "AeroToolPruefung"),
                      lambda: lauf.lauf)
pruefe("Seite: erste Aufgabe gewaehlt, Lauf vorgewaehlt",
       seite._aufgabe is not None and seite._aufgabe.schluessel == "hpc_test"
       and seite.werte().get("lauf") == lauf)
pruefe("Seite: Auftraege aus dem Ordner (auch nach Neustart des Tools)", seite.auftragsliste.count() == 6)
seite._felder["test"][1].setCurrentIndex(seite._felder["test"][1].findData("B4"))
w4 = seite.werte()
pruefe("B4 ohne Basis-Kopie: Feld Basis sichtbar, Starten gesperrt",
       not seite._felder["basis"][1].isHidden() and not seite.k_start.isEnabled())
seite._felder["bewertung"][1].setCurrentIndex(1)
pruefe("Schnellbewertung: Basis-Sim/Kerne ausgeblendet, Starten frei",
       seite.star_feld.isHidden() and seite.k_start.isEnabled(), str(w4.get("test")))

shutil.rmtree(arbeit, ignore_errors=True)
n_ok = sum(ergebnisse)
print(f"\n{n_ok}/{len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if n_ok == len(ergebnisse) else 1)
