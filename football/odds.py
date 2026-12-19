"""Convert public moneyline prices into implied probabilities."""

from __future__ import annotations


def american_to_decimal(raw: str | int | float | None) -> float | None:
    if raw is None or raw == "":
        return None
    text = str(raw).strip().replace("+", "")
    try:
        value = float(text)
    except ValueError:
        return None
    if value == 0:
        return None
    if value > 0:
        return 1.0 + value / 100.0
    return 1.0 + 100.0 / abs(value)


def implied_probs(home: float | None, draw: float | None, away: float | None) -> dict[str, float] | None:
    decimals = {"home": home, "draw": draw, "away": away}
    if any(v is None or v <= 1 for v in decimals.values()):
        return None
    raw = {k: 1.0 / v for k, v in decimals.items()}
    total = sum(raw.values())
    if total <= 0:
        return None
    return {k: raw[k] / total for k in raw}


def overround(home: float | None, draw: float | None, away: float | None) -> float | None:
    decimals = [home, draw, away]
    if any(v is None or v <= 1 for v in decimals):
        return None
    return sum(1.0 / v for v in decimals) - 1.0
