"""
Zahlenprobe fuer den Treiber und das Studienfenster.

Worum es geht
-------------
Der Treiber (fse_aero/treiber.py) ist die Kette selbst: CAD, Abgleich,
Bewertung, Flagge. Er wird von drei Seiten benutzt - vom
Kommandozeilenwerkzeug, vom Studienfenster und spaeter vom Rechenknoten.
Geht hier etwas kaputt, geht es ueberall zugleich kaputt, und zwar leise:
Ein Kandidat wuerde als gescheitert vermerkt statt gerechnet, und der Lauf
liefe weiter, als waere nichts.

Geprueft wird deshalb vor allem, was passiert, wenn etwas SCHIEFGEHT:

  * ein CAD, das nichts hinterlaesst, macht den Kandidaten nicht still
    kaputt, sondern schreibt einen Grund in ERGEBNIS.txt
  * ein Programm, das es gar nicht gibt, ebenso
  * ohne gebaute Geometrie schaltet sich der Abgleich von selbst ab,
    statt ueber eine fehlende Datei zu stolpern
  * die Flagge FERTIG kommt immer zuletzt
  * ein Abbruch mittendrin laesst einen fortsetzbaren Lauf zurueck,
    keinen halben

Dazu das Studienfenster, sofern der Rechner eines anzeigen kann: Es wird
aufgebaut, ein Lauf angelegt, gefahren und der Abschluss geprueft - alles
unsichtbar, ohne dass ein Fenster aufgeht.

Aufruf:  python tools/pruefe_studie.py
"""

import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from fse_aero import schleife, starccm, treiber  # noqa: E402
from fse_aero.parametrization import ProfileDNA  # noqa: E402

BESTANDEN = "  [ok]  "
DURCHGEFALLEN = "  [!!]  "
ergebnisse = []


def pruefe(beschreibung, bedingung, zusatz=""):
    ergebnisse.append(bool(bedingung))
    marke = BESTANDEN if bedingung else DURCHGEFALLEN
    print(f"{marke}{beschreibung}{('  ' + zusatz) if zusatz else ''}")
    return bool(bedingung)


print("\nTreiber und Studienfenster")
print("=" * 62)

DNA = ProfileDNA.load(WURZEL / "data" / "processed" / "profil_dna.npz")
arbeit = Path(tempfile.mkdtemp(prefix="fse_studie_"))


def neuer_lauf(name, **einstellungen) -> schleife.Lauf:
    cfg = schleife.Laufkonfiguration(
        elemente=einstellungen.pop("elemente", 1),
        population=einstellungen.pop("population", 4),
        generationen=einstellungen.pop("generationen", 2),
        **einstellungen)
    lauf = schleife.Lauf(arbeit / name, DNA)
    lauf.start(cfg)
    return lauf


# ----------------------------------------------------------------------
print("\n-- Ohne CAD kommt die Kette trotzdem durch")
print("   (das Panelverfahren rechnet aus der Kontur, nicht aus der STEP)")

lauf = neuer_lauf("ohne_cad")
einst = treiber.Einstellungen(cad=treiber.CAD_AUS,
                              bewertung=treiber.BEWERTUNG_PANEL)
offen_vorher = treiber.offene_kandidaten(lauf)
pruefe("alle Kandidaten der ersten Generation stehen bereit",
       len(offen_vorher) == 4, f"{len(offen_vorher)} Ordner")

ergebnis = treiber.eine_generation(lauf, einst)
pruefe("die Generation laeuft durch", not ergebnis.get("fehler"),
       str(ergebnis.get("fehler", ""))[:80])
pruefe("und zeugt die naechste", ergebnis.get("generation") == 2,
       f"Generation {ergebnis.get('generation')}")
pruefe("es entsteht keine STEP", not list(
    (lauf.ordner / "gen_001").glob("kandidat_*/geometrie.step")))
pruefe("aber jeder Kandidat hat ein Ergebnis",
       all((o / schleife.ERGEBNISDATEI).exists()
           for o in (lauf.ordner / "gen_001").glob("kandidat_*")))
pruefe("und der Abgleich wurde gar nicht erst versucht",
       not list((lauf.ordner / "gen_001").glob("kandidat_*/abgleich.json")),
       "ohne Geometrie gaebe es nichts nachzumessen")

# ----------------------------------------------------------------------
print("\n-- Warten auf die Simulation: die Geometrie entsteht trotzdem hier")
print("   (sonst warten beide Seiten aufeinander - das Programm auf die")
print("    Ergebnisse, die Simulation auf die STEP)")

try:
    import OCP  # noqa: F401
    kern_da = True
except ImportError:
    kern_da = False

if not kern_da:
    print("         Uebersprungen - ohne CAD-Kern gibt es keine STEP zu bauen.")
    print("         (pip install cadquery-ocp)")

if kern_da:
  lauf_w = neuer_lauf("warten", population=3)
  einst_w = treiber.Einstellungen(cad=treiber.CAD_PYTHON,
                                  bewertung=treiber.BEWERTUNG_WARTEN,
                                  abgleich=True)
  offen_w = treiber.offene_kandidaten(lauf_w)
  treiber.generation_abarbeiten(lauf_w, einst_w)

  gebaut = [o for o in offen_w if (o / "geometrie.step").exists()]
  pruefe("jeder Kandidat hat eine STEP bekommen", len(gebaut) == len(offen_w),
         f"{len(gebaut)} von {len(offen_w)}")
  pruefe("und ist nachgemessen worden",
         all((o / "abgleich.json").exists() for o in offen_w))
  pruefe("die Flagge GEOMETRIE steht",
         all((o / treiber.FLAGGE_GEOMETRIE).exists() for o in offen_w))
  pruefe("aber FERTIG steht NICHT - darauf wartet das Programm ja",
         not any((o / schleife.FLAGGE_FERTIG).exists() for o in offen_w))
  pruefe("der Kandidat gilt weiter als offen",
         len(treiber.offene_kandidaten(lauf_w)) == len(offen_w))

  # Beim zweiten Blick darf die STEP nicht neu gebaut werden - sonst
  # rechnet das Programm beim Warten endlos dieselbe Geometrie.
  zeitstempel = [(o / "geometrie.step").stat().st_mtime_ns for o in offen_w]
  time.sleep(0.05)
  treiber.generation_abarbeiten(lauf_w, einst_w)
  pruefe("beim naechsten Blick wird sie nicht neu gebaut",
         zeitstempel == [(o / "geometrie.step").stat().st_mtime_ns
                         for o in offen_w])

  # Und wenn die Ergebnisse von aussen kommen, geht es weiter.
  for ordner_w in offen_w:
      schleife.schreibe_ergebnis(ordner_w / schleife.ERGEBNISDATEI,
                                 {"status": "ok", "abtrieb": 1.5})
      treiber.abschliessen(ordner_w)
  stand_w = treiber.eine_generation(lauf_w, einst_w)
  pruefe("mit Ergebnissen von aussen laeuft der Lauf weiter",
         stand_w.get("generation") == 2, f"Generation {stand_w.get('generation')}")

# ----------------------------------------------------------------------
print("\n-- Ein CAD, das nichts hinterlaesst")

lauf2 = neuer_lauf("kaputtes_cad")
ordner = treiber.offene_kandidaten(lauf2)[0]
# 'true' ist ein Programm, das erfolgreich gar nichts tut - genau der Fall,
# den ein Makro produziert, das zwar startet, aber nichts exportiert.
# Unter Windows gibt es 'true' nicht - dort tut es ein Python, das nichts tut.
nichtstun = "true" if sys.platform != "win32" else f'"{sys.executable}" -c pass'
ok, grund = treiber.cad_schritt(nichtstun, ordner)
pruefe("wird als Fehler erkannt", not ok)
pruefe("und der Grund benennt die fehlende Datei",
       "geometrie.step" in grund, grund[:70])

ok, grund = treiber.cad_schritt("gibtesnichtxyz", ordner)
pruefe("ein Programm, das es nicht gibt, ebenso", not ok, grund[:60])

treiber.gescheitert(ordner, "Probe")
werte = schleife.lies_ergebnis(ordner / schleife.ERGEBNISDATEI)
pruefe("ein gescheiterter Kandidat bekommt status und grund",
       werte.get("status") == "fehler" and werte.get("grund") == "Probe")
pruefe("und die Flagge FERTIG", (ordner / schleife.FLAGGE_FERTIG).exists())

# Die Flagge muss NACH den Nutzdaten entstehen - sonst liest der naechste
# Schritt eine Datei, die noch gar nicht fertig geschrieben ist.
pruefe("die Flagge ist juenger als die Ergebnisdatei",
       (ordner / schleife.FLAGGE_FERTIG).stat().st_mtime
       >= (ordner / schleife.ERGEBNISDATEI).stat().st_mtime)

# ----------------------------------------------------------------------
print("\n-- Anhalten laesst einen fortsetzbaren Lauf zurueck")

lauf3 = neuer_lauf("anhalten", population=6, generationen=5)
# Nach dem ersten Kandidaten abbrechen.
gezaehlt = {"n": 0}


def nach_dem_ersten() -> bool:
    gezaehlt["n"] += 1
    return gezaehlt["n"] > 1


ergebnis = treiber.eine_generation(lauf3, einst, abbrechen=nach_dem_ersten)
pruefe("der Treiber meldet den Abbruch", ergebnis.get("abgebrochen") is True)
fertige = list((lauf3.ordner / "gen_001").glob("kandidat_*/FERTIG"))
pruefe("nur ein Teil der Kandidaten ist bewertet",
       0 < len(fertige) < 6, f"{len(fertige)} von 6")
pruefe("die Generation ist nicht weitergezaehlt worden",
       lauf3.generation == 1)

# Und derselbe Aufruf macht weiter, wo er aufgehoert hat.
weiter = treiber.eine_generation(lauf3, einst)
pruefe("derselbe Aufruf setzt den Lauf fort", weiter.get("generation") == 2,
       f"jetzt Generation {weiter.get('generation')}")
pruefe("am Ende ist jeder Kandidat bewertet",
       len(list((lauf3.ordner / "gen_001").glob("kandidat_*/FERTIG"))) == 6)

# ----------------------------------------------------------------------
print("\n-- Das Panelverfahren sortiert nicht mehr vor")
print("   (bewertet wird mit CFD - ein groeberes Verfahren darf nichts wegwerfen)")

pruefe("stroemung_vorfiltern ist standardmaessig aus",
       schleife.Laufkonfiguration().stroemung_vorfiltern is False)

# ----------------------------------------------------------------------
print("\n-- Das Studienfenster")

try:
    import tkinter
    wurzel = tkinter.Tk()
    wurzel.withdraw()
    wurzel.destroy()
    anzeige = True
    grund_ohne = ""
except Exception as fehler:            # kein tkinter oder kein Bildschirm
    anzeige = False
    grund_ohne = f"{type(fehler).__name__}: {fehler}"

if not anzeige:
    print(f"         Uebersprungen - dieser Rechner zeigt kein Fenster an.")
    print(f"         ({grund_ohne})")
else:
    from fse_aero import studie

    ordner = arbeit / "fenster"
    fenster = studie.StudienFenster(
        DNA, ordner=ordner,
        vorgabe=schleife.Laufkonfiguration(elemente=1, population=4,
                                           generationen=2))
    # Unsichtbar: Die Pruefung soll niemandem ein Fenster aufmachen.
    fenster.root.withdraw()

    def pumpe(sekunden: float) -> None:
        """Das Fenster von aussen am Leben halten, ohne mainloop()."""
        ende = time.time() + sekunden
        while time.time() < ende:
            fenster.root.update()
            fenster.root.update_idletasks()
            time.sleep(0.02)

    pruefe("das Fenster baut sich auf", fenster.root.winfo_exists() == 1)
    # Was das Fenster NICHT mehr anbietet: Das Panelverfahren rechnet
    # reibungsfrei und taugt nicht als Grundlage einer Studie, und der
    # Weg ueber ein fremdes CAD wird fuer die Studie nicht gebraucht.
    pruefe("es faengt bei Star-CCM+ an - eine Rechnung nach der anderen",
           fenster.bewertung_var.get() == treiber.BEWERTUNG_STARCCM)
    pruefe("es hat ein Feld fuer den Bodenabstand, vorbelegt aus der Vorgabe",
           fenster._lies(fenster.boden, -1) == fenster.vorgabe.bodenabstand_mm,
           f"{fenster.boden.get()} mm")
    pruefe("es hat die Bauraum-Felder 580 / 30 / 350 mm, Pruefung an",
           [fenster._lies(fenster.bauraum[k], -1) for k in
            ("bauraum_tiefe_mm", "bauraum_unterkante_mm", "bauraum_oberkante_mm")]
           == [580.0, 30.0, 350.0] and fenster.bauraum_var.get(),
           ", ".join(fenster.bauraum[k].get() for k in fenster.bauraum))
    pruefe("und baut die Geometrie selbst",
           fenster.cad_var.get() == treiber.CAD_PYTHON)
    pruefe("und zwar dunkel", fenster.f.name == "dunkel", fenster.f.flaeche)
    pruefe("ohne Lauf steht der Stand auf leer",
           "Kein Lauf" in fenster.stand.cget("text"))

    # Der Weg, den das Fenster wirklich anbietet: ein eigenes Programm
    # bewertet jeden Kandidaten. Hier steht dafuer ein Dreizeiler, der
    # eine Ergebnisdatei schreibt - genau das, was spaeter Star-CCM+ tut.
    bewerter = arbeit / "bewerter.py"
    bewerter.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "ordner = Path(sys.argv[1])\n"
        "erbgut = json.loads((ordner / 'erbgut.json').read_text())['erbgut']\n"
        "wert = 1.0 + 0.01 * sum(abs(v) for v in erbgut)\n"
        "(ordner / 'ERGEBNIS.txt').write_text(\n"
        "    f'status = ok\\nabtrieb = {wert:.4f}\\nwiderstand = 0.4\\n')\n",
        encoding="utf-8")
    fenster.bewertung_var.set("befehl")
    fenster.bewertung_befehl.set(f'"{sys.executable}" "{bewerter}"')
    fenster.cad_var.set(treiber.CAD_AUS)     # kein CAD-Kern noetig
    fenster.boden.set("55")
    fenster._on_neu()
    pumpe(0.3)
    pruefe("'Neu anlegen' legt den Lauf an",
           (ordner / schleife.ZUSTANDSDATEI).exists())
    pruefe("und das Fenster kennt ihn", fenster.lauf is not None)
    pruefe("der Bauraum aus den Feldern steht im Lauf",
           fenster.lauf is not None
           and fenster.lauf.konfiguration.bauraum_tiefe_mm == 580.0
           and fenster.lauf.konfiguration.bauraum_oberkante_mm == 350.0
           and fenster.lauf.konfiguration.bauraum_pruefen)
    pruefe("der Bodenabstand aus dem Feld steht im Lauf",
           fenster.lauf is not None
           and abs(fenster.lauf.konfiguration.bodenabstand_mm - 55.0) < 1e-9,
           f"{fenster.lauf.konfiguration.bodenabstand_mm if fenster.lauf else '-'} mm")

    # Star-CCM+ gewaehlt, aber nicht eingerichtet: Das muss VOR dem Start
    # auffallen - nicht als 24 gescheiterte Kandidaten.
    import tkinter.messagebox as nachricht
    gezeigt = []
    original = nachricht.showerror
    nachricht.showerror = lambda *a, **k: gezeigt.append(a)
    fenster.bewertung_var.set(treiber.BEWERTUNG_STARCCM)
    fenster.star = starccm.StarEinstellungen(programm=str(arbeit / "kein_star"),
                                             simdatei=str(arbeit / "keine.sim"))
    fenster._on_start()
    pumpe(0.3)
    nachricht.showerror = original
    pruefe("ist Star-CCM+ nicht eingerichtet, sagt das Fenster es vor dem Start",
           len(gezeigt) == 1 and "Star-CCM+ nicht gefunden" in str(gezeigt[0])
           and fenster.arbeiter is None,
           str(gezeigt[0][0]) if gezeigt else "keine Meldung")
    fenster.bewertung_var.set("befehl")

    fenster._on_start()
    for _ in range(120):
        pumpe(0.5)
        if fenster.arbeiter is None or not fenster.arbeiter.is_alive():
            break
    pumpe(1.0)

    zustand = json.loads((ordner / schleife.ZUSTANDSDATEI).read_text(encoding="utf-8"))
    pruefe("der Lauf ist durchgelaufen", bool(zustand.get("abgeschlossen")),
           str(zustand.get("abbruchgrund", ""))[:60])
    pruefe("es gibt einen Besten", zustand.get("bester") is not None)
    pruefe("der Abschlussbericht ist geschrieben",
           (ordner / "abschluss" / "bericht.txt").exists())
    pruefe("das Verlaufsdiagramm auch",
           (ordner / "abschluss" / "verlauf.png").exists())

    pruefe("der Stand im Fenster zeigt den Abschluss",
           "Abgeschlossen" in fenster.stand.cget("text"),
           fenster.stand.cget("text").splitlines()[0])
    pruefe("die Verlaufslinie im Fenster hat Punkte",
           len(fenster.line_fuehrend.get_xdata()) == len(zustand["verlauf"]),
           f"{len(fenster.line_fuehrend.get_xdata())} Generationen gezeichnet")
    gezeichnet = [l for l in fenster.form_linien if len(l.get_xdata())]
    pruefe("und der beste Entwurf ist gezeichnet", len(gezeichnet) == 1,
           f"{len(gezeichnet)} Element(e)")

    # Der Knopf darf nicht zweimal denselben Lauf starten.
    fenster._on_start()
    pumpe(0.3)
    pruefe("ein abgeschlossener Lauf startet nicht noch einmal",
           fenster.arbeiter is None or not fenster.arbeiter.is_alive())

    fenster.root.destroy()

    # --- Beide Themen ------------------------------------------------
    # Dunkel ist die Vorgabe, hell muss aber weiter gehen: Wer das Programm
    # uebernimmt, sitzt vielleicht in einem hellen Raum, und ein Thema, das
    # nie jemand oeffnet, ist nach einem Jahr kaputt, ohne dass es auffaellt.
    from fse_aero import anzeige, viewer

    for thema in ("hell", "dunkel"):
        palette = anzeige.hole(thema)
        pruefe(f"die Palette '{thema}' gibt es", palette.name == thema)
        f2 = studie.StudienFenster(DNA, ordner=arbeit / f"thema_{thema}",
                                   thema=thema)
        f2.root.withdraw()
        f2.root.update()
        pruefe(f"das Studienfenster baut sich in '{thema}' auf",
               f2.f.flaeche == palette.flaeche, palette.flaeche)
        f2.root.destroy()

        f3 = viewer.WingViewer(DNA, None, count=2, thema=thema)
        f3.root.withdraw()
        f3.root.update()
        pruefe(f"die Live-Ansicht ebenso", f3.f.name == thema)
        pruefe(f"und die Zeichenflaeche traegt die Farbe",
               f3.figure.get_facecolor()[:3] == tuple(
                   int(palette.flaeche[i:i + 2], 16) / 255 for i in (1, 3, 5)),
               palette.flaeche)
        f3.root.destroy()

    pruefe("ein unbekanntes Thema faellt auf die Vorgabe zurueck",
           anzeige.hole("quatsch").name == anzeige.STANDARD)
    pruefe("und ein fehlendes auch", anzeige.hole(None).name == anzeige.STANDARD)

# ----------------------------------------------------------------------
print("\n" + "=" * 62)
bestanden = sum(ergebnisse)
print(f"{bestanden} von {len(ergebnisse)} Pruefungen bestanden")
if bestanden == len(ergebnisse):
    shutil.rmtree(arbeit, ignore_errors=True)
else:
    print(f"Arbeitsordner bleibt stehen: {arbeit}")
sys.exit(0 if bestanden == len(ergebnisse) else 1)
