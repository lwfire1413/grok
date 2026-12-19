"""Lock pre-match judgments and score them after full time."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LEDGER_NAME = "ledger.json"


def load_ledger(data_dir: Path) -> dict[str, Any]:
    path = data_dir / LEDGER_NAME
    if not path.exists():
        return {"judgments": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        bad = path.with_suffix(".json.bad")
        path.replace(bad)
        return {"judgments": {}}
    if not isinstance(data, dict):
        return {"judgments": {}}
    data.setdefault("judgments", {})
    return data


def save_ledger(data_dir: Path, ledger: dict[str, Any]) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / LEDGER_NAME
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def result_side(match: dict[str, Any]) -> str | None:
    if match.get("state") != "post" or not match.get("completed"):
        return None
    try:
        home = int((match.get("home") or {}).get("score"))
        away = int((match.get("away") or {}).get("score"))
    except (TypeError, ValueError):
        return None
    if home > away:
        return "主队方向"
    if away > home:
        return "客队方向"
    return "平局方向"


def apply_reviews(matches: list[dict[str, Any]], data_dir: Path) -> dict[str, Any]:
    ledger = load_ledger(data_dir)
    judgments = ledger.setdefault("judgments", {})
    now = datetime.now(timezone.utc).isoformat()

    for match in matches:
        match_id = str(match.get("id"))
        lean = ((match.get("conclusion") or {}).get("lean")) or "观望"
        record = judgments.get(match_id)
        if match.get("state") in ("pre", "in") and record is None and lean not in ("观望",):
            judgments[match_id] = {
                "lean": lean,
                "locked_at": now,
                "home": (match.get("home") or {}).get("name"),
                "away": (match.get("away") or {}).get("name"),
                "league": match.get("league_name"),
                "scored": False,
            }
            record = judgments[match_id]
        if match.get("completed") and record and not record.get("scored"):
            actual = result_side(match)
            if actual is None:
                record["actual"] = None
            else:
                record["actual"] = actual
                record["scored_at"] = now
                if record.get("lean") == "胶着":
                    record["scored"] = False
                    record["excluded"] = True
                    record["hit"] = None
                else:
                    record["scored"] = True
                    record["hit"] = record.get("lean") == actual
        if record:
            match["review"] = {
                "locked_lean": record.get("lean"),
                "locked_at": record.get("locked_at"),
                "scored": record.get("scored"),
                "excluded": record.get("excluded"),
                "hit": record.get("hit"),
                "actual": record.get("actual"),
            }
            apply_locked_lean(match, record.get("lean"))

    save_ledger(data_dir, ledger)
    return accuracy(ledger)


def apply_locked_lean(match: dict[str, Any], locked: str | None) -> None:
    if not locked:
        return
    conclusion = match.setdefault("conclusion", {})
    current = conclusion.get("lean")
    conclusion["lean"] = locked
    text = conclusion.get("text") or ""
    if match.get("completed"):
        home = match.get("home") or {}
        away = match.get("away") or {}
        conclusion["text"] = (
            f"比赛已结束，赛果 {home.get('name')} {home.get('score')} : {away.get('score')} {away.get('name')}。"
            f"赛前锁定的判断是{locked}。"
        )
    elif match.get("state") == "post":
        conclusion["text"] = (
            f"比赛状态是{match.get('status') or '未完成'}，还没有正式赛果，不计准确率。"
            f"赛前锁定的判断是{locked}。"
        )
    elif current and current != locked and text:
        conclusion["text"] = text.replace(f"我们的判断是{current}", f"我们的判断是{locked}", 1)
    for step in match.get("steps") or []:
        if step.get("n") == 14:
            step["text"] = conclusion["text"] + " 推翻条件：" + (conclusion.get("invalidate") or "")


def accuracy(ledger: dict[str, Any]) -> dict[str, Any]:
    scored = [row for row in (ledger.get("judgments") or {}).values() if row.get("scored")]
    hits = [row for row in scored if row.get("hit")]
    total = len(scored)
    return {
        "scored": total,
        "hits": len(hits),
        "rate": (len(hits) / total) if total else None,
        "locked": len(ledger.get("judgments") or {}),
    }
