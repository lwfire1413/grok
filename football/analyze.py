"""Turn collected match facts into a sourced, step-by-step analysis."""

from __future__ import annotations

from typing import Any

from football.odds import american_to_decimal, implied_probs, overround
from football.stance import STANCE, market_lean, our_lean


def analyze_match(match: dict[str, Any], previous: dict[str, Any] | None = None) -> dict[str, Any]:
    summary = match.get("summary") or {}
    home = match.get("home") or {}
    away = match.get("away") or {}
    market = read_market(match, summary)
    form_home = recent_form(summary, home.get("id"))
    form_away = recent_form(summary, away.get("id"))
    table_home = standing(summary, home.get("name"))
    table_away = standing(summary, away.get("name"))
    movement = line_movement(market, previous)

    missing = missing_dimensions(match, summary, market)
    structure = infer_structure(form_home, form_away)
    traps = check_traps(market, movement, form_home, form_away)
    conclusion = conclude(match, market, form_home, form_away, table_home, table_away, structure, traps)

    steps = [
        step(1, "基础事实", facts_text(match, table_home, table_away), "ESPN scoreboard / standings"),
        step(2, "伤停", injury_text(summary), "ESPN summary rosters"),
        step(3, "结构推断", structure["text"], "近5场进失球，仅作推断"),
        step(4, "替补与名单", roster_text(summary), "ESPN summary rosters"),
        step(5, "战意", motivation_text(table_home, table_away), "积分榜位置，战意仍需人工确认"),
        step(6, "近况体能", form_text(home, away, form_home, form_away), "ESPN lastFiveGames"),
        step(7, "盘口轨迹", market_text(market, movement), market.get("provider") or "ESPN odds"),
        step(8, "价格隐含概率", probability_text(market), "由公开胜平负价格换算，已去掉返还差额"),
        step(9, "价格与近况是否同向", alignment_text(market, form_home, form_away), "近况与隐含概率对照"),
        step(10, "预警检查", trap_text(traps), "规则库 R5/R7/R8 及大小球变动"),
        step(11, "场地", f"场地：{match.get('venue') or '未知'}。天气坐标未提供，本维度标记未知。", "ESPN venue"),
        step(12, "场外新闻", news_text(summary), "ESPN news"),
        step(13, "一致与矛盾", matrix_text(market, form_home, form_away, traps), "以上步骤汇总"),
        step(14, "分析结论", conclusion["text"] + " 推翻条件：" + conclusion["invalidate"], "我们自己的判断规则，价格只作对照"),
        step(15, "赛后复盘", review_text(match), "赛果回写"),
    ]

    return {
        "id": match.get("id"),
        "league": match.get("league"),
        "league_name": match.get("league_name"),
        "kickoff": match.get("kickoff"),
        "state": match.get("state"),
        "completed": bool(match.get("completed")),
        "status": match.get("status"),
        "detail": match.get("detail"),
        "clock": match.get("clock"),
        "venue": match.get("venue"),
        "home": home,
        "away": away,
        "market": market,
        "movement": movement,
        "structure": structure,
        "traps": traps,
        "conclusion": conclusion,
        "missing": missing,
        "steps": steps,
        "sources": [
            match.get("source"),
            f"https://site.api.espn.com/apis/site/v2/sports/soccer/{match.get('league')}/summary?event={match.get('id')}",
        ],
        "summary_ok": bool(match.get("summary_ok")),
    }


def step(number: int, title: str, text: str, source: str) -> dict[str, Any]:
    return {"n": number, "title": title, "text": text, "source": source}


def first_odds(entries: Any) -> dict[str, Any] | None:
    if not isinstance(entries, list):
        return None
    for entry in entries:
        if isinstance(entry, dict) and (entry.get("moneyline") or entry.get("drawOdds") or entry.get("provider")):
            return entry
    return None


def read_market(match: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
    raw = first_odds(summary.get("odds")) or first_odds([match.get("odds_board")]) or {}
    money = raw.get("moneyline") or {}
    home_close = american_to_decimal(((money.get("home") or {}).get("close") or {}).get("odds"))
    draw_close = american_to_decimal(((money.get("draw") or {}).get("close") or {}).get("odds") or (raw.get("drawOdds") or {}).get("moneyLine"))
    away_close = american_to_decimal(((money.get("away") or {}).get("close") or {}).get("odds"))
    home_open = american_to_decimal(((money.get("home") or {}).get("open") or {}).get("odds"))
    draw_open = american_to_decimal(((money.get("draw") or {}).get("open") or {}).get("odds"))
    away_open = american_to_decimal(((money.get("away") or {}).get("open") or {}).get("odds"))
    total = raw.get("total") or {}
    spread = raw.get("pointSpread") or {}
    probs = implied_probs(home_close, draw_close, away_close)
    return {
        "provider": ((raw.get("provider") or {}).get("name")),
        "home_odds": home_close,
        "draw_odds": draw_close,
        "away_odds": away_close,
        "home_open": home_open,
        "draw_open": draw_open,
        "away_open": away_open,
        "probs": probs,
        "overround": overround(home_close, draw_close, away_close),
        "total_line": raw.get("overUnder"),
        "total_open": ((total.get("over") or {}).get("open") or {}).get("line"),
        "total_close": ((total.get("over") or {}).get("close") or {}).get("line"),
        "spread_home": ((spread.get("home") or {}).get("close") or {}).get("line"),
        "spread_open": ((spread.get("home") or {}).get("open") or {}).get("line"),
        "details": raw.get("details"),
    }


def recent_form(summary: dict[str, Any], team_id: str | None) -> dict[str, Any]:
    blocks = summary.get("lastFiveGames") or []
    chosen = None
    for block in blocks:
        if str((block.get("team") or {}).get("id") or "") == str(team_id or ""):
            chosen = block
            break
    events = (chosen or {}).get("events") or []
    wins = draws = losses = gf = ga = 0
    lines = []
    for event in events[:5]:
        result = event.get("gameResult")
        if result == "W":
            wins += 1
        elif result == "D":
            draws += 1
        elif result == "L":
            losses += 1
        scored, conceded = goals_for_team(event, team_id)
        gf += scored
        ga += conceded
        opponent = ((event.get("opponent") or {}).get("displayName")) or "对手"
        lines.append(f"{result or '?'} {event.get('score') or ''} vs {opponent}")
    played = wins + draws + losses
    return {
        "played": played,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "gf": gf,
        "ga": ga,
        "ppg": (wins * 3 + draws) / played if played else None,
        "lines": lines,
    }


def goals_for_team(event: dict[str, Any], team_id: str | None) -> tuple[int, int]:
    try:
        home_score = int(event.get("homeTeamScore") or 0)
        away_score = int(event.get("awayTeamScore") or 0)
    except ValueError:
        return 0, 0
    if str(event.get("homeTeamId") or "") == str(team_id or ""):
        return home_score, away_score
    return away_score, home_score


def standing(summary: dict[str, Any], team_name: str | None) -> dict[str, Any] | None:
    groups = ((summary.get("standings") or {}).get("groups")) or []
    for group in groups:
        for entry in ((group.get("standings") or {}).get("entries")) or []:
            if entry.get("team") == team_name:
                stats = {s.get("name"): s.get("displayValue") for s in entry.get("stats") or []}
                return {
                    "rank": stats.get("rank"),
                    "points": stats.get("points"),
                    "played": stats.get("gamesPlayed"),
                    "record": stats.get("overall"),
                }
    return None


def line_movement(market: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    prev_market = (previous or {}).get("market") or {}
    return {
        "home_from_open": delta(market.get("home_open"), market.get("home_odds")),
        "away_from_open": delta(market.get("away_open"), market.get("away_odds")),
        "draw_from_open": delta(market.get("draw_open"), market.get("draw_odds")),
        "home_since_last": delta(prev_market.get("home_odds"), market.get("home_odds")),
        "total_open": market.get("total_open"),
        "total_close": market.get("total_close"),
        "spread_open": market.get("spread_open"),
        "spread_close": market.get("spread_home"),
    }


def delta(old: float | None, new: float | None) -> float | None:
    if old is None or new is None:
        return None
    return round(new - old, 3)


def missing_dimensions(match: dict[str, Any], summary: dict[str, Any], market: dict[str, Any]) -> list[str]:
    missing = []
    if not match.get("summary_ok"):
        missing.append("比赛详情未取到")
    if not market.get("probs"):
        missing.append("胜平负价格不完整")
    if not roster_names(summary):
        missing.append("首发或伤停名单未公布")
    missing.extend(["xG/xGA/PPDA 本轮数据源未提供", "交易所成交量未提供", "天气未提供"])
    return missing


def infer_structure(home: dict[str, Any], away: dict[str, Any]) -> dict[str, str]:
    if not home.get("played") or not away.get("played"):
        return {"label": "未知", "text": "结构定性：未知。近况样本不足，不能判断压制、对攻、克制或消耗。"}
    home_total = (home["gf"] + home["ga"]) / home["played"]
    away_total = (away["gf"] + away["ga"]) / away["played"]
    avg = (home_total + away_total) / 2
    if avg >= 3.0:
        label = "对攻候选"
    elif avg <= 2.0:
        label = "消耗候选"
    elif home["gf"] / home["played"] >= 1.6 and away["ga"] / away["played"] >= 1.4:
        label = "主队压制候选"
    elif away["gf"] / away["played"] >= 1.6 and home["ga"] / home["played"] >= 1.4:
        label = "客队压制候选"
    else:
        label = "克制或胶着候选"
    text = (
        f"结构定性：{label}。依据是近况场均相关进球，主队近况进{home['gf']}失{home['ga']}，"
        f"客队近况进{away['gf']}失{away['ga']}。这不是战术确认，首发和场面数据缺失时只能作候选。"
    )
    return {"label": label, "text": text}


def check_traps(market: dict[str, Any], movement: dict[str, Any], home: dict[str, Any], away: dict[str, Any]) -> list[dict[str, str]]:
    traps = []
    home_odds = market.get("home_odds")
    draw_odds = market.get("draw_odds")
    home_move = movement.get("home_from_open")
    cheap = home_odds is not None and 1.80 <= home_odds <= 1.95 and home_move is not None and home_move > 0.02
    traps.append({
        "id": "R5",
        "name": "便宜主胜且价格走高",
        "hit": "触发" if cheap else "未触发",
        "reason": f"主胜现价 {fmt_odds(home_odds)}，相对开盘变化 {fmt_delta(home_move)}。",
    })
    low_draw = draw_odds is not None and 2.70 <= draw_odds <= 3.10
    traps.append({
        "id": "R8",
        "name": "平局价格偏低",
        "hit": "触发" if low_draw else "未触发",
        "reason": f"平局现价 {fmt_odds(draw_odds)}。",
    })
    total_up = False
    try:
        if market.get("total_open") and market.get("total_close"):
            total_up = parse_line(market["total_close"]) > parse_line(market["total_open"])
    except ValueError:
        total_up = False
    traps.append({
        "id": "OU",
        "name": "大小球线上升",
        "hit": "触发" if total_up else "未触发",
        "reason": f"大小球从 {market.get('total_open') or '未知'} 到 {market.get('total_close') or market.get('total_line') or '未知'}。",
    })
    form_gap = None
    if home.get("ppg") is not None and away.get("ppg") is not None:
        form_gap = home["ppg"] - away["ppg"]
    form_hit = form_gap is not None and form_gap < -0.4 and home_odds is not None and home_odds < 2.0
    if form_gap is None:
        form_reason = "近况不足，无法比较。"
    elif form_hit:
        form_reason = "主队近况积分效率低于客队，但主胜价格仍偏低。"
    else:
        form_reason = (
            f"主队近况积分效率差 {form_gap:.2f}，主胜现价 {fmt_odds(home_odds)}，"
            "未同时满足近况落后且主胜价格偏低。"
        )
    traps.append({
        "id": "FORM",
        "name": "近况与主胜热度相反",
        "hit": "触发" if form_hit else "未触发",
        "reason": form_reason,
    })
    return traps


def conclude(
    match: dict[str, Any],
    market: dict[str, Any],
    home: dict[str, Any],
    away: dict[str, Any],
    table_home: dict[str, Any] | None,
    table_away: dict[str, Any] | None,
    structure: dict[str, str],
    traps: list[dict[str, str]],
) -> dict[str, Any]:
    judgment = our_lean(home, away)
    lean = judgment["lean"]
    price_lean = market_lean(market.get("probs"))
    hits = [t["name"] for t in traps if t["hit"] == "触发"]
    upset = 1
    if hits:
        upset += 1
    if "未知" in structure["label"]:
        upset += 1
    if not match.get("summary_ok"):
        upset += 1
    upset = min(upset, 5)
    home_side = match.get("home") or {}
    away_side = match.get("away") or {}
    if match.get("completed"):
        text = (
            f"比赛已结束，赛果 {home_side.get('name')} {home_side.get('score')} : {away_side.get('score')} {away_side.get('name')}。"
            f"我们赛前的判断口径是{lean}。收盘公开价格偏向{price_lean}。这是赛后对照，不是新的赛前判断。"
            f"结构候选为{structure['label']}。"
            f"触发预警：{'、'.join(hits) if hits else '无'}。"
        )
    elif match.get("state") == "post":
        text = (
            f"比赛状态是{match.get('status') or '未完成'}，还没有正式赛果，不计准确率。"
            f"当前判断口径是{lean}。"
        )
    else:
        text = (
            f"我们的判断是{lean}。{judgment['reason']}"
            f"公开价格偏向{price_lean}，只作对照。"
            f"结构候选为{structure['label']}。"
            f"触发预警：{'、'.join(hits) if hits else '无'}。"
            f"冷门观察等级 {upset}/5。"
            "伤停、xG 和成交量缺失时，这个方向只能当作待验证判断。"
        )
    invalidate = "若首发显示主力骨架缺阵，或临场主价格反向大幅变动，当前方向作废。"
    return {
        "lean": lean,
        "market_lean": price_lean,
        "stance": STANCE,
        "upset_level": upset,
        "text": text,
        "invalidate": invalidate,
        "table_home": table_home,
        "table_away": table_away,
    }


def review_text(match: dict[str, Any]) -> str:
    if not match.get("completed"):
        return "比赛尚未完成，复盘待正式赛果出来后再填。禁止在赛前写判断失误。"
    home = match.get("home") or {}
    away = match.get("away") or {}
    return (
        f"赛果 {home.get('name')} {home.get('score')} : {away.get('score')} {away.get('name')}。"
        "复盘需人工定位错在第几步，并决定是否新增规则。"
    )


def facts_text(match: dict[str, Any], home: dict[str, Any] | None, away: dict[str, Any] | None) -> str:
    hs = match.get("home") or {}
    aws = match.get("away") or {}
    return (
        f"{match.get('league_name')}，{hs.get('name')} 对 {aws.get('name')}，"
        f"开球 {match.get('kickoff')}，状态 {match.get('status')}。"
        f"主队战绩 {hs.get('record') or '未知'}，排名 {rank_text(home)}；"
        f"客队战绩 {aws.get('record') or '未知'}，排名 {rank_text(away)}。"
        + (
            "尚未开赛。"
            if match.get("state") == "pre"
            else (
                f"比分 {hs.get('score') or '-'} : {aws.get('score') or '-'}。"
                if match.get("completed") or match.get("state") == "in"
                else f"状态 {match.get('status') or '未完成'}，尚无正式赛果。"
            )
        )
    )


def rank_text(row: dict[str, Any] | None) -> str:
    if not row:
        return "未知"
    return f"{row.get('rank') or '未知'}（{row.get('points') or '?'}分）"


def injury_text(summary: dict[str, Any]) -> str:
    names = roster_names(summary)
    if not names:
        return "伤停比较级：未知。公开摘要里没有可用名单，不能判断骨架件或缺阵影响。"
    return "已取到名单条目，但仍需人工区分骨架件和轮换件。当前自动结果不把名单直接当成伤停结论。"


def roster_names(summary: dict[str, Any]) -> list[str]:
    names = []
    for side in summary.get("rosters") or []:
        for player in side.get("roster") or []:
            athlete = player.get("athlete") or {}
            if athlete.get("displayName"):
                names.append(athlete["displayName"])
    return names


def roster_text(summary: dict[str, Any]) -> str:
    names = roster_names(summary)
    if not names:
        return "替补席深度：信息缺失，标记为未知。"
    return f"名单已返回 {len(names)} 人，深度比较留待首发确认后重算。"


def motivation_text(home: dict[str, Any] | None, away: dict[str, Any] | None) -> str:
    if not home or not away:
        return "战意：积分榜缺失，标记为未知。必须赢或平局即可需要赛前人工确认。"
    return (
        f"战意线索：主队排名 {home.get('rank')}、{home.get('points')} 分；"
        f"客队排名 {away.get('rank')}、{away.get('points')} 分。"
        "这只说明积分位置，不能代替必须赢或无欲无求的确认。"
    )


def form_text(home_side: dict[str, Any], away_side: dict[str, Any], home: dict[str, Any], away: dict[str, Any]) -> str:
    return (
        f"{home_side.get('name')} 近况 {home.get('wins')}胜{home.get('draws')}平{home.get('losses')}负，进{home.get('gf')}失{home.get('ga')}。"
        f"{away_side.get('name')} 近况 {away.get('wins')}胜{away.get('draws')}平{away.get('losses')}负，进{away.get('gf')}失{away.get('ga')}。"
        "欧战疲劳未从该数据源单独标注。"
    )


def market_text(market: dict[str, Any], movement: dict[str, Any]) -> str:
    if not market.get("probs"):
        return "盘口：胜平负价格不完整，本步标记未知。"
    provider = market.get("provider") or "公开赔率"
    return (
        f"{provider} 现价：主 {fmt_odds(market.get('home_odds'))} / 平 {fmt_odds(market.get('draw_odds'))} / 客 {fmt_odds(market.get('away_odds'))}。"
        f"相对开盘：主 {fmt_delta(movement.get('home_from_open'))}，平 {fmt_delta(movement.get('draw_from_open'))}，客 {fmt_delta(movement.get('away_from_open'))}。"
        f"让球主队 {market.get('spread_home') or '未知'}，大小球 {market.get('total_line') or '未知'}。"
        "价格上升表示该方向回报变高、市场支持下降，不直接等于诱盘。"
    )


def probability_text(market: dict[str, Any]) -> str:
    probs = market.get("probs")
    if not probs:
        return "隐含概率：价格不足，标记未知。"
    over = market.get("overround")
    over_text = f"{over:.1%}" if isinstance(over, float) else "未知"
    return (
        f"去掉返还差额后：主 {probs['home']:.1%}，平 {probs['draw']:.1%}，客 {probs['away']:.1%}。"
        f"三项价格合计超出 100% 的部分约为 {over_text}。"
    )


def alignment_text(market: dict[str, Any], home: dict[str, Any], away: dict[str, Any]) -> str:
    probs = market.get("probs")
    if not probs or home.get("ppg") is None or away.get("ppg") is None:
        return "对照：近况或价格不足，标记未知。"
    form_lean = "主队" if home["ppg"] > away["ppg"] else "客队" if away["ppg"] > home["ppg"] else "接近"
    price_side = market_lean(probs)
    price_lean = {"主队方向": "主队", "客队方向": "客队", "平局方向": "平局"}.get(price_side, "未知")
    same = "同向" if form_lean == price_lean else "不同向"
    return f"近况偏向{form_lean}，价格偏向{price_lean}，两者{same}。不同向时先查伤停和临场变动，不直接反向。"


def trap_text(traps: list[dict[str, str]]) -> str:
    return " ".join(f"{t['id']} {t['name']}：{t['hit']}。{t['reason']}" for t in traps)


def news_text(summary: dict[str, Any]) -> str:
    articles = ((summary.get("news") or {}).get("articles")) or []
    headlines = [a.get("headline") for a in articles[:3] if a.get("headline")]
    if not headlines:
        return "场外新闻：未取到标题，标记未知。"
    return "相关标题：" + "；".join(headlines)


def matrix_text(market: dict[str, Any], home: dict[str, Any], away: dict[str, Any], traps: list[dict[str, str]]) -> str:
    hits = [t["name"] for t in traps if t["hit"] == "触发"]
    align = alignment_text(market, home, away)
    if hits:
        return align + " 已触发预警：" + "、".join(hits) + "。这些是矛盾点，需要在结论里降权。"
    return align + " 当前没有触发已检查的预警。伤停和 xG 仍缺失，一致不等于可以定论。"


def fmt_odds(value: float | None) -> str:
    return f"{value:.2f}" if isinstance(value, float) else "未知"


def fmt_delta(value: float | None) -> str:
    if value is None:
        return "未知"
    return f"{value:+.2f}"


def parse_line(raw: str) -> float:
    text = str(raw).lower().replace("o", "").replace("u", "").strip()
    return float(text)
