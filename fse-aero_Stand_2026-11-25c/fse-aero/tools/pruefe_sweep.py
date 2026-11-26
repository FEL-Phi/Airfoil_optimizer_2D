"""
Anstellwinkel-Sweep (Phi, 13./14.11.2026) - Pruefung der Python-Seite.

Jede Variante (Kandidat) ist EINE Star-CCM+-Rechnung; darin rechnet das
Makro jede Konfiguration (Winkel) in einer eigenen Region. Das Werkzeug
platziert die Variante wie immer bei 0 Grad und schreibt dem Makro in die
Uebersicht, wie es je Winkel drehen (um die Nase des Hauptelements) und wie
hoch es die Nase stellen soll. Zurueck kommt je Konfiguration ein Satz
konfig_<i>_... in ERGEBNIS.txt; das Werkzeug waehlt die repraesentative
(hoechster Abtrieb) und schreibt sweep.csv.

Geprueft wird:
  * wing.drehen dreht starr und in die richtige Richtung
  * die Uebersicht: Winkel, Drehung um z (Vorzeichen je Richtung),
    Nasenhoehen, bei denen der tiefste Punkt wieder auf 45 mm liegt
    (oder die Nase fest bleibt), erwarteter tiefster Punkt
  * Auswertung: repraesentativ = hoechster Abtrieb, gescheiterte Winkel
    zaehlen nicht, alle gescheitert -> Kandidat gescheitert, sweep.csv
  * ein ganzer Lauf mit Treiber und Panelverfahren (gleiches Format wie
    das Makro), unveraenderte Elite mit sweep.csv
  * ungueltige Sweep-Angaben (ohne 0 Grad, zu gross) werden abgelehnt
  * Ziel nach Phi: Widerstand minimieren, Ziel-cL als Nebenbedingung

Aufruf:  python tools/pruefe_sweep.py
"""

import json
import sys
import tempfile
from pathlib import Path

import numpy as np

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import abgleich, kern, schleife, solidworks, treiber, wing  # noqa: E402
from fse_aero.parametrization import ProfileDNA  # noqa: E402

ergebnisse = []


def pruefe(beschreibung, bedingung, zusatz=""):
    ergebnisse.append(bool(bedingung))
    marke = "  [ok]  " if bedingung else "  [!!]  "
    print(f"{marke}{beschreibung}{('  ' + zusatz) if zusatz else ''}")
    return bool(bedingung)


DNA = ProfileDNA.load(WURZEL / "data" / "processed" / "profil_dna.npz")
arbeit = Path(tempfile.mkdtemp(prefix="fse_sweep_"))

print("\nAnstellwinkel-Sweep")
print("=" * 62)

# ----------------------------------------------------------------------
print("\n-- wing.drehen")
elemente, haupt = wing.default_wing(DNA, count=3, inverted=True)
platziert = wing.assemble(DNA, elemente, True, haupt)
gedreht = wing.drehen(platziert, 2.0, True, haupt)
spalt_vorher = [wing.slot_gap(a, b)[0] for a, b in zip(platziert, platziert[1:])]
spalt_nachher = [wing.slot_gap(a, b)[0] for a, b in zip(gedreht, gedreht[1:])]
pruefe("Spalte bleiben beim Drehen gleich",
       np.allclose(spalt_vorher, spalt_nachher, atol=1e-6),
       f"{np.round(spalt_vorher, 3)} -> {np.round(spalt_nachher, 3)}")
pruefe("jedes Element bekommt +2 Grad Anstellwinkel",
       all(abs(g.element.angle_deg - p.element.angle_deg - 2.0) < 1e-9
           for g, p in zip(gedreht, platziert)))
pruefe("die Ausgangselemente bleiben unveraendert",
       all(abs(e.angle_deg - p.element.angle_deg) < 1e-12
           for e, p in zip(elemente, platziert)))
h, g = platziert[haupt], gedreht[haupt]
steigung_vorher = (h.trailing_edge - h.leading_edge)[1]
steigung_nachher = (g.trailing_edge - g.leading_edge)[1]
pruefe("Abtrieb, +2 Grad: Hinterkante des Hauptelements relativ zur Nase hoeher",
       steigung_nachher > steigung_vorher + 1.0,
       f"{steigung_vorher:.1f} -> {steigung_nachher:.1f} mm")
auftrieb = wing.drehen(wing.assemble(DNA, elemente, False, haupt), 2.0, False, haupt)
a0 = wing.assemble(DNA, elemente, False, haupt)[haupt]
pruefe("Auftrieb, +2 Grad: Hinterkante tiefer (Nase hoch)",
       (auftrieb[haupt].trailing_edge - auftrieb[haupt].leading_edge)[1]
       < (a0.trailing_edge - a0.leading_edge)[1] - 1.0)
pruefe("vorderste Nase wieder bei x = 0",
       abs(min(e.leading_edge[0] for e in gedreht)) < 1e-9)

# ----------------------------------------------------------------------
print("\n-- Uebersicht fuer das Makro")
ordner = arbeit / "uebersicht"
solidworks.export_solidworks(platziert, ordner, main_index=haupt, inverted=True,
                             generation=1, kandidat=1, bodenabstand_mm=45.0)
nase0 = kern.nase_ueber_strasse(ordner)
for hoehe in ("tiefster_punkt", "nase"):
    cfg = schleife.Laufkonfiguration(sweep_winkel=[2, -2, 0, 1], sweep_hoehe=hoehe)
    zeilen = schleife.sweep_fuer_uebersicht(platziert, cfg, haupt, nase0)
    werte = {z.split("=")[0].strip(): z.split("=")[1].strip()
             for z in zeilen if "=" in z and not z.startswith("#")}
    winkel = [float(x) for x in werte["sweep_winkel_grad"].split()]
    nasen = [float(x) for x in werte["sweep_nase_mm"].split()]
    tiefste = [float(x) for x in werte["sweep_tiefster_mm"].split()]
    pruefe(f"{hoehe}: Anzahl, Winkel sortiert, Drehung = Winkel (Abtrieb)",
           werte["sweep_anzahl"] == "4" and winkel == [-2, 0, 1, 2]
           and werte["sweep_drehung_z_grad"] == "-2 0 1 2")
    pruefe(f"{hoehe}: bei 0 Grad Nase = nase_ueber_strasse_mm, tiefster = 45",
           abs(nasen[1] - nase0) < 1e-3 and abs(tiefste[1] - 45.0) < 1e-3)
    fehler = 0.0
    for w, n, soll in zip(winkel, nasen, tiefste):
        lage = wing.drehen(platziert, w, True, haupt)
        rel = min(float(e.contour[:, 1].min()) for e in lage) - lage[haupt].leading_edge[1]
        fehler = max(fehler, abs(n + rel - soll))
    pruefe(f"{hoehe}: gedreht und auf die Nasenhoehe gestellt -> tiefster Punkt wie angegeben",
           fehler < 0.05, f"groesste Abweichung {fehler:.4f} mm")
    if hoehe == "tiefster_punkt":
        pruefe("tiefster_punkt: bei jedem Winkel 45 mm", all(abs(x - 45.0) < 1e-9 for x in tiefste))
        # + Winkel hebt alles hinter der Nase an (auch den tiefsten Punkt) -
        # damit der wieder auf 45 mm kommt, muss die Nase tiefer.
        pruefe("tiefster_punkt: + Winkel -> Nase tiefer, - Winkel -> Nase hoeher",
               nasen[3] < nasen[1] < nasen[0], str(nasen))
    else:
        pruefe("nase: Nase bleibt bei jedem Winkel", all(abs(x - nase0) < 1e-3 for x in nasen))
auf = schleife.Laufkonfiguration(sweep_winkel=[-1, 0, 1], abtriebsrichtung=False)
lage_auf = wing.assemble(DNA, elemente, False, haupt)
z = [l for l in schleife.sweep_fuer_uebersicht(lage_auf, auf, haupt, 100.0)
     if l.startswith("sweep_drehung_z_grad")][0]
pruefe("Auftriebsfluegel: Drehung um z = -Winkel", z.endswith("1 -0 -1") or z.endswith("1 0 -1"), z)
pruefe("ohne Sweep keine Zeilen",
       schleife.sweep_fuer_uebersicht(platziert, schleife.Laufkonfiguration(), haupt, nase0) == [])

print("\n-- Nachtraeglich in einen fertigen Ordner (Test des Makros)")
import shutil  # noqa: E402
nach = arbeit / "nachtraeglich"
shutil.copytree(ordner, nach)
zeilen = schleife.sweep_in_ordner_eintragen(nach, [2, -2, 0, 1])
direkt = schleife.sweep_fuer_uebersicht(
    platziert, schleife.Laufkonfiguration(sweep_winkel=[2, -2, 0, 1]), haupt, nase0)
werte_n = {z.split("=")[0].strip(): z.split("=")[1].strip() for z in zeilen if "=" in z and "#" not in z}
werte_d = {z.split("=")[0].strip(): z.split("=")[1].strip() for z in direkt if "=" in z and "#" not in z}
nn = [float(x) for x in werte_n["sweep_nase_mm"].split()]
nd = [float(x) for x in werte_d["sweep_nase_mm"].split()]
pruefe("aus den CAD-Konturen dieselben Nasenhoehen wie aus der Platzierung",
       max(abs(a - b) for a, b in zip(nn, nd)) < 0.05, f"{nn} / {nd}")
schleife.sweep_in_ordner_eintragen(nach, [0, 1])
text = solidworks.finde_uebersicht(nach).read_text(encoding="utf-8")
pruefe("ein zweites Eintragen ersetzt die alten Zeilen",
       text.count("sweep_anzahl") == 1 and "sweep_winkel_grad = 0 1" in text
       and "anzahl_elemente" in text)

# ----------------------------------------------------------------------
print("\n-- Sweep-Angaben beim Anlegen")
for winkel, ok in (([], True), ([-2, -1, 0, 1, 2], True), ([1.0], False),
                   ([0, 20], False), ([0, "x"], False), ([1, 2], False)):
    cfg = schleife.Laufkonfiguration(elemente=2, population=4, sweep_winkel=winkel)
    probleme = cfg.sweep_probleme()
    pruefe(f"sweep_winkel={winkel!r} {'angenommen' if ok else 'abgelehnt'}",
           (not probleme) == ok, "; ".join(probleme))
pruefe("Winkel sortiert, ohne Doppelte",
       schleife.Laufkonfiguration(sweep_winkel=[1, -1, 0, 1.0]).sweep_liste() == [-1.0, 0.0, 1.0])
pruefe("unbekannte sweep_hoehe abgelehnt",
       bool(schleife.Laufkonfiguration(sweep_winkel=[0, 1], sweep_hoehe="mitte").sweep_probleme()))

# ----------------------------------------------------------------------
print("\n-- Auswertung: repraesentativ = hoechster Abtrieb")


def makro_ergebnis(konfigurationen, **oben):
    werte = {"status": "ok", "abtrieb": 1.25, "widerstand": 0.034, "iterationen": 900, **oben}
    for i, k in enumerate(konfigurationen, start=1):
        for name, wert in k.items():
            werte[f"konfig_{i}_{name}"] = wert
    werte["sweep_konfigurationen"] = len(konfigurationen)
    return werte


roh = makro_ergebnis([
    {"winkel_grad": -1.0, "status": "ok", "abtrieb": 1.10, "widerstand": 0.030},
    {"winkel_grad": 0.0, "status": "ok", "abtrieb": 1.25, "widerstand": 0.034},
    {"winkel_grad": 1.0, "status": "ok", "abtrieb": 1.31, "widerstand": 0.041,
     "stationaer": "nein", "cl_streuung": 0.08},
    {"winkel_grad": 2.0, "status": "fehler", "grund": "Cl unplausibel", "abtrieb": 9.9},
    {"winkel_grad": 3.0, "status": "ok", "abtrieb": 1.28, "widerstand": 0.05}])
werte = schleife.sweep_auswerten(roh)
pruefe("repraesentativ +1 Grad (hoechster Abtrieb, gescheiterte +2 zaehlt nicht)",
       werte.get("repraesentant_winkel_grad") == 1.0 and werte.get("abtrieb") == 1.31,
       schleife.kernwerte_text(werte))
pruefe("seine Zahlen samt Unruhe werden die des Kandidaten, Rechnungswerte bleiben",
       werte.get("widerstand") == 0.041 and werte.get("stationaer") == "nein"
       and werte.get("cl_streuung") == 0.08 and werte.get("iterationen") == 900
       and werte.get("status") == "ok")
pruefe("Spanne und Zaehler", werte.get("sweep_abtrieb_min") == 1.10
       and werte.get("sweep_abtrieb_max") == 1.31 and werte.get("sweep_gelungen") == 4
       and werte.get("repraesentant_konfiguration") == 3)
pruefe("zweites Auswerten aendert nichts", schleife.sweep_auswerten(werte) == werte)
pruefe("ohne Sweep unveraendert", schleife.sweep_auswerten({"status": "ok", "abtrieb": 1.0})
       == {"status": "ok", "abtrieb": 1.0})
alle_weg = schleife.sweep_auswerten(makro_ergebnis([
    {"winkel_grad": 0.0, "status": "fehler", "grund": "Netz"},
    {"winkel_grad": 1.0, "status": "fehler", "grund": "Lizenz"}]))
pruefe("alle gescheitert -> Kandidat gescheitert, Gruende stehen drin",
       alle_weg.get("status") == "fehler" and "Netz" in alle_weg["grund"]
       and "Lizenz" in alle_weg["grund"], alle_weg["grund"][:90])

k = arbeit / "datei"
k.mkdir()
schleife.schreibe_ergebnis(k / schleife.ERGEBNISDATEI, roh)
pruefe("Datei: jetzt ausgewertet", schleife.sweep_datei_auswerten(k))
pruefe("Datei: ein zweites Mal nicht", not schleife.sweep_datei_auswerten(k))
csv = (k / schleife.SWEEPDATEI).read_text(encoding="utf-8").splitlines()
pruefe("sweep.csv: Kopf + 5 Zeilen, nach Winkel sortiert",
       len(csv) == 6 and csv[1].startswith("-1.0;ok") and csv[4].startswith("2.0;fehler"), csv[1])
pruefe("ERGEBNIS.txt traegt den Repraesentanten",
       schleife.lies_ergebnis(k / schleife.ERGEBNISDATEI).get("repraesentant_winkel_grad") == 1.0)

# ----------------------------------------------------------------------
print("\n-- Ein Lauf mit Sweep, Treiber mit Panelverfahren")
cfg = schleife.Laufkonfiguration(
    elemente=2, population=4, generationen=3, zufallszahl=3, elite=1,
    sweep_winkel=[2, -2, 0], stroemung_vorfiltern=False)
lauf = schleife.Lauf(arbeit / "lauf", DNA)
lauf.start(cfg)
k1 = lauf.kandidatenordner(1)
uebersicht = next(k1.glob("gen_*kandidat_*.txt")).read_text(encoding="utf-8")
pruefe("Kandidat: BEREIT, Uebersicht mit Sweep-Zeilen, keine Unterordner",
       (k1 / schleife.FLAGGE_BEREIT).exists() and "sweep_anzahl = 3" in uebersicht
       and "sweep_winkel_grad = -2 0 2" in uebersicht
       and not [o for o in k1.iterdir() if o.is_dir()])
pruefe("eine offene Rechnung je Kandidat", len(treiber.offene_kandidaten(lauf)) == 4)

meldungen = []
einst = treiber.Einstellungen(cad=treiber.CAD_AUS, bewertung=treiber.BEWERTUNG_PANEL,
                              abgleich=False, warte_s=0.1)
stand = treiber.eine_generation(lauf, einst, melden=meldungen.append)
pruefe("Generation 1 durch, Generation 2 angelegt", lauf.generation == 2 and not stand.get("fehler"),
       str(stand.get("fehler", "")))
pruefe("Meldung 'Sweep 3/3 Winkel' je Kandidat",
       sum("Sweep 3/3 Winkel" in m for m in meldungen) == 4, str([m for m in meldungen if "Sweep" in m][:1]))
werte = schleife.lies_ergebnis(k1 / schleife.ERGEBNISDATEI)
abtriebe = {float(werte[f"konfig_{i}_winkel_grad"]): werte[f"konfig_{i}_abtrieb"] for i in (1, 2, 3)}
bester = max(abtriebe, key=abtriebe.get)
pruefe("Panelverfahren: mehr Anstellwinkel, mehr Abtrieb",
       abtriebe[2.0] > abtriebe[0.0] > abtriebe[-2.0], str(abtriebe))
pruefe("Kandidat traegt die repraesentative Konfiguration, sweep.csv daneben",
       werte.get("repraesentant_winkel_grad") == bester
       and abs(werte.get("abtrieb") - abtriebe[bester]) < 1e-9 and (k1 / schleife.SWEEPDATEI).exists())
zustand = json.loads((lauf.ordner / schleife.ZUSTANDSDATEI).read_text(encoding="utf-8"))
pruefe("Bestenliste nennt den Winkel",
       any("Grad" in schleife.kernwerte_text(b.get("werte", {})) for b in zustand["bestenliste"]))
gen2_elite = [e for e in lauf.zustand["population"] if e["herkunft"].get("art") == "elite"]
if gen2_elite:
    ke = lauf.kandidatenordner(int(gen2_elite[0]["nummer"]))
    pruefe("unveraenderte Elite: nicht neu gerechnet, sweep.csv dabei",
           (ke / schleife.FLAGGE_FERTIG).exists() and (ke / schleife.SWEEPDATEI).exists())
else:
    pruefe("Elite in Generation 2 vorhanden", False)
stand = treiber.eine_generation(lauf, einst, melden=meldungen.append)
pruefe("Generation 2 durch", lauf.generation == 3 and not stand.get("fehler"))

# ----------------------------------------------------------------------
print("\n-- Ziel nach Phi: Widerstand minimieren, Ziel-cL als Nebenbedingung")
ziel = schleife.Laufkonfiguration(zielgroesse="widerstand", richtung="minimieren",
                                  nebenbedingungen=["abtrieb >= 1.2"])
gut = {"status": "ok", "abtrieb": 1.25, "widerstand": 0.040}
knapp = {"status": "ok", "abtrieb": 1.15, "widerstand": 0.030}
weit = {"status": "ok", "abtrieb": 0.80, "widerstand": 0.020}
v_gut, s_gut = schleife.Lauf._bedingungen_pruefen(ziel, gut)
v_knapp, s_knapp = schleife.Lauf._bedingungen_pruefen(ziel, knapp)
v_weit, s_weit = schleife.Lauf._bedingungen_pruefen(ziel, weit)
pruefe("Ziel-cL erreicht -> zulaessig", not v_gut)
pruefe("knapp darunter -> unzulaessig, kleine Strafe; weit darunter -> groessere",
       v_knapp and v_weit and 0 < s_knapp < s_weit, f"{s_knapp:.3f} < {s_weit:.3f}")
rang = sorted([("gut", gut, v_gut, s_gut), ("knapp", knapp, v_knapp, s_knapp),
               ("weit", weit, v_weit, s_weit)],
              key=lambda t: schleife.Lauf._rang({"guete": -t[1]["widerstand"],
                                                 "zulaessig": not t[2], "verstoss": t[3]}),
              reverse=True)
pruefe("Reihenfolge: zulaessig vor knapp vor weit - trotz mehr Widerstand",
       [r[0] for r in rang] == ["gut", "knapp", "weit"], str([r[0] for r in rang]))

# ----------------------------------------------------------------------
print("\n-- Wahl des Winkels nach Phi (Ziel-Abtrieb, kleinster Widerstand)")
from fse_aero import winkel  # noqa: E402

# Echte Zahlen: Winkeltest v3, G03-K03, 16.11.2026
V3 = [{"winkel_grad": -2.0, "status": "ok", "abtrieb": 1.17082, "widerstand": 0.0287279},
      {"winkel_grad": 0.0, "status": "ok", "abtrieb": 1.33276, "widerstand": 0.0349005},
      {"winkel_grad": 2.0, "status": "ok", "abtrieb": 1.41157, "widerstand": 0.0423969}]
w = schleife.sweep_auswerten(makro_ergebnis(V3), ziel_abtrieb=1.25)
pruefe("Ziel 1,25 liegt zwischen -2 und 0 Grad -> interpoliert bei ca. -1,02 Grad",
       abs(w["repraesentant_winkel_grad"] + 1.0222) < 1e-3 and w["repraesentant_interpoliert"] == "ja"
       and abs(w["abtrieb"] - 1.25) < 1e-9, schleife.kernwerte_text(w))
pruefe("... Widerstand dort 0,03175 (weniger als bei 0 Grad)",
       abs(w["widerstand"] - 0.031746) < 2e-6 and w["sweep_zielverstoss"] == 0)
pruefe("... zulaessig: keine Nebenbedingung gerissen",
       not schleife.Lauf._bedingungen_pruefen(schleife.Laufkonfiguration(), w)[0])
w = schleife.sweep_auswerten(makro_ergebnis(V3), ziel_abtrieb=1.0)
pruefe("Ziel schon bei -2 Grad erreicht -> -2 Grad und RAND-Warnung",
       w["repraesentant_winkel_grad"] == -2.0 and "RAND" in w.get("sweep_hinweise", ""))
w = schleife.sweep_auswerten(makro_ergebnis(V3), ziel_abtrieb=1.5)
v, verstoss = schleife.Lauf._bedingungen_pruefen(schleife.Laufkonfiguration(), w)
pruefe("Ziel 1,5 nicht erreichbar -> unzulaessig, Verstoss (1,5 - 1,41157)/1,5",
       v and abs(verstoss - (1.5 - 1.41157) / 1.5) < 1e-6 and w["repraesentant_winkel_grad"] == 2.0,
       f"{verstoss:.4f}")

ABL = [{"winkel_grad": float(x), "status": "ok", "abtrieb": a, "widerstand": d}
       for x, a, d in ((-1, 1.10, 0.030), (0, 1.20, 0.033), (1, 1.28, 0.037),
                       (2, 1.32, 0.043), (3, 1.25, 0.060))]
wahl = winkel.waehlen(ABL, 1.30, 1.5)
pruefe("Abloesung bei +2 Grad erkannt -> nutzbar nur bis +0,5 Grad",
       wahl.abloese_winkel == 2.0 and wahl.grenze_winkel == 0.5)
pruefe("... dort nur 1,24 Abtrieb -> Ziel 1,30 nicht erreicht, obwohl +2 Grad 1,32 haette",
       not wahl.zulaessig and abs(wahl.abtrieb_nutzbar - 1.24) < 1e-9
       and abs(wahl.punkt["winkel_grad"] - 0.5) < 1e-9, " | ".join(wahl.hinweise)[:120])
wahl = winkel.waehlen(ABL, 1.15, 1.5)
pruefe("Ziel 1,15 -> interpoliert bei -0,5 Grad", wahl.zulaessig
       and abs(wahl.punkt["winkel_grad"] + 0.5) < 1e-9 and wahl.interpoliert)

UNR = [dict(k) for k in V3]
UNR[1].update(stationaer="nein", cl_streuung=0.09)
wahl = winkel.waehlen(UNR, 1.25, 1.5, schwankung_max=0.05)
pruefe("unruhiger 0-Grad-Punkt wird uebersprungen (Interpolation -2 .. +2)",
       wahl.zulaessig and -2 < wahl.punkt["winkel_grad"] < 0
       and any("unruhig" in h for h in wahl.hinweise), f"{wahl.punkt['winkel_grad']:+.3f}")
pruefe("gescheiterte Winkel zaehlen nicht", winkel.waehlen(
    [{"winkel_grad": 0.0, "status": "fehler", "abtrieb": 9.0, "widerstand": 0.001}], 1.0) is None)

# Datei-Weg: Regel steht in der Uebersicht, AOA_results.csv entsteht
k = arbeit / "phi_regel" / "kandidat_01"
k.mkdir(parents=True)
(k / "gen_01_kandidat_01.txt").write_text(
    "anzahl_elemente = 3\n" + "\n".join(schleife.sweep_regel_zeilen(
        schleife.Laufkonfiguration(sweep_ziel_abtrieb=1.25))) + "\n", encoding="utf-8")
schleife.schreibe_ergebnis(k / schleife.ERGEBNISDATEI, makro_ergebnis(V3))
pruefe("Datei: Regel aus der Uebersicht gelesen", schleife.sweep_regel_lesen(k).get("ziel_abtrieb") == 1.25)
pruefe("Datei: ausgewertet", schleife.sweep_datei_auswerten(k))
e = schleife.lies_ergebnis(k / schleife.ERGEBNISDATEI)
pruefe("Datei: Repraesentant interpoliert bei ca. -1,02 Grad",
       abs(e["repraesentant_winkel_grad"] + 1.0222) < 1e-3 and e["repraesentant_interpoliert"] == "ja")
aoa = (k / schleife.AOA_DATEI).read_text(encoding="utf-8").splitlines()
pruefe("AOA_results.csv: Kopf nach Phi + eine Zeile je Winkel, C_L negativ (Abtrieb)",
       aoa[0] == "candidate_id,aoa_deg,C_D,C_L,status" and len(aoa) == 4
       and aoa[1].startswith("kandidat_01,-2,0.0287279,-1.17082,ok"), aoa[1])
pruefe("ohne Ziel in der Uebersicht: hoechster Abtrieb wie bisher",
       schleife.sweep_regel_lesen(arbeit) == {})
pruefe("Ziel-Abtrieb <= 0 wird abgelehnt",
       any("Ziel-Abtrieb" in p for p in schleife.Laufkonfiguration(
           sweep_winkel=[-1, 0, 1], sweep_ziel_abtrieb=0).sweep_probleme()))

# ----------------------------------------------------------------------
print("\n-- Kein Winkel nutzbar (Befund Lauf v5, 22.11.2026)")
# Echte Zahlen G05-K07 aus v5: alle drei Winkel unruhig, Abtrieb ueber dem Ziel
V5 = [{"winkel_grad": -2.0, "status": "ok", "abtrieb": 3.10536, "widerstand": 0.382, "stationaer": "nein"},
      {"winkel_grad": 0.0, "status": "ok", "abtrieb": 3.40915, "widerstand": 0.45, "stationaer": "nein"},
      {"winkel_grad": 2.0, "status": "ok", "abtrieb": 3.01787, "widerstand": 0.52, "stationaer": "nein"}]
RUHIG = [{"winkel_grad": -2.0, "status": "ok", "abtrieb": 2.4, "widerstand": 0.16, "stationaer": "ja"},
         {"winkel_grad": 0.0, "status": "ok", "abtrieb": 2.5, "widerstand": 0.17, "stationaer": "ja"},
         {"winkel_grad": 2.0, "status": "ok", "abtrieb": 2.657, "widerstand": 0.18, "stationaer": "ja"}]
w_u = schleife.sweep_auswerten(makro_ergebnis(V5), ziel_abtrieb=3.0)
w_r = schleife.sweep_auswerten(makro_ergebnis(RUHIG), ziel_abtrieb=3.0)
pruefe("alle Winkel unruhig, Abtrieb ueber dem Ziel -> trotzdem unzulaessig (Verstoss >= 1)",
       w_u["sweep_zielverstoss"] >= 1.0 and w_u.get("sweep_winkel_nutzbar") == "nein"
       and schleife.Lauf._bedingungen_pruefen(schleife.Laufkonfiguration(), w_u)[0]
       and schleife.Lauf._bedingungen_pruefen(schleife.Laufkonfiguration(), w_u)[1] >= 1.0,
       f"{w_u['sweep_zielverstoss']}")
pruefe("... landet hinter einem ruhigen Entwurf unter dem Ziel (Verstoss und Bewertung fuers Framework)",
       w_r["sweep_zielverstoss"] < w_u["sweep_zielverstoss"]
       and w_r["sweep_abtrieb_bewertung"] > w_u["sweep_abtrieb_bewertung"]
       and abs(w_r["sweep_abtrieb_bewertung"] - 2.657) < 1e-6,
       f"{w_r['sweep_abtrieb_bewertung']} > {w_u['sweep_abtrieb_bewertung']}")
pruefe("... nutzbarer Abtrieb fuer die Anzeige bleibt der echte Wert",
       abs(w_u["sweep_abtrieb_nutzbar"] - 3.10536) < 1e-6 and w_r.get("sweep_winkel_nutzbar") == "ja")

print("\n" + "=" * 62)
print(f"{sum(ergebnisse)} von {len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if all(ergebnisse) else 1)
