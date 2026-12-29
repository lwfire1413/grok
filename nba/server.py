"""Local NBA live board. Refreshes public game data on an interval."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from nba.collect import collect_slate
from nba.live import build_live
from nba.odds_history import load_history, movement, record_snapshots
from nba.official_injuries import fetch_official_injuries, injuries_for_matchup
from nba.players import save_override
from nba.pregame import build_pregame
from nba.review import load_ledger, settle_out_of_window, update_ledger
from nba.teams import present_game, present_pregame

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
DATA = Path(__file__).resolve().parent.parent / "data"
HOST = "127.0.0.1"
PORT = 8791
REFRESH_SECONDS = 60

_lock = threading.Lock()
_refresh_lock = threading.Lock()
_state: dict = {
    "status": "starting",
    "fetched_at": None,
    "errors": [],
    "games": [],
    "pregame": {"generated_at": None, "games": {}},
    "live": {},
    "ledger": {"games": {}},
    "odds_history": {},
    "official_injuries": {"ok": False, "rows": []},
}


def snapshot() -> dict:
    with _lock:
        pregame_games = (_state.get("pregame") or {}).get("games") or {}
        live_games = _state.get("live") or {}
        ledger_games = (_state.get("ledger") or {}).get("games") or {}
        odds_history = _state.get("odds_history") or {}
        return {
            "status": _state["status"],
            "fetched_at": _state["fetched_at"],
            "errors": list(_state["errors"]),
            "game_count": len(_state["games"]),
            "official_injuries": {
                "ok": (_state.get("official_injuries") or {}).get("ok"),
                "report_time": (_state.get("official_injuries") or {}).get("report_time"),
                "source": (_state.get("official_injuries") or {}).get("source"),
                "error": (_state.get("official_injuries") or {}).get("error"),
            },
            "pregame_error": (_state.get("pregame") or {}).get("error"),
            "games": [
                present_game({
                    **{k: v for k, v in game.items() if k not in ("box", "injuries")},
                    "pregame": present_pregame(pregame_games.get(str(game.get("id")))),
                    "live": live_games.get(str(game.get("id"))),
                    "review": ledger_games.get(str(game.get("id"))),
                    "odds_move": movement(odds_history.get(str(game.get("id"))) or []),
                })
                for game in _state["games"]
            ],
        }


def game_detail(game_id: str) -> dict | None:
    with _lock:
        pregame_games = (_state.get("pregame") or {}).get("games") or {}
        live_games = _state.get("live") or {}
        ledger_games = (_state.get("ledger") or {}).get("games") or {}
        odds_history = _state.get("odds_history") or {}
        official = _state.get("official_injuries") or {}
        for game in _state["games"]:
            if str(game.get("id")) == str(game_id):
                injuries = list(game.get("injuries") or [])
                if official.get("ok"):
                    official_rows = injuries_for_matchup(
                        official,
                        str((game.get("away") or {}).get("abbr") or ""),
                        str((game.get("home") or {}).get("abbr") or ""),
                    )
                    by_player = {str(row.get("player") or "").lower(): row for row in official_rows if row.get("player")}
                    merged = []
                    seen = set()
                    for item in injuries:
                        official_row = by_player.get(str(item.get("player") or "").lower())
                        if official_row:
                            merged.append({
                                **item,
                                "status": official_row.get("status") or item.get("status"),
                                "reason": official_row.get("reason") or item.get("reason"),
                                "source": "NBA official injury report",
                            })
                            seen.add(str(item.get("player") or "").lower())
                        else:
                            merged.append(item)
                            seen.add(str(item.get("player") or "").lower())
                    injuries = merged
                    for row in official_rows:
                        player = str(row.get("player") or "")
                        if not player or player.lower() in seen:
                            continue
                        team_label = str(row.get("team") or "")
                        compact = team_label.replace(" ", "").lower()
                        away_name = str((game.get("away") or {}).get("name") or "")
                        home_name = str((game.get("home") or {}).get("name") or "")
                        if compact and compact in away_name.replace(" ", "").lower():
                            team_label = away_name
                        elif compact and compact in home_name.replace(" ", "").lower():
                            team_label = home_name
                        injuries.append({
                            "team": team_label,
                            "player": player,
                            "status": row.get("status") or "未知",
                            "reason": row.get("reason") or "未注明",
                            "updated": "",
                            "source": "NBA official injury report",
                        })
                        seen.add(player.lower())
                return present_game({
                    **game,
                    "injuries": injuries,
                    "pregame": pregame_games.get(str(game_id)),
                    "pregame_error": (_state.get("pregame") or {}).get("error"),
                    "live": live_games.get(str(game_id)),
                    "review": ledger_games.get(str(game_id)),
                    "odds_history": odds_history.get(str(game_id)) or [],
                    "odds_move": movement(odds_history.get(str(game_id)) or []),
                    "official_injuries": {
                        "ok": official.get("ok"),
                        "report_time": official.get("report_time"),
                        "source": official.get("source"),
                        "error": official.get("error"),
                    },
                })
    return None


def refresh() -> None:
    with _refresh_lock:
        with _lock:
            _state["status"] = "refreshing"
            _state["errors"] = []
        try:
            slate = collect_slate()
        except Exception as exc:
            with _lock:
                _state["status"] = "error"
                _state["errors"] = [{"error": str(exc)}]
            raise
        with _lock:
            _state["fetched_at"] = slate["fetched_at"]
            _state["errors"] = list(slate["errors"])
            _state["games"] = slate["games"]
        try:
            official = fetch_official_injuries()
        except Exception as exc:
            official = {"ok": False, "rows": [], "error": str(exc)}
        try:
            pregame = build_pregame(slate["games"], official)
        except Exception as exc:
            pregame = {"generated_at": None, "games": {}, "error": str(exc)}
        try:
            odds_history = record_snapshots(pregame.get("games") or {}, slate["fetched_at"])
        except Exception:
            with _lock:
                odds_history = dict(_state.get("odds_history") or {})
            if not odds_history:
                odds_history = load_history()
        persisted = load_ledger()
        with _lock:
            memory_games = (_state.get("ledger") or {}).get("games") or {}
        ledger_preview = {**(persisted.get("games") or {}), **memory_games}
        locked = {
            game_id: (entry or {}).get("locked")
            for game_id, entry in ledger_preview.items()
            if (entry or {}).get("locked")
        }
        for game_id, item in (pregame.get("games") or {}).items():
            locked.setdefault(game_id, item)
        try:
            live = build_live(slate["games"], locked)
        except Exception:
            live = {}
        try:
            ledger = update_ledger(slate["games"], pregame.get("games") or {}, live)
            ledger = settle_out_of_window(
                ledger,
                {str(game.get("id")) for game in slate.get("games") or []},
            )
        except Exception as exc:
            ledger = load_ledger()
            if not (ledger.get("games") or {}):
                with _lock:
                    ledger = dict(_state.get("ledger") or {"games": {}})
            ledger["error"] = str(exc)
        with _lock:
            _state["status"] = "ready"
            _state["fetched_at"] = slate["fetched_at"]
            _state["errors"] = list(slate["errors"])
            _state["games"] = slate["games"]
            _state["pregame"] = pregame
            _state["live"] = live
            _state["ledger"] = ledger
            _state["odds_history"] = odds_history
            _state["official_injuries"] = official
        try:
            persist(slate)
        except Exception as exc:
            with _lock:
                _state["errors"] = list(_state["errors"]) + [{"persist": str(exc)}]


def persist(slate: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / "nba-latest.json"
    tmp = DATA / "nba-latest.json.tmp"
    tmp.write_text(json.dumps(slate, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def loop() -> None:
    while True:
        try:
            refresh()
        except Exception:
            pass
        live_now = any(game.get("state") == "in" for game in (_state.get("games") or []))
        time.sleep(20 if live_now else REFRESH_SECONDS)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/status":
            self.send_json(snapshot())
            return
        if path.startswith("/api/games/"):
            detail = game_detail(path.rsplit("/", 1)[-1])
            if detail is None:
                self.send_json({"error": "not found"}, 404)
                return
            self.send_json(detail)
            return
        if path in ("/", "/index.html"):
            self.send_file(WEB / "index.html", "text/html; charset=utf-8")
            return
        if path == "/app.js":
            self.send_file(WEB / "app.js", "text/javascript; charset=utf-8")
            return
        if path == "/style.css":
            self.send_file(WEB / "style.css", "text/css; charset=utf-8")
            return
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        self.send_json({"error": "not found"}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/ratings":
            length = int(self.headers.get("Content-Length") or 0)
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                player_id = str(payload.get("player_id") or "")
                if not player_id:
                    self.send_json({"error": "player_id required"}, 400)
                    return
                note = payload.get("manual_tags_note") if "manual_tags_note" in payload else None
                saved = save_override(
                    player_id,
                    float(payload.get("manual_override") or 0),
                    None if note is None else str(note),
                )
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            self.send_json({"ok": True, "player_id": player_id, **saved})
            return
        if path == "/api/refresh":
            try:
                refresh()
            except Exception:
                self.send_json(snapshot(), 500)
                return
            self.send_json(snapshot())
            return
        self.send_json({"error": "not found"}, 404)

    def send_json(self, payload: dict, code: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path, content_type: str) -> None:
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    threading.Thread(target=loop, daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"nba board on http://{HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
