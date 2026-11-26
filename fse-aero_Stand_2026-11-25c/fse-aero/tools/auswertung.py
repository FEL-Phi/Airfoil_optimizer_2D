"""Statistische Auswertung von Laeufen (fse_aero/statistik.py).

Aufruf:
    python tools/auswertung.py --ziel ORDNER [LAUFORDNER ...] [--wurzel ORDNER ...] [--nur TEXT ...]

Ohne LAUFORDNER sucht es alle Laeufe dort, wo auch die Ergebnistabelle sucht.
Mit --nur werden nur Laeufe genommen, deren Pfad den Text enthaelt
(z. B. --nur v4_relativ --nur Gross). Ergebnis: Statistik.html (Doppelklick),
statistik.md, kennzahlen.json und die Bilder.
Am einfachsten: 04_Testlauf_ML\\Statistik_erstellen.bat doppelklicken.
"""
import argparse
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(WURZEL / "tools"))

from fse_aero import statistik  # noqa: E402
from fse_aero.aeroview import daten  # noqa: E402
from ergebnistabelle import standard_wurzeln  # noqa: E402


def main() -> int:
    z = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    z.add_argument("laeufe", nargs="*", help="Laufordner (ohne: alle gefundenen)")
    z.add_argument("--ziel", required=True, help="Ordner fuer Bericht und Bilder")
    z.add_argument("--wurzel", action="append", default=[], help="zusaetzlicher Suchordner")
    z.add_argument("--nur", action="append", default=[], help="nur Laeufe, deren Pfad diesen Text enthaelt")
    a = z.parse_args()
    if a.laeufe:
        ordner = [Path(o) for o in a.laeufe]
    else:
        wurzeln = standard_wurzeln() + [Path(w) for w in a.wurzel]
        ordner = sorted(daten.laeufe_finden(wurzeln), key=lambda p: p.stat().st_mtime)
    if a.nur:
        ordner = [o for o in ordner if any(t.lower() in str(o).lower() for t in a.nur)]
    if not ordner:
        print("Keine Laeufe gefunden.")
        return 1
    print(f"Werte {len(ordner)} Laeufe aus ...")
    r = statistik.auswerten(ordner, Path(a.ziel))
    print(f"\nFertig: {r['laeufe']} Laeufe -> {Path(r['ziel']) / 'Statistik.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
