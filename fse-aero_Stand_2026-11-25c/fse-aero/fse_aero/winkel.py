"""
Welcher Anstellwinkel zaehlt fuer eine Variante? (Phi, 14.11.2026)

Jede Variante wird bei mehreren Winkeln gerechnet (Sweep). Bewertet wird
sie bei EINEM Punkt, und den waehlt diese Datei nach Phis Regel:

  1. Ein Winkel ist zulaessig, wenn sein Abtrieb mindestens den Ziel-Abtrieb
     erreicht.
  2. Unter den zulaessigen zaehlt der mit dem kleinsten Widerstand.
  3. Zwischen zwei gerechneten Winkeln wird geradlinig interpoliert - liegt
     das Ziel zwischen -1 und 0 Grad, zaehlt der Widerstand genau dort, wo
     das Ziel erreicht wird, nicht der volle Widerstand bei 0 Grad.
  4. Sicherheitsabstand zur Abloesung (Laurenz/Phi): Faellt der Abtrieb
     oberhalb eines Winkels wieder ab, ist dort die Abloesegrenze. Nutzbar
     ist nur, was mindestens 1,5 Grad darunter liegt.
  5. Unruhige Winkel (Stroemung kommt nicht zur Ruhe) sind nicht nutzbar.
  6. Erreicht kein nutzbarer Winkel das Ziel, zaehlt der nutzbare Punkt mit
     dem meisten Abtrieb; der Abstand zum Ziel (bezogen auf das Ziel) geht
     als Verstoss in die Rangfolge (zulaessig schlaegt immer unzulaessig).

Dazu eine Randwarnung: Liegt der gewaehlte Punkt am Rand des gerechneten
Bereichs, haette ein Winkel ausserhalb vielleicht besser gepasst.

Alles hier ist reine Rechnung auf einer Liste von Winkeln - ohne Dateien.
Die Anbindung an ERGEBNIS.txt steht in schleife.sweep_auswerten.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Sicherheitsabstand zur Abloesegrenze in Grad (Laurenz/Phi, 2D-Sim-Gespraeche).
ABLOESE_ABSTAND_GRAD = 1.5

# Diese Werte werden zwischen zwei Winkeln geradlinig interpoliert ...
_LINEAR = ("winkel_grad", "abtrieb", "widerstand", "cl", "cd",
           "tiefster_punkt_mm", "nase_ueber_strasse_mm")
# ... diese nimmt man vorsichtshalber vom schlechteren Nachbarn.
_GROESSER_SCHLECHTER = ("cl_streuung", "cd_streuung", "yplus_max", "rueckstroemung")
_KLEINER_SCHLECHTER = ("cp_min",)
# Zuschlag zum Verstoss, wenn kein Winkel nutzbar ist (siehe waehlen)
UNNUTZBAR_STRAFE = 1.0
_JA_NEIN = ("stationaer", "konvergiert", "unruhe_nutzbar")
# V4: Unruhe-Klassen vom besten zum schlechtesten (zwischen zwei Winkeln zaehlt die schlechtere)
_KLASSEN = ("ruhig", "periodisch", "driftend")


@dataclass
class Wahl:
    """Was die Winkelwahl herausgefunden hat."""
    punkt: dict                      # Werte am gewaehlten Punkt (ggf. interpoliert)
    zulaessig: bool                  # erreicht er den Ziel-Abtrieb?
    abtrieb_nutzbar: float           # meister Abtrieb im nutzbaren Bereich
    verstoss: float                  # (Ziel - abtrieb_nutzbar) / Ziel, sonst 0; +1 ohne nutzbaren Winkel
    interpoliert: bool               # liegt der Punkt zwischen zwei Winkeln?
    abloese_winkel: float | None     # Winkel mit dem meisten Abtrieb, wenn danach Abfall
    grenze_winkel: float | None      # hoechster nutzbarer Winkel (Abloesung - Abstand)
    hinweise: list[str] = field(default_factory=list)


def _zahl(k: dict, name: str) -> float | None:
    try:
        return float(k[name])
    except (KeyError, TypeError, ValueError):
        return None


def ruhig(k: dict, schwankung_max: float | None) -> bool:
    """Kommt die Stroemung bei diesem Winkel zur Ruhe?

    Seit 23.11.2026 (V4): Hat unruhe.py den Winkel eingeteilt, gilt dessen
    Urteil - ruhig oder gleichmaessig periodisch (Mittel ueber ganze
    Schwingungen) ist nutzbar, driftend nicht."""
    urteil = str(k.get("unruhe_nutzbar", "")).lower()
    if urteil in ("ja", "nein"):
        return urteil == "ja"
    if str(k.get("stationaer", "")).lower() == "nein":
        return False
    if schwankung_max is None:
        return True
    for name in ("cl_streuung", "cd_streuung"):
        s = _zahl(k, name)
        if s is not None and s > float(schwankung_max):
            return False
    return True


def zwischen(a: dict, b: dict, t: float) -> dict:
    """Ein Punkt zwischen den Winkeln a (t = 0) und b (t = 1)."""
    if t <= 1e-12:
        return dict(a)
    if t >= 1 - 1e-12:
        return dict(b)
    p = {"status": "ok"}
    for name in _LINEAR:
        x, y = _zahl(a, name), _zahl(b, name)
        if x is not None and y is not None:
            p[name] = x + t * (y - x)
    for name in _GROESSER_SCHLECHTER + _KLEINER_SCHLECHTER:
        x, y = _zahl(a, name), _zahl(b, name)
        werte = [v for v in (x, y) if v is not None]
        if werte:
            p[name] = max(werte) if name in _GROESSER_SCHLECHTER else min(werte)
    for name in _JA_NEIN:
        if name in a or name in b:
            p[name] = "nein" if "nein" in (str(a.get(name, "")).lower(),
                                         str(b.get(name, "")).lower()) else "ja"
    ka, kb = str(a.get("unruhe", "")).lower(), str(b.get("unruhe", "")).lower()
    if ka in _KLASSEN or kb in _KLASSEN:
        p["unruhe"] = max((k for k in (ka, kb) if k in _KLASSEN), key=_KLASSEN.index)
    # Die Nummer der naeheren gerechneten Konfiguration (fuer Bilder usw.)
    p["nummer"] = a.get("nummer") if t < 0.5 else b.get("nummer")
    return p


def waehlen(konfigurationen: list[dict], ziel_abtrieb: float | None,
            abloese_abstand_grad: float = ABLOESE_ABSTAND_GRAD,
            schwankung_max: float | None = None) -> Wahl | None:
    """Den zaehlenden Punkt nach Phis Regel waehlen.

    konfigurationen: je Winkel ein dict mit winkel_grad, status, abtrieb,
    widerstand (und was das Makro sonst liefert). Nur status ok zaehlt.
    None, wenn kein Winkel gelungen ist.

    ziel_abtrieb None (Pareto-Lauf, V3, Entscheidung Marco 23.11.2026): kein
    Ziel - es zaehlt der nutzbare Winkel mit dem meisten Abtrieb (ruhig,
    1,5 Grad Abstand zur Abloesung). Zulaessig ist jeder Entwurf mit einem
    nutzbaren Winkel; ohne nutzbaren Winkel ist der Verstoss 1.
    """
    gelungen = sorted((k for k in konfigurationen
                       if str(k.get("status", "")).lower() == "ok"
                       and _zahl(k, "winkel_grad") is not None
                       and _zahl(k, "abtrieb") is not None
                       and _zahl(k, "widerstand") is not None),
                      key=lambda k: float(k["winkel_grad"]))
    if not gelungen:
        return None
    hinweise: list[str] = []
    ziel = None if ziel_abtrieb is None else float(ziel_abtrieb)

    # 4. Abloesegrenze: der Winkel mit dem meisten Abtrieb - aber nur, wenn
    # danach noch ein gerechneter Winkel mit weniger Abtrieb kommt. Sonst
    # liegt die Abloesung ausserhalb des Bereichs und laesst sich nicht pruefen.
    spitze = max(range(len(gelungen)), key=lambda i: float(gelungen[i]["abtrieb"]))
    abloese = grenze = None
    if spitze < len(gelungen) - 1:
        abloese = float(gelungen[spitze]["winkel_grad"])
        grenze = abloese - float(abloese_abstand_grad)
        hinweise.append(f"Abtrieb faellt oberhalb {abloese:+g} Grad ab - nutzbar bis "
                        f"{grenze:+g} Grad ({abloese_abstand_grad:g} Grad Abstand)")
    else:
        hinweise.append("Abloesegrenze liegt nicht im gerechneten Bereich "
                        "(Abtrieb steigt bis zum groessten Winkel)")

    # 5. Nur ruhige Winkel bilden die Kurve.
    kurve = [k for k in gelungen if ruhig(k, schwankung_max)]
    unruhig = [float(k["winkel_grad"]) for k in gelungen if not ruhig(k, schwankung_max)]
    if unruhig:
        hinweise.append("unruhig, nicht genutzt: "
                        + ", ".join(f"{w:+g}" for w in unruhig) + " Grad")
    periodisch = [float(k["winkel_grad"]) for k in kurve
                  if str(k.get("unruhe", "")).lower() == "periodisch"]
    if periodisch:
        hinweise.append("periodisch, Mittel ueber ganze Schwingungen genutzt: "
                        + ", ".join(f"{w:+g}" for w in periodisch) + " Grad")
    if grenze is not None:
        # Die Kurve am Sicherheitsabstand abschneiden (dort interpolieren).
        geschnitten = []
        for a, b in zip(kurve, kurve[1:] + [None]):
            wa = float(a["winkel_grad"])
            if wa <= grenze + 1e-9:
                geschnitten.append(a)
                if b is not None and float(b["winkel_grad"]) > grenze + 1e-9:
                    wb = float(b["winkel_grad"])
                    if grenze - wa > 1e-9:
                        geschnitten.append(zwischen(a, b, (grenze - wa) / (wb - wa)))
        kurve = geschnitten
    if not kurve:
        # Nichts nutzbar (alles unruhig oder oberhalb der Grenze): der
        # unterste gelungene Winkel, als unzulaessig.
        p = dict(gelungen[0])
        hinweise.append("kein Winkel nutzbar - der kleinste gelungene zaehlt, als unzulaessig")
        nutzbar = float(p["abtrieb"])
        # 22.11.2026 (Lauf v5): Der Verstoss bekommt +1, damit ein Entwurf ohne
        # nutzbaren Winkel IMMER hinter jedem Entwurf mit nutzbarem Winkel landet
        # und nie als zulaessig gilt - auch wenn sein unruhiger Abtrieb das Ziel
        # erreicht. Untereinander zaehlt weiter der Abstand zum Ziel.
        abstand = 0.0 if ziel is None else max(0.0, (ziel - nutzbar) / max(abs(ziel), 1e-9))
        return Wahl(p, False, nutzbar, UNNUTZBAR_STRAFE + abstand,
                    False, abloese, grenze, hinweise)

    if ziel is None:
        # Pareto (V3): der nutzbare Punkt mit dem meisten Abtrieb zaehlt.
        bester = max(kurve, key=lambda k: float(k["abtrieb"]))
        return _wahl_ende(bester, True, float(bester["abtrieb"]), 0.0, gelungen,
                          abloese, grenze, hinweise, ziel)

    # Kandidaten fuer den Bestpunkt: gerechnete (oder abgeschnittene) Punkte
    # der Kurve und die Stellen, an denen der Abtrieb das Ziel kreuzt. Weil
    # die Kurve stueckweise gerade ist, liegt das Minimum des Widerstands
    # immer an einer dieser Stellen.
    stellen = [dict(k) for k in kurve]
    for a, b in zip(kurve, kurve[1:]):
        fa, fb = float(a["abtrieb"]), float(b["abtrieb"])
        if (fa - ziel) * (fb - ziel) < 0:
            stellen.append(zwischen(a, b, (ziel - fa) / (fb - fa)))

    zulaessige = [p for p in stellen if float(p["abtrieb"]) >= ziel - 1e-9]
    nutzbar = max(float(k["abtrieb"]) for k in kurve)
    if zulaessige:
        bester = min(zulaessige, key=lambda p: (float(p["widerstand"]), float(p["winkel_grad"])))
        zulaessig, verstoss = True, 0.0
    else:
        bester = max(kurve, key=lambda k: float(k["abtrieb"]))
        zulaessig = False
        verstoss = (ziel - nutzbar) / max(abs(ziel), 1e-9)
        hinweise.append(f"Ziel-Abtrieb {ziel:g} nicht erreicht (hoechstens {nutzbar:.4g})")
    return _wahl_ende(bester, zulaessig, nutzbar, verstoss, gelungen, abloese, grenze,
                      hinweise, ziel)


def _wahl_ende(bester: dict, zulaessig: bool, nutzbar: float, verstoss: float,
               gelungen: list[dict], abloese, grenze, hinweise: list[str],
               ziel: float | None) -> Wahl:
    w = float(bester["winkel_grad"])
    interpoliert = not any(abs(w - float(k["winkel_grad"])) < 1e-9 for k in gelungen)
    # Randwarnung
    w_min, w_max = float(gelungen[0]["winkel_grad"]), float(gelungen[-1]["winkel_grad"])
    if zulaessig and ziel is not None and abs(w - w_min) < 1e-9:
        hinweise.append(f"RAND: schon der kleinste Winkel ({w_min:+g} Grad) erreicht das Ziel - "
                        "ein noch kleinerer haette vielleicht weniger Widerstand")
    elif abs(w - w_max) < 1e-9 or (grenze is not None and abs(w - grenze) < 1e-9):
        wo = "an der Abloesegrenze" if grenze is not None and abs(w - grenze) < 1e-9 \
            else f"am groessten Winkel ({w_max:+g} Grad)"
        hinweise.append(f"RAND: gewaehlter Punkt liegt {wo}")
    return Wahl(bester, zulaessig, nutzbar, verstoss, interpoliert, abloese, grenze, hinweise)
