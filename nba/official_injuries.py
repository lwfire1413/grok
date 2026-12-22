"""Fetch and parse the official NBA injury report PDF."""

from __future__ import annotations

import io
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

INDEX_URL = "https://official.nba.com/nba-injury-report-2026-27-season/"
PDF_RE = re.compile(
    r"https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2})_(\d{2})(AM|PM)\.pdf"
)
UA = "Mozilla/5.0 (compatible; grok-nba-board/0.1; research)"
STATUSES = {"Out", "Doubtful", "Questionable", "Probable", "Available"}


def fetch_bytes(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def latest_report_url(html: str) -> tuple[datetime, str] | None:
    items = []
    for match in PDF_RE.finditer(html):
        stamp = datetime.strptime(
            f"{match.group(1)} {match.group(2)}:{match.group(3)} {match.group(4)}",
            "%Y-%m-%d %I:%M %p",
        )
        items.append((stamp, match.group(0)))
    if not items:
        return None
    items.sort()
    return items[-1]


def display_name(raw: str) -> str:
    text = re.sub(r"\s+", " ", raw.replace(" ,", ",").strip())
    if "," not in text:
        return text
    last, first = [part.strip() for part in text.split(",", 1)]
    return f"{first} {last}".strip()


def parse_words(pages: list[list[dict[str, Any]]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    current_date = ""
    current_time = ""
    current_matchup = ""
    current_team = ""
    pending: dict[str, str] | None = None
    pending_reason = ""

    def flush() -> None:
        nonlocal pending
        if pending and pending.get("player"):
            rows.append(pending)
        pending = None

    for words in pages:
        grouped: dict[int, list[dict[str, Any]]] = {}
        for word in words:
            grouped.setdefault(round(float(word.get("top") or 0)), []).append(word)
        for top in sorted(grouped):
            line = sorted(grouped[top], key=lambda item: float(item.get("x0") or 0))
            cols = {"date": [], "time": [], "matchup": [], "team": [], "player": [], "status": [], "reason": []}
            for word in line:
                text = str(word.get("text") or "")
                x0 = float(word.get("x0") or 0)
                if x0 < 100:
                    cols["date"].append(text)
                elif x0 < 180:
                    cols["time"].append(text)
                elif x0 < 250:
                    cols["matchup"].append(text)
                elif x0 < 400:
                    cols["team"].append(text)
                elif x0 < 560:
                    cols["player"].append(text)
                elif x0 < 650:
                    cols["status"].append(text)
                else:
                    cols["reason"].append(text)
            date = "".join(cols["date"])
            time = "".join(cols["time"])
            matchup = "".join(cols["matchup"])
            team = "".join(cols["team"])
            player = "".join(cols["player"])
            status = "".join(cols["status"])
            reason = " ".join(cols["reason"]).strip()
            if date.endswith("/2026") or re.fullmatch(r"\d{2}/\d{2}/\d{4}", date):
                current_date = date
            if "(ET)" in time:
                current_time = time
            if "@" in matchup:
                current_matchup = matchup
            if team and team not in {"Team", "GameDate"}:
                current_team = team
            if player and status in STATUSES:
                flush()
                pending = {
                    "game_date": current_date,
                    "game_time": current_time,
                    "matchup": current_matchup,
                    "team": current_team,
                    "player": display_name(player),
                    "status": status,
                    "reason": " ".join(part for part in (pending_reason, reason) if part).strip(),
                }
                pending_reason = ""
            elif reason and not player:
                compact_reason = reason.replace(" ", "")
                starts_new = compact_reason.startswith("Injury/Illness") or compact_reason.startswith("GLeague")
                if starts_new:
                    if pending and pending.get("reason"):
                        flush()
                    pending_reason = f"{pending_reason} {reason}".strip()
                elif pending:
                    pending["reason"] = f"{pending.get('reason') or ''} {reason}".strip()
                else:
                    pending_reason = f"{pending_reason} {reason}".strip()
            elif "NOTYETSUBMITTED" in (team + player + status + reason).replace(" ", "").upper():
                flush()
                rows.append({
                    "game_date": current_date,
                    "game_time": current_time,
                    "matchup": current_matchup,
                    "team": current_team or team,
                    "player": "",
                    "status": "NOT YET SUBMITTED",
                    "reason": "NOT YET SUBMITTED",
                })
        flush()
    return rows


def parse_pdf(data: bytes) -> list[dict[str, str]]:
    import pdfplumber

    pages = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_words() or [])
    return parse_words(pages)


def fetch_official_injuries() -> dict[str, Any]:
    fetched_at = datetime.now(timezone.utc).isoformat()
    try:
        html = fetch_bytes(INDEX_URL).decode("utf-8", "replace")
        latest = latest_report_url(html)
        if not latest:
            return {"ok": False, "fetched_at": fetched_at, "error": "官方伤病报告链接缺失", "rows": []}
        report_time, url = latest
        data = fetch_bytes(url)
        if not data.startswith(b"%PDF-"):
            return {"ok": False, "fetched_at": fetched_at, "error": "官方伤病报告不是 PDF", "rows": []}
        rows = parse_pdf(data)
        return {
            "ok": True,
            "fetched_at": fetched_at,
            "report_time": report_time.replace(tzinfo=ZoneInfo("America/New_York")).astimezone(ZoneInfo("Asia/Shanghai")).strftime("%m/%d %H:%M 北京时间"),
            "source": url,
            "rows": rows,
        }
    except (urllib.error.URLError, TimeoutError, OSError, ImportError, ValueError) as exc:
        return {"ok": False, "fetched_at": fetched_at, "error": str(exc), "rows": []}


ESPN_TO_NBA = {
    "WSH": "WAS",
    "GS": "GSW",
    "NY": "NYK",
    "NO": "NOP",
    "SA": "SAS",
    "UTAH": "UTA",
    "PHO": "PHX",
}


def nba_abbr(abbr: str) -> str:
    value = str(abbr or "").upper()
    return ESPN_TO_NBA.get(value, value)


def injuries_for_matchup(report: dict[str, Any], away_abbr: str, home_abbr: str) -> list[dict[str, str]]:
    key = f"{nba_abbr(away_abbr)}@{nba_abbr(home_abbr)}"
    return [row for row in report.get("rows") or [] if str(row.get("matchup") or "").upper() == key]
