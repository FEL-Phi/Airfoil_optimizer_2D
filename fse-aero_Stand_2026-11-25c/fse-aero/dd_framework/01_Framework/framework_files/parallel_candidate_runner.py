"""Parallele, dateibasierte Bewertung von CAD-/CAE-Kandidaten.

Jeder Worker verarbeitet genau einen Kandidaten: CAD, Simulation,
Postprocessing und Constraint-Auswertung. Die Zahl aktiver Kandidaten-
Pipelines (und damit aktiver Simulationen) wird durch
simulation.max_parallel_simulations begrenzt.

Der Optimierer bleibt synchron: Die Ergebnisse werden in derselben
Reihenfolge zurueckgegeben, in der ask() die Kandidaten geliefert hat.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from numbers import Integral

from evaluation_manager import (
    create_test_postprocessing_files,
    evaluate_candidates,
    wait_for_postprocessing_files,
)
from process_manager import execute_process_stage


def _positive_number_or_none(value, key: str):
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{key} muss eine positive Zahl oder null sein.")
    number = float(value)
    if not 0 < number < float("inf"):
        raise ValueError(f"{key} muss eine endliche positive Zahl sein.")
    return number


def _parallel_limit(config: dict) -> int:
    raw = config.get("max_parallel_simulations", 1)
    if isinstance(raw, bool):
        raise ValueError("simulation.max_parallel_simulations muss eine positive ganze Zahl sein.")
    if isinstance(raw, Integral):
        limit = int(raw)
    elif isinstance(raw, str) and raw.strip().isdigit():
        limit = int(raw)
    else:
        raise ValueError("simulation.max_parallel_simulations muss eine positive ganze Zahl sein.")
    if limit < 1:
        raise ValueError("simulation.max_parallel_simulations muss mindestens 1 sein.")
    return limit


def _mark_failed(candidate: dict, message: str,
                 objective_names: list[str], constraint_specs: list[dict]) -> dict:
    candidate["status"] = "failed"
    candidate["error"] = message
    candidate["feasible"] = False
    candidate["total_constraint_violation"] = None
    candidate["objectives"] = {name: None for name in objective_names}
    candidate["additional_values"] = {}
    candidate["constraints"] = {spec["name"]: {} for spec in constraint_specs}
    return candidate


def _process_one(
    candidate: dict,
    cad_update_config: dict,
    simulation_config: dict,
    evaluation_mode: str,
    poll_interval: float,
    evaluation_timeout: float | None,
    objective_names: list[str],
    constraint_specs: list[dict],
    test_model,
    additional_value_names: tuple = (),
) -> dict:
    """Isolierte Kandidaten-Pipeline; darf in einem Worker-Thread laufen."""
    try:
        execute_process_stage(
            candidates=[candidate], stage_name="cad_update",
            process_config=cad_update_config,
        )
        execute_process_stage(
            candidates=[candidate], stage_name="simulation",
            process_config=simulation_config,
        )

        if evaluation_mode == "test_model":
            generated = create_test_postprocessing_files(
                candidates=[candidate], model=test_model,
                objective_names=objective_names,
            )
            if len(generated) != 1:
                raise RuntimeError(candidate.get("error", "Test-Postprocessing fehlgeschlagen."))

        wait_for_postprocessing_files(
            candidates=[candidate],
            polling_interval_seconds=poll_interval,
            timeout_seconds=evaluation_timeout,
        )
        evaluate_candidates(
            candidates=[candidate],
            objective_names=objective_names,
            constraint_specs=constraint_specs,
            additional_value_names=additional_value_names,
        )
        if candidate.get("status") != "completed":
            return _mark_failed(
                candidate,
                candidate.get("error", "Bewertung fehlgeschlagen."),
                objective_names,
                constraint_specs,
            )
        return candidate
    except Exception as error:
        return _mark_failed(
            candidate, str(error), objective_names, constraint_specs,
        )


def process_candidate_batch(
    candidates: list[dict],
    execution_config: dict,
    objective_names: list[str],
    constraint_specs: list[dict],
    test_model,
) -> list[dict]:
    """Bis zu N Kandidaten parallel auswerten, in ask()-Reihenfolge liefern.

    Ein fehlerhafter Kandidat wird als `failed` markiert und von pymoo
    ueber die bestehende failure_penalty behandelt. Er blockiert weder
    andere Kandidaten noch die naechste Generation.
    """
    cad = execution_config.get("cad_update")
    simulation = execution_config.get("simulation")
    if not isinstance(cad, dict):
        raise ValueError("Der Config-Abschnitt 'cad_update' fehlt.")
    if not isinstance(simulation, dict):
        raise ValueError("Der Config-Abschnitt 'simulation' fehlt.")

    limit = _parallel_limit(simulation)

    evaluation = execution_config.get("evaluation", {})
    if not isinstance(evaluation, dict):
        raise ValueError("Der Config-Abschnitt 'evaluation' muss ein Objekt sein.")
    mode = str(evaluation.get("mode", "test_model")).strip().casefold()
    if mode not in {"test_model", "external"}:
        raise ValueError("evaluation.mode muss 'test_model' oder 'external' sein.")
    poll = _positive_number_or_none(
        evaluation.get("polling_interval_seconds", 5.0),
        "evaluation.polling_interval_seconds",
    )
    if poll is None:
        raise ValueError("evaluation.polling_interval_seconds muss positiv sein.")
    timeout = _positive_number_or_none(
        evaluation.get("timeout_seconds"),
        "evaluation.timeout_seconds",
    )

    # DD-Erweiterung: zusaetzliche Messgroessen in Postprocessing.txt
    zusatz = evaluation.get("additional_values", [])
    if not isinstance(zusatz, list) or not all(isinstance(n, str) and n.strip() for n in zusatz):
        raise ValueError("evaluation.additional_values muss eine Liste von Namen sein.")
    zusatz = tuple(n.strip() for n in zusatz)
    doppelt = set(zusatz) & set(objective_names)
    if doppelt:
        raise ValueError("Zusatzwerte heissen wie Zielfunktionen: " + ", ".join(sorted(doppelt)))
    if not candidates:
        return []
    if len({str(c["id"]) for c in candidates}) != len(candidates):
        raise ValueError("Doppelte Kandidaten-IDs innerhalb einer Generation.")
    worker_count = min(limit, len(candidates))
    print(
        f"Kandidaten-Pipeline: {len(candidates)} Kandidaten, "
        f"maximal {worker_count} parallel laufende Simulation(en)."
    )

    ordered_results = [None] * len(candidates)
    with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="CAE") as executor:
        future_positions = {
            executor.submit(
                _process_one,
                candidate, cad, simulation, mode, poll, timeout,
                objective_names, constraint_specs, test_model, zusatz,
            ): idx
            for idx, candidate in enumerate(candidates)
        }
        for completed_count, future in enumerate(as_completed(future_positions), start=1):
            idx = future_positions[future]
            # Unerwartete Worker-Fehler koennen die gesamte Generation nicht stoppen.
            try:
                result = future.result()
            except Exception as error:
                result = _mark_failed(
                    candidates[idx], repr(error), objective_names, constraint_specs,
                )
            ordered_results[idx] = result
            print(
                f"[{completed_count}/{len(candidates)}] "
                f"Kandidat '{result['id']}' abgeschlossen: "
                f"{result['status']}."
            )

    # optimizer.tell() erwartet genau die Reihenfolge aus optimizer.ask().
    return ordered_results
