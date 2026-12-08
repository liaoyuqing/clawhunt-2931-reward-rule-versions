"""JSON Schema validation for rule_json, plus integer-only and ladder invariants."""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "reward_rule.schema.json"
DEFAULT_PROTECTION_DAYS = 90
DEFAULT_CLAWBACK_DAYS = 90


class RuleJsonError(ValueError):
    """Raised with a list of {path, message} entries (JSON-pointer-ish paths)."""

    def __init__(self, errors: list[dict[str, str]]) -> None:
        self.errors = errors
        super().__init__("; ".join(f"{e['path']}: {e['message']}" for e in errors))


@lru_cache(maxsize=1)
def load_schema() -> dict[str, Any]:
    with SCHEMA_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    schema = load_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _format_path(parts: Any) -> str:
    path = "$"
    for part in parts:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}"
    return path


def _float_paths(value: Any, path: str = "$") -> Iterator[str]:
    """Yield a path for every JSON float, anywhere in the payload."""
    if isinstance(value, float):
        yield path
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _float_paths(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _float_paths(item, f"{path}[{index}]")


def _tier_errors(rule: dict[str, Any]) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    raw_tiers = rule.get("annual_tiers") or []
    # Keep the original payload position so error paths point at what the caller sent,
    # even when the ladder arrives out of order.
    ranked = sorted(
        enumerate(raw_tiers),
        key=lambda pair: (
            pair[1].get("min_count", 0),
            pair[1].get("max_count") if pair[1].get("max_count") is not None else 10**9,
        ),
    )
    positions = [position for position, _ in ranked]
    tiers = [tier for _, tier in ranked]
    if not tiers:
        return errors
    if tiers[0].get("min_count") != 0:
        errors.append(
            {
                "path": f"$.annual_tiers[{positions[0]}].min_count",
                "message": "tier ladder must start at min_count = 0",
            }
        )
    for index in range(1, len(tiers)):
        previous = tiers[index - 1]
        current = tiers[index]
        if previous.get("max_count") is None:
            errors.append(
                {
                    "path": f"$.annual_tiers[{positions[index - 1]}].max_count",
                    "message": "only the last tier may be open-ended (max_count = null)",
                }
            )
            continue
        expected = previous["max_count"] + 1
        if current.get("min_count") != expected:
            errors.append(
                {
                    "path": f"$.annual_tiers[{positions[index]}].min_count",
                    "message": f"tiers must be contiguous after sorting: expected min_count = {expected}",
                }
            )
    if tiers[-1].get("max_count") is not None:
        errors.append(
            {
                "path": f"$.annual_tiers[{positions[-1]}].max_count",
                "message": "the last tier must be open-ended (max_count = null) so every count has a multiplier",
            }
        )
    return errors


def _product_errors(rule: dict[str, Any]) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    seen: dict[str, int] = {}
    for index, product in enumerate(rule.get("products") or []):
        code = product.get("product_code")
        if code in seen:
            errors.append(
                {
                    "path": f"$.products[{index}].product_code",
                    "message": f"duplicate product_code '{code}' (first seen at index {seen[code]})",
                }
            )
        else:
            seen[code] = index
    return errors


def _check_integers_only(rule: Any) -> None:
    float_paths = list(_float_paths(rule))
    if float_paths:
        raise RuleJsonError(
            [
                {
                    "path": path,
                    "message": (
                        "float is not allowed; send an integer instead "
                        "(money in fen, rates in basis points)"
                    ),
                }
                for path in float_paths
            ]
        )


def normalize_rule_json(rule: dict[str, Any]) -> dict[str, Any]:
    """Deep-copy, apply documented defaults, and store tiers in ascending order."""
    normalized = copy.deepcopy(rule)
    normalized.setdefault("protection_days", DEFAULT_PROTECTION_DAYS)
    normalized.setdefault("clawback_days", DEFAULT_CLAWBACK_DAYS)
    normalized["annual_tiers"] = sorted(
        normalized.get("annual_tiers") or [],
        key=lambda tier: tier.get("min_count", 0),
    )
    return normalized


def validate_rule_json(rule: Any) -> dict[str, Any]:
    """Validate and normalise rule_json; raise RuleJsonError with exact paths."""
    if not isinstance(rule, dict):
        raise RuleJsonError(
            [{"path": "$", "message": "rule_json must be a JSON object"}]
        )
    _check_integers_only(rule)

    schema_errors: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for error in _validator().iter_errors(rule):
        item = {
            "path": _format_path(error.absolute_path),
            "message": error.message,
        }
        key = (item["path"], item["message"])
        if key in seen:
            continue
        seen.add(key)
        schema_errors.append(item)
    if schema_errors:
        raise RuleJsonError(schema_errors)

    semantic_errors = _tier_errors(rule) + _product_errors(rule)
    if semantic_errors:
        raise RuleJsonError(semantic_errors)

    return normalize_rule_json(rule)
