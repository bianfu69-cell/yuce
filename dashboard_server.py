"""Local Read-Only Visual Quant Dashboard Server for Polymarket Lab (v3 + Autopilot + Equity Curve)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import mimetypes
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from autopilot import EQUITY_PATH, AUTOPILOT_LOG_PATH, run_autopilot_cycle
from engine_a4_mm import run_a4_mm_engine, toggle_mm_watchlist
from engine_b1_weather import run_b1_weather_engine
from engine_b3_monitors import run_b3_monitor_engine
from paper_ledger import (
    INITIAL_BANKROLL_USD,
    clear_trades,
    load_trades,
    record_paper_trade,
    settle_open_trades,
    summarize_trades,
)

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
CACHE_PATH = BASE_DIR / "reports" / "dashboard_cache.json"


def _load_json_safe(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


class DashboardState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.b1: dict[str, Any] = {"cities_analyzed": 0, "verified_signals": [], "traps_caught": 0, "cities": []}
        self.b3: dict[str, Any] = {"sources": [], "quant_signals": [], "new_alerts_count": 0, "recent_alerts": []}
        self.a4: dict[str, Any] = {"total_candidates": 0, "safe_count": 0, "caution_count": 0, "kill_count": 0, "markets": [], "watchlist": [], "mm_sim": {}}
        self.paper: dict[str, Any] = summarize_trades(load_trades())
        self.equity_curve: list[dict[str, Any]] = _load_json_safe(EQUITY_PATH, [])
        self.autopilot_meta: dict[str, Any] = {}
        self.refreshing: dict[str, bool] = {"b1": False, "b3": False, "a4": False}
        self.last_error: dict[str, str] = {}
        self._load_cache()

    def _load_cache(self) -> None:
        data = _load_json_safe(CACHE_PATH, {})
        if isinstance(data, dict):
            for k in ("b1", "b3", "a4"):
                if isinstance(data.get(k), dict):
                    setattr(self, k, data[k])
            if isinstance(data.get("equity_curve"), list):
                self.equity_curve = data["equity_curve"]
            if isinstance(data.get("autopilot"), dict):
                self.autopilot_meta = data["autopilot"]

    def _save_cache(self) -> None:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "b1": self.b1,
            "b3": self.b3,
            "a4": self.a4,
            "equity_curve": self.equity_curve,
            "autopilot": self.autopilot_meta,
        }
        CACHE_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def refresh_module(self, mod: str) -> None:
        with self.lock:
            if self.refreshing.get(mod):
                return
            self.refreshing[mod] = True
            self.last_error.pop(mod, None)
        try:
            if mod == "b1":
                res = run_b1_weather_engine(max_events=18)
                with self.lock:
                    self.b1 = res
            elif mod == "b3":
                res = run_b3_monitor_engine()
                with self.lock:
                    self.b3 = res
            elif mod == "a4":
                res = run_a4_mm_engine(top_n=16, step_sim=False)
                with self.lock:
                    self.a4 = res
            with self.lock:
                self._save_cache()
        except Exception as exc:
            with self.lock:
                self.last_error[mod] = str(exc)
        finally:
            with self.lock:
                self.refreshing[mod] = False

    def trigger_autopilot_async(self) -> None:
        def _worker() -> None:
            with self.lock:
                if any(self.refreshing.values()):
                    return
                self.refreshing = {"b1": True, "b3": True, "a4": True}
            try:
                snap = run_autopilot_cycle(auto_trade=True, export_docs=True)
                with self.lock:
                    self.b1 = snap["b1"]
                    self.b3 = snap["b3"]
                    self.a4 = snap["a4"]
                    self.paper = snap["paper"]
                    self.equity_curve = snap["equity_curve"]
                    self.autopilot_meta = snap["autopilot"]
            except Exception as exc:
                with self.lock:
                    self.last_error["autopilot"] = str(exc)
            finally:
                with self.lock:
                    self.refreshing = {"b1": False, "b3": False, "a4": False}

        threading.Thread(target=_worker, daemon=True).start()

    def refresh_all_async(self, modules: tuple[str, ...] = ("b3", "b1", "a4")) -> None:
        for mod in modules:
            threading.Thread(target=self.refresh_module, args=(mod,), daemon=True).start()

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            mm_sim = self.a4.get("mm_sim") or {}
            a4_pnl = round(float(mm_sim.get("realized_pnl_usd", 0.0)) + float(mm_sim.get("unrealized_pnl_usd", 0.0)), 2)
            b1_pnl = 0.0
            b3_pnl = 0.0
            for strat, agg in (self.paper.get("by_strategy") or {}).items():
                p = float(agg.get("realized_pnl", 0.0)) + float(agg.get("unrealized_pnl", 0.0))
                if strat.startswith("B1_"):
                    b1_pnl += p
                elif strat.startswith("B3_"):
                    b3_pnl += p
            dir_pnl = float(self.paper.get("realized_pnl_usd", 0.0)) + float(self.paper.get("unrealized_pnl_usd", 0.0))
            runs = _load_json_safe(AUTOPILOT_LOG_PATH, [])
            return {
                "server_time": dt.datetime.now(dt.timezone.utc).isoformat(),
                "mode": "local_server",
                "refreshing": dict(self.refreshing),
                "last_error": dict(self.last_error),
                "b1": self.b1,
                "b3": self.b3,
                "a4": self.a4,
                "paper": self.paper,
                "equity_curve": self.equity_curve,
                "autopilot": {
                    "total_runs": len(runs),
                    "last_run": runs[-1] if runs else None,
                    "combined_equity_usd": round(INITIAL_BANKROLL_USD + dir_pnl + a4_pnl, 2),
                    "strategy_pnl": {"b1": round(b1_pnl, 2), "b3": round(b3_pnl, 2), "a4": a4_pnl},
                },
            }


STATE = DashboardState()


def background_scheduler() -> None:
    """Poll B3 official sources every 60s; run full autopilot cycle every 30 min."""
    tick = 0
    while True:
        time.sleep(60)
        tick += 1
        STATE.refresh_all_async(("b3",))
        if tick % 30 == 0:
            STATE.trigger_autopilot_async()


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def _serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            rel_path = "index.html"
        rel_path = rel_path.lstrip("/")
        target = (WEB_DIR / rel_path).resolve()
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
            self.send_error(404, "Not Found")
            return
        ctype, _ = mimetypes.guess_type(str(target))
        content = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/overview":
            self._send_json(STATE.snapshot())
            return
        if path == "/api/paper":
            with STATE.lock:
                STATE.paper = summarize_trades(load_trades())
                self._send_json(STATE.paper)
            return
        self._serve_static(path)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = self._read_json_body()

        if path == "/api/refresh":
            qs = urllib.parse.parse_qs(parsed.query)
            mod = (qs.get("module", [body.get("module", "all")])[0] or "all").lower()
            if mod == "all":
                STATE.refresh_all_async(("b3", "b1", "a4"))
            elif mod in ("b1", "b3", "a4"):
                STATE.refresh_all_async((mod,))
            self._send_json({"ok": True, "refreshing": STATE.snapshot()["refreshing"]})
            return

        if path == "/api/autopilot":
            STATE.trigger_autopilot_async()
            self._send_json({"ok": True, "refreshing": STATE.snapshot()["refreshing"]})
            return

        if path == "/api/paper/trade":
            ok = record_paper_trade(
                strategy=str(body.get("strategy", "MANUAL")),
                market_id=str(body.get("market_id", "")),
                title=str(body.get("title", "")),
                side=str(body.get("side", "YES")).upper(),
                entry_ask=float(body.get("entry_ask", 0.5)),
                size_usd=float(body.get("size_usd", 5.0)),
                meta=body.get("meta") if isinstance(body.get("meta"), dict) else {},
            )
            with STATE.lock:
                STATE.paper = summarize_trades(load_trades())
                payload = {"ok": True, "created": ok, "paper": STATE.paper}
            self._send_json(payload)
            return

        if path == "/api/paper/settle":
            settled = settle_open_trades(mark_to_market=True)
            with STATE.lock:
                STATE.paper = settled
            self._send_json({"ok": True, "paper": settled})
            return

        if path == "/api/paper/clear":
            clear_trades()
            with STATE.lock:
                STATE.paper = summarize_trades([])
            self._send_json({"ok": True, "paper": STATE.paper})
            return

        if path == "/api/a4/watch":
            wl = toggle_mm_watchlist(body)
            with STATE.lock:
                STATE.a4["watchlist"] = wl
            self._send_json({"ok": True, "watchlist": wl})
            return

        self.send_error(404, "Unknown API endpoint")


def main() -> None:
    parser = argparse.ArgumentParser(description="Polymarket Visual Quant Dashboard Server v3")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-bg", action="store_true")
    args = parser.parse_args()

    if not args.no_bg:
        threading.Thread(target=background_scheduler, daemon=True).start()

    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    print(f"Polymarket Quant Dashboard v3 running at http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
