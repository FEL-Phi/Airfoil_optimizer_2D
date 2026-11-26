"""
Treiber fuer die Optimierungsschleife - dieselbe Kette, ohne Bash.

Warum es das zweimal gibt
-------------------------
tools/schleife.sh ist das Original und gehoert auf den Rechenknoten: Dort
ist Bash selbstverstaendlich, dort laufen CAD und Simulation, dort laeuft
der lange Lauf. Nur steht eben nicht jeder vor einem Rechenknoten. Auf einem
Windows-Arbeitsplatz gibt es kein Bash, und damit liesse sich die Schleife
dort nicht einmal ausprobieren.

Dieses Skript fuehrt dieselbe Kette in Python. Es haelt sich an dasselbe
Flaggenprotokoll und denselben Zustand in lauf.json - ein Lauf, der hier
begonnen wurde, laesst sich auf dem Rechenknoten fortsetzen und umgekehrt.

    Python  ->  Punktdateien  ->  CAD  ->  STEP  ->  Simulation
       ^                                                 |
       +------------------  ERGEBNIS.txt  <--------------+

Die beiden Haken lassen sich frei belegen:

    --cad python        die STEP in Python bauen (fse_aero/kern.py).
                        Braucht kein CAD und laeuft ueberall.
    --cad "<befehl>"    ein eigenes Programm. Es bekommt den Kandidaten-
                        ordner als letztes Argument und soll darin
                        geometrie.step hinterlassen.

    --cfd panel         mit dem eingebauten Panelverfahren bewerten.
    --cfd "<befehl>"    ein eigenes Programm, das ERGEBNIS.txt schreibt.

Ein Probelauf ganz ohne alles
-----------------------------
    python tools/schleife.py laeufe/probe --cad python --cfd panel \\
           --elemente 1 --population 6 --generationen 3

Das laeuft auf jedem Rechner in wenigen Minuten durch und zeigt, ob die
Maschinerie tut, was sie soll. Die Zahlen daraus sind reibungsfrei
gerechnet und tragen keine Entscheidung - sie beweisen die Kette, nicht den
Fluegel.

Der Ernstfall auf dem Rechenknoten
----------------------------------
    python tools/schleife.py laeufe/v1 \\
           --cad tools/haken/cad.sh --cfd tools/haken/cfd.sh

Oder eben weiter mit tools/schleife.sh - beides geht, beide schreiben
denselben Zustand.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import config as config_modul  # noqa: E402
from fse_aero import parametrization, schleife, starccm, treiber  # noqa: E402


def melde(lauf_ordner: Path, text: str) -> None:
    zeile = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}"
    print(zeile, flush=True)
    lauf_ordner.mkdir(parents=True, exist_ok=True)
    with (lauf_ordner / "schleife.log").open("a", encoding="utf-8") as datei:
        datei.write(zeile + "\n")


def main() -> int:
    zerleger = argparse.ArgumentParser(
        prog="python tools/schleife.py",
        description="Optimierungsschleife fahren - ohne Bash, auf jedem Rechner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Ein Probelauf ganz ohne alles")[1])
    zerleger.add_argument("ordner", help="Ordner des Laufs")
    zerleger.add_argument("--cad", default="python",
                          help="'python' oder ein eigenes Programm")
    zerleger.add_argument("--cfd", default="panel",
                          help="'panel', 'starccm' (Einstellungen aus der "
                               "Konfiguration) oder ein eigenes Programm")
    zerleger.add_argument("--ohne-abgleich", action="store_true",
                          dest="ohne_abgleich",
                          help="die STEP nicht gegen die Vorgabe nachmessen")
    zerleger.add_argument("--toleranz", type=float, default=0.20,
                          help="erlaubte Abweichung der Kontur in mm")
    zerleger.add_argument("--warten", type=float, default=10.0,
                          help="Sekunden zwischen zwei Blicken auf die Flaggen")
    zerleger.add_argument("--nur-warten", action="store_true", dest="nur_warten",
                          help="nichts selbst rechnen, nur auf Ergebnisse warten")
    zerleger.add_argument("--config", default="config/default.yaml")
    # Alles Weitere geht an 'schleife start' - aber nur beim ersten Mal.
    zerleger.add_argument("--elemente", type=int, default=0)
    zerleger.add_argument("--slats", type=int, default=0)
    zerleger.add_argument("--population", type=int, default=24)
    zerleger.add_argument("--generationen", type=int, default=40)
    zerleger.add_argument("--zielgroesse", default="abtrieb")
    zerleger.add_argument("--richtung", default="maximieren",
                          choices=["maximieren", "minimieren"])
    zerleger.add_argument("--seed", type=int, default=0)
    zerleger.add_argument("--stillstand", type=int, default=10,
                          help="Abbruch nach so vielen Generationen ohne "
                               "nennenswerte Verbesserung (0 = aus)")
    zerleger.add_argument("--stillstand-schwelle", type=float, default=0.005,
                          dest="stillstand_schwelle",
                          help="was als Verbesserung zaehlt (0.005 = 0,5 %%)")
    zerleger.add_argument("--neu", action="store_true",
                          help="vorhandenen Lauf im Ordner ueberschreiben")
    args = zerleger.parse_args()

    lauf_ordner = Path(args.ordner)
    cfg = config_modul.load(Path(args.config) if Path(args.config).exists() else None,
                            root=Path.cwd())
    dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
    lauf = schleife.Lauf(lauf_ordner, dna)

    # -- Start oder Fortsetzung --------------------------------------------
    if (lauf_ordner / "lauf.json").exists() and not args.neu:
        melde(lauf_ordner, f"Lauf in {lauf_ordner} wird fortgesetzt.")
        lauf.laden()
    else:
        melde(lauf_ordner, f"Neuer Lauf in {lauf_ordner}.")
        konfiguration = schleife.Laufkonfiguration(
            elemente=int(args.elemente or cfg.get("ansicht.anzahl_elemente")),
            slats=int(args.slats),
            abtriebsrichtung=bool(cfg.get("ansicht.abtriebsrichtung")),
            population=int(args.population),
            generationen=int(args.generationen),
            zufallszahl=int(args.seed),
            **schleife.bauraum_aus_config(cfg),
            zielgroesse=args.zielgroesse,
            richtung=args.richtung,
            stillstand_generationen=int(args.stillstand),
            stillstand_schwelle=float(args.stillstand_schwelle),
            bodenabstand_mm=float(cfg.get("simulation.bodenabstand_mm", 45.0)),
        )
        lauf.start(konfiguration, ueberschreiben=bool(args.neu))
        melde(lauf_ordner,
              f"{konfiguration.population} Kandidaten in Generation 1 exportiert.")

    melde(lauf_ordner, f"CAD: {args.cad}   Bewertung: {args.cfd}"
                       + ("   Abgleich: aus" if args.ohne_abgleich else ""))

    einst = treiber.Einstellungen(
        cad=args.cad,
        bewertung=(treiber.BEWERTUNG_WARTEN if args.nur_warten else args.cfd),
        abgleich=not args.ohne_abgleich,
        toleranz_mm=float(args.toleranz),
        warte_s=float(args.warten),
        star=starccm.aus_config(cfg))

    probleme = treiber.pruefe_einstellungen(einst)
    if probleme:
        for problem in probleme:
            melde(lauf_ordner, f"! {problem}")
        return 2

    ergebnis = treiber.fahre(lauf, einst, melden=lambda z: melde(lauf_ordner, z))
    if ergebnis.get("fehler"):
        return 1

    print()
    print(lauf.status())
    if args.cfd == "panel":
        print()
        print("Hinweis: bewertet wurde mit dem Panelverfahren, also")
        print("reibungsfrei. Das beweist die Kette, nicht den Fluegel -")
        print("die Entscheidung faellt in der Simulation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
