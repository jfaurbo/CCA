"""Parametric range/distribution metadata containers.

Structures model parameters with nominal values, physical bounds, units, and
assumption traceability IDs so stochastic sweeps (e.g., Monte Carlo) can be
layered in at a later stage without rewriting the deterministic core math.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class ParamRange:
    """Bounded parameter specification with traceability metadata."""

    key: str
    label: str
    value: float
    min_val: float
    max_val: float
    step: float
    unit: str
    assumption_id: str
    description: str
    tooltip: str = ""
    distribution: str = "triangular"  # Metadata hint for future stages only

    def clamp(self, raw_value: float) -> float:
        """Clamp an input scalar to [min_val, max_val]."""
        return max(self.min_val, min(self.max_val, raw_value))

    def to_dict(self) -> dict[str, Any]:
        """Serialize parameter specification for UI and API schema consumers."""
        d = asdict(self)
        if not d["tooltip"]:
            d["tooltip"] = d["description"]
        return d
