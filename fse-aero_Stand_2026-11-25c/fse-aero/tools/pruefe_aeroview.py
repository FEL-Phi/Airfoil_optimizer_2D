"""Pruefung: AeroTool-Ansicht - Datenmodell und Fenster (ohne Bildschirm)."""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["FSE_AEROTOOL_PRUEFUNG"] = "1"           # keine Dateien/Ordner oeffnen

from fse_aero.aeroview import daten  # noqa: E402

ergebnisse = []


def pruefe(text, ok, info=""):
    ergebnisse.append(bool(ok))
    print(f"  [{'ok' if ok else '!!'}] {text}" + (f"  ({info})" if info else ""))


arbeit = Path(tempfile.mkdtemp(prefix="fse_aeroview_"))
lauf = arbeit / "probe"
konfig = {"sweep_ziel_abtrieb": 3.0, "overlap_von_mm": 0.0}
(lauf).mkdir()
(lauf / "lauf.json").write_text(json.dumps({"konfiguration": konfig, "namen": ["H", "F1"]}),
                                encoding="utf-8")
(lauf / "stammbaum.csv").write_text(
    "kennung;generation;kandidat;art;eltern;guete;status;zulaessig;verletzt;wichtigste_aenderung\n"
    "G01-K01;1;1;start;;-0.10;fertig;nein;x;\nG01-K02;1;2;start;;-0.05;fertig;nein;x;\n"
    "G02-K01;2;1;elite;G01-K01;-0.10;fertig;nein;x;\n", encoding="utf-8")


def kandidat(g, k, abtrieb, cd, verstoss, extra=""):
    o = lauf / f"gen_{g:03d}" / f"kandidat_{k:02d}"
    o.mkdir(parents=True)
    (o / "ERGEBNIS.txt").write_text(
        f"status = ok\nabtrieb = {abtrieb}\nwiderstand = {cd}\nsweep_abtrieb_nutzbar = {abtrieb}\n"
        f"sweep_ziel_abtrieb = 3\nsweep_zielverstoss = {verstoss}\nrepraesentant_winkel_grad = -2\n"
        + extra, encoding="utf-8")
    (o / "sweep.csv").write_text("winkel_grad;status;abtrieb;widerstand;stationaer\n"
                                 f"-2.0;ok;{abtrieb};{cd};ja\n0.0;ok;1.0;0.2;nein\n",
                                 encoding="utf-8")
    (o / f"gen_{g:02d}_kandidat_{k:02d}.txt").write_text(
        "anzahl_elemente = 2\nelement_1_name = Hauptelement\nelement_1_sehne_mm = 200\n"
        "element_2_name = Flap 1\nelement_2_sehne_mm = 120\nspalt_1_2_mm = 4.5\n", encoding="utf-8")
    erb = [0.0] * 34
    erb[17 + 15] = 12.5
    (o / "erbgut.json").write_text(json.dumps({"erbgut": erb}), encoding="utf-8")
    return o


k1 = kandidat(1, 1, 2.0, 0.10, 0.33)
kandidat(1, 2, 1.0, 0.05, 0.66)
kandidat(2, 1, 2.0, 0.10, 0.33, "uebernommen_von = G01-K01\n")
from PIL import Image  # noqa: E402
Image.new("RGB", (40, 20), (255, 0, 0)).save(k1 / "bild_Velocity_Master_nah.png")
Image.new("RGB", (40, 20), (0, 0, 255)).save(k1 / "netz_nase.png")

print("-- Datenmodell")
l = daten.Lauf(lauf)
pruefe("2 Generationen, 3 Varianten, Ziel 3", l.generationen == [1, 2] and len(l.varianten) == 3
       and l.ziel == 3.0)
v = {x.kennung: x for x in l.varianten}
pruefe("Rang nach Verstoss (unzulaessig): K01 vor K02, Uebernahme ohne Platz",
       v["G01-K01"].platz == 1 and v["G01-K02"].platz == 2 and v["G02-K01"].platz is None)
pruefe("Overlap aus dem Erbgut (mm), Spalt aus der Uebersicht",
       v["G01-K01"].elemente[1].overlap_mm == 12.5 and v["G01-K01"].elemente[1].spalt_mm == 4.5)
b = v["G01-K01"].bilder()
pruefe("Bilder erkannt: Velocity (0 Grad, nah) und Netzdetail",
       {(x.groesse, x.ansicht, x.winkel) for x in b}
       == {("Velocity", "nah", "+0.0"), ("Netzdetails", "netz_nase", "+0.0")})
for w in ("-2.0", "+0.0", "+2.0"):
    (k1 / "Bilder" / "Velocity" / f"AoA_{w}").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (40, 20), (0, 255, 0)).save(k1 / "Bilder" / "Velocity" / f"AoA_{w}" / "nah.jpg")
(k1 / "Bilder" / "CpT" / "AoA_+2.0").mkdir(parents=True)
Image.new("RGB", (40, 20), (0, 255, 0)).save(k1 / "Bilder" / "CpT" / "AoA_+2.0" / "nachlauf.png")
b = v["G01-K01"].bilder()
s = {(x.groesse, x.ansicht, x.winkel) for x in b}
pruefe("[V21] Bilder je Winkel aus Bilder/<Groesse>/AoA_<Winkel>, das neue 0-Grad-Bild ersetzt das alte",
       {("Velocity", "nah", "-2.0"), ("Velocity", "nah", "+0.0"), ("Velocity", "nah", "+2.0"),
        ("CpT", "nachlauf", "+2.0"), ("Netzdetails", "netz_nase", "+0.0")} == s
       and next(x for x in b if x.winkel == "+0.0" and x.groesse == "Velocity").pfad.suffix == ".jpg", str(sorted(s)))
(k1 / "Bilder" / "Residuen").mkdir(parents=True)
Image.new("RGB", (40, 20), (0, 0, 255)).save(k1 / "Bilder" / "Residuen" / "residuen.png")
s = {(x.groesse, x.ansicht, x.winkel) for x in v["G01-K01"].bilder()}
pruefe("[V23] Residuenbild als eigene Bildart (ein Bild fuer alle Winkel)",
       ("Residuen", "nah", "+0.0") in s and "Residuen" in daten.BILDGROESSEN, str(sorted(s)))
pruefe("[V21] Winkelschluessel einheitlich", daten.winkel_schluessel(-2) == "-2.0"
       and daten.winkel_schluessel(0.0) == "+0.0" and daten.winkel_schluessel(-0.0) == "+0.0"
       and daten.winkel_schluessel(2) == "+2.0")

print("\n-- Lauf aus Phis Framework (<Datum>_Optimization)")
projekt = arbeit / "dd" / "Frontfluegel_Test"
ddlauf = projekt / "19-11-2026_04-45-51_Optimization"
var = ddlauf / "02_Prozessdateien" / "01_Varianten"
(ddlauf / "03_Ergebnisse").mkdir(parents=True)
(ddlauf / "03_Ergebnisse" / "evaluations.csv").write_text(
    "\ufeffcandidate_id;source;generation;C_D;feasible;total_constraint_violation;"
    "constraint_Abtrieb_violation;constraint_Baubar_violation;status;error\n"
    "OPT_G000_INITIAL_0001;GA;0;0.081;False;0.45;0.45;0.0;completed;\n"
    "OPT_G000_INITIAL_0002;GA;0;0.249;False;0.96;0.96;0.0;completed;\n"
    "OPT_G001_CHILD_0001;GA;1;0.090;True;0.0;0.0;0.0;completed;\n"
    "OPT_G001_CHILD_0002;GA;1;1.0;False;1.0;0.0;1.0;failed;mesh\n", encoding="utf-8")


def ddkandidat(name, abtrieb, cd, status="ok"):
    o = var / name
    (o / "Daten").mkdir(parents=True)
    (o / "ERGEBNIS.txt").write_text(
        f"status = {status}\nabtrieb = {abtrieb}\nwiderstand = {cd}\nsweep_abtrieb_nutzbar = {abtrieb}\n"
        "sweep_ziel_abtrieb = 3\n", encoding="utf-8")
    (o / "Daten" / "sweep.csv").write_text("winkel_grad;status;abtrieb;widerstand;stationaer\n"
                                           f"-2.0;ok;{abtrieb};{cd};ja\n", encoding="utf-8")
    (o / "Daten" / "gen_00_kandidat_01.txt").write_text(
        "anzahl_elemente = 2\nelement_1_name = Hauptelement\nelement_1_sehne_mm = 200\n"
        "element_2_name = Flap 1\nelement_2_sehne_mm = 120\nspalt_1_2_mm = 4.5\n", encoding="utf-8")
    erb = [0.0] * 34
    erb[17 + 15] = 7.5
    (o / "Daten" / "erbgut.json").write_text(json.dumps({"erbgut": erb}), encoding="utf-8")
    (o / "Daten" / "verlauf_cl_AOA_01.csv").write_text("i,cl\n1,-1.0\n2,-1.5\n", encoding="utf-8")
    return o


d1 = ddkandidat("OPT_G000_INITIAL_0001", 1.65, 0.081)
ddkandidat("OPT_G000_INITIAL_0002", 0.11, 0.249)
ddkandidat("OPT_G001_CHILD_0001", 3.05, 0.090)
d4 = ddkandidat("OPT_G001_CHILD_0002", 0, 0, status="fehler")
(d4 / "FEHLER.txt").write_text("Star-CCM+: 6/12 Vernetzen - Testfehler", encoding="utf-8")
(d1 / "Bilder" / "Velocity" / "AoA_-2.0").mkdir(parents=True)
from PIL import Image  # noqa: E402
Image.new("RGB", (40, 20), (0, 255, 0)).save(d1 / "Bilder" / "Velocity" / "AoA_-2.0" / "nah.jpg")
Image.new("RGB", (60, 30), (200, 200, 0)).save(ddlauf / "03_Ergebnisse" / "Convergence.png")
(d1 / "Bilder" / "Netzdetails").mkdir(parents=True)
Image.new("RGB", (40, 20), (0, 0, 255)).save(d1 / "Bilder" / "Netzdetails" / "netz_nase.png")
pruefe("DD-Lauf erkannt, nur der Lauf, nicht der Projektordner",
       daten.ist_dd_lauf(ddlauf) and not daten.ist_dd_lauf(projekt))
dl = daten.Lauf(ddlauf)
dv = {x.kennung: x for x in dl.varianten}
pruefe("DD: 2 Generationen, 4 Varianten, Ziel aus ERGEBNIS.txt, Name mit Projekt",
       dl.generationen == [0, 1] and len(dl.varianten) == 4 and dl.ziel == 3.0
       and dl.name.startswith("Frontfluegel_Test / "), f"{dl.generationen} {dl.name}")
pruefe("DD: zulaessig aus evaluations.csv; Rang: zulaessig vor kleinstem Verstoss; Fehler ohne Platz",
       dv["G01-K01"].zulaessig is True and dv["G00-K01"].zulaessig is False
       and dv["G01-K01"].platz == 1 and dv["G00-K01"].platz == 2 and dv["G00-K02"].platz == 3
       and dv["G01-K02"].platz is None,
       str({k: x.platz for k, x in dv.items()}))
pruefe("DD: Elemente/Overlap aus Daten/, Sweep aus Daten/sweep.csv, FEHLER in der Herkunft",
       dv["G00-K01"].elemente[1].overlap_mm == 7.5 and dv["G00-K01"].elemente[1].spalt_mm == 4.5
       and len(dv["G00-K01"].winkel) == 1 and "Testfehler" in dv["G01-K02"].herkunft)
s = {(x.groesse, x.ansicht, x.winkel) for x in dv["G00-K01"].bilder()}
pruefe("DD: Bilder je Winkel und Netzdetails",
       {("Velocity", "nah", "-2.0"), ("Netzdetails", "netz_nase", "+0.0")} == s, str(sorted(s)))
pruefe("DD: Verlauf aus Daten/", dv["G00-K01"].verlauf("cl", "AOA_01")[1] == [-1.0, -1.5])
gef = daten.laeufe_finden([arbeit / "dd"])
pruefe("DD: laeufe_finden sucht eine Ebene tiefer (Projekt/Lauf)", gef == [ddlauf], str(gef))

print("\n-- Profilumrisse fuer 'Profile uebereinander'")
import dataclasses  # noqa: E402

from fse_aero import optimize, parametrization, schleife, wing  # noqa: E402
_lk = schleife.Laufkonfiguration(elemente=2)
_dna = parametrization.ProfileDNA.load(WURZEL / "data" / "processed" / "profil_dna.npz")
_saat, _main = wing.default_wing(_dna, count=2, space=_lk.bauraum(), inverted=True, slats=0)
_erb = optimize.Erbgut(dna=_dna, space=_lk.bauraum(), anzahl=2, main_index=_main,
                       grenzen=_lk.grenzen(), inverted=True, namen=tuple(e.name for e in _saat))
plauf = arbeit / "profil_probe"
(plauf / "gen_001" / "kandidat_01").mkdir(parents=True)
(plauf / "lauf.json").write_text(json.dumps({"konfiguration": dataclasses.asdict(_lk),
                                             "hauptelement": _main,
                                             "namen": [e.name for e in _saat]}), encoding="utf-8")
(plauf / "gen_001" / "kandidat_01" / "erbgut.json").write_text(json.dumps(
    {"erbgut": [float(x) for x in _erb.von_elementen(_saat)]}), encoding="utf-8")
(plauf / "gen_001" / "kandidat_01" / "ERGEBNIS.txt").write_text("status = ok\n", encoding="utf-8")
_pv = daten.profil(daten.Lauf(plauf).varianten[0])
pruefe("Profil aus lauf.json + erbgut.json: 2 Umrisse, Nase bei x = 0",
       _pv is not None and len(_pv) == 2 and abs(min(float(c[:, 0].min()) for c in _pv)) < 1.0,
       "None" if _pv is None else str(len(_pv)))

print("\n-- Fenster")
try:
    from PySide6.QtWidgets import QApplication
    qt = True
except ImportError:
    qt = False
if not qt:
    print("Uebersprungen - PySide6 fehlt")
else:
    from PySide6.QtCore import QSettings
    from fse_aero.aeroview import app as A
    qa = QApplication.instance() or QApplication([])
    A.AeroTool.EINSTELLUNGEN = ("DeefholtDynamics", "AeroTool_Pruefung")
    QSettings(*A.AeroTool.EINSTELLUNGEN).clear()
    QSettings(*A.AeroTool.EINSTELLUNGEN).setValue("thema", "dark")
    w = A.AeroTool(lauf)
    w.show()
    qa.processEvents()
    pruefe("Lauf geladen, Liste gefuellt", w.lauf is not None and w.liste.count() >= 1)
    w.genwahl.waehlen(1, melden=True)
    qa.processEvents()
    pruefe("Generation 1: 2 Varianten, Platz 1 oben", w.liste.count() == 2
           and w.variante.kennung == "G01-K01")
    pruefe("Bild geladen", w.bild._bild is not None and not w.bild._bild.isNull())
    pruefe("[V24] Ohne Wandtabelle: Je-Element-Tabelle aus, Hinweis auf V24, Bezug genannt",
           not w.tab_element.isVisibleTo(w) and "V24" in w.element_hinweis.text()
           and "Rückströmung ganzer Flügel" in [w.tab_rechnung.item(i, 0).text()
                                                 for i in range(w.tab_rechnung.rowCount())])
    frei = w.winkelwahl.werte()
    w._winkel_nummer(0)
    qa.processEvents()
    pruefe("[V21] Winkel-Chips frei, wo es Bilder gibt; Taste 1 zeigt -2 Grad",
           frei == ["-2.0", "+0.0"] and w.winkelwahl.wert() == "-2.0"
           and w.bild._bild is not None and "-2°" in w.bild._text, f"{frei} {w.bild._text}")
    w._schritt(w.winkelwahl, +1, rund=True)
    pruefe("[V21] W schaltet zum naechsten Winkel", w.winkelwahl.wert() == "+0.0", str(w.winkelwahl.wert()))
    w._schritt_variante(+1)
    pruefe("Pfeil rechts -> naechste Variante", w.variante.kennung == "G01-K02")
    pruefe("Bedienungshilfe erscheint beim ersten Start", w.hilfe.isVisible())
    w.hilfe.umschalten()
    pruefe("F1-Hilfe laesst sich schliessen", not w.hilfe.isVisible())

    print("\n-- Vergleich A <-> jetzt (19.11.2026)")
    w._schritt_variante(-1)                      # G01-K01 (hat Bilder)
    w._winkel_nummer(0)                          # -2 Grad bewusst gewaehlt
    w._vergleich_merken()
    qa.processEvents()
    pruefe("A gemerkt: Leiste sichtbar, noch kein Vergleich (A = aktuelle)",
           w.vgl_leiste.isVisibleTo(w) and not w._hat_vergleich()
           and not w.vgl_kasten.isVisibleTo(w))
    w.vgl_modus.waehlen("neben")
    w._schritt_variante(+1)                      # G01-K02
    qa.processEvents()
    pruefe("Nebeneinander: links A mit Bild, rechts jetzt",
           w.bild_a.isVisibleTo(w) and w.bild_a._marke == "A" and w.bild_a._bild is not None
           and w.bild._marke == "jetzt" and "G01-K01" in w.bild_a._text, w.bild_a._text)
    zeilen = {w.tab_vgl.item(r, 0).text(): w.tab_vgl.item(r, 3) for r in range(w.tab_vgl.rowCount())}
    pruefe("Rechts: Vergleichstabelle, weniger Abtrieb rot, weniger Cd gruen",
           w.vgl_kasten.isVisibleTo(w) and zeilen["Abtrieb"].text() == "-50 %"
           and zeilen["Abtrieb"].foreground().color().name() == A.F.schlecht
           and zeilen["Cd"].foreground().color().name() == A.F.gut,
           str({k: z.text() for k, z in zeilen.items()}))
    w._vergleich_umschalten()                    # Leertaste: einzeln, A zeigen
    qa.processEvents()
    pruefe("Leertaste: einzeln, Bild UND Kennwerte von A",
           not w.bild_a.isVisibleTo(w) and w.kennung.text() == "A · G01-K01"
           and w.bild._marke.startswith("A") and "G01-K01" in w.bild._text, w.kennung.text())
    w._vergleich_umschalten()
    pruefe("Leertaste nochmal: wieder die aktuelle", w.kennung.text() == "G01-K02")
    w._vergleich_modus("neben", setzen=True)
    w.bild.set_blick(3.0, 0.3, 0.4, melden=True)
    pruefe("Zoom: beide Bilder gekoppelt", abs(w.bild_a._zoom - 3.0) < 1e-9)
    w._schritt_variante(-1)
    w._schritt_variante(+1)
    pruefe("Zoom bleibt beim Blaettern stehen", abs(w.bild._zoom - 3.0) < 1e-9)
    w.bildart.waehlen("Netzdetails", melden=True)
    pruefe("Anderer Ausschnitt (Netzdetails): Zoom zurueck", abs(w.bild._zoom - 1.0) < 1e-9)
    w.bildart.waehlen("Velocity", melden=True)
    pruefe("Zurueck zu Velocity: der gewaehlte Winkel (-2 Grad) ist wieder da",
           w.winkelwahl.wert() == "-2.0", str(w.winkelwahl.wert()))
    w._laeufe_suchen(ddlauf)
    pruefe("A bleibt beim Wechsel der Studie (Hinweis 'aus ...')",
           w.vergleich is not None and "aus " in w.vgl_text.text() and w._hat_vergleich())
    w._laeufe_suchen(lauf)
    w.genwahl.waehlen(1, melden=True)
    w._escape()
    pruefe("Esc beendet den Vergleich", w.vergleich is None and not w.vgl_leiste.isVisibleTo(w)
           and not w.bild_a.isVisibleTo(w))

    print("\n-- Bild kopieren / speichern, Klick im Verlauf (19.11.2026)")
    w.genwahl.waehlen(1, melden=True)
    w.liste.setCurrentRow(0)
    qa.processEvents()
    w._ansicht_kopieren()
    pruefe("Strg+C: Ansicht in der Zwischenablage",
           not qa.clipboard().pixmap().isNull() and "kopiert" in w.status.text())
    _ziel = arbeit / "export" / "probe.png"
    _ziel.parent.mkdir()
    from PySide6.QtWidgets import QFileDialog as _QFD
    _alt = _QFD.getSaveFileName
    _QFD.getSaveFileName = staticmethod(lambda *a, **k: (str(_ziel.with_suffix("")), "PNG"))
    w._ansicht_speichern()
    _QFD.getSaveFileName = _alt
    pruefe("Strg+S: als PNG gespeichert, Name mit Kennung", _ziel.exists()
           and w._dateiname().startswith(w.variante.kennung), w._dateiname())
    pruefe("Rechtsklick weiss Bilddatei und Variante", w.bild.quelle is not None
           and w.bild.variante is w.variante, str(w.bild.quelle))
    w._seite(1)
    qa.processEvents()
    ziel_v = next(v for v in w.lauf.varianten if v.kennung == "G01-K02")
    fig, can = w.verlauf.felder[2]
    can.draw()
    ax = next(a for a in w.verlauf._punkte if a.figure is fig)
    px, py = ax.transData.transform((ziel_v.widerstand, ziel_v.abtrieb))

    class _Klick:
        inaxes, x, y, button, dblclick = ax, px + 3, py - 2, 1, False
    w.verlauf._klick(_Klick)
    pruefe("Verlauf: Klick auf den Punkt waehlt die Variante (Seite bleibt)",
           w.variante is ziel_v and w.seiten.currentIndex() == 1, w.variante.kennung)
    _Klick.dblclick = True
    # nach dem ersten Klick ist neu gezeichnet - die Achse ist eine neue (wie in echt)
    _Klick.inaxes = next(a for a in w.verlauf._punkte if a.figure is fig)
    w.verlauf._klick(_Klick)
    pruefe("Verlauf: Doppelklick zeigt sie im Reiter Varianten", w.seiten.currentIndex() == 0)
    _kopie = arbeit / "dd2" / "P" / ddlauf.name
    shutil.copytree(ddlauf, _kopie)
    _f = _kopie / "02_Prozessdateien" / "01_Varianten" / "OPT_G002_CHILD_0001"
    shutil.copytree(d4, _f)                     # Generation 2: nur ein Fehler
    try:
        w.verlauf.zeichnen(daten.Lauf(_kopie), None)
        _ok = True
    except Exception as _e:                     # noqa: BLE001
        _ok, _e = False, _e
    pruefe("Verlauf: Generation ganz ohne Ergebnis bringt die Diagramme nicht zum Absturz", _ok)
    pv = daten.profil(dv["G00-K01"])
    pruefe("Profilumriss ohne Aufbau -> None (kein Absturz)", pv is None)

    w2 = A.AeroTool(ddlauf)
    w2.show()
    qa.processEvents()
    w2.genwahl.waehlen(None, melden=True)
    qa.processEvents()
    pruefe("DD-Lauf im Fenster: 4 Varianten, zulaessige oben, Bild da",
           w2.liste.count() == 4 and w2.variante.kennung == "G01-K01", str(w2.liste.count()))
    w2._schritt_variante(+1)
    qa.processEvents()
    w2._seite(1)
    qa.processEvents()
    werte = w2.verlauf.ansicht.werte()
    w2.verlauf.ansicht.waehlen(werte[-1], melden=True)
    pruefe("Verlauf: Phis Convergence.png waehlbar und angezeigt",
           len(werte) == 3 and w2.verlauf.stapel.currentIndex() == 1
           and w2.verlauf.bild._bild is not None, str(werte))
    w2.verlauf.ansicht.waehlen("vielfalt", melden=True)
    qa.processEvents()
    pruefe("Knopf 'Nachrechnen (.sim)' da und mit Hinweis",
           w2.nachrechnenknopf.text().startswith("Nachrechnen") and ".sim" in w2.nachrechnenknopf.toolTip())
    pruefe("Verlauf: Ansicht Vielfalt da und ohne Gene ein Hinweis statt Absturz",
           werte[1] == "vielfalt" and w2.verlauf.stapel.currentIndex() == 2
           and len(w2.verlauf.vielfalt_fig.texts) >= 1, str(werte))
    w2._seite(0)
    qa.processEvents()
    pruefe("DD: zweite Variante mit Velocity-Bild", w2.variante.kennung == "G00-K01"
           and w2.bild._bild is not None and not w2.bild._bild.isNull())

    print("\n-- Alles in einem Fenster: Statistik, Vergleich, Ergebnistabelle (22.11.2026)")
    # seit 25.11.2026 sieben Reiter: dazu "Tests" (Tests und Studien starten)
    pruefe("Name Aero-Tool / Aerodynamics Viewer, 7 Reiter (mit Tests)",
           "Aero-Tool" in w2.windowTitle() and "Aerodynamics Viewer" in w2.windowTitle()
           and [k.text() for k in w2.reiter] == A.SEITEN and len(A.SEITEN) == 7
           and A.SEITEN[-1] == "Tests", w2.windowTitle())
    w2._seite(A.SEITE_STATISTIK)
    w2.auswerter.hg.warten()
    qa.processEvents()
    _st = w2.statistik
    pruefe("Statistik: im Hintergrund ausgewertet, Kennzahlen da, Tasten der Bildansicht aus",
           _st.erg is not None and _st.erg.get("k") is not None and "gerechnet" in _st.hinweis.text()
           and not any(s.isEnabled() for s in w2._ansicht_tasten), _st.hinweis.text())
    from fse_aero.aeroview import auswertung as _aw
    _fehler = []
    for _schl, _t in _aw.ANSICHTEN:
        _st.ansicht.waehlen(_schl, melden=True)
        qa.processEvents()
        if _schl != "ueberblick":
            _fig = _st._flaechen[_schl][0]
            _st._flaechen[_schl][1].draw()
            if any("nicht darstellbar" in t.get_text() for t in _fig.texts):
                _fehler.append(_schl)
    pruefe("Statistik: alle sieben Ansichten zeichnen ohne Fehler (Überblick als Text)",
           not _fehler and "Optimierungsverlauf" in _st.text.toPlainText(), str(_fehler))
    _st.ansicht.waehlen("pareto", melden=True)
    qa.processEvents()
    pruefe("Statistik: zweites Mal sofort (bereits gezeichnet wird nicht neu gezeichnet)",
           _st._stand.get("pareto") == _st._gezeichnet)
    w2.thema("light")
    qa.processEvents()
    pruefe("Statistik: Light zeichnet neu", _st._stand.get("pareto") is not None
           and _st._stand.get("verlauf") is None)
    w2.thema("dark")
    os.environ["FSE_ERGEBNISSE"] = str(arbeit / "Ergebnisse_gesamt")
    w2._seite(A.SEITE_TABELLE)
    w2.auswerter.hg.warten()
    qa.processEvents()
    _tb = w2.tabelle
    pruefe("Ergebnistabelle: je Variante eine Zeile, wichtige Spalten",
           _tb.modell.rowCount() == len(w2.lauf.varianten) and "cl_nutzbar" in _tb.modell.spalten
           and "kennung" in _tb.modell.spalten, f"{_tb.modell.rowCount()} Zeilen")
    _n_kurz = _tb.modell.columnCount()
    _tb.spaltenwahl.waehlen("alle", melden=True)
    qa.processEvents()
    pruefe("Ergebnistabelle: alle Spalten (mehr als die wichtigen)", _tb.modell.columnCount() > _n_kurz,
           f"{_n_kurz} -> {_tb.modell.columnCount()}")
    _tb.proxy.setFilterFixedString("G00-K01")
    qa.processEvents()
    pruefe("Ergebnistabelle: Filter", _tb.proxy.rowCount() == 1, str(_tb.proxy.rowCount()))
    _tb._doppelklick(_tb.proxy.index(0, 0))
    qa.processEvents()
    pruefe("Ergebnistabelle: Doppelklick zeigt die Variante im Reiter Varianten",
           w2.variante.kennung == "G00-K01" and w2.seiten.currentIndex() == A.SEITE_VARIANTEN)
    _tb.proxy.setFilterFixedString("")
    _tb._excel()
    w2.auswerter.hg.warten()
    qa.processEvents()
    _xl = arbeit / "Ergebnisse_gesamt"
    pruefe("Knopf Excel erstellen: Excel bzw. CSV im Ergebnisordner",
           (_xl / "Ergebnisse_gesamt.xlsx").exists() or (_xl / "Ergebnisse_alle_Varianten.csv").exists(),
           _tb.hinweis.text())
    w2._seite(A.SEITE_VERGLEICH)
    w2.vergleich_seite._alle(True)
    w2.auswerter.hg.warten()
    w2.vergleich_seite._zeichnen()
    qa.processEvents()
    pruefe("Läufe vergleichen: Kennzahlen je angehaktem Lauf",
           w2.vergleich_seite.tabelle.rowCount() >= 1
           and w2.vergleich_seite.tabelle.rowCount() == len(
               [p for p in w2.vergleich_seite.gewaehlt()
                if w2.vergleich_seite._ergebnisse.get(p, {}).get("k")]),
           str(w2.vergleich_seite.tabelle.rowCount()))
    w2._seite(A.SEITE_VARIANTEN)
    w2._vorladen()
    w2._vorlade_pool.waitForDone(5000)
    qa.processEvents()
    pruefe("Vorladen der Nachbarbilder ohne Fehler, nichts haengt", not w2._im_flug)
    _alt_fp = w2._fp
    w2._uhr_tick()
    w2.auswerter.hg.warten()
    pruefe("Uhr prueft im Hintergrund, ohne Aenderung kein Neuladen", w2._fp == _alt_fp)
    w2.close()
    print("\n-- Reiter Neuer Lauf (19.11.2026)")
    from fse_aero import dd_lauf as _dl
    _dl.PROJEKTE = arbeit / "02_Projekte"
    _dl.PROJEKTE.mkdir()
    w._seite(A.SEITE_NEU)
    qa.processEvents()
    ls = w.lauf_seite
    pruefe("Seite Neuer Lauf da, Tasten der Ansicht aus",
           w.seiten.currentIndex() == A.SEITE_NEU and not any(s.isEnabled() for s in w._ansicht_tasten))
    ls.name.setText("Probe_GUI")
    ls.population.setValue(2)
    ls.generationen.setValue(1)
    ls.bewertung.setCurrentIndex(ls.bewertung.findData("panel"))
    pruefe("Aufwand: 2 + 4 x 1 = 6 Rechnungen", ls.aufwand.text().startswith("= 6 Rechnungen"),
           ls.aufwand.text())
    import time as _t
    ls.anlegen()
    _t0 = _t.time()
    while ls._arbeiter is not None and _t.time() - _t0 < 300:
        qa.processEvents()
        _t.sleep(0.05)
    pruefe("Anlegen + Startgeneration: Projekt, 2 Entwuerfe, startgeneration.json, Starten frei",
           ls.projekt is not None and (ls.projekt / "startgeneration.json").exists()
           and len(ls.sg.entwuerfe) == 2 and ls.k_starten.isEnabled()
           and len(ls._zellen) == 2, f"{ls.projekt}")
    ls.gewaehlt = 1
    ls._ersetzen("start")
    pruefe("Platz 2 durch den Startentwurf ersetzt und gespeichert",
           ls.sg.entwuerfe[1].herkunft == "Startentwurf"
           and '"Startentwurf"' in (ls.projekt / "startgeneration.json").read_text(encoding="utf-8")
           .split('"entwuerfe"')[1].split("}")[1])
    os.environ["FSE_LIZENZDATEI"] = str(arbeit / "lizenz" / "lizenz_podkey.txt")
    from fse_aero.aeroview.lauf_seite import LizenzDialog
    _dlg = LizenzDialog(ls)
    _dlg.feld.setText("ABCD-EFGH-IJKL-9876")
    _dlg.anzahl.setValue(2)
    _dlg._dazu()
    _dlg.anzahl.setValue(1)
    _dlg.feld.setText("ZZZZ-YYYY-XXXX-5432")
    _dlg._speichern()
    ls.kerne.setValue(8)
    qa.processEvents()
    pruefe("Lizenz-Dialog: 2 Schluessel gespeichert, 3 Plaetze; 8 Kerne -> 3 gleichzeitig je 2",
           _dl.lizenz_plaetze() == 3 and "2 Schlüssel" in ls.lizenz_text.text()
           and "3 gleichzeitig, je 2 Kerne" in ls.verteilung.text()
           and ls.einstellungen().kerne == 2 and ls.einstellungen().kerne_gesamt == 8,
           ls.verteilung.text())
    _dlg2 = LizenzDialog(ls)
    _texte = " ".join(l.text() for l in _dlg2.findChildren(A.QLabel))
    pruefe("Lizenz-Dialog zeigt die Schluessel nur verdeckt", "9876" in _texte
           and "ABCD-EFGH" not in _texte and "ZZZZ-YYYY" not in _texte)
    del os.environ["FSE_LIZENZDATEI"]
    w._seite(0)
    pruefe("Zurueck in der Ansicht: Tasten wieder an", all(s.isEnabled() for s in w._ansicht_tasten))
    w.thema("light")
    w._seite(1)
    qa.processEvents()
    pruefe("Light und Verlauf zeichnen ohne Fehler", A.F.name == "light")

    print("\n-- Automatisch neu laden (19.11.2026)")
    w._laeufe_suchen(lauf)
    w._seite(0)
    w.genwahl.waehlen(2, melden=True)
    qa.processEvents()
    _sel = w.variante.kennung
    w._vergleich_merken()
    _objekt = w.lauf
    w._neu_laden(still=True)
    pruefe("Nichts geaendert: kein Neuladen", w.lauf is _objekt)
    kandidat(2, 2, 2.5, 0.08, 0.1)
    w._neu_laden(still=True)
    qa.processEvents()
    pruefe("Neue Variante erkannt und eingelesen, Auswahl und A bleiben",
           w.lauf is not _objekt and len(w.lauf.in_generation(2)) == 2
           and w.variante.kennung == _sel and w.vergleich in w.lauf.varianten
           and "1 neu" in w.status.text(), w.status.text())
    pruefe("Uhr laeuft (20 s)", w.uhr.isActive() and w.uhr.interval() == 20000)
    w.close()
shutil.rmtree(arbeit, ignore_errors=True)
print("\n" + "=" * 62)
print(f"{sum(ergebnisse)} von {len(ergebnisse)} Pruefungen bestanden")
if not qt:
    print("Uebersprungen - PySide6 fehlt")
sys.exit(0 if all(ergebnisse) else 1)
