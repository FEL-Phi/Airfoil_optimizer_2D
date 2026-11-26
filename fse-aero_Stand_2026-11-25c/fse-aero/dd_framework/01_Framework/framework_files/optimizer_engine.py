from __future__ import annotations

import math

import numpy as np

from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.algorithms.soo.nonconvex.de import DE
from pymoo.algorithms.soo.nonconvex.ga import GA
from pymoo.core.evaluator import Evaluator
from pymoo.core.problem import Problem
from pymoo.core.termination import NoTermination
from pymoo.operators.crossover.sbx import SBX
from pymoo.operators.mutation.pm import PM
from pymoo.problems.static import StaticProblem


class _SBXMitEltern(SBX):
    """SBX wie in pymoo, merkt sich aber an jedem Kind die Kennungen
    seiner Eltern (Team-Kopie, 21.11.2026 - fuer den Stammbaum, aus dem
    das AeroTool die genetische Vielfalt anzeigt). Am Rechnen aendert
    sich nichts."""

    def do(self, problem, pop, parents=None, *args, **kwargs):
        off = super().do(problem, pop, parents, *args, **kwargs)
        try:
            paarungen = (pop if parents is None
                         else [pop[m] for m in parents])
            n = len(paarungen)
            for i in range(len(off)):
                ids = [p.get("fse_id") for p in paarungen[i % n]]
                off[i].set("fse_eltern", [x for x in ids if x])
        except Exception:  # noqa: BLE001 - der Stammbaum darf nie den Lauf stoppen
            pass
        return off


class OptimizerEngine:
    """Kapselt verschiedene Pymoo-Optimierungsverfahren."""

    def __init__(
        self,
        parameter_space,
        objective_specs: list[dict],
        config: dict,
        initial_vectors: list[list[float]],
        rng_seed: int,
        constraints_enabled: bool,
        repair=None,
    ):
        # DD-Erweiterung (18.11.2026): repair = pymoo-Repair fuer die Kinder
        # (siehe dd_baubarkeit.py). None = wie im Original.
        self.repair = repair
        self.parameter_space = parameter_space
        self.objective_specs = objective_specs
        self.config = config
        self.rng_seed = rng_seed
        self.constraints_enabled = constraints_enabled

        self.method = str(
            config.get("method", "ga")
        ).casefold()

        self.population_size = int(
            config.get("population_size", 16)
        )
        self.offspring_size = int(
            config.get("offspring_size", 4)
        )

        self.failure_penalty = float(
            config.get("failure_penalty", 1e30)
        )

        self.objective_names = [
            specification["name"]
            for specification in objective_specs
        ]

        self.objective_directions = [
            specification["direction"]
            for specification in objective_specs
        ]

        self.problem = Problem(
            n_var=len(parameter_space.names),
            n_obj=len(objective_specs),
            n_ieq_constr=(
                1 if constraints_enabled else 0
            ),
            xl=np.asarray(
                parameter_space.lower_bounds,
                dtype=float,
            ),
            xu=np.asarray(
                parameter_space.upper_bounds,
                dtype=float,
            ),
        )

        initial_population = np.asarray(
            initial_vectors,
            dtype=float,
        )

        expected_shape = (
            self.population_size,
            len(parameter_space.names),
        )

        if initial_population.shape != expected_shape:
            raise ValueError(
                "Die Anfangspopulation hat die Form "
                f"{initial_population.shape}, erwartet wird "
                f"{expected_shape}."
            )

        self.algorithm = self._create_algorithm(
            initial_population
        )

        self.algorithm.setup(
            self.problem,
            termination=NoTermination(),
            seed=rng_seed,
            verbose=False,
        )

        self._pending_population = None

    def _create_algorithm(
        self,
        initial_population: np.ndarray,
    ):
        operators = self.config.get("operators", {})

        crossover_probability = float(
            operators.get(
                "crossover_probability",
                0.9,
            )
        )

        crossover_eta = float(
            operators.get(
                "crossover_eta",
                15.0,
            )
        )

        mutation_eta = float(
            operators.get(
                "mutation_eta",
                20.0,
            )
        )

        mutation_setting = operators.get(
            "mutation_probability",
            "automatic",
        )

        if str(mutation_setting).casefold() == "automatic":
            mutation_probability = None
        else:
            mutation_probability = float(
                mutation_setting
            )

        crossover = _SBXMitEltern(
            prob=crossover_probability,
            eta=crossover_eta,
        )

        mutation = PM(
            prob=1.0,
            prob_var=mutation_probability,
            eta=mutation_eta,
        )

        if self.method == "ga":
            if len(self.objective_specs) != 1:
                raise ValueError(
                    "GA unterstützt in dieser Implementierung "
                    "genau eine Zielfunktion."
                )

            return GA(
                pop_size=self.population_size,
                n_offsprings=self.offspring_size,
                sampling=initial_population,
                crossover=crossover,
                mutation=mutation,
                eliminate_duplicates=True,
                repair=self.repair,
            )

        if self.method == "de":
            if len(self.objective_specs) != 1:
                raise ValueError(
                    "DE unterstützt in dieser Implementierung "
                    "genau eine Zielfunktion."
                )

            de_config = self.config.get("de", {})

            return DE(
                pop_size=self.population_size,
                n_offsprings=self.offspring_size,
                sampling=initial_population,
                variant=de_config.get(
                    "variant",
                    "DE/rand/1/bin",
                ),
                CR=float(
                    de_config.get(
                        "crossover_rate",
                        0.9,
                    )
                ),
                F=float(
                    de_config.get(
                        "scale_factor",
                        0.8,
                    )
                ),
                repair=self.repair,
            )

        if self.method == "nsga2":
            if len(self.objective_specs) < 2:
                raise ValueError(
                    "NSGA-II benötigt mindestens zwei "
                    "Zielfunktionen."
                )

            return NSGA2(
                pop_size=self.population_size,
                n_offsprings=self.offspring_size,
                sampling=initial_population,
                crossover=crossover,
                mutation=mutation,
                eliminate_duplicates=True,
                repair=self.repair,
            )

        raise ValueError(
            f"Unbekanntes Optimierungsverfahren: {self.method}"
        )

    def ask(
        self,
        generation: int,
    ) -> list[dict]:
        """Erzeugt die nächste Kandidatengruppe."""

        if self._pending_population is not None:
            raise RuntimeError(
                "Die vorherige Kandidatengruppe wurde "
                "noch nicht mit tell() zurückgegeben."
            )

        population = self.algorithm.ask()
        vectors = np.asarray(
            population.get("X"),
            dtype=float,
        )

        self._pending_population = population

        if generation == 0:
            design_type = "INITIAL"
        else:
            design_type = "CHILD"

        source = self.method.upper()

        candidates = []

        for index, vector in enumerate(
            vectors,
            start=1,
        ):
            kennung = (
                f"OPT_G{generation:03d}_"
                f"{design_type}_{index:04d}"
            )
            # Stammbaum (Team-Kopie, 21.11.2026): Kennung am Individuum
            # merken, Eltern (von _SBXMitEltern) an den Kandidaten haengen
            individuum = population[index - 1]
            individuum.set("fse_id", kennung)
            eltern = individuum.get("fse_eltern") or []
            candidates.append(
                {
                    "parents": list(eltern),
                    "id": kennung,
                    "source": source,
                    "generation": generation,
                    "parameters": (
                        self.parameter_space
                        .vector_to_parameters(vector)
                    ),
                    "objectives": {},
                    "status": "pending",
                }
            )

        return candidates

    def tell(
        self,
        evaluated_candidates: list[dict],
    ) -> None:
        """Übergibt die real berechneten Zielfunktionen."""

        if self._pending_population is None:
            raise RuntimeError(
                "tell() wurde ohne vorheriges ask() aufgerufen."
            )

        if len(evaluated_candidates) != len(
            self._pending_population
        ):
            raise ValueError(
                "Die Anzahl zurückgegebener Kandidaten "
                "entspricht nicht der angefragten Anzahl."
            )

        objective_matrix = []

        constraint_matrix = []

        for candidate in evaluated_candidates:
            row = []

            candidate_failed = (
                candidate.get("status") != "completed"
            )

            for name, direction in zip(
                self.objective_names,
                self.objective_directions,
            ):
                if candidate_failed:
                    value = self.failure_penalty
                else:
                    raw_value = (
                        candidate
                        .get("objectives", {})
                        .get(name)
                    )

                    if raw_value is None:
                        value = self.failure_penalty
                    else:
                        value = float(raw_value)

                        if not math.isfinite(value):
                            value = self.failure_penalty
                        elif direction == "maximize":
                            value = -value

                row.append(value)

            objective_matrix.append(row)

            # Constraint-Verletzung für diesen Kandidaten
            if self.constraints_enabled:
                if candidate_failed:
                    constraint_violation = (
                        self.failure_penalty
                    )
                else:
                    constraint_violation = candidate.get(
                        "total_constraint_violation",
                        self.failure_penalty,
                    )

                    if constraint_violation is None:
                        constraint_violation = (
                            self.failure_penalty
                        )

                    constraint_violation = float(
                        constraint_violation
                    )

                    if (
                        not math.isfinite(
                            constraint_violation
                        )
                        or constraint_violation < 0.0
                    ):
                        constraint_violation = (
                            self.failure_penalty
                        )

                constraint_matrix.append(
                    [constraint_violation]
                )

        objective_matrix = np.asarray(
            objective_matrix,
            dtype=float,
        )

        static_problem_arguments = {
            "F": objective_matrix,
        }

        if self.constraints_enabled:
            static_problem_arguments["G"] = np.asarray(
                constraint_matrix,
                dtype=float,
            )

        static_problem = StaticProblem(
            self.problem,
            **static_problem_arguments,
        )

        Evaluator().eval(
            static_problem,
            self._pending_population,
        )

        self.algorithm.tell(
            infills=self._pending_population
        )

        self._pending_population = None