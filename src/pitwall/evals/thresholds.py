"""Quality gate for CI: compare a run's metrics with the limits in evals/thresholds.json."""

import json
from pathlib import Path

from pydantic import BaseModel, Field

from pitwall.evals.metrics import SetupMetrics


class Thresholds(BaseModel):
    setup: str
    min: dict[str, float] = Field(description="metric name -> lowest passing value (inclusive)")
    max: dict[str, float] = Field(default={}, description="metric name -> highest passing value")
    max_errors: int = 0


def load_thresholds(path: Path) -> Thresholds:
    data = json.loads(path.read_text())
    data = {k: v for k, v in data.items() if not k.startswith("_")}  # "_comment" keys
    thresholds = Thresholds.model_validate(data)
    unknown = (set(thresholds.min) | set(thresholds.max)) - set(SetupMetrics.model_fields)
    if unknown:
        raise ValueError(f"{path}: unknown metrics {sorted(unknown)}")
    return thresholds


def check(thresholds: Thresholds, metrics: list[SetupMetrics]) -> list[str]:
    """Return one line per failed check; an empty list means the gate passed."""
    found = [m for m in metrics if m.setup == thresholds.setup]
    if not found:
        return [f"setup {thresholds.setup!r} was not run"]
    m = found[0]
    failures = []
    if m.n_errors > thresholds.max_errors:
        failures.append(f"{m.n_errors} questions errored (max {thresholds.max_errors})")
    if m.completeness is not None and m.n_unchecked > thresholds.max_errors:
        failures.append(f"{m.n_unchecked} answers weren't checked for what they leave out")
    for name, floor in thresholds.min.items():
        value = getattr(m, name)
        if value is None:
            failures.append(f"{name} was not measured (floor {floor:.3f})")
        elif value < floor:
            failures.append(f"{name} {value:.3f} is below the floor {floor:.3f}")
    for name, ceiling in thresholds.max.items():
        value = getattr(m, name)
        if value is None:
            failures.append(f"{name} was not measured (at most {ceiling:g})")
        elif value > ceiling:
            failures.append(f"{name} {value:g} is above the limit {ceiling:g}")
    return failures
