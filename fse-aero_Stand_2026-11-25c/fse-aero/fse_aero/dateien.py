"""Dateien sicher ersetzen - auch unter Windows.

Das Werkzeug schreibt wichtige Dateien (lauf.json, ERGEBNIS.txt) immer
erst unter einem Zwischennamen und benennt sie dann um. So bleibt nach
einem Absturz nie eine halbe Datei liegen.

Unter Windows kann genau dieses Umbenennen kurz scheitern: Virenscanner
(Defender) und Suchindex schauen sich jede frisch geschriebene Datei an
und halten sie dafuer einen Augenblick fest. Windows meldet dann
"Zugriff verweigert" (WinError 5), obwohl gar nichts falsch ist. Ein
paar Hundertstelsekunden spaeter klappt es.

Deshalb wird hier mehrmals versucht, mit kurzen, wachsenden Pausen -
insgesamt hoechstens etwa zehn Sekunden. Erst wenn es dann immer noch
nicht geht, kommt der Fehler wirklich beim Aufrufer an.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

VERSUCHE = 20
PAUSE_S = 0.05


def ersetze(quelle: str | Path, ziel: str | Path) -> None:
    """Wie os.replace, aber geduldig gegenueber kurz gesperrten Dateien."""
    for versuch in range(1, VERSUCHE + 1):
        try:
            os.replace(quelle, ziel)
            return
        except PermissionError:
            if versuch == VERSUCHE:
                raise
            time.sleep(PAUSE_S * versuch)
