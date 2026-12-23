"""Normalize roster position abbreviations for rules and injury logic."""

from __future__ import annotations


def normalize_pos(abbr: str | None) -> str:
    code = (abbr or "").strip().upper()
    if code in {"PG", "SG", "G"}:
        return "G"
    if code in {"SF", "PF", "F"}:
        return "F"
    if code == "C":
        return "C"
    return code


def is_guard(abbr: str | None) -> bool:
    return normalize_pos(abbr) == "G"


def is_center(abbr: str | None) -> bool:
    return normalize_pos(abbr) == "C"


def likely_starter(
    position: str,
    name: str,
    leaders: dict[str, str],
    player: dict[str, object] | None = None,
) -> bool:
    if player and player.get("starter"):
        return True
    if not name:
        return False
    pos = normalize_pos(position)
    if pos == "G" and name == leaders.get("leading_playmaker"):
        return True
    if pos == "C" and name == leaders.get("leading_rebounder"):
        return True
    return name == leaders.get("leading_scorer")