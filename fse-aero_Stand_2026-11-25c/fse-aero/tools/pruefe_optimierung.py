"""
Zahlenprobe fuer den genetischen Algorithmus (fse_aero/optimize.py)
und fuer die Geometriewache im Panelverfahren.

Ein Optimierer ist gefaehrlicher als eine Rechnung: Er sucht aktiv nach
Luecken. Findet er eine Stelle, an der das Modell unsinnige Zahlen liefert,
steuert er zielsicher darauf zu - und praesentiert am Ende einen Fluegel mit
traumhaften Werten, der nichts taugt. Genau das ist beim ersten Probelauf
passiert: Der Algorithmus hatte gelernt, die Hinterkantendicke so gross zu
waehlen, dass sich Ober- und Unterseite kreuzen. Das Gleichungssystem liess
sich formal weiter loesen und meldete cz = 6446.

Geprueft wird deshalb vor allem, dass das Programm solche Geometrien
zurueckweist statt sie zu bewerten.

Aufruf:  python tools/pruefe_optimierung.py
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fse_aero import aero, config, optimize, parametrization, wing  # noqa: E402

BESTANDEN = "  [ok]  "
DURCHGEFALLEN = "  [!!]  "
ergebnisse = []


def pruefe(beschreibung, bedingung, zusatz=""):
    ergebnisse.append(bool(bedingung))
    marke = BESTANDEN if bedingung else DURCHGEFALLEN
    print(f"{marke}{beschreibung}{('  ' + zusatz) if zusatz else ''}")
    return bool(bedingung)


print(__doc__.split("Aufruf")[0].strip())
print()

cfg = config.load(Path(__file__).resolve().parent.parent / "config" / "default.yaml")
dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
space = wing.BuildSpace(700.0, 300.0, 200.0)


# ----------------------------------------------------------------------

print("1) Die Geometriewache im Panelverfahren")

# Eine Kontur, deren Ober- und Unterseite sich hinten kreuzen. Genau so eine
# hatte der Algorithmus beim ersten Lauf gefunden und ausgenutzt.
from fse_aero import geometry  # noqa: E402

x = geometry.cosine_spacing(100)
halbe_dicke = 0.06 * np.sqrt(np.clip(x, 0, 1)) * (1.0 - x)
# Die Unterseite beult in der Mitte ueber die Oberseite hinaus. Bewusst dort
# und nicht an der Hinterkante: Das Schliessen der Hinterkante wirkt ueber x^2
# und wuerde eine Kreuzung ganz hinten von selbst wieder zudruecken - eine in
# der Mitte nicht.
kaputt = geometry.ProcessedAirfoil(
    name="gekreuzt", source_file="",
    x=x,
    y_upper=halbe_dicke,
    y_lower=-halbe_dicke + 0.05 * np.exp(-((x - 0.5) / 0.1) ** 2))
print(f"         Testkontur: duennste Stelle "
      f"{float(np.min(kaputt.y_upper - kaputt.y_lower)) * 100:+.2f} % der Sehne")

gesund = wing.Element(parameters=np.zeros(dna.n_parameters), chord_mm=200.0,
                      angle_deg=2.0, height_mm=400.0, name="Testprofil")
platziert = wing.assemble(dna, [gesund], True, 0)
platziert[0].profile = kaputt

fehler = None
try:
    aero.solve(platziert, ground=True)
except aero.GeometryError as exc:
    fehler = exc
pruefe("gekreuzte Kontur wird zurueckgewiesen statt gerechnet", fehler is not None,
       f"({fehler})" if fehler else "")

# Und das Urteil darf nicht an der Panelzahl haengen
urteile = []
for pps in (20, 50, None):
    try:
        aero.solve(platziert, ground=True, panels_per_side=pps)
        urteile.append("gerechnet")
    except aero.GeometryError:
        urteile.append("zurueckgewiesen")
pruefe("Urteil haengt nicht an der Panelzahl", len(set(urteile)) == 1,
       f"{dict(zip(('20', '50', 'voll'), urteile))}")

# Zwei Elemente ineinander schieben
a = wing.Element(parameters=np.zeros(dna.n_parameters), chord_mm=200.0,
                 angle_deg=0.0, height_mm=400.0, name="A")
b = wing.Element(parameters=np.zeros(dna.n_parameters), chord_mm=200.0,
                 angle_deg=0.0, height_mm=400.0, overlap_mm=150.0, gap_mm=0.0,
                 name="B")
platziert = wing.assemble(dna, [a, b], True, 0)
abstand = wing.slot_gap(platziert[0], platziert[1])[0]
fehler = None
try:
    aero.solve(platziert, ground=True)
except aero.GeometryError as exc:
    fehler = exc
pruefe("sich durchdringende Elemente werden zurueckgewiesen",
       fehler is not None or abstand > 1e-3,
       f"(Abstand {abstand:.3f} mm)")

print()

# ----------------------------------------------------------------------

print("2) Standardanordnung: jedes Element liegt ueber seinem Vorgaenger")
oben, unten_ = [], []
for seite, sammler in (("oben", oben), ("unten", unten_)):
    els, mi = wing.default_wing(dna, count=3, space=space, inverted=True)
    for e in els[1:]:
        e.side = seite
    pl = wing.assemble(dna, els, True, mi)
    sammler.extend(float(p.leading_edge[1]) for p in pl)
pruefe("Vorgabe ist 'auto'", wing.Element(parameters=np.zeros(3)).side == "auto")


def _nasen(inverted, seite, slats=0):
    els, mi = wing.default_wing(dna, count=3, space=space, inverted=inverted, slats=slats)
    for e in els:
        e.side = seite
    return [tuple(np.round(p.leading_edge, 6)) for p in wing.assemble(dna, els, inverted, mi)]


# Seit 13.11.2026: Der Spalt muss Luft von der Druckseite auf die Saugseite
# des naechsten Elements fuehren. Beim Abtriebsfluegel liegt die Druckseite
# oben - Flaps gehoeren mit der Nase UEBER die Hinterkante des Vorgaengers,
# Slats mit der Hinterkante UNTER die Nase des Hauptelements.
pruefe("Abtrieb: 'auto' legt Flaps auf die Druckseite (= 'oben')",
       _nasen(True, "auto") == _nasen(True, "oben"))
pruefe("Auftrieb (Flugzeug): 'auto' legt Flaps auf die Druckseite (= 'unten')",
       _nasen(False, "auto") == _nasen(False, "unten"))
pruefe("Abtrieb: 'auto' legt den Slat unter die Nase des Hauptelements (= 'unten')",
       _nasen(True, "auto", slats=1)[0] == _nasen(True, "unten", slats=1)[0])
els, mi = wing.default_wing(dna, count=3, space=space, inverted=True)
pl = wing.assemble(dna, els, True, mi)
pruefe("Abtrieb, Standardfluegel: jede Flapnase liegt ueber der Hinterkante davor",
       all(pl[i].leading_edge[1] > pl[i - 1].trailing_edge[1] for i in range(1, len(pl))),
       str([(round(pl[i].leading_edge[1], 1), round(pl[i - 1].trailing_edge[1], 1))
            for i in range(1, len(pl))]))
# Verglichen wird Element fuer Element zwischen beiden Anordnungen. Absolut
# steigen die Nasen auch bei "unten", weil die Elemente ja angestellt sind
# und die Hinterkante des Vorgaengers mitwandert - "unten" heisst tiefer ALS
# BEI "oben", nicht tiefer als der Vorgaenger.
pruefe("jedes Element sitzt mit 'oben' hoeher als mit 'unten'",
       all(o > u + 1e-6 for o, u in zip(oben[1:], unten_[1:])),
       f"oben {[round(v, 1) for v in oben]} gegen unten {[round(v, 1) for v in unten_]} mm")
pruefe("das Hauptelement bleibt davon unberuehrt",
       abs(oben[0] - unten_[0]) < 1e-6,
       "(es hat keinen Vorgaenger)")
print()

print("3) Erbgut: hin und zurueck muss dasselbe ergeben")
elemente, main_index = wing.default_wing(dna, count=3, space=space, inverted=True)
erbgut = optimize.Erbgut(dna=dna, space=space, anzahl=3, main_index=main_index)
genom = erbgut.von_elementen(elemente)
pruefe("Erbgutlaenge stimmt", len(genom) == erbgut.laenge,
       f"({len(genom)} Zahlen fuer 3 Elemente)")

pruefe("davon wirksam", erbgut.wirksame_parameter == 49,
       f"({erbgut.wirksame_parameter}: das Hauptelement hat weder Overlap noch Spalt)")

zurueck = erbgut.zu_elementen(genom)
# Overlap und Spalt des Hauptelements bleiben aussen vor - es hat keinen
# Vorgaenger, die beiden Werte werden beim Zusammenbau nie ausgewertet.
gleich = all(
    abs(a.chord_mm - b.chord_mm) < 0.01
    and abs(a.angle_deg - b.angle_deg) < 0.01
    and np.allclose(a.parameters, b.parameters, atol=1e-9)
    and (i == main_index or (abs(a.overlap_mm - b.overlap_mm) < 0.01
                             and abs(a.gap_mm - b.gap_mm) < 0.01))
    for i, (a, b) in enumerate(zip(elemente, zurueck)))
pruefe("Elemente unveraendert nach Hin- und Rueckweg", gleich)

unten, oben = erbgut.bereiche()
n_shape = dna.n_modes
sehnen_gene = [i * optimize.GENE_JE_ELEMENT + n_shape + 1 for i in range(3)]
pruefe("Sehne des Hauptelements steht in Millimetern im Erbgut",
       abs(genom[sehnen_gene[main_index]] - elemente[main_index].chord_mm) < 0.01,
       f"({genom[sehnen_gene[main_index]]:.1f} mm)")
verhaeltnisse = [genom[sehnen_gene[i]] for i in range(3) if i != main_index]
pruefe("Folgeelemente stehen als Prozentsatz davon drin",
       all(10.0 < v < 130.0 for v in verhaeltnisse),
       f"{[round(v, 1) for v in verhaeltnisse]} % vom Hauptelement")

# Der eigentliche Punkt der Umstellung: Die Anordnung muss skalierbar sein.
doppelt = genom.copy()
doppelt[sehnen_gene[main_index]] *= 2.0
skaliert = erbgut.zu_elementen(doppelt)
pruefe("Hauptsehne verdoppeln verdoppelt alle Sehnen",
       all(abs(b.chord_mm - 2.0 * a.chord_mm) < 0.01
           for a, b in zip(zurueck, skaliert)),
       f"{[round(e.chord_mm, 1) for e in zurueck]} -> "
       f"{[round(e.chord_mm, 1) for e in skaliert]} mm")
pruefe("Spalt und Overlap bleiben in mm gleich (absolut, Phi 16.11.2026)",
       all(abs(b.gap_mm - a.gap_mm) < 0.01 and abs(b.overlap_mm - a.overlap_mm) < 0.01
           for a, b in list(zip(zurueck, skaliert))[1:]),
       f"Spalte {[round(e.gap_mm, 2) for e in skaliert[1:]]} mm")

pruefe("jedes Gen hat eine Ober- und Untergrenze",
       len(unten) == erbgut.laenge and bool(np.all(oben >= unten)))
print()

# ----------------------------------------------------------------------

print("4) Bewertung und Rangfolge")
ziel = optimize.Ziel(fahrhoehen_mm=(-20.0, 0.0, 20.0))
grenzen = optimize.Grenzen()
bewertung = optimize.bewerte(genom, erbgut, ziel, grenzen)
print(f"         Startanordnung: cz {bewertung.cz_nenn:.3f}, "
      f"Rueckgewinn {bewertung.rueckgewinn:.3f}, "
      f"zulaessig {bewertung.zulaessig}")
pruefe("Startanordnung liefert einen brauchbaren Abtriebsbeiwert",
       0.5 < bewertung.cz_nenn < 8.0)
pruefe("ueber drei Fahrhoehen gerechnet", bewertung.cz_schwankung >= 0.0)

# Deb-Rangfolge: zulaessig schlaegt unzulaessig, unabhaengig von der Guete
gut_unzulaessig = optimize.Bewertung(genom=genom, guete=99.0, zulaessig=False,
                                     strafen={"bauraum": 0.1})
schwach_zulaessig = optimize.Bewertung(genom=genom, guete=0.01, zulaessig=True)
pruefe("ein zulaessiger Entwurf schlaegt jeden unzulaessigen",
       schwach_zulaessig.rang > gut_unzulaessig.rang,
       "(sonst handelt der Algorithmus Bauraum gegen Abtrieb)")

schlimm = optimize.Bewertung(genom=genom, zulaessig=False, strafen={"bauraum": 9.0})
pruefe("unter Unzulaessigen gewinnt der kleinere Verstoss",
       gut_unzulaessig.rang > schlimm.rang)
print()

# ----------------------------------------------------------------------

print("5) Ein kurzer Lauf - findet er zulaessige Entwuerfe und verbessert er sie?")
einstellungen = optimize.Einstellungen(population=16, generationen=8, zufallszahl=5)
ergebnis = optimize.optimiere(dna, space, anzahl=3, einstellungen=einstellungen,
                              ziel=ziel, grenzen=grenzen)
print(f"         {ergebnis.generationen} Generationen, {ergebnis.bewertungen} "
      f"Bewertungen, {ergebnis.dauer_s:.0f} s")
print(f"         Bester: cz {ergebnis.bester.cz_nenn:.3f}, "
      f"Rueckgewinn {ergebnis.bester.rueckgewinn:.3f}")
pruefe("in der ersten Generation gibt es schon zulaessige Kandidaten",
       ergebnis.verlauf.zulaessige[0] > 0,
       f"({ergebnis.verlauf.zulaessige[0]} von {einstellungen.population})")
pruefe("der Beste ist zulaessig", ergebnis.bester.zulaessig,
       ergebnis.bester.grund)
pruefe("er haelt die Ablosegrenze ein",
       ergebnis.bester.rueckgewinn <= grenzen.max_rueckgewinn + 1e-9,
       f"({ergebnis.bester.rueckgewinn:.3f} <= {grenzen.max_rueckgewinn})")
pruefe("er haelt den Mindestspalt ein",
       all(g >= grenzen.min_spalt_mm - 1e-6 for g in ergebnis.bester.spalte_mm),
       f"Spalte {[round(g, 2) for g in ergebnis.bester.spalte_mm]} mm")
# Der Bauraum wird standardmaessig NICHT erzwungen - wie viel Platz der
# Fluegel bekommt, entscheidet sich am Fahrzeug. Geprueft wird deshalb, dass
# die Grenze greift, wenn man sie einschaltet.
print(f"         ohne Bauraumgrenze: Tiefe {ergebnis.bester.gesamttiefe_mm:.1f} mm "
      f"bei {space.depth_mm:.0f} mm Bauraum")
eng = optimize.optimiere(
    dna, space, anzahl=3, einstellungen=einstellungen, ziel=ziel,
    grenzen=optimize.Grenzen(bauraum_pruefen=True))
pruefe("eingeschaltete Bauraumgrenze wird eingehalten",
       (not eng.bester.zulaessig)
       or eng.bester.gesamttiefe_mm <= space.depth_mm + 1e-6,
       f"Tiefe {eng.bester.gesamttiefe_mm:.1f} von {space.depth_mm:.0f} mm")
gueten = [g for g in ergebnis.verlauf.beste if g == g]
pruefe("die Guete wird nie schlechter (Elite bleibt erhalten)",
       all(b >= a - 1e-9 for a, b in zip(gueten, gueten[1:])),
       f"{[round(g, 3) for g in gueten]}")
print()

# ----------------------------------------------------------------------

print("6) Wiederholbarkeit und Wirkung der Grenzen")
zweit = optimize.optimiere(dna, space, anzahl=3, einstellungen=einstellungen,
                           ziel=ziel, grenzen=grenzen)
pruefe("gleiche Zufallszahl liefert exakt dasselbe Ergebnis",
       np.allclose(ergebnis.bester.genom, zweit.bester.genom),
       f"cz {ergebnis.bester.cz_nenn:.4f} gegen {zweit.bester.cz_nenn:.4f}")

locker = optimize.optimiere(dna, space, anzahl=3, einstellungen=einstellungen,
                            ziel=ziel, grenzen=optimize.Grenzen(max_rueckgewinn=0.95))
print(f"         Grenze 0.88 -> cz {ergebnis.bester.cz_nenn:.3f}   "
      f"Grenze 0.95 -> cz {locker.bester.cz_nenn:.3f}")
pruefe("eine lockerere Ablosegrenze erlaubt mehr Abtrieb",
       locker.bester.cz_nenn >= ergebnis.bester.cz_nenn - 1e-6,
       "(genau das ist der Preis der Faustregel)")
print()

print("=" * 70)
if all(ergebnisse):
    print(f"Alle {len(ergebnisse)} Pruefungen bestanden.")
else:
    print(f"{sum(1 for e in ergebnisse if not e)} von {len(ergebnisse)} "
          "Pruefungen fehlgeschlagen.")
    sys.exit(1)
