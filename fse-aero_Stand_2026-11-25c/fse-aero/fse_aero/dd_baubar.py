"""
Baubarkeit fuer Phis Optimierer (DD-Framework) - seit 18.11.2026.

Problem aus dem ersten DD-Lauf (17.11.2026): Von 8 zufaelligen Startfluegeln
war nur einer baubar (zu lang, Schlitz verengt sich nicht, Spalt zu klein).
Der Optimierer hatte damit kaum etwas, woraus er lernen konnte, und die
Kinder waren meist wieder nicht baubar - jede Bewertung verschenkt.

Entscheidung Marco (18.11.2026):

  1. Erste Generation: so lange neu ziehen, bis die Population voll mit
     baubaren Entwuerfen ist (keine Reparatur).
  2. Kinder: nicht wegwerfen, sondern verschieben, bis sie passen:
       a) zu lang / zu hoch -> ALLE Sehnen gemeinsam kuerzen (die Flaps
          haengen in % am Main, Overlap und Spalt werden mitgekuerzt).
          Die Proportionen bleiben, der Fluegel wird nur kleiner.
       b) Spalt / Schlitz falsch -> Overlap und Spalt verschieben.
       Profilform (Modes) und Winkel bleiben, wie der Optimierer sie wollte.
  3. Nach einer festen Zahl Versuche: neu ziehen - damit nichts haengt.

Phis Framework ruft das ueber dd_framework/.../dd_baubarkeit.py auf
(DD-Erweiterung). Die Pruefung ist dieselbe wie in der Werkstatt
(werkstatt.geometrie_verstoss) - was hier baubar ist, rechnet die
Werkstatt auch.

Die Zahlen, die Phis Framework kennt, sind nur die FREIEN Gene (in der
Reihenfolge von config.json). Die festen (Main-Winkel, Main-Overlap/-Spalt)
kommen aus dem Startdesign in aufbau.json.

Seit 23.11.2026:
  - V1 Mindestlaenge: Zu kurze Entwuerfe werden genauso gestreckt, wie zu
    lange gekuerzt werden (alle Sehnen, Overlap und Spalt mit demselben
    Faktor). Auch beim Ziehen der Startgeneration wird ein zu kurzer
    Zufallsentwurf erst gestreckt, bevor er verworfen wird - sonst waere
    nur noch ein winziger Teil der Zufallsentwuerfe baubar.
  - Zusatzgene (V8 Gurney): Parameter, deren Name mit "Gurney_" beginnt,
    gehoeren nicht zum Erbgut der Elemente. Sie laufen hier unveraendert
    mit (nur auf ihre Grenzen gesetzt); die Werkstatt liest sie selbst.
  Alle Vektoren x, die hinein- und hinausgehen, sind in der Reihenfolge von
  config.json (f_unten/f_oben = deren Grenzen); intern wird mit dem ganzen
  Erbgut (genom) gerechnet.

Seit 24.11.2026 (V13, Entscheidung Marco):
  - Literatur-Startentwuerfe: Ein paar Plaetze der ersten Generation (Schalter
    literatur_starts, Vorgabe 2, hoechstens ein Viertel der Population)
    bekommen die Lage der Flaps (Spalt, Overlap, relativer Winkel) aus dem
    Motorsport mit Bodeneffekt (LITERATUR_LAGEN). Profilform und Sehnen sind
    zufaellig wie bei den anderen. Luftfahrtwerte bewusst nicht (andere
    Reynoldszahl, kein Boden - Marco 24.11.). Grund: Unser Rechenbudget ist
    rund zehnmal kleiner als in der Literatur; ein Start im bekannten guten
    Bereich spart Generationen. Nur wenige, damit die Vielfalt bleibt
    (vielfalt.py zeigt, ob sie alles uebernehmen).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import optimize, parametrization, schleife, werkstatt

# Versuche je Kind, bevor neu gezogen wird
REPARATUR_RUNDEN = 6
# Versuche beim Neuziehen eines einzelnen baubaren Entwurfs
NEUZIEHEN_MAX = 2000   # mit Slat ist nur ~1 % der Zufallsentwuerfe baubar (19.11.2026; vorher 400)
# Sicherheit beim Kuerzen: 1 % kuerzer als noetig
KUERZEN_RESERVE = 0.99
# Sicherheit beim Strecken (V1): 1 % laenger als noetig
STRECKEN_RESERVE = 1.01
# Parameter ausserhalb des Element-Erbguts (V8, 23.11.2026)
ZUSATZ_PRAEFIXE = ("Gurney_", "Form_")     # Form_Nr: V7 Stufe 2


# V13 (24.11.2026): Lage der Flaps aus der Motorsport-Literatur, je Schlitz
# gleich. Spalt und Overlap als Anteil der Gesamtlaenge des Fluegels (die
# Quellen beziehen sie auf die Gesamtsehne), Winkel relativ zum Element davor.
LITERATUR_LAGEN = (
    {"name": "Literatur: Bodeneffekt (Zhang & Zerihan 2003)",
     # Doppelfluegel am Rollband: bester Spalt 3,2 % c, Overlap 2,4 % c
     # (c = 380 mm). Einen relativen Klappenwinkel nennt die Quelle nicht -
     # 10 Grad sind eigene Wahl aus dem F1-Optimum (2,4-13,7 Grad).
     "spalt": 0.032, "overlap": 0.024, "winkel": 10.0},
    {"name": "Literatur: F1 2D (Granados-Ortiz 2023)",
     # 5-Element-F1-Frontfluegel, 575 mm: Spalt 7,6-11,9 mm (Mitte 9,8),
     # Overlap ~12 mm, relative Winkel 2,4-13,7 Grad (Mitte ~8).
     "spalt": 9.8 / 575.0, "overlap": 12.0 / 575.0, "winkel": 8.0},
)
LITERATUR_VERSUCHE = 400     # Zufallsgrundlagen je Literatur-Entwurf


def anzahl_literatur(gewuenscht: int, population: int) -> int:
    """Wie viele Literatur-Startentwuerfe: hoechstens ein Viertel der Population
    (mindestens einer, wenn gewuenscht und Platz neben dem Startdesign ist)."""
    gewuenscht, population = max(0, int(gewuenscht or 0)), int(population)
    if gewuenscht == 0 or population < 3:
        return 0
    return min(gewuenscht, max(1, population // 4), population - 2)


def ist_zusatzgen(name: str) -> bool:
    return str(name).startswith(ZUSATZ_PRAEFIXE)


@dataclass
class Bericht:
    """Was mit einem Entwurf passiert ist."""
    art: str                    # "baubar", "repariert", "neu_gezogen", "aufgegeben"
    vorher: float = 0.0         # Verstoss vorher
    schritte: list[str] = field(default_factory=list)


class Baubarkeit:
    """Prueft und repariert Entwuerfe im Zahlenraum von Phis Framework."""

    def __init__(self, aufbau_datei: Path, freie_namen: list[str] | None = None,
                 startgeneration_lesen: bool = True):
        aufbau = json.loads(Path(aufbau_datei).read_text(encoding="utf-8"))
        self.lk = schleife.Laufkonfiguration(**aufbau["konfiguration"])
        self.dna = parametrization.ProfileDNA.load(Path(aufbau["dna"]))
        self.main = int(aufbau["hauptelement"])
        self.erbgut = optimize.Erbgut(dna=self.dna, space=self.lk.bauraum(),
                                      anzahl=self.lk.elemente, main_index=self.main,
                                      grenzen=self.lk.grenzen(),
                                      inverted=self.lk.abtriebsrichtung,
                                      namen=tuple(aufbau["namen_elemente"]))
        self.gen_namen = list(aufbau["gen_namen"])
        self.start = np.array(aufbau["startdesign"], dtype=float)
        # V7 Stufe 2: eingefrorene Formen, Form_Nr waehlt die Grundlage
        self.formen = [np.array(f["erbgut"], dtype=float)
                       for f in (aufbau.get("stufe2") or {}).get("formen", [])]
        unten, oben = self.erbgut.bereiche()
        if freie_namen is None:
            freie_namen = [n for n, u, o in zip(self.gen_namen, unten, oben) if o - u > 1e-12]
        index = {n: i for i, n in enumerate(self.gen_namen)}
        fremd = [n for n in freie_namen if n not in index and not ist_zusatzgen(n)]
        if fremd:
            raise ValueError("Unbekannte Parameter: " + ", ".join(fremd))
        self.namen_x = list(freie_namen)
        self.i_form = next((i for i, n in enumerate(freie_namen) if n == "Form_Nr"), None)
        # Stellen im Vektor x: Gene des Erbguts und Zusatzgene (V8)
        self.pos_gen = np.array([i for i, n in enumerate(freie_namen) if n in index], dtype=int)
        self.pos_zusatz = np.array([i for i, n in enumerate(freie_namen) if n not in index],
                                   dtype=int)
        self.frei = np.array([index[freie_namen[i]] for i in self.pos_gen], dtype=int)
        self.unten, self.oben = unten, oben
        # die Grenzen, die Phis Framework kennt (aus config.json), gelten -
        # g_* fuer die Gene des Erbguts, f_* fuer den ganzen Vektor x
        self.g_unten, self.g_oben = unten[self.frei].copy(), oben[self.frei].copy()
        zusatz = {z["name"]: z for z in aufbau.get("zusatzgene", [])}
        self.zusatz_start = np.zeros(len(self.pos_zusatz))
        self.f_unten = np.zeros(len(freie_namen))
        self.f_oben = np.zeros(len(freie_namen))
        self.f_unten[self.pos_gen], self.f_oben[self.pos_gen] = self.g_unten, self.g_oben
        for k, i in enumerate(self.pos_zusatz):
            z = zusatz.get(freie_namen[i], {})
            self.f_unten[i] = float(z.get("minimum", 0.0))
            self.f_oben[i] = float(z.get("maximum", 1.0))
            self.zusatz_start[k] = float(z.get("start_value", self.f_unten[i]))

        # Im AeroTool vorbereitete erste Generation (19.11.2026): startgeneration.json
        # neben aufbau.json - Werte je Entwurf in der Reihenfolge von "parameter".
        self.vorgabe: list[np.ndarray] = []
        datei = Path(aufbau_datei).parent / "startgeneration.json"
        if startgeneration_lesen and datei.exists():
            vorgabe = json.loads(datei.read_text(encoding="utf-8"))
            spalte = {n: i for i, n in enumerate(vorgabe["parameter"])}
            fehlen = [n for n in freie_namen if n not in spalte]
            if fehlen:
                raise ValueError("startgeneration.json passt nicht zu config.json "
                                 "(es fehlen " + ", ".join(fehlen[:3]) + " ...)")
            for e in vorgabe["entwuerfe"]:
                self.vorgabe.append(np.array([float(e["werte"][spalte[n]])
                                              for n in freie_namen]))

        n, g = self.dna.n_modes, optimize.GENE_JE_ELEMENT
        self.i_haupt_sehne = self.main * g + n + 1
        self.lage = []            # (Overlap-Index, Spalt-Index) je Folgeelement
        for e in range(self.lk.elemente):
            if e != self.main:
                self.lage.append((e * g + n + 3, e * g + n + 4))

    # ------------------------------------------------------------------
    def grenzen_setzen(self, unten, oben) -> None:
        """Grenzen aus Phis config.json (falls dort enger eingestellt)."""
        self.f_unten = np.asarray(unten, dtype=float).copy()
        self.f_oben = np.asarray(oben, dtype=float).copy()
        self.g_unten = self.f_unten[self.pos_gen].copy()
        self.g_oben = self.f_oben[self.pos_gen].copy()

    def _basis(self, x: np.ndarray | None) -> np.ndarray:
        """Grundlage fuer die festen Gene: Startdesign bzw. (Stufe 2) die Form."""
        if self.formen and self.i_form is not None and x is not None:
            from .stufe2 import form_index
            return self.formen[form_index(np.asarray(x, dtype=float)[self.i_form],
                                          len(self.formen))]
        return self.start

    def genom(self, x: np.ndarray) -> np.ndarray:
        """Ganzes Erbgut aus dem Vektor x (Reihenfolge config.json)."""
        g = self._basis(x).copy()
        g[self.frei] = np.asarray(x, dtype=float)[self.pos_gen]
        return g

    def zahlen(self, genom: np.ndarray, x_alt: np.ndarray | None = None) -> np.ndarray:
        """Vektor x aus dem Erbgut; Zusatzgene aus x_alt (sonst Startwert)."""
        x = np.zeros(len(self.namen_x))
        x[self.pos_gen] = np.clip(genom[self.frei], self.g_unten, self.g_oben)
        if len(self.pos_zusatz):
            werte = (np.asarray(x_alt, dtype=float)[self.pos_zusatz] if x_alt is not None
                     else self.zusatz_start)
            x[self.pos_zusatz] = np.clip(werte, self.f_unten[self.pos_zusatz],
                                         self.f_oben[self.pos_zusatz])
        return x

    def _grenzen_genom(self, x: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        u, o = self.unten.copy(), self.oben.copy()
        u[self.frei], o[self.frei] = self.g_unten, self.g_oben
        fest = np.setdiff1d(np.arange(len(u)), self.frei)
        u[fest] = o[fest] = self._basis(x)[fest]
        return u, o

    def verstoss(self, genom: np.ndarray) -> tuple[float, list[str], list]:
        return werkstatt.geometrie_verstoss(self.dna, genom, self.erbgut, self.lk)

    def pruefen(self, x: np.ndarray) -> float:
        return self.verstoss(self.genom(np.asarray(x, dtype=float)))[0]

    # ------------------------------------------------------------------
    # Reparatur
    # ------------------------------------------------------------------
    def _abmessungen(self, platziert) -> tuple[float, float]:
        punkte = np.vstack([p.contour for p in platziert])
        return float(np.ptp(punkte[:, 0])), float(np.ptp(punkte[:, 1]))

    def _kuerzen(self, genom, platziert, u, o) -> tuple[np.ndarray, str] | None:
        """Alle Sehnen gemeinsam kuerzen, bis Laenge und Hoehe passen -
        oder (V1, 23.11.2026) strecken, bis die Mindestlaenge erreicht ist."""
        if not platziert or not self.lk.bauraum_pruefen:
            return None
        laenge, hoehe = self._abmessungen(platziert)
        space = self.lk.bauraum()
        groesster = min(space.depth_mm / laenge, space.height_mm / hoehe)
        min_laenge = float(getattr(self.lk, "bauraum_min_laenge_mm", 0.0) or 0.0)
        if groesster < 1.0:
            faktor = groesster * KUERZEN_RESERVE
            art = "kuerzen"
        elif min_laenge > 0.0 and laenge < min_laenge - 1e-6:
            faktor = min(min_laenge / laenge * STRECKEN_RESERVE, groesster * KUERZEN_RESERVE)
            if faktor <= 1.0 + 1e-9:
                return None
            art = "strecken"
        else:
            return None
        neu = genom.copy()
        neu[self.i_haupt_sehne] = genom[self.i_haupt_sehne] * faktor
        for i_ov, i_sp in self.lage:      # Lage mitskalieren -> Proportionen bleiben
            neu[i_ov] = genom[i_ov] * faktor
            neu[i_sp] = genom[i_sp] * faktor
        neu = np.clip(neu, u, o)
        return neu, f"Sehnen x{faktor:.3f} {art} ({laenge:.0f} x {hoehe:.0f} mm)"

    def _schlitz_verstoss(self, genom, paar: int) -> float:
        """Verstoss nur am Schlitz Nummer paar (Mindestspalt + Verengung)."""
        from . import wing
        elemente = self.erbgut.zu_elementen(genom)
        if paar >= self.main:          # Flaps haengen nur an ihren Vorgaengern
            elemente = elemente[:paar + 2]
        try:
            platziert = wing.assemble(self.dna, elemente, self.lk.abtriebsrichtung, self.main)
        except (ValueError, np.linalg.LinAlgError):
            return 10.0
        a, b = platziert[paar], platziert[paar + 1]
        v = 0.0
        spalt = wing.slot_gap(a, b)[0]
        if spalt < self.lk.min_spalt_mm - 1e-6:
            v += (self.lk.min_spalt_mm - spalt) / self.lk.min_spalt_mm
        if self.lk.min_verengung > 0.0:
            eintritt, austritt = wing.slot_verengung(a, b)
            soll = self.lk.min_verengung * austritt
            if eintritt < soll:
                v += (soll - eintritt) / soll
        return v

    def _lage_index(self, paar: int) -> tuple[int, int, int]:
        """Element, dessen Overlap/Spalt den Schlitz paar festlegt (+ Indizes)."""
        e = paar if paar < self.main else paar + 1   # Slat vor dem Main, Flap dahinter
        basis = e * optimize.GENE_JE_ELEMENT + self.dna.n_modes
        return e, basis + 3, basis + 4

    def _raster(self, neu, paar, i_ov, i_sp, ov_werte, sp_werte, ov0, sp0, u, o, bester):
        spanne_ov = max(o[i_ov] - u[i_ov], 1e-9)
        spanne_sp = max(o[i_sp] - u[i_sp], 1e-9)
        for ov in np.unique(np.clip(ov_werte, u[i_ov], o[i_ov])):
            for sp in np.unique(np.clip(sp_werte, u[i_sp], o[i_sp])):
                probe = neu.copy()
                probe[i_ov], probe[i_sp] = ov, sp
                v = self._schlitz_verstoss(probe, paar)
                abstand = abs(ov - ov0) / spanne_ov + abs(sp - sp0) / spanne_sp
                if (v, abstand) < (bester[0], bester[1]):
                    bester = (v, abstand, ov, sp)
        return bester

    def _lage_verschieben(self, genom, u, o) -> tuple[np.ndarray, str] | None:
        """Overlap/Spalt je Schlitz so verschieben, dass der Schlitz passt.

        Erst fein in der Naehe dessen, was der Optimierer wollte; reicht das
        nicht, grob ueber den ganzen erlaubten Bereich. Von allen Punkten,
        die den Schlitz baubar machen, gewinnt der naechstgelegene; passt
        keiner, der mit dem kleinsten Verstoss. None, wenn nichts besser wird.
        """
        neu, texte = genom.copy(), []
        for paar in range(self.lk.elemente - 1):
            v0 = self._schlitz_verstoss(neu, paar)
            if v0 == 0.0:
                continue
            e, i_ov, i_sp = self._lage_index(paar)
            if o[i_ov] - u[i_ov] < 1e-12 and o[i_sp] - u[i_sp] < 1e-12:
                continue
            ov0, sp0 = neu[i_ov], neu[i_sp]
            bester = (v0, 0.0, ov0, sp0)
            bester = self._raster(neu, paar, i_ov, i_sp,
                                  ov0 + np.array([-8, -5, -3, -1.5, 0, 1.5, 3, 5, 8]),
                                  sp0 * np.array([0.6, 0.75, 0.9, 1.0, 1.15, 1.35, 1.6]),
                                  ov0, sp0, u, o, bester)
            if bester[0] > 0.0:
                bester = self._raster(neu, paar, i_ov, i_sp,
                                      np.linspace(u[i_ov], o[i_ov], 11),
                                      np.geomspace(max(u[i_sp], 0.5), max(o[i_sp], 0.5), 10),
                                      ov0, sp0, u, o, bester)
            if bester[0] < v0 - 1e-9:
                neu[i_ov], neu[i_sp] = bester[2], bester[3]
                texte.append(f"{self.erbgut.namen[e]}: Overlap {ov0:.1f}->{bester[2]:.1f}, "
                             f"Spalt {sp0:.1f}->{bester[3]:.1f} mm")
        if not texte:
            return None
        return neu, "; ".join(texte)

    def _form_glaetten(self, genom, gruende) -> tuple[np.ndarray, str] | None:
        """Nur wenn ein Profil kein Koerper mehr ist (Ober-/Unterseite kreuzen
        sich): dessen Modes ein kleines Stueck Richtung Startprofil ziehen -
        so wenig wie moeglich. Sonst bleibt die Form unberuehrt."""
        namen = [n for n in self.erbgut.namen
                 if any(g.startswith(n + ":") and "kreuzen sich" in g for g in gruende)]
        if not namen:
            return None
        n_modes = self.dna.n_modes
        for anteil in (0.05, 0.1, 0.2, 0.35, 0.5, 0.75):
            neu = genom.copy()
            for name in namen:
                e = self.erbgut.namen.index(name)
                s = slice(e * optimize.GENE_JE_ELEMENT, e * optimize.GENE_JE_ELEMENT + n_modes)
                neu[s] = (1 - anteil) * genom[s] + anteil * self.start[s]
            _v, g, _p = self.verstoss(neu)
            if not any("kreuzen sich" in x for x in g):
                return neu, f"Form {', '.join(namen)}: {anteil:.0%} Richtung Startprofil"
        return None

    def reparieren(self, x: np.ndarray, rng: np.random.Generator,
                   runden: int = REPARATUR_RUNDEN) -> tuple[np.ndarray, Bericht]:
        """Ein Kind baubar machen. Winkel bleiben, Modes nur bei kaputter Form."""
        x = np.asarray(x, dtype=float)
        u, o = self._grenzen_genom(x)
        genom = np.clip(self.genom(x), u, o)
        v, gruende, platziert = self.verstoss(genom)
        bericht = Bericht(art="baubar", vorher=v)
        if v == 0.0:
            return self.zahlen(genom, x), bericht
        for _ in range(runden):
            schritt = None
            if any("kreuzen sich" in g for g in gruende):
                schritt = self._form_glaetten(genom, gruende)
            elif platziert:
                schritt = (self._kuerzen(genom, platziert, u, o)
                           or self._lage_verschieben(genom, u, o))
            if schritt is None:
                break
            genom, text = schritt
            bericht.schritte.append(text)
            v, gruende, platziert = self.verstoss(genom)
            if v == 0.0:
                bericht.art = "repariert"
                return self.zahlen(genom, x), bericht
        bericht.schritte.append("offen: " + "; ".join(gruende))
        neu = self.ziehen(rng)
        if neu is None:
            bericht.art = "aufgegeben"
            return self.zahlen(genom, x), bericht
        bericht.art = "neu_gezogen"
        return neu, bericht

    # ------------------------------------------------------------------
    # Neu ziehen
    # ------------------------------------------------------------------
    def _baubar_oder_gestreckt(self, x: np.ndarray) -> np.ndarray | None:
        """x, wenn baubar; sonst (nur bei Mindestlaenge) einmal gestreckt bzw.
        gekuerzt und dann baubar - sonst None. Fuer das Ziehen von Entwuerfen."""
        u, o = self._grenzen_genom(x)
        genom = np.clip(self.genom(x), u, o)
        v, _g, platziert = self.verstoss(genom)
        if v == 0.0:
            return self.zahlen(genom, x)
        if not platziert or not (getattr(self.lk, "bauraum_min_laenge_mm", 0.0) or 0.0) > 0.0:
            return None
        schritt = self._kuerzen(genom, platziert, u, o)
        if schritt is None:
            return None
        if self.verstoss(schritt[0])[0] == 0.0:
            return self.zahlen(schritt[0], x)
        return None

    def literatur_lage(self, genom: np.ndarray, vorlage: dict, laenge_mm: float) -> np.ndarray:
        """Spalt, Overlap und Winkel jedes Flaps nach der Vorlage setzen (V13).
        Slats bleiben, wie sie sind; die Grenzen des Laufs gelten."""
        neu = genom.copy()
        n, g = self.dna.n_modes, optimize.GENE_JE_ELEMENT
        absolut = self.erbgut.absolute_winkel(genom)
        for e in range(self.main + 1, self.lk.elemente):
            basis = e * g + n
            winkel = float(vorlage["winkel"])
            if not self.erbgut.grenzen.winkel_relativ:
                absolut[e] = absolut[e - 1] + winkel
                winkel = absolut[e]
            neu[basis + 2] = winkel
            neu[basis + 3] = float(vorlage["overlap"]) * laenge_mm
            neu[basis + 4] = float(vorlage["spalt"]) * laenge_mm
        return neu

    def literatur(self, nummer: int, rng: np.random.Generator,
                  versuche: int = LITERATUR_VERSUCHE) -> tuple[np.ndarray | None, str]:
        """Ein baubarer Startentwurf mit der Lage von LITERATUR_LAGEN[nummer]
        (reihum). Form und Sehnen zufaellig. Rueckgabe (x oder None, Name)."""
        vorlage = LITERATUR_LAGEN[int(nummer) % len(LITERATUR_LAGEN)]
        if self.lk.elemente - 1 <= self.main:
            return None, vorlage["name"]           # keine Flaps
        for _ in range(versuche):
            x = rng.uniform(self.f_unten, self.f_oben)
            u, o = self._grenzen_genom(x)
            genom = np.clip(self.genom(x), u, o)
            _v, _g, platziert = self.verstoss(genom)
            # Lage setzen, pruefen; ist er zu lang/kurz: alles skalieren und die
            # Lage auf die neue Laenge NEU setzen (Skalieren wuerde sie sonst
            # mitschrumpfen - die Literaturwerte gelten fuer die fertige Laenge)
            for _ in range(4):
                if not platziert:
                    break
                for _ in range(2):        # die neue Lage aendert die Laenge ein wenig
                    laenge = self._abmessungen(platziert)[0]
                    genom = np.clip(self.literatur_lage(genom, vorlage, laenge), u, o)
                    v, _g, platziert = self.verstoss(genom)
                    if not platziert:
                        break
                if v == 0.0:
                    return self.zahlen(genom, x), vorlage["name"]
                schritt = self._kuerzen(genom, platziert, u, o) if platziert else None
                if schritt is None:
                    break
                genom = schritt[0]
                _v, _g, platziert = self.verstoss(genom)
        return None, vorlage["name"]

    def ziehen(self, rng: np.random.Generator, versuche: int = NEUZIEHEN_MAX) -> np.ndarray | None:
        """Ein zufaelliger baubarer Entwurf (gleichverteilt in den Grenzen)."""
        for _ in range(versuche):
            x = self._baubar_oder_gestreckt(rng.uniform(self.f_unten, self.f_oben))
            if x is not None:
                return x
        return None

    def startpopulation(self, vorschlag: np.ndarray, rng: np.random.Generator,
                        start_behalten: bool = True,
                        versuche_je_platz: int = NEUZIEHEN_MAX) -> tuple[np.ndarray, dict]:
        """Erste Generation: nur baubare Entwuerfe.

        vorschlag: Phis Anfangspopulation (LHS/Sobol, Zeile 0 ggf. Startdesign).
        Baubare Zeilen bleiben, die uebrigen werden neu gezogen, bis alle
        Plaetze baubar sind. Gelingt das fuer einen Platz nicht, bleibt dort
        der Vorschlag stehen (dann rechnet die Werkstatt ihn nicht und meldet
        den Verstoss - so wie vorher).
        """
        vorschlag = np.asarray(vorschlag, dtype=float)
        neu = vorschlag.copy()
        info = {"baubar_vorgeschlagen": 0, "neu_gezogen": 0, "nicht_gefunden": 0,
                "startdesign_baubar": None, "versuche": 0, "vorgegeben": 0, "literatur": 0}
        # Vorgabe aus dem AeroTool: genau diese Entwuerfe, so wie ausgewaehlt
        for zeile, x in enumerate(self.vorgabe[:len(neu)]):
            neu[zeile] = np.clip(x, self.f_unten, self.f_oben)
            info["vorgegeben"] += 1
        # V13: Literatur-Startentwuerfe gleich hinter dem Startdesign - nur ohne
        # Vorgabe (im AeroTool stehen sie schon in startgeneration.json)
        literatur_zeilen = set()
        if not self.vorgabe:
            erste = 1 if start_behalten else 0
            for k in range(anzahl_literatur(getattr(self.lk, "literatur_starts", 0), len(neu))):
                x, _name = self.literatur(k, rng)
                zeile = erste + len(literatur_zeilen)
                if x is not None and zeile < len(neu):
                    neu[zeile] = x
                    literatur_zeilen.add(zeile)
            info["literatur"] = len(literatur_zeilen)
        for zeile in range(info["vorgegeben"], len(neu)):
            if zeile in literatur_zeilen:
                continue
            if self.pruefen(neu[zeile]) == 0.0:
                info["baubar_vorgeschlagen"] += 1
                if zeile == 0 and start_behalten:
                    info["startdesign_baubar"] = True
                continue
            if zeile == 0 and start_behalten:
                info["startdesign_baubar"] = False
            for _ in range(versuche_je_platz):
                info["versuche"] += 1
                x = self._baubar_oder_gestreckt(rng.uniform(self.f_unten, self.f_oben))
                if x is not None:
                    neu[zeile] = x
                    info["neu_gezogen"] += 1
                    break
            else:
                info["nicht_gefunden"] += 1
        return neu, info
