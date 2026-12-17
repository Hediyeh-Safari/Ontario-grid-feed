"""Shared solver wrapper: one place that runs HiGHS and checks the result."""

from __future__ import annotations

import pyomo.environ as pyo


class SolveError(RuntimeError):
    """Raised when HiGHS is missing or does not return an optimal solution."""


def solve(model: pyo.ConcreteModel) -> dict:
    solver = pyo.SolverFactory("appsi_highs")
    if not solver.available(exception_flag=False):
        raise SolveError("HiGHS is not available. Install highspy.")
    result = solver.solve(model, load_solutions=False)
    condition = result.solver.termination_condition
    if condition != pyo.TerminationCondition.optimal:
        raise SolveError(f"Solver stopped with status: {condition}")
    model.solutions.load_from(result)
    seconds = getattr(result.solver, "wall_time", None) or 0.0
    return {
        "status": str(condition),
        "objective": float(pyo.value(model.obj)),
        "solve_seconds": float(seconds),
    }
