"""Stufe 2 (V7, Gen-Sperre): Formen der besten Entwuerfe einfrieren, nur die Lage neu suchen.

    python tools/dd_stufe2.py Frontfluegel_v6 --anzahl 5
    python tools/dd_stufe2.py Frontfluegel_v5 --kandidaten G005_CHILD_0005,G004_CHILD_0007

Legt dd_framework/02_Projekte/<Quelle>_Stufe2 an (Name mit --name). Frei sind
danach nur die Anstellwinkel aller Elemente und Overlap/Spalt der Flaps
(7 Gene bei drei Elementen) und das Zusatzgen Form_Nr, das eine der
eingefrorenen Formen waehlt. Ziele, Bedingungen und Laufkonfiguration kommen
vom Quellprojekt. Ohne --kandidaten: --anzahl Entwuerfe ueber die
Pareto-Reihe des Laufs verteilt (meister Abtrieb bis wenigster Widerstand).

Starten wie jeden DD-Lauf (AeroTool, Reiter "Neuer Lauf" -> Projekt waehlen,
oder DD_Lauf_starten.bat).
"""
import argparse
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import stufe2  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    z = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    z.add_argument("quelle", help="Projektname (unter --projekte) oder Projektordner des ersten Laufs")
    z.add_argument("--lauf", default="", help="Laufordner (..._Optimization); leer = der neueste")
    z.add_argument("--kandidaten", default="",
                   help="diese Formen (Teil der candidate_id, kommagetrennt)")
    z.add_argument("--anzahl", type=int, default=5,
                   help="sonst so viele Formen ueber die Pareto-Reihe verteilt (Standard 5)")
    z.add_argument("--name", default="", help="Name des neuen Projekts (Standard <Quelle>_Stufe2)")
    z.add_argument("--population", type=int, default=16)
    z.add_argument("--kinder", type=int, default=8)
    z.add_argument("--generationen", type=int, default=8)
    z.add_argument("--seed", type=int, default=42)
    z.add_argument("--bodenabstand", type=float, default=None,
                   help="tiefster Punkt in mm (Standard: wie im Quellprojekt)")
    z.add_argument("--projekte", default=str(WURZEL / "dd_framework" / "02_Projekte"))
    a = z.parse_args(argv)

    quelle = Path(a.quelle)
    if not (quelle / "aufbau.json").exists():
        quelle = Path(a.projekte) / a.quelle
    if not (quelle / "aufbau.json").exists():
        z.error(f"Projekt {a.quelle} nicht gefunden (aufbau.json fehlt)")
    if a.lauf:
        lauf = Path(a.lauf)
    else:
        laeufe = sorted((o for o in quelle.iterdir() if o.is_dir() and o.name.endswith("_Optimization")),
                        key=lambda o: o.stat().st_mtime)
        if not laeufe:
            z.error(f"In {quelle} liegt noch kein fertiger Lauf (..._Optimization).")
        lauf = laeufe[-1]
    name = a.name or f"{quelle.name}_Stufe2"
    ziel = Path(a.projekte) / name
    if (ziel / "aufbau.json").exists():
        z.error(f"Projekt {name} gibt es schon - anderen Namen mit --name waehlen.")
    kandidaten = [k for k in a.kandidaten.split(",") if k.strip()] or None
    ordner = stufe2.anlegen(quelle, lauf, ziel, kandidaten=kandidaten, anzahl=a.anzahl,
                            population=a.population, kinder=a.kinder,
                            generationen=a.generationen, seed=a.seed,
                            bodenabstand_mm=a.bodenabstand)
    print((ordner / stufe2.STUFE2_PROTOKOLL).read_text(encoding="utf-8"))
    print(f"Projekt angelegt: {ordner}")
    print(f"Bewertungen: {a.population + a.kinder * a.generationen}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
