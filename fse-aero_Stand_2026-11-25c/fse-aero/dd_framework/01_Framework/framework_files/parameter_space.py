from collections.abc import Sequence


class ParameterSpace:
    """Verwaltet Reihenfolge und Grenzen der Parameter."""

    def __init__(self, config_library):
        self.parameters = list(
            config_library.parameters.values()
        )

        if not self.parameters:
            raise ValueError(
                "Die Konfiguration enthält keine Parameter."
            )

        for parameter in self.parameters:
            if parameter.minimum >= parameter.maximum:
                raise ValueError(
                    f"Ungültige Grenzen für '{parameter.name}': "
                    f"{parameter.minimum} >= {parameter.maximum}"
                )

    @property
    def names(self) -> list[str]:
        return [
            parameter.name
            for parameter in self.parameters
        ]

    @property
    def lower_bounds(self) -> list[float]:
        return [
            float(parameter.minimum)
            for parameter in self.parameters
        ]

    @property
    def upper_bounds(self) -> list[float]:
        return [
            float(parameter.maximum)
            for parameter in self.parameters
        ]

    @property
    def start_values(self) -> list[float]:
        return [
            float(parameter.start_value)
            for parameter in self.parameters
        ]

    def vector_to_parameters(
        self,
        vector: Sequence[float],
    ) -> dict[str, float]:
        if len(vector) != len(self.names):
            raise ValueError(
                "Die Länge des Parametervektors stimmt "
                "nicht mit dem Parameterraum überein."
            )

        return {
            name: float(value)
            for name, value in zip(self.names, vector)
        }

    def parameters_to_vector(
        self,
        parameters: dict[str, float],
    ) -> list[float]:
        return [
            float(parameters[name])
            for name in self.names
        ]