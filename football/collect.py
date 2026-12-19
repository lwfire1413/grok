"""Fetch public scoreboards and match summaries from ESPN's site API."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any

# 五大联赛。欧冠、中超不在默认范围。
LEAGUES = [
    ("eng.1", "英超"),
    ("esp.1", "西甲"),
    ("ger.1", "德甲"),
    ("ita.1", "意甲"),
    ("fra.1", "法甲"),
]

UA = "Mozilla/5.0 (compatible; grok-football-analysis/0.1; research)"
BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"


def fetch_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def date_window(now: datetime | None = None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    days = [now + timedelta(days=delta) for delta in (-1, 0, 1)]
    return [d.strftime("%Y%m%d") for d in days]


def scoreboard(league: str, yyyymmdd: str | None = None) -> dict[str, Any]:
    if yyyymmdd:
        return fetch_json(f"{BASE}/{league}/scoreboard?dates={yyyymmdd}")
    return fetch_json(f"{BASE}/{league}/scoreboard")


def summary(league: str, event_id: str) -> dict[str, Any]:
    return fetch_json(f"{BASE}/{league}/summary?event={event_id}")


def collect_slate(now: datetime | None = None) -> dict[str, Any]:
    """Return matches plus per-match summaries. Failures stay visible."""
    fetched_at = datetime.now(timezone.utc).isoformat()
    matches: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    seen: set[str] = set()

    for league, league_name in LEAGUES:
        # 日期窗口之外，再取该联赛当前比赛日，避免法甲这类赛程日落在窗口外时整轮消失。
        boards: list[tuple[str, dict[str, Any] | None, str | None]] = []
        for day in date_window(now):
            try:
                boards.append((day, scoreboard(league, day), None))
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                errors.append({"league": league, "day": day, "error": str(exc)})
        try:
            boards.append(("current", scoreboard(league), None))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            errors.append({"league": league, "day": "current", "error": str(exc)})
        for _day, board, _err in boards:
            if not board:
                continue
            for event in board.get("events") or []:
                event_id = str(event.get("id") or "")
                if not event_id or event_id in seen:
                    continue
                seen.add(event_id)
                matches.append(normalize_event(league, league_name, event))

    def attach(item: dict[str, Any]) -> dict[str, Any]:
        try:
            item["summary"] = summary(item["league"], item["id"])
            item["summary_ok"] = True
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            item["summary"] = {}
            item["summary_ok"] = False
            item["summary_error"] = str(exc)
        return item

    filled: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(attach, item) for item in matches]
        for future in as_completed(futures):
            filled.append(future.result())

    filled.sort(key=lambda m: (m.get("kickoff") or "", m.get("league") or "", m.get("id") or ""))
    return {"fetched_at": fetched_at, "matches": filled, "errors": errors}


def normalize_event(league: str, league_name: str, event: dict[str, Any]) -> dict[str, Any]:
    comp = (event.get("competitions") or [{}])[0]
    home = away = {}
    for side in comp.get("competitors") or []:
        if side.get("homeAway") == "home":
            home = side
        elif side.get("homeAway") == "away":
            away = side
    status = (event.get("status") or {}).get("type") or {}
    odds = next((entry for entry in (comp.get("odds") or []) if isinstance(entry, dict)), {})
    return {
        "id": str(event.get("id")),
        "league": league,
        "league_name": league_name,
        "name": event.get("name"),
        "kickoff": event.get("date"),
        "state": status.get("state"),
        "completed": bool(status.get("completed")),
        "status": status.get("description"),
        "detail": status.get("detail"),
        "clock": (event.get("status") or {}).get("displayClock"),
        "venue": ((event.get("venue") or {}).get("displayName")),
        "home": team_side(home),
        "away": team_side(away),
        "odds_board": odds,
        "source": f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard",
    }


def team_side(side: dict[str, Any]) -> dict[str, Any]:
    team = side.get("team") or {}
    records = side.get("records") or []
    record = records[0].get("summary") if records else None
    return {
        "id": str(team.get("id") or ""),
        "name": team.get("displayName") or team.get("name"),
        "abbr": team.get("abbreviation"),
        "score": side.get("score"),
        "score_display": side.get("score"),
        "record": record,
    }
