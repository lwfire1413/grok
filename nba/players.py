"""Our own player cards: season production, recent form, status, and scores."""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from nba.collect import BASE, fetch_json

DATA = Path(__file__).resolve().parent.parent / "data"
CACHE_PATH = DATA / "nba-player-cache.json"
RATINGS_PATH = DATA / "nba-player-ratings.json"
CORE_SIZE = 9
BENCH_BASELINE = 18.0
STATS_URL = (
    "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/statistics/byathlete"
    "?region=us&lang=en&contentorigin=espn&limit=50&page={page}"
)
OVERVIEW_URL = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{athlete_id}/overview"
CACHE_SECONDS = 6 * 3600
FORM_MINUTES = 18.0
_RATINGS_LOCK = threading.Lock()

STATUS_FACTOR = {
    "out": 0.0,
    "out for season": 0.0,
    "doubtful": 0.25,
    "questionable": 0.55,
    "gtd": 0.55,
    "day-to-day": 0.55,
    "day to day": 0.55,
    "probable": 0.9,
    "available": 1.0,
    "active": 1.0,
}

_CACHE: dict[str, Any] = {"at": None, "players": {}, "forms": {}, "forms_at": None}


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def status_factor(status: str | None, fantasy: str | None = None) -> float:
    text = f"{status or ''} {fantasy or ''}".strip().lower()
    if not text:
        return 1.0
    if any(token in text for token in ("injured reserve", "suspension", "suspended")):
        return 0.0
    tokens = set(text.replace("/", " ").replace("-", " ").split())
    if tokens & {"out", "o", "ofs", "ir"}:
        return 0.0
    if "doubtful" in text:
        return 0.25
    if any(token in text for token in ("questionable", "gtd", "day-to-day", "day to day")):
        return 0.55
    if "probable" in text:
        return 0.9
    key = str(status or "available").strip().lower()
    return STATUS_FACTOR.get(key, 1.0)


def is_questionable_status(status: str | None, fantasy: str | None = None) -> bool:
    text = f"{status or ''} {fantasy or ''}".lower()
    return any(token in text for token in ("questionable", "doubtful", "gtd", "day-to-day", "day to day"))


def score_player(stats: dict[str, Any]) -> dict[str, float | None]:
    points = _num(stats.get("avg_points"))
    assists = _num(stats.get("avg_assists"))
    rebounds = _num(stats.get("avg_rebounds"))
    steals = _num(stats.get("avg_steals"))
    blocks = _num(stats.get("avg_blocks"))
    fg = _num(stats.get("fg_pct"))
    tp = _num(stats.get("tp_pct"))
    minutes = _num(stats.get("avg_minutes"))
    if None in {points, assists, rebounds, minutes}:
        return {
            "scoring": None,
            "playmaking": None,
            "rebounding": None,
            "defense_proxy": None,
            "efficiency": None,
            "overall": None,
        }
    scoring = clamp(points / 30.0 * 100.0)
    playmaking = clamp(assists / 8.0 * 100.0)
    rebounding = clamp(rebounds / 12.0 * 100.0)
    defense = clamp(((steals or 0.0) + (blocks or 0.0)) / 3.5 * 100.0)
    fg_score = 50.0 if fg is None else clamp((fg - 35.0) / 20.0 * 100.0)
    tp_score = 50.0 if tp is None else clamp((tp - 28.0) / 16.0 * 100.0)
    efficiency = 0.65 * fg_score + 0.35 * tp_score
    raw = 0.35 * scoring + 0.15 * playmaking + 0.15 * rebounding + 0.15 * defense + 0.20 * efficiency
    minutes_weight = clamp(minutes / 32.0, 0.15, 1.0)
    overall = raw * minutes_weight
    return {
        "scoring": round(scoring, 1),
        "playmaking": round(playmaking, 1),
        "rebounding": round(rebounding, 1),
        "defense_proxy": round(defense, 1),
        "efficiency": round(efficiency, 1),
        "overall": round(overall, 1),
    }


def form_score(season_points: float | None, recent_points: float | None) -> float | None:
    if season_points is None or recent_points is None:
        return None
    return round(clamp(50.0 + (recent_points - season_points) * 4.0), 1)


def parse_athlete_row(row: dict[str, Any], category_names: dict[str, list[str]] | None = None) -> dict[str, Any] | None:
    athlete = row.get("athlete") or {}
    name = athlete.get("displayName")
    athlete_id = str(athlete.get("id") or "")
    if not name or not athlete_id:
        return None
    values: dict[str, Any] = {}
    category_names = category_names or {}
    for category in row.get("categories") or []:
        names = category.get("names") or category_names.get(str(category.get("name") or "")) or []
        stats = category.get("values") or category.get("totals") or []
        values.update(dict(zip(names, stats)))
    return {
        "id": athlete_id,
        "name": name,
        "team_id": str(athlete.get("teamId") or ""),
        "position": ((athlete.get("position") or {}).get("abbreviation")) or "",
        "avg_minutes": _num(values.get("avgMinutes")),
        "avg_points": _num(values.get("avgPoints")),
        "avg_rebounds": _num(values.get("avgRebounds")),
        "avg_assists": _num(values.get("avgAssists")),
        "avg_steals": _num(values.get("avgSteals")),
        "avg_blocks": _num(values.get("avgBlocks")),
        "fg_pct": _num(values.get("fieldGoalPct")),
        "tp_pct": _num(values.get("threePointFieldGoalPct")),
        "games": _num(values.get("gamesPlayed")),
    }


def recent_points_from_overview(payload: dict[str, Any]) -> float | None:
    blocks = ((payload.get("gameLog") or {}).get("statistics") or [])
    if not blocks:
        return None
    names = blocks[0].get("names") or []
    events = blocks[0].get("events") or []
    points = []
    for event in events[:5]:
        stats = dict(zip(names, event.get("stats") or []))
        value = _num(stats.get("points"))
        if value is not None:
            points.append(value)
    if not points:
        return None
    return sum(points) / len(points)


def load_disk_cache() -> None:
    if _CACHE.get("players"):
        return
    if not CACHE_PATH.exists():
        return
    try:
        payload = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    _CACHE["at"] = payload.get("at")
    _CACHE["players"] = payload.get("players") or {}
    _CACHE["forms"] = payload.get("forms") or {}
    _CACHE["forms_at"] = payload.get("forms_at")


def save_disk_cache() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(_CACHE, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CACHE_PATH)


def stamp_fresh(stamp: Any) -> bool:
    if not stamp:
        return False
    try:
        cached_at = datetime.fromisoformat(str(stamp))
    except ValueError:
        return False
    if cached_at.tzinfo is None:
        cached_at = cached_at.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - cached_at).total_seconds() < CACHE_SECONDS


def cache_fresh() -> bool:
    return bool(_CACHE.get("players")) and stamp_fresh(_CACHE.get("at"))


def fetch_league_players() -> dict[str, dict[str, Any]]:
    players: dict[str, dict[str, Any]] = {}
    page = 1
    pages = 1
    while page <= pages:
        payload = fetch_json(STATS_URL.format(page=page), timeout=25)
        pagination = payload.get("pagination") or {}
        pages = int(pagination.get("pages") or 1)
        category_names = {
            str(category.get("name") or ""): list(category.get("names") or [])
            for category in payload.get("categories") or []
        }
        for row in payload.get("athletes") or []:
            parsed = parse_athlete_row(row, category_names)
            if parsed:
                players[parsed["id"]] = parsed
        page += 1
    return players


def league_players() -> dict[str, dict[str, Any]]:
    load_disk_cache()
    cached = dict(_CACHE.get("players") or {})
    sample = next(iter(cached.values()), {})
    if cache_fresh() and sample.get("avg_points") is not None:
        return cached
    try:
        players = fetch_league_players()
    except (OSError, ValueError, TypeError):
        return dict(_CACHE.get("players") or {})
    if players:
        _CACHE["players"] = players
        _CACHE["at"] = datetime.now(timezone.utc).isoformat()
        save_disk_cache()
    return dict(_CACHE.get("players") or {})


def fetch_form(athlete_id: str) -> float | None:
    payload = fetch_json(OVERVIEW_URL.format(athlete_id=athlete_id), timeout=15)
    return recent_points_from_overview(payload)


def team_roster(team_id: str) -> list[dict[str, Any]]:
    if not team_id:
        return []
    try:
        payload = fetch_json(f"{BASE}/teams/{team_id}/roster", timeout=20)
    except (OSError, ValueError, TypeError):
        return []
    rows = []
    for athlete in payload.get("athletes") or []:
        name = athlete.get("displayName")
        athlete_id = str(athlete.get("id") or "")
        if name and athlete_id:
            rows.append({
                "id": athlete_id,
                "name": name,
                "team_id": str(team_id),
                "position": ((athlete.get("position") or {}).get("abbreviation")) or "",
            })
    return rows


def form_entry_value(entry: Any) -> float | None:
    if isinstance(entry, dict):
        return _num(entry.get("value"))
    return _num(entry)


def form_entry_fresh(entry: Any) -> bool:
    return isinstance(entry, dict) and bool(entry.get("ok")) and stamp_fresh(entry.get("at"))


def recent_form_map(athlete_ids: list[str]) -> dict[str, float | None]:
    load_disk_cache()
    forms = dict(_CACHE.get("forms") or {})
    missing = [athlete_id for athlete_id in athlete_ids if not form_entry_fresh(forms.get(athlete_id))]
    if missing:
        now = datetime.now(timezone.utc).isoformat()
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = {pool.submit(fetch_form, athlete_id): athlete_id for athlete_id in missing}
            for future in as_completed(futures):
                athlete_id = futures[future]
                try:
                    forms[athlete_id] = {"value": future.result(), "at": now, "ok": True}
                except (OSError, ValueError, TypeError):
                    forms.pop(athlete_id, None)
        _CACHE["forms"] = forms
        save_disk_cache()
    return {athlete_id: form_entry_value(forms.get(athlete_id)) for athlete_id in athlete_ids}


def load_overrides() -> dict[str, dict[str, Any]]:
    if not RATINGS_PATH.exists():
        return {}
    try:
        payload = json.loads(RATINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    players = payload.get("players") if isinstance(payload, dict) else {}
    return players if isinstance(players, dict) else {}


def save_override(player_id: str, manual_override: float, note: str | None = None) -> dict[str, Any]:
    with _RATINGS_LOCK:
        players = load_overrides()
        previous = players.get(str(player_id)) or {}
        row = {
            "manual_override": float(manual_override),
            "manual_tags_note": str(previous.get("manual_tags_note") or "") if note is None else str(note),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        players[str(player_id)] = row
        DATA.mkdir(parents=True, exist_ok=True)
        tmp = RATINGS_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"players": players}, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(RATINGS_PATH)
        return row


def role_tags(row: dict[str, Any]) -> list[str]:
    tags = []
    position = str(row.get("position") or "").upper()
    if position == "C" or (_num(row.get("avg_blocks")) or 0) >= 1.2:
        tags.append("护框")
    if (_num(row.get("avg_assists")) or 0) >= 5.0:
        tags.append("主控")
    if (_num(row.get("avg_rebounds")) or 0) >= 8.0:
        tags.append("篮板")
    if (_num(row.get("tp_pct")) or 0) >= 37.0 and (_num(row.get("avg_points")) or 0) >= 10:
        tags.append("空间")
    if (_num(row.get("avg_points")) or 0) >= 18.0:
        tags.append("持球得分")
    return tags or ["轮换"]


def replacement_drop(overall: float | None) -> float | None:
    if overall is None:
        return None
    return round(max(0.0, float(overall) - BENCH_BASELINE), 1)


def apply_override(overall: float | None, override: float) -> float | None:
    if overall is None:
        return None
    return round(clamp(float(overall) + float(override)), 1)


def injury_status_map(injuries: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    out = {}
    for item in injuries:
        name = str(item.get("player") or "").strip().lower()
        if name:
            out[name] = {
                "status": str(item.get("status") or ""),
                "fantasy_status": str(item.get("fantasy_status") or ""),
            }
    return out


def build_team_board(
    team_id: str,
    team_name: str,
    injuries: list[dict[str, Any]] | None = None,
    players: dict[str, dict[str, Any]] | None = None,
    forms: dict[str, float | None] | None = None,
) -> dict[str, Any]:
    if not team_id:
        return {
            "team_id": "",
            "team": team_name,
            "players": [],
            "rotation": [],
            "available_strength": None,
            "missing_strength": None,
            "questionable": [],
            "unrated": [],
            "unrated_out": [],
            "bench_count": 0,
            "bench_baseline": BENCH_BASELINE,
            "rated_count": 0,
        }
    players = players if players is not None else league_players()
    status_by_name = injury_status_map(injuries or [])
    roster = [row for row in players.values() if str(row.get("team_id")) == str(team_id)]
    known = {str(row.get("id")) for row in roster}
    for athlete in team_roster(str(team_id)):
        if athlete["id"] not in known:
            roster.append(athlete)
            known.add(athlete["id"])
    need_form = [
        str(row["id"])
        for row in sorted(roster, key=lambda item: item.get("avg_minutes") or 0, reverse=True)
        if (row.get("avg_minutes") or 0) >= FORM_MINUTES
    ][:8]
    forms = forms if forms is not None else recent_form_map(need_form)
    overrides = load_overrides()
    cards = []
    for row in roster:
        scores = score_player(row)
        injury = status_by_name.get(str(row.get("name") or "").lower()) or {}
        status = injury.get("status") or injury.get("fantasy_status") or "Available"
        fantasy = injury.get("fantasy_status") or ""
        factor = status_factor(status, fantasy)
        recent = forms.get(str(row["id"]))
        saved = overrides.get(str(row["id"])) or {}
        override = float(saved.get("manual_override") or 0.0)
        card = {
            **row,
            **scores,
            "status": status,
            "fantasy_status": fantasy,
            "status_factor": factor,
            "recent_points": recent,
            "form": form_score(row.get("avg_points"), recent),
            "manual_override": override,
            "manual_tags_note": saved.get("manual_tags_note") or "",
            "role_tags": role_tags(row),
            "tier": "core",
            "maintained": True,
        }
        cards.append(card)
    ranked = sorted(
        cards,
        key=lambda item: (item.get("avg_minutes") or 0, item.get("overall") or 0),
        reverse=True,
    )
    core_ids = {
        str(item.get("id"))
        for item in [row for row in ranked if row.get("overall") is not None][:CORE_SIZE]
    }
    for card in cards:
        if str(card.get("id")) in core_ids:
            overall = apply_override(card.get("overall"), card.get("manual_override") or 0.0)
            card["overall"] = overall
            card["replacement_drop"] = replacement_drop(overall)
            card["available_score"] = None if overall is None else round(float(overall) * float(card.get("status_factor") or 0), 1)
            card["tier"] = "core"
            card["maintained"] = True
        elif card.get("overall") is None:
            card["tier"] = "unrated"
            card["maintained"] = False
            card["replacement_drop"] = None
            card["available_score"] = None
        else:
            card["tier"] = "bench"
            card["maintained"] = False
            card["role_tags"] = ["替补基准"]
            card["overall"] = BENCH_BASELINE
            card["replacement_drop"] = 0.0
            card["manual_override"] = 0.0
            card["available_score"] = round(BENCH_BASELINE * float(card.get("status_factor") or 0), 1)
    cards.sort(key=lambda item: (item.get("tier") == "core", item.get("overall") or 0), reverse=True)
    rotation = [item for item in cards if item.get("tier") == "core"]
    bench = [item for item in cards if item.get("tier") == "bench"]
    rated = [item for item in rotation if item.get("overall") is not None]
    available = None if not rated else round(sum(float(item.get("available_score") or 0) for item in rotation), 1)
    missing = None if not rated else round(sum(float(item.get("replacement_drop") or 0) for item in rotation if item.get("status_factor") == 0), 1)
    questionable = [
        item["name"]
        for item in rotation
        if is_questionable_status(item.get("status"), item.get("fantasy_status"))
    ]
    unrated = [item["name"] for item in cards if item.get("overall") is None]
    unrated_out = [
        item["name"]
        for item in cards
        if item.get("overall") is None and item.get("status_factor") == 0
    ]
    return {
        "team_id": str(team_id),
        "team": team_name,
        "players": cards,
        "rotation": rotation,
        "bench_count": len(bench),
        "bench_baseline": BENCH_BASELINE,
        "available_strength": available,
        "missing_strength": missing,
        "questionable": questionable,
        "unrated": unrated,
        "unrated_out": unrated_out,
        "rated_count": len(rated),
    }


def matchup_player_view(away: dict[str, Any], home: dict[str, Any]) -> dict[str, Any]:
    away_strength = away.get("available_strength")
    home_strength = home.get("available_strength")
    gap = None
    lean = "球员评分缺失"
    if away_strength is not None and home_strength is not None:
        lean = "均势"
        gap = round(float(away_strength) - float(home_strength), 1)
        if gap >= 25:
            lean = "客队可用阵容更强"
        elif gap <= -25:
            lean = "主队可用阵容更强"
    notes = []
    if away.get("missing_strength"):
        notes.append(f"客队确认缺阵核心替代落差合计 {away['missing_strength']}")
    if home.get("missing_strength"):
        notes.append(f"主队确认缺阵核心替代落差合计 {home['missing_strength']}")
    if away.get("questionable"):
        notes.append("客队出战成疑：" + "、".join(away["questionable"]))
    if home.get("questionable"):
        notes.append("主队出战成疑：" + "、".join(home["questionable"]))
    if away.get("unrated_out"):
        notes.append("客队缺阵但本季无场均，未计入综合分：" + "、".join(away["unrated_out"]))
    if home.get("unrated_out"):
        notes.append("主队缺阵但本季无场均，未计入综合分：" + "、".join(home["unrated_out"]))
    return {
        "away": away,
        "home": home,
        "strength_gap_away": gap,
        "lean": lean,
        "notes": notes,
    }


def build_matchup_players(
    away_id: str,
    home_id: str,
    away_name: str,
    home_name: str,
    injuries: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    players = league_players()
    injuries = injuries or []
    away_injuries = [item for item in injuries if away_name.lower() in str(item.get("team") or "").lower() or str(item.get("team") or "").lower() in away_name.lower()]
    home_injuries = [item for item in injuries if home_name.lower() in str(item.get("team") or "").lower() or str(item.get("team") or "").lower() in home_name.lower()]
    if not away_injuries and not home_injuries:
        away_injuries = injuries
        home_injuries = injuries
    away = build_team_board(away_id, away_name, away_injuries, players)
    home = build_team_board(home_id, home_name, home_injuries, players)
    return matchup_player_view(away, home)
