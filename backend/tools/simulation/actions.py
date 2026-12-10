"""Aura Lab — a Monte Carlo simulation engine.

This is pure algorithm code, NOT the AI. The AI hands it a *spec* (what to
simulate); the engine runs thousands of trials and returns a statistical
summary. The AI never runs the loop itself.

Spec format (a dict):
    {
      "runs": 10000,                      # number of trials (capped)
      "variables": [                      # random inputs, sampled per trial
        {"name": "x", "dist": "uniform", "low": 0, "high": 1},
        {"name": "y", "dist": "normal",  "mean": 10, "std": 2},
        {"name": "z", "dist": "choice",  "values": [1, 2, 3], "p": [0.2, 0.3, 0.5]}
      ],
      "formula": "x * y + z",             # expression over the variables
      "percentiles": [5, 25, 50, 75, 95]  # optional, default below
    }

The formula is evaluated with a restricted, vectorized AST interpreter — only
arithmetic, comparisons, and a small whitelist of math functions are allowed.
No Python `eval`, no attribute access, no imports, no arbitrary code.
"""

from __future__ import annotations

import ast
import math
from typing import Any, Dict, List

import numpy as np

MAX_RUNS = 1_000_000
DEFAULT_RUNS = 10_000
DEFAULT_PERCENTILES = [1, 5, 25, 50, 75, 95, 99]

# Whitelisted math functions usable inside a formula (all vectorized over numpy).
_FUNCS = {
    "abs": np.abs,
    "min": np.minimum,
    "max": np.maximum,
    "sqrt": np.sqrt,
    "exp": np.exp,
    "log": np.log,
    "log10": np.log10,
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "floor": np.floor,
    "ceil": np.ceil,
    "round": np.round,
    "pow": np.power,
    "clip": np.clip,
}

# Comparison / logical operators that evaluate element-wise.
_CMP = {
    ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b,
    ast.Gt: lambda a, b: a > b,
    ast.GtE: lambda a, b: a >= b,
    ast.Eq: lambda a, b: a == b,
    ast.NotEq: lambda a, b: a != b,
}


class LabError(Exception):
    """Raised for invalid specs (bad distribution, unsafe formula, etc.)."""


def _sample(dist: str, params: Dict[str, Any], n: int, rng: np.random.Generator) -> np.ndarray:
    d = (dist or "").lower()

    if d in ("uniform", "rand"):
        low = float(params.get("low", 0.0))
        high = float(params.get("high", 1.0))
        return rng.uniform(low, high, n)

    if d in ("normal", "gaussian"):
        mean = float(params.get("mean", 0.0))
        std = float(params.get("std", 1.0))
        return rng.normal(mean, std, n)

    if d == "lognormal":
        mean = float(params.get("mean", 0.0))
        std = float(params.get("std", 1.0))
        return rng.lognormal(mean, std, n)

    if d in ("exponential", "exp"):
        scale = float(params.get("scale", 1.0))
        return rng.exponential(scale, n)

    if d in ("integers", "randint"):
        low = int(params.get("low", 0))
        high = int(params.get("high", 1))
        return rng.integers(low, high, n)

    if d == "poisson":
        lam = float(params.get("lam", params.get("mean", 1.0)))
        return rng.poisson(lam, n)

    if d == "binomial":
        count = int(params.get("n", 1))
        p = float(params.get("p", 0.5))
        return rng.binomial(count, p, n)

    if d == "bernoulli":
        p = float(params.get("p", 0.5))
        return (rng.random(n) < p).astype(float)

    if d == "triangular":
        low = float(params.get("low", 0.0))
        mode = float(params.get("mode", params.get("peak", 0.5)))
        high = float(params.get("high", 1.0))
        return rng.triangular(low, mode, high, n)

    if d == "beta":
        a = float(params.get("a", params.get("alpha", 2.0)))
        b = float(params.get("b", params.get("beta", 2.0)))
        return rng.beta(a, b, n)

    if d in ("choice", "select"):
        values = params.get("values")
        if not isinstance(values, list) or not values:
            raise LabError("choice distribution needs a non-empty 'values' list")
        p = params.get("p")
        probs = [float(x) for x in p] if isinstance(p, list) else None
        idx = rng.choice(len(values), n, p=probs)
        return np.array([values[i] for i in idx], dtype=float)

    if d in ("constant", "fixed"):
        return np.full(n, float(params.get("value", 0.0)))

    raise LabError(f"unknown distribution '{dist}'")


# ----------------------------- safe formula eval ---------------------------

def _eval_node(node: ast.AST, env: Dict[str, np.ndarray]) -> np.ndarray:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, env)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise LabError("only numeric constants are allowed in a formula")
        return np.full_like(next(iter(env.values())), float(node.value))

    if isinstance(node, ast.Name):
        if node.id not in env:
            raise LabError(f"unknown variable '{node.id}' in formula")
        return env[node.id]

    if isinstance(node, ast.BinOp):
        a = _eval_node(node.left, env)
        b = _eval_node(node.right, env)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.Div):
            with np.errstate(divide="ignore", invalid="ignore"):
                return a / b
        if isinstance(node.op, ast.Pow):
            with np.errstate(invalid="ignore"):
                return np.power(a, b)
        if isinstance(node.op, ast.Mod):
            return np.mod(a, b)
        raise LabError("unsupported operator in formula")

    if isinstance(node, ast.UnaryOp):
        v = _eval_node(node.operand, env)
        if isinstance(node.op, ast.UAdd):
            return +v
        if isinstance(node.op, ast.USub):
            return -v
        if isinstance(node.op, ast.Not):
            return np.logical_not(v)
        raise LabError("unsupported unary operator in formula")

    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, env)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval_node(comparator, env)
            fn = _CMP.get(type(op))
            if fn is None:
                raise LabError("unsupported comparison in formula")
            left = fn(left, right)
        return left

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCS:
            raise LabError("only whitelisted math functions are allowed")
        args = [_eval_node(a, env) for a in node.args]
        return _FUNCS[node.func.id](*args)

    raise LabError(f"unsupported expression element: {type(node).__name__}")


def _evaluate(formula: str, env: Dict[str, np.ndarray]) -> np.ndarray:
    try:
        tree = ast.parse(formula, mode="eval")
    except SyntaxError as e:
        raise LabError(f"invalid formula syntax: {e}")
    return _eval_node(tree, env)


# --------------------------------- driver ----------------------------------

def run(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Run a Monte Carlo simulation described by `spec`; return a summary."""
    if not isinstance(spec, dict):
        raise LabError("spec must be an object")

    try:
        runs = int(spec.get("runs", DEFAULT_RUNS))
    except Exception:
        runs = DEFAULT_RUNS
    if runs < 1:
        raise LabError("'runs' must be >= 1")
    runs = min(runs, MAX_RUNS)

    variables = spec.get("variables")
    if not isinstance(variables, list) or not variables:
        raise LabError("'variables' must be a non-empty list")

    formula = spec.get("formula")
    if not isinstance(formula, str) or not formula.strip():
        raise LabError("'formula' is required")

    pct = spec.get("percentiles", DEFAULT_PERCENTILES)
    try:
        pct = sorted({float(p) for p in pct})
    except Exception:
        pct = DEFAULT_PERCENTILES

    seed = spec.get("seed")
    rng = np.random.default_rng(int(seed) if seed is not None else None)

    # Sample every variable across all trials (vectorized).
    env: Dict[str, np.ndarray] = {}
    sampled: Dict[str, Dict[str, Any]] = {}
    for var in variables:
        if not isinstance(var, dict) or not var.get("name"):
            raise LabError("each variable needs a 'name'")
        name = str(var["name"])
        if name in env:
            raise LabError(f"duplicate variable name '{name}'")
        dist = var.get("dist", "uniform")
        params = {k: v for k, v in var.items() if k not in ("name", "dist")}
        arr = _sample(dist, params, runs, rng).astype(float)
        env[name] = arr
        sampled[name] = {
            "dist": dist,
            "mean": float(np.mean(arr)),
            "std": float(np.std(arr)),
            "min": float(np.min(arr)),
            "max": float(np.max(arr)),
        }

    # Evaluate the formula over all trials.
    out = _evaluate(formula, env)
    out = np.asarray(out, dtype=float)
    finite = out[np.isfinite(out)]
    if finite.size == 0:
        raise LabError("formula produced no finite values")

    summary: Dict[str, Any] = {
        "ok": True,
        "runs": int(runs),
        "formula": formula,
        "result": {
            "count": int(finite.size),
            "mean": float(np.mean(finite)),
            "std": float(np.std(finite)),
            "min": float(np.min(finite)),
            "max": float(np.max(finite)),
            "percentiles": {f"p{p:g}": float(np.percentile(finite, p)) for p in pct},
        },
        "inputs": sampled,
    }

    # A compact histogram so the AI can describe the shape of the distribution.
    hist, edges = np.histogram(finite, bins=10)
    summary["result"]["histogram"] = {
        "counts": [int(c) for c in hist],
        "bin_edges": [round(float(e), 6) for e in edges],
    }
    return summary


def dispatch(a: Dict[str, Any]) -> Dict[str, Any]:
    """Entry point used by automation.run_action. Accepts either a full spec or
    a single 'spec' sub-object."""
    spec = a.get("spec") if isinstance(a.get("spec"), dict) else a
    try:
        return run(spec)
    except LabError as e:
        return {"ok": False, "error": f"lab: {e}"}
    except Exception as e:  # pragma: no cover - defensive
        return {"ok": False, "error": f"lab: {e}"}