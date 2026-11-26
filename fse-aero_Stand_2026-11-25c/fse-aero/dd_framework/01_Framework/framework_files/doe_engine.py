import math

from scipy.stats import qmc


def generate_doe(
    parameter_space,
    method: str,
    number_of_samples: int,
    rng_seed: int,
) -> list[dict]:
    """Erzeugt DoE-Kandidaten innerhalb der Parametergrenzen."""

    if number_of_samples <= 0:
        raise ValueError(
            "number_of_samples muss größer als null sein."
        )

    dimension = len(parameter_space.names)
    normalized_method = method.strip().casefold()

    if normalized_method == "sobol":
        if not _is_power_of_two(number_of_samples):
            raise ValueError(
                "Für Sobol muss number_of_samples eine "
                "Zweierpotenz sein, beispielsweise 8, 16 oder 32."
            )

        sampler = qmc.Sobol(
            d=dimension,
            scramble=True,
            rng=rng_seed,
        )

        exponent = int(math.log2(number_of_samples))

        normalized_samples = sampler.random_base2(
            m=exponent
        )

        source = "Sobol"

    elif normalized_method in {
        "latin_hypercube",
        "lhs",
    }:
        sampler = qmc.LatinHypercube(
            d=dimension,
            rng=rng_seed,
        )

        normalized_samples = sampler.random(
            n=number_of_samples
        )

        source = "Latin Hypercube"

    else:
        raise ValueError(
            f"Unbekannte DoE-Methode: {method}"
        )

    scaled_samples = qmc.scale(
        normalized_samples,
        parameter_space.lower_bounds,
        parameter_space.upper_bounds,
    )

    candidates = []

    for index, vector in enumerate(
        scaled_samples,
        start=1,
    ):
        candidates.append(
            {
                "id": f"DOE_{index:04d}",
                "source": source,
                "generation": 0,
                "parameters": (
                    parameter_space.vector_to_parameters(
                        vector
                    )
                ),
                "objectives": {},
                "status": "pending",
            }
        )

    return candidates


def _is_power_of_two(value: int) -> bool:
    return value > 0 and (value & (value - 1)) == 0