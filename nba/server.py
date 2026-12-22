"""Local NBA live board. Refreshes public game data on an interval."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from nba.collect import collect_slate
from nba.pregame import build_pregame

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
}


def snapshot() -> dict:
    with _lock:
        pregame_games = (_state.get("pregame") or {}).get("games") or {}
        return {
            "status": _state["status"],
            "fetched_at": _state["fetched_at"],
            "errors": list(_state["errors"]),
            "game_count": len(_state["games"]),
            "games": [
                {
                    **{k: v for k, v in game.items() if k not in ("box", "injuries")},
                    "pregame": pregame_games.get(str(game.get("id"))),
                }
                for game in _state["games"]
            ],
        }


def game_detail(game_id: str) -> dict | None:
    with _lock:
        pregame_games = (_state.get("pregame") or {}).get("games") or {}
        for game in _state["games"]:
            if str(game.get("id")) == str(game_id):
                return {**game, "pregame": pregame_games.get(str(game_id))}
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
        try:
            pregame = build_pregame(slate["games"])
        except Exception as exc:
            pregame = {"generated_at": None, "games": {}, "error": str(exc)}
        with _lock:
            _state["status"] = "ready"
            _state["fetched_at"] = slate["fetched_at"]
            _state["errors"] = list(slate["errors"])
            _state["games"] = slate["games"]
            _state["pregame"] = pregame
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
        time.sleep(REFRESH_SECONDS)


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
        if urlparse(self.path).path == "/api/refresh":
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
