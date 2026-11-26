"""Prueft Windows-Startdateien (.bat) auf Stellen, die mit Klammern im Pfad
abstuerzen (Fehler auf WS0X, 25.11.2026).

Hintergrund: cmd.exe setzt %VARIABLE% ein, BEVOR es einen (...)-Block liest.
Steht in der Variablen ein Pfad mit Klammern - auf WS0X liegt SharePoint unter
"C:\\Users\\WS0X\\OneDrive - stud.phwt.de (1)\\..." -, beendet die ")" aus "(1)"
den Block zu frueh. cmd bricht dann die GANZE Datei ab, ohne etwas anzuzeigen;
das Fenster blitzt nur kurz auf.

Gemeldet wird jede %VAR%-Stelle ausserhalb von Anfuehrungszeichen innerhalb
eines (...)-Blocks, ausser die Variable steht in SICHER (kein Pfad). Ausserdem
Zeilen nur mit LF statt CRLF.

    python tools/bat_pruefen.py <Ordner oder Dateien>   -> Exitcode 1 bei Funden
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# Variablen ohne Pfad darin (Zahlen, Namen, Schalter)
SICHER = {"TEST", "PARALLEL", "KERNE", "BEWERTUNG", "KANDIDATEN", "PROJEKT", "HOEHEN", "WINKEL",
          "KIPPPUNKT", "SIM_NAME", "PY", "ERRORLEVEL", "FSE_FRAGEN", "FORMEN", "NAME", "LIZENZ_TEXT",
          "FSE_PODKEY", "ZIPSTAND", "ALTSTAND", "ANZAHL", "MODUS", "SYSTEMROOT"}
VAR = re.compile(r"%([A-Za-z_][A-Za-z0-9_]*)(?::[^%]*)?%")


def _ohne_anfuehrung(zeile: str) -> str:
    """Zeile mit Inhalt in "..." durch Leerzeichen ersetzt (Klammern dort sind harmlos)."""
    aus, drin = [], False
    for z in zeile:
        if z == '"':
            drin = not drin
            aus.append(z)
        else:
            aus.append(" " if drin else z)
    return "".join(aus)


def pruefen(datei: Path) -> list[str]:
    roh = datei.read_bytes()
    funde = []
    n_lf = roh.count(b"\n") - roh.count(b"\r\n")
    if n_lf:
        funde.append(f"{datei.name}: {n_lf} Zeile(n) nur mit LF statt CRLF")
    text = roh.decode("cp1252", errors="replace").replace("\r\n", "\n")
    tiefe = 0
    for nr, zeile in enumerate(text.split("\n"), 1):
        z = zeile.strip()
        if not z or z.lower().startswith(("rem ", "rem\t", "::")) or z.lower() == "rem":
            continue
        sichtbar = _ohne_anfuehrung(zeile)
        # ^( und ^) sind maskiert; "echo(" ist nur eine Schreibweise von echo
        sichtbar = sichtbar.replace("^(", "  ").replace("^)", "  ")
        sichtbar = re.sub(r"(?i)\becho\(", "echo ", sichtbar)
        # Inhalt bis zum ersten oeffnenden Block dieser Zeile ist ausserhalb
        for m in VAR.finditer(sichtbar):
            name = m.group(1).upper()
            vorher = sichtbar[:m.start()]
            offen = tiefe + vorher.count("(") - vorher.count(")")
            if offen > 0 and name not in SICHER and not name.startswith("~"):
                funde.append(f"{datei.name}:{nr}: %{m.group(1)}% steht ungeschuetzt in einem "
                             f"(...)-Block - bei Klammern im Pfad bricht die Datei ab")
        tiefe += sichtbar.count("(") - sichtbar.count(")")
        tiefe = max(tiefe, 0)
    return funde


def main(argv: list[str]) -> int:
    dateien = []
    for a in argv or ["."]:
        p = Path(a)
        dateien += sorted(p.glob("*.bat")) if p.is_dir() else [p]
    funde = [f for d in dateien for f in pruefen(d)]
    for f in funde:
        print(f)
    print(f"{len(dateien)} Datei(en) geprueft, {len(funde)} Fund(e)")
    return 1 if funde else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
