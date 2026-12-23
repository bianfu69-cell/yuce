"""Autonomous Zero-Money Paper-Trading Autopilot (Runs locally OR on GitHub Actions every 30 min).

Each cycle:
1. Refreshes B1 (Weather v3), B3 (Official Sources + Ornn Quant v3), and A4 (MM Simulator v3).
2. Auto-places strict risk-capped paper trades on top qualifying signals (zero real money).
3. Auto-settles closed markets & marks open positions to live Polymarket prices.
4. Appends a point to `data/equity_curve.json` tracking Total, B1, B3, and A4 PnL over time.
5. Exports a static GitHub Pages bundle to `docs/` (`docs/data/snapshot.json` + web assets).
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from engine_a4_mm import run_a4_mm_engine
from engine_b1_weather import run_b1_lowest_temp_engine, run_b1_weather_engine
from engine_b3_monitors import run_b3_monitor_engine
from engine_smart_money import run_smart_money_engine
from engine_v6_arena import run_v6_arena_cycle
from execution_sim import run_execution_reality_cycle
from paper_ledger import (
    INITIAL_BANKROLL_USD,
    load_trades,
    record_paper_trade,
    settle_open_trades,
)
from pnl_reporter import (
    compute_strategic_review_status,
    write_cloud_pnl_artifacts,
    write_v4_pnl_artifacts,
    write_v5_pnl_artifacts,
)
from strategy_v4 import run_v4_challenger_cycle
from strategy_v5 import run_v5_challenger_cycle

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
WEB_DIR = BASE_DIR / "web"
DOCS_DIR = BASE_DIR / "docs"
REPORTS_DIR = BASE_DIR / "reports"
EQUITY_PATH = DATA_DIR / "equity_curve.json"
AUTOPILOT_LOG_PATH = DATA_DIR / "autopilot_runs.json"

MAX_OPEN_DIRECTIONAL_USD = 60.0
MAX_NEW_B1_PER_RUN = 2
MAX_NEW_B3_PER_RUN = 1


def _load_json_list(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _auto_place_paper_trades(b1: dict[str, Any], b3: dict[str, Any]) -> list[dict[str, Any]]:
    """Apply strict risk & anti-correlation rules to auto-enter top v3 paper trades."""
    existing = load_trades()
    open_trades = [t for t in existing if t.get("status") == "OPEN"]
    open_stake = sum(float(t.get("size_usd") or 0.0) for t in open_trades)
    open_events = {str((t.get("meta") or {}).get("event_title") or "").lower() for t in open_trades}
    placed: list[dict[str, Any]] = []

    # 1) B1 Weather v3: only city top pick, A+ or A grade, >=10% calibrated edge (or deterministic METAR), depth >= $20
    b1_added = 0
    for sig in b1.get("verified_signals") or []:
        if b1_added >= MAX_NEW_B1_PER_RUN:
            break
        if not sig.get("is_city_top_pick"):
            continue
        is_det = sig.get("kind") in ("METAR_FINAL", "METAR_DEAD_BUCKET")
        if not is_det and (sig.get("grade") not in ("A+", "A") or float(sig.get("net_edge_pct", 0)) < 10.0):
            continue
        if float(sig.get("clob_depth_usd", 0)) < 20.0:
            continue
        ev_key = str(sig.get("event_title") or "").lower()
        if ev_key in open_events:
            continue

        size = min(8.0, float(sig.get("kelly_usd") or 5.0))
        if open_stake + size > MAX_OPEN_DIRECTIONAL_USD:
            continue

        ask = float(sig.get("clob_ask") or sig.get("ask") or 0.5)
        ok = record_paper_trade(
            strategy="B1_WEATHER_V3",
            market_id=str(sig["market_id"]),
            title=f"{sig['event_title']} [{sig['bucket']}]",
            side=str(sig["side"]),
            entry_ask=ask,
            size_usd=size,
            meta={
                "auto": True,
                "event_title": sig["event_title"],
                "token_id": str(sig.get("token_id") or ""),
                "fee_rate": float(sig.get("fee_rate") or 0.0),
                "fee_pct": float(sig.get("fee_pct") or 0.0),
                "grade": sig["grade"],
                "cal_prob": sig["cal_prob"],
                "net_edge_pct": sig["net_edge_pct"],
                "station_bias": sig["station_bias"],
                "dress_sigma": sig.get("dress_sigma"),
                "reason_cn": sig.get("reason_cn", ""),
            },
        )
        if ok:
            open_stake += size
            open_events.add(ev_key)
            b1_added += 1
            placed.append({"strategy": "B1_WEATHER_V3", "title": f"{sig['event_title']} [{sig['bucket']}]", "side": sig["side"], "ask": ask, "size": size})

    # 2) B3 Ornn GPU Asian-Option Quant signals: >= 10% conservative edge, depth >= $25
    b3_added = 0
    for sig in b3.get("quant_signals") or []:
        if b3_added >= MAX_NEW_B3_PER_RUN:
            break
        if float(sig.get("net_edge_pct", 0)) < 10.0 or float(sig.get("clob_depth_usd", 0)) < 25.0:
            continue
        ev_key = str(sig.get("event_title") or "").lower()
        if ev_key in open_events:
            continue

        size = min(6.0, float(sig.get("kelly_usd") or 4.0))
        if open_stake + size > MAX_OPEN_DIRECTIONAL_USD:
            continue

        ask = float(sig.get("clob_ask") or sig.get("ask") or 0.5)
        ok = record_paper_trade(
            strategy="B3_ORNN_QUANT",
            market_id=str(sig["market_id"]),
            title=f"{sig['event_title']} [{sig['label']}]",
            side=str(sig["side"]),
            entry_ask=ask,
            size_usd=size,
            meta={
                "auto": True,
                "event_title": sig["event_title"],
                "model_prob": sig["model_prob"],
                "net_edge_pct": sig["net_edge_pct"],
                "spot_info": sig["spot_info"],
            },
        )
        if ok:
            open_stake += size
            open_events.add(ev_key)
            b3_added += 1
            placed.append({"strategy": "B3_ORNN_QUANT", "title": f"{sig['event_title']} [{sig['label']}]", "side": sig["side"], "ask": ask, "size": size})

    return placed


def _extract_strategy_pnl(paper: dict[str, Any], prefix: str) -> float:
    total = 0.0
    for strat, agg in (paper.get("by_strategy") or {}).items():
        if strat.startswith(prefix):
            total += float(agg.get("realized_pnl", 0.0)) + float(agg.get("unrealized_pnl", 0.0))
    return round(total, 2)


def export_static_site(snapshot: dict[str, Any]) -> None:
    """Sync web frontend + latest JSON snapshot into `docs/` for zero-config GitHub Pages."""
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    for fname in ("index.html", "styles.css", "app.js"):
        src = WEB_DIR / fname
        if src.exists():
            shutil.copy2(src, DOCS_DIR / fname)
    # Prevent GitHub Pages Jekyll processing
    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")
    _save_json(DOCS_DIR / "data" / "snapshot.json", snapshot)


def run_autopilot_cycle(auto_trade: bool = True, export_docs: bool = True) -> dict[str, Any]:
    now_utc = dt.datetime.now(dt.timezone.utc)
    print(f"[Autopilot] Starting cycle at {now_utc.isoformat()}", flush=True)

    b1 = run_b1_weather_engine(max_events=30)
    b3 = run_b3_monitor_engine()
    a4 = run_a4_mm_engine(top_n=16, step_sim=True)
    try:
        smart_money = run_smart_money_engine()
    except Exception as exc:
        print(f"[SmartMoney] Warning: {exc}", flush=True)
        smart_money = {"updated_at": now_utc.isoformat(), "tracked_count": 0, "dna_insights": {}, "wallets": []}
    # Run Lowest-Temp after B3/A4/SmartMoney to space Open-Meteo bursts & reuse in-process coord cache
    try:
        b1_low = run_b1_lowest_temp_engine(max_events=16)
    except Exception as exc:
        print(f"[B1-Lowest] Warning: {exc}", flush=True)
        b1_low = {"updated_at": now_utc.isoformat(), "scanned_events": 0, "cities_analyzed": 0, "verified_signals": [], "traps_caught": 0, "cities": []}

    placed = _auto_place_paper_trades(b1, b3) if auto_trade else []
    paper = settle_open_trades(mark_to_market=True)

    # Combine directional paper PnL + A4 MM simulator PnL into unified equity curve
    mm_sim = a4.get("mm_sim") or {}
    a4_pnl = round(float(mm_sim.get("realized_pnl_usd", 0.0)) + float(mm_sim.get("unrealized_pnl_usd", 0.0)), 2)
    b1_pnl = _extract_strategy_pnl(paper, "B1_")
    b3_pnl = _extract_strategy_pnl(paper, "B3_")
    other_pnl = round(
        (float(paper.get("realized_pnl_usd", 0.0)) + float(paper.get("unrealized_pnl_usd", 0.0))) - b1_pnl - b3_pnl,
        2,
    )
    total_equity = round(INITIAL_BANKROLL_USD + b1_pnl + b3_pnl + other_pnl + a4_pnl, 2)

    curve = _load_json_list(EQUITY_PATH)
    curve.append(
        {
            "t": now_utc.isoformat(),
            "total_equity": total_equity,
            "b1_pnl": b1_pnl,
            "b3_pnl": b3_pnl,
            "a4_pnl": a4_pnl,
            "open_trades": int(paper.get("open_count", 0)),
            "won": int(paper.get("won_count", 0)),
            "lost": int(paper.get("lost_count", 0)),
        }
    )
    curve = curve[-500:]
    _save_json(EQUITY_PATH, curve)

    runs = _load_json_list(AUTOPILOT_LOG_PATH)
    runs.append(
        {
            "t": now_utc.isoformat(),
            "b1_signals": len(b1.get("verified_signals") or []),
            "b1_traps": int(b1.get("traps_caught") or 0),
            "b3_quant": len(b3.get("quant_signals") or []),
            "a4_safe": int(a4.get("safe_count") or 0),
            "placed_now": len(placed),
            "settled_now": int(paper.get("settled_now") or 0),
            "total_equity": total_equity,
        }
    )
    runs = runs[-100:]
    _save_json(AUTOPILOT_LOG_PATH, runs)

    # Run isolated Challenger v4 & v5 side-by-side on the exact same market tick (never touches v3 ledger!)
    v4_res = run_v4_challenger_cycle(b1=b1, b3=b3, v3_total_equity=total_equity, now_utc=now_utc, auto_trade=auto_trade)
    v4_pnl_stats = write_v4_pnl_artifacts(v4_res=v4_res, v3_stats=None, runs=runs)

    try:
        v5_res = run_v5_challenger_cycle(
            b1=b1,
            b1_low=b1_low,
            smart_money=smart_money,
            v3_total_equity=total_equity,
            v4_total_equity=float(v4_res["summary"]["v4_equity_usd"]),
            now_utc=now_utc,
            auto_trade=auto_trade,
        )
        v5_pnl_stats = write_v5_pnl_artifacts(v5_res=v5_res, runs=runs)
    except Exception as exc:
        print(f"[Challenger-v5] Warning: {exc}", flush=True)
        v5_res = {
            "meta": {"version": "v5_scholar_fusion", "started_at": now_utc.isoformat()},
            "summary": {"v5_equity_usd": INITIAL_BANKROLL_USD, "v5_ret_pct": 0.0, "alpha_v5_vs_v3_pct": 0.0, "alpha_v5_vs_v4_pct": 0.0, "lock_total": 0, "tp_total": 0},
            "paper": {},
            "equity_curve": [],
            "comparison_curve": [],
            "approved": [],
            "vetoed": [],
            "placed_now": [],
            "lock_total": 0,
            "tp_total": 0,
            "channel_breakdown": {},
        }
        v5_pnl_stats = {"total_equity_usd": INITIAL_BANKROLL_USD, "realized_pnl_usd": 0.0, "unrealized_pnl_usd": 0.0, "max_drawdown_pct": 0.0, "effective_win_rate_pct": None, "profit_factor": None, "brier": {"count": 0, "brier_skill_pct": None}, "lock_trades": 0, "tp_trades": 0}

    try:
        v5_real = run_execution_reality_cycle(
            b1=b1,
            b1_low=b1_low,
            v5_res=v5_res,
            now_utc=now_utc,
            auto_trade=auto_trade,
        )
    except Exception as exc:
        print(f"[ExecReality] Warning: {exc}", flush=True)
        v5_real = {"ideal_v5_equity": float(v5_res["summary"]["v5_equity_usd"]), "ideal_v5_ret_pct": float(v5_res["summary"]["v5_ret_pct"]), "taker": {}, "maker": {}, "capacity": {"tiers": {}, "median_max_ev_usd": 0.0, "signals": []}}

    try:
        v6_arena = run_v6_arena_cycle(
            b1=b1,
            b1_low=b1_low,
            b3=b3,
            now_utc=now_utc,
            auto_trade=auto_trade,
        )
    except Exception as exc:
        print(f"[Arena-v6] Warning: {exc}", flush=True)
        v6_arena = {"updated_at": now_utc.isoformat(), "cycle_count": 0, "total_equity_usd": 10000.0, "total_pnl_usd": 0.0, "total_ret_pct": 0.0, "total_open_legs": 0, "total_fees_usd": 0.0, "rankings": [], "equity_curve": [], "positions": []}

    ic_review = compute_strategic_review_status(v4_res, v4_pnl_stats, v5_res, v5_pnl_stats, v5_real, now_utc)

    # Generate structured cloud PnL records: PNL_REPORT.md (3-way PK + v5_real + IC Review), data/daily_pnl.json, docs/data/trades*.csv
    pnl_stats = write_cloud_pnl_artifacts(
        paper=paper,
        mm_sim=mm_sim,
        equity_curve=curve,
        runs=runs,
        v4_res=v4_res,
        v4_stats=v4_pnl_stats,
        v5_res=v5_res,
        v5_stats=v5_pnl_stats,
        v5_real=v5_real,
        ic_review=ic_review,
    )

    snapshot = {
        "server_time": now_utc.isoformat(),
        "mode": "autopilot",
        "refreshing": {"b1": False, "b3": False, "a4": False},
        "last_error": {},
        "b1": b1,
        "b1_low": b1_low,
        "b3": b3,
        "a4": a4,
        "paper": paper,
        "equity_curve": curve,
        "pnl_report": {k: v for k, v in pnl_stats.items() if k != "all_trades"},
        "smart_money": smart_money,
        "v4": {
            "meta": v4_res["meta"],
            "summary": v4_res["summary"],
            "paper": v4_res["paper"],
            "equity_curve": v4_res["equity_curve"],
            "comparison_curve": v4_res["comparison_curve"],
            "pnl_report": {k: v for k, v in v4_pnl_stats.items() if k != "all_trades"},
            "approved_b1": v4_res["approved_b1"],
            "vetoed_b1": v4_res["vetoed_b1"],
            "placed_now": v4_res["placed_now"],
            "tp_total": v4_res["tp_total"],
        },
        "v5": {
            "meta": v5_res["meta"],
            "summary": v5_res["summary"],
            "paper": v5_res["paper"],
            "equity_curve": v5_res["equity_curve"],
            "comparison_curve": v5_res["comparison_curve"],
            "pnl_report": {k: v for k, v in v5_pnl_stats.items() if k != "all_trades"},
            "approved": v5_res["approved"],
            "vetoed": v5_res["vetoed"],
            "placed_now": v5_res["placed_now"],
            "lock_total": v5_res["lock_total"],
            "tp_total": v5_res["tp_total"],
            "channel_breakdown": v5_res["channel_breakdown"],
        },
        "v5_real": v5_real,
        "v6_arena": v6_arena,
        "ic_review": ic_review,
        "autopilot": {
            "total_runs": len(runs),
            "last_run": runs[-1],
            "placed_last_run": placed,
            "combined_equity_usd": total_equity,
            "strategy_pnl": {"b1": b1_pnl, "b3": b3_pnl, "a4": a4_pnl},
        },
    }

    _save_json(REPORTS_DIR / "dashboard_cache.json", snapshot)
    if export_docs:
        export_static_site(snapshot)

    s4 = v4_res["summary"]
    s5 = v5_res["summary"]
    tk_r = v5_real.get("taker") or {}
    mk_r = v5_real.get("maker") or {}
    print(
        f"[Autopilot] Done | v3=${total_equity:.2f} (B1={b1_pnl:+.2f}, B3={b3_pnl:+.2f}, A4={a4_pnl:+.2f}, New={len(placed)}) "
        f"| v4=${s4['v4_equity_usd']:.2f} (New={len(v4_res['placed_now'])}) "
        f"| v5=${s5['v5_equity_usd']:.2f} (New={len(v5_res['placed_now'])}, Lock={s5['lock_total']}, Tmin={len(b1_low.get('verified_signals') or [])}) "
        f"| v5_real Taker=${tk_r.get('equity_usd', 100):.2f} (Fill={tk_r.get('fill_rate_pct')}, Slip={tk_r.get('avg_slip_cents')}c) Maker=${mk_r.get('equity_usd', 100):.2f} "
        f"| IC={ic_review['status']} | SettledNow={paper.get('settled_now', 0)}",
        flush=True,
    )
    return snapshot


if __name__ == "__main__":
    run_autopilot_cycle(auto_trade=("--no-trade" not in sys.argv), export_docs=True)
