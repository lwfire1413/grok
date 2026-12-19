"""Local live analysis server. Refreshes public match data on an interval."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from football.analyze import analyze_match
from football.collect import collect_slate
from football.review import apply_reviews
from football.stance import STANCE

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
DATA = Path(__file__).resolve().parent.parent / "data"
HOST = "127.0.0.1"
PORT = 8790
REFRESH_SECONDS = 180

_lock = threading.Lock()
_refresh_lock = threading.Lock()
_state: dict = {
    "status": "starting",
    "fetched_at": None,
    "analyzed_at": None,
    "errors": [],
    "matches": [],
    "previous": {},
    "accuracy": {"scored": 0, "hits": 0, "rate": None, "locked": 0},
}


def snapshot() -> dict:
    with _lock:
        return {
            "status": _state["status"],
            "fetched_at": _state["fetched_at"],
            "analyzed_at": _state["analyzed_at"],
            "errors": list(_state["errors"]),
            "match_count": len(_state["matches"]),
            "accuracy": dict(_state["accuracy"]),
            "stance": STANCE,
            "matches": [
                {k: v for k, v in match.items() if k != "steps"}
                for match in _state["matches"]
            ],
        }


def match_detail(match_id: str) -> dict | None:
    with _lock:
        for match in _state["matches"]:
            if str(match.get("id")) == str(match_id):
                return match
    return None


def refresh() -> None:
    with _refresh_lock:
        with _lock:
            _state["status"] = "refreshing"
            previous = dict(_state["previous"])
        try:
            slate = collect_slate()
            analyzed = []
            next_previous = {}
            for raw in slate["matches"]:
                prior = previous.get(raw["id"])
                item = analyze_match(raw, prior)
                analyzed.append(item)
                next_previous[raw["id"]] = {"market": item.get("market")}
            accuracy = apply_reviews(analyzed, DATA)
            now = datetime.now(timezone.utc).isoformat()
            with _lock:
                _state["status"] = "ready"
                _state["fetched_at"] = slate["fetched_at"]
                _state["analyzed_at"] = now
                _state["errors"] = slate["errors"]
                _state["matches"] = analyzed
                _state["previous"] = next_previous
                _state["accuracy"] = accuracy
            persist(slate, analyzed)
        except Exception as exc:
            with _lock:
                _state["status"] = "error"
                _state["errors"] = [{"error": str(exc)}]
            raise


def persist(slate: dict, analyzed: list[dict]) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    payload = {
        "fetched_at": slate["fetched_at"],
        "errors": slate["errors"],
        "matches": analyzed,
    }
    (DATA / "latest.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def loop() -> None:
    while True:
        try:
            refresh()
        except Exception:
            pass  # refresh() already records the error state
        time.sleep(REFRESH_SECONDS)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/status":
            self.send_json(snapshot())
            return
        if parsed.path.startswith("/api/matches/"):
            match_id = parsed.path.rsplit("/", 1)[-1]
            detail = match_detail(match_id)
            if detail is None:
                self.send_json({"error": "not found"}, 404)
                return
            self.send_json(detail)
            return
        if parsed.path in ("/", "/index.html"):
            self.send_file(WEB / "index.html", "text/html; charset=utf-8")
            return
        if parsed.path == "/app.js":
            self.send_file(WEB / "app.js", "text/javascript; charset=utf-8")
            return
        if parsed.path == "/style.css":
            self.send_file(WEB / "style.css", "text/css; charset=utf-8")
            return
        if parsed.path == "/favicon.ico":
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
    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"football analysis on http://{HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
