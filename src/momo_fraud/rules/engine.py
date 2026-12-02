"""Rules engine: evaluates rules.yaml over a feature table (offline) or one row (online)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

RULES_PATH = Path(__file__).with_name("rules.yaml")


@dataclass(frozen=True)
class Rule:
    name: str
    description: str
    when: str
    weight: float


def load_rules(path: Path = RULES_PATH) -> list[Rule]:
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [Rule(**r) for r in cfg["rules"]]


def evaluate(features: pd.DataFrame, rules: list[Rule] | None = None) -> pd.DataFrame:
    """Return one boolean column per rule plus rule_score and rules_hit for each row."""
    rules = rules or load_rules()
    hits = pd.DataFrame(index=features.index)
    for r in rules:
        hits[r.name] = features.eval(r.when).astype(bool)
    weights = np.array([r.weight for r in rules])
    matrix = hits.to_numpy()
    score = (matrix * weights).max(axis=1) if len(rules) else np.zeros(len(features))
    # Tie-break equal rule scores by amount, so bigger exposures are reviewed first
    tie = np.minimum(features["amount_usd"].to_numpy(), 1e5) / 1e7
    hits["rule_score"] = np.where(score > 0, score + tie, 0.0)
    names = np.array([r.name for r in rules])
    hits["rules_hit"] = [",".join(names[row]) for row in matrix]
    return hits


class CompiledRules:
    """Rules compiled once into Python bytecode, for scoring one transaction in microseconds.

    The rule expressions use plain Python syntax (and, or, ==, <), so the same text works in
    pandas.eval (offline, whole table) and here (online, one dict). Only feature names are
    visible to the expressions: no builtins, so a rule file cannot run arbitrary code.
    """

    def __init__(self, rules: list[Rule] | None = None):
        self.rules = rules or load_rules()
        self._code = [compile(r.when, f"<rule {r.name}>", "eval") for r in self.rules]

    def fired(self, features: dict[str, float]) -> list[Rule]:
        env = {"__builtins__": {}}
        return [r for r, c in zip(self.rules, self._code, strict=True) if eval(c, env, features)]


def evaluate_one(features: dict[str, float], rules: list[Rule] | None = None) -> list[Rule]:
    """Rules that fire for a single transaction (simple version; the API uses CompiledRules)."""
    return CompiledRules(rules).fired(features)
