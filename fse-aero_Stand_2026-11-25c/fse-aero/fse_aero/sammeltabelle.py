"""
Zentrale Ergebnistabelle ueber alle Laeufe (seit 22.11.2026, Wunsch Phi).

Eine Zeile je Variante aus allen Laeufen, die das AeroTool findet: Lauf,
Kennung, Eltern, Status, Kennwerte (c_L, c_D, Gleitzahl, y+, Residuen),
die Werte je Anstellwinkel, die Wandwerte je Element (Makro V24), alle
Gene und - falls vorhanden - der Fehlergrund.

Wozu: Statistik ueber alle Studien hinweg (welche Gene haengen wie mit dem
Abtrieb zusammen, wie oft scheitert das Netz, wie entwickelt sich die
Vielfalt), spaeter das Lernmaterial fuer ein Ersatzmodell (Data Science).

Ausgabe in einen Ordner (Voreinstellung im SharePoint
03_Simulation/02_ML-Werkzeug/06_Ergebnisse_gesamt):
  - Ergebnisse_alle_Varianten.csv   Semikolon, Punkt als Dezimalzeichen
                                    (fuer Python/pandas/Matlab)
  - Ergebnisse_alle_Laeufe.csv      eine Zeile je Lauf
  - Ergebnisse_gesamt.xlsx          beides fuer Excel, dazu ein Blatt
                                    "Erklaerung" mit allen Spalten
                                    (nur wenn openpyxl installiert ist)

Aufruf: python tools/ergebnistabelle.py --ziel ORDNER [--wurzel ORDNER ...]
"""

from __future__ import annotations

import csv
import math
import re
from datetime import datetime
from pathlib import Path

from .aeroview import daten

DATEI_VARIANTEN = "Ergebnisse_alle_Varianten.csv"
DATEI_LAEUFE = "Ergebnisse_alle_Laeufe.csv"
DATEI_EXCEL = "Ergebnisse_gesamt.xlsx"

# Feste Spalten vorn - Name: Erklaerung (die Erklaerung landet im Excel-Blatt)
KOPF = {
    "lauf": "Name des Laufs (Projekt / Datum)",
    "lauf_ordner": "Ordner des Laufs",
    "lauf_datum": "Startzeit des Laufs (aus dem Ordnernamen)",
    "kennung": "Kennung im AeroTool, G<Generation>-K<Nummer>",
    "candidate_id": "Kennung in Phis Framework (OPT_G..._INITIAL/CHILD_...)",
    "generation": "Generation (0 = Startentwuerfe)",
    "eltern": "Eltern laut Stammbaum (seit 21.11.2026), mit + getrennt",
    "status": "ok = gerechnet; fehler = gescheitert (Grund in fehler)",
    "zulaessig": "Ziel-Abtrieb erreicht und baubar (ja/nein)",
    "platz": "Rang im Lauf (1 = bester)",
    "cl_nutzbar": "nutzbarer Abtriebsbeiwert c_L (stationaerer Winkel nach Phis Regel)",
    "winkel_nutzbar": "Anstellwinkel, bei dem c_L nutzbar gilt, in Grad",
    "cd": "Widerstandsbeiwert c_D beim gewaehlten Winkel",
    "gleitzahl": "c_L / c_D",
    "ziel_cl": "Ziel-Abtrieb des Laufs",
    "abloese_winkel": "Winkel, ab dem der Abtrieb wieder faellt (Ablösung), in Grad",
    "nutzbarer_winkel": "ja = mindestens ein Winkel ruhig und mit Abstand zur Ablösung (Phis Regel); "
                        "nein = c_L stammt aus einer unruhigen Rechnung",
    "stationaer": "Rechnung beim gewaehlten Winkel ruhig (ja/nein)",
    "cp_min": "kleinster Druckbeiwert (Saugspitze)",
    "rueckstroemung": "Anteil der Fluegelwand mit Rueckstroemung",
    "yplus_max": "groesstes y+ am Fluegel",
    "residuum_max": "groesstes Residuum am Ende der Rechnung",
    "konvergiert": "Rechnung nach Residuen konvergiert (ja/nein)",
    "zellen": "Zellen im Netz",
    "dauer_min": "Rechenzeit der Variante in Minuten",
    "fehler": "Fehlergrund (FEHLER.txt oder evaluations.csv)",
}
ERKLAERUNG_MUSTER = [
    (r"^cl@", "c_L bei diesem Anstellwinkel (Grad)"),
    (r"^cd@", "c_D bei diesem Anstellwinkel (Grad)"),
    (r"^stationaer@", "Rechnung bei diesem Winkel ruhig (ja/nein)"),
    (r"^yplus@", "groesstes y+ bei diesem Anstellwinkel"),
    (r"^clstreuung@", "Schwankung von c_L im Mittelungsfenster (Standardabweichung) bei diesem Winkel"),
    (r"^cdstreuung@", "Schwankung von c_D im Mittelungsfenster (Standardabweichung) bei diesem Winkel"),
    (r"^konvergiert@", "Residuen bei diesem Winkel unter der Schwelle (ja/nein)"),
    (r"^rueckstroemung@", "Anteil Rueckstroemung bei diesem Anstellwinkel"),
    (r"^E\d+_", "Gen (Eingabeparameter) aus evaluations.csv"),
    (r"^erg_netz_ausweg", "Makro V25: Netz erst mit geaendertem Offset-Abstand gelungen (offset_x0.93/x1.08)"),
    (r"^erg_wand_", "Wandwerte je Element aus Makro V24 (y+-Ort, Rueckstroemung, Abloesung ab x/c)"),
    (r"^erg_", "weiterer Wert aus ERGEBNIS.txt"),
]


def _zahl(w):
    if isinstance(w, (int, float)) and not isinstance(w, bool):
        return None if isinstance(w, float) and math.isnan(w) else float(w)
    try:
        return float(str(w).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _datum(name: str) -> str:
    m = re.match(r"(\d{2})-(\d{2})-(\d{4})_(\d{2})-(\d{2})", name)
    if m:
        t, mo, j, h, mi = m.groups()
        return f"{j}-{mo}-{t} {h}:{mi}"
    m = re.match(r"(\d{4}-\d{2}-\d{2})", name)
    return m.group(1) if m else ""


def _winkel_text(w) -> str:
    z = _zahl(w)
    return f"{z:+g}".replace("+0", "0") if z is not None else str(w)


def _janein(w) -> str:
    t = str(w).strip().lower()
    if t in ("ja", "true", "1", "yes", "ok"):
        return "ja"
    if t in ("nein", "false", "0", "no"):
        return "nein"
    return t


def _bewertungen(ordner: Path) -> dict[str, dict]:
    datei = ordner / "03_Ergebnisse" / "evaluations.csv"
    try:
        with open(datei, encoding="utf-8-sig", newline="") as f:
            return {str(z.get("candidate_id", "")): z for z in csv.DictReader(f, delimiter=";")}
    except OSError:
        return {}


def _stammbaum(ordner: Path) -> dict[str, str]:
    try:
        with open(ordner / "03_Ergebnisse" / "stammbaum.csv", encoding="utf-8-sig", newline="") as f:
            return {str(z.get("candidate_id", "")): str(z.get("eltern", "") or "")
                    for z in csv.DictReader(f, delimiter=";")}
    except OSError:
        return {}


def _gene_namen(bewertung: dict[str, dict]) -> list[str]:
    for z in bewertung.values():
        return [k for k in z.keys() if k and re.match(r"E\d+_", k)]
    return []


def zeilen_eines_laufs(ordner: Path) -> tuple[list[dict], dict]:
    """(Zeilen je Variante, Zeile fuer den Lauf)."""
    lauf = daten.Lauf(ordner)
    bewertung = _bewertungen(lauf.ordner) if lauf.dd else {}
    eltern = _stammbaum(lauf.ordner) if lauf.dd else {}
    gene = _gene_namen(bewertung)
    zeilen = []
    for v in lauf.varianten:
        cid = v.stamm.get("dd_name", "") if lauf.dd else ""
        b = bewertung.get(cid, {})
        z = {
            "lauf": lauf.name,
            "lauf_ordner": str(lauf.ordner),
            "lauf_datum": _datum(lauf.ordner.name),
            "kennung": v.kennung,
            "candidate_id": cid,
            "generation": v.generation,
            "eltern": eltern.get(cid, ""),
            "status": "ok" if v.gerechnet else ("fehler" if (v.werte or b) else "fehlt"),
            "zulaessig": "" if v.zulaessig is None else ("ja" if v.zulaessig else "nein"),
            "platz": v.platz if v.platz is not None else "",
            "cl_nutzbar": v.abtrieb,
            "winkel_nutzbar": _zahl(v.werte.get("repraesentant_winkel_grad")),
            "cd": v.widerstand,
            "gleitzahl": v.gleitzahl,
            "ziel_cl": v.ziel,
            "abloese_winkel": _zahl(v.werte.get("sweep_abloese_winkel_grad")),
            # ja = mindestens ein Winkel ruhig und unter der Abloesegrenze (Phis Regel);
            # nein = c_L stammt aus einer unruhigen Rechnung (seit 22.11. immer unzulaessig)
            "nutzbarer_winkel": (_janein(v.werte.get("sweep_winkel_nutzbar"))
                                 if v.werte.get("sweep_winkel_nutzbar") not in (None, "")
                                 else ("" if not v.gerechnet or "sweep_hinweise" not in v.werte
                                       else ("nein" if "kein Winkel nutzbar" in str(v.werte.get("sweep_hinweise"))
                                             else "ja"))),
            "stationaer": _janein(v.werte.get("stationaer", "")),
            "cp_min": _zahl(v.werte.get("cp_min")),
            "rueckstroemung": _zahl(v.werte.get("rueckstroemung")),
            "yplus_max": _zahl(v.werte.get("yplus_max")),
            "residuum_max": _zahl(v.werte.get("residuum_max")),
            "konvergiert": _janein(v.werte.get("konvergiert", "")),
            "zellen": _zahl(v.werte.get("zellen_master")),
            "dauer_min": (_zahl(v.werte.get("dauer_s")) or 0) / 60 or None,
            "fehler": "",
        }
        fehler = ""
        try:
            fehler = (v.ordner / "FEHLER.txt").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            pass
        if not fehler and not v.gerechnet:
            fehler = str(v.werte.get("grund", "") or b.get("error", "") or "")
        z["fehler"] = " ".join(fehler.split())[:300]
        # Werte je Anstellwinkel: aus ERGEBNIS.txt (konfig_<k>_...), sonst sweep.csv
        konfig = {}
        for k, w in v.werte.items():
            m = re.match(r"konfig_(\d+)_(.+)$", k)
            if m:
                konfig.setdefault(int(m.group(1)), {})[m.group(2)] = w
        quellen = [konfig[k] for k in sorted(konfig)] or v.winkel
        for w in quellen:
            if _zahl(w.get("winkel_grad")) is None:
                continue
            wt = _winkel_text(w.get("winkel_grad", ""))
            z[f"cl@{wt}"] = _zahl(w.get("abtrieb"))
            z[f"cd@{wt}"] = _zahl(w.get("widerstand"))
            if "stationaer" in w:
                z[f"stationaer@{wt}"] = _janein(w.get("stationaer"))
            if "yplus_max" in w:
                z[f"yplus@{wt}"] = _zahl(w.get("yplus_max"))
            if "rueckstroemung" in w:
                z[f"rueckstroemung@{wt}"] = _zahl(w.get("rueckstroemung"))
            if "cl_streuung" in w:
                z[f"clstreuung@{wt}"] = _zahl(w.get("cl_streuung"))
            if "cd_streuung" in w:
                z[f"cdstreuung@{wt}"] = _zahl(w.get("cd_streuung"))
            if "konvergiert" in w:
                z[f"konvergiert@{wt}"] = _janein(w.get("konvergiert"))
        for g in gene:
            z[g] = _zahl(b.get(g))
        for k, w in v.werte.items():
            if k in ("status",) or re.match(r"konfig_\d+_", k):
                continue
            z[f"erg_{k}"] = w if not isinstance(w, str) else w.strip()
        zeilen.append(z)

    gerechnet = [z for z in zeilen if z["status"] == "ok"]
    zul = [z for z in gerechnet if z["zulaessig"] == "ja"]
    beste = sorted((z for z in zeilen if isinstance(z["platz"], int)), key=lambda z: z["platz"])
    b0 = beste[0] if beste else {}
    lz = {
        "lauf": lauf.name,
        "lauf_ordner": str(lauf.ordner),
        "lauf_datum": _datum(lauf.ordner.name),
        "art": "Phis Framework" if lauf.dd else "eigener GA",
        "varianten": len(zeilen),
        "gerechnet": len(gerechnet),
        "fehlgeschlagen": len(zeilen) - len(gerechnet),
        "fehlerquote": (len(zeilen) - len(gerechnet)) / len(zeilen) if zeilen else None,
        "zulaessig": len(zul),
        "generationen": len(lauf.generationen),
        "ziel_cl": lauf.ziel,
        "bester": b0.get("kennung", ""),
        "bester_cl": b0.get("cl_nutzbar"),
        "bester_cd": b0.get("cd"),
        "bester_winkel": b0.get("winkel_nutzbar"),
        "gene": len(gene),
    }
    if lauf.dd:
        try:
            from . import vielfalt
            vf = vielfalt.lesen(lauf.ordner)
            if vf is not None:
                k = vielfalt.kennzahlen(vf)
                lz["vielfalt_start_prozent"] = (k[0]["unterschied"] or 0) * 100 if k else None
                lz["vielfalt_ende_prozent"] = (k[-1]["unterschied"] or 0) * 100 if k else None
                lz["startentwuerfe_vertreten_ende"] = k[-1]["vertreten"] if k else None
                lz["stammbaum"] = "echt" if vf.echter_stammbaum else "Naeherung"
        except Exception:                 # noqa: BLE001 - Kennzahl ist nur Beiwerk
            pass
    return zeilen, lz


def _spalten(zeilen: list[dict], sortieren: bool = True) -> list[str]:
    alle = []
    for z in zeilen:
        for k in z:
            if k not in alle:
                alle.append(k)
    if not sortieren:
        return alle
    vorn = [k for k in KOPF if k in alle]

    def winkel_sort(k):
        art, _, w = k.partition("@")
        arten = ["cl", "cd", "stationaer", "yplus", "rueckstroemung", "clstreuung", "cdstreuung",
                 "konvergiert"]
        return (_zahl(w) if _zahl(w) is not None else 0.0, arten.index(art) if art in arten else 9)
    winkel = sorted((k for k in alle if "@" in k), key=winkel_sort)
    gene = [k for k in alle if re.match(r"E\d+_", k)]
    erg = sorted(k for k in alle if k.startswith("erg_"))
    rest = [k for k in alle if k not in vorn + winkel + gene + erg]
    return vorn + winkel + rest + gene + erg


def _schreibe_csv(datei: Path, zeilen: list[dict], spalten: list[str]) -> None:
    tmp = datei.with_suffix(datei.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";", lineterminator="\n")
        w.writerow(spalten)
        for z in zeilen:
            w.writerow(["" if z.get(s) is None else (f"{z[s]:.6g}" if isinstance(z.get(s), float)
                                                     else z.get(s)) for s in spalten])
    tmp.replace(datei)


def erklaerung(spalte: str) -> str:
    if spalte in KOPF:
        return KOPF[spalte]
    for muster, text in ERKLAERUNG_MUSTER:
        if re.match(muster, spalte):
            return text
    return ""


def _schreibe_excel(datei: Path, varianten, sp_v, laeufe, sp_l) -> bool:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        return False
    wb = Workbook()
    kopf = Font(bold=True, color="FFFFFF")
    fuellung = PatternFill("solid", fgColor="3B6FB6")

    def blatt(ws, zeilen, spalten):
        ws.append(spalten)
        for z in zeilen:
            ws.append([z.get(s) for s in spalten])
        for i, s in enumerate(spalten, start=1):
            c = ws.cell(row=1, column=i)
            c.font, c.fill = kopf, fuellung
            ws.column_dimensions[get_column_letter(i)].width = max(10, min(40, len(s) + 2))
        ws.freeze_panes = "E2" if "kennung" in spalten else "B2"
        ws.auto_filter.ref = ws.dimensions

    ws = wb.active
    ws.title = "Varianten"
    blatt(ws, varianten, sp_v)
    blatt(wb.create_sheet("Laeufe"), laeufe, sp_l)
    e = wb.create_sheet("Erklaerung")
    e.append(["Spalte", "Bedeutung"])
    for s in sp_v:
        e.append([s, erklaerung(s)])
    e.append([])
    e.append(["Stand", datetime.now().strftime("%d.%m.%Y %H:%M")])
    e.column_dimensions["A"].width, e.column_dimensions["B"].width = 55, 90
    for c in e[1]:
        c.font, c.fill = kopf, fuellung
    tmp = datei.with_suffix(".tmp.xlsx")
    wb.save(tmp)
    tmp.replace(datei)
    return True


def erstellen(wurzeln: list[Path], ziel: Path, melden=print, laeufe: list[Path] | None = None) -> dict:
    """Alle Laeufe unter den Wurzeln einsammeln und die Tabellen schreiben.
    laeufe: stattdessen genau diese Laufordner (AeroTool, Seite Ergebnistabelle)."""
    ziel = Path(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    laeufe_ordner = [Path(o) for o in laeufe] if laeufe is not None \
        else daten.laeufe_finden([Path(w) for w in wurzeln])
    varianten, laeufe = [], []
    for o in sorted(laeufe_ordner, key=lambda p: p.stat().st_mtime):
        try:
            z, lz = zeilen_eines_laufs(o)
        except Exception as fehler:      # noqa: BLE001 - ein kaputter Lauf stoppt nicht alles
            melden(f"  [!!] {o}: {fehler}")
            continue
        if not z:
            continue
        varianten += z
        laeufe.append(lz)
        melden(f"  {lz['lauf']}: {lz['varianten']} Varianten, {lz['gerechnet']} gerechnet")
    sp_v, sp_l = _spalten(varianten), _spalten(laeufe, sortieren=False)
    _schreibe_csv(ziel / DATEI_VARIANTEN, varianten, sp_v)
    _schreibe_csv(ziel / DATEI_LAEUFE, laeufe, sp_l)
    excel = False
    try:
        excel = _schreibe_excel(ziel / DATEI_EXCEL, varianten, sp_v, laeufe, sp_l)
    except PermissionError:
        melden(f"  [!!] {DATEI_EXCEL} ist offen (Excel?) - nicht ueberschrieben")
    return {"laeufe": len(laeufe), "varianten": len(varianten), "spalten": len(sp_v),
            "excel": excel, "ziel": ziel}
