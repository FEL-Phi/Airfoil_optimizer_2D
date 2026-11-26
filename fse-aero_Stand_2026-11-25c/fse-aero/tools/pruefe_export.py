"""
Zahlenprobe fuer den Export (fse_aero/export.py).

Der Export schreibt genau eine Datei: anordnung.stp. Eine Exportdatei ist
erst dann brauchbar, wenn ein anderes Programm sie wieder einliest und
dieselbe Geometrie daraus macht. Genau das passiert hier - gelesen wird
mit OpenCascade, also mit einem echten CAD-Kern und nicht mit dem
Schreiber selbst.

Geprueft wird:
  * der Ordner enthaelt nur die STEP und sonst nichts
  * die eingelesene Geometrie deckt sich Punkt fuer Punkt mit der Kontur
  * Spannweite, Lage und Flaechenzahl stimmen
  * ohne Spannweite steht eine echte Flaeche darin, keine nackten Kurven -
    das war der Fall, an dem SolidWorks "keine Geometriedaten" meldete
  * fehlt der CAD-Kern, stuerzt nichts ab, sondern es bleibt eine Notiz
    liegen, die sagt was fehlt und wie man es holt

Aufruf:  python tools/pruefe_export.py
"""

import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fse_aero import aero, config, export, parametrization, wing  # noqa: E402

BESTANDEN = "  [ok]  "
DURCHGEFALLEN = "  [!!]  "
ergebnisse = []


def pruefe(beschreibung, bedingung, zusatz=""):
    ergebnisse.append(bool(bedingung))
    marke = BESTANDEN if bedingung else DURCHGEFALLEN
    print(f"{marke}{beschreibung}{('  ' + zusatz) if zusatz else ''}")
    return bool(bedingung)


def abstand_zu_kurve(punkte: np.ndarray, kurve: np.ndarray) -> np.ndarray:
    """Kleinster Abstand jedes Punktes zum Linienzug der Kurve.

    Gemessen wird zu den Strecken, nicht zu den Stuetzpunkten - sonst misst
    man die Feinheit der Abtastung statt die Genauigkeit der Kurve.
    """
    a, b = kurve[:-1], kurve[1:]
    richtung = b - a
    laenge2 = np.sum(richtung**2, axis=1)
    laenge2[laenge2 == 0.0] = 1e-30
    delta = punkte[:, None, :] - a[None, :, :]
    t = np.clip(np.einsum("pij,ij->pi", delta, richtung) / laenge2, 0.0, 1.0)
    fuss = a[None, :, :] + t[:, :, None] * richtung[None, :, :]
    return np.min(np.linalg.norm(punkte[:, None, :] - fuss, axis=2), axis=1)


# ----------------------------------------------------------------------
# Export erzeugen
# ----------------------------------------------------------------------

print(__doc__.split("Aufruf")[0].strip())
print()

cfg = config.load(Path(__file__).resolve().parent.parent / "config" / "default.yaml")
dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
space = wing.BuildSpace(700.0, 300.0, 200.0)
elements, main_index = wing.default_wing(dna, count=3, space=space, inverted=True)
placed = wing.assemble(dna, elements, True, main_index)
result = aero.solve(placed, ground=True)

ordner = Path(tempfile.mkdtemp(prefix="fse_export_"))
SPANNWEITE = 1200.0
dateien = export.export_all(placed, space, ordner, inverted=True,
                            main_index=main_index, span_mm=SPANNWEITE, result=result)
print(f"Export nach {ordner}")
for pfad in dateien:
    print(f"    {pfad.name:22s} {pfad.stat().st_size / 1024:8.1f} KB")
print()

# ----------------------------------------------------------------------

print("1) Eine Datei, und zwar die richtige")
vorhanden = sorted(p.name for p in ordner.iterdir())
pruefe("der Ordner enthaelt genau eine Datei", vorhanden == ["anordnung.stp"],
       f"{vorhanden}")
pruefe("der Export liefert ihren Pfad zurueck",
       len(dateien) == 1 and dateien[0].name == "anordnung.stp")
# Was frueher danebenlag, soll auch nicht versehentlich wiederkommen.
pruefe("keine DXF, IGES, CSV oder Konfigurationsdatei mehr",
       not any(p.suffix.lower() in (".dxf", ".igs", ".iges", ".csv", ".dat", ".json")
               for p in ordner.iterdir()))
print()

print("2) Gegenprobe mit einem echten CAD-Kern")
try:
    from OCP.BRepAdaptor import BRepAdaptor_Curve       # noqa: E402
    from OCP.BRepBndLib import BRepBndLib               # noqa: E402
    from OCP.Bnd import Bnd_Box                         # noqa: E402
    from OCP.STEPControl import STEPControl_Reader      # noqa: E402
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE     # noqa: E402
    from OCP.TopExp import TopExp_Explorer              # noqa: E402
    from OCP.TopoDS import TopoDS                       # noqa: E402
    kern = True
except ImportError:
    kern = False

if not kern:
    print("         OpenCascade ist hier nicht installiert - uebersprungen.")
    print("         (pip install cadquery-ocp)")
else:
    # Sollgeometrie: die Kontur jedes Elements UND seine gerade Hinterkante.
    # Ohne die Hinterkante waere die halbe Hinterkantendicke als Abweichung
    # gemessen worden - das Stueck gehoert zur Geometrie, nur eben nicht zur
    # Kontur.
    soll_konturen = []
    kurven = [export.element_curves(item) for item in placed]
    # Der Export legt den vordersten Punkt des Hauptelements in den Ursprung
    # (Vorgabe 11.11.2026) - hier unabhaengig vom Export nachgerechnet.
    haupt_kurve = next(k for k in kurven if k.index == main_index)
    schub = -haupt_kurve.contour[int(np.argmin(haupt_kurve.contour[:, 0]))]
    for kurve in kurven:
        soll_konturen.append(kurve.contour + schub)
        if kurve.te_edge is not None:
            soll_konturen.append(kurve.te_edge + schub)
    soll_punkte = np.vstack(soll_konturen)

    def lies_mit_kern(pfad):
        leser = STEPControl_Reader()
        leser.ReadFile(str(pfad))
        leser.TransferRoots()
        form = leser.OneShape()

        def zaehle(art):
            n, e = 0, TopExp_Explorer(form, art)
            while e.More():
                n += 1
                e.Next()
            return n

        # Punkte auf allen Kanten abgreifen und mit der Sollkontur vergleichen.
        # Der Parameterbereich kommt vom Adapter, NICHT von der Kurve. Eine
        # Gerade als Geom_Line laeuft von minus bis plus unendlich; erst die
        # Kante sagt, welches Stueck davon gemeint ist. Wer die Kurve fragt,
        # bekommt Punkte bei 1e100 und misst danach Unsinn.
        punkte = []
        erkunder = TopExp_Explorer(form, TopAbs_EDGE)
        while erkunder.More():
            kante = TopoDS.Edge(erkunder.Current())
            adapter = BRepAdaptor_Curve(kante)
            for u in np.linspace(adapter.FirstParameter(),
                                 adapter.LastParameter(), 60):
                p = adapter.Value(float(u))
                punkte.append((p.X(), p.Y(), p.Z()))
            erkunder.Next()

        kasten = Bnd_Box()
        BRepBndLib.Add_s(form, kasten)
        ecke_min, ecke_max = kasten.CornerMin(), kasten.CornerMax()
        return {
            "kanten": zaehle(TopAbs_EDGE), "flaechen": zaehle(TopAbs_FACE),
            "punkte": np.array(punkte),
            "box": (ecke_min.X(), ecke_min.Y(), ecke_min.Z(),
                    ecke_max.X(), ecke_max.Y(), ecke_max.Z()),
        }

    # Mit Spannweite sind es drei geschlossene Koerper - je vier Flaechen:
    # Profil, Hinterkante und die beiden Deckel.
    gelesen = lies_mit_kern(ordner / "anordnung.stp")
    print(f"      anordnung.stp: {gelesen['kanten']} Kanten, "
          f"{gelesen['flaechen']} Flaechen")
    pruefe("die erwarteten 12 Flaechen sind da", gelesen["flaechen"] == 12,
           f"{gelesen['flaechen']} statt 12" if gelesen["flaechen"] != 12 else "")
    box = gelesen["box"]
    pruefe("Spannweite als Tiefe uebernommen",
           abs(box[5] - SPANNWEITE) < 0.01 and abs(box[2]) < 0.01,
           f"z von {box[2]:.2f} bis {box[5]:.2f} mm")
    nah_am_ursprung = float(np.min(np.linalg.norm(gelesen["punkte"][:, :2], axis=1)))
    # Die Kanten sind nur mit 60 Punkten abgetastet - der naechste gelesene
    # Punkt liegt deshalb ein paar Hundertstel neben der Nase. Die genaue
    # Deckung prueft gleich der Konturvergleich.
    pruefe("Lage stimmt: Nase des Hauptelements im Ursprung (0, 0, 0)",
           abs(box[1] - soll_punkte[:, 1].min()) < 0.05
           and abs(box[0] - soll_punkte[:, 0].min()) < 0.05 and nah_am_ursprung < 0.2,
           f"naechster Punkt {nah_am_ursprung:.3f} mm vom Ursprung, "
           f"tiefster Punkt {box[1]:.2f} mm")
    # Jeder vom CAD-Kern gelesene Punkt muss auf der Sollkontur liegen.
    eben = gelesen["punkte"][np.abs(gelesen["punkte"][:, 2]) < 1e-6][:, :2]
    # Abstand zum Linienzug jedes Elements, davon der kleinste. Zu den
    # Stuetzpunkten zu messen waere falsch: dazwischen liegen Millimeter.
    abstand = np.min(np.column_stack(
        [abstand_zu_kurve(eben, kontur) for kontur in soll_konturen]), axis=1)
    # Verglichen wird gegen den Linienzug durch die Stuetzpunkte. Der
    # schneidet an der Nase, wo die Kruemmung am groessten ist, die echte
    # Kurve minimal ab - der Rest ist also die Sehnenabweichung des
    # Vergleichsmassstabs, nicht ein Fehler der Exportdatei.
    pruefe("eingelesene Geometrie deckt sich mit der Kontur",
           float(abstand.max()) < 0.03,
           f"groesste Abweichung {abstand.max() * 1000:.1f} Mikrometer")
    pruefe("es ist eine echte Spline, kein Polygonzug",
           "B_SPLINE_CURVE" in (ordner / "anordnung.stp").read_text(
               encoding="ascii", errors="replace"))
    print()

    # Der Fall, der SolidWorks vor die Wand gefahren hat: Export ohne
    # Spannweite. Frueher standen darin nur Kurven, und das CAD meldete
    # "keine Geometriedaten". Jetzt muss eine Flaeche drin sein.
    print("3) Ohne Spannweite - der Fall, an dem SolidWorks einmal ausstieg")
    flach = ordner.parent / "flach"
    export.export_all(placed, space, flach, inverted=True,
                      main_index=main_index, span_mm=0.0)
    flach_gelesen = lies_mit_kern(flach / "anordnung.stp")
    pruefe("es steht eine Flaeche in der STEP, nicht nur Kurven",
           flach_gelesen["flaechen"] == 3,
           f"{flach_gelesen['flaechen']} Flaechen - ein CAD kann mit nackten "
           "Kurven nichts anfangen")
    text_flach = (flach / "anordnung.stp").read_text(encoding="ascii",
                                                     errors="replace")
    pruefe("und sie ist als Flaechenmodell ausgewiesen",
           "SHELL_BASED_SURFACE_MODEL" in text_flach
           and "GEOMETRIC_CURVE_SET" not in text_flach)
    pruefe("mit Spannweite wird daraus ein geschlossener Koerper",
           "MANIFOLD_SOLID_BREP" in (ordner / "anordnung.stp").read_text(
               encoding="ascii", errors="replace"))
    groesse = (ordner / "anordnung.stp").stat().st_size
    pruefe("die Datei bleibt klein", groesse < 400_000,
           f"{groesse // 1024} kB - ein Polygonzug aus 199 Geraden je Element "
           "waere ein Vielfaches davon")
    print()

    # Der CAD-Kern ist ein grosses Zusatzpaket, und nicht jeder Rechner hat
    # ihn. Fehlt er, soll der Export nicht mit einem Stapelspeicherauszug
    # abbrechen, sondern sagen, was fehlt.
    #
    # Nachgestellt wird sein Fehlen ueber sys.modules: Steht dort None, gibt
    # jeder Import darauf ein ImportError. Frueher stand hier ein Austausch
    # von builtins.__import__ - der hat unter Windows danebengegriffen und
    # Importe erwischt, die gar nicht gemeint waren.
    print("4) Ohne CAD-Kern")
    gemerkt = {name: modul for name, modul in sys.modules.items()
               if name == "OCP" or name.startswith("OCP.")}
    notfall = ordner.parent / "ohne_kern"
    for name in list(gemerkt):
        sys.modules[name] = None
    sys.modules["OCP"] = None
    try:
        trotzdem = export.export_all(placed, space, notfall, inverted=True,
                                     main_index=main_index, span_mm=0.0)
        grund = ""
    except Exception as fehler:
        trotzdem, grund = [], f"{type(fehler).__name__}: {fehler}"
    finally:
        for name in list(sys.modules):
            if name == "OCP" or name.startswith("OCP."):
                del sys.modules[name]
        sys.modules.update(gemerkt)

    pruefe("der Export stuerzt nicht ab", not grund, grund[:120])
    notiz = notfall / "ANORDNUNG_STP_FEHLT.txt"
    pruefe("er legt eine Notiz ab, die sagt was fehlt und wie man es holt",
           notiz.exists() and "pip install cadquery-ocp" in notiz.read_text(
               encoding="utf-8"))
    pruefe("und liefert sie als Pfad zurueck",
           len(trotzdem) == 1 and trotzdem[0].name == notiz.name)
print()

print("=" * 66)
if all(ergebnisse):
    print(f"Alle {len(ergebnisse)} Pruefungen bestanden.")
    print(f"Beispielexport liegt in: {ordner}")
else:
    print(f"{sum(1 for e in ergebnisse if not e)} von {len(ergebnisse)} "
          "Pruefungen fehlgeschlagen.")
    sys.exit(1)
