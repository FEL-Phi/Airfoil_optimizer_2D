"""
Ein Befehl, der alles nachrechnet.

Wozu das hier gut ist
---------------------
Dieses Programm soll von Jahrgang zu Jahrgang weitergereicht werden. Wer es
uebernimmt, war bei keiner einzigen Entscheidung dabei und kennt keine der
Fallen, die hier umgangen wurden. Er braucht deshalb vor allem eines: eine
Moeglichkeit, in zwei Minuten festzustellen, ob das Ding noch tut, was es
soll - bevor er anfaengt, etwas daran zu aendern, und noch einmal danach.

Genau das ist dieser Befehl:

    python tools/pruefe_alles.py

Er sieht zuerst nach, ob die Umgebung ueberhaupt stimmt, und laesst dann alle
Zahlenproben der Reihe nach laufen. Am Ende steht eine einzige Zeile, die
sagt, ob alles in Ordnung ist.

Was eine rote Zeile bedeutet
----------------------------
Jede einzelne Pruefung sagt im Klartext, was sie erwartet hat und was
herauskam. Steht eine davon auf [!!], ist das kein Grund zur Panik: In der
Regel ist eine Annahme nicht mehr gueltig, die vor Jahren richtig war. Die
Pruefung nennt die Datei und die Zahl - damit laesst sich das nachvollziehen,
auch ohne den Rest des Programms zu kennen.

Was NICHT geprueft wird
-----------------------
Alles, was ausserhalb dieses Rechners liegt: das SolidWorks-Makro,
Star-CCM+ selbst, der HPC. Das Java-Makro fuer Star-CCM+ laeuft hier gegen
eine Attrappe (pruefe_makro.py, braucht einen Java-Compiler) - das prueft
seinen Ablauf, aber nicht, ob es die Befehle in eurer Star-CCM+-Version
genau so gibt. Das zeigt NetBeans mit den echten Star-CCM+-Bibliotheken. Ob das echte CAD richtig baut, beantwortet nicht dieser
Befehl, sondern der Abgleich an einem echten Kandidaten:

    python -m fse_aero.cli abgleich <Kandidatenordner>
"""

import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent

# Laenger darf eine einzelne Pruefung nicht brauchen (die langsamste braucht auf
# WS0X knapp 2 min). Haengt eine, wird sie samt allem, was sie gestartet hat,
# beendet und als FEHLER gezaehlt - statt dass das Fenster ewig wartet.
ZEITLIMIT_S = 15 * 60


def _baum_beenden(proz: subprocess.Popen) -> None:
    """Pruefung samt Kindern beenden (Windows: taskkill /T, sonst Prozessgruppe)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proz.pid), "/T", "/F"], capture_output=True,
                           timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.killpg(proz.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proz.kill()
        proz.wait(timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass


def pruefung_laufen(datei: str):
    """Eine Pruefung ausfuehren -> (rueckgabe, stdout, stderr, zeit_abgelaufen).

    Ausgabe in Dateien statt in eine Leitung (Pipe): Startet eine Pruefung
    Hintergrundprozesse, haelt unter Windows sonst ein Enkel die Leitung offen
    und subprocess.run wartet ewig. Die Pruefungen schreiben UTF-8 - unter
    Windows waere es sonst cp1252, und Zeichen wie Delta oder Pfeil brachen
    pruefe_dd, pruefe_aeroview und pruefe_23e ab (WS0X 25.11.2026).
    """
    umgebung = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    with tempfile.TemporaryDirectory(prefix="fse_pruefe_") as tmp:
        aus_pfad, err_pfad = Path(tmp, "aus.txt"), Path(tmp, "err.txt")
        with open(aus_pfad, "wb") as aus, open(err_pfad, "wb") as err:
            extra = ({"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
                     if os.name == "nt" else {"start_new_session": True})
            proz = subprocess.Popen([sys.executable, str(WURZEL / "tools" / datei)], cwd=WURZEL,
                                    stdin=subprocess.DEVNULL, stdout=aus, stderr=err, env=umgebung,
                                    **extra)
            abgelaufen = False
            try:
                rueckgabe = proz.wait(timeout=ZEITLIMIT_S)
            except subprocess.TimeoutExpired:
                abgelaufen = True
                _baum_beenden(proz)
                rueckgabe = -1
        lesen = lambda q: q.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n")
        return rueckgabe, lesen(aus_pfad), lesen(err_pfad), abgelaufen

# Reihenfolge ist nicht beliebig: von innen nach aussen. Wer die Geometrie
# kaputt macht, soll das in pruefe_aero sehen und nicht erst ganz am Ende in
# der Kettenpruefung, wo es sich als irgendein Folgefehler zeigt.
PRUEFUNGEN = [
    ("pruefe_aero.py", "Panelverfahren - Umstroemung, Auftrieb, Bodeneffekt"),
    ("pruefe_export.py", "Export - die STEP, mit echtem CAD-Kern gegengelesen"),
    ("pruefe_optimierung.py", "Genetischer Algorithmus - Erbgut, Grenzen, Auswahl"),
    ("pruefe_kern.py", "STEP aus Python - Spline, Profilkoerper, AP214, Bodenabstand"),
    ("pruefe_abgleich.py", "Abgleich - misst eine STEP gegen die Vorgabe nach"),
    ("pruefe_abschluss.py", "Stillstandsabbruch und Abschlussbericht eines Laufs"),
    ("pruefe_bauraum.py", "Bauraum - 580 mm lang, 30 bis 350 mm ueber der Strasse"),
    ("pruefe_studie.py", "Treiber und Studienfenster - die Kette und ihre Sichtscheibe"),
    ("pruefe_kette.py", "Die ganze Kette - Export, CAD, Abgleich, Bewertung, naechste Generation"),
    ("pruefe_starccm.py", "Star-CCM+ starten, Zeitlimit, Anhalten - mit Ersatzprogramm"),
    ("pruefe_makro.py", "Das Star-CCM+-Makro FseFall.java - gegen eine Attrappe"),
    ("pruefe_sweep.py", "Anstellwinkel-Sweep: Konfigurationen, repraesentativer Winkel"),
    ("pruefe_dd.py", "Phis Framework (dd_framework) + Werkstatt + Baubarkeit - ganzer kleiner Lauf"),
    ("pruefe_aeroview.py", "AeroTool - Variantenansicht: Datenmodell und Fenster"),
    ("pruefe_wand.py", "Wandwerte (Makro V24) - y+-Ort und Abloesung je Element"),
    ("pruefe_vorschlaege.py", "Vorschlaege V1-V8 (23.11.2026): Laenge, Winkel, Unruhe, Grenzen, Gurney, HPC-Tests"),
    ("pruefe_hpc.py", "Rechnen auf dem HPC - ssh/scp/Slurm gegen eine Attrappe"),
    ("pruefe_23b.py", "Werkzeug 23b: Pareto (V3), Bodenabstand, Kantenradien T 2.4.1 (V12), Stufe 2 (V7)"),
    ("pruefe_23e.py", "Werkzeug 23e: Literatur-Startentwuerfe (V13), Faustregel dC_D/dC_L <= 3"),
    ("pruefe_25a.py", "Werkzeug 25a: kleine Bildschirme, Startdateien (Klammern im Pfad), Reiter Tests"),
    ("pruefe_25b.py", "Werkzeug 25b: Cp-/Wand-/Profil-Grafiken scharf beim Hineinzoomen (Vektor), Cp-PNG 3000 px"),
    ("pruefe_25c.py", "Werkzeug 25c: diese Pruefung selbst - Sonderzeichen, Zeitlimit, nichts haengt"),
]


def umgebung_pruefen() -> list[str]:
    """Stimmen Python und die Zusatzpakete? Sonst ist alles Weitere sinnlos."""
    klagen = []

    if sys.version_info < (3, 10):
        klagen.append(
            f"Python {sys.version_info.major}.{sys.version_info.minor} ist zu alt - "
            "gebraucht wird mindestens 3.10, getestet ist 3.11")

    pakete = {
        "numpy": "Rechnen - ohne das laeuft gar nichts",
        "scipy": "Interpolation und Suchbaeume",
        "matplotlib": "die Diagramme",
        "yaml": "die Konfigurationsdatei (Paketname PyYAML)",
    }
    for name, wofuer in pakete.items():
        try:
            __import__(name)
        except ImportError:
            klagen.append(f"Paket '{name}' fehlt - {wofuer}")

    try:
        __import__("OCP")
    except ImportError as fehler:
        text = str(fehler)
        if "Anwendungssteuerung" in text or "Application Control" in text:
            klagen.append(
                "Der CAD-Kern (cadquery-ocp) ist installiert, aber Windows blockiert ihn:\n"
                f"        {text}\n"
                "        Ursache ist meist Smart App Control. Pruefen unter: Windows-Sicherheit ->\n"
                "        App- und Browsersteuerung -> Smart App Control-Einstellungen.\n"
                "        Auf einem Rechner der Hochschule/Firma: die IT fragen.")
        elif "DLL" in text:
            klagen.append(
                "Der CAD-Kern (cadquery-ocp) ist installiert, startet aber nicht:\n"
                f"        {text}\n"
                "        Meist fehlt das Microsoft Visual C++ Redistributable.\n"
                "        Laden und installieren: https://aka.ms/vs/17/release/vc_redist.x64.exe\n"
                "        Danach diese Pruefung noch einmal starten.")
        else:
            klagen.append(
                "Paket 'cadquery-ocp' fehlt oder startet nicht - der CAD-Kern, mit dem\n"
                "        STEP-Dateien gegengelesen werden.\n"
                f"        Meldung: {text}\n"
                "        pip install cadquery-ocp")

    modell = WURZEL / "data" / "processed" / "profil_dna.npz"
    if not modell.exists():
        klagen.append(
            f"Das gelernte Modell fehlt ({modell.name}).\n"
            "        Erst 'python -m fse_aero.cli alles' laufen lassen - das "
            "liest die Rohprofile ein und lernt die Profil-DNA.")

    return klagen


def main() -> int:
    # Im Fenster nie an einem Sonderzeichen scheitern (Windows-Konsole/Umleitung)
    for strom in (sys.stdout, sys.stderr):
        try:
            strom.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    print()
    print("FSE Aero - alles nachrechnen")
    print("=" * 70)

    klagen = umgebung_pruefen()
    if klagen:
        print("\nDie Umgebung stimmt noch nicht:\n")
        for klage in klagen:
            print(f"  [!!]  {klage}")
        print("\nDas laesst sich nicht sinnvoll pruefen, solange das offen ist.")
        return 2
    print(f"Umgebung in Ordnung (Python {sys.version_info.major}."
          f"{sys.version_info.minor}, alle Pakete da, Modell gelernt).")

    ergebnisse = []
    for datei, wofuer in PRUEFUNGEN:
        print(flush=True)
        print("-" * 70)
        print(f"{datei}")
        print(f"  {wofuer}")
        print("-" * 70)

        print(f"  laeuft ... (seit {time.strftime('%H:%M:%S')})", flush=True)
        begonnen = time.monotonic()
        rueckgabe, stdout, stderr, abgelaufen = pruefung_laufen(datei)
        dauer = time.monotonic() - begonnen
        lauf = subprocess.CompletedProcess([datei], rueckgabe, stdout, stderr)
        if abgelaufen:
            lauf.stdout = (stdout.rstrip() + f"\n\n  [!!] Nach {ZEITLIMIT_S // 60} min abgebrochen - "
                           "diese Pruefung haengt. Bitte die Ausgabe oben an Claude schicken.\n")

        # Von einer bestandenen Pruefung genuegt die Schlusszeile. Geht etwas
        # schief, wird alles gezeigt - dann will man ja gerade die Einzelheiten.
        #
        # OpenCascade schreibt beim Schreiben jeder Datei ein paar Zeilen
        # Eigenlob dazwischen. Die wuerden das Ergebnis verdecken, also
        # werden sie beim Zusammenfassen uebergangen.
        laerm = ("***", "** ", " Step File", "Total number", "Warning:",
                 "**** ERR")
        zeilen = [z for z in lauf.stdout.strip().splitlines()
                  if z.strip() and not z.lstrip().startswith(laerm)]
        if lauf.returncode == 0:
            for zeile in zeilen[-2:]:
                print(zeile)
        else:
            print(lauf.stdout.rstrip())
            if lauf.stderr.strip():
                print(lauf.stderr.rstrip(), file=sys.stderr)

        print(f"  ({dauer:.0f} s)")
        uebersprungen = any("Uebersprungen" in z for z in zeilen[-3:])
        ergebnisse.append((datei, lauf.returncode == 0, uebersprungen))

    print()
    print("=" * 70)
    bestanden = [d for d, ok, sprung in ergebnisse if ok and not sprung]
    gesprungen = [d for d, ok, sprung in ergebnisse if ok and sprung]
    gefallen = [d for d, ok, _ in ergebnisse if not ok]

    for datei, ok, sprung in ergebnisse:
        marke = "FEHLER    " if not ok else (
            "(uebersprungen)" if sprung else "bestanden ")
        print(f"  {marke:15s}  {datei}")

    print()
    if not gefallen:
        satz = f"Alles in Ordnung - {len(bestanden)} von {len(ergebnisse)} " \
               "Pruefungen bestanden"
        if gesprungen:
            satz += (f", {len(gesprungen)} uebersprungen "
                     f"({', '.join(gesprungen)}) - der Grund steht oben")
        print(satz + ".")
        return 0

    print(f"{len(gefallen)} von {len(ergebnisse)} Pruefungen sind gefallen: "
          + ", ".join(gefallen))
    print("Die Einzelheiten stehen oben. Jede Pruefung nennt die Zahl, die sie")
    print("erwartet hat, und die, die herauskam.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
