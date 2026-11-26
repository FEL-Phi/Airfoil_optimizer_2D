"""Ein Projekt fuer Phis DD-Framework anlegen (config.json + aufbau.json).

    python tools/dd_projekt_anlegen.py Frontfluegel_v6 \
           --population 32 --kinder 16 --generationen 15

Seit 23.11.2026 mittags (V3, Entscheidung Marco): Pareto-Lauf (NSGA-II,
Abtrieb gross UND Widerstand klein, ohne Ziel-c_L) ist die Vorgabe.
--optimierung ziel --ziel-cl 2.5 rechnet wie bis zum 23.11. (GA, Widerstand
klein bei mindestens Ziel-c_L).

Voreinstellungen seit 23.11.2026 (Entscheidungen Marco, Vorschlaege V1-V8):
Winkel -6/-4/-2/0/+2 mit dem tiefsten Punkt je Winkel auf 45 mm (V2),
Mindestlaenge 560 mm (V1), Flap-Winkel 5-25 Grad, Spalt 3-20 mm, Flap-Sehne
hoechstens 100 % (V6), Unruhe in Klassen (V4). --gurney schaltet das
Gurney-Gen ein (V8).

Legt dd_framework/02_Projekte/<Name>/ an. Starten dann vom Ordner
dd_framework aus:

    python 01_Framework/main.py --config 02_Projekte/<Name>/config.json

Die Laufkonfiguration (Bauraum, Grenzen, Schlitz, Sweep) ist dieselbe wie
in der fse-aero-Schleife; die Gene werden Phis Parameter, C_D wird
minimiert, C_L <= -Ziel ist der harte Constraint (--optimierung ziel) bzw.
C_D und C_L sind beide Ziele (pareto).
"""
import argparse
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import dd_lauf, werkstatt  # noqa: E402


def main() -> int:
    z = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    z.add_argument("name", help="Projektname = Ordnername")
    z.add_argument("--optimierung", choices=dd_lauf.OPTIMIERUNGEN, default=None,
                   help="pareto (V3, Vorgabe): NSGA-II, Abtrieb gross und Widerstand klein; "
                        "ziel: GA, Widerstand klein bei mindestens --ziel-cl. Ohne Angabe: "
                        "ziel, wenn --ziel-cl angegeben ist, sonst pareto")
    z.add_argument("--ziel-cl", type=float, default=None, dest="ziel_cl",
                   help="Ziel-Abtrieb als Betrag (Phi: C_L <= -Ziel); allein angegeben = "
                        "--optimierung ziel (wie bis zum 23.11.)")
    z.add_argument("--pareto-untergrenze", type=float, default=0.0, dest="pareto_untergrenze",
                   help="nur Pareto: Untergrenze fuer c_L (1 m^2 je Meter); 0 = aus")
    z.add_argument("--bodenabstand", type=float, default=45.0, dest="bodenabstand",
                   help="tiefster Punkt ueber der Strasse in mm (Vorgabe 45)")
    z.add_argument("--winkel", type=float, nargs="+", default=[-6.0, -4.0, -2.0, 0.0, 2.0])
    z.add_argument("--hoehe-je-winkel", choices=("tiefster_punkt", "nase"), default="tiefster_punkt",
                   dest="sweep_hoehe",
                   help="tiefster_punkt: jeder Winkel mit dem tiefsten Punkt auf 45 mm (seit 23.11.); "
                        "nase: reine Drehung um die Nase (bis 23.11.)")
    z.add_argument("--min-laenge", type=float, default=560.0, dest="min_laenge",
                   help="Mindestlaenge des ganzen Fluegels in mm (V1; 0 = aus)")
    z.add_argument("--flap-sehne-max", type=float, default=100.0, dest="flap_sehne_max",
                   help="Flap-Sehne hoechstens so viel %% des Hauptelements (V6)")
    z.add_argument("--gurney", type=float, default=0.0, metavar="PROZENT",
                   help="Gurney-Gen am letzten Element, 0 bis PROZENT der Sehne (V8; 0 = aus)")
    z.add_argument("--literatur-starts", type=int, default=2, dest="literatur_starts",
                   help="V13: so viele Startentwuerfe mit der Lage der Flaps aus der Literatur "
                        "(Motorsport mit Bodeneffekt), hoechstens 1/4 der Population; 0 = aus")
    z.add_argument("--ohne-kantenradien", action="store_false", dest="kantenradien",
                   help="wie bis 23.11.: keine Kantenradien nach T 2.4.1 (V12 aus)")
    z.add_argument("--ohne-unruhe-klassen", action="store_false", dest="unruhe_klassen",
                   help="wie bis 23.11.: jeder unruhige Winkel ist nicht nutzbar (V4 aus)")
    z.add_argument("--elemente", type=int, default=3,
                   help="Anzahl Elemente insgesamt, Slats mitgezaehlt (Slat + Main + 2 Flaps = 4)")
    z.add_argument("--slats", type=int, default=0,
                   help="davon Slats vor dem Hauptelement (Test mit Slat seit 19.11.2026)")
    z.add_argument("--population", type=int, default=8)
    z.add_argument("--kinder", type=int, default=4)
    z.add_argument("--generationen", type=int, default=3)
    z.add_argument("--seed", type=int, default=42)
    z.add_argument("--bewertung", choices=werkstatt.BEWERTUNGEN, default="starccm")
    z.add_argument("--timeout-h", type=float, default=4.0, dest="timeout_h",
                   help="hoechstens so lange je Kandidat (Star-CCM+)")
    z.add_argument("--main-winkel-fest", action="store_true", dest="main_winkel_fest",
                   help="Hauptelement fest auf 0 Grad (wie bis 17.11.); sonst frei, der Sweep dreht um ihn")
    z.add_argument("--ohne-baubarkeit", action="store_true", dest="ohne_baubarkeit",
                   help="wie Phis Original: Start per LHS, Kinder ungeprueft")
    z.add_argument("--winkel-absolut", action="store_true", dest="winkel_absolut",
                   help="Winkel wie bis 19.11. absolut je Element (-10 bis 60 Grad); "
                        "sonst relativ zum Nachbarn")
    z.add_argument("--spalt", type=float, nargs=2, default=[3.0, 20.0], metavar=("VON", "BIS"))
    z.add_argument("--overlap", type=float, nargs=2, default=[0.0, 25.0], metavar=("VON", "BIS"))
    z.add_argument("--haupt-winkel", type=float, nargs=2, default=[-5.0, 20.0],
                   dest="haupt_winkel", metavar=("VON", "BIS"))
    z.add_argument("--flap-winkel", type=float, nargs=2, default=[5.0, 25.0],
                   dest="flap_winkel", metavar=("VON", "BIS"),
                   help="um so viel steiler als das Element davor")
    z.add_argument("--slat-winkel", type=float, nargs=2, default=[-35.0, 5.0],
                   dest="slat_winkel", metavar=("VON", "BIS"),
                   help="gegenueber dem Element dahinter")
    z.add_argument("--config", default=str(WURZEL / "config" / "default.yaml"))
    z.add_argument("--projekte", default=str(WURZEL / "dd_framework" / "02_Projekte"))
    a = z.parse_args()
    if a.optimierung is None:
        a.optimierung = "ziel" if a.ziel_cl is not None else "pareto"
    if a.ziel_cl is None:
        a.ziel_cl = 3.0

    e = dd_lauf.Einstellungen(
        name=a.name, optimierung=a.optimierung, ziel_cl=a.ziel_cl,
        pareto_untergrenze=a.pareto_untergrenze, bodenabstand_mm=a.bodenabstand,
        winkel=list(a.winkel), elemente=a.elemente,
        slats=a.slats, population=a.population, kinder=a.kinder,
        generationen=a.generationen, seed=a.seed, bewertung=a.bewertung,
        timeout_h=a.timeout_h, main_winkel_fest=a.main_winkel_fest,
        baubarkeit=not a.ohne_baubarkeit, winkel_relativ=not a.winkel_absolut,
        haupt_winkel=tuple(a.haupt_winkel), flap_winkel=tuple(a.flap_winkel),
        slat_winkel=tuple(a.slat_winkel), spalt_mm=tuple(a.spalt),
        overlap_mm=tuple(a.overlap), sweep_hoehe=a.sweep_hoehe, min_laenge_mm=a.min_laenge,
        flap_sehne_max_prozent=a.flap_sehne_max, gurney=a.gurney > 0.0,
        gurney_max_prozent=a.gurney if a.gurney > 0.0 else 2.0,
        unruhe_klassen=a.unruhe_klassen, kantenradien=a.kantenradien,
        literatur_starts=a.literatur_starts)
    ordner = dd_lauf.anlegen(e, config_pfad=Path(a.config), projekte=Path(a.projekte))
    print(f"Projekt angelegt: {ordner}")
    print(f"Starten im Ordner {WURZEL / 'dd_framework'}:")
    print(f"  python 01_Framework/main.py --config 02_Projekte/{a.name}/config.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
