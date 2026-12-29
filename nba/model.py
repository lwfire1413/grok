"""Our own pregame projection. Market lines are对照, not the conclusion."""

from __future__ import annotations

from typing import Any

from nba.positions import is_center, is_guard, normalize_pos
from nba.recommendation import player_point_adjustment

HOME_COURT = 2.5
TOTAL_EDGE = 3.0
SPREAD_EDGE = 2.5
CENTER_OUT = 3.0
GUARD_OUT = 2.0
OTHER_OUT = 1.5
SECONDARY_OUT = 1.0
MAX_TEAM_INJURY_PENALTY = 6.0
BACK_TO_BACK = 1.5


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def injury_penalty(
    group: dict[str, Any],
    leaders: dict[str, str] | None = None,
    experience: dict[str, int] | None = None,
) -> tuple[float, list[str]]:
    missing = [item for item in group.get("skeleton") or [] if item.get("is_out")]
    if not missing:
        return 0.0, []
    leaders = leaders or {}
    experience = experience or {}
    ranked = []
    for item in missing:
        name = item.get("player") or ""
        score = 0
        if name and name in {leaders.get("leading_scorer"), leaders.get("leading_rebounder"), leaders.get("leading_playmaker")}:
            score += 4
        if item.get("starter"):
            score += 2
        if is_center(item.get("position")):
            score += 1
        # More NBA experience breaks ties so a longer-tenured center is preferred over a newer backup.
        tie = experience.get(name) or 0
        ranked.append((score, tie, item))
    ranked.sort(key=lambda pair: (pair[0], pair[1]), reverse=True)
    primary = ranked[0][2]
    position = normalize_pos(primary.get("position") or "")
    name = primary.get("player") or "未知球员"
    if is_center(position):
        primary_pts = CENTER_OUT
        role = "内线"
    elif is_guard(position):
        primary_pts = GUARD_OUT
        role = "后卫"
    else:
        primary_pts = OTHER_OUT
        role = "骨架"
    notes = [f"{name} {role}主缺阵，预期得分下调 {primary_pts:.1f}"]
    penalty = primary_pts
    extras = [item for item in missing if item is not primary]
    for item in extras:
        if penalty >= MAX_TEAM_INJURY_PENALTY:
            notes.append("伤病扣分已达单场封顶，其余缺阵不再叠加")
            break
        extra_name = item.get("player") or "未知球员"
        extra_pos = normalize_pos(item.get("position") or "")
        if is_center(extra_pos):
            extra_role = "内线"
        elif is_guard(extra_pos):
            extra_role = "后卫"
        else:
            extra_role = "骨架"
        add = min(SECONDARY_OUT, MAX_TEAM_INJURY_PENALTY - penalty)
        penalty += add
        notes.append(f"{extra_name} {extra_role}缺阵，叠加扣分 {add:.1f}")
    return penalty, notes


def project_matchup(
    away: dict[str, Any],
    home: dict[str, Any],
    away_rest: dict[str, Any],
    home_rest: dict[str, Any],
    away_class: dict[str, Any],
    home_class: dict[str, Any],
    odds: dict[str, Any],
    away_leaders: dict[str, str] | None = None,
    home_leaders: dict[str, str] | None = None,
    away_experience: dict[str, int] | None = None,
    home_experience: dict[str, int] | None = None,
    player_view: dict[str, Any] | None = None,
) -> dict[str, Any]:
    away_pace = _num(away.get("avg_possessions"))
    home_pace = _num(home.get("avg_possessions"))
    away_ortg = _num(away.get("ortg"))
    home_ortg = _num(home.get("ortg"))
    away_drtg = _num(away.get("drtg"))
    home_drtg = _num(home.get("drtg"))
    missing = []
    if None in {away_pace, home_pace, away_ortg, home_ortg, away_drtg, home_drtg}:
        missing.append("效率或节奏不足，模型预期未生成")
        return {
            "ready": False,
            "missing": missing,
            "model_total": None,
            "model_margin_home": None,
            "total_edge": None,
            "spread_edge": None,
            "total_view": "观望",
            "side_view": "观望",
            "notes": missing,
        }

    pace = (away_pace + home_pace) / 2
    away_pts = pace * ((away_ortg + home_drtg) / 2) / 100
    home_pts = pace * ((home_ortg + away_drtg) / 2) / 100
    notes = [
        f"预期节奏 {pace:.1f}",
        f"客队攻防对位后预期 {away_pts:.1f} 分，主队 {home_pts:.1f} 分",
    ]

    away_penalty, away_notes = injury_penalty(away_class, away_leaders, away_experience)
    home_penalty, home_notes = injury_penalty(home_class, home_leaders, home_experience)
    away_pts -= away_penalty
    home_pts -= home_penalty
    notes.extend(f"客队 {item}" for item in away_notes)
    notes.extend(f"主队 {item}" for item in home_notes)

    if away_rest.get("b2b"):
        away_pts -= BACK_TO_BACK
        notes.append(f"客队背靠背，预期得分下调 {BACK_TO_BACK:.1f}")
    if home_rest.get("b2b"):
        home_pts -= BACK_TO_BACK
        notes.append(f"主队背靠背，预期得分下调 {BACK_TO_BACK:.1f}")

    away_player_adj, home_player_adj, margin_adj, player_notes = player_point_adjustment(player_view)
    if away_player_adj or home_player_adj:
        away_pts += away_player_adj
        home_pts += home_player_adj
        notes.extend(f"球员体系：{item}" for item in player_notes)

    home_pts += HOME_COURT / 2
    away_pts -= HOME_COURT / 2
    notes.append(f"主场修正 {HOME_COURT:.1f} 分")

    model_total = away_pts + home_pts
    model_margin_home = home_pts - away_pts
    market_total = _num(odds.get("total_close"))
    market_spread = _num(odds.get("spread_home_close"))
    total_edge = None if market_total is None else model_total - market_total
    # spread_home_close is the home line: -5.5 means home favored by 5.5.
    # Positive spread_edge means our model likes the home side more than the market.
    spread_edge = None if market_spread is None else model_margin_home + market_spread

    total_view = "观望"
    if total_edge is not None and total_edge >= TOTAL_EDGE:
        total_view = "大球"
    elif total_edge is not None and total_edge <= -TOTAL_EDGE:
        total_view = "小球"

    side_view = "观望"
    if spread_edge is not None and spread_edge >= SPREAD_EDGE:
        side_view = "主队"
    elif spread_edge is not None and spread_edge <= -SPREAD_EDGE:
        side_view = "客队"

    if market_total is None:
        notes.append("公开总分盘口缺失，总分只保留模型预期")
    elif total_edge is not None:
        notes.append(f"模型总分 {model_total:.1f}，盘口 {market_total:.1f}，差值 {total_edge:+.1f}")
    market_home_margin = None if market_spread is None else -market_spread
    if market_spread is None:
        notes.append("公开让分盘口缺失，让分倾向只保留模型分差")
    elif spread_edge is not None:
        notes.append(
            f"模型主队净胜 {model_margin_home:+.1f}，盘口隐含主队净胜 {market_home_margin:+.1f}，差值 {spread_edge:+.1f}"
        )

    return {
        "ready": True,
        "missing": [],
        "pace": pace,
        "away_pts": away_pts,
        "home_pts": home_pts,
        "model_total": model_total,
        "model_margin_home": model_margin_home,
        "market_total": market_total,
        "market_spread_home": market_spread,
        "market_home_margin": market_home_margin,
        "total_edge": total_edge,
        "spread_edge": spread_edge,
        "total_view": total_view,
        "side_view": side_view,
        "notes": notes,
    }


def decide_total(model: dict[str, Any], over_switches: list[str], under_switches: list[str]) -> dict[str, str]:
    if not model.get("ready") or model.get("market_total") is None:
        return {"main_direction": "观望", "confidence": "低", "action": "观望", "why": "模型或盘口不足，主方向不升级"}
    view = model.get("total_view") or "观望"
    if view == "大球" and len(under_switches) >= 2:
        return {"main_direction": "观望", "confidence": "低", "action": "观望", "why": "模型偏大，但小球结构开关同时成立，先观望"}
    if view == "小球" and len(over_switches) >= 2:
        return {"main_direction": "观望", "confidence": "低", "action": "观望", "why": "模型偏小，但大球结构开关同时成立，先观望"}
    if view == "观望":
        return {"main_direction": "观望", "confidence": "低", "action": "观望", "why": "模型与盘口差值不足 3 分，不升级方向"}
    support = over_switches if view == "大球" else under_switches
    confidence = "中" if support else "低"
    action = "轻仓" if support else "观察"
    why = f"模型相对盘口偏向{view}" + ("，结构开关同向" if support else "，结构未同向，方向保留但降置信度")
    return {"main_direction": view, "confidence": confidence, "action": action, "why": why}
