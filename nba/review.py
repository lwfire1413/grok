"""Lock pregame calls and settle finished games."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from nba.collect import BASE, fetch_json, game_from_summary
from nba.live import evaluate_live

DATA = Path(__file__).resolve().parent.parent / "data"
PATH = DATA / "nba-ledger.json"


def load_ledger() -> dict[str, Any]:
    if not PATH.exists():
        return {"games": {}}
    try:
        payload = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"games": {}}
    if not isinstance(payload, dict):
        return {"games": {}}
    payload.setdefault("games", {})
    return payload


def save_ledger(ledger: dict[str, Any]) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PATH)


def final_total(game: dict[str, Any]) -> float | None:
    try:
        return float((game.get("away") or {}).get("score")) + float((game.get("home") or {}).get("score"))
    except (TypeError, ValueError):
        return None


def settle_direction(direction: str | None, total: float | None, line: float | None) -> str:
    if direction not in {"大球", "小球"} or total is None or line is None:
        return "无方向"
    if total == line:
        return "走水"
    if direction == "大球":
        return "对" if total > line else "错"
    return "对" if total < line else "错"


def odds_market_snapshot(item: dict[str, Any] | None) -> dict[str, Any]:
    odds = (item or {}).get("odds") or {}
    rec = (item or {}).get("recommendation") or {}
    return {
        "total_close": odds.get("total_close"),
        "spread_home_close": odds.get("spread_home_close"),
        "over_close_odds": odds.get("over_close_odds"),
        "under_close_odds": odds.get("under_close_odds"),
        "best_pick": rec.get("best_pick"),
        "pick_odds": rec.get("pick_odds"),
        "decision_state": rec.get("decision_state"),
    }


def market_clv(locked: dict[str, Any], closing: dict[str, Any] | None) -> dict[str, Any]:
    closing = closing or {}
    start_total = (locked.get("odds") or {}).get("total_close")
    end_total = closing.get("total_close")
    total_move = None
    if start_total is not None and end_total is not None:
        total_move = float(end_total) - float(start_total)
    start_spread = (locked.get("odds") or {}).get("spread_home_close")
    end_spread = closing.get("spread_home_close")
    spread_move = None
    if start_spread is not None and end_spread is not None:
        spread_move = float(end_spread) - float(start_spread)
    direction = locked.get("main_direction")
    clv_note = "无总分收盘对照"
    if direction in {"大球", "小球"} and total_move is not None:
        favored = total_move < 0 if direction == "小球" else total_move > 0
        clv_note = "收盘总分对锁定方向有利" if favored else "收盘总分对锁定方向不利，需区分信息与波动"
    return {
        "total_at_lock": start_total,
        "total_at_close": end_total,
        "total_move": total_move,
        "spread_at_lock": start_spread,
        "spread_at_close": end_spread,
        "spread_move": spread_move,
        "clv_note": clv_note,
    }


def lockable(item: dict[str, Any] | None) -> bool:
    if not item or item.get("state") == "error":
        return False
    missing = " ".join(str(part) for part in item.get("missing") or [])
    return "赛前判断未生成" not in missing


def classify_error(game: dict[str, Any], locked: dict[str, Any], result: str) -> str:
    if result != "错":
        return "未错"
    box = game.get("box") or {}
    away_fg = (box.get("away") or {}).get("fieldGoalPct")
    home_fg = (box.get("home") or {}).get("fieldGoalPct")
    try:
        away_val = float(str(away_fg).replace("%", ""))
        home_val = float(str(home_fg).replace("%", ""))
    except (TypeError, ValueError):
        return "待归因"
    if locked.get("missing"):
        return "逻辑风险：赛前有缺失项"
    if away_val >= 50 or home_val >= 50 or away_val <= 38 or home_val <= 38:
        return "方差候选：命中率极端，先不改规则"
    return "待归因"


def settle_entry(game: dict[str, Any], entry: dict[str, Any], now: str) -> dict[str, Any]:
    locked = entry.get("locked") or {}
    total = final_total(game)
    line = ((locked.get("odds") or {}).get("total_close"))
    result = settle_direction(locked.get("main_direction"), total, line)
    entry = dict(entry)
    entry["settled_at"] = now
    entry["final_total"] = total
    entry["line"] = line
    entry["result"] = result
    entry["attribution"] = classify_error(game, locked, result)
    entry["live"] = evaluate_live(game, locked)
    closing = entry.get("lines_at_close") or {}
    entry["market_review"] = market_clv(locked, closing)
    if not locked:
        entry["attribution"] = "赛前结论未在开赛前锁定"
    return entry


def settle_out_of_window(
    ledger: dict[str, Any] | None = None,
    slate_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Settle locked ledger rows whose games are no longer on the 3-day slate."""
    ledger = dict(ledger or load_ledger())
    games_map = dict(ledger.get("games") or {})
    now = datetime.now(timezone.utc).isoformat()
    current = {str(item) for item in (slate_ids or set())}
    for game_id, entry in list(games_map.items()):
        if not isinstance(entry, dict):
            continue
        if entry.get("settled_at") and entry.get("result"):
            continue
        if str(game_id) in current:
            continue
        locked = entry.get("locked")
        if not locked:
            continue
        try:
            summary = fetch_json(f"{BASE}/summary?event={game_id}", timeout=20)
            game = game_from_summary(summary, game_id)
        except (OSError, ValueError, TypeError):
            continue
        if not game.get("completed"):
            continue
        games_map[game_id] = settle_entry(game, entry, now)
    ledger["games"] = games_map
    ledger["updated_at"] = now
    save_ledger(ledger)
    return ledger


def update_ledger(
    games: list[dict[str, Any]],
    pregame_games: dict[str, Any],
    live_games: dict[str, Any],
) -> dict[str, Any]:
    ledger = load_ledger()
    now = datetime.now(timezone.utc).isoformat()
    for game in games:
        game_id = str(game.get("id"))
        entry = dict((ledger.get("games") or {}).get(game_id) or {})
        incoming = pregame_games.get(game_id)
        if game.get("state") == "pre" and incoming:
            if lockable(incoming) or not lockable(entry.get("locked")):
                if not entry.get("locked"):
                    entry["lines_at_lock"] = odds_market_snapshot(incoming)
                entry["locked"] = incoming
                entry["locked_at"] = now
            if lockable(incoming):
                entry["lines_at_lock"] = entry.get("lines_at_lock") or odds_market_snapshot(incoming)
            entry["away"] = (game.get("away") or {}).get("name")
            entry["home"] = (game.get("home") or {}).get("name")
        if game.get("state") in {"in", "post"}:
            if incoming and lockable(incoming):
                entry["lines_at_close"] = odds_market_snapshot(incoming)
            if not lockable(entry.get("locked")) and lockable(incoming):
                entry["lines_at_lock"] = odds_market_snapshot(incoming)
                entry["locked"] = incoming
                entry["locked_at"] = now
        if game.get("completed"):
            entry = settle_entry(game, entry, now)
            if live_games.get(game_id) is not None:
                entry["live"] = live_games.get(game_id)
        ledger.setdefault("games", {})[game_id] = entry
    ledger["updated_at"] = now
    save_ledger(ledger)
    return ledger
