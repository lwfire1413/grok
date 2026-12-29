"""In-game tracking signals from live box scores."""

from __future__ import annotations

from typing import Any

from nba.positions import is_guard
from nba.pregame import estimate_possessions, parse_line, parse_made_attempted


def pct(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace("%", ""))
    except ValueError:
        return None


def number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def half_total(game: dict[str, Any]) -> float | None:
    away = (game.get("away") or {}).get("periods") or []
    home = (game.get("home") or {}).get("periods") or []
    if len(away) < 2 or len(home) < 2:
        return None
    try:
        return float(away[0]) + float(away[1]) + float(home[0]) + float(home[1])
    except ValueError:
        return None


def clock_minutes(clock: Any) -> float:
    text = str(clock or "").strip()
    if not text:
        return 0.0
    if ":" in text:
        minutes, seconds = text.split(":", 1)
        try:
            return int(minutes) + float(seconds) / 60
        except ValueError:
            return 0.0
    try:
        value = float(text)
    except ValueError:
        return 0.0
    # ESPN switches to decimal seconds in the final minute, e.g. 32.4 or 0.0.
    if value <= 60:
        return value / 60
    return value


def remaining_minutes(game: dict[str, Any], point: str) -> float:
    if point == "半场":
        return 24.0
    period = int(game.get("period") or 0)
    clock = clock_minutes(game.get("clock"))
    if period <= 0:
        return 48.0
    if period <= 4:
        return max(0.0, (4 - period) * 12.0 + clock)
    return clock


def side_possessions(box_side: dict[str, Any]) -> float | None:
    fg = parse_made_attempted(box_side.get("fieldGoalsMade-fieldGoalsAttempted"))
    ft = parse_made_attempted(box_side.get("freeThrowsMade-freeThrowsAttempted"))
    if not fg or not ft:
        return None
    orb = parse_line(box_side.get("offensiveRebounds")) or 0.0
    tov = parse_line(box_side.get("totalTurnovers")) or parse_line(box_side.get("turnovers")) or 0.0
    return estimate_possessions(fg[1], orb, tov, ft[1])


def game_pace(game: dict[str, Any]) -> dict[str, Any]:
    box = game.get("box") or {}
    away = side_possessions(box.get("away") or {})
    home = side_possessions(box.get("home") or {})
    if away is None or home is None:
        return {"away_poss": None, "home_poss": None, "game_poss": None}
    return {"away_poss": away, "home_poss": home, "game_poss": (away + home) / 2}


def checkpoint(game: dict[str, Any]) -> str:
    detail = str(game.get("detail") or "")
    period = int(game.get("period") or 0)
    if game.get("state") == "pre":
        return "赛前"
    if "halftime" in detail.lower() or (game.get("state") == "in" and period == 2 and str(game.get("clock") or "") in {"0.0", "0:00"}):
        return "半场"
    if period <= 1:
        return "第一节"
    if period == 2:
        return "第二节"
    if period == 3:
        return "第三节"
    if period == 4:
        return "第四节"
    if period > 4:
        return f"加时{period - 4}"
    return "赛中"


def evaluate_live(game: dict[str, Any], locked: dict[str, Any] | None = None) -> dict[str, Any]:
    box = game.get("box") or {}
    away_box = box.get("away") or {}
    home_box = box.get("home") or {}
    away_fg = pct(away_box.get("fieldGoalPct"))
    home_fg = pct(home_box.get("fieldGoalPct"))
    away_tp = pct(away_box.get("threePointFieldGoalPct"))
    home_tp = pct(home_box.get("threePointFieldGoalPct"))
    away_tov = number(away_box.get("turnovers"))
    home_tov = number(home_box.get("turnovers"))
    pace = game_pace(game)
    away_score = number((game.get("away") or {}).get("score"))
    home_score = number((game.get("home") or {}).get("score"))
    total = None if away_score is None or home_score is None else away_score + home_score
    margin = None if away_score is None or home_score is None else abs(away_score - home_score)
    finished = game.get("state") == "post" or bool(game.get("completed"))
    point = "完场" if finished else checkpoint(game)
    signals = []
    risks = []
    action = "复盘" if finished else "继续观察"
    half = half_total(game)
    line = ((locked or {}).get("odds") or {}).get("total_close")
    remaining = None
    per_period = None
    if not finished and total is not None and line is not None:
        remaining = float(line) - float(total)
        left_minutes = remaining_minutes(game, point)
        if left_minutes > 0:
            per_minute = remaining / left_minutes
            baseline = float(line) / 48
            per_period = per_minute * 12
            if per_minute >= baseline + 0.5:
                signals.append(f"按剩余时间折算，每分钟需 {per_minute:.2f} 分，高于赛前每分钟 {baseline:.2f} 分")
            elif per_minute <= baseline - 0.5:
                signals.append(f"按剩余时间折算，每分钟需 {per_minute:.2f} 分，低于赛前每分钟 {baseline:.2f} 分")
    if not finished and point in {"半场", "第三节", "第四节", "加时1", "加时2"} and half is not None:
        hot_half = line is not None and half > (float(line) / 2)
        cold_shooting = (
            away_fg is not None and home_fg is not None and away_fg < 43 and home_fg < 43
            and away_tp is not None and home_tp is not None and away_tp < 35 and home_tp < 35
        )
        many_tov = (away_tov is not None and away_tov >= 15) or (home_tov is not None and home_tov >= 15)
        if hot_half and cold_shooting and many_tov:
            signals.append("R13 半场虚火：半场分高但命中率和失误不支持继续追大")
            action = "不追大"
    if not finished and point == "第四节" and margin is not None and margin <= 8:
        locked_teams = ((locked or {}).get("teams") or {})
        skeleton_pg_out = False
        for side in ("away", "home"):
            for item in (locked_teams.get(side) or {}).get("skeleton_injuries") or []:
                if item.get("is_out") and is_guard(item.get("position")):
                    skeleton_pg_out = True
        if skeleton_pg_out:
            signals.append("R14 核心后卫缺阵且比分焦灼，末节防停滞")
            action = "防末节停滞"
    direction = (locked or {}).get("main_direction")
    invalidated = False
    if direction == "大球" and any("R13" in item for item in signals):
        invalidated = True
        risks.append("赛前大球逻辑被半场虚火证伪")
    if not finished and direction == "小球" and total is not None and line is not None and total > float(line) + 8 and point in {"第三节", "第四节"}:
        invalidated = True
        risks.append("赛前小球方向已被当前总分明显甩开")
    if pace.get("game_poss") is not None and not finished:
        signals.append(
            f"估算回合：客队 {pace['away_poss']:.0f}，主队 {pace['home_poss']:.0f}，本场均值 {pace['game_poss']:.1f}"
        )
    if not signals:
        signals.append("比赛已结束，赛中信号停止" if finished else f"{point}暂无强制修正信号")
    return {
        "checkpoint": point,
        "away_score": away_score,
        "home_score": home_score,
        "total": total,
        "half_total": half,
        "away_fg": away_fg,
        "home_fg": home_fg,
        "away_tov": away_tov,
        "home_tov": home_tov,
        "away_poss": pace.get("away_poss"),
        "home_poss": pace.get("home_poss"),
        "game_poss": pace.get("game_poss"),
        "signals": signals,
        "risks": risks,
        "action": action,
        "locked_direction": direction,
        "invalidated": invalidated,
        "remaining_needed": remaining,
        "remaining_per_period": per_period,
    }


def build_live(games: list[dict[str, Any]], locked: dict[str, Any]) -> dict[str, Any]:
    results = {}
    for game in games:
        if game.get("state") not in {"in", "post"}:
            continue
        results[str(game.get("id"))] = evaluate_live(game, locked.get(str(game.get("id"))))
    return results
