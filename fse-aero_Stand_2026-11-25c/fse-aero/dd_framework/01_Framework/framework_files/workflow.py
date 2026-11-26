import testmodell
import secrets

from doe_engine import generate_doe
from parameter_space import ParameterSpace
from secrets import randbits
from optimizer_engine import OptimizerEngine
import dd_baubarkeit  # DD-Erweiterung (18.11.2026)
from pathlib import Path
from result_plotter import (
    create_parallel_coordinates_plot,
    create_pareto_plot,
    create_result_plots,
)
from result_store import (
    save_best_from_evaluations,
    save_candidates,
    save_lineage,
)
from multiobjective_results import (
    create_multiobjective_results,
)
from candidate_exporter import (
    export_candidate_parameters,
)
from constraint_manager import (
    load_constraint_specs,
)
from parallel_candidate_runner import process_candidate_batch

def run(
    execution_config: dict,
    config_library,
    run_directory,
):
    """Wählt den konfigurierten Ablauf aus."""

    run_type = execution_config["run"]["type"]

    if run_type.casefold() == "doe":
        return run_doe(
            execution_config=execution_config,
            config_library=config_library,
            run_directory=run_directory,
        )

    if run_type.casefold() == "optimization":
        return run_optimization(
            execution_config=execution_config,
            config_library=config_library,
            run_directory=run_directory,
        )

    raise ValueError(
        f"Unbekannter Durchlauftyp: {run_type}"
    )

def create_best_result(
    execution_config: dict,
    result_file: Path,
):
    """Erzeugt Best.csv bei einer einzelnen Zielfunktion."""

    objectives = execution_config.get(
        "objectives",
        [],
    )

    if len(objectives) != 1:
        print(
            "Best.csv wird nur bei genau einer "
            "Zielfunktion erzeugt."
        )
        return None

    objective = objectives[0]

    objective_name = objective["name"]
    direction = objective.get(
        "direction",
        "minimize",
    )

    best_file = (
        result_file.parent
        / "Best.csv"
    )

    try:
        best_candidate = save_best_from_evaluations(
            evaluations_file=result_file,
            best_file=best_file,
            objective_name=objective_name,
            direction=direction,
        )
    except ValueError as error:
        # DD-Erweiterung (17.11.2026): Solange noch kein Entwurf alle harten
        # Constraints einhaelt (z. B. Ziel-Abtrieb cL 3 am Anfang), ist das
        # kein Abbruchgrund - der Optimierer arbeitet ueber die Verletzung
        # weiter. Im Original brach der Lauf hier nach Generation 1 ab.
        if "kein zulässiges" not in str(error):
            raise
        print(
            "Hinweis: Noch kein zulässiges Design - Best.csv folgt, "
            "sobald eines die Constraints einhält."
        )
        return None

    print(
        f"Bestes Design: "
        f"{best_candidate['candidate_id']}"
    )
    print(
        f"{objective_name}: "
        f"{best_candidate[objective_name]}"
    )
    print(f"Bestes Design gespeichert: {best_file}")

    return {
        "file": str(best_file),
        "candidate": best_candidate,
    }

def create_plots(
    execution_config: dict,
    result_file: Path,
) -> list[str]:
    plot_files = create_result_plots(
        evaluations_file=result_file,
        output_directory=result_file.parent,
        objectives=execution_config["objectives"],
        run_type=execution_config["run"]["type"],
        dpi=180,
    )

    objectives = execution_config["objectives"]

    pareto_file = (
        result_file.parent
        / "Pareto.csv"
    )

    if (
        len(objectives) >= 2
        and not pareto_file.is_file()
    ):
        print(
            "Pareto-Diagramm übersprungen: "
            "Es liegt noch keine zulässige "
            "Pareto-Lösung vor."
        )

        return [
            str(plot_file)
            for plot_file in plot_files
        ]

    best_file = (
        result_file.parent
        / "Best.csv"
    )

    if len(objectives) == 2:
        pareto_plot = create_pareto_plot(
            evaluations_file=result_file,
            pareto_file=pareto_file,
            output_file=(
                result_file.parent
                / "Pareto.png"
            ),
            objectives=objectives,
            best_file=(
                best_file
                if best_file.is_file()
                else None
            ),
            dpi=180,
        )

        if pareto_plot is not None:
            plot_files.append(pareto_plot)

    elif len(objectives) >= 3:
        parallel_plot = (
            create_parallel_coordinates_plot(
                pareto_file=pareto_file,
                output_file=(
                    result_file.parent
                    / "Pareto_ParallelCoordinates.png"
                ),
                objectives=objectives,
                best_file=(
                    best_file
                    if best_file.is_file()
                    else None
                ),
                dpi=180,
            )
        )

        if parallel_plot is not None:
            plot_files.append(parallel_plot)

        for plot_file in plot_files:
            print(
                f"Ergebnisdiagramm gespeichert: "
                f"{plot_file}"
            )

        return [
            str(plot_file)
            for plot_file in plot_files
        ]

def create_selection_results(
    execution_config: dict,
    result_file: Path,
) -> dict:
    objectives = execution_config.get(
        "objectives",
        [],
    )

    if not objectives:
        raise ValueError(
            "Es wurde keine Zielfunktion definiert."
        )

    if len(objectives) == 1:
        preferred_solution_config = (
            execution_config
            .get("multi_objective", {})
            .get("preferred_solution", {})
        )

        if preferred_solution_config.get(
            "enabled",
            False,
        ):
            print(
                "Hinweis: Die gewichtete Mehrzielauswahl "
                "wird bei einer Zielfunktion ignoriert."
            )

        best_result = create_best_result(
            execution_config=execution_config,
            result_file=result_file,
        )

        return {
            "type": "single_objective",
            "best_result": best_result,
        }

    multi_objective_config = (
        execution_config
        .get("multi_objective", {})
    )

    preference_config = (
        multi_objective_config
        .get("preferred_solution", {})
    )
    try:
        pareto_result = create_multiobjective_results(
            evaluations_file=result_file,
            output_directory=result_file.parent,
            objectives=objectives,
            preference_config=preference_config,
        )

    except ValueError as error:
        print(
            "Es wurde noch keine zulässige "
            "Mehrziellösung gefunden."
        )
        print(f"Details: {error}")

        return {
            "type": "multi_objective",
            "pareto_file": None,
            "pareto_count": 0,
            "best_file": None,
            "preferred_candidate": None,
        }

    print(
        f"Pareto-optimale Designs: "
        f"{pareto_result['pareto_count']}"
    )
    print(
        f"Pareto-Ergebnisse gespeichert: "
        f"{pareto_result['pareto_file']}"
    )

    if pareto_result["best_file"] is not None:
        preferred = pareto_result[
            "preferred_candidate"
        ]

        print(
            "Gewichtete Vorzugslösung: "
            f"{preferred['candidate_id']}"
        )
        print(
            f"Preference Score: "
            f"{preferred['preference_score']}"
        )

    return {
        "type": "multi_objective",
        **pareto_result,
    }


def run_doe(
    execution_config: dict,
    config_library,
    run_directory,
):
    """Erzeugt und bewertet ein DoE."""

    parameter_space = ParameterSpace(
        config_library
    )

    constraint_specs = load_constraint_specs(
    execution_config
    )

    doe_config = execution_config["doe"]

    method = doe_config["method"]
    number_of_samples = int(
        doe_config["number_of_samples"]
    )
    rng_config = doe_config.get(
        "rng",
        {
            "mode": "fixed",
            "seed": 42,
        },
    )

    rng_mode = str(
        rng_config.get("mode", "fixed")
    ).strip().casefold()

    if rng_mode == "fixed":
        if "seed" not in rng_config:
            raise ValueError(
                "Bei rng.mode='fixed' muss ein Seed "
                "angegeben werden."
            )

        rng_seed = int(rng_config["seed"])

    elif rng_mode == "random":
        rng_seed = randbits(64)

    else:
        raise ValueError(
            f"Unbekannter RNG-Modus: {rng_mode}. "
            "Erlaubt sind 'fixed' und 'random'."
        )

    print(f"RNG-Modus: {rng_mode}")
    print(f"Verwendeter Seed: {rng_seed}")

    candidates = generate_doe(
        parameter_space=parameter_space,
        method=method,
        number_of_samples=number_of_samples,
        rng_seed=rng_seed,
    )

    if doe_config.get(
        "include_start_design",
        True,
    ):
        start_candidate = {
            "id": "START_0001",
            "source": "Startdesign",
            "generation": 0,
            "parameters": (
                parameter_space.vector_to_parameters(
                    parameter_space.start_values
                )
            ),
            "objectives": {},
            "status": "pending",
        }

        candidates.insert(0, start_candidate)

    print(
        f"{len(candidates)} Kandidaten wurden erzeugt."
    )

    parameter_files = export_candidate_parameters(
        candidates=candidates,
        run_directory=run_directory,
        parameter_names=list(
            parameter_space.names
        ),
    )

    print(
        f"{len(parameter_files)} "
        "DoE-Parameterdateien exportiert."
    )

    objective_names = [
        objective["name"]
        for objective
        in execution_config["objectives"]
    ]

    evaluated_candidates = (
        process_candidate_batch(
            candidates=candidates,
            execution_config=execution_config,
            objective_names=objective_names,
            constraint_specs=constraint_specs,
            test_model=testmodell,
        )
    )

    print(
        "Konfigurierte Zielfunktionen:",
        objective_names,
    )

    print(
        "Berechnete Zielfunktionen:",
        evaluated_candidates[0]["objectives"],
    )

    result_file = (
        run_directory
        / "03_Ergebnisse"
        / "evaluations.csv"
    )

    save_candidates(
        candidates=evaluated_candidates,
        result_file=result_file,
    )

    selection_results = create_selection_results(
        execution_config=execution_config,
        result_file=result_file,
    )

    plot_files = create_plots(
        execution_config=execution_config,
        result_file=result_file,
    )

    completed = sum(
        candidate["status"] == "completed"
        for candidate in evaluated_candidates
    )

    failed = sum(
        candidate["status"] == "failed"
        for candidate in evaluated_candidates
    )

    print(f"Erfolgreich bewertet: {completed}")
    print(f"Fehlgeschlagen: {failed}")
    print(f"Ergebnisdatei: {result_file}")

    return {
        "run_type": "DoE",
        "method": method,
        "rng_mode": rng_mode,
        "rng_seed": rng_seed,
        "number_of_candidates": len(candidates),
        "completed": completed,
        "failed": failed,
        "result_file": str(result_file),
        "evaluations": len(evaluated_candidates),
        "plot_files": plot_files,
        "selection_results": selection_results,
    }


def run_optimization(
    execution_config,
    config_library,
    run_directory,
):
    optimizer_config = execution_config["optimizer"]

    parameter_space = ParameterSpace(
        config_library
    )

    constraint_specs = load_constraint_specs(
    execution_config
)

    objective_specs = load_objective_specs(
        execution_config
    )

    objective_names = [
        objective_spec["name"]
        for objective_spec in objective_specs
    ]

    rng_mode, rng_seed = resolve_rng_config(
        optimizer_config
    )

    print(
        f"Optimierungsverfahren: "
        f"{optimizer_config.get('method', 'ga')}"
    )
    print(f"RNG-Modus: {rng_mode}")
    print(f"Verwendeter RNG-Seed: {rng_seed}")

    population_size = int(
        optimizer_config.get(
            "population_size",
            16,
        )
    )

    offspring_size = int(
        optimizer_config.get(
            "offspring_size",
            4,
        )
    )

    maximum_generations = int(
        optimizer_config.get(
            "maximum_generations",
            20,
        )
    )

    maximum_evaluations = int(
        optimizer_config.get(
            "maximum_evaluations",
            100,
        )
    )

    stagnation_generations = int(
        optimizer_config.get(
            "stagnation_generations",
            0,
        )
    )

    stagnation_tolerance = float(
        optimizer_config.get(
            "stagnation_tolerance",
            1e-8,
        )
    )

    if maximum_evaluations < population_size:
        raise ValueError(
            "maximum_evaluations muss mindestens so groß "
            "wie population_size sein."
        )

    initial_design = optimizer_config.get(
        "initial_design",
        {},
    )

    initial_method = initial_design.get(
        "method",
        "sobol",
    )

    generated_initial_candidates = generate_doe(
        parameter_space=parameter_space,
        method=initial_method,
        number_of_samples=population_size,
        rng_seed=rng_seed,
    )

    initial_vectors = [
        parameter_space.parameters_to_vector(
            candidate["parameters"]
        )
        for candidate in generated_initial_candidates
    ]

    if initial_design.get(
        "include_start_design",
        True,
    ):
        # Der erste DoE-Punkt wird ersetzt.
        # Die Populationsgröße bleibt dadurch unverändert.
        initial_vectors[0] = list(
            parameter_space.start_values
        )

    # DD-Erweiterung (18.11.2026): Baubarkeit. Nicht baubare Startentwuerfe
    # werden neu gezogen, Kinder repariert (siehe dd_baubarkeit.py).
    # Ohne optimizer.dd_baubarkeit in config.json: wie im Original.
    baubarkeit = dd_baubarkeit.laden(
        optimizer_config,
        parameter_space,
        rng_seed,
        run_directory,
    )

    if baubarkeit is not None:
        initial_vectors = baubarkeit.startpopulation(
            initial_vectors,
            start_behalten=bool(
                initial_design.get(
                    "include_start_design",
                    True,
                )
            ),
        )

    optimizer = OptimizerEngine(
        parameter_space=parameter_space,
        objective_specs=objective_specs,
        config=optimizer_config,
        initial_vectors=initial_vectors,
        rng_seed=rng_seed,
        constraints_enabled=bool(constraint_specs),
        repair=(
            baubarkeit.repair()
            if baubarkeit is not None
            else None
        ),
    )

    result_file = (
        run_directory
        / "03_Ergebnisse"
        / "evaluations.csv"
    )

    evaluation_count = 0
    completed_generations = 0

    best_candidate = None
    best_score = None
    stagnation_counter = 0

    # Generation 0: Anfangspopulation
    candidates = optimizer.ask(generation=0)
    save_lineage(candidates, result_file.parent / "stammbaum.csv")

    parameter_files = export_candidate_parameters(
        candidates=candidates,
        run_directory=run_directory,
        parameter_names=list(
            parameter_space.names
        ),
    )

    print(
        f"{len(parameter_files)} Parameterdateien "
        "für die Anfangspopulation exportiert."
    )

    evaluated_candidates = (
        process_candidate_batch(
            candidates=candidates,
            execution_config=execution_config,
            objective_names=objective_names,
            constraint_specs=constraint_specs,
            test_model=testmodell,
        )
    )

    print(
        "Konfigurierte Zielfunktionen:",
        [
            objective["name"]
            for objective in execution_config["objectives"]
        ],
    )

    print(
        "Berechnete Zielfunktionen:",
        evaluated_candidates[0]["objectives"],
    )

    save_candidates(
        candidates=evaluated_candidates,
        result_file=result_file,
    )

    optimizer.tell(evaluated_candidates)

    evaluation_count += len(evaluated_candidates)

    if len(objective_specs) == 1:
        for candidate in evaluated_candidates:
            score = candidate_score(
                candidate,
                objective_specs[0],
            )

            if score is not None:
                if (
                    best_score is None
                    or score < best_score
                ):
                    best_score = score
                    best_candidate = candidate

    print(
        f"Anfangspopulation bewertet: "
        f"{evaluation_count} Kandidaten"
    )

    # Generationen 1 bis maximum_generations
    for generation in range(
        1,
        maximum_generations + 1,
    ):
        remaining_evaluations = (
            maximum_evaluations
            - evaluation_count
        )

        if remaining_evaluations < offspring_size:
            print(
                "Abbruch: verbleibendes Bewertungsbudget "
                "ist kleiner als offspring_size."
            )
            break

        candidates = optimizer.ask(
            generation=generation
        )
        save_lineage(candidates, result_file.parent / "stammbaum.csv")

        parameter_files = export_candidate_parameters(
            candidates=candidates,
            run_directory=run_directory,
            parameter_names=list(
                parameter_space.names
            ),
        )

        print(
            f"Generation {generation}: "
            f"{len(parameter_files)} "
            "Parameterdateien exportiert."
        )

        if len(candidates) > remaining_evaluations:
            raise RuntimeError(
                "Der Optimierer hat mehr Kandidaten erzeugt "
                "als das verbleibende Bewertungsbudget erlaubt."
            )

        evaluated_candidates = (
            process_candidate_batch(
                candidates=candidates,
                execution_config=execution_config,
                objective_names=objective_names,
                constraint_specs=constraint_specs,
                test_model=testmodell,
            )
        )

        save_candidates(
            candidates=evaluated_candidates,
            result_file=result_file,
        )

        selection_results = create_selection_results(
            execution_config=execution_config,
            result_file=result_file,
        )

        plot_files = create_plots(
            execution_config=execution_config,
            result_file=result_file,
        )

        optimizer.tell(evaluated_candidates)

        evaluation_count += len(
            evaluated_candidates
        )
        completed_generations += 1

        print(
            f"Generation {generation}: "
            f"{len(evaluated_candidates)} Kinder bewertet, "
            f"insgesamt {evaluation_count}"
        )

        if len(objective_specs) == 1:
            generation_best = None
            generation_best_score = None

            for candidate in evaluated_candidates:
                score = candidate_score(
                    candidate,
                    objective_specs[0],
                )

                if score is None:
                    continue

                if (
                    generation_best_score is None
                    or score < generation_best_score
                ):
                    generation_best_score = score
                    generation_best = candidate

            if generation_best_score is not None:
                improved = (
                    best_score is None
                    or generation_best_score
                    < best_score - stagnation_tolerance
                )

                if improved:
                    best_score = generation_best_score
                    best_candidate = generation_best
                    stagnation_counter = 0
                else:
                    stagnation_counter += 1

            if (
                stagnation_generations > 0
                and stagnation_counter
                >= stagnation_generations
            ):
                print(
                    "Abbruch wegen Stagnation nach "
                    f"{stagnation_counter} Generationen."
                )
                break

        if evaluation_count >= maximum_evaluations:
            print(
                "Abbruch: maximales Bewertungsbudget erreicht."
            )
            break

    result = {
        "mode": "Optimierung",
        "method": optimizer.method,
        "rng_mode": rng_mode,
        "rng_seed": rng_seed,
        "evaluations": evaluation_count,
        "child_generations": completed_generations,
        "result_file": str(result_file),
        "plot_files": plot_files,
        "selection_results": selection_results,
    }

    if best_candidate is not None:
        result["best_candidate"] = best_candidate

    return result

def resolve_rng_config(
    config_section: dict,
) -> tuple[str, int]:
    rng_config = config_section.get("rng", {})

    mode = str(
        rng_config.get("mode", "fixed")
    ).casefold()

    if mode == "fixed":
        seed = int(rng_config.get("seed", 42))
        return mode, seed

    if mode == "random":
        seed = secrets.randbits(32)
        return mode, seed

    raise ValueError(
        f"Unbekannter RNG-Modus: {mode}"
    )


def load_objective_specs(
    execution_config: dict,
) -> list[dict]:
    specifications = []

    for objective in execution_config["objectives"]:
        name = objective["name"]

        direction = str(
            objective.get("direction", "minimize")
        ).casefold()

        if direction not in {
            "minimize",
            "maximize",
        }:
            raise ValueError(
                f"Unbekannte Richtung für '{name}': "
                f"{direction}"
            )

        specifications.append(
            {
                "name": name,
                "direction": direction,
            }
        )

    if not specifications:
        raise ValueError(
            "Es wurde keine Zielfunktion definiert."
        )

    return specifications


def candidate_score(
    candidate: dict,
    objective_spec: dict,
) -> float | None:
    if candidate.get("status") != "completed":
        return None

    # Unzulässige Varianten nicht als beste Lösung werten
    if candidate.get("feasible") is not True:
        return None

    value = candidate.get(
        "objectives",
        {},
    ).get(objective_spec["name"])

    if value is None:
        return None

    value = float(value)

    if objective_spec["direction"] == "maximize":
        return -value

    return value