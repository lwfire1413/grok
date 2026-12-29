"""NBA team names: Chinese display, English/abbr search keys."""

from __future__ import annotations

from typing import Any

# ESPN abbreviation is the lookup key. English names stay for source matching.
TEAMS: dict[str, dict[str, Any]] = {
    "ATL": {"zh": "老鹰", "en": "Atlanta Hawks", "aliases": ["atlanta", "hawks", "亚特兰大", "老鹰"]},
    "BOS": {"zh": "凯尔特人", "en": "Boston Celtics", "aliases": ["boston", "celtics", "波士顿", "凯尔特人", "绿军"]},
    "BKN": {"zh": "篮网", "en": "Brooklyn Nets", "aliases": ["brooklyn", "nets", "布鲁克林", "篮网"]},
    "CHA": {"zh": "黄蜂", "en": "Charlotte Hornets", "aliases": ["charlotte", "hornets", "夏洛特", "黄蜂"]},
    "CHI": {"zh": "公牛", "en": "Chicago Bulls", "aliases": ["chicago", "bulls", "芝加哥", "公牛"]},
    "CLE": {"zh": "骑士", "en": "Cleveland Cavaliers", "aliases": ["cleveland", "cavaliers", "cavs", "克利夫兰", "骑士"]},
    "DAL": {"zh": "独行侠", "en": "Dallas Mavericks", "aliases": ["dallas", "mavericks", "mavs", "达拉斯", "独行侠", "小牛"]},
    "DEN": {"zh": "掘金", "en": "Denver Nuggets", "aliases": ["denver", "nuggets", "丹佛", "掘金"]},
    "DET": {"zh": "活塞", "en": "Detroit Pistons", "aliases": ["detroit", "pistons", "底特律", "活塞"]},
    "GS": {"zh": "勇士", "en": "Golden State Warriors", "aliases": ["gsw", "golden state", "warriors", "金州", "勇士"]},
    "HOU": {"zh": "火箭", "en": "Houston Rockets", "aliases": ["houston", "rockets", "休斯敦", "火箭"]},
    "IND": {"zh": "步行者", "en": "Indiana Pacers", "aliases": ["indiana", "pacers", "印第安纳", "步行者"]},
    "LAC": {"zh": "快船", "en": "LA Clippers", "aliases": ["la", "clippers", "los angeles clippers", "la clippers", "洛杉矶快船", "快船"]},
    "LAL": {"zh": "湖人", "en": "Los Angeles Lakers", "aliases": ["la", "lakers", "la lakers", "洛杉矶湖人", "湖人"]},
    "MEM": {"zh": "灰熊", "en": "Memphis Grizzlies", "aliases": ["memphis", "grizzlies", "孟菲斯", "灰熊"]},
    "MIA": {"zh": "热火", "en": "Miami Heat", "aliases": ["miami", "heat", "迈阿密", "热火"]},
    "MIL": {"zh": "雄鹿", "en": "Milwaukee Bucks", "aliases": ["milwaukee", "bucks", "密尔沃基", "雄鹿"]},
    "MIN": {"zh": "森林狼", "en": "Minnesota Timberwolves", "aliases": ["minnesota", "timberwolves", "wolves", "明尼苏达", "森林狼"]},
    "NO": {"zh": "鹈鹕", "en": "New Orleans Pelicans", "aliases": ["nop", "new orleans", "pelicans", "新奥尔良", "鹈鹕"]},
    "NY": {"zh": "尼克斯", "en": "New York Knicks", "aliases": ["nyk", "new york", "knicks", "纽约", "尼克斯"]},
    "OKC": {"zh": "雷霆", "en": "Oklahoma City Thunder", "aliases": ["oklahoma city", "thunder", "俄克拉荷马", "雷霆"]},
    "ORL": {"zh": "魔术", "en": "Orlando Magic", "aliases": ["orlando", "magic", "奥兰多", "魔术"]},
    "PHI": {"zh": "76人", "en": "Philadelphia 76ers", "aliases": ["philadelphia", "76ers", "sixers", "费城", "76人"]},
    "PHX": {"zh": "太阳", "en": "Phoenix Suns", "aliases": ["phoenix", "suns", "菲尼克斯", "太阳"]},
    "POR": {"zh": "开拓者", "en": "Portland Trail Blazers", "aliases": ["portland", "trail blazers", "blazers", "波特兰", "开拓者"]},
    "SAC": {"zh": "国王", "en": "Sacramento Kings", "aliases": ["sacramento", "kings", "萨克拉门托", "国王"]},
    "SA": {"zh": "马刺", "en": "San Antonio Spurs", "aliases": ["sas", "san antonio", "spurs", "圣安东尼奥", "马刺"]},
    "TOR": {"zh": "猛龙", "en": "Toronto Raptors", "aliases": ["toronto", "raptors", "多伦多", "猛龙"]},
    "UTAH": {"zh": "爵士", "en": "Utah Jazz", "aliases": ["uta", "utah", "jazz", "犹他", "爵士"]},
    "WSH": {"zh": "奇才", "en": "Washington Wizards", "aliases": ["was", "washington", "wizards", "华盛顿", "奇才"]},
}

ABBR_CODES = {abbr.lower() for abbr in TEAMS}
ABBR_CODES.update({"gsw", "nyk", "nop", "sas", "uta", "was"})
_EN_TO_ABBR = {row["en"].lower(): abbr for abbr, row in TEAMS.items()}
_ALIAS_TO_ABBR: dict[str, str] = {}
for abbr, row in TEAMS.items():
    _ALIAS_TO_ABBR[abbr.lower()] = abbr
    _ALIAS_TO_ABBR[row["zh"]] = abbr
    _ALIAS_TO_ABBR[row["en"].lower()] = abbr
    for alias in row["aliases"]:
        _ALIAS_TO_ABBR[str(alias).lower()] = abbr

STATUS_ZH = {
    "out": "缺阵",
    "doubtful": "出战成疑",
    "questionable": "出战成疑",
    "day-to-day": "出战成疑",
    "probable": "可能出战",
    "available": "可出战",
    "gtd": "赛前决定",
}


def resolve_abbr(value: str | None) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.upper() in TEAMS:
        return text.upper()
    return _ALIAS_TO_ABBR.get(text.lower()) or _EN_TO_ABBR.get(text.lower())


def chinese_name(team: dict[str, Any] | str | None) -> str:
    if isinstance(team, dict):
        abbr = resolve_abbr(team.get("abbr")) or resolve_abbr(team.get("name"))
        if abbr:
            return TEAMS[abbr]["zh"]
        return str(team.get("name") or "")
    abbr = resolve_abbr(team)
    if abbr:
        return TEAMS[abbr]["zh"]
    return str(team or "")


def search_keys(team: dict[str, Any]) -> list[str]:
    abbr = resolve_abbr(team.get("abbr")) or resolve_abbr(team.get("name"))
    keys = [
        str(team.get("name") or ""),
        str(team.get("abbr") or ""),
        chinese_name(team),
    ]
    if abbr:
        row = TEAMS[abbr]
        keys.extend([row["en"], row["zh"], abbr, *row["aliases"]])
        keys.extend(row["en"].split())
    return [str(key).strip().lower() for key in keys if str(key).strip()]


def search_blob(team: dict[str, Any]) -> str:
    return " ".join(search_keys(team))


def team_matches_query(team: dict[str, Any], query: str) -> bool:
    needle = str(query or "").strip().lower()
    if not needle:
        return True
    keys = search_keys(team)
    if needle in keys:
        return True
    # A full abbreviation must stay exact, otherwise SA would also hit Sacramento.
    if needle in ABBR_CODES:
        return False
    return any(key.startswith(needle) for key in keys)


def matches_query(game: dict[str, Any], query: str) -> bool:
    needle = str(query or "").strip().lower()
    if not needle:
        return True
    return team_matches_query(game.get("away") or {}, needle) or team_matches_query(game.get("home") or {}, needle)


def localize_text(text: str) -> str:
    out = str(text or "")
    for row in sorted(TEAMS.values(), key=lambda item: len(item["en"]), reverse=True):
        out = out.replace(row["en"], row["zh"])
    return out


def localize_status(status: str | None) -> str:
    raw = str(status or "").strip()
    return STATUS_ZH.get(raw.lower(), raw)


def attach_team_display(team: dict[str, Any]) -> dict[str, Any]:
    attached = dict(team)
    attached["name_en"] = attached.get("name")
    attached["name_zh"] = chinese_name(attached)
    attached["search"] = search_blob(attached)
    attached["search_keys"] = search_keys(attached)
    return attached


def present_injury(item: dict[str, Any]) -> dict[str, Any]:
    row = dict(item)
    row["team_en"] = row.get("team")
    row["team"] = chinese_name(row.get("team"))
    row["status_en"] = row.get("status")
    row["status"] = localize_status(row.get("status"))
    return row


def spread_text(home_name: str, away_name: str, spread_home: Any) -> str:
    try:
        line = float(spread_home)
    except (TypeError, ValueError):
        return "让分盘缺失"
    if line == 0:
        return "平手盘"
    if line < 0:
        return f"{home_name}让 {abs(line):.1f} 分"
    return f"{home_name}受让 {abs(line):.1f} 分"


def present_pregame(pregame: dict[str, Any] | None) -> dict[str, Any] | None:
    if not pregame:
        return pregame
    out = dict(pregame)
    for key in ("reasons", "risks", "missing", "warnings", "over_switches", "under_switches"):
        if out.get(key):
            out[key] = [localize_text(item) for item in out[key]]
    teams = dict(out.get("teams") or {})
    for side in ("away", "home"):
        if teams.get(side):
            team = dict(teams[side])
            team["name_en"] = team.get("name")
            team["name_zh"] = chinese_name(team.get("name"))
            team["name"] = team["name_zh"] or team.get("name")
            teams[side] = team
    out["teams"] = teams
    odds = out.get("odds") or {}
    home_name = ((teams.get("home") or {}).get("name")) or "主队"
    away_name = ((teams.get("away") or {}).get("name")) or "客队"
    out["spread_text"] = spread_text(home_name, away_name, odds.get("spread_home_close"))
    players = out.get("players")
    if isinstance(players, dict):
        view = dict(players)
        for side, fallback in (("away", away_name), ("home", home_name)):
            board = dict(view.get(side) or {})
            if board:
                board["team_zh"] = chinese_name(board.get("team")) or fallback
                view[side] = board
        out["players"] = view
    return out


def present_game(game: dict[str, Any]) -> dict[str, Any]:
    out = dict(game)
    if out.get("away"):
        out["away"] = attach_team_display(out["away"])
    if out.get("home"):
        out["home"] = attach_team_display(out["home"])
    if out.get("injuries"):
        out["injuries"] = [present_injury(item) for item in out["injuries"]]
    if "pregame" in out:
        out["pregame"] = present_pregame(out.get("pregame"))
    review = out.get("review")
    if isinstance(review, dict) and review.get("locked"):
        locked = present_pregame(review.get("locked"))
        out["review"] = {**review, "locked": locked}
    return out