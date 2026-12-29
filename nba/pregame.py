"""Build pregame judgments from public NBA data."""

from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from typing import Any

from nba.collect import BASE, SLATE_TZ, fetch_json
from nba.model import decide_total, project_matchup
from nba.players import build_team_board, matchup_player_view
from nba.recommendation import build_recommendation, compute_red_lights
from nba.positions import is_center, is_guard, likely_starter, normalize_pos
from nba.scenarios import build_scenarios
from nba.teams import chinese_name

RECENT_LIMIT = 10
PACE_FAST_RANK = 10
PACE_SLOW_RANK = 21
EFF_TOP_RANK = 5
EFF_BOTTOM_RANK = 26
EFF_BACK_RANK = 21


def parse_clock(value: str | None) -> float | None:
    if not value:
        return None
    match = re.fullmatch(r"(\d+):(\d{2})", value)
    if not match:
        return None
    return int(match.group(1)) + int(match.group(2)) / 60


def parse_made_attempted(value: str | None) -> tuple[float, float] | None:
    if not value:
        return None
    match = re.fullmatch(r"(\d+)-(\d+)", value)
    if not match:
        return None
    return float(match.group(1)), float(match.group(2))


def parse_line(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"[-+]?\d+(?:\.\d+)?", str(value))
    if not match:
        return None
    return float(match.group(0))


def american_to_decimal(value: Any) -> float | None:
    if value is None:
        return None
    try:
        odds = float(value)
    except (TypeError, ValueError):
        return None
    if odds > 0:
        return 1 + odds / 100
    if odds < 0:
        return 1 + 100 / abs(odds)
    return None


def parse_odds(summary: dict[str, Any]) -> dict[str, Any]:
    pick = ((summary.get("pickcenter") or []) or [{}])[0]
    point_spread = pick.get("pointSpread") or {}
    total = pick.get("total") or {}
    moneyline = pick.get("moneyline") or {}
    home_spread = point_spread.get("home") or {}
    away_spread = point_spread.get("away") or {}
    over = total.get("over") or {}
    under = total.get("under") or {}
    home_close_spread = home_spread.get("close") or {}
    away_close_spread = away_spread.get("close") or {}
    home_money = moneyline.get("home") or {}
    away_money = moneyline.get("away") or {}
    return {
        "provider": ((pick.get("provider") or {}).get("name")) or "缺失",
        "spread_home_open": parse_line((home_spread.get("open") or {}).get("line")),
        "spread_home_close": parse_line(
            (home_spread.get("close") or {}).get("line")
            if (home_spread.get("close") or {}).get("line") is not None
            else pick.get("spread")
        ),
        "spread_away_open": parse_line((away_spread.get("open") or {}).get("line")),
        "spread_away_close": parse_line((away_spread.get("close") or {}).get("line")),
        "spread_home_close_odds": american_to_decimal(home_close_spread.get("odds")),
        "spread_away_close_odds": american_to_decimal(away_close_spread.get("odds")),
        "total_open": parse_line((over.get("open") or {}).get("line")),
        "total_close": parse_line(
            (over.get("close") or {}).get("line")
            if (over.get("close") or {}).get("line") is not None
            else pick.get("overUnder")
        ),
        "over_open_odds": american_to_decimal((over.get("open") or {}).get("odds")),
        "over_close_odds": american_to_decimal((over.get("close") or {}).get("odds") or pick.get("overOdds")),
        "under_open_odds": american_to_decimal((under.get("open") or {}).get("odds")),
        "under_close_odds": american_to_decimal((under.get("close") or {}).get("odds") or pick.get("underOdds")),
        "moneyline_home_open": american_to_decimal((home_money.get("open") or {}).get("odds")),
        "moneyline_home_close": american_to_decimal((home_money.get("close") or {}).get("odds")),
        "moneyline_away_open": american_to_decimal((away_money.get("open") or {}).get("odds")),
        "moneyline_away_close": american_to_decimal((away_money.get("close") or {}).get("odds")),
    }


def parse_leaders(summary: dict[str, Any]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for block in summary.get("leaders") or []:
        team_name = ((block.get("team") or {}).get("displayName")) or ""
        leaders: dict[str, str] = {}
        for category in block.get("leaders") or []:
            name = category.get("name")
            first = ((category.get("leaders") or []) or [{}])[0]
            athlete = ((first.get("athlete") or {}).get("displayName")) or ""
            if name == "pointsPerGame":
                leaders["leading_scorer"] = athlete
            elif name == "assistsPerGame":
                leaders["leading_playmaker"] = athlete
            elif name == "reboundsPerGame":
                leaders["leading_rebounder"] = athlete
        if team_name:
            out[team_name] = leaders
    return out


def parse_injury_details(summary: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for block in summary.get("injuries") or []:
        team_name = ((block.get("team") or {}).get("displayName")) or "未知球队"
        rows = []
        for item in block.get("injuries") or []:
            athlete = item.get("athlete") or {}
            details = item.get("details") or {}
            fantasy = details.get("fantasyStatus") or {}
            rows.append({
                "player": athlete.get("displayName") or "未知球员",
                "position": ((athlete.get("position") or {}).get("abbreviation")) or "",
                "status": item.get("status") or "未知",
                "fantasy_status": fantasy.get("description") or fantasy.get("abbreviation") or "",
                "reason": details.get("type") or item.get("type") or "未注明",
                "updated": item.get("date") or "",
            })
        out[team_name] = rows
    return out


def player_map(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    players: dict[str, dict[str, Any]] = {}
    for team in ((summary.get("boxscore") or {}).get("players")) or []:
        team_name = ((team.get("team") or {}).get("displayName")) or ""
        for stat_group in team.get("statistics") or []:
            keys = stat_group.get("keys") or []
            for athlete_row in stat_group.get("athletes") or []:
                athlete = athlete_row.get("athlete") or {}
                name = athlete.get("displayName")
                if not name:
                    continue
                stats = dict(zip(keys, athlete_row.get("stats") or []))
                players[name] = {
                    "team": team_name,
                    "starter": bool(athlete_row.get("starter")),
                    "position": ((athlete.get("position") or {}).get("abbreviation")) or "",
                    "minutes": parse_clock(stats.get("minutes")),
                    "points": parse_line(stats.get("points")),
                }
    return players


def team_schedule(team_id: str) -> dict[str, Any]:
    return fetch_json(f"{BASE}/teams/{team_id}/schedule")


def completed_events(schedule: dict[str, Any], before: datetime) -> list[dict[str, Any]]:
    events = []
    for event in schedule.get("events") or []:
        comp = (event.get("competitions") or [{}])[0]
        status = (comp.get("status") or {}).get("type") or {}
        if not status.get("completed"):
            continue
        date = event.get("date")
        try:
            event_time = datetime.fromisoformat(str(date).replace("Z", "+00:00"))
        except ValueError:
            continue
        if event_time < before:
            events.append((event_time, event))
    events.sort(key=lambda item: item[0])
    return events


def game_sides(event: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out = {"home": {}, "away": {}}
    comp = (event.get("competitions") or [{}])[0]
    for side in comp.get("competitors") or []:
        home_away = side.get("homeAway")
        if home_away in out:
            out[home_away] = side
    return out


def team_score(event: dict[str, Any], team_id: str) -> tuple[float | None, float | None, str | None]:
    sides = game_sides(event)
    for home_away, side in sides.items():
        team = side.get("team") or {}
        if str(team.get("id") or "") != str(team_id):
            continue
        own = ((side.get("score") or {}).get("value"))
        other_side = sides["away" if home_away == "home" else "home"]
        other = ((other_side.get("score") or {}).get("value"))
        return (float(own) if own is not None else None, float(other) if other is not None else None, home_away)
    return None, None, None


def box_totals(summary: dict[str, Any], team_id: str) -> dict[str, float] | None:
    for team in ((summary.get("boxscore") or {}).get("teams")) or []:
        if str(((team.get("team") or {}).get("id")) or "") != str(team_id):
            continue
        stats = {item.get("name"): item.get("displayValue") for item in team.get("statistics") or []}
        fg = parse_made_attempted(stats.get("fieldGoalsMade-fieldGoalsAttempted"))
        ft = parse_made_attempted(stats.get("freeThrowsMade-freeThrowsAttempted"))
        if not fg or not ft:
            return None
        return {
            "fga": fg[1],
            "fta": ft[1],
            "orb": parse_line(stats.get("offensiveRebounds")) or 0.0,
            "tov": parse_line(stats.get("totalTurnovers")) or parse_line(stats.get("turnovers")) or 0.0,
        }
    return None


def estimate_possessions(fga: float, orb: float, tov: float, fta: float) -> float:
    return fga - orb + tov + 0.44 * fta


def recent_metrics(team_id: str, team_name: str, tipoff: datetime) -> dict[str, Any]:
    try:
        schedule = team_schedule(team_id)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"team_id": team_id, "team": team_name, "error": str(exc)}
    events = completed_events(schedule, tipoff)
    recent = events[-RECENT_LIMIT:]
    games = []
    totals = []
    for event_time, event in recent:
        own, other, home_away = team_score(event, team_id)
        if own is None or other is None:
            continue
        games.append({
            "id": str(event.get("id")),
            "date": event_time.isoformat(),
            "home_away": home_away,
            "points_for": own,
            "points_against": other,
            "total": own + other,
        })
        totals.append(own + other)
    return {
        "team_id": team_id,
        "team": team_name,
        "games": games,
        "games_played": len(games),
        "avg_points_for": sum(item["points_for"] for item in games) / len(games) if games else None,
        "avg_points_against": sum(item["points_against"] for item in games) / len(games) if games else None,
        "avg_total": sum(totals) / len(totals) if totals else None,
        "last_game_date": events[-1][0].isoformat() if events else None,
    }


def attach_box_metrics(recent: dict[str, Any], run_id: int) -> dict[str, Any]:
    games = recent.get("games") or []
    if not games:
        return recent
    if not _metrics_run_current(run_id):
        return recent

    def load(row: dict[str, Any]) -> dict[str, Any]:
        if not _metrics_run_current(run_id):
            row["box_ok"] = False
            return row
        try:
            summary = fetch_json(f"{BASE}/summary?event={row['id']}")
            totals = box_totals(summary, recent["team_id"])
            if totals:
                row["possessions"] = estimate_possessions(totals["fga"], totals["orb"], totals["tov"], totals["fta"])
                row["box_ok"] = True
            else:
                row["box_ok"] = False
        except (urllib.error.URLError, TimeoutError, OSError):
            row["box_ok"] = False
        return row

    rows = [dict(game) for game in games]
    pool = ThreadPoolExecutor(max_workers=BOX_FETCH_WORKERS)
    finished_ids: set[str] = set()
    try:
        futures = {pool.submit(load, row): row["id"] for row in rows}
        done, not_done = wait(futures.keys(), timeout=BOX_BATCH_SECONDS)
        for future in done:
            try:
                row = future.result()
                finished_ids.add(str(row["id"]))
            except (urllib.error.URLError, TimeoutError, OSError):
                finished_ids.add(str(futures[future]))
        for future in not_done:
            future.cancel()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    poss_games = [
        row
        for row in rows
        if str(row.get("id")) in finished_ids and row.get("possessions")
    ]
    if poss_games:
        recent["avg_possessions"] = sum(game["possessions"] for game in poss_games) / len(poss_games)
        recent["ortg"] = 100 * sum(game["points_for"] for game in poss_games) / sum(game["possessions"] for game in poss_games)
        recent["drtg"] = 100 * sum(game["points_against"] for game in poss_games) / sum(game["possessions"] for game in poss_games)
        recent["net_rtg"] = recent["ortg"] - recent["drtg"]
        recent["box_games"] = len(poss_games)
    else:
        recent["avg_possessions"] = None
        recent["ortg"] = None
        recent["drtg"] = None
        recent["net_rtg"] = None
        recent["box_games"] = 0
    return recent


def rank_metrics(teams: list[dict[str, Any]]) -> None:
    def rank(key: str, reverse: bool) -> None:
        valid = [team for team in teams if team.get(key) is not None]
        valid.sort(key=lambda team: team[key], reverse=reverse)
        for index, team in enumerate(valid, start=1):
            team[f"{key}_rank"] = index
            team[f"{key}_rank_pool"] = len(valid)
    rank("avg_possessions", True)
    rank("ortg", True)
    rank("drtg", False)
    rank("net_rtg", True)


def rest_info(team_recent: dict[str, Any], tipoff: datetime) -> dict[str, Any]:
    last = team_recent.get("last_game_date")
    if not last:
        return {"rest_days": None, "b2b": None, "three_in_four": None}
    last_time = datetime.fromisoformat(last)
    tipoff_day = tipoff.astimezone(SLATE_TZ).date()
    last_day = last_time.astimezone(SLATE_TZ).date()
    rest_days = (tipoff_day - last_day).days - 1
    games = team_recent.get("games") or []
    recent_dates = [datetime.fromisoformat(game["date"]).astimezone(SLATE_TZ).date() for game in games]
    window_start = tipoff_day - timedelta(days=3)
    played_in_window = sum(1 for day in recent_dates if window_start <= day < tipoff_day)
    return {
        "rest_days": rest_days,
        "b2b": rest_days == 0,
        "three_in_four": played_in_window >= 2,
    }


def is_unavailable(status: str, fantasy: str) -> bool:
    text = f"{status} {fantasy}".lower()
    return any(token in text for token in ("out", "injured reserve", "suspension", "suspended"))


def rank_ready(team: dict[str, Any], key: str) -> bool:
    return team.get(f"{key}_rank") is not None and (team.get(f"{key}_rank_pool") or 0) >= 25


def in_top(team: dict[str, Any], key: str, n: int) -> bool:
    return rank_ready(team, key) and team[f"{key}_rank"] <= n


def in_bottom(team: dict[str, Any], key: str, n: int) -> bool:
    if not rank_ready(team, key):
        return False
    return team[f"{key}_rank"] >= team[f"{key}_rank_pool"] - n + 1


def rim_protector_questionable(group: dict[str, list[dict[str, Any]]], leaders: dict[str, str]) -> bool:
    for item in (group.get("skeleton") or []) + (group.get("rotation") or []):
        if not item.get("is_questionable") or not is_center(item.get("position")):
            continue
        if item.get("starter") or item.get("player") == leaders.get("leading_rebounder"):
            return True
    return False


def interior_core_out(group: dict[str, list[dict[str, Any]]]) -> bool:
    return any(
        item.get("is_out") and is_center(item.get("position"))
        for item in (group.get("skeleton") or []) + (group.get("rotation") or [])
    )


def classify_skeleton(injuries: list[dict[str, Any]], leaders: dict[str, str], players: dict[str, dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    skeleton = []
    rotation = []
    for item in injuries:
        name = item.get("player") or ""
        position = item.get("position") or ""
        status = (item.get("status") or "").lower()
        fantasy = (item.get("fantasy_status") or "").lower()
        player = players.get(name) or {}
        if not position:
            position = player.get("position") or ""
        position = normalize_pos(position)
        is_leader = name in {leaders.get("leading_scorer"), leaders.get("leading_playmaker"), leaders.get("leading_rebounder")}
        starter = likely_starter(position, name, leaders, player)
        is_skeleton = (
            is_leader
            or is_center(position)
            or (is_guard(position) and starter)
        )
        target = skeleton if is_skeleton else rotation
        target.append({
            **item,
            "position": position,
            "is_skeleton": is_skeleton,
            "is_questionable": (
                "day-to-day" in status
                or "gtd" in fantasy
                or "questionable" in status
                or "questionable" in fantasy
                or "doubtful" in status
                or "doubtful" in fantasy
            ),
            "is_out": is_unavailable(status, fantasy),
            "starter": starter,
        })
    return {"skeleton": skeleton, "rotation": rotation}


def structure_switches(
    away: dict[str, Any],
    home: dict[str, Any],
    away_class: dict[str, Any],
    home_class: dict[str, Any],
    odds: dict[str, Any],
    away_over: float | None,
    home_over: float | None,
) -> tuple[list[str], list[str]]:
    over_switches: list[str] = []
    under_switches: list[str] = []
    if interior_core_out(away_class) and interior_core_out(home_class):
        over_switches.append("双方内线核心缺阵")
    if in_bottom(away, "drtg", 5) or in_bottom(home, "drtg", 5):
        over_switches.append("一方防守效率倒数前5")
    if in_top(away, "avg_possessions", 10) and in_top(home, "avg_possessions", 10):
        over_switches.append("双方节奏联盟前10")
    if (away_over is not None and away_over >= 0.7) or (home_over is not None and home_over >= 0.7):
        over_switches.append("一方近期大球率达到70%")
    if odds.get("total_open") is not None and odds.get("total_close") is not None and odds["total_close"] - odds["total_open"] >= 1.5:
        over_switches.append("总分盘口明显上移")
    if in_bottom(away, "ortg", 10) and in_bottom(home, "ortg", 10):
        if any(item.get("is_out") and is_guard(item.get("position")) for item in away_class["skeleton"] + home_class["skeleton"]):
            under_switches.append("双方进攻后段且核心后卫缺阵")
    if in_bottom(away, "avg_possessions", 10) and in_bottom(home, "avg_possessions", 10):
        under_switches.append("双方节奏联盟后10")
    if (in_top(away, "drtg", 5) and any(item.get("is_out") for item in home_class["skeleton"])) or (in_top(home, "drtg", 5) and any(item.get("is_out") for item in away_class["skeleton"])):
        under_switches.append("一方防守前5且对手骨架缺阵")
    if odds.get("under_close_odds") is not None and odds["under_close_odds"] <= 1.50:
        under_switches.append("小球水位异常低")
    return over_switches, under_switches


def over_rate(games: list[dict[str, Any]], line: float | None) -> float | None:
    if line is None or not games:
        return None
    hits = sum(1 for game in games if game.get("total") is not None and game["total"] > line)
    return hits / len(games)


def overlay_official_injuries(
    injuries: dict[str, list[dict[str, Any]]],
    official_rows: list[dict[str, str]],
    away_name: str,
    home_name: str,
    positions: dict[str, str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    if not official_rows:
        return injuries
    official_by_player = {
        str(row.get("player") or "").lower(): row
        for row in official_rows
        if row.get("player")
    }
    merged: dict[str, list[dict[str, Any]]] = {}
    for team_name, rows in injuries.items():
        updated = []
        for item in rows:
            official = official_by_player.get(str(item.get("player") or "").lower())
            if official:
                updated.append({
                    **item,
                    "status": official.get("status") or item.get("status"),
                    "fantasy_status": official.get("status") or item.get("fantasy_status"),
                    "reason": official.get("reason") or item.get("reason"),
                    "source": "NBA official injury report",
                })
            else:
                updated.append(item)
        merged[team_name] = updated
    known = {str(item.get("player") or "").lower() for rows in merged.values() for item in rows}
    for row in official_rows:
        player = str(row.get("player") or "")
        if not player or player.lower() in known:
            continue
        team = str(row.get("team") or "").replace(" ", "").lower()
        target = away_name if away_name.replace(" ", "").lower() in team or team in away_name.replace(" ", "").lower() else None
        if target is None and (home_name.replace(" ", "").lower() in team or team in home_name.replace(" ", "").lower()):
            target = home_name
        if not target:
            continue
        known_positions = positions or {}
        merged.setdefault(target, []).append({
            "player": player,
            "position": normalize_pos(known_positions.get(player) or ""),
            "status": row.get("status") or "未知",
            "fantasy_status": row.get("status") or "",
            "reason": row.get("reason") or "未注明",
            "updated": "",
            "source": "NBA official injury report",
        })
    return merged


def evaluate_game(
    game: dict[str, Any],
    away: dict[str, Any],
    home: dict[str, Any],
    summary: dict[str, Any],
    official_rows: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    odds = parse_odds(summary)
    leaders = parse_leaders(summary)
    players = player_map(summary)
    positions = {
        name: str(info.get("position") or "")
        for name, info in players.items()
        if info.get("position")
    }
    positions.update(roster_positions(str((game.get("away") or {}).get("id") or "")))
    positions.update(roster_positions(str((game.get("home") or {}).get("id") or "")))
    parsed_injuries = parse_injury_details(summary)
    for rows in parsed_injuries.values():
        for item in rows:
            if item.get("player") and item.get("position"):
                positions[str(item["player"])] = str(item["position"])
    injuries = overlay_official_injuries(
        parsed_injuries,
        official_rows or [],
        game["away"]["name"],
        game["home"]["name"],
        positions,
    )
    away_rest = rest_info(away, datetime.fromisoformat(game["tipoff"].replace("Z", "+00:00")))
    home_rest = rest_info(home, datetime.fromisoformat(game["tipoff"].replace("Z", "+00:00")))
    away_class = classify_skeleton(injuries.get(game["away"]["name"], []), leaders.get(game["away"]["name"], {}), players)
    home_class = classify_skeleton(injuries.get(game["home"]["name"], []), leaders.get(game["home"]["name"], {}), players)
    away_games = away.get("games") or []
    home_games = home.get("games") or []
    away_over = over_rate(away_games, odds["total_close"])
    home_over = over_rate(home_games, odds["total_close"])
    over_switches, under_switches = structure_switches(
        away, home, away_class, home_class, odds, away_over, home_over
    )
    warnings = []
    if odds["total_close"] is not None and odds["total_close"] >= 232.5 and (in_bottom(away, "ortg", 5) or in_bottom(home, "ortg", 5)):
        warnings.append("R18 观察池：进攻倒数前5遇高总分盘口，降置信度")
    if rim_protector_questionable(away_class, leaders.get(game["away"]["name"], {})) or rim_protector_questionable(home_class, leaders.get(game["home"]["name"], {})):
        warnings.append("R19 观察池：首发中锋/护框核心出战成疑，官宣前只给条件单")
    player_view = None
    player_risk = None
    try:
        away_board = build_team_board(
            str((game.get("away") or {}).get("id") or ""),
            str((game.get("away") or {}).get("name") or ""),
            injuries.get(game["away"]["name"], []),
        )
        home_board = build_team_board(
            str((game.get("home") or {}).get("id") or ""),
            str((game.get("home") or {}).get("name") or ""),
            injuries.get(game["home"]["name"], []),
        )
        player_view = matchup_player_view(away_board, home_board)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        player_risk = f"球员评分未生成：{exc}"
    model = project_matchup(
        away,
        home,
        away_rest,
        home_rest,
        away_class,
        home_class,
        odds,
        leaders.get(game["away"]["name"], {}),
        leaders.get(game["home"]["name"], {}),
        roster_experience(str((game.get("away") or {}).get("id") or "")),
        roster_experience(str((game.get("home") or {}).get("id") or "")),
        player_view=player_view,
    )
    decision = decide_total(model, over_switches, under_switches)
    main_direction = decision["main_direction"]
    action = decision["action"]
    confidence = decision["confidence"]
    scenarios = build_scenarios(
        away,
        home,
        away_rest,
        home_rest,
        away_class,
        home_class,
        odds,
        over_switches,
        under_switches,
        leaders.get(game["away"]["name"], {}),
        leaders.get(game["home"]["name"], {}),
        roster_experience(str((game.get("away") or {}).get("id") or "")),
        roster_experience(str((game.get("home") or {}).get("id") or "")),
        away_over,
        home_over,
    )
    if any("R18" in item for item in warnings) and confidence == "中":
        confidence = "低"
    if scenarios.get("frozen"):
        main_direction = "等待官宣"
        action = "条件判断"
        confidence = "低"
        names = "、".join(scenarios.get("players") or [])
        condition = f"骨架出战成疑未官宣：{names}。官宣前不锁死方向。"
        warnings.append("核心出战成疑，先给双边条件，不提前定方向")
    elif any("R19" in item for item in warnings) and action == "轻仓":
        action = "条件判断"
        condition = "赛前确认护框中锋出战状态后再决定是否维持当前方向"
    else:
        condition = ""
    reasons = []
    if decision.get("why"):
        reasons.append(decision["why"])
    reasons.extend(model.get("notes") or [])
    if away.get("ortg") is not None and home.get("ortg") is not None:
        reasons.append(
            f"{game['away']['name']} 近{away.get('box_games') or 0}场估算 ORtg {away['ortg']:.1f}/DRtg {away['drtg']:.1f}，"
            f"{game['home']['name']} 近{home.get('box_games') or 0}场估算 ORtg {home['ortg']:.1f}/DRtg {home['drtg']:.1f}"
        )
    if odds["total_open"] is not None and odds["total_close"] is not None:
        reasons.append(f"公开总分盘口 {odds['total_open']:.1f} → {odds['total_close']:.1f}（{odds['provider']}）")
    if away_class["skeleton"] or home_class["skeleton"]:
        skeleton_text = []
        for team_name, group in ((game["away"]["name"], away_class), (game["home"]["name"], home_class)):
            for item in group["skeleton"]:
                skeleton_text.append(f"{team_name} {item['player']} {item['status']}")
        reasons.append("骨架伤病：" + "；".join(skeleton_text[:4]))
    risks = []
    if warnings:
        risks.extend(warnings)
    if away_rest.get("b2b") or home_rest.get("b2b"):
        risks.append("一方背靠背，体能变量未完全落地")
    if odds["total_close"] is None:
        risks.append("公开总分盘口缺失，主方向不升级")
    if not reasons:
        risks.append("基础数据不足，主方向不升级")
    if player_view:
        if player_view.get("strength_gap_away") is not None and player_view.get("lean") not in {None, "均势", "球员评分缺失"}:
            reasons.append(
                f"球员体系：{player_view['lean']}，可用分差 {player_view.get('strength_gap_away')}"
            )
        elif player_view.get("lean") == "球员评分缺失":
            risks.append("球员评分缺失，本场不按可用阵容比较")
        reasons.extend(player_view.get("notes") or [])
    elif player_risk:
        risks.append(player_risk)
    red_lights = compute_red_lights(
        player_view=player_view,
        odds=odds,
        away_rest=away_rest,
        home_rest=home_rest,
        away_class=away_class,
        home_class=home_class,
    )
    for light in red_lights:
        if light.get("active"):
            risks.append(f"数据红灯·{light.get('label')}：{light.get('detail')}")
    payload = {
        "state": "ready",
        "main_direction": main_direction,
        "confidence": confidence,
        "action": action,
        "condition": condition,
        "over_switches": over_switches,
        "under_switches": under_switches,
        "warnings": warnings,
        "reasons": reasons,
        "risks": risks,
        "odds": odds,
        "model": model,
        "side_view": model.get("side_view"),
        "model_lean": model.get("total_view"),
        "scenarios": scenarios,
        "teams": {
            "away": summarize_team(away, away_rest, away_class, away_over),
            "home": summarize_team(home, home_rest, home_class, home_over),
        },
        "missing": pregame_missing(away, home, odds),
        "players": player_view,
        "red_lights": red_lights,
    }
    attach_recommendation(
        payload,
        chinese_name(game["away"]["name"]) or game["away"]["name"],
        chinese_name(game["home"]["name"]) or game["home"]["name"],
    )
    return payload


def attach_recommendation(result: dict[str, Any], away_name: str, home_name: str) -> None:
    if result.get("state") != "ready":
        return
    model = result.get("model") or {}
    red_lights = result.get("red_lights")
    if not red_lights:
        teams = result.get("teams") or {}
        away_team = teams.get("away") or {}
        home_team = teams.get("home") or {}
        red_lights = compute_red_lights(
            player_view=result.get("players"),
            odds=result.get("odds") or {},
            away_rest={"b2b": away_team.get("b2b"), "rest_days": away_team.get("rest_days")},
            home_rest={"b2b": home_team.get("b2b"), "rest_days": home_team.get("rest_days")},
            away_class={"skeleton": away_team.get("skeleton_injuries") or [], "rotation": away_team.get("rotation_injuries") or []},
            home_class={"skeleton": home_team.get("skeleton_injuries") or [], "rotation": home_team.get("rotation_injuries") or []},
        )
        result["red_lights"] = red_lights
    recommendation = build_recommendation(
        model=model,
        odds=result.get("odds") or {},
        main_direction=result.get("main_direction") or "观望",
        side_view=result.get("side_view") or model.get("side_view") or "观望",
        action=result.get("action") or "观望",
        confidence=result.get("confidence") or "低",
        scenarios=result.get("scenarios") or {},
        player_view=result.get("players"),
        red_lights=red_lights,
        waiting_official=result.get("main_direction") == "等待官宣",
        home_name=home_name,
        away_name=away_name,
    )
    result["recommendation"] = recommendation
    result["subjective_lean"] = recommendation.get("subjective_lean")
    result["decision_state"] = recommendation.get("decision_state")


def summarize_team(team: dict[str, Any], rest: dict[str, Any], injuries: dict[str, Any], recent_over: float | None) -> dict[str, Any]:
    return {
        "name": team.get("team"),
        "games_played": team.get("games_played"),
        "box_games": team.get("box_games"),
        "avg_possessions": team.get("avg_possessions"),
        "avg_possessions_rank": team.get("avg_possessions_rank"),
        "ortg": team.get("ortg"),
        "ortg_rank": team.get("ortg_rank"),
        "drtg": team.get("drtg"),
        "drtg_rank": team.get("drtg_rank"),
        "net_rtg": team.get("net_rtg"),
        "net_rtg_rank": team.get("net_rtg_rank"),
        "avg_total": team.get("avg_total"),
        "recent_over_rate": recent_over,
        "rest_days": rest.get("rest_days"),
        "b2b": rest.get("b2b"),
        "three_in_four": rest.get("three_in_four"),
        "skeleton_injuries": injuries.get("skeleton") or [],
        "rotation_injuries": injuries.get("rotation") or [],
    }


def pregame_missing(away: dict[str, Any], home: dict[str, Any], odds: dict[str, Any]) -> list[str]:
    missing = []
    for label, team in (("客队", away), ("主队", home)):
        if team.get("error"):
            missing.append(f"{label}近期赛程未取到")
        if team.get("ortg") is None:
            missing.append(f"{label}效率估算缺失")
        if team.get("avg_possessions") is None:
            missing.append(f"{label}节奏估算缺失")
    if odds.get("total_close") is None:
        missing.append("公开总分盘口缺失")
    if odds.get("spread_home_close") is None:
        missing.append("公开让分盘口缺失")
    return missing


def league_teams() -> list[dict[str, str]]:
    payload = fetch_json(f"{BASE}/teams")
    teams = []
    for item in (((payload.get("sports") or [{}])[0].get("leagues") or [{}])[0].get("teams") or []):
        team = item.get("team") or {}
        if team.get("id") and team.get("displayName"):
            teams.append({"id": str(team["id"]), "name": team["displayName"]})
    return teams


_METRICS_CACHE: dict[str, Any] = {"at": None, "teams": {}}
_METRICS_RUN_ID = 0
_METRICS_RUN_LOCK = threading.Lock()


def _begin_metrics_run() -> int:
    global _METRICS_RUN_ID
    with _METRICS_RUN_LOCK:
        _METRICS_RUN_ID += 1
        return _METRICS_RUN_ID


def _metrics_run_current(run_id: int) -> bool:
    with _METRICS_RUN_LOCK:
        return run_id == _METRICS_RUN_ID
_ROSTER_CACHE: dict[str, dict[str, str]] = {}
_ROSTER_EXPERIENCE: dict[str, dict[str, int]] = {}
METRICS_CACHE_SECONDS = 600
TEAM_METRICS_TIMEOUT = 45
METRICS_BATCH_TIMEOUT = TEAM_METRICS_TIMEOUT * 4
BOX_FETCH_WORKERS = 2
BOX_BATCH_SECONDS = 28


def metrics_incomplete(team: dict[str, Any]) -> bool:
    if team.get("error"):
        return True
    return bool(team.get("games_played")) and not team.get("box_games")


def roster_positions(team_id: str) -> dict[str, str]:
    if not team_id:
        return {}
    cached = _ROSTER_CACHE.get(team_id)
    if cached is not None:
        return cached
    try:
        payload = fetch_json(f"{BASE}/teams/{team_id}/roster")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return {}
    positions: dict[str, str] = {}
    experience: dict[str, int] = {}
    for athlete in payload.get("athletes") or []:
        name = athlete.get("displayName")
        abbr = ((athlete.get("position") or {}).get("abbreviation")) or ""
        if name and abbr:
            positions[str(name)] = str(abbr)
        years = (athlete.get("experience") or {}).get("years")
        if name and years is not None:
            experience[str(name)] = int(years)
    _ROSTER_CACHE[team_id] = positions
    _ROSTER_EXPERIENCE[team_id] = experience
    return positions


def roster_experience(team_id: str) -> dict[str, int]:
    roster_positions(team_id)
    return dict(_ROSTER_EXPERIENCE.get(team_id) or {})


def cached_metrics_ready(as_of: datetime) -> dict[str, dict[str, Any]] | None:
    cached_at = _METRICS_CACHE.get("at")
    cached = dict(_METRICS_CACHE.get("teams") or {})
    if not cached_at or (as_of - cached_at).total_seconds() >= METRICS_CACHE_SECONDS:
        return None
    if len(cached) < 25 or any(metrics_incomplete(team) for team in cached.values()):
        return None
    return cached


def _team_metrics_for_run(team: dict[str, Any], as_of: datetime, run_id: int) -> dict[str, Any]:
    if not _metrics_run_current(run_id):
        return {"id": team["id"], "error": "stale metrics run"}
    return attach_box_metrics(recent_metrics(team["id"], team["name"], as_of), run_id)


def league_metrics(as_of: datetime) -> dict[str, dict[str, Any]]:
    ready = cached_metrics_ready(as_of)
    if ready is not None:
        return ready
    run_id = _begin_metrics_run()
    cached = dict(_METRICS_CACHE.get("teams") or {})
    try:
        teams = league_teams()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        if cached:
            return cached
        raise
    team_metrics: dict[str, dict[str, Any]] = {}
    pending = []
    cached_at = _METRICS_CACHE.get("at")
    cache_fresh = bool(cached_at and (as_of - cached_at).total_seconds() < METRICS_CACHE_SECONDS)
    for team in teams:
        cached_team = cached.get(team["id"])
        if cache_fresh and cached_team and not metrics_incomplete(cached_team):
            team_metrics[team["id"]] = cached_team
        else:
            pending.append(team)
    if pending:
        pool = ThreadPoolExecutor(max_workers=6)
        try:
            futures = {
                pool.submit(_team_metrics_for_run, team, as_of, run_id): team["id"]
                for team in pending
            }
            batch_timeout = min(360, max(METRICS_BATCH_TIMEOUT, len(pending) * 10))
            done, not_done = wait(futures.keys(), timeout=batch_timeout)
            for future in done:
                team_id = futures[future]
                try:
                    team_metrics[team_id] = future.result()
                except (OSError, ValueError, urllib.error.URLError):
                    team_metrics[team_id] = cached.get(team_id) or {
                        "id": team_id,
                        "error": "team metrics failed",
                    }
            for future in not_done:
                future.cancel()
                team_id = futures[future]
                team_metrics[team_id] = cached.get(team_id) or {
                    "id": team_id,
                    "error": "team metrics timeout",
                }
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    rank_metrics(list(team_metrics.values()))
    complete = {team_id: team for team_id, team in team_metrics.items() if not metrics_incomplete(team)}
    _METRICS_CACHE["teams"] = complete
    if complete:
        _METRICS_CACHE["at"] = as_of
    return team_metrics


def build_pregame(games: list[dict[str, Any]], official: dict[str, Any] | None = None) -> dict[str, Any]:
    upcoming = [game for game in games if game.get("state") == "pre" and game.get("tipoff")]
    if not upcoming:
        return {"generated_at": datetime.now(timezone.utc).isoformat(), "games": {}}
    as_of = datetime.now(timezone.utc)
    team_metrics = league_metrics(as_of)
    results = {}
    for game in upcoming:
        try:
            summary = fetch_json(f"{BASE}/summary?event={game['id']}")
            away = team_metrics.get(str(game["away"].get("id"))) or {}
            home = team_metrics.get(str(game["home"].get("id"))) or {}
            official_rows = []
            if official and official.get("ok"):
                from nba.official_injuries import injuries_for_matchup
                official_rows = injuries_for_matchup(
                    official,
                    str((game.get("away") or {}).get("abbr") or ""),
                    str((game.get("home") or {}).get("abbr") or ""),
                )
            result = evaluate_game(game, away, home, summary, official_rows)
            if official and not official.get("ok"):
                result.setdefault("missing", []).append("官方伤病报告未取到")
            elif official and official.get("ok") and not official_rows:
                result.setdefault("missing", []).append("官方伤病报告未匹配到本场")
            if any(row.get("status") == "NOT YET SUBMITTED" for row in official_rows):
                result["main_direction"] = "等待官宣"
                result["action"] = "条件判断"
                result["confidence"] = "低"
                result["condition"] = "官方伤病报告尚未提交，官宣前不锁死方向。"
                result.setdefault("risks", []).append("官方伤病报告尚未提交，先等待官宣")
            attach_recommendation(
                result,
                chinese_name(str(game["away"].get("name") or "")) or str(game["away"].get("name") or ""),
                chinese_name(str(game["home"].get("name") or "")) or str(game["home"].get("name") or ""),
            )
            results[game["id"]] = result
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            results[game["id"]] = {
                "state": "error",
                "main_direction": "观望",
                "confidence": "低",
                "action": "观望",
                "condition": "",
                "warnings": [],
                "reasons": [],
                "risks": ["赛前判断数据未取到"],
                "missing": [f"赛前判断未生成：{exc}"],
            }
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "games": results}
