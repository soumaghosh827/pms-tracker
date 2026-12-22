"""Security rows to PMS and company totals, with exclusions."""
from __future__ import annotations

from dataclasses import dataclass, field

from .models import EngineResult


@dataclass(frozen=True)
class Exclusion:
    pms: str
    security: str
    reason: str


@dataclass
class Totals:
    realised_ltcg: float = 0.0
    realised_stcg: float = 0.0
    notional_closing: float = 0.0
    notional_movement: float = 0.0
    reversal: float = 0.0

    def add(self, ltcg, stcg, closing, movement, reversal) -> None:
        self.realised_ltcg += ltcg
        self.realised_stcg += stcg
        self.notional_closing += closing or 0.0
        self.notional_movement += movement or 0.0
        self.reversal += reversal or 0.0


@dataclass
class CompanyReport:
    by_pms: dict[str, Totals] = field(default_factory=dict)
    company: Totals = field(default_factory=Totals)
    exclusions: list[Exclusion] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "PROVISIONAL" if self.exclusions else "FINAL"


def rollup(results: dict[str, EngineResult], quarter: str) -> CompanyReport:
    report = CompanyReport()
    for pms, result in results.items():
        totals = report.by_pms[pms] = Totals()
        for sec, reasons in sorted(result.held.items()):
            report.exclusions.append(Exclusion(pms, sec, "; ".join(sorted(reasons))))
        for r in result.quarters:
            if r.quarter != quarter:
                continue
            values = (r.ltcg, r.stcg, r.notional_closing, r.notional_movement, r.reversal)
            totals.add(*values)
            report.company.add(*values)
            if None in values[2:]:
                report.exclusions.append(Exclusion(pms, r.security, "rate missing: notional and reversal excluded"))
    return report
