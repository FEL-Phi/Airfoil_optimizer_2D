"""
Zahlenprobe fuer den Bauraum des Fluegels (Vorgabe Aero, November 2026).

    Laenge      hoechstens 580 mm, von der vordersten bis zur hintersten
                Stelle (Slat eingeschlossen) - 625 mm laut Regelwerk, davon
                45 mm fuer Lenkeinschlag und Endplatte (Marco, 12.11.2026)
    Hoehe       tiefster Punkt mindestens 30 mm, hoechster Punkt hoechstens
                350 mm ueber der Strasse

Geprueft wird:
  * die Vorgaben stehen so in der Laufkonfiguration und in config/default.yaml
  * ein Bodenabstand unter 30 mm (oder ueber der Oberkante) wird abgelehnt,
    bevor ein Lauf entsteht
  * alte Konfigurationen mit hoehe_mm statt oberkante_mm laufen weiter
  * ein Lauf mit 1, 2 und 3 Elementen: JEDER Kandidat passt hinein, und
    keiner wird verschenkt - Entwuerfe, die nicht passen, werden gleich beim
    Erzeugen ersetzt ("nachgezogen")
  * auch die naechste Generation (Kreuzung, Mutation) bleibt im Bauraum
  * gerechnet wird mit 45 mm Bodenabstand: 30 mm Mindesthoehe + 15 mm
    Sicherheit (Nicken, Wanken, Sturz)
  * nachgemessen an der echten STEP (Nase im Ursprung, angehoben um
    nase_ueber_strasse_mm): tiefster Punkt 45 mm, hoechster Punkt hoechstens
    350 mm, Laenge hoechstens 580 mm
  * ohne Nachziehen sortiert der Vorfilter zu lange Entwuerfe aus und sagt,
    um wie viel sie zu lang sind

Aufruf:  python tools/pruefe_bauraum.py
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import config, parametrization, schleife, solidworks, wing  # noqa: E402

BESTANDEN = "  [ok]  "
DURCHGEFALLEN = "  [!!]  "
ergebnisse = []


def pruefe(beschreibung, bedingung, zusatz=""):
    ergebnisse.append(bool(bedingung))
    marke = BESTANDEN if bedingung else DURCHGEFALLEN
    print(f"{marke}{beschreibung}" + (f"  {zusatz}" if zusatz else ""))
    return bool(bedingung)


LAENGE, UNTEN, OBEN = 580.0, 30.0, 350.0
BODEN = 45.0          # 30 mm Mindesthoehe + 15 mm Sicherheit

cfg = config.load(WURZEL / "config" / "default.yaml", root=WURZEL)
dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
arbeit = Path(tempfile.mkdtemp(prefix="fse_bauraum_"))

print("Bauraum: 580 mm lang, 30 bis 350 mm ueber der Strasse")
print("=" * 62)

# ----------------------------------------------------------------------
print("\n-- Die Vorgaben")

vorgabe = schleife.Laufkonfiguration()
pruefe("Laufkonfiguration: 580 mm lang, 30 bis 350 mm hoch",
       (vorgabe.bauraum_tiefe_mm, vorgabe.bauraum_unterkante_mm,
        vorgabe.bauraum_oberkante_mm) == (LAENGE, UNTEN, OBEN),
       f"{vorgabe.bauraum_tiefe_mm:g} / {vorgabe.bauraum_unterkante_mm:g} / "
       f"{vorgabe.bauraum_oberkante_mm:g}")
pruefe("gerechnet wird mit Sicherheit: Bodenabstand 45 mm (30 + 15)",
       vorgabe.bodenabstand_mm == BODEN, f"{vorgabe.bodenabstand_mm:g} mm")
pruefe("die Bauraumpruefung ist eingeschaltet, Nachziehen auch",
       vorgabe.bauraum_pruefen and vorgabe.nachziehen)
pruefe("das Hauptelement darf nicht laenger werden als der Bauraum",
       vorgabe.haupt_sehne_max_mm <= LAENGE, f"{vorgabe.haupt_sehne_max_mm:g} mm")
kasten = vorgabe.bauraum()
pruefe("nach oben bleiben dem Fluegel 350 - 45 = 305 mm",
       abs(kasten.height_mm - 305.0) < 1e-9, f"{kasten.height_mm:g} mm")

aus_datei = schleife.bauraum_aus_config(cfg)
pruefe("config/default.yaml sagt dasselbe",
       aus_datei == {"bauraum_tiefe_mm": LAENGE, "bauraum_unterkante_mm": UNTEN,
                     "bauraum_oberkante_mm": OBEN}, str(aus_datei))
pruefe("und rechnet ebenfalls mit 45 mm Bodenabstand",
       float(cfg.get("simulation.bodenabstand_mm")) == BODEN,
       f"{cfg.get('simulation.bodenabstand_mm')} mm")


class AlteConfig:
    """Eine Konfiguration von vor November 2026: hoehe_mm statt oberkante_mm."""
    werte = {"bauraum.tiefe_mm": 700.0, "bauraum.bodenabstand_mm": 0.0,
             "bauraum.hoehe_mm": 200.0}

    def get(self, schluessel, ersatz=None):
        return self.werte.get(schluessel, ersatz)


alt = schleife.bauraum_aus_config(AlteConfig())
pruefe("eine alte Konfiguration (hoehe_mm) funktioniert weiter",
       alt["bauraum_oberkante_mm"] == 200.0 and alt["bauraum_tiefe_mm"] == 700.0,
       str(alt))

# ----------------------------------------------------------------------
print("\n-- Was nicht zusammenpasst, faellt vor dem Start auf")

zu_tief = schleife.Laufkonfiguration(bodenabstand_mm=20.0)
pruefe("Bodenabstand 20 mm wird abgelehnt (unter der Mindesthoehe)",
       any("Mindesthoehe" in p for p in zu_tief.bauraum_probleme()),
       "; ".join(zu_tief.bauraum_probleme()))
zu_hoch = schleife.Laufkonfiguration(bodenabstand_mm=360.0)
pruefe("Bodenabstand 360 mm wird abgelehnt (ueber der Oberkante)",
       any("Oberkante" in p for p in zu_hoch.bauraum_probleme()))
pruefe("Bodenabstand 30, 45 und 80 mm sind in Ordnung",
       not vorgabe.bauraum_probleme()
       and not schleife.Laufkonfiguration(bodenabstand_mm=30.0).bauraum_probleme()
       and not schleife.Laufkonfiguration(bodenabstand_mm=80.0).bauraum_probleme())
try:
    schleife.Lauf(arbeit / "abgelehnt", dna).start(
        schleife.Laufkonfiguration(elemente=1, population=3, bodenabstand_mm=20.0))
    abgelehnt = False
except ValueError as fehler:
    abgelehnt = "Mindesthoehe" in str(fehler)
pruefe("ein Lauf mit 20 mm Bodenabstand wird gar nicht erst angelegt",
       abgelehnt and not (arbeit / "abgelehnt" / schleife.ZUSTANDSDATEI).exists())


# ----------------------------------------------------------------------
def ausmasse(lauf, genom):
    erbgut = lauf._erbgut()
    platziert = wing.assemble(dna, erbgut.zu_elementen(np.array(genom)),
                              lauf.konfiguration.abtriebsrichtung, erbgut.main_index)
    punkte = np.vstack([p.contour for p in platziert])
    return float(np.ptp(punkte[:, 0])), float(np.ptp(punkte[:, 1]))


print("\n-- Jeder Kandidat passt hinein, keiner wird verschenkt")

laeufe = {}
for elemente in (1, 2, 3):
    lauf = schleife.Lauf(arbeit / f"lauf_{elemente}", dna)
    lauf.start(schleife.Laufkonfiguration(elemente=elemente, population=16,
                                          generationen=3, zufallszahl=elemente))
    laeufe[elemente] = lauf
    pop = lauf.zustand["population"]
    masse = [ausmasse(lauf, k["genom"]) for k in pop]
    laengste = max(m[0] for m in masse)
    hoechste = max(m[1] for m in masse)
    aussortiert = [k for k in pop if k["status"] == "gescheitert"]
    nachgezogen = sum(k["herkunft"].get("nachgezogen", 0) for k in pop)
    pruefe(f"{elemente} Element(e): alle 16 Kandidaten passen hinein",
           laengste <= LAENGE + 1e-6 and hoechste <= OBEN - BODEN + 1e-6,
           f"laengster {laengste:.0f} mm, hoechster {hoechste:.0f} mm "
           f"({nachgezogen} Entwuerfe ersetzt)")
    pruefe(f"{elemente} Element(e): kein Platz verschenkt, keiner aussortiert",
           not aussortiert, f"{len(aussortiert)} aussortiert")

nachgezogen3 = sum(k["herkunft"].get("nachgezogen", 0)
                   for k in laeufe[3].zustand["population"])
pruefe("bei drei Elementen musste tatsaechlich ersetzt werden",
       nachgezogen3 > 0, f"{nachgezogen3} Entwuerfe verworfen")
ersetzt = next((k for k in laeufe[3].zustand["population"]
                if k["herkunft"].get("nachgezogen")), None)
if ersetzt is not None:
    text = (laeufe[3].generationsordner() / f"kandidat_{ersetzt['nummer']:02d}"
            / "herkunft.txt").read_text(encoding="utf-8")
    pruefe("und die herkunft.txt sagt das", "verworfen" in text)

# Naechste Generation: Kreuzung und Mutation duerfen nicht hinausfuehren.
lauf3 = laeufe[3]
for k in lauf3.zustand["population"]:
    ordner = lauf3.generationsordner() / f"kandidat_{k['nummer']:02d}"
    (ordner / "ERGEBNIS.txt").write_text(
        f"status = ok\nabtrieb = {1.0 + 0.01 * k['nummer']:.3f}\nwiderstand = 0.4\n",
        encoding="utf-8")
    (ordner / "FERTIG").write_text("ok\n", encoding="utf-8")
lauf3.naechste_generation()
pop2 = lauf3.zustand["population"]
masse2 = [ausmasse(lauf3, k["genom"]) for k in pop2]
pruefe("auch Generation 2 (Kreuzung, Mutation) bleibt im Bauraum",
       lauf3.generation == 2 and all(m[0] <= LAENGE + 1e-6 and m[1] <= OBEN - BODEN + 1e-6
                                     for m in masse2)
       and not [k for k in pop2 if k["status"] == "gescheitert"],
       f"laengster {max(m[0] for m in masse2):.0f} mm, "
       f"hoechster {max(m[1] for m in masse2):.0f} mm")

# ----------------------------------------------------------------------
print("\n-- Nachgemessen an der echten STEP")

try:
    from fse_aero import kern
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.STEPControl import STEPControl_Reader
    cad_da = True
except ImportError:
    cad_da = False

if not cad_da:
    print("  (uebersprungen - CAD-Kern cadquery-ocp fehlt)")
else:
    werte = []
    for k in laeufe[3].zustand["population"][:4]:
        ordner = laeufe[3].generationsordner() / f"kandidat_{k['nummer']:02d}"
        step = kern.geometrie_aus_ordner(ordner)
        leser = STEPControl_Reader()
        leser.ReadFile(str(step))
        leser.TransferRoots()
        box = Bnd_Box()
        BRepBndLib.Add_s(leser.OneShape(), box)
        lo, hi = box.CornerMin(), box.CornerMax()
        # Die STEP behaelt die Nase im Ursprung; ueber der Strasse steht der
        # Fluegel erst, wenn das Makro ihn um nase_ueber_strasse_mm anhebt.
        from fse_aero import abgleich as _abgleich
        nase = float(_abgleich.lies_parameter(
            solidworks.finde_uebersicht(ordner))["nase_ueber_strasse_mm"])
        werte.append((hi.X() - lo.X(), lo.Y() + nase, hi.Y() + nase))
    # Die Huelle von OpenCascade ist um eine Toleranz aufgeweitet (< 0,1 mm).
    pruefe("tiefster Punkt jeder STEP liegt 45 mm ueber der Strasse (nie unter 30)",
           all(abs(w[1] - BODEN) < 0.2 for w in werte),
           ", ".join(f"{w[1]:.2f}" for w in werte))
    pruefe("hoechster Punkt hoechstens 350 mm",
           all(w[2] <= OBEN + 0.2 for w in werte),
           ", ".join(f"{w[2]:.0f}" for w in werte))
    pruefe("Laenge hoechstens 580 mm",
           all(w[0] <= LAENGE + 0.2 for w in werte),
           ", ".join(f"{w[0]:.0f}" for w in werte))

# ----------------------------------------------------------------------
print("\n-- Ohne Nachziehen greift der Vorfilter")

lauf_ohne = schleife.Lauf(arbeit / "ohne_nachziehen", dna)
lauf_ohne.start(schleife.Laufkonfiguration(elemente=3, population=16, generationen=2,
                                           zufallszahl=3, nachziehen=False))
gruende = [k.get("grund", "") for k in lauf_ohne.zustand["population"]
           if k["status"] == "gescheitert"]
zu_lang = [g for g in gruende if "lang, der Bauraum erlaubt 580" in g]
pruefe("zu lange Entwuerfe werden aussortiert und kosten keine Rechnung",
       len(zu_lang) > 0, zu_lang[0] if zu_lang else f"{len(gruende)} aussortiert")
ergebnis = (lauf_ohne.generationsordner() / "kandidat_{:02d}".format(
    next(k["nummer"] for k in lauf_ohne.zustand["population"]
         if "lang" in k.get("grund", ""))) / "ERGEBNIS.txt") if zu_lang else None
pruefe("ihre ERGEBNIS.txt sagt status = vorfilter",
       ergebnis is not None and "status = vorfilter" in ergebnis.read_text(encoding="utf-8"))

# ----------------------------------------------------------------------
print("\n-- Der Schlitz muss sich verengen (seit 16.11.2026)")

from fse_aero import optimize  # noqa: E402

# Platz 1 der Mini-Studie vom 13.11.2026 (G03-K03): beide Flaps sitzen mit der
# Nase HINTER der Hinterkante davor (Overlap -4,7 und -5,2 mm) - kein Schlitz.
G03K03 = np.array([
    0.03534786539922648, 0.04145154589784403, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0.005436154454444042, 205.73717248391742, -0.566296734755261, 0.0, 0.0,
    0.03057222232426079, 0.3437596736499218, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0.014113962585675117, 48.66274927095105, 13.40342755912227, -0.04714630549225424, 0.003,
    0.043914270776776156, 0.12153461914341177, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0.007154348814465011, 34.838782994288316, 19.36867001893879, -0.07300467489330924,
    0.055172263520596065])
# Das Erbgut stammt aus der Zeit, als Overlap und Spalt Anteile der eigenen
# Sehne waren (bis 16.11.2026) - hier in mm umgerechnet (Flaps 100,117 und
# 71,676 mm = Main 205,737 mm x 48,66 % bzw. 34,84 %).
for _platz, _anteil in ((32, 30), (33, 30), (49, 47), (50, 47)):
    G03K03[_platz] *= G03K03[13] * G03K03[_anteil] / 100.0   # x Sehne des Flaps
erb_alt = optimize.Erbgut(dna=dna, space=wing.BuildSpace(625, 30, 320), anzahl=3, main_index=0,
                          grenzen=optimize.Grenzen(overlap_von_mm=-20.0, overlap_bis_mm=50.0))
alt = wing.assemble(dna, erb_alt.zu_elementen(G03K03), True, 0)
schlitze = [wing.slot_verengung(a, b) for a, b in zip(alt, alt[1:])]
pruefe("G03-K03 wird nachgebaut: Spalt 5,4 und 5,6 mm",
       [round(wing.slot_gap(a, b)[0], 1) for a, b in zip(alt, alt[1:])] == [5.4, 5.6],
       str([round(wing.slot_gap(a, b)[0], 2) for a, b in zip(alt, alt[1:])]))
pruefe("G03-K03: Eintritt und Austritt fast gleich weit - der Schlitz verengt sich nicht",
       all(0.9 < e / x < 1.05 for e, x in schlitze), str([(round(e, 2), round(x, 2)) for e, x in schlitze]))
probleme = wing.check_geometry(alt)
pruefe("die Geometriepruefung meldet es fuer beide Flaps",
       sum("verengt sich nicht" in q for q in probleme) == 2, "; ".join(probleme))
pruefe("mit min_verengung = 0 ist die Pruefung aus", wing.check_geometry(alt, min_verengung=0.0) == [])

mit = G03K03.copy()
mit[32], mit[49] = 10.0, 7.2             # Overlap 10 % der eigenen Sehne, in mm
mit[33], mit[50] = 5.36, 5.61            # Spalt in mm wie vorher
neu = wing.assemble(dna, erb_alt.zu_elementen(mit), True, 0)
schlitze = [wing.slot_verengung(a, b) for a, b in zip(neu, neu[1:])]
pruefe("derselbe Fluegel mit Overlap 10 %: Schlitz verengt sich (Eintritt > 1,1 x Austritt)",
       all(e / x > 1.1 for e, x in schlitze) and wing.check_geometry(neu) == [],
       str([(round(e, 2), round(x, 2)) for e, x in schlitze]))
pruefe("die Kennwerte nennen Eintritt und Austritt je Schlitz",
       len(wing.summary(neu)["schlitze_mm"]) == 2)

cfg_v = schleife.Laufkonfiguration(elemente=3, overlap_von_mm=-20.0, overlap_bis_mm=50.0)
lauf_v = schleife.Lauf(arbeit / "verengung", dna)
grund = lauf_v._vorfilter(G03K03, erb_alt, cfg_v)
pruefe("der Vorfilter der Schleife sortiert G03-K03 aus (kostet keine Rechnung)",
       "verengt sich nicht" in grund, grund)
pruefe("... und laesst den Fluegel mit echtem Schlitz durch", lauf_v._vorfilter(mit, erb_alt, cfg_v) == "")
cfg_aus = schleife.Laufkonfiguration(elemente=3, min_verengung=0.0)
pruefe("mit min_verengung = 0 sortiert der Vorfilter nicht nach dem Schlitz",
       "verengt" not in lauf_v._vorfilter(G03K03, erb_alt, cfg_aus))
pruefe("die Grenze reist in die Grenzen der Optimierung mit",
       cfg_v.grenzen().min_verengung == wing.MIN_VERENGUNG == 1.1)

# ----------------------------------------------------------------------
print("\n-- Overlap und Spalt absolut in mm (Phi, 16.11.2026)")
g = schleife.Laufkonfiguration().grenzen()
pruefe("Vorgabe: Overlap 0 bis 50 mm, Spalt 3 bis 30 mm",
       (g.overlap_von_mm, g.overlap_bis_mm, g.spalt_von_mm, g.spalt_bis_mm) == (0.0, 50.0, 3.0, 30.0))
erb_mm = optimize.Erbgut(dna=dna, space=wing.BuildSpace(625, 30, 320), anzahl=3, main_index=0,
                         grenzen=g)
unten, oben = erb_mm.bereiche()
pruefe("die Grenzen stehen so im Erbgut (Flap 1: Gen 32/33)",
       unten[32] == 0.0 and oben[32] == 50.0 and unten[33] == 3.0 and oben[33] == 30.0)
elemente = erb_mm.zu_elementen(mit)
pruefe("Gen = Millimeter: Overlap 10,0 / 7,2 mm, Spalt 5,36 / 5,61 mm",
       [round(e.overlap_mm, 2) for e in elemente[1:]] == [10.0, 7.2]
       and [round(e.gap_mm, 2) for e in elemente[1:]] == [5.36, 5.61])
alt_lauf = schleife.Lauf(arbeit / "alter_lauf", dna)
alt_lauf.zustand = {"konfiguration": {"elemente": 3, "overlap_min": 0.04, "overlap_max": 0.3}}
try:
    alt_lauf.konfiguration
    gemeldet = ""
except RuntimeError as fehler:
    gemeldet = str(fehler)
pruefe("ein Lauf vom alten Werkzeug (Anteil Sehne) wird nicht falsch weitergerechnet",
       "Anteil der Sehne" in gemeldet, gemeldet[:90])

# ----------------------------------------------------------------------
shutil.rmtree(arbeit, ignore_errors=True)
print()
print("=" * 62)
print(f"{sum(ergebnisse)} von {len(ergebnisse)} Pruefungen bestanden")
sys.exit(0 if all(ergebnisse) else 1)
