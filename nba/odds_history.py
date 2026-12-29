"""Persist public odds snapshots so line movement can be reviewed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent.parent / "data"
PATH = DATA / "nba-odds-history.json"
MAX_SNAPSHOTS = 48


def load_history() -> dict[str, list[dict[str, Any]]]:
    if not PATH.exists():
        return {}
    try:
        payload = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def save_history(history: dict[str, list[dict[str, Any]]]) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PATH)


def snapshot_from_odds(odds: dict[str, Any], fetched_at: str) -> dict[str, Any] | None:
    if odds.get("total_close") is None and odds.get("spread_home_close") is None:
        return None
    return {
        "fetched_at": fetched_at,
        "provider": odds.get("provider"),
        "total_close": odds.get("total_close"),
        "spread_home_close": odds.get("spread_home_close"),
        "over_close_odds": odds.get("over_close_odds"),
        "under_close_odds": odds.get("under_close_odds"),
    }


def record_snapshots(pregame_games: dict[str, Any], fetched_at: str) -> dict[str, list[dict[str, Any]]]:
    history = load_history()
    for game_id, item in (pregame_games or {}).items():
        snap = snapshot_from_odds((item or {}).get("odds") or {}, fetched_at)
        if not snap:
            continue
        rows = list(history.get(str(game_id)) or [])
        last = rows[-1] if rows else None
        changed = (
            not last
            or last.get("total_close") != snap["total_close"]
            or last.get("spread_home_close") != snap["spread_home_close"]
            or last.get("over_close_odds") != snap["over_close_odds"]
            or last.get("under_close_odds") != snap["under_close_odds"]
        )
        if changed:
            rows.append(snap)
            history[str(game_id)] = rows[-MAX_SNAPSHOTS:]
    save_history(history)
    return history


def movement(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"snapshots": 0, "total_first": None, "total_last": None, "total_delta": None}
    first = rows[0]
    last = rows[-1]
    total_first = first.get("total_close")
    total_last = last.get("total_close")
    delta = None
    if total_first is not None and total_last is not None:
        delta = float(total_last) - float(total_first)
    spread_first = first.get("spread_home_close")
    spread_last = last.get("spread_home_close")
    spread_delta = None
    if spread_first is not None and spread_last is not None:
        spread_delta = float(spread_last) - float(spread_first)
    return {
        "snapshots": len(rows),
        "total_first": total_first,
        "total_last": total_last,
        "total_delta": delta,
        "spread_first": spread_first,
        "spread_last": spread_last,
        "spread_delta": spread_delta,
    }
