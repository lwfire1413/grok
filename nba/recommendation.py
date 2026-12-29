"""Subjective pregame recommendation: decision state, best pick, and data red lights."""

from __future__ import annotations

from typing import Any

from nba.positions import is_center, normalize_pos

MIN_PICK_ODDS = 1.5
SPREAD_MOVE_ALERT = 1.5
TOTAL_MOVE_ALERT = 2.5
MISSING_PTS_FACTOR = 0.065
GAP_PTS_FACTOR = 0.08
MAX_MISSING_PTS = 8.0


def player_point_adjustment(player_view: dict[str, Any] | None) -> tuple[float, float, float, list[str]]:
    """Return away_delta, home_delta, margin_home_delta, notes."""
    if not player_view:
        return 0.0, 0.0, 0.0, []
    away = player_view.get("away") or {}
    home = player_view.get("home") or {}
    away_miss = float(away.get("missing_strength") or 0)
    home_miss = float(home.get("missing_strength") or 0)
    gap = player_view.get("strength_gap_away")
    away_delta = -min(away_miss * MISSING_PTS_FACTOR, MAX_MISSING_PTS)
    home_delta = -min(home_miss * MISSING_PTS_FACTOR, MAX_MISSING_PTS)
    margin_delta = 0.0
    notes: list[str] = []
    if away_miss:
        notes.append(f"客队核心缺阵替代落差 {away_miss:.1f}，预期得分下调 {abs(away_delta):.1f}")
    if home_miss:
        notes.append(f"主队核心缺阵替代落差 {home_miss:.1f}，预期得分下调 {abs(home_delta):.1f}")
    if gap is not None:
        swing = float(gap) * GAP_PTS_FACTOR
        away_delta += swing / 2
        home_delta -= swing / 2
        margin_delta = -swing
        if abs(float(gap)) >= 25:
            notes.append(f"可用阵容分差 {gap}，净胜修正 {margin_delta:+.1f}")
    return away_delta, home_delta, margin_delta, notes


def position_cluster_alert(board: dict[str, Any] | None) -> str | None:
    if not board:
        return None
    rotation = board.get("rotation") or []
    rim_out = False
    buckets: dict[str, int] = {}
    for item in rotation:
        pos = normalize_pos(item.get("position") or "")
        if not pos:
            continue
        factor = float(item.get("status_factor") or 1.0)
        tags = item.get("role_tags") or []
        if factor == 0 and is_center(pos):
            rim_out = True
        if factor == 0 or factor <= 0.55:
            buckets[pos] = buckets.get(pos, 0) + 1
        if factor <= 0.55 and is_center(pos) and ("护框" in tags or "篮板" in tags):
            rim_out = True
    cluster_pos = next((pos for pos, count in buckets.items() if count >= 2), None)
    team = board.get("team") or "该队"
    if rim_out and cluster_pos:
        return f"{team}：护框/内线核心缺阵且同位置多人成疑"
    if rim_out:
        return f"{team}：护框/内线核心缺阵或高度成疑"
    if cluster_pos:
        return f"{team}：同位置 {cluster_pos} 至少两人缺阵/成疑"
    return None


def compute_red_lights(
    *,
    player_view: dict[str, Any] | None,
    odds: dict[str, Any],
    away_rest: dict[str, Any],
    home_rest: dict[str, Any],
    away_class: dict[str, Any],
    home_class: dict[str, Any],
) -> list[dict[str, Any]]:
    lights: list[dict[str, Any]] = []
    alerts = []
    if player_view:
        for side in ("away", "home"):
            msg = position_cluster_alert(player_view.get(side))
            if msg:
                alerts.append(msg)
    if not alerts:
        for group in (away_class, home_class):
            if any(
                item.get("is_out") and is_center(item.get("position"))
                for item in (group.get("skeleton") or []) + (group.get("rotation") or [])
            ):
                alerts.append("骨架名单确认内线缺阵")
                break
    lights.append({
        "id": "rim_cluster",
        "label": "护框/同位置伤缺",
        "active": bool(alerts),
        "detail": "；".join(alerts) if alerts else "未触发",
    })

    spread_open = odds.get("spread_home_open")
    spread_close = odds.get("spread_home_close")
    total_open = odds.get("total_open")
    total_close = odds.get("total_close")
    spread_delta = None
    total_delta = None
    if spread_open is not None and spread_close is not None:
        spread_delta = abs(float(spread_close) - float(spread_open))
    if total_open is not None and total_close is not None:
        total_delta = abs(float(total_close) - float(total_open))
    sync = (
        spread_delta is not None
        and total_delta is not None
        and spread_delta >= SPREAD_MOVE_ALERT
        and total_delta >= TOTAL_MOVE_ALERT
    )
    detail = "让分与总分同步剧烈波动" if sync else "盘口波动未达同步异动阈值"
    if spread_delta is not None and total_delta is not None:
        detail = f"让分变动 {spread_delta:.1f}，总分变动 {total_delta:.1f}；{detail}"
    lights.append({
        "id": "line_sync",
        "label": "盘口同步异动",
        "active": sync,
        "detail": detail,
    })

    away_b2b = bool(away_rest.get("b2b"))
    home_b2b = bool(home_rest.get("b2b"))
    fatigue = away_b2b and not home_b2b
    fatigue_detail = "客队背靠背且主队休息更充足" if fatigue else "未触发客场背靠背体能红灯"
    if away_b2b and home_b2b:
        fatigue_detail = "双方背靠背，客场专项红灯未单独点亮"
    lights.append({
        "id": "away_b2b",
        "label": "客场背靠背",
        "active": fatigue,
        "detail": fatigue_detail,
    })
    return lights


def _spread_pick(side_view: str, odds: dict[str, Any], home_name: str, away_name: str) -> dict[str, Any] | None:
    if side_view == "主队":
        line = odds.get("spread_home_close")
        decimal = odds.get("spread_home_close_odds")
        if line is None:
            return None
        label = f"{home_name} {line:+.1f}"
        market = "让分"
    elif side_view == "客队":
        line = odds.get("spread_away_close")
        decimal = odds.get("spread_away_close_odds")
        if line is None:
            return None
        label = f"{away_name} {line:+.1f}"
        market = "让分"
    else:
        return None
    if decimal is None:
        decimal = 1.91
    if decimal < MIN_PICK_ODDS:
        return None
    return {"market": market, "label": label, "odds": round(decimal, 3), "line": line, "score": 0.0}


def candidate_picks(
    model: dict[str, Any],
    odds: dict[str, Any],
    main_direction: str,
    side_view: str,
    home_name: str,
    away_name: str,
) -> list[dict[str, Any]]:
    picks: list[dict[str, Any]] = []
    total_edge = abs(float(model.get("total_edge") or 0))
    spread_edge = abs(float(model.get("spread_edge") or 0))
    if main_direction == "大球":
        dec = odds.get("over_close_odds")
        line = odds.get("total_close")
        if dec and dec >= MIN_PICK_ODDS and line is not None:
            picks.append({
                "market": "大小球",
                "label": f"大球 {line:.1f}",
                "odds": round(float(dec), 3),
                "line": line,
                "score": total_edge,
            })
    elif main_direction == "小球":
        dec = odds.get("under_close_odds")
        line = odds.get("total_close")
        if dec and dec >= MIN_PICK_ODDS and line is not None:
            picks.append({
                "market": "大小球",
                "label": f"小球 {line:.1f}",
                "odds": round(float(dec), 3),
                "line": line,
                "score": total_edge,
            })
    spread = _spread_pick(side_view, odds, home_name, away_name)
    if spread:
        spread["score"] = spread_edge
        picks.append(spread)
    if side_view == "主队":
        dec = odds.get("moneyline_home_close")
        if dec and dec >= MIN_PICK_ODDS:
            picks.append({
                "market": "胜负",
                "label": f"{home_name} 独赢",
                "odds": round(float(dec), 3),
                "line": None,
                "score": spread_edge * 0.85,
            })
    elif side_view == "客队":
        dec = odds.get("moneyline_away_close")
        if dec and dec >= MIN_PICK_ODDS:
            picks.append({
                "market": "胜负",
                "label": f"{away_name} 独赢",
                "odds": round(float(dec), 3),
                "line": None,
                "score": spread_edge * 0.85,
            })
    return picks


def subjective_lean_text(
    model: dict[str, Any],
    player_view: dict[str, Any] | None,
    main_direction: str,
    side_view: str,
) -> str:
    parts = []
    total_view = model.get("total_view") or "观望"
    if total_view != "观望":
        edge = model.get("total_edge")
        edge_txt = f"（差值 {edge:+.1f}）" if edge is not None else ""
        parts.append(f"总分主观偏向{total_view}{edge_txt}")
    elif main_direction in {"大球", "小球"}:
        parts.append(f"总分主观偏向{main_direction}")
    side = side_view or model.get("side_view") or "观望"
    if side not in {"观望", None}:
        spread_edge = model.get("spread_edge")
        s_txt = f"（差值 {spread_edge:+.1f}）" if spread_edge is not None else ""
        parts.append(f"让分主观偏向{side}{s_txt}")
    if player_view and player_view.get("lean") not in {None, "球员评分缺失", "均势"}:
        parts.append(f"阵容层：{player_view['lean']}")
    elif player_view and player_view.get("strength_gap_away") is not None:
        parts.append(f"可用分差 {player_view['strength_gap_away']:+}（客队减主队）")
    if not parts:
        parts.append("信息仍不足，暂以模型观望为主")
    return "；".join(parts)


def build_recommendation(
    *,
    model: dict[str, Any],
    odds: dict[str, Any],
    main_direction: str,
    side_view: str,
    action: str,
    confidence: str,
    scenarios: dict[str, Any],
    player_view: dict[str, Any] | None,
    red_lights: list[dict[str, Any]],
    waiting_official: bool,
    home_name: str,
    away_name: str,
) -> dict[str, Any]:
    picks = candidate_picks(model, odds, main_direction, side_view, home_name, away_name)
    best = max(picks, key=lambda item: item["score"]) if picks else None
    lean = subjective_lean_text(model, player_view, main_direction, side_view)
    frozen = bool(scenarios.get("frozen"))
    active_reds = [item["label"] for item in red_lights if item.get("active")]

    decision_state = "暂不推荐"
    reason = ""

    if waiting_official or main_direction == "等待官宣":
        decision_state = "条件单"
        reason = "官方或核心出战状态未落地，只给条件分支"
    elif frozen:
        decision_state = "条件单"
        names = "、".join(scenarios.get("players") or [])
        reason = f"核心出战成疑（{names}），按出战/缺阵两案执行"
    elif main_direction in {"观望", "等待官宣"} and (model.get("total_view") == "观望" and (side_view or "观望") == "观望"):
        decision_state = "暂不推荐"
        reason = "模型与盘口差值不足，或结构未同向"
    elif best and main_direction in {"大球", "小球", "观望"}:
        if confidence == "中" and action in {"轻仓", "观察"} and not frozen:
            decision_state = "明确推荐"
            reason = f"模型与盘口同向，首选 {best['market']}"
        elif main_direction in {"大球", "小球"} and best["market"] == "大小球":
            decision_state = "明确推荐" if confidence == "中" else "条件单"
            reason = "方向成立但置信度偏低，参考红灯后决定仓位" if confidence != "中" else "总分方向明确"
        elif (side_view or model.get("side_view")) in {"主队", "客队"}:
            decision_state = "条件单" if confidence != "中" or active_reds else "明确推荐"
            reason = "让分/独赢选项成立，请对照红灯"
    elif best and (side_view or model.get("side_view")) in {"主队", "客队"}:
        decision_state = "条件单"
        reason = "总分方向观望，但让分/独赢有单项把握"
    elif main_direction in {"大球", "小球"} and not best:
        decision_state = "条件单"
        reason = "有总分方向但公开赔率低于 1.5，只做逻辑跟踪"
    else:
        decision_state = "暂不推荐"
        reason = reason or "暂无满足赔率的单项"

    if decision_state == "明确推荐" and len(active_reds) >= 2:
        decision_state = "条件单"
        reason = f"两盏以上红灯亮起（{'、'.join(active_reds)}），降为条件单"

    scenario_note = ""
    if frozen:
        play = scenarios.get("if_play") or {}
        out = scenarios.get("if_out") or {}
        scenario_note = (
            f"若出战：{play.get('main_direction') or '观望'}；"
            f"若缺阵：{out.get('main_direction') or '观望'}"
        )

    return {
        "decision_state": decision_state,
        "subjective_lean": lean,
        "best_pick": best.get("label") if best else None,
        "pick_market": best.get("market") if best else None,
        "pick_odds": best.get("odds") if best else None,
        "pick_line": best.get("line") if best else None,
        "decision_reason": reason,
        "scenario_split": scenario_note or None,
        "red_lights": red_lights,
        "active_red_light_count": len(active_reds),
    }