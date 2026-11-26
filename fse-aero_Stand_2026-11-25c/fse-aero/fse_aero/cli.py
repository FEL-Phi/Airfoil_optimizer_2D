"""
Kommandozeile des Programms.

Aufruf immer aus dem Projektordner heraus:

    python -m fse_aero.cli <befehl>

Befehle:
    aufbereiten   Rohdaten einlesen, pruefen und Datensatz erzeugen
    lernen        Profil-DNA aus dem Datensatz lernen
    auswerten     Diagramme zur Beurteilung erzeugen
    erzeugen      Neue Profile erzeugen und als .dat speichern
    ansehen       Live-Ansicht mit Reglern oeffnen (eine Anordnung)
    studie        Studienfenster oeffnen (viele Anordnungen)
    stroemung     Umstroemung der Startanordnung rechnen (Panelverfahren)
    exportieren   Die STEP der Anordnung fuers CAD schreiben
    optimieren    Anordnung vom genetischen Algorithmus suchen lassen
    cad           Punktdateien fuer das parametrisierte SolidWorks-Modell
    starccm       Einen Kandidatenordner durch Star-CCM+ schicken
    schleife      Optimierungsschleife mit Bewertung durch die Simulation
    info          Zusammenfassung des gelernten Modells anzeigen
    alles         aufbereiten + lernen + auswerten in einem Rutsch
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from . import config as config_module
from . import dataset as dataset_module
from . import parametrization, plots
from .io_dat import write_dat

DEFAULT_CONFIG = "config/default.yaml"


def solidworks_punkte() -> int:
    from .solidworks import PUNKTE_JE_SEITE
    return PUNKTE_JE_SEITE


def _bauraum(cfg: config_module.Config):
    """Der Bauraum aus config/default.yaml als Kasten relativ zum Fluegel."""
    from . import schleife, wing
    b = schleife.bauraum_aus_config(cfg)
    boden = float(cfg.get("simulation.bodenabstand_mm", b["bauraum_unterkante_mm"]))
    return wing.BuildSpace(depth_mm=b["bauraum_tiefe_mm"], floor_mm=boden,
                           height_mm=max(0.0, b["bauraum_oberkante_mm"] - boden))


def _header(text: str) -> None:
    print()
    print(text)
    print("-" * len(text))


# ----------------------------------------------------------------------
# Befehle
# ----------------------------------------------------------------------


def cmd_aufbereiten(cfg: config_module.Config) -> None:
    raw_dir = cfg.path("pfade.rohdaten")
    _header("Schritt 1 - Rohdaten aufbereiten")
    print(f"Ordner: {raw_dir}")

    data, report = dataset_module.build(
        raw_dir,
        n_points=int(cfg.get("aufbereitung.stuetzstellen")),
        min_thickness=float(cfg.get("aufbereitung.min_dicke")),
        max_thickness=float(cfg.get("aufbereitung.max_dicke")),
    )
    print()
    print(report.summary())

    target = cfg.path("pfade.datensatz")
    data.save(target)
    print()
    print(f"Datensatz gespeichert: {target}")
    print(f"Form der Datenmatrix:  {data.vectors.shape[0]} Profile x {data.vectors.shape[1]} Zahlen")

    log_path = cfg.path("pfade.ausgabe") / "aussortierte_profile.txt"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        "\n".join(f"{name}\t{reason}" for name, reason in report.rejected) + "\n",
        encoding="utf-8",
    )
    print(f"Liste der aussortierten Dateien: {log_path}")


def cmd_lernen(cfg: config_module.Config) -> None:
    _header("Schritt 2 - Profil-DNA lernen")
    data = dataset_module.Dataset.load(cfg.path("pfade.datensatz"))
    n_modes = int(cfg.get("parametrisierung.anzahl_parameter"))

    dna = parametrization.fit(
        data,
        n_modes=n_modes,
        bounds_percentile=float(cfg.get("parametrisierung.grenzen_perzentil")),
        te_max=float(cfg.get("parametrisierung.hinterkante_max")),
    )
    dna.save(cfg.path("pfade.modell"))

    print(f"Trainiert auf {len(data)} Profilen.")
    print(
        f"Parameter je Profil: {dna.n_parameters} "
        f"({dna.n_modes} gelernte Formparameter + 1 Hinterkantendicke)"
    )
    print(f"Vorher waren es {data.vectors.shape[1]} Zahlen je Profil.")
    print()
    print("Anteil der Formvielfalt je Parameter:")
    for i, ratio in enumerate(dna.explained_variance_ratio, start=1):
        cumulative = dna.cumulative_variance[i - 1] * 100
        bar = "#" * max(1, int(ratio * 60))
        print(f"  {i:2d}  {ratio * 100:6.2f} %   kumuliert {cumulative:6.2f} %  {bar}")

    errors = dna.reconstruction_errors(data.vectors)
    print()
    print("Rekonstruktionsfehler (groesste Abweichung je Profil, % der Sehne):")
    print(f"  Median          {np.median(errors):.4f} %")
    print(f"  Mittelwert      {errors.mean():.4f} %")
    print(f"  95. Perzentil   {np.percentile(errors, 95):.4f} %")
    print(f"  schlechtestes   {errors.max():.4f} %  ({data.names[int(np.argmax(errors))]})")

    for target in (0.99, 0.995, 0.999):
        needed = parametrization.modes_needed_for(data, target)
        print(f"  fuer {target * 100:5.1f} % Formvielfalt noetig: {needed} Formparameter")

    print()
    print("Parameter 13 - Hinterkantendicke:")
    print(f"  Reglerbereich   0.00 bis {dna.te_bounds[1] * 100:.2f} % der Sehne (Vorgabe aus der Konfiguration)")
    print(f"  Startwert       {dna.te_default * 100:.3f} % (Median der Datenbank)")
    print(f"  In der Datenbank: {int(np.sum(data.te < 1e-4))} von {len(data)} Profilen scharf, "
          f"dickste {data.te.max() * 100:.2f} %")

    print()
    print(f"Modell gespeichert: {cfg.path('pfade.modell')}")


def cmd_auswerten(cfg: config_module.Config) -> None:
    _header("Schritt 3 - Auswertung")
    data = dataset_module.Dataset.load(cfg.path("pfade.datensatz"))
    dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
    out = cfg.path("pfade.ausgabe")

    written = [
        plots.plot_variance(dna, out / "01_genauigkeit_vs_parameterzahl.png"),
        plots.plot_modes(dna, out / "02_grundformen.png"),
        plots.plot_reconstructions(
            dna, data, list(cfg.get("auswertung.vergleichsprofile")),
            out / "03_rekonstruktion.png",
        ),
        plots.plot_error_distribution(dna, data, out / "04_fehlerverteilung.png"),
        plots.plot_generated(
            dna,
            out / "05_erzeugte_profile.png",
            n=int(cfg.get("auswertung.anzahl_erzeugte")),
            seed=int(cfg.get("auswertung.zufallszahl")),
        ),
        plots.plot_curvature(
            dna,
            data,
            list(cfg.get("auswertung.vergleichsprofile"))[0],
            out / "06_kruemmung.png",
            seed=int(cfg.get("auswertung.zufallszahl")),
        ),
    ]
    for path in written:
        print(f"  erstellt: {path}")


def cmd_erzeugen(cfg: config_module.Config, args: argparse.Namespace) -> None:
    _header("Profile erzeugen")
    dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
    out_dir = cfg.path("pfade.ausgabe") / "profile"

    if args.parameter:
        given = np.array([float(v) for v in args.parameter], dtype=float)
        if len(given) > dna.n_parameters:
            print(f"Zu viele Werte: hoechstens {dna.n_parameters} erlaubt.", file=sys.stderr)
            return
        # Fehlende Formparameter mit null auffuellen, Hinterkantendicke separat.
        if len(given) == dna.n_parameters:
            latent, te = given[:-1], float(given[-1])
        else:
            latent = np.pad(given, (0, dna.n_modes - len(given)))
            te = dna.te_default
        params = np.concatenate([dna.clip_to_bounds(latent), [te]])
        foil = dna.profile(params, name=args.name)
        path = out_dir / f"{args.name}.dat"
        write_dat(path, foil.to_selig(), name=args.name)
        print(f"  {path}   Dicke {foil.max_thickness * 100:.2f} %, "
              f"Woelbung {foil.max_camber * 100:+.2f} %, "
              f"Hinterkante {foil.te_thickness * 100:.2f} %")
        return

    rng = np.random.default_rng(args.seed)
    samples, hit_rate = dna.sample_valid(args.anzahl, rng=rng)
    print(f"Anteil gueltiger Geometrien im Parameterraum: {hit_rate * 100:.1f} %")
    print()
    for i, latent in enumerate(samples, start=1):
        foil = dna.profile(latent, name=f"{args.name}_{i:03d}")
        path = out_dir / f"{args.name}_{i:03d}.dat"
        write_dat(path, foil.to_selig(), name=foil.name)
        print(f"  {path}   Dicke {foil.max_thickness * 100:.2f} %, "
              f"Woelbung {foil.max_camber * 100:+.2f} %, "
              f"Hinterkante {foil.te_thickness * 100:.2f} %")


def cmd_ansehen(cfg: config_module.Config) -> None:
    _header("Live-Ansicht")
    from . import viewer

    print("Fenster wird geoeffnet. Zum Beenden das Fenster schliessen.")
    viewer.launch(
        cfg.path("pfade.modell"),
        cfg.path("pfade.datensatz"),
        depth_mm=_bauraum(cfg).depth_mm,
        floor_mm=_bauraum(cfg).floor_mm,
        height_mm=_bauraum(cfg).height_mm,
        count=int(cfg.get("ansicht.anzahl_elemente")),
        inverted=bool(cfg.get("ansicht.abtriebsrichtung")),
        thema=str(cfg.get("ansicht.thema", "dunkel")),
    )


def cmd_studie(cfg: config_module.Config, args) -> None:
    """Das Fenster fuer den Studienlauf."""
    _header("Studie")
    from . import schleife, studie

    from . import starccm

    vorgabe = schleife.Laufkonfiguration(
        elemente=int(args.elemente or cfg.get("ansicht.anzahl_elemente")),
        abtriebsrichtung=bool(cfg.get("ansicht.abtriebsrichtung")),
        bodenabstand_mm=float(cfg.get("simulation.bodenabstand_mm", 45.0)),
        zielgroesse=str(cfg.get("simulation.zielgroesse", "abtrieb")),
        sweep_winkel=[float(w) for w in (cfg.get("simulation.sweep_winkel", []) or [])],
        **schleife.bauraum_aus_config(cfg))
    print("Fenster wird geoeffnet. Zum Beenden das Fenster schliessen.")
    print("Der Lauf selbst steht in Dateien - das Fenster darf jederzeit zu.")
    studie.launch(cfg.path("pfade.modell"), ordner=args.ordner, vorgabe=vorgabe,
                  thema=str(cfg.get("ansicht.thema", "dunkel")),
                  star=starccm.aus_config(cfg))


def cmd_stroemung(cfg: config_module.Config, args) -> None:
    """Rechnet die Umstroemung einer Anordnung und legt das Diagramm ab.

    Das ist die Fassung fuers Rechnen ohne Bildschirm - dieselbe Rechnung,
    die in der Live-Ansicht im Hintergrund laeuft, nur feiner aufgeloest.
    """
    from . import aero, wing

    _header("Umstroemung der Anordnung")
    dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
    space = _bauraum(cfg)
    inverted = bool(cfg.get("ansicht.abtriebsrichtung"))
    count = int(args.elemente or cfg.get("ansicht.anzahl_elemente"))

    elements, main_index = wing.default_wing(
        dna, count=count, space=space, inverted=inverted, slats=int(args.slats))
    placed = wing.assemble(dna, elements, inverted, main_index)

    print(f"{len(placed)} Element(e), "
          f"{'Abtriebsrichtung' if inverted else 'Auftriebsrichtung'}")
    for item in placed:
        e = item.element
        print(f"  {e.name:14s} Sehne {e.chord_mm:6.1f} mm, "
              f"Winkel {e.angle_deg:+5.1f} °, Nase bei "
              f"({item.leading_edge[0]:6.1f} | {item.leading_edge[1]:6.1f}) mm")

    result = aero.solve(placed, ground=not args.ohne_boden)
    print()
    print(result.text())

    if not args.ohne_boden:
        frei = aero.solve(placed, ground=False)
        gewinn = 100.0 * (result.c_abtrieb / frei.c_abtrieb - 1.0) if frei.c_abtrieb else 0.0
        print(f"\nOhne Boden waeren es cz = {frei.c_abtrieb:.3f} - "
              f"der Bodeneffekt bringt {gewinn:+.0f} %.")

    target = cfg.path("pfade.ausgabe") / "07_druckverteilung.png"
    print(f"\nDiagramm: {plots.plot_pressure(placed, result, target)}")
    print("\nHinweis: reibungsfrei gerechnet. Auftrieb und Druckverteilung sind"
          "\nbelastbar, Widerstand und Ablosung nicht - dafuer braucht es CFD.")


def cmd_exportieren(cfg: config_module.Config, args) -> None:
    """Schreibt den kompletten Dateisatz fuer CAD, Simulation und Doku."""
    from . import aero, export, wing

    _header("Export")
    dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
    space = _bauraum(cfg)
    inverted = bool(cfg.get("ansicht.abtriebsrichtung"))
    count = int(args.elemente or cfg.get("ansicht.anzahl_elemente"))

    elements, main_index = wing.default_wing(
        dna, count=count, space=space, inverted=inverted, slats=int(args.slats))
    placed = wing.assemble(dna, elements, inverted, main_index)
    result = aero.solve(placed, ground=True)

    folder = Path(args.ordner) if args.ordner else cfg.path("pfade.ausgabe") / "export"
    written = export.export_all(placed, space, folder, inverted=inverted,
                                main_index=main_index, span_mm=float(args.spannweite),
                                result=result)
    for path in written:
        print(f"  {path}")
    print("\nEine Datei, und zwar die, die SolidWorks nimmt. Beim Import"
          "\nMillimeter einstellen."
          + ("\nOhne Spannweite sind es ebene Flaechen; mit --spannweite "
             "werden\ndaraus ausgetragene Koerper."
             if float(args.spannweite) <= 0.0 else ""))


def cmd_cad(cfg: config_module.Config, args) -> None:
    """Punkt- und Parameterdateien fuer das parametrisierte SolidWorks-Modell."""
    from . import solidworks, wing

    _header("Export fuer das parametrisierte CAD-Modell")
    dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
    space = _bauraum(cfg)
    inverted = bool(cfg.get("ansicht.abtriebsrichtung"))
    anzahl = int(args.elemente or cfg.get("ansicht.anzahl_elemente"))

    elements, main_index = wing.default_wing(
        dna, count=anzahl, space=space, inverted=inverted, slats=int(args.slats))
    placed = wing.assemble(dna, elements, inverted, main_index)

    folder = Path(args.ordner) if args.ordner else cfg.path("pfade.ausgabe") / "cad"
    written = solidworks.export_solidworks(
        placed, folder, main_index=main_index, inverted=inverted,
        anzahl=int(args.punkte), verteilung=args.verteilung,
        generation=int(args.generation) or None,
        kandidat=int(args.kandidat) or None,
        mit_z=bool(args.mit_z),
        bodenabstand_mm=(None if args.bodenabstand is not None and args.bodenabstand < 0
                         else float(args.bodenabstand if args.bodenabstand is not None
                                    else cfg.get("simulation.bodenabstand_mm", 45.0))))

    print(f"{len(placed)} Elemente, {2 * int(args.punkte) - 1} Punkte je Profil, "
          f"Verteilung {args.verteilung}")
    daten = solidworks.masse(placed, main_index, inverted=inverted)
    print(f"Sehne Hauptelement {daten['sehne_hauptelement_mm']:.1f} mm, "
          f"Gesamtsehne {daten['gesamtsehne_mm']:.1f} mm")
    for e in daten["elemente"]:
        print(f"  {e['name']:14s} {e['sehne_prozent_vom_main']:6.1f} % vom Main   "
              f"Winkel {e['anstellwinkel_grad']:+6.2f} °   "
              f"Nase ({e['nase_versatz_mm'][0]:+8.2f} | "
              f"{e['nase_versatz_mm'][1]:+7.2f}) mm")
    print()
    for path in written:
        print(f"  {path}")
    print("\nZwei Dateien: die Punkte fuer das CAD-Modell und die Uebersicht"
          "\nmit den Massen. Reihenfolge im CAD: erst skalieren, dann drehen,"
          "\ndann versetzen.")

    if args.step:
        from . import kern
        print()
        try:
            pfad = kern.geometrie_aus_ordner(folder)
        except kern.KernFehler as fehler:
            print(f"{fehler}")
            return
        print(f"  {pfad}   ({pfad.stat().st_size // 1024} kB)")
        from . import abgleich as abgleich_modul
        bericht = abgleich_modul.vergleiche(folder, pfad)
        print(f"  Abgleich: {'bestanden' if bericht.bestanden else 'NICHT bestanden'}"
              f", groesste Abweichung {bericht.abweichung_max_mm:.3f} mm")


def cmd_abgleich(cfg: config_module.Config, args) -> int:
    """Misst die STEP aus dem CAD gegen die Uebergabedateien nach.

    Der Rueckweg der Kette. Vorne gehen Punktdateien ins CAD, hinten kommt
    eine STEP heraus - und dazwischen liegt ein Makro, dem niemand ansieht,
    ob es richtig gerechnet hat. Hier wird es nachgemessen.
    """
    from . import abgleich as abgleich_modul

    _header("Abgleich CAD gegen Skript")
    ordner = Path(args.ordner)
    step = Path(args.step) if args.step else ordner / "geometrie.step"

    try:
        bericht = abgleich_modul.vergleiche(
            ordner, step,
            toleranz_kontur_mm=float(args.toleranz),
            schnitt_z=None if args.schnitt is None else float(args.schnitt))
    except abgleich_modul.AbgleichFehler as fehler:
        print(f"{fehler}")
        return 1

    print(abgleich_modul.als_text(bericht))
    for pfad in abgleich_modul.schreibe_bericht(bericht, ordner):
        print(f"  {pfad}")
    return 0 if bericht.bestanden else 1


def cmd_geometrie(cfg: config_module.Config, args) -> int:
    """Baut die STEP aus den Uebergabedateien - ohne CAD dazwischen.

    Fuer die zweidimensionale Rechnung ist aus dem Profil nichts weiter
    noetig als eine ebene Flaeche. Das kann der CAD-Kern, der ohnehin im
    Programm steckt, selbst - und dann laeuft die Kette auch auf einem
    Rechner ohne SolidWorks.
    """
    from . import kern

    _header("Geometrie erzeugen")
    ordner = Path(args.ordner)
    try:
        pfad = kern.geometrie_aus_ordner(ordner, args.ziel or None)
    except kern.KernFehler as fehler:
        print(f"{fehler}")
        return 1

    print(f"  {pfad}   ({pfad.stat().st_size // 1024} kB)")

    if not args.ohne_abgleich:
        from . import abgleich as abgleich_modul
        bericht = abgleich_modul.vergleiche(ordner, pfad)
        print()
        print(abgleich_modul.als_text(bericht))
        return 0 if bericht.bestanden else 1
    return 0


def cmd_sweep(cfg: config_module.Config, args) -> int:
    """Einen fertigen Kandidatenordner mit einem Anstellwinkel-Sweep versehen.

    Zum Testen des Makros an einem Kandidaten aus einer frueheren Studie:
    danach "starccm ORDNER" (oder Netz_testen.bat) - das Makro rechnet dann
    jeden Winkel in seiner Kette der Basis-Sim.
    """
    from . import schleife

    if args.auswerten:
        _header("Anstellwinkel-Sweep auswerten")
        ordner = Path(args.ordner)
        schleife.sweep_datei_auswerten(ordner)
        werte = schleife.lies_ergebnis(ordner / schleife.ERGEBNISDATEI)
        if (ordner / schleife.SWEEPDATEI).exists():
            print((ordner / schleife.SWEEPDATEI).read_text(encoding="utf-8"))
        if "repraesentant_winkel_grad" in werte:
            print("Repraesentativ: " + schleife.kernwerte_text(werte))
            return 0
        print(f"! Kein Sweep-Ergebnis: {werte.get('grund', werte.get('status', '?'))}")
        return 1
    if not args.winkel:
        print("! --winkel fehlt, z.B. --winkel 0 2")
        return 1
    _header("Anstellwinkel-Sweep eintragen")
    try:
        zeilen = schleife.sweep_in_ordner_eintragen(
            Path(args.ordner), args.winkel, abtriebsrichtung=not args.auftrieb,
            hoehe=args.hoehe)
    except (ValueError, KeyError, OSError) as fehler:
        print(f"! {fehler}")
        return 1
    print("\n".join(zeilen))
    return 0


def cmd_starccm(cfg: config_module.Config, args) -> int:
    """Einen einzelnen Kandidatenordner durch Star-CCM+ schicken.

    Fuer den ersten echten Test und fuer die Fehlersuche: Es passiert genau
    das, was die Schleife fuer jeden Kandidaten tut - Star-CCM+ starten,
    FseFall.java abarbeiten lassen, ERGEBNIS.txt lesen. Nur eben fuer einen
    Ordner, von Hand angestossen.
    """
    from . import starccm

    _header("Ein Kandidat durch Star-CCM+")
    einst = starccm.aus_config(cfg)
    ordner = Path(args.ordner)
    print(f"Ordner:          {ordner.resolve()}")
    print(f"Star-CCM+:       {einst.programm}")
    print(f"Basis-Sim:       {einst.simdatei}")
    print(f"Makro:           {einst.makro}")
    print(f"Kerne:           {einst.kerne}")
    probleme = starccm.pruefe_einrichtung(einst)
    if probleme:
        print()
        for problem in probleme:
            print(f"! {problem}")
        return 2
    if not (ordner / "geometrie.step").exists():
        print(f"\n! In {ordner} liegt keine geometrie.step.")
        return 2

    print("\nStar-CCM+ rechnet - das dauert. Das Protokoll waechst in "
          f"{ordner / starccm.PROTOKOLLDATEI}.")
    ok, meldung = starccm.rechne_fall(ordner, einst, melden=print)
    print()
    print((ordner / starccm.ERGEBNISDATEI).read_text(encoding="utf-8", errors="replace"))
    print("Fertig." if ok else f"Nicht bewertbar: {meldung}")
    return 0 if ok else 1


def cmd_nachrechnen(cfg: config_module.Config, args) -> int:
    """Eine Variante noch einmal rechnen und fall.sim aufheben (fse_aero/nachrechnen.py)."""
    import os

    from . import nachrechnen, starccm

    _header("Variante nachrechnen - mit gespeicherter Simulation")
    code = 1
    try:
        einst = starccm.aus_config(cfg)
        print(f"Variante:        {Path(args.ordner).resolve()}")
        print(f"Gerechnet wird:  {'auf dem HPC' if einst.ausfuehrung == 'hpc' else 'auf diesem Rechner'}")
        probleme = starccm.pruefe_einrichtung(einst)
        if probleme:
            for problem in probleme:
                print(f"! {problem}")
            return 2
        ordner = nachrechnen.vorbereiten(Path(args.ordner), Path(args.ziel) if args.ziel else None)
        print(f"Neuer Ordner:    {ordner}")
        print("\nStar-CCM+ rechnet - das dauert so lange wie im Lauf (etwa 30-40 min auf 4 Kernen).")
        print("Ist gerade keine Lizenz frei (z. B. weil ein Lauf rechnet), wartet es darauf.\n")
        ok, meldung = nachrechnen.rechnen(ordner, cfg, melden=print)
        sim = ordner / "fall.sim"
        print()
        if ok and sim.exists():
            print(f"Fertig. Die Simulation liegt hier:\n  {sim}\nIn Star-CCM+ mit Datei > Oeffnen laden.")
            code = 0
        elif ok:
            print(f"Gerechnet, aber keine fall.sim gefunden ({meldung}). Ordner: {ordner}")
        else:
            print(f"Nicht gelungen: {meldung}\nOrdner: {ordner}")
        if os.name == "nt":
            try:
                os.startfile(str(ordner))          # Explorer mit dem Ergebnis oeffnen
            except OSError:
                pass
    except Exception as fehler:                     # noqa: BLE001 - im Fenster lesbar melden
        print(f"! {fehler}")
        code = 2
    finally:
        if getattr(args, "warten", False):
            try:
                input("\nEnter druecken zum Schliessen ...")
            except EOFError:
                pass
    return code


def cmd_optimieren(cfg: config_module.Config, args) -> None:
    """Laesst den genetischen Algorithmus eine Anordnung suchen.

    Am Ende steht nicht ein Sieger, sondern eine Auswahlliste deutlich
    verschiedener Kandidaten - fertig exportiert fuer die Simulation.
    """
    import json

    from . import aero, export, optimize, wing

    _header("Optimierung")
    dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
    space = _bauraum(cfg)
    inverted = bool(cfg.get("ansicht.abtriebsrichtung"))
    anzahl = int(args.elemente or cfg.get("ansicht.anzahl_elemente"))

    hoehen = tuple(float(v) for v in args.fahrhoehen.split(",")) if args.fahrhoehen \
        else (-20.0, 0.0, 20.0)
    ziel = optimize.Ziel(fahrhoehen_mm=hoehen,
                         empfindlichkeit=float(args.empfindlichkeit))
    grenzen = optimize.Grenzen(max_rueckgewinn=float(args.rueckgewinn))
    einstellungen = optimize.Einstellungen(
        population=int(args.population), generationen=int(args.generationen),
        zufallszahl=int(args.seed))

    print(f"{anzahl} Elemente, davon {args.slats} Slats, "
          f"{'Abtrieb' if inverted else 'Auftrieb'}")
    print(f"Bauraum {space.depth_mm:.0f} x {space.height_mm:.0f} mm, "
          f"{space.floor_mm:.0f} mm ueber dem Boden")
    print(f"Fahrhoehen {', '.join(f'{h:+.0f}' for h in hoehen)} mm, "
          f"Druckrueckgewinn hoechstens {grenzen.max_rueckgewinn:.2f}")
    print(f"{einstellungen.population} Kandidaten x {einstellungen.generationen} "
          f"Generationen\n")

    ergebnis = optimize.optimiere(
        dna, space, anzahl=anzahl, slats=int(args.slats), inverted=inverted,
        ziel=ziel, grenzen=grenzen, einstellungen=einstellungen,
        bericht=optimize.bericht_zeile, auswahl_groesse=int(args.auswahl))

    bester = ergebnis.bester
    print(f"\nFertig: {ergebnis.generationen} Generationen, "
          f"{ergebnis.bewertungen} Bewertungen, {ergebnis.dauer_s / 60:.1f} min")
    if not bester.zulaessig:
        print(f"\n! Kein zulaessiger Entwurf gefunden ({bester.grund}).")
        print("  Entweder ist der Bauraum zu eng oder die Grenze fuer den")
        print("  Druckrueckgewinn zu streng - mit --rueckgewinn aendern.")

    out = Path(args.ordner) if args.ordner else cfg.path("pfade.ausgabe") / "optimierung"
    out.mkdir(parents=True, exist_ok=True)

    print(f"\nAuswahlliste ({len(ergebnis.auswahl)} Kandidaten):")
    konturen = []
    gezeigt = []
    for n, kandidat in enumerate(ergebnis.auswahl, start=1):
        elemente = ergebnis.erbgut.zu_elementen(kandidat.genom)
        platziert = wing.assemble(dna, elemente, inverted, ergebnis.erbgut.main_index)
        try:
            stroemung = aero.solve(platziert, ground=ziel.bodeneffekt)
        except (aero.GeometryError, np.linalg.LinAlgError) as fehler:
            # Ein einzelner Ausreisser darf den ganzen Lauf nicht kosten.
            print(f"  {n}  uebersprungen: {fehler}")
            continue
        konturen.append(platziert)
        gezeigt.append(kandidat)
        ordner = out / f"kandidat_{n}"
        export.export_all(platziert, space, ordner, inverted=inverted,
                          main_index=ergebnis.erbgut.main_index,
                          span_mm=float(args.spannweite), result=stroemung)
        print(f"  {n}  cz {kandidat.cz_nenn:6.3f}   "
              f"Schwankung {kandidat.cz_schwankung:5.3f}   "
              f"cp_min {kandidat.cp_min:7.2f}   "
              f"Rueckgewinn {kandidat.rueckgewinn:5.3f}   -> {ordner.name}/")

    print()
    print(f"  {plots.plot_optimierung(ergebnis, out / '08_optimierungsverlauf.png')}")
    if konturen:
        print(f"  {plots.plot_auswahl(gezeigt, konturen, out / '09_auswahlliste.png')}")
    if ergebnis.front:
        print(f"  {plots.plot_grenzlinie(ergebnis, out / '10_grenzlinie.png')}")

    # Der Lauf selbst als Datei - Einstellungen, Verlauf, Erbgut der Besten.
    protokoll = {
        "elemente": anzahl, "slats": int(args.slats), "abtriebsrichtung": inverted,
        "bauraum": {"tiefe_mm": space.depth_mm, "bodenabstand_mm": space.floor_mm,
                    "hoehe_mm": space.height_mm},
        "ziel": {"fahrhoehen_mm": list(hoehen),
                 "empfindlichkeit": ziel.empfindlichkeit},
        "grenzen": {"max_rueckgewinn": grenzen.max_rueckgewinn,
                    "min_spalt_mm": grenzen.min_spalt_mm},
        "einstellungen": {"population": einstellungen.population,
                          "generationen": einstellungen.generationen,
                          "zufallszahl": einstellungen.zufallszahl},
        "gelaufen": {"generationen": ergebnis.generationen,
                     "bewertungen": ergebnis.bewertungen,
                     "dauer_s": round(ergebnis.dauer_s, 1)},
        "verlauf": {"beste": ergebnis.verlauf.beste,
                    "mittel": ergebnis.verlauf.mittel,
                    "zulaessige": ergebnis.verlauf.zulaessige},
        "grenzlinie": [{"cz_mittel": b.cz_mittel, "rueckgewinn": b.rueckgewinn,
                        "cp_min": b.cp_min, "schwankung": b.cz_schwankung}
                       for b in ergebnis.front],
        "kandidaten": [
            {"nummer": n, "guete": k.guete, "cz": k.cz_nenn,
             "cz_mittel": k.cz_mittel, "schwankung": k.cz_schwankung,
             "cp_min": k.cp_min, "rueckgewinn": k.rueckgewinn,
             "druckpunkt_mm": k.druckpunkt_mm, "spalte_mm": list(k.spalte_mm),
             "zulaessig": k.zulaessig, "erbgut": [float(v) for v in k.genom]}
            for n, k in enumerate(ergebnis.auswahl, start=1)],
    }
    pfad = out / "optimierungslauf.json"
    pfad.write_text(json.dumps(protokoll, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    print(f"  {pfad}")
    print("\nHinweis: reibungsfrei gerechnet. Die Auswahlliste ist ein Vorschlag"
          "\nfuer die Simulation, kein Ergebnis - dort faellt die Entscheidung.")


def cmd_schleife(cfg: config_module.Config, args) -> None:
    """Optimierungsschleife mit externer Bewertung durch die Simulation."""
    from . import schleife

    dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
    lauf = schleife.Lauf(args.ordner, dna)

    if args.schritt == "start":
        _header("Schleife starten")
        konfiguration = schleife.Laufkonfiguration(
            elemente=int(args.elemente or cfg.get("ansicht.anzahl_elemente")),
            slats=int(args.slats),
            abtriebsrichtung=bool(cfg.get("ansicht.abtriebsrichtung")),
            population=int(args.population),
            generationen=int(args.generationen),
            zufallszahl=int(args.seed),
            **schleife.bauraum_aus_config(cfg),
            zielgroesse=args.zielgroesse,
            richtung=args.richtung,
            zielwert=(None if args.zielwert is None else float(args.zielwert)),
            nebenbedingungen=list(args.nebenbedingungen or []),
            punkte_je_seite=int(args.punkte),
            verteilung=args.verteilung,
            bauraum_pruefen=bool(args.bauraum_pruefen),
            stroemung_vorfiltern=bool(args.stroemungsfilter),
            stillstand_generationen=int(args.stillstand),
            stillstand_schwelle=float(args.stillstand_schwelle),
            bodenabstand_mm=float(args.bodenabstand if args.bodenabstand is not None
                                  else cfg.get("simulation.bodenabstand_mm", 45.0)),
            sweep_winkel=([float(w) for w in args.sweep] if args.sweep is not None
                          else [float(w) for w in (cfg.get("simulation.sweep_winkel", []) or [])]),
        )
        probleme = konfiguration.sweep_probleme()
        if probleme:
            raise SystemExit("Anstellwinkel-Sweep passt nicht:\n" + "\n".join(probleme))
        # Nur die Grenzen ueberschreiben, die wirklich angegeben wurden.
        for kurz, feld in (("sehne_min", "haupt_sehne_min_mm"),
                           ("sehne_max", "haupt_sehne_max_mm"),
                           ("verhaeltnis_min", "verhaeltnis_min_prozent"),
                           ("verhaeltnis_max", "verhaeltnis_max_prozent"),
                           ("winkel_min", "winkel_min_grad"),
                           ("winkel_max", "winkel_max_grad"),
                           ("overlap_min", "overlap_von_mm"),
                           ("overlap_max", "overlap_bis_mm"),
                           ("spalt_min", "spalt_von_mm"),
                           ("spalt_max", "spalt_bis_mm")):
            wert = getattr(args, kurz, None)
            if wert is not None:
                setattr(konfiguration, feld, float(wert))

        # Lieber jetzt ueber einen Tippfehler stolpern als in Generation 1,
        # wenn schon zwoelf Simulationen gerechnet sind.
        probe = {"status": "ok"}
        for bedingung in konfiguration.nebenbedingungen:
            try:
                schleife.pruefe_bedingung(bedingung, probe)
            except schleife.ZielFehler as fehler:
                if "steht nicht in" not in str(fehler):
                    print(f"! Nebenbedingung '{bedingung}': {fehler}",
                          file=sys.stderr)
                    raise SystemExit(2)

        lauf.start(konfiguration, ueberschreiben=bool(args.neu))
        print(f"Lauf angelegt in {lauf.ordner}")
        for bedingung in konfiguration.nebenbedingungen:
            print(f"Nebenbedingung: {bedingung}")
        print(f"{konfiguration.population} Kandidaten in Generation 1 exportiert.")
        if konfiguration.stillstand_generationen > 0:
            print(f"Hoechstens {konfiguration.generationen} Generationen; frueher "
                  f"Schluss,\nwenn sich der Beste "
                  f"{konfiguration.stillstand_generationen} Generationen lang um "
                  f"weniger als\n"
                  f"{konfiguration.stillstand_schwelle * 100:.1f} % verbessert.")
        print(f"\nJetzt sind CAD und Simulation dran. Jeder Kandidatenordner "
              f"traegt\ndie Flagge {schleife.FLAGGE_BEREIT}; zurueck erwartet "
              f"das Programm eine Datei\n{schleife.ERGEBNISDATEI} und die Flagge "
              f"{schleife.FLAGGE_FERTIG}.")
        if konfiguration.sweep_liste():
            print(f"Anstellwinkel-Sweep: {len(konfiguration.sweep_liste())} Winkel je "
                  f"Kandidat, alle in derselben Rechnung (siehe Uebersicht, sweep_*).")
        return

    lauf.laden()

    if args.schritt == "status":
        _header("Stand der Schleife")
        print(lauf.status())
        return

    if args.schritt == "bericht":
        _header("Abschlussbericht")
        dateien = lauf.abschlussbericht(args.bericht_ordner or None)
        for pfad in dateien:
            print(f"  {pfad}")
        print()
        print("Der Bericht laesst sich jederzeit neu schreiben - auch mitten "
              "im Lauf,\nwenn man zwischendurch sehen will, was bisher "
              "herausgekommen ist.")
        return

    if args.schritt == "weiter":
        _header("Naechste Generation")
        try:
            ergebnis = lauf.naechste_generation()
        except RuntimeError as fehler:
            # Kein Programmfehler, sondern ein Zustand: Die Simulation ist
            # noch nicht durch. Dann gehoert eine Zeile ausgegeben, kein
            # Stapelspeicherauszug.
            print(f"! {fehler}", file=sys.stderr)
            print()
            print(lauf.status())
            raise SystemExit(3)
        if ergebnis["fertig"]:
            # Die Zeile "Lauf abgeschlossen" liest der Treiber (tools/schleife.sh
            # und tools/schleife.py) als Abbruchbedingung - Wortlaut beibehalten.
            print(f"Lauf abgeschlossen nach {ergebnis['generation']} Generationen.")
            print(f"Grund: {ergebnis.get('grund', 'unbekannt')}")
            if ergebnis.get("bericht"):
                print("\nAbschlussbericht:")
                for pfad in ergebnis["bericht"]:
                    print(f"  {pfad}")
        else:
            print(f"Generation {ergebnis['generation']}: "
                  f"{ergebnis['exportiert']} Kandidaten exportiert, "
                  f"{ergebnis['aussortiert']} vom Vorfilter aussortiert"
               + (f", {ergebnis['uebernommen']} unveraendert - Ergebnis uebernommen"
                  if ergebnis.get('uebernommen') else "") + ".")
        print()
        print(lauf.status())
        return


def cmd_info(cfg: config_module.Config) -> None:
    _header("Modellinformationen")
    dna = parametrization.ProfileDNA.load(cfg.path("pfade.modell"))
    print(f"Trainingsprofile:      {dna.n_training_airfoils}")
    print(f"Parameter je Profil:   {dna.n_parameters}")
    print(f"Stuetzstellen:         {dna.n_points} je Profilseite")
    print(f"Erfasste Formvielfalt: {dna.cumulative_variance[-1] * 100:.3f} %")
    print()
    print("Wertebereiche der Parameter (aus der Datenbank abgeleitet):")
    names = dna.parameter_names
    for i, (low, high) in enumerate(dna.latent_bounds, start=1):
        print(f"  {i:2d}  {names[i - 1]:32s} {low:+8.4f} bis {high:+8.4f}")
    print(
        f"  {dna.n_parameters:2d}  {names[-1]:32s} "
        f"{dna.te_bounds[0]:+8.4f} bis {dna.te_bounds[1]:+8.4f}"
        f"   (Standard {dna.te_default:.4f})"
    )


# ----------------------------------------------------------------------
# Einstieg
# ----------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m fse_aero.cli",
        description="FSE Aero - Profil-Parametrisierung (Stufe 1)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--config", default=DEFAULT_CONFIG, help=f"Konfigurationsdatei (Standard: {DEFAULT_CONFIG})"
    )
    sub = parser.add_subparsers(dest="befehl", required=True)

    sub.add_parser("aufbereiten", help="Rohdaten einlesen und Datensatz erzeugen")
    sub.add_parser("lernen", help="Profil-DNA aus dem Datensatz lernen")
    sub.add_parser("auswerten", help="Diagramme erzeugen")
    sub.add_parser("ansehen", help="Live-Ansicht mit Reglern oeffnen")

    stu = sub.add_parser("studie", help="Studienfenster oeffnen")
    stu.add_argument("--ordner", default="laeufe/studie",
                     help="Ordner des Laufs (Standard: laeufe/studie)")
    stu.add_argument("--elemente", type=int, default=0, help="Anzahl Elemente")
    sub.add_parser("info", help="Zusammenfassung des Modells anzeigen")

    flow = sub.add_parser("stroemung", help="Umstroemung rechnen (Panelverfahren)")
    flow.add_argument("--elemente", type=int, default=0,
                      help="Anzahl Elemente (Standard: Wert aus der Konfiguration)")
    flow.add_argument("--slats", type=int, default=0, help="davon Slats vor dem Hauptelement")
    flow.add_argument("--ohne-boden", action="store_true", dest="ohne_boden",
                      help="ohne Bodeneffekt rechnen")

    exp = sub.add_parser("exportieren", help="Die STEP der Anordnung schreiben")
    exp.add_argument("--ordner", default="", help="Zielordner (Standard: outputs/export)")
    exp.add_argument("--elemente", type=int, default=0, help="Anzahl Elemente")
    exp.add_argument("--slats", type=int, default=0, help="davon Slats")
    exp.add_argument("--spannweite", type=float, default=0.0,
                     help="mm; groesser null erzeugt zusaetzlich die Flaechen")

    cad = sub.add_parser("cad", help="Punktdateien fuer SolidWorks schreiben")
    cad.add_argument("--elemente", type=int, default=0, help="Anzahl Elemente")
    cad.add_argument("--slats", type=int, default=0, help="davon Slats")
    cad.add_argument("--punkte", type=int, default=solidworks_punkte(),
                     help="Punkte je Profilseite (Standard 100, ergibt 199 je Profil)")
    cad.add_argument("--verteilung", default="kosinus",
                     choices=["kosinus", "gleichmaessig"],
                     help="Verteilung der x-Stuetzstellen")
    cad.add_argument("--generation", type=int, default=0,
                     help="Generation, aus der das Profil stammt - steht im "
                          "Namen der Uebersichtsdatei")
    cad.add_argument("--kandidat", type=int, default=0,
                     help="Nummer des Kandidaten, ebenfalls fuer den Dateinamen")
    cad.add_argument("--step", action="store_true",
                     help="gleich auch geometrie.step bauen und nachmessen")
    cad.add_argument("--mit-z", action="store_true", dest="mit_z",
                     help="dritte Spalte aus Nullen anhaengen - noetig fuer "
                          "'Einfuegen > Kurve > Kurve durch XYZ-Punkte'")
    cad.add_argument("--ordner", default="", help="Zielordner (Standard: outputs/cad)")
    cad.add_argument("--bodenabstand", type=float, default=None,
                     help="tiefster Punkt ueber der Strasse in mm fuer die "
                          "Simulation (Standard: simulation.bodenabstand_mm; "
                          "-1 = Nase im Ursprung lassen, wie fuer das CAD)")

    stc = sub.add_parser("starccm",
                         help="einen Kandidatenordner durch Star-CCM+ schicken")
    stc.add_argument("ordner", help="Kandidatenordner mit geometrie.step")

    nr = sub.add_parser("nachrechnen",
                        help="eine Variante noch einmal rechnen und die .sim aufheben")
    nr.add_argument("ordner", help="Variantenordner (OPT_G..., kandidat_NN)")
    nr.add_argument("--ziel", default="", help="Oberordner (Vorgabe: FSE_Testlauf/Nachrechnen)")
    nr.add_argument("--warten", action="store_true", help="am Ende auf Enter warten (eigenes Fenster)")

    swp = sub.add_parser("sweep",
                         help="Kandidatenordner nachtraeglich mit Anstellwinkel-Sweep versehen")
    swp.add_argument("ordner", help="Kandidatenordner mit Uebersicht und Punktdateien")
    swp.add_argument("--winkel", nargs="+", type=float, default=None, metavar="GRAD",
                     help="z.B. --winkel -2 -1 0 1 2 (0 muss dabei sein)")
    swp.add_argument("--auswerten", action="store_true",
                     help="nach der Rechnung: repraesentativen Winkel waehlen, sweep.csv zeigen")
    swp.add_argument("--hoehe", choices=("nase", "tiefster_punkt"), default="nase",
                     help="reine Drehung um die Nase (Vorgabe) oder tiefster Punkt je Winkel "
                          "wieder auf dem Bodenabstand")
    swp.add_argument("--auftrieb", action="store_true",
                     help="Auftriebsfluegel (sonst Abtrieb)")

    geo = sub.add_parser("geometrie",
                         help="STEP aus den Uebergabedateien bauen, ohne CAD")
    geo.add_argument("ordner", help="Ordner mit Punktdatei und Uebersicht")
    geo.add_argument("--ziel", default="",
                     help="Zieldatei (Standard: geometrie.step im selben Ordner)")
    geo.add_argument("--ohne-abgleich", action="store_true", dest="ohne_abgleich",
                     help="danach nicht nachmessen")

    abg = sub.add_parser("abgleich",
                         help="STEP aus dem CAD gegen die Vorgabe nachmessen")
    abg.add_argument("ordner", help="Ordner mit profil_N.txt und parameter.txt")
    abg.add_argument("--step", default="",
                     help="STEP-Datei (Standard: geometrie.step im selben Ordner)")
    abg.add_argument("--toleranz", type=float, default=0.20,
                     help="erlaubte Abweichung der Kontur in mm")
    abg.add_argument("--schnitt", type=float, default=None,
                     help="z-Ebene des Schnitts in mm (Standard: halbe Spannweite)")

    sch = sub.add_parser("schleife", help="Optimierungsschleife mit externer Bewertung")
    sch.add_argument("schritt", choices=["start", "weiter", "status", "bericht"])
    sch.add_argument("--ordner", default="outputs/schleife", help="Ordner des Laufs")
    sch.add_argument("--elemente", type=int, default=0, help="Anzahl Elemente")
    sch.add_argument("--slats", type=int, default=0, help="davon Slats")
    sch.add_argument("--population", type=int, default=24, help="Kandidaten je Generation")
    sch.add_argument("--generationen", type=int, default=40, help="hoechstens so viele")
    sch.add_argument("--sweep", nargs="+", type=float, default=None, metavar="GRAD",
                     help="Anstellwinkel-Sweep: jeden Kandidaten bei diesen Winkeln "
                          "rechnen (ganzer Fluegel gedreht, + = mehr Abtrieb), z.B. "
                          "--sweep -2 -1 -0.5 0 0.5 1 2. Bewertet wird der Winkel mit "
                          "dem hoechsten Abtrieb. Ohne Angabe: simulation.sweep_winkel")
    sch.add_argument("--zielgroesse", default="abtrieb",
                     help="Schluessel aus ERGEBNIS.txt oder eine Formel "
                          "darueber, z.B. \"abtrieb - 1.5*widerstand\"")
    sch.add_argument("--nebenbedingung", action="append", default=[],
                     dest="nebenbedingungen", metavar="BEDINGUNG",
                     help="harte Grenze, mehrfach angebbar, z.B. "
                          "--nebenbedingung \"widerstand < 0.7\". Wer sie "
                          "reisst, landet hinter jedem, der sie einhaelt")
    sch.add_argument("--zielwert", type=float, default=None,
                     help="Abbruch, sobald die Zielgroesse diesen Wert "
                          "erreicht (ohne Angabe: kein Zielwert)")
    sch.add_argument("--richtung", default="maximieren",
                     choices=["maximieren", "minimieren"])
    sch.add_argument("--bodenabstand", type=float, default=None,
                     help="tiefster Punkt des Fluegels ueber der Strasse in mm "
                          "(Standard: simulation.bodenabstand_mm)")
    sch.add_argument("--punkte", type=int, default=solidworks_punkte(),
                     help="Punkte je Profilseite")
    sch.add_argument("--verteilung", default="kosinus",
                     choices=["kosinus", "gleichmaessig"])
    sch.add_argument("--bauraum-pruefen", action="store_true", dest="bauraum_pruefen",
                     help="Kandidaten ausserhalb des Bauraums aussortieren (Standard)")
    sch.add_argument("--ohne-bauraum", action="store_false", dest="bauraum_pruefen",
                     help="Bauraum NICHT pruefen")
    sch.set_defaults(bauraum_pruefen=True)
    sch.add_argument("--stroemungsfilter", action="store_true",
                     dest="stroemungsfilter",
                     help="das Panelverfahren aussichtslose Kandidaten "
                          "aussortieren lassen (standardmaessig aus - bewertet "
                          "wird mit CFD)")
    sch.add_argument("--seed", type=int, default=0, help="Zufallszahl")
    sch.add_argument("--neu", action="store_true",
                     help="vorhandenen Lauf im Ordner ueberschreiben")
    # Die Grenzen der Suche. Ohne Angabe gelten die Vorgaben aus
    # Laufkonfiguration - die sind bewusst weit. Eng setzt man sie fuer
    # einen gezielten Nachlauf um einen gefundenen Entwurf herum.
    for name, hilfe in (
        ("sehne-min", "Sehne des Hauptelements, kleinster Wert in mm"),
        ("sehne-max", "Sehne des Hauptelements, groesster Wert in mm"),
        ("verhaeltnis-min", "Folgeelemente, kleinster Anteil in %% vom Main"),
        ("verhaeltnis-max", "Folgeelemente, groesster Anteil in %%"),
        ("winkel-min", "kleinster Anstellwinkel in Grad"),
        ("winkel-max", "groesster Anstellwinkel in Grad"),
        ("overlap-min", "kleinster Overlap in mm"),
        ("overlap-max", "groesster Overlap in mm"),
        ("spalt-min", "kleinster Slot Gap in mm"),
        ("spalt-max", "groesster Slot Gap in mm"),
    ):
        sch.add_argument(f"--{name}", type=float, default=None,
                         dest=name.replace("-", "_"), help=hilfe)

    sch.add_argument("--stillstand", type=int, default=10,
                     help="Abbruch, wenn sich der Beste so viele Generationen "
                          "lang kaum verbessert (0 schaltet es ab)")
    sch.add_argument("--stillstand-schwelle", type=float, default=0.005,
                     dest="stillstand_schwelle",
                     help="was als Verbesserung zaehlt, als Anteil (0.005 = 0,5 %%)")
    sch.add_argument("--bericht-ordner", default="", dest="bericht_ordner",
                     help="Zielordner fuer 'schleife bericht' "
                          "(Standard: <lauf>/abschluss)")

    opt = sub.add_parser("optimieren", help="genetischer Algorithmus")
    opt.add_argument("--elemente", type=int, default=0, help="Anzahl Elemente")
    opt.add_argument("--slats", type=int, default=0, help="davon Slats")
    opt.add_argument("--population", type=int, default=60, help="Kandidaten je Generation")
    opt.add_argument("--generationen", type=int, default=80, help="hoechstens so viele")
    opt.add_argument("--rueckgewinn", type=float, default=0.88,
                     help="hoechster zulaessiger Druckrueckgewinn (Ablosegrenze)")
    opt.add_argument("--empfindlichkeit", type=float, default=1.0,
                     help="wie stark Schwankung ueber die Fahrhoehen abgewertet wird")
    opt.add_argument("--fahrhoehen", default="",
                     help="Abweichungen von der Nennlage in mm, z.B. -20,0,20")
    opt.add_argument("--auswahl", type=int, default=5, help="Groesse der Auswahlliste")
    opt.add_argument("--spannweite", type=float, default=0.0,
                     help="mm; groesser null exportiert auch die Flaechen")
    opt.add_argument("--seed", type=int, default=0, help="Zufallszahl fuer Wiederholbarkeit")
    opt.add_argument("--ordner", default="", help="Zielordner (Standard: outputs/optimierung)")
    sub.add_parser("alles", help="aufbereiten + lernen + auswerten")

    gen = sub.add_parser("erzeugen", help="Neue Profile erzeugen und als .dat speichern")
    gen.add_argument("--anzahl", type=int, default=5, help="Anzahl zufaelliger Profile")
    gen.add_argument("--name", default="profil", help="Namensstamm der Dateien")
    gen.add_argument("--seed", type=int, default=0, help="Zufallszahl fuer Wiederholbarkeit")
    gen.add_argument(
        "--parameter",
        nargs="+",
        metavar="WERT",
        help=(
            "Konkrete Parameterwerte statt Zufall, z.B. --parameter 0.5 -0.2 0.1. "
            "Bei 13 Werten ist der letzte die Hinterkantendicke."
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    config_path = Path(args.config)
    try:
        cfg = config_module.load(config_path if config_path.exists() else None, root=Path.cwd())
    except (FileNotFoundError, ValueError) as exc:
        print(f"Fehler in der Konfiguration: {exc}", file=sys.stderr)
        return 2

    try:
        if args.befehl == "aufbereiten":
            cmd_aufbereiten(cfg)
        elif args.befehl == "lernen":
            cmd_lernen(cfg)
        elif args.befehl == "auswerten":
            cmd_auswerten(cfg)
        elif args.befehl == "erzeugen":
            cmd_erzeugen(cfg, args)
        elif args.befehl == "ansehen":
            cmd_ansehen(cfg)
        elif args.befehl == "studie":
            cmd_studie(cfg, args)
        elif args.befehl == "stroemung":
            cmd_stroemung(cfg, args)
        elif args.befehl == "exportieren":
            cmd_exportieren(cfg, args)
        elif args.befehl == "cad":
            cmd_cad(cfg, args)
        elif args.befehl == "geometrie":
            return cmd_geometrie(cfg, args)
        elif args.befehl == "starccm":
            return cmd_starccm(cfg, args)
        elif args.befehl == "nachrechnen":
            return cmd_nachrechnen(cfg, args)
        elif args.befehl == "sweep":
            return cmd_sweep(cfg, args)
        elif args.befehl == "abgleich":
            return cmd_abgleich(cfg, args)
        elif args.befehl == "schleife":
            cmd_schleife(cfg, args)
        elif args.befehl == "optimieren":
            cmd_optimieren(cfg, args)
        elif args.befehl == "info":
            cmd_info(cfg)
        elif args.befehl == "alles":
            cmd_aufbereiten(cfg)
            cmd_lernen(cfg)
            cmd_auswerten(cfg)
    except FileExistsError as exc:
        print(f"\n{exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"\nDatei fehlt: {exc}", file=sys.stderr)
        print("Tipp: zuerst 'aufbereiten', dann 'lernen' ausfuehren.", file=sys.stderr)
        return 1

    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
