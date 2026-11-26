"""Einen Kandidaten aus Phis DD-Framework rechnen (Werkstatt).

Wird von dd_framework (process_manager, simulation.command) aufgerufen:

    python tools/dd_kandidat.py --aufbau <projekt>/aufbau.json \
           <variantenordner> <Parameter.txt> <Simulation_Completed.flag>

Erfolg: Postprocessing.txt und zuletzt das Flag, Rueckgabe 0.
Fehler: FEHLER.txt mit Grund, kein Flag, Rueckgabe 1.
Siehe fse_aero/werkstatt.py.
"""
import argparse
import sys
import traceback
from datetime import datetime
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import werkstatt  # noqa: E402


def _aufraeumen(ordner: Path) -> None:
    """Hilfsdateien in Unterordner (19.11.2026) - darf nie etwas kaputtmachen."""
    try:
        werkstatt.aufraeumen(ordner)
    except Exception:                      # noqa: BLE001
        pass


def main() -> int:
    z = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    z.add_argument("--aufbau", required=True)
    z.add_argument("--bewertung", choices=werkstatt.BEWERTUNGEN, default=None,
                   help="ueberschreibt die Bewertung aus aufbau.json")
    z.add_argument("ordner")
    z.add_argument("parameter")
    z.add_argument("flag")
    a = z.parse_args()
    ordner = Path(a.ordner)
    log = ordner / "werkstatt.log"

    def melden(text: str) -> None:
        zeile = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}"
        print(zeile, flush=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(zeile + "\n")

    try:
        werkstatt.kandidat_rechnen(Path(a.aufbau), ordner, Path(a.parameter),
                                   melden=melden, bewertung=a.bewertung)
    except werkstatt.WerkstattFehler as fehler:
        melden(f"gescheitert: {fehler}")
        werkstatt.fehler_melden(ordner, str(fehler))
        _aufraeumen(ordner)
        return 1
    except Exception as fehler:            # nichts darf ein Flag hinterlassen
        melden(f"Programmfehler: {type(fehler).__name__}: {fehler}")
        werkstatt.fehler_melden(ordner, traceback.format_exc())
        _aufraeumen(ordner)
        return 1
    _aufraeumen(ordner)
    werkstatt.fertig_melden(Path(a.flag), ordner)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
