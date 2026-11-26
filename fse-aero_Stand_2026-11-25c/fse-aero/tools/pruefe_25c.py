"""Pruefung 25c: VOR_DEM_TEST_pruefen haengt nicht mehr (WS0X 25.11.2026).

Auf dem Uni-PC brachen pruefe_dd, pruefe_aeroview und pruefe_23e an einem
Sonderzeichen ab (Ausgabe in eine Leitung = cp1252), und pruefe_25a lief nicht
zu Ende. Geprueft wird hier:
  - pruefe_alles gibt den Pruefungen UTF-8, auch wenn das Fenster cp1252 hat
  - eine Pruefung, die einen Hintergrundprozess hinterlaesst, haelt pruefe_alles
    nicht auf
  - eine haengende Pruefung wird nach dem Zeitlimit samt Kind beendet
  - unter Windows startet die echte Startdatei in der Pruefung nicht mehr, und
    eine abgelehnte Aufgabe hinterlaesst keinen leeren Auftrag
"""
import os
import sys
import tempfile
import time
import types
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(WURZEL / "tools"))

ergebnisse = []


def pruefe(text, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"  [{'ok' if ok else '!!'}] {text}" + (f"  ({info})" if info else ""), flush=True)


import pruefe_alles as PA  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="fse_25c_"))

print("-- Sonderzeichen")
sonder = tmp / "sonder.py"
sonder.write_text("print('Delta \\u0394C_D/\\u0394C_L, Pfeil \\u2192, Grad \\u00b0')\n", encoding="utf-8")
alt_enc = os.environ.get("PYTHONIOENCODING")
os.environ["PYTHONIOENCODING"] = "cp1252"          # wie das Fenster auf WS0X
try:
    rc, aus, err, abgelaufen = PA.pruefung_laufen(str(sonder))
finally:
    if alt_enc is None:
        os.environ.pop("PYTHONIOENCODING", None)
    else:
        os.environ["PYTHONIOENCODING"] = alt_enc
pruefe("Pruefung druckt \u0394 und \u2192 ohne Absturz, Text kommt heil an",
       rc == 0 and "\u0394C_D" in aus and "\u2192" in aus and not abgelaufen, (err or aus)[-200:])

print("\n-- Hintergrundprozess haelt nicht auf")
enkel = tmp / "enkel.py"
enkel.write_text(
    "import subprocess, sys, os\n"
    "kw = {'start_new_session': True} if os.name != 'nt' else "
    "{'creationflags': 0x00000008 | 0x00000200}\n"
    "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(40)'], **kw)\n"
    "print('fertig')\n", encoding="utf-8")
t0 = time.monotonic()
rc, aus, err, abgelaufen = PA.pruefung_laufen(str(enkel))
dauer = time.monotonic() - t0
pruefe("Pruefung mit Hintergrundprozess ist nach Sekunden fertig (nicht nach 40 s)",
       rc == 0 and "fertig" in aus and dauer < 20, f"{dauer:.1f} s")

print("\n-- Zeitlimit")
haengt = tmp / "haengt.py"
pidfile = tmp / "kind.pid"
haengt.write_text(
    "import subprocess, sys, time\n"
    "k = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
    f"open(r'{pidfile}', 'w').write(str(k.pid))\n"
    "print('haenge', flush=True)\n"
    "time.sleep(120)\n", encoding="utf-8")
alt_limit = PA.ZEITLIMIT_S
PA.ZEITLIMIT_S = 5
t0 = time.monotonic()
try:
    rc, aus, err, abgelaufen = PA.pruefung_laufen(str(haengt))
finally:
    PA.ZEITLIMIT_S = alt_limit
dauer = time.monotonic() - t0
time.sleep(1.0)
from fse_aero import aufgaben as A  # noqa: E402

kind = int(pidfile.read_text()) if pidfile.exists() else None
pruefe("haengende Pruefung nach dem Limit beendet, als Fehler gezaehlt",
       abgelaufen and rc != 0 and dauer < 40 and "haenge" in aus, f"{dauer:.1f} s")
pruefe("... samt dem Prozess, den sie gestartet hat", kind is not None and not A._pid_lebt(kind))
pruefe("Zeitlimit sinnvoll (10-30 min)", 600 <= PA.ZEITLIMIT_S <= 1800, PA.ZEITLIMIT_S)

print("\n-- Echte Rechnung startet in der Pruefung nicht (Windows nachgestellt)")
os.environ["FSE_ARBEIT"] = str(tmp / "FSE_Testlauf")
a = A.aufgabe("hpc_test")
lauf = A.Lauf(tmp / "P", tmp / "P" / "L", "lokal")
(tmp / "P" / "L" / "03_Ergebnisse").mkdir(parents=True)
(tmp / "P" / "aufbau.json").write_text("{}", encoding="utf-8")
w = {"test": "B0", "lauf": lauf, "kandidaten": "", "beste": 1, "winkel": "", "parallel": 1,
     "bewertung": "starccm"}
echt_os = A.os
A.os = types.SimpleNamespace(name="nt", environ=os.environ)
vorher = len(A.auftraege())
try:
    A.starten(a, w, testlauf=tmp / "ohne_startdatei")
    meldung = ""
except RuntimeError as f:
    meldung = str(f)
except Exception as f:                                  # noqa: BLE001
    meldung = f"anderer Fehler: {f!r}"
finally:
    A.os = echt_os
pruefe("Windows ohne Aufgabe_starten.bat: klare Meldung, kein leerer Auftrag",
       A.START_BAT in meldung and len(A.auftraege()) == vorher, meldung[:120])
quelle = (WURZEL / "tools" / "pruefe_25a.py").read_text(encoding="utf-8")
pruefe("pruefe_25a startet die echte Rechnung nur ohne Startdatei, wartet hoechstens 5 min",
       'testlauf=ohne_bat)' in quelle and "def warten(auftrag, sekunden=300)" in quelle
       and "startet nicht" in quelle)

import shutil  # noqa: E402

shutil.rmtree(tmp, ignore_errors=True)
n_ok = sum(ergebnisse)
print(f"\n{n_ok}/{len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if n_ok == len(ergebnisse) else 1)
