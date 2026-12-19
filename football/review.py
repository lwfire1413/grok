"""Lock pre-match judgments and score them after full time."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LEDGER_NAME = "ledger.json"


def load_ledger(data_dir: Path) -> dict[str, Any]:
    path = data_dir / LEDGER_NAME
    if not path.exists():
        return {"judgments": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def save_ledger(data_dir: Path, ledger: dict[str, Any]) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / LEDGER_NAME).write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")


def result_side(match: dict[str, Any]) -> str | None:
    if match.get("state") != "post":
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
        if match.get("state") == "post" and record and not record.get("scored"):
            actual = result_side(match)
            record["actual"] = actual
            record["scored"] = True
            record["scored_at"] = now
            record["hit"] = bool(actual and record.get("lean") == actual)
            if record.get("lean") == "胶着":
                record["hit"] = actual == "平局方向"
        if record:
            match["review"] = {
                "locked_lean": record.get("lean"),
                "locked_at": record.get("locked_at"),
                "scored": record.get("scored"),
                "hit": record.get("hit"),
                "actual": record.get("actual"),
            }

    save_ledger(data_dir, ledger)
    return accuracy(ledger)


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
