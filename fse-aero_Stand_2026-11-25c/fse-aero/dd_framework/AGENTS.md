# AGENTS.md | Felsaris CAE-Optimierungsframework

Stand: 2026-11-16. Diese Datei enthält Arbeitsanweisungen für KI-Assistenten und Entwickler, die das Python-Framework einrichten, ausführen, analysieren oder um eine Python-Geometrieerzeugung und externe CFD-Prozesse erweitern.

## Aufgabe und Grenzen

- Erhalte die bestehende dateibasierte Kopplung zwischen Python-Optimierer, Python-Geometrieerzeugung, Solver und Postprocessing.
- Arbeite mit **dem tatsächlichen Code**. Prüfe Datei- und Funktionsnamen vor Änderungen; erfinde keine bereits vorhandenen CAD-/CFD-Makros.
- Der mitgelieferte Python-Kern unterstützt DoE, GA, DE, NSGA-II, Hard Constraints, Ergebnisexport und Parallelisierung von Kandidaten-Pipelines. Die PCA-Geometrieerzeugung, das STAR-CCM+-Master-Makro und der AOA-Sweep sind **noch anzubinden**.
- Die vier direkt erforderlichen Pakete sind `numpy`, `scipy`, `pymoo` und `matplotlib`, siehe `requirements.txt`. Der geplante Python-Geometriegenerator kann zusätzliche Bibliotheken benötigen; erst nach Prüfung seiner echten Imports ergänzen.
- Eine virtuelle Umgebung ist **optional**. Verwende immer denselben Interpreter für `pip` und `main.py`.
- Keine `.venv`, Ergebnisordner, persönlichen OneDrive-Pfade, Zugangsdaten oder Lizenzen in Veröffentlichungen übernehmen.

## Verzeichnisaufbau

```text
<root>/
  requirements.txt
  HOW_TO_USE.txt
  AGENTS.md
  01_Framework/
    main.py
    ml_workflow/
      __init__.py
      initializer.py
      parameter_loader.py
      console_logger.py
    framework_files/
      workflow.py
      optimizer_engine.py
      parallel_candidate_runner.py
      process_manager.py
      evaluation_manager.py
      candidate_exporter.py
      constraint_manager.py
      result_store.py
      result_plotter.py
      multiobjective_results.py
      doe_engine.py
      parameter_space.py
      testmodell.py
  02_Projekte/
    Beispielprojekt/config.json
```

`main.py` ruft `ml_workflow.initializer.initialize_project(config)` auf. Der Initialisierer kopiert **alle** `.py`-Dateien aus `initialization.framework_source_directory` in einen **neu angelegten** `<Projekt>/<Zeitstempel>_<DoE|Optimization>/01_Arbeitsdateien`-Ordner. `main.py` lädt **diese Kopie** von `workflow.py`. Änderungen in `01_Framework/framework_files` wirken deshalb für neue Durchläufe, nicht rückwirkend für bereits initialisierte Runs. Die weiteren Laufverzeichnisse sind `02_Prozessdateien` und `03_Ergebnisse`.

## Sicheres Start- und Testschema

1. Python 3.11/3.12 installieren oder vorhandenen geeigneten Python-Interpreter nutzen.
2. Im Wurzelordner `py -m pip install -r requirements.txt` und `py -m pip check` ausführen.
3. Syntax und lokale Importe prüfen. Für den ersten Funktionstest **nur** `test_model` verwenden.
4. Beispiel starten: `py 01_Framework\main.py --config 02_Projekte\Beispielprojekt\config.json` (Windows, vom Wurzelordner aus).
5. Lauf-LOG, `evaluations.csv`, ggf. `Best.csv` und `Pareto.csv` sowie die Kandidatenordner prüfen.
6. Nach positivem Test die Python-Geometriefunktion pro Kandidat in den Workflow integrieren. `cad_update.mode` bleibt `test_model`; die Funktion muss vor dem automatisch erzeugten CAD-Testsignal erfolgreich ausgeführt werden. Danach bei Bedarf die externe Solver-Stufe und das externe Postprocessing integrieren. Für Tests kleine Bewertungsetats und feste Seeds verwenden.
7. Prüfe bei `No module named ...`, ob das verwendete `py`/`python` mit dem `pip`-Interpreter übereinstimmt.

## Konfigurationsvertrag

- `project.name` **muss** dem Namen des Verzeichnisses entsprechen, das `config.json` enthält.
- `initialization.framework_source_directory` ist relativ zum Projektverzeichnis. Bei der Paketstruktur: `../../01_Framework/framework_files`.
- `run.type`: `DoE` oder `Optimization`.
- `parameters`: `name`, `start_value`, `minimum`, `maximum`. Parameteridentität und Einheiten müssen zwischen Optimierer und CAD-Schnittstelle konsistent sein.
- `objectives`: `name`, `direction` (`minimize`/`maximize`), optionale `weight`. Namen sind verbindlicher Datenvertrag.
- `optimizer.method`: `ga` und `de` nur für **eine** Zielfunktion, `nsga2` für **zwei oder mehr** Zielfunktionen. `optimizer.ask()` erzeugt die Kandidaten, `optimizer.tell()` bekommt die abgeschlossene Generation in ursprünglicher Reihenfolge.
- `constraints.items`: `type=hard`, `source=parameter|postprocessing`, `value_name`, `operator`, `limit`, `tolerance`, `violation_scale`.
- `cad_update`, `simulation` und `evaluation` unterstützen `mode=test_model` oder `mode=external`.
- `simulation.max_parallel_simulations` begrenzt **Kandidaten-Pipelines in einem Lauf** (Standard 1); `wait_for_process_exit=true` gibt einen Platz erst nach Prozessende frei. Unabhängige Python-Läufe teilen diese Sperre nicht.
- In externen Stufen explizite positive `timeout_seconds` setzen; `null` wartet unbegrenzt.

## Ablauf eines Kandidaten (Dateischnittstelle)

```text
Python optimizer.ask() / DoE
  -> candidate_exporter.export_candidate_parameters()
  -> <run>/02_Prozessdateien/Varianten/<candidate_id>/Parameter.txt
  -> process_manager.execute_process_stage(cad_update)
  -> bei mode=test_model: nur CAD_Updated.flag; echte Python-Geometrie muss zuvor als eigener Hook laufen
  -> process_manager.execute_process_stage(simulation)
  -> externer Solver (falls mode=external): rechnen, Daten speichern, Simulation_Completed.flag schreiben
  -> externes Postprocessing -> Postprocessing.txt
  -> evaluation_manager.evaluate_candidates() / constraint_manager
  -> result_store.save_candidates() -> evaluations.csv
  -> optimizer.tell() nach vollständiger Generation
```

Die patched `parallel_candidate_runner.py` organisiert Worker mittels `ThreadPoolExecutor`, ruft die oben genannten Schritte **pro Kandidat** auf, wertet Kandidaten einzeln bei Fertigstellung aus und liefert die Liste vor `optimizer.tell()` in ursprünglicher Reihenfolge. Ein fehlgeschlagener Kandidat erhält `status=failed`, worauf `optimizer_engine.py` den `failure_penalty`-Mechanismus anwendet.

**Pro Kandidat getrennte Arbeitsdateien:** Keine gemeinsamen `Parameter.txt`, `.sim`, `.step`, `.flag`, `Postprocessing.txt` oder temporären Dateinamen über mehrere Kandidaten hinweg verwenden. Befehle starten im jeweiligen Variantenordner (`cwd=variant_directory`). Vor neuem Lauf alte Indikatordateien und Ausgaben nicht unbesehen wiederverwenden.

- `Parameter.txt` ist `Name=Wert`, eine Zeile pro Parameter. Dezimalpunkt, bis zu 17 signifikante Stellen; Datei wird zuerst als temporäre Datei geschrieben und atomar umbenannt.
- Bei `cad_update.mode=test_model` wird `CAD_Updated.flag` automatisch erzeugt, ohne dass eine Geometrie entsteht. Für echte Python-Geometrieerzeugung muss der Generator vorher erfolgreich abgeschlossen sein; bei Fehlern darf kein Erfolg signalisiert werden.
- `Simulation_Completed.flag` erst erstellen, wenn die Simulation erfolgreich abgeschlossen und das benötigte Ergebnis vollständig gespeichert ist.
- `Postprocessing.txt` enthält **exakt** die unter `objectives` konfigurierten Namen, je einmal: `Ziel_A=1.234`. Kein `nan`/`inf`, keine nicht konfigurierten Namen. Zuerst temporär schreiben, dann atomar umbenennen.
- `status=completed` heißt technisch ausgewertet; `feasible=false` heißt Constraint verletzt. Für `Best.csv` bzw. `Pareto.csv` zählen zulässige Designs.

### Externe Befehle

Für den aktuellen Anwendungsfall ist `cad_update.mode=test_model` zu belassen. `cad_update.command` wird dann ignoriert; die direkt in Python erzeugte Geometrie muss als eigener Aufruf in die Kandidatenpipeline eingebunden werden. Erst `simulation.command` wird für STAR-CCM+ benötigt, sobald die echte CFD-Kopplung aktiviert wird.

`cad_update.command` und `simulation.command` sind JSON-Listen aus Programm und Argumenten, keine einzelne Shell-Zeichenfolge. Der `process_manager` ersetzt in den einzelnen Listenelementen folgende Platzhalter: `{candidate_id}`, `{parameter_file}`, `{variant_directory}`, `{indicator_file}`, `{output_file}`.

Keine echten Programmargumente erfinden: Den CLI-Aufruf des beim Empfänger installierten CAD-Programms bzw. STAR-CCM+ samt Makroaufruf zuerst anhand der vorhandenen Programmversion dokumentieren und einzeln testen. Die `REPLACE_WITH_*`-Werte in Beispiel-Konfigurationen sind Platzhalter und dürfen bei `mode=external` nicht stehen bleiben.

## PCA- und STAR-CCM+-Anbindung für Default Dynamics

**Noch zu implementierende Komponenten** (soweit nicht separat vom Nutzer bereitgestellt):

1. Eine direkt in Python aufgerufene Geometriefunktion rekonstruiert aus den PCA-Modengewichten ein Aeroprofil und exportiert pro Kandidat eine STEP- oder andere für STAR-CCM+ geeignete Geometriedatei. Kein externes CAD-System ist vorerst vorgesehen. Der vorhandene `test_model`-Zweig erzeugt nur eine Flag-Datei und startet diese Funktion NICHT. Die Funktion daher vor `execute_process_stage(cad_update)` pro Kandidat anbinden und `cad_update.mode=test_model` beibehalten.
2. Ein STAR-CCM+-Makro liest Kandidatengeometrie und AOA-Vektor, dupliziert/parametrisiert das Master-Setup je Winkel, erstellt Regions-/Operationensätze und startet die Berechnung. Physikalische Integrität bei mehreren Regionen sicherstellen.
3. Ein Postprocessor sammelt pro AOA `C_D` und `C_L`, prüft die Bedingung an den erforderlichen Abtrieb, bewertet bzw. verwirft unzulässige Winkel und übergibt **eine Bewertung pro PCA-Kandidat** an Python. AOA-Samples sind innere Betriebspunkte desselben Kandidaten, keine Individuen im GA.
4. Für minimierten `C_D` bei `C_L <= -C_L_min` muss der Umgang mit `C_L` als zusätzlichem Constraintwert explizit spezifiziert werden. Der aktuelle Parser akzeptiert nur die in `objectives` konfigurierten Postprocessing-Schlüssel. Für einen echten Einziel-GA mit separatem `C_L`-Hard-Constraint entweder `evaluation_manager.py`/`constraint_manager.py` um zusätzliche Messgrößen erweitern oder fachlich passend eine skalare Strafzielfunktion vor dem Export bilden. Das native Constraint-Ranking ist vorhanden; keine unnötige doppelte Strafe einbauen.
5. Sowohl Solverlimits als auch Lizenzlimits beachten: `max_parallel_simulations` begrenzt Kandidatenprozesse pro Lauf, **nicht** deren interne AOA-Regionen oder mehrere voneinander unabhängige Framework-Ausführungen.

## Qualitätssicherung / Änderungsregeln für KI

- Zuerst betroffene Module lesen und die Aufrufkette vollständig verfolgen, erst danach ändern.
- Änderungen vorab als diff/Backup sichern; keine vorhandene produktive Config überschreiben.
- Für neue Konfigurationsfelder Standardwerte und Validierung ergänzen; vorhandene Test-Modi erhalten.
- Regression prüfen: DoE, Einziel-GA, NSGA-II, Fehlersimulation, Timeout, Dateischnittstellen, `max_parallel_simulations=1` und `=2`.
- End-to-end mit künstlichen externen Prozessen testen, bevor echte CAD-/CFD-Lizenzen verbraucht werden.
- Für externe Prozesse Fertigsignale nur nach erfolgreichem Abschluss erzeugen. Prozesse bei Timeout beenden und den Kandidaten als fehlgeschlagen erfassen.
- Parallelität nicht aus der Zahl der AOA-Regionen ableiten. Ein STAR-CCM+-Prozess darf mehrere Regionen bearbeiten; ein Python-Worker repräsentiert einen PCA-Kandidaten.
- Keine Aussage „vollständig STAR-CCM+-getestet“ treffen, solange entsprechende Versuche und Logs nicht vorliegen.

## Relevante Quellstände

Basisskripte: aus zugreifbarem SharePoint-Framework (August 2026). In diesem Weitergabe-Paket wurden `workflow.py`, `process_manager.py` und `parallel_candidate_runner.py` aus dem vorhandenen Parallelisierungs-Patch vom 13.11.2026 integriert. Änderungen in einer fremden lokalen Installation müssen vor Übernahme abgeglichen werden.
