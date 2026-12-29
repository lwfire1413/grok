"""Conditional pregame scenarios for questionable skeleton players."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from nba.model import decide_total, project_matchup
from nba.positions import is_center


def questionable_skeleton(group: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in (group.get("skeleton") or []) + (group.get("rotation") or []):
        if item.get("is_questionable") and (item.get("is_skeleton") or item.get("starter")):
            rows.append(item)
    # Keep unique players, skeleton first.
    seen = set()
    unique = []
    for item in rows:
        name = item.get("player")
        if not name or name in seen:
            continue
        seen.add(name)
        unique.append(item)
    return unique


def mark_out(group: dict[str, Any], names: set[str]) -> dict[str, Any]:
    cloned = deepcopy(group)
    for bucket in ("skeleton", "rotation"):
        for item in cloned.get(bucket) or []:
            if item.get("player") in names:
                item["is_out"] = True
                item["is_questionable"] = False
                if bucket == "rotation" and item not in (cloned.get("skeleton") or []):
                    cloned.setdefault("skeleton", []).append(item)
    return cloned


def scenario_decision(
    away: dict[str, Any],
    home: dict[str, Any],
    away_rest: dict[str, Any],
    home_rest: dict[str, Any],
    away_class: dict[str, Any],
    home_class: dict[str, Any],
    odds: dict[str, Any],
    over_switches: list[str],
    under_switches: list[str],
    away_leaders: dict[str, str],
    home_leaders: dict[str, str],
    away_experience: dict[str, int],
    home_experience: dict[str, int],
) -> dict[str, Any]:
    model = project_matchup(
        away,
        home,
        away_rest,
        home_rest,
        away_class,
        home_class,
        odds,
        away_leaders,
        home_leaders,
        away_experience,
        home_experience,
    )
    decision = decide_total(model, over_switches, under_switches)
    return {
        "main_direction": decision["main_direction"],
        "action": decision["action"],
        "confidence": decision["confidence"],
        "why": decision["why"],
        "model_total": model.get("model_total"),
        "total_edge": model.get("total_edge"),
        "side_view": model.get("side_view"),
    }


def build_scenarios(
    away: dict[str, Any],
    home: dict[str, Any],
    away_rest: dict[str, Any],
    home_rest: dict[str, Any],
    away_class: dict[str, Any],
    home_class: dict[str, Any],
    odds: dict[str, Any],
    over_switches: list[str],
    under_switches: list[str],
    away_leaders: dict[str, str],
    home_leaders: dict[str, str],
    away_experience: dict[str, int],
    home_experience: dict[str, int],
    away_over: float | None = None,
    home_over: float | None = None,
) -> dict[str, Any]:
    pending = questionable_skeleton(away_class) + questionable_skeleton(home_class)
    if not pending:
        return {"frozen": False, "players": [], "if_play": None, "if_out": None}
    names = {str(item.get("player")) for item in pending}
    common = (
        away,
        home,
        away_rest,
        home_rest,
    )
    if_play = scenario_decision(
        *common,
        away_class,
        home_class,
        odds,
        over_switches,
        under_switches,
        away_leaders,
        home_leaders,
        away_experience,
        home_experience,
    )
    out_away = mark_out(away_class, names)
    out_home = mark_out(home_class, names)
    from nba.pregame import structure_switches
    out_over, out_under = structure_switches(away, home, out_away, out_home, odds, away_over, home_over)
    if_out = scenario_decision(
        *common,
        out_away,
        out_home,
        odds,
        out_over,
        out_under,
        away_leaders,
        home_leaders,
        away_experience,
        home_experience,
    )
    return {
        "frozen": True,
        "players": [item.get("player") for item in pending],
        "if_play": if_play,
        "if_out": if_out,
    }
