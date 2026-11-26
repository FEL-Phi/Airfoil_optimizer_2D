"""Zentrale Ergebnistabelle ueber alle Laeufe schreiben (fse_aero/sammeltabelle.py).

Aufruf:
    python tools/ergebnistabelle.py --ziel ORDNER [--wurzel ORDNER ...]

Ohne --wurzel sucht es dort, wo auch das AeroTool sucht: laeufe/,
dd_framework/02_Projekte, starccm: ablage aus der Konfiguration und die
Ordner in der Umgebungsvariable FSE_STUDIEN.
Am einfachsten: 04_Testlauf_ML\\Ergebnistabelle_erstellen.bat doppelklicken.
"""
import argparse
import os
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import sammeltabelle  # noqa: E402


def standard_wurzeln() -> list[Path]:
    w = [WURZEL / "laeufe", WURZEL / "dd_framework" / "02_Projekte"]
    w += [Path(t.strip()) for t in os.environ.get("FSE_STUDIEN", "").split(os.pathsep) if t.strip()]
    try:
        from fse_aero import config
        ablage = config.load(WURZEL / "config" / "default.yaml", root=WURZEL).get("starccm.ablage", "")
        if ablage:
            w.append(Path(str(ablage)))
    except Exception:  # noqa: BLE001
        pass
    return w


def main() -> int:
    z = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    z.add_argument("--ziel", required=True, help="Ordner fuer die Tabellen")
    z.add_argument("--wurzel", action="append", default=[], help="zusaetzlicher Suchordner")
    a = z.parse_args()
    wurzeln = standard_wurzeln() + [Path(w) for w in a.wurzel]
    print("Suche Laeufe in:")
    for w in wurzeln:
        print(f"  {w}" + ("" if Path(w).exists() else "   (gibt es nicht)"))
    print()
    r = sammeltabelle.erstellen(wurzeln, Path(a.ziel))
    print(f"\n{r['laeufe']} Laeufe, {r['varianten']} Varianten, {r['spalten']} Spalten -> {r['ziel']}")
    print(f"  {sammeltabelle.DATEI_VARIANTEN}\n  {sammeltabelle.DATEI_LAEUFE}")
    print(f"  {sammeltabelle.DATEI_EXCEL}" if r["excel"] else
          "  (Excel nicht geschrieben - openpyxl fehlt: VOR_DEM_TEST_pruefen.bat ausfuehren)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
