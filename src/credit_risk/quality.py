"""Data quality gate between silver and gold.

The job does not fail when a batch is messy. Instead the gate measures how much
of the batch was quarantined and hands a decision to the job, which then routes
to gold (pass) or to an alert task (fail). Keeping the logic here, as plain
functions, means it is tested on a laptop and the notebook only wires it up.
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_MAX_QUARANTINE_RATE = 0.05


@dataclass(frozen=True)
class GateResult:
    table: str
    rows_in: int
    rows_quarantined: int
    rate: float
    passed: bool

    @property
    def reason(self) -> str:
        pct = f"{self.rate:.1%}"
        if self.passed:
            return f"{self.table}: {pct} quarantined, within limit"
        return f"{self.table}: {pct} quarantined, above limit"


def quarantine_rate(rows_in: int, rows_quarantined: int) -> float:
    """Share of incoming rows that were set aside. Zero rows in counts as zero."""
    if rows_in < 0 or rows_quarantined < 0:
        raise ValueError("row counts cannot be negative")
    if rows_quarantined > rows_in:
        raise ValueError("cannot quarantine more rows than arrived")
    return 0.0 if rows_in == 0 else rows_quarantined / rows_in


def evaluate(
    counts: dict[str, tuple[int, int]],
    max_rate: float = DEFAULT_MAX_QUARANTINE_RATE,
) -> list[GateResult]:
    """counts maps table name to (rows_in, rows_quarantined)."""
    if not 0 <= max_rate <= 1:
        raise ValueError("max_rate must be between 0 and 1")
    results = []
    for table, (rows_in, rows_q) in sorted(counts.items()):
        rate = quarantine_rate(rows_in, rows_q)
        results.append(GateResult(table, rows_in, rows_q, rate, rate <= max_rate))
    return results


def decision(results: list[GateResult]) -> str:
    """'pass' only if every table is within the limit. The job compares this string."""
    return "pass" if results and all(r.passed for r in results) else "fail"


def summary(results: list[GateResult]) -> str:
    """One line per failing table, used in the alert message and run output."""
    failing = [r.reason for r in results if not r.passed]
    return "; ".join(failing) if failing else "all tables within limit"
