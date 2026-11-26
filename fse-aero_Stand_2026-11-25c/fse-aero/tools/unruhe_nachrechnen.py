"""V4 nachtraeglich: Wie viele Entwuerfe eines fertigen Laufs haetten mit den Unruhe-Klassen einen nutzbaren Winkel?

Liest je Variante ERGEBNIS.txt und die Verlaeufe (Daten/verlauf_c*.csv), teilt
jeden Winkel in ruhig / periodisch / driftend ein (fse_aero/unruhe.py) und
waehlt den Winkel noch einmal nach derselben Regel wie im Lauf (Ziel-Abtrieb,
1,5 Grad Abstand zur Abloesung) - einmal wie damals, einmal mit V4.
Am Lauf selbst aendert sich nichts.

    python tools/unruhe_nachrechnen.py <Laufordner (..._Optimization)>
           [--drift 0.01] [--spanne 0.2] [--perioden 2]

Ergebnis in <Lauf>/05_Unruhe_V4/:
    Unruhe_je_Winkel.csv     jede Variante, jeder Winkel: Klasse, Spanne, Drift
    Unruhe_je_Variante.csv   je Variante: nutzbar vorher/nachher, c_L vorher/nachher
    Unruhe_Zusammenfassung.txt
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import schleife, unruhe  # noqa: E402

ORDNER = "05_Unruhe_V4"
_ROH = ("status", "sweep_konfigurationen")


_V4 = ("_unruhe", "_unruhe_nutzbar", "_cl_spanne", "_cd_spanne", "_cl_drift", "_cd_drift",
       "_perioden", "_mittel")


def _roh(werte: dict) -> dict:
    """Nur die Werte, die das Makro geschrieben hat (ohne Winkelwahl und ohne
    V4-Auswertung; ersetzte Mittelwerte zurueck auf den Makro-Wert)."""
    roh = {k: v for k, v in werte.items()
           if (k.startswith("konfig_") and not k.endswith(_V4) and not k.endswith("_makro"))
           or k in _ROH}
    for k, v in werte.items():
        if k.startswith("konfig_") and k.endswith("_makro"):
            roh[k[:-len("_makro")]] = v
    return roh


def variante_auswerten(ordner: Path, drift: float, spanne: float, perioden: int) -> tuple[dict, list]:
    werte = schleife.lies_ergebnis(ordner / schleife.ERGEBNISDATEI)
    daten = ordner / "Daten" if (ordner / "Daten").is_dir() else ordner
    regel = schleife.sweep_regel_lesen(daten)
    regel.pop("unruhe", None)
    vorher = schleife.sweep_auswerten(_roh(werte), **regel)
    ergaenzt = unruhe.ergaenzen(ordner, _roh(werte), schwankung_max=regel.get("schwankung_max", 0.05),
                                drift_max=drift, spanne_max=spanne, perioden_min=perioden)
    nachher = schleife.sweep_auswerten(ergaenzt, **regel)
    winkel = []
    for k in schleife.sweep_konfigurationen(ergaenzt):
        winkel.append({"Variante": ordner.name, "Winkel_grad": k.get("winkel_grad", ""),
                       "stationaer_Makro": k.get("stationaer", ""), "Klasse": k.get("unruhe", ""),
                       "nutzbar": k.get("unruhe_nutzbar", ""), "C_L": k.get("abtrieb", ""),
                       "C_L_Spanne": k.get("cl_spanne", ""), "C_D_Spanne": k.get("cd_spanne", ""),
                       "Perioden": k.get("perioden", "")})
    zeile = {"Variante": ordner.name,
             "nutzbar_vorher": vorher.get("sweep_winkel_nutzbar", ""),
             "nutzbar_V4": nachher.get("sweep_winkel_nutzbar", ""),
             "C_L_vorher": vorher.get("sweep_abtrieb_nutzbar", vorher.get("abtrieb", "")),
             "C_L_V4": nachher.get("sweep_abtrieb_nutzbar", nachher.get("abtrieb", "")),
             "zulaessig_vorher": "ja" if vorher.get("sweep_zielverstoss") == 0.0 else "nein",
             "zulaessig_V4": "ja" if nachher.get("sweep_zielverstoss") == 0.0 else "nein",
             "Residuen_Dekaden": ergaenzt.get("residuen_abfall_dekaden", "")}
    return zeile, winkel


def main(argv: list[str] | None = None) -> int:
    z = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    z.add_argument("lauf", help="Laufordner (..._Optimization)")
    z.add_argument("--drift", type=float, default=unruhe.DRIFT_MAX)
    z.add_argument("--spanne", type=float, default=unruhe.SPANNE_MAX)
    z.add_argument("--perioden", type=int, default=unruhe.PERIODEN_MIN)
    a = z.parse_args(argv)
    lauf = Path(a.lauf)
    varianten = sorted(d.parent for d in lauf.glob("02_Prozessdateien/01_Varianten/*/ERGEBNIS.txt"))
    if not varianten:
        varianten = sorted(d.parent for d in lauf.glob("**/ERGEBNIS.txt") if ORDNER not in d.parts)
    zeilen, alle_winkel = [], []
    for v in varianten:
        try:
            zeile, winkel = variante_auswerten(v, a.drift, a.spanne, a.perioden)
        except Exception as fehler:      # noqa: BLE001
            print(f"{v.name}: uebersprungen ({fehler})")
            continue
        zeilen.append(zeile)
        alle_winkel += winkel
    ziel = lauf / ORDNER
    ziel.mkdir(exist_ok=True)
    for name, daten in (("Unruhe_je_Variante.csv", zeilen), ("Unruhe_je_Winkel.csv", alle_winkel)):
        if daten:
            with open(ziel / name, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(daten[0]), delimiter=";")
                w.writeheader()
                w.writerows(daten)
    klassen = Counter(w["Klasse"] for w in alle_winkel)
    n = len(zeilen)
    vorher = sum(1 for z_ in zeilen if z_["nutzbar_vorher"] == "ja")
    nachher = sum(1 for z_ in zeilen if z_["nutzbar_V4"] == "ja")
    zul_v = sum(1 for z_ in zeilen if z_["zulaessig_vorher"] == "ja")
    zul_n = sum(1 for z_ in zeilen if z_["zulaessig_V4"] == "ja")
    text = [f"Unruhe-Klassen (V4) nachtraeglich fuer {lauf.name} - {datetime.now():%d.%m.%Y %H:%M}",
            f"Schwellen: Drift <= {a.drift:g}, Spanne <= {a.spanne:g}, mindestens {a.perioden} "
            "ganze Schwingungen (vorlaeufig, Test B3/B4)", "",
            f"Varianten ausgewertet:                {n}",
            f"mit nutzbarem Winkel - wie im Lauf:   {vorher}",
            f"mit nutzbarem Winkel - mit V4:        {nachher}",
            f"zulaessig (Ziel erreicht) - im Lauf:  {zul_v}",
            f"zulaessig (Ziel erreicht) - mit V4:   {zul_n}", "",
            "Winkel je Klasse: " + ", ".join(f"{k or 'ohne Verlauf'} {c}" for k, c in klassen.most_common())]
    (ziel / "Unruhe_Zusammenfassung.txt").write_text("\n".join(text) + "\n", encoding="utf-8")
    print("\n".join(text))
    print(f"\nTabellen in {ziel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
