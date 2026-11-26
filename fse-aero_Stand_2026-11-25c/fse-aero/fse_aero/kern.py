"""
Die STEP direkt aus Python - Spline, Flaeche, Datei, ohne CAD dazwischen.

Warum das hier steht
--------------------
Fuer die Simulation wird aus dem Profil nichts weiter gebraucht als eine
Flaeche, begrenzt von der Profilkontur, und daraus ein duenner Koerper,
den Star-CCM+ aus dem Luftblock ausstanzt. Das ist keine Konstruktion,
sondern eine Uebersetzung: Punktliste rein, Koerper raus. Dafuer ein CAD zu
starten, ein Makro aufzurufen und auf ein Fenster zu warten, ist ein Umweg -
und der einzige Teil der Kette, der ohne Windows nicht laeuft.

Dieses Modul nimmt denselben CAD-Kern, mit dem der Abgleich die STEP
nachmisst - OpenCascade -, und baut damit die Geometrie gleich selbst:

    Punkte  ->  B-Spline  ->  geschlossener Drahtzug  ->  ebene Flaeche  ->  STEP

Damit laeuft die Optimierungsschleife ohne SolidWorks durch. Das CAD bleibt
dort, wo es hingehoert: beim richtigen Fluegel mit Endscheiben, Anbindung
und allem, was gefertigt werden muss.

Wie die Kontur aufgebaut wird
-----------------------------
Nicht als eine einzige Spline durch alle Punkte, und auch nicht als zwei
Splines je Profilseite. Beides waere falsch, und zwar an verschiedenen
Stellen:

    Eine geschlossene Spline durch alles zieht ueber die stumpfe
    Hinterkante einen Bogen. Dort gehoert eine Gerade hin.

    Zwei Splines, eine je Seite, treffen sich an der Nase - und zwar mit
    zwei unabhaengig bestimmten Endtangenten. Das gibt genau dort einen
    Knick, wo die Saugspitze sitzt und die Kruemmung am groessten ist.

Richtig ist eine Spline, die an der Hinterkante beginnt, ueber die Saugseite
um die Nase herumlaeuft und auf der Druckseite zur Hinterkante zurueckkommt.
Sie ist an der Nase glatt, weil sie dort mitten im Verlauf liegt, und hat an
beiden Enden die Ecken, die eine Hinterkante haben soll. Geschlossen wird
mit einer Geraden.

Zur Unabhaengigkeit
-------------------
Dieses Modul liest die Uebergabedateien selbst ein und rechnet Groesse,
Drehung und Lage selbst aus - obwohl abgleich.py genau dasselbe tut. Das ist
mit Absicht doppelt: Wer die Geometrie baut und wer sie nachmisst, sollen
nicht derselbe Code sein. Sonst prueft der Abgleich nur noch, dass eine
Funktion mit sich selbst uebereinstimmt.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

# Groesster erlaubter Abstand zwischen Spline und Stuetzpunkt, in Millimetern.
# Die Interpolation legt die Kurve exakt durch die Punkte; der Wert ist die
# Schranke, mit der OpenCascade arbeitet, nicht die zu erwartende Abweichung.
INTERPOLATIONSTOLERANZ_MM = 1e-6

# Fuer Star-CCM+ wird das Profil nicht als ebene Flaeche gebraucht, sondern
# als duenner Koerper. Grund: Die Basis-Simulation stanzt das Profil mit der
# Operation "Subtract" aus einem Luftblock aus - und ausstanzen kann man nur
# etwas, das ein Volumen hat. Der Luftblock reicht in der Basis-Sim von
# z = 0 bis z = 50 mm. Das Profil steht absichtlich auf beiden Seiten ueber
# (von -10 bis +60 mm): Laegen zwei Flaechen genau aufeinander, kommt das
# Ausstanzen gern durcheinander. Siehe Anleitung "Basis-Simulation in
# Star-CCM+ aufbauen", Teil 2 und 4. Wer diese Zahlen aendert, muss den
# Luftblock in der Basis-Sim mit aendern.
KOERPER_Z_UNTEN_MM = -10.0
KOERPER_TIEFE_MM = 70.0


class KernFehler(RuntimeError):
    """Die Geometrie liess sich nicht aufbauen oder nicht schreiben."""


def _occ():
    """Der CAD-Kern, gesammelt an einer Stelle und mit klarer Fehlermeldung."""
    try:
        from OCP.BRep import BRep_Builder
        from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge,
                                        BRepBuilderAPI_MakeFace,
                                        BRepBuilderAPI_MakeWire)
        from OCP.GC import GC_MakeArcOfCircle
        from OCP.GeomAPI import GeomAPI_Interpolate
        from OCP.Interface import Interface_Static
        from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from OCP.TopoDS import TopoDS_Compound
        from OCP.collections import HArray1_gp_Pnt
        from OCP.gp import gp_Pnt
    except ImportError as fehler:  # pragma: no cover
        # Die Meldung soll jemanden weiterbringen, der nicht weiss, was
        # OpenCascade ist. Also: was fehlt, wofuer, wie man es holt, und was
        # auch ohne es geht.
        fassung = ".".join(str(z) for z in sys.version_info[:3])
        raise KernFehler(
            "Der CAD-Kern OpenCascade fehlt.\n"
            "\n"
            "So wird er nachinstalliert:\n"
            f"    {Path(sys.executable).name} -m pip install cadquery-ocp\n"
            "\n"
            f"(Python {fassung}; das Paket gibt es fuer 3.11 bis 3.14. "
            "Es ist rund\n"
            " 400 MB gross, das Herunterladen dauert also einen Moment.)\n"
            "\n"
            "Gebraucht wird er fuer alles, was Geometrie erzeugt oder\n"
            "nachmisst: den STEP-Export, den Abgleich und die Schleife.\n"
            "Profile erzeugen, ansehen und als .dat ausgeben geht\n"
            "auch ohne.") from fehler
    return locals()


# ----------------------------------------------------------------------
# Geometrie
# ----------------------------------------------------------------------


def _spline(punkte: np.ndarray, occ: dict):
    """Eine B-Spline, die exakt durch die gegebenen Punkte laeuft."""
    feld = occ["HArray1_gp_Pnt"](1, len(punkte))
    for i, (x, y) in enumerate(punkte, start=1):
        feld.SetValue(i, occ["gp_Pnt"](float(x), float(y), 0.0))

    # OpenCascade meldet einen doppelten Punkt nicht ueber IsDone, sondern
    # mit einer eigenen Ausnahme. Die faengt hier ab, wer sie lesen kann -
    # der Aufrufer bekommt einen Satz statt eines C++-Fehlernamens.
    try:
        interpolation = occ["GeomAPI_Interpolate"](feld, False,
                                                   INTERPOLATIONSTOLERANZ_MM)
        interpolation.Perform()
        fertig = interpolation.IsDone()
    except Exception as fehler:
        raise KernFehler(
            f"Durch die {len(punkte)} Punkte liess sich keine Spline legen - "
            "vermutlich liegen zwei davon aufeinander") from fehler
    if not fertig:
        raise KernFehler(
            f"Durch die {len(punkte)} Punkte liess sich keine Spline legen. "
            "Liegen zwei davon aufeinander?")
    return interpolation.Curve()


def reihenfolge_ab_hinterkante(anzahl: int, punkte_je_seite: int,
                               hinterkante_scharf: bool) -> list[int]:
    """Die Punktfolge so umsortiert, dass sie an der Hinterkante beginnt.

    In der Datei steht die Nase zuerst. Fuer die Spline ist das die falsche
    Stelle zum Anfangen und Aufhoeren - dort soll sie glatt durchlaufen. Also
    wird der Ring gedreht, bis die Hinterkante an den Enden liegt.
    """
    m = int(punkte_je_seite)
    beginn = m - 1 if hinterkante_scharf else m
    folge = list(range(beginn, anzahl)) + list(range(0, m))
    if hinterkante_scharf:
        # Bei scharfer Hinterkante ist Anfang und Ende derselbe Punkt. Die
        # Spline wird damit geschlossen, behaelt dort aber ihre Ecke - anders
        # als eine periodische Spline, die die Hinterkante rundlutschen wuerde.
        folge = folge[:-1] + [beginn]
    return folge


def flaeche_aus_kontur(punkte_mm: np.ndarray, stumpfe_hinterkante: bool = True,
                       occ: dict | None = None, hinterkante_rund: bool = False):
    """Aus einer Kontur, die an der Hinterkante beginnt und endet, eine Flaeche.

    Erwartet die Punkte in der Reihenfolge, in der die Spline sie durchlaufen
    soll: von der Hinterkante der einen Seite um die Nase herum zur
    Hinterkante der anderen. Der Linienzug ist dabei NICHT geschlossen -
    geschlossen wird mit der Geraden ueber die Hinterkante.

    hinterkante_rund (V12, T 2.4.1): statt der Geraden ein Halbkreis ueber
    die Hinterkante (Durchmesser = Hinterkantendicke), nach hinten gewoelbt -
    dieselbe Form wie wing.kappe_punkte.
    """
    occ = occ or _occ()
    punkte = np.asarray(punkte_mm, dtype=float)

    kurve = _spline(punkte, occ)
    draht = occ["BRepBuilderAPI_MakeWire"]()
    draht.Add(occ["BRepBuilderAPI_MakeEdge"](kurve).Edge())

    if stumpfe_hinterkante:
        a, b = punkte[-1], punkte[0]
        pa = occ["gp_Pnt"](float(a[0]), float(a[1]), 0.0)
        pb = occ["gp_Pnt"](float(b[0]), float(b[1]), 0.0)
        if hinterkante_rund:
            mitte = 0.5 * (a + b)
            nase = punkte[int(np.argmax(np.linalg.norm(punkte - mitte, axis=1)))]
            u = (a - b) / max(float(np.linalg.norm(a - b)), 1e-12)
            v = mitte - nase
            v = v - (v @ u) * u
            v = v / max(float(np.linalg.norm(v)), 1e-12)
            scheitel = mitte + 0.5 * float(np.linalg.norm(a - b)) * v
            ps = occ["gp_Pnt"](float(scheitel[0]), float(scheitel[1]), 0.0)
            bogen = occ["GC_MakeArcOfCircle"](pa, ps, pb)
            if not bogen.IsDone():
                raise KernFehler("Runde Hinterkante: Bogen liess sich nicht bilden")
            draht.Add(occ["BRepBuilderAPI_MakeEdge"](bogen.Value()).Edge())
        else:
            draht.Add(occ["BRepBuilderAPI_MakeEdge"](pa, pb).Edge())

    if not draht.IsDone():
        raise KernFehler("Der Drahtzug um das Profil liess sich nicht schliessen")

    flaeche = occ["BRepBuilderAPI_MakeFace"](draht.Wire(), True)
    if not flaeche.IsDone():
        raise KernFehler(
            "Aus der Kontur liess sich keine ebene Flaeche machen. "
            "Ueberschneidet sich das Profil?")
    return flaeche.Face()


def profil_flaeche(punkte_mm: np.ndarray, punkte_je_seite: int,
                   hinterkante_scharf: bool, occ: dict | None = None,
                   hinterkante_rund: bool = False):
    """Aus einer Profilkontur in Dateireihenfolge eine ebene Flaeche machen.

    punkte_mm steht so, wie es in profil.txt steht: Nase zuerst, dann ueber
    die Druckseite zur Hinterkante und ueber die Saugseite zurueck. Fuer die
    Spline wird der Ring gedreht, damit sie an der Hinterkante anfaengt.
    """
    occ = occ or _occ()
    punkte = np.asarray(punkte_mm, dtype=float)
    folge = reihenfolge_ab_hinterkante(len(punkte), punkte_je_seite,
                                       hinterkante_scharf)
    return flaeche_aus_kontur(punkte[folge], not hinterkante_scharf, occ,
                              hinterkante_rund=hinterkante_rund and not hinterkante_scharf)


def gurney_anbauen(flaeche, umriss_mm: np.ndarray, occ: dict | None = None):
    """Die Gurney-Leiste (V8, 23.11.2026) mit der Profilflaeche zu EINER
    Flaeche verschmelzen. umriss_mm aus wing.gurney_punkte."""
    occ = occ or _occ()
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    vieleck = BRepBuilderAPI_MakePolygon()
    for x, y in np.asarray(umriss_mm, dtype=float):
        vieleck.Add(occ["gp_Pnt"](float(x), float(y), 0.0))
    vieleck.Close()
    if not vieleck.IsDone():
        raise KernFehler("Der Umriss des Gurney-Flaps liess sich nicht schliessen")
    leiste = occ["BRepBuilderAPI_MakeFace"](vieleck.Wire(), True)
    if not leiste.IsDone():
        raise KernFehler("Aus dem Umriss des Gurney-Flaps liess sich keine Flaeche machen")
    vereint = BRepAlgoAPI_Fuse(flaeche, leiste.Face())
    if not vereint.IsDone():
        raise KernFehler("Profil und Gurney-Flap liessen sich nicht verschmelzen")
    glatt = ShapeUpgrade_UnifySameDomain(vereint.Shape(), True, True, False)
    glatt.Build()
    form = glatt.Shape()
    flaechen = []
    # je nach cadquery-ocp-Fassung heisst die Umwandlung Face oder Face_s
    als_flaeche = getattr(TopoDS, "Face_s", None) or TopoDS.Face
    such = TopExp_Explorer(form, TopAbs_FACE)
    while such.More():
        flaechen.append(als_flaeche(such.Current()))
        such.Next()
    if len(flaechen) != 1:
        raise KernFehler(f"Profil mit Gurney-Flap ergibt {len(flaechen)} Flaechen statt einer "
                         "- liegt die Leiste nicht an der Hinterkante?")
    return flaechen[0]


def hinterkante_rund_aus_werten(werte: dict[str, str]) -> int | None:
    """V12: Index (ab 0) des Elements mit runder Hinterkante, None ohne."""
    roh = str(werte.get("hinterkante_rund_element", "") or "").strip()
    if not roh:
        return None
    try:
        return int(float(roh)) - 1
    except ValueError as fehler:
        raise KernFehler("hinterkante_rund_element in der Uebersicht ist keine Zahl") from fehler


def gurney_aus_werten(werte: dict[str, str]) -> tuple[int, float, float, bool, bool] | None:
    """(Element-Index ab 0, Hoehe mm, Dicke mm, nach oben, Spitze rund) aus der
    Uebersicht, None ohne Gurney."""
    try:
        hoehe = float(werte.get("gurney_hoehe_mm", "0") or 0.0)
    except ValueError as fehler:
        raise KernFehler("gurney_hoehe_mm in der Uebersicht ist keine Zahl") from fehler
    if hoehe <= 0.0:
        return None
    try:
        element = int(float(werte["gurney_element"])) - 1
        dicke = float(werte.get("gurney_dicke_mm", "1.0"))
    except (KeyError, ValueError) as fehler:
        raise KernFehler("gurney_element/gurney_dicke_mm in der Uebersicht fehlen") from fehler
    nach_oben = str(werte.get("gurney_seite", "oben")).strip().lower() != "unten"
    rund = str(werte.get("gurney_spitze_rund", "nein")).strip().lower() == "ja"
    return element, hoehe, dicke, nach_oben, rund


def koerper(flaeche, spannweite_mm: float, occ: dict | None = None):
    """Zieht eine ebene Flaeche zu einem Koerper aus.

    Gebraucht fuer den Export ins CAD und fuer die Simulation: Star-CCM+
    rechnet zwar zweidimensional, stanzt das Profil aber als Koerper aus
    einem flachen Luftblock aus (siehe KOERPER_Z_UNTEN_MM).
    """
    occ = occ or _occ()
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Vec

    aufbau = BRepPrimAPI_MakePrism(flaeche, gp_Vec(0.0, 0.0, float(spannweite_mm)))
    if not aufbau.IsDone():
        raise KernFehler(
            f"Die Flaeche liess sich nicht auf {spannweite_mm:.1f} mm austragen")
    return aufbau.Shape()


def schreibe_step(formen: list, pfad: str | Path, occ: dict | None = None) -> Path:
    """Schreibt eine oder mehrere Flaechen als STEP AP214 in Millimetern."""
    occ = occ or _occ()

    # Beides ausdruecklich setzen. AP203 kennt weder Farben noch Struktur,
    # und eine STEP ohne Einheitenangabe wird je nach Leser in Metern oder
    # in Zoll interpretiert - der Fluegel ist dann tausendmal zu gross.
    occ["Interface_Static"].SetCVal_s("write.step.schema", "AP214IS")
    occ["Interface_Static"].SetCVal_s("write.step.unit", "MM")

    builder = occ["BRep_Builder"]()
    verbund = occ["TopoDS_Compound"]()
    builder.MakeCompound(verbund)
    for form in formen:
        builder.Add(verbund, form)

    schreiber = occ["STEPControl_Writer"]()
    schreiber.Transfer(verbund, occ["STEPControl_AsIs"])

    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    if schreiber.Write(str(pfad)) != 1:   # IFSelect_RetDone
        raise KernFehler(f"{pfad.name} liess sich nicht schreiben")
    return pfad


# ----------------------------------------------------------------------
# Aus den Uebergabedateien
# ----------------------------------------------------------------------


def _werte(ordner: Path) -> dict[str, str]:
    """Die Uebersichtsdatei lesen - bewusst noch einmal selbst, siehe oben."""
    from . import solidworks

    try:
        pfad = solidworks.finde_uebersicht(ordner)
    except FileNotFoundError as fehler:
        raise KernFehler(str(fehler)) from fehler

    werte: dict[str, str] = {}
    for zeile in pfad.read_text(encoding="ascii", errors="replace").splitlines():
        zeile = zeile.split("#", 1)[0].strip()
        if "=" in zeile:
            schluessel, wert = zeile.split("=", 1)
            werte[schluessel.strip()] = wert.strip()
    return werte


def verschiebe_z(form, dz_mm: float):
    """Verschiebt eine Form entlang z - fuer den Ueberstand des Profilkoerpers."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf, gp_Vec

    trafo = gp_Trsf()
    trafo.SetTranslation(gp_Vec(0.0, 0.0, float(dz_mm)))
    return BRepBuilderAPI_Transform(form, trafo, True).Shape()


# Schluessel in der Uebersichtsdatei: so hoch steht die Nase des
# Hauptelements ueber der Strasse, wenn der tiefste Punkt des Fluegels auf
# bodenabstand_mm sitzt. Das Makro schiebt das Profil in Star-CCM+ genau
# um diesen Wert nach oben (Operation "Transform", Translate y).
NASE_SCHLUESSEL = "nase_ueber_strasse_mm"


def konturen_aus_ordner(ordner: str | Path) -> tuple[list, dict[str, str]]:
    """Liest Uebersicht und Punktdateien und stellt die Elemente auf.

    Rueckgabe: ([(kontur, je_seite, scharf), ...], werte). Die Konturen
    stehen in Millimetern, die Nase des Hauptelements schon im Ursprung
    (siehe nase_in_den_ursprung). Braucht nur numpy, keinen CAD-Kern.
    """
    from . import solidworks

    ordner = Path(ordner)
    werte = _werte(ordner)
    try:
        anzahl = int(float(werte["anzahl_elemente"]))
    except (KeyError, ValueError) as fehler:
        raise KernFehler("anzahl_elemente fehlt in der Uebersichtsdatei") from fehler

    konturen = []           # (kontur, je_seite, scharf) je Element
    for n in range(1, anzahl + 1):
        datei = ordner / werte.get(f"element_{n}_datei",
                                   solidworks.punktdatei(n, anzahl))
        if not datei.exists():
            raise KernFehler(f"Punktdatei fehlt: {datei}")
        roh = np.loadtxt(datei, usecols=(0, 1))
        if roh.ndim != 2 or len(roh) < 10:
            raise KernFehler(f"{datei.name} enthaelt keine brauchbare Punktliste")

        def zahl(name: str, ersatz: float | None = None) -> float:
            schluessel = f"element_{n}_{name}"
            if schluessel in werte:
                return float(werte[schluessel])
            if ersatz is None:
                raise KernFehler(f"{schluessel} fehlt in der Uebersichtsdatei")
            return float(ersatz)

        sehne = zahl("sehne_mm")
        drehung = zahl("drehung_grad", zahl("winkel_grad", 0.0))
        versatz = np.array([zahl("versatz_x_mm", 0.0), zahl("versatz_y_mm", 0.0)])

        # Erst skalieren, dann drehen, dann versetzen - in dieser Reihenfolge.
        bogen = np.radians(drehung)
        c, s = np.cos(bogen), np.sin(bogen)
        kontur = (roh * sehne) @ np.array([[c, s], [-s, c]]) + versatz

        # Wo die Hinterkante liegt, steht nicht in der Datei - es folgt aus
        # der Punktzahl. Bei stumpfer Hinterkante sind es 2m-1 Punkte, bei
        # scharfer 2m-2, weil dann auch dort nur ein Punkt steht.
        anzahl_punkte = len(roh)
        scharf = anzahl_punkte % 2 == 0
        je_seite = (anzahl_punkte + 2) // 2 if scharf else (anzahl_punkte + 1) // 2

        konturen.append((kontur, je_seite, scharf))

    haupt = _hauptelement(werte, anzahl)
    schub = nase_in_den_ursprung([k for k, _, _ in konturen], haupt)
    konturen = [(k + schub, j, s) for k, j, s in konturen]
    return konturen, werte


def _hauptelement(werte: dict[str, str], anzahl: int) -> int:
    """Index (ab 0) des Hauptelements laut Uebersicht."""
    try:
        nummer = int(float(werte.get("hauptelement", "1")))
    except ValueError as fehler:
        raise KernFehler("hauptelement in der Uebersichtsdatei ist keine Zahl") from fehler
    if not 1 <= nummer <= anzahl:
        raise KernFehler(f"hauptelement = {nummer}, es gibt aber nur {anzahl} Element(e)")
    return nummer - 1


def nase_in_den_ursprung(konturen: list[np.ndarray], haupt: int) -> np.ndarray:
    """Die Verschiebung, die den vordersten Punkt des Hauptelements nach
    (0, 0) legt.

    Vorgabe Marco, 11.11.2026: In jeder STEP liegt die Nase des
    Hauptelements - sein wirklich vorderster Punkt nach dem Anstellen - im
    Ursprung (0, 0, 0). Das gibt jedem Fluegel denselben Bezugspunkt, fuers
    Parametrisieren und fuer den Einbau ins CAD des Autos. Ein Slat liegt
    dann bei negativem x, Flaps bei positivem.
    """
    h = konturen[haupt]
    return -h[int(np.argmin(h[:, 0]))].astype(float)


def durchhang_mm(konturen: list[np.ndarray]) -> float:
    """Wie weit der tiefste Punkt des ganzen Fluegels unter der Nase liegt.

    Voraussetzung: Die Nase des Hauptelements liegt schon im Ursprung. Beim
    kopfueber eingebauten, gewoelbten Profil haengt die Unterseite unter die
    Nase durch - typisch 10 bis 60 mm, je nach Sehne, Woelbung und Winkel.
    """
    return float(-min(float(k[:, 1].min()) for k in konturen))


def nase_ueber_strasse(ordner: str | Path) -> float | None:
    """Hoehe der Nase ueber der Strasse fuer die Simulation, in mm.

    So hoch muss das Makro das Profil schieben, damit der tiefste Punkt
    genau auf bodenabstand_mm liegt. None, wenn die Uebersicht keinen
    Bodenabstand nennt (dann ist der Ordner nur fuers CAD gedacht).
    """
    konturen, werte = konturen_aus_ordner(ordner)
    if "bodenabstand_mm" not in werte:
        return None
    try:
        boden = float(werte["bodenabstand_mm"])
    except ValueError as fehler:
        raise KernFehler("bodenabstand_mm in der Uebersichtsdatei ist "
                         "keine Zahl") from fehler
    return boden + durchhang_mm([k for k, _, _ in konturen])


def lage_eintragen(ordner: str | Path) -> float | None:
    """Traegt nase_ueber_strasse_mm in die Uebersichtsdatei ein.

    Steht der Wert schon richtig drin, bleibt die Datei unberuehrt. Fehlt
    er (aeltere Ordner) oder stimmt er nicht, wird die Zeile ergaenzt bzw.
    ersetzt - ueber eine Zwischendatei, damit nie eine halbe Uebersicht
    liegen bleibt. Rueckgabe: der Wert, oder None ohne Bodenabstand.
    """
    from . import dateien, solidworks

    wert = nase_ueber_strasse(ordner)
    if wert is None:
        return None
    pfad = solidworks.finde_uebersicht(Path(ordner))
    zeilen = pfad.read_text(encoding="ascii", errors="replace").splitlines()
    neue_zeile = f"{NASE_SCHLUESSEL} = {wert:.4f}"
    for i, zeile in enumerate(zeilen):
        if zeile.split("#", 1)[0].split("=", 1)[0].strip() == NASE_SCHLUESSEL:
            try:
                alt = float(zeile.split("=", 1)[1].split("#", 1)[0])
            except (IndexError, ValueError):
                alt = None
            if alt is not None and abs(alt - wert) < 5e-4:
                return wert
            zeilen[i] = neue_zeile
            break
    else:
        stelle = next((i + 1 for i, z in enumerate(zeilen)
                       if z.split("=", 1)[0].strip() == "bodenabstand_mm"), len(zeilen))
        zeilen.insert(stelle, neue_zeile)
    zwischen = pfad.with_name(pfad.name + ".neu")
    zwischen.write_text("\n".join(zeilen) + "\n", encoding="ascii", newline="\n")
    dateien.ersetze(zwischen, pfad)
    return wert


def geometrie_aus_ordner(ordner: str | Path,
                         ziel: str | Path | None = None,
                         als_koerper: bool = True) -> Path:
    """Liest einen Kandidatenordner und legt geometrie.step darin ab.

    Das ist genau die Aufgabe, die sonst das CAD-Makro haette: skalieren,
    drehen, versetzen, Flaeche bilden, exportieren. Nur eben ohne CAD.

    Lage. Die Nase des Hauptelements - sein vorderster Punkt - liegt in der
    STEP immer im Ursprung (0, 0, 0), mit und ohne Bodenabstand.

    Hoehe ueber der Strasse. Die STEP selbst steht NICHT auf der Strasse.
    Steht in der Uebersichtsdatei `bodenabstand_mm`, wird stattdessen
    `nase_ueber_strasse_mm` eingetragen: so weit muss das Makro das Profil
    in Star-CCM+ nach oben schieben, damit der tiefste Punkt des Fluegels
    genau auf dem Bodenabstand liegt (45 mm = 30 mm Mindesthoehe + 15 mm
    Sicherheit). Der Wert ist fuer jeden Kandidaten anders, weil die
    Unterseite je nach Form unterschiedlich weit unter die Nase durchhaengt.

    Koerper statt Flaeche. Standardmaessig entsteht je Element ein duenner
    Koerper von KOERPER_Z_UNTEN_MM bis KOERPER_Z_UNTEN_MM + KOERPER_TIEFE_MM,
    weil die Basis-Simulation das Profil aus dem Luftblock ausstanzt. Mit
    als_koerper=False bleibt es bei der ebenen Flaeche bei z = 0.
    """
    ordner = Path(ordner)
    konturen, werte = konturen_aus_ordner(ordner)
    if "bodenabstand_mm" in werte:
        lage_eintragen(ordner)

    occ = _occ()
    from . import wing
    gurney = gurney_aus_werten(werte)
    rund = hinterkante_rund_aus_werten(werte)
    flaechen = []
    for nummer, (kontur, je_seite, scharf) in enumerate(konturen):
        flaeche = profil_flaeche(kontur, je_seite, scharf, occ,
                                 hinterkante_rund=rund is not None and rund == nummer)
        if gurney is not None and gurney[0] == nummer:
            # V8: Gurney-Flap an der Hinterkante dieses Elements (V12: Spitze rund)
            umriss = wing.gurney_punkte(kontur, je_seite, scharf, gurney[1], gurney[2],
                                        gurney[3], spitze_rund=gurney[4])
            flaeche = gurney_anbauen(flaeche, umriss, occ)
        if als_koerper:
            flaeche = koerper(verschiebe_z(flaeche, KOERPER_Z_UNTEN_MM),
                              KOERPER_TIEFE_MM, occ)
        flaechen.append(flaeche)

    ziel = Path(ziel) if ziel else ordner / "geometrie.step"
    return schreibe_step(flaechen, ziel, occ)
