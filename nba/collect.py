"""Fetch public NBA scoreboards, box scores, and injury reports."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from nba.teams import attach_team_display

UA = "Mozilla/5.0 (compatible; grok-nba-board/0.1; research)"
BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
SLATE_TZ = ZoneInfo("America/New_York")

STAT_LABELS = {
    "fieldGoalPct": "投篮命中率",
    "threePointFieldGoalPct": "三分命中率",
    "freeThrowPct": "罚球命中率",
    "totalRebounds": "篮板",
    "assists": "助攻",
    "turnovers": "失误",
    "fouls": "犯规",
    "steals": "抢断",
    "blocks": "盖帽",
}


def fetch_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def date_window(now: datetime | None = None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    slate_day = now.astimezone(SLATE_TZ)
    return [(slate_day + timedelta(days=delta)).strftime("%Y%m%d") for delta in (-1, 0, 1)]


def collect_slate(now: datetime | None = None) -> dict[str, Any]:
    fetched_at = datetime.now(timezone.utc).isoformat()
    games: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    seen: set[str] = set()

    for day in date_window(now):
        try:
            board = fetch_json(f"{BASE}/scoreboard?dates={day}")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            errors.append({"day": day, "error": str(exc)})
            continue
        for event in board.get("events") or []:
            game_id = str(event.get("id") or "")
            if not game_id or game_id in seen:
                continue
            seen.add(game_id)
            games.append(normalize_event(event))

    def attach(game: dict[str, Any]) -> dict[str, Any]:
        try:
            summary = fetch_json(f"{BASE}/summary?event={game['id']}")
            game["box"] = parse_box(summary)
            game["injuries"] = parse_injuries(summary)
            game["summary_ok"] = True
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            game["box"] = {"home": {}, "away": {}}
            game["injuries"] = []
            game["summary_ok"] = False
            game["summary_error"] = str(exc)
        game["missing"] = missing_fields(game)
        return game

    filled: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(attach, game) for game in games]
        for future in as_completed(futures):
            filled.append(future.result())

    filled.sort(key=lambda item: (item.get("tipoff") or "", item.get("id") or ""))
    return {"fetched_at": fetched_at, "games": filled, "errors": errors}


def normalize_event(event: dict[str, Any]) -> dict[str, Any]:
    comp = (event.get("competitions") or [{}])[0]
    home = away = {}
    for side in comp.get("competitors") or []:
        if side.get("homeAway") == "home":
            home = side
        elif side.get("homeAway") == "away":
            away = side
    status = (event.get("status") or {}).get("type") or {}
    return {
        "id": str(event.get("id")),
        "name": event.get("name"),
        "tipoff": event.get("date"),
        "state": status.get("state"),
        "completed": bool(status.get("completed")),
        "status": status.get("description"),
        "detail": status.get("detail"),
        "period": (event.get("status") or {}).get("period"),
        "clock": (event.get("status") or {}).get("displayClock"),
        "home": team_side(home),
        "away": team_side(away),
        "source": f"{BASE}/scoreboard",
    }


def team_side(side: dict[str, Any]) -> dict[str, Any]:
    team = side.get("team") or {}
    periods = []
    for line in side.get("linescores") or []:
        periods.append(line.get("displayValue") or str(line.get("value") or ""))
    return attach_team_display({
        "id": str(team.get("id") or ""),
        "name": team.get("displayName") or team.get("name"),
        "abbr": team.get("abbreviation"),
        "score": side.get("score"),
        "periods": periods,
    })


def parse_box(summary: dict[str, Any]) -> dict[str, Any]:
    out = {"home": {}, "away": {}}
    for team in ((summary.get("boxscore") or {}).get("teams")) or []:
        side = team.get("homeAway")
        if side not in out:
            continue
        stats = {}
        for item in team.get("statistics") or []:
            key = item.get("name")
            if key:
                stats[key] = item.get("displayValue")
        out[side] = stats
    return out


def game_from_summary(summary: dict[str, Any], game_id: str) -> dict[str, Any]:
    header = summary.get("header") or {}
    comp = (header.get("competitions") or [{}])[0]
    status_block = comp.get("status") or {}
    event = {
        "id": str(header.get("id") or game_id),
        "name": comp.get("description") or comp.get("name") or "",
        "date": comp.get("date"),
        "status": status_block,
        "competitions": [comp],
    }
    game = normalize_event(event)
    game["box"] = parse_box(summary)
    game["injuries"] = parse_injuries(summary)
    game["summary_ok"] = True
    game["missing"] = missing_fields(game)
    return game


def parse_injuries(summary: dict[str, Any]) -> list[dict[str, str]]:
    rows = []
    for block in summary.get("injuries") or []:
        team = ((block.get("team") or {}).get("displayName")) or "未知球队"
        for item in block.get("injuries") or []:
            athlete = item.get("athlete") or {}
            details = item.get("details") or {}
            rows.append({
                "team": team,
                "player": athlete.get("displayName") or "未知球员",
                "status": item.get("status") or "未知",
                "reason": details.get("type") or item.get("type") or "未注明",
                "updated": item.get("date") or "",
            })
    return rows


def missing_fields(game: dict[str, Any]) -> list[str]:
    missing = []
    if not game.get("summary_ok"):
        missing.append("技术统计和伤病未取到")
        return missing
    box = game.get("box") or {}
    if game.get("state") == "pre":
        if not game.get("injuries"):
            missing.append("伤病名单为空或尚未公布")
        missing.append("比赛未开始，技术统计待开赛后更新")
        return missing
    for side in ("home", "away"):
        stats = box.get(side) or {}
        if not stats.get("fieldGoalPct"):
            missing.append(f"{side} 投篮命中率缺失")
    if not game.get("injuries"):
        missing.append("伤病名单为空")
    missing.append("赛中盘口本阶段未接入")
    return missing
