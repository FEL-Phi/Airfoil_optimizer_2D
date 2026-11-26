"""Fuehrt einen Auftrag aus dem AeroTool aus (Reiter "Tests", 25.11.2026).

    python tools/aufgabe.py <Auftragsordner>/auftrag.json

Startet den Befehl aus auftrag.json (ein Werkzeug unter tools/ mit seinen
Argumenten) mit demselben Python, schreibt alles, was er ausgibt, in
protokoll.log und den Zustand in zustand.json:

    {"pid": ..., "kind_pid": ..., "start": ..., "ende": ..., "rueckgabe": 0,
     "zustand": "laeuft" | "fertig" | "fehler"}

pid ist dieser Prozess - Anhalten im AeroTool beendet ihn samt allem, was er
gestartet hat (taskkill /T bzw. Prozessgruppe), also auch Star-CCM+.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent


def _schreiben(datei: Path, daten: dict) -> None:
    tmp = datei.with_name(datei.name + ".tmp")
    tmp.write_text(json.dumps(daten, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, datei)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    auftrag_datei = Path(argv[0])
    ordner = auftrag_datei.parent
    auftrag = json.loads(auftrag_datei.read_text(encoding="utf-8"))
    zustand_datei = ordner / "zustand.json"
    protokoll = ordner / "protokoll.log"
    befehl = list(auftrag.get("befehl") or [])
    zustand = {"pid": os.getpid(), "start": time.time(), "zustand": "laeuft",
               "befehl": befehl}
    _schreiben(zustand_datei, zustand)
    if not befehl:
        zustand.update({"zustand": "fehler", "ende": time.time(), "rueckgabe": 2})
        _schreiben(zustand_datei, zustand)
        return 2
    umgebung = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    skript = Path(befehl[0])
    if not skript.is_absolute():
        skript = WURZEL / skript
    with protokoll.open("a", encoding="utf-8", newline="") as log:
        log.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {auftrag.get('titel', '')}\n"
                  f"Befehl: {Path(sys.executable).name} {' '.join(befehl)}\n\n")
        log.flush()
        try:
            kind = subprocess.Popen([sys.executable, str(skript), *befehl[1:]], cwd=str(WURZEL),
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, env=umgebung,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as fehler:
            log.write(f"Start gescheitert: {fehler}\n")
            zustand.update({"zustand": "fehler", "ende": time.time(), "rueckgabe": 1})
            _schreiben(zustand_datei, zustand)
            return 1
        zustand["kind_pid"] = kind.pid
        _schreiben(zustand_datei, zustand)
        for roh in kind.stdout:              # Zeile fuer Zeile, damit das AeroTool mitlesen kann
            log.write(roh.decode("utf-8", errors="replace").replace("\r\n", "\n"))
            log.flush()
        rueckgabe = kind.wait()
        log.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] "
                  + ("Fertig." if rueckgabe == 0 else f"Beendet mit Fehler (Rueckgabe {rueckgabe}).") + "\n")
    zustand.update({"zustand": "fertig" if rueckgabe == 0 else "fehler", "ende": time.time(),
                    "rueckgabe": rueckgabe})
    _schreiben(zustand_datei, zustand)
    return rueckgabe


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
