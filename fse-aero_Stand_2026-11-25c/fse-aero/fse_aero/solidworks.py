"""
Uebergabe ans CAD: zwei Textdateien, mehr nicht.

Warum Text und keine STEP
-------------------------
STEP liefert fertige Geometrie - das CAD hat daran nichts mehr zu rechnen,
kann sie aber auch nicht mehr veraendern. Fuer die Optimierungsschleife ist
das falsch herum: Dort steht im CAD ein Modell, das bei jedem Durchlauf neue
Zahlen bekommt und sich selbst neu aufbaut. Es braucht Punkte, keine Flaechen.

Was geschrieben wird
--------------------
    profil.txt              Die Punkte, zwei Spalten x und y, durch
                            Tabulator getrennt. Keine Kopfzeile, keine
                            Einheit, keine z-Spalte - nur Zahlen. Auf
                            Sehnenlaenge 1 normiert, Nase im Ursprung.

                            Der Name bleibt in jedem Kandidatenordner
                            derselbe. Das ist Absicht: Die Skizze im CAD
                            wird einmal an diesen Namen gehaengt und passt
                            dann fuer jeden Kandidaten.

    gen_03_kandidat_07.txt  Die Uebersicht. Oben die Masse in ganzen
                            Millimetern zum Anschauen, unten dieselben
                            Werte genau, damit Makro und Abgleich daraus
                            lesen koennen. Der Dateiname sagt, aus welcher
                            Generation das Profil stammt - das erkennt man
                            also auch noch, wenn die Datei allein irgendwo
                            herumliegt.

Alles in der Ebene
------------------
Keine Spannweite, keine Austragung, kein Koerper. Gerechnet wird zwei-
dimensional; das Profil ist ein geschlossener Linienzug in der Ebene und
bleibt es bis in die Simulation.

Die Regeln, auf die es ankommt
------------------------------
1.  **Dieselben x-Werte fuer jedes Profil.** Im CAD steht eine feste
    Punktliste; bei einer neuen Variante aendern sich nur die y-Werte.

2.  **Normiert auf Sehnenlaenge 1.** Auf Groesse gebracht wird im CAD, mit
    einer einzigen Zahl. Das haelt die Punktdatei unabhaengig davon, wie
    gross der Fluegel am Ende wird.

3.  **Nase im Ursprung.** Bei mehreren Elementen beziehen sich alle Lagen
    auf die Nase des Hauptelements. Ein Slat sitzt davor und bekommt damit
    ein negatives x - das ist kein Fehler, sondern gewollt.

4.  **Kein doppelter Punkt an der Nase.** Dort treffen sich Ober- und
    Unterseite; taucht der Punkt zweimal auf, macht die Spline im CAD an
    dieser Stelle einen Knick.

Reihenfolge der Punkte
----------------------
Von der Nase ueber die Druckseite zur Hinterkante, dann ueber die Saugseite
zurueck zur Nase. Der Linienzug ist damit geschlossen, ohne dass der erste
Punkt am Ende noch einmal auftaucht.

Punktverteilung
---------------
Voreingestellt ist eine Kosinus-Verteilung: dicht an Nase und Hinterkante,
weiter in der Mitte. Der Unterschied zur gleichmaessigen Verteilung ist die
Nase. Bei 100 gleichmaessigen Punkten liegt der erste Punkt hinter der Nase
bei 1 % der Sehne - genau dort, wo die Kruemmung am groessten ist und die
Saugspitze sitzt. Kosinus setzt ihn bei 0,025 %. Wer trotzdem gleichmaessig
will: verteilung="gleichmaessig".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from . import geometry, wing

# Punkte je Profilseite. 100 oben und 100 unten ergeben zusammen 199, weil
# der Nasenpunkt nur einmal gezaehlt wird.
PUNKTE_JE_SEITE = 100

# Name der Punktdatei bei einem einzelnen Element. Bei mehreren Elementen
# bekommt jedes seine eigene, durchnummeriert: profil_1.txt, profil_2.txt.
PUNKTDATEI = "profil.txt"


class ExportFehler(ValueError):
    """Die Punktliste haelt eine der Regeln nicht ein."""


def stuetzstellen(anzahl: int = PUNKTE_JE_SEITE,
                  verteilung: str = "kosinus") -> np.ndarray:
    """Die festen x-Werte, die fuer jedes Profil gelten."""
    if verteilung == "gleichmaessig":
        return np.linspace(0.0, 1.0, int(anzahl))
    if verteilung == "kosinus":
        return geometry.cosine_spacing(int(anzahl))
    raise ValueError("verteilung muss 'kosinus' oder 'gleichmaessig' sein")


@dataclass
class Punktliste:
    """Ein Profil als geschlossener Linienzug, normiert auf Sehnenlaenge 1."""

    name: str
    punkte: np.ndarray            # (N, 2), erster Punkt ist die Nase
    x_stuetzstellen: np.ndarray   # die festen x-Werte
    druckseite_oben: bool         # welche Seite auf dem Hinweg lief
    hinterkante_scharf: bool = False

    @property
    def anzahl(self) -> int:
        return len(self.punkte)


def punktliste(foil: geometry.ProcessedAirfoil, name: str = "profil",
               anzahl: int = PUNKTE_JE_SEITE, verteilung: str = "kosinus",
               inverted: bool = True) -> Punktliste:
    """Erzeugt die Punktliste eines Profils in der vereinbarten Reihenfolge.

    Bei einem Abtriebsfluegel liegt die Druckseite oben und die Saugseite
    unten - der Hinweg laeuft also ueber die Oberseite, der Rueckweg ueber
    die Unterseite. Beim Auftriebsfluegel genau andersherum.
    """
    x = stuetzstellen(anzahl, verteilung)
    y_oben = np.interp(x, foil.x, foil.y_upper)
    y_unten = np.interp(x, foil.x, foil.y_lower)

    druckseite = y_oben if inverted else y_unten
    saugseite = y_unten if inverted else y_oben

    # Nase -> Hinterkante ueber die Druckseite, dann zurueck ueber die
    # Saugseite. Der Nasenpunkt des Rueckwegs faellt weg, er ist schon da.
    hin = np.column_stack([x, druckseite])
    zurueck = np.column_stack([x, saugseite])[::-1]

    # Bei scharfer Hinterkante treffen sich beide Seiten auch dort. Dann muss
    # zusaetzlich der erste Punkt des Rueckwegs entfallen, sonst steht die
    # Hinterkante doppelt in der Datei. Bei stumpfer Hinterkante sind es zwei
    # verschiedene Punkte, und dazwischen entsteht im CAD genau die gerade
    # Hinterkante, die dort hingehoert.
    hinterkante_scharf = abs(float(druckseite[-1] - saugseite[-1])) <= 1e-7
    zurueck = zurueck[1:-1] if hinterkante_scharf else zurueck[:-1]

    punkte = np.vstack([hin, zurueck])

    liste = Punktliste(name=name, punkte=punkte, x_stuetzstellen=x,
                       druckseite_oben=inverted,
                       hinterkante_scharf=hinterkante_scharf)
    pruefe_punktliste(liste)
    return liste


def pruefe_punktliste(liste: Punktliste, toleranz: float = 1e-9) -> None:
    """Alle Regeln nachrechnen, bevor die Datei geschrieben wird.

    Im CAD faellt ein doppelter Punkt oder eine verschobene Nase erst auf,
    wenn die Spline einen Haken schlaegt - und dann sucht man lange. Hier
    kostet die Pruefung nichts.
    """
    punkte = liste.punkte

    if not np.allclose(punkte[0], [0.0, 0.0], atol=1e-7):
        raise ExportFehler(
            f"{liste.name}: erster Punkt ist die Nase und muss im Ursprung "
            f"liegen, liegt aber bei ({punkte[0, 0]:.6f} | {punkte[0, 1]:.6f})")

    abstaende = np.linalg.norm(np.diff(punkte, axis=0), axis=1)
    if float(abstaende.min()) <= toleranz:
        stelle = int(np.argmin(abstaende))
        raise ExportFehler(
            f"{liste.name}: Punkt {stelle + 1} und {stelle + 2} liegen "
            "aufeinander - im CAD gibt das einen Knick in der Spline")

    if np.linalg.norm(punkte[-1] - punkte[0]) <= toleranz:
        raise ExportFehler(
            f"{liste.name}: der letzte Punkt ist der Nasenpunkt. Der Linienzug "
            "wird im CAD geschlossen, er darf hier nicht doppelt stehen")

    if abs(float(punkte[:, 0].max()) - 1.0) > 1e-7 or float(punkte[:, 0].min()) < -1e-7:
        raise ExportFehler(
            f"{liste.name}: x laeuft von {punkte[:, 0].min():.6f} bis "
            f"{punkte[:, 0].max():.6f}, erwartet sind 0 bis 1")

    mitte = len(liste.x_stuetzstellen)
    hin_x, zurueck_x = punkte[:mitte, 0], punkte[mitte:, 0]
    if not np.all(np.diff(hin_x) > 0) or not np.all(np.diff(zurueck_x) < 0):
        raise ExportFehler(
            f"{liste.name}: x laeuft nicht sauber hin und zurueck")

    erwartet = 2 * mitte - (2 if liste.hinterkante_scharf else 1)
    if liste.anzahl != erwartet:
        raise ExportFehler(
            f"{liste.name}: {liste.anzahl} Punkte, erwartet waren {erwartet}")


# ----------------------------------------------------------------------
# Dateinamen
# ----------------------------------------------------------------------


def punktdatei(nummer: int, anzahl_elemente: int) -> str:
    """profil.txt bei einem Element, profil_N.txt bei mehreren."""
    return PUNKTDATEI if anzahl_elemente == 1 else f"profil_{int(nummer)}.txt"


def uebersichtsname(generation: int | None = None,
                    kandidat: int | None = None) -> str:
    """Der Name der Uebersichtsdatei - er traegt die Herkunft mit sich.

    Anders als die Punktdatei wechselt dieser Name von Generation zu
    Generation. Das ist Absicht: An der Punktdatei haengt das CAD-Modell,
    ihr Name muss deshalb feststehen. Die Uebersicht dagegen wird
    herumgereicht und angesehen, und dann will man wissen, woher sie kommt.
    """
    if generation is None:
        return "uebersicht.txt"
    if kandidat is None:
        return f"gen_{int(generation):02d}.txt"
    return f"gen_{int(generation):02d}_kandidat_{int(kandidat):02d}.txt"


def finde_uebersicht(ordner: str | Path) -> Path:
    """Sucht die Uebersichtsdatei in einem Ordner.

    Gesucht wird nach dem Inhalt, nicht nach dem Namen - der wechselt ja.
    Es ist die eine Textdatei, die keine Punktliste ist und in der die
    Zeile anzahl_elemente steht.
    """
    ordner = Path(ordner)
    for pfad in sorted(ordner.glob("*.txt")):
        if pfad.name.startswith("profil"):
            continue
        try:
            if "anzahl_elemente" in pfad.read_text(encoding="ascii", errors="replace"):
                return pfad
        except OSError:
            continue
    raise FileNotFoundError(
        f"In {ordner} steht keine Uebersichtsdatei - gesucht wurde eine "
        "Textdatei mit der Zeile 'anzahl_elemente ='")


# ----------------------------------------------------------------------
# Schreiben
# ----------------------------------------------------------------------


def schreibe_punkte(liste: Punktliste, path: str | Path,
                    mit_z: bool = False) -> Path:
    """Die Punktdatei: zwei Spalten x und y, durch Tabulator getrennt.

    Ohne Kopfzeile, ohne Einheit, ohne z-Spalte - nur Zahlen. So laesst sie
    sich einlesen, ohne dass ein Dialog sich an einem Kommentar verschluckt.

    mit_z=True haengt eine dritte Spalte aus Nullen an. Die braucht genau
    ein Weg: "Einfuegen > Kurve > Kurve durch XYZ-Punkte" in SolidWorks
    besteht auf drei Spalten und verweigert die Datei sonst. Wer die Punkte
    ueber das Makro hereinholt, braucht sie nicht - das Makro liest die
    beiden ersten Spalten und ignoriert alles Weitere.
    """
    # Das + 0.0 loescht die negative Null: "-0.00000000" liest sich falsch
    # und bringt manche Parser durcheinander.
    if mit_z:
        zeilen = [f"{x + 0.0:.8f}\t{y + 0.0:.8f}\t0.00000000"
                  for x, y in liste.punkte + 0.0]
    else:
        zeilen = [f"{x + 0.0:.8f}\t{y + 0.0:.8f}" for x, y in liste.punkte + 0.0]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(zeilen) + "\n", encoding="ascii", newline="\n")
    return path


def masse(placed: list[wing.PlacedElement], main_index: int = 0,
          inverted: bool = True, generation: int | None = None,
          kandidat: int | None = None) -> dict:
    """Alle Masse der Anordnung, in Millimetern und Grad.

    Winkel stehen zweimal in der Liste, und das aus gutem Grund:

        anstellwinkel_grad   die Konstruktionsgroesse. Positiv heisst immer
                             "mehr Wirkung", beim Abtriebsfluegel also Nase
                             nach unten.
        drehung_grad         die Drehung, die das CAD tatsaechlich ausfuehren
                             soll - mathematisch, gegen den Uhrzeigersinn,
                             Drehpunkt ist die Nase.

    Beim Abtriebsfluegel sind beide gleich, beim Auftriebsfluegel haben sie
    entgegengesetzte Vorzeichen. Wer nur den Anstellwinkel liest, baut
    frueher oder spaeter einen spiegelverkehrten Fluegel.
    """
    haupt = placed[main_index]
    haupt_sehne = float(haupt.element.chord_mm)
    ursprung = np.array(haupt.leading_edge, dtype=float)

    alle = np.vstack([p.contour for p in placed])
    gesamtsehne = float(alle[:, 0].max() - alle[:, 0].min())

    elemente = []
    for item in placed:
        e = item.element
        profil = item.profile
        versatz = np.array(item.leading_edge, dtype=float) - ursprung
        sehne = float(e.chord_mm)
        elemente.append({
            "nummer": item.index + 1,
            "name": e.name,
            "datei": punktdatei(item.index + 1, len(placed)),
            "ist_hauptelement": item.index == main_index,
            "sehne_mm": sehne,
            "sehne_prozent_vom_main": 100.0 * sehne / haupt_sehne,
            "anstellwinkel_grad": float(e.angle_deg),
            "drehung_grad": float(wing._turn(e.angle_deg, inverted)),
            "nase_versatz_mm": [float(versatz[0]), float(versatz[1])],
            "nase_versatz_normiert": [float(versatz[0] / haupt_sehne),
                                      float(versatz[1] / haupt_sehne)],
            "overlap_mm": float(e.overlap_mm),
            "slot_gap_soll_mm": float(e.gap_mm),
            # Formmasse - fuer die Uebersicht, nicht fuer das CAD.
            "dicke_prozent": float(profil.max_thickness * 100.0),
            "dicke_mm": float(profil.max_thickness * sehne),
            "dicke_bei_prozent": float(profil.x[int(np.argmax(
                profil.y_upper - profil.y_lower))] * 100.0),
            "woelbung_prozent": float(profil.max_camber * 100.0),
            "woelbung_mm": float(profil.max_camber * sehne),
            "hinterkante_prozent": float(profil.te_thickness * 100.0),
            "hinterkante_mm": float(profil.te_thickness * sehne),
        })

    spalte = [float(wing.slot_gap(a, b)[0]) for a, b in zip(placed, placed[1:])]
    return {
        "erzeugt": datetime.now().isoformat(timespec="seconds"),
        "generation": generation,
        "kandidat": kandidat,
        "hauptelement": main_index + 1,
        "sehne_hauptelement_mm": haupt_sehne,
        "gesamtsehne_mm": gesamtsehne,
        "elemente": elemente,
        "spalte_mm": spalte,
        "reihenfolge": ("Nase -> Hinterkante ueber die Druckseite, "
                        "dann zurueck ueber die Saugseite"),
    }


def _uebersicht(daten: dict, path: Path, punkte_je_profil: int,
                verteilung: str) -> Path:
    """Die Uebersichtsdatei: oben zum Anschauen, unten zum Einlesen.

    Zwei Leser, eine Datei. Oben stehen die Masse in ganzen Millimetern -
    so, wie man sie im Kopf behaelt und auf einem Zettel notiert. Unten
    dieselben Werte auf vier Nachkommastellen, damit Makro und Abgleich
    daraus rechnen koennen.

    Das ist bewusst nicht auf zwei Dateien verteilt. Zwei Dateien mit
    denselben Zahlen laufen frueher oder spaeter auseinander, und dann ist
    unklar, welche gilt.
    """
    kopf = ["FSE Aero - Profiluebersicht"]
    if daten.get("generation") is not None:
        herkunft = f"Generation {daten['generation']}"
        if daten.get("kandidat") is not None:
            herkunft += f", Kandidat {daten['kandidat']}"
        kopf.append(herkunft)
    kopf.append(f"erzeugt {daten['erzeugt']}")

    zeilen = [f"# {z}" for z in kopf] + [""]

    for e in daten["elemente"]:
        if len(daten["elemente"]) > 1:
            zusatz = ("   (Hauptelement)"
                      if e["ist_hauptelement"] and "auptelement" not in e["name"]
                      else "")
            zeilen.append(f"  {e['name']}{zusatz}")
        zeilen += [
            f"    Sehnenlaenge        {round(e['sehne_mm']):5d} mm",
            f"    Anstellwinkel       {round(e['anstellwinkel_grad']):5d} Grad",
            f"    groesste Dicke      {round(e['dicke_mm']):5d} mm"
            f"     bei {round(e['dicke_bei_prozent']):3d} % der Sehne"
            f"     ({e['dicke_prozent']:.1f} %)",
            # Beim Abtriebsfluegel zeigt die Woelbung nach unten und ist
            # damit negativ. In der Uebersicht steht der Betrag und daneben
            # die Richtung - das liest sich besser als ein Minuszeichen.
            f"    groesste Woelbung   {round(abs(e['woelbung_mm'])):5d} mm"
            f"     nach {'unten' if e['woelbung_mm'] < 0 else 'oben '}"
            f"           ({abs(e['woelbung_prozent']):.1f} %)",
            f"    Hinterkantendicke   {round(e['hinterkante_mm']):5d} mm"
            f"                            ({e['hinterkante_prozent']:.1f} %)",
        ]
        if not e["ist_hauptelement"]:
            zeilen += [
                f"    Sehne vom Main      {round(e['sehne_prozent_vom_main']):5d} %",
                f"    Nase versetzt um    {round(e['nase_versatz_mm'][0]):5d} mm"
                f" nach hinten, {round(e['nase_versatz_mm'][1]):d} mm nach oben",
            ]
        zeilen.append("")

    if daten["spalte_mm"]:
        zeilen.append("    Spalte")
        for i, gap in enumerate(daten["spalte_mm"], start=1):
            zeilen.append(f"      zwischen {i} und {i + 1}   {gap:.1f} mm")
        zeilen.append("")

    zeilen += [
        f"    Punkte im Profil    {punkte_je_profil:5d}   ({verteilung} verteilt)",
        "    Nase liegt im Ursprung, alle Masse beziehen sich darauf. In der",
        "    STEP liegt der vorderste Punkt des Hauptelements genau auf (0, 0, 0).",
        "    Alles in der Ebene - keine Spannweite, das Profil bleibt 2D.",
    ]
    if daten.get("bodenabstand_mm") is not None:
        zeilen += [
            f"    Fuer die Simulation steht der tiefste Punkt des Fluegels "
            f"{daten['bodenabstand_mm']:.0f} mm",
            "    ueber der Strasse. Die STEP behaelt die Nase im Ursprung; das",
            "    Makro schiebt das Profil in Star-CCM+ nach oben"
            + (f", die Nase steht dann {daten['nase_ueber_strasse_mm']:.1f} mm"
               if daten.get("nase_ueber_strasse_mm") is not None else "."),
        ]
        if daten.get("nase_ueber_strasse_mm") is not None:
            zeilen.append("    ueber der Strasse.")
    zeilen += [
        "",
        "",
        "# " + "-" * 68,
        "# Ab hier die genauen Werte. Hieraus lesen das CAD-Makro und der",
        "# Abgleich - Laengen in Millimetern, Winkel in Grad.",
        "# " + "-" * 68,
        "",
    ]

    if daten.get("generation") is not None:
        zeilen.append(f"generation = {daten['generation']}")
    if daten.get("kandidat") is not None:
        zeilen.append(f"kandidat = {daten['kandidat']}")
    zeilen += [
        f"anzahl_elemente = {len(daten['elemente'])}",
        f"hauptelement = {daten['hauptelement']}",
        f"sehne_hauptelement_mm = {daten['sehne_hauptelement_mm']:.4f}",
        f"gesamtsehne_mm = {daten['gesamtsehne_mm']:.4f}",
    ]
    if daten.get("bodenabstand_mm") is not None:
        # Abstand vom tiefsten Punkt des ganzen Fluegels zur Strasse (y = 0).
        # Geometriebau (kern.py) und Abgleich (abgleich.py) rechnen die
        # Verschiebung daraus jeder fuer sich aus.
        zeilen.append(f"bodenabstand_mm = {daten['bodenabstand_mm']:.4f}")
        if daten.get("nase_ueber_strasse_mm") is not None:
            # So hoch steht die Nase des Hauptelements (Ursprung der STEP)
            # ueber der Strasse, wenn der tiefste Punkt auf bodenabstand_mm
            # sitzt. Das Makro verschiebt das Profil um genau diesen Wert.
            zeilen.append(f"nase_ueber_strasse_mm = "
                          f"{daten['nase_ueber_strasse_mm']:.4f}")
    zeilen += [
        "",
    ]

    for e in daten["elemente"]:
        n = e["nummer"]
        zeilen += [
            f"element_{n}_datei = {e['datei']}",
            f"element_{n}_name = {e['name']}",
            f"element_{n}_sehne_mm = {e['sehne_mm']:.4f}",
            f"element_{n}_sehne_prozent_vom_main = {e['sehne_prozent_vom_main']:.4f}",
            # Das Makro nimmt die Drehung, nicht den Anstellwinkel.
            f"element_{n}_drehung_grad = {e['drehung_grad']:.4f}",
            f"element_{n}_winkel_grad = {e['anstellwinkel_grad']:.4f}",
            f"element_{n}_versatz_x_mm = {e['nase_versatz_mm'][0]:.4f}",
            f"element_{n}_versatz_y_mm = {e['nase_versatz_mm'][1]:.4f}",
            f"element_{n}_dicke_prozent = {e['dicke_prozent']:.4f}",
            f"element_{n}_woelbung_prozent = {e['woelbung_prozent']:.4f}",
            f"element_{n}_hinterkante_prozent = {e['hinterkante_prozent']:.4f}",
            "",
        ]
    for i, gap in enumerate(daten["spalte_mm"], start=1):
        zeilen.append(f"spalt_{i}_{i + 1}_mm = {gap:.4f}")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(zeilen) + "\n", encoding="ascii", newline="\n")
    return path


def export_solidworks(placed: list[wing.PlacedElement], folder: str | Path,
                      main_index: int = 0, inverted: bool = True,
                      anzahl: int = PUNKTE_JE_SEITE,
                      verteilung: str = "kosinus",
                      generation: int | None = None,
                      kandidat: int | None = None,
                      mit_z: bool = False,
                      bodenabstand_mm: float | None = None) -> list[Path]:
    """Schreibt die Punktdatei(en) und die Uebersicht - und sonst nichts.

    bodenabstand_mm: Steht der Wert drin, ist der Ordner fuer die
    Simulation gedacht. Die Uebersicht nennt dann zusaetzlich
    nase_ueber_strasse_mm: so hoch muss das Makro das Profil schieben, damit
    der tiefste Punkt genau auf dem Bodenabstand liegt. Die Nase des
    Hauptelements liegt in jedem Fall im Ursprung.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    geschrieben: list[Path] = []

    punkte_je_profil = 0
    for item in placed:
        liste = punktliste(item.profile, name=item.element.name,
                           anzahl=anzahl, verteilung=verteilung,
                           inverted=inverted)
        punkte_je_profil = liste.anzahl
        geschrieben.append(schreibe_punkte(
            liste, folder / punktdatei(item.index + 1, len(placed)), mit_z=mit_z))

    daten = masse(placed, main_index, inverted=inverted,
                  generation=generation, kandidat=kandidat)
    daten["punkte_je_seite"] = int(anzahl)
    daten["punkte_je_profil"] = punkte_je_profil
    daten["verteilung"] = verteilung
    daten["spalten"] = 3 if mit_z else 2
    if bodenabstand_mm is not None:
        daten["bodenabstand_mm"] = float(bodenabstand_mm)

    pfad = _uebersicht(daten, folder / uebersichtsname(generation, kandidat),
                       punkte_je_profil, verteilung)
    if bodenabstand_mm is not None:
        # Die Nasenhoehe haengt an den geschriebenen Punktlisten - also erst
        # jetzt ausrechnen und die Uebersicht damit noch einmal schreiben.
        from . import kern
        daten["nase_ueber_strasse_mm"] = kern.nase_ueber_strasse(folder)
        pfad = _uebersicht(daten, pfad, punkte_je_profil, verteilung)
    geschrieben.append(pfad)
    return geschrieben
