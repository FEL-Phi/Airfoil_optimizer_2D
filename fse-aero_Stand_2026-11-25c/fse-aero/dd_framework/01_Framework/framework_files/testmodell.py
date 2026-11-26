def evaluate(
    parameters: dict[str, float],
) -> dict[str, float]:
    parameter_1 = parameters["Parameter_1"]
    parameter_2 = parameters["Parameter_2"]

    # Optimum bei (1, -2)
    objective_1 = (
        (parameter_1 - 1.0) ** 2
        + (parameter_2 + 2.0) ** 2
    )

    # Optimum bei (-2, 2)
    objective_2 = (
        (parameter_1 + 2.0) ** 2
        + (parameter_2 - 2.0) ** 2
    )

    # Optimum bei (-3, 3)
    objective_3 = (
        (parameter_1 + 3.0) ** 2
        + (parameter_2 - 3.0) ** 2
    )

    return {
        "Zielfunktion_1": float(objective_1),
        "Zielfunktion_2": float(objective_2),
        "Zielfunktion_3": float(objective_3),
    }