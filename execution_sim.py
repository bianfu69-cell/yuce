"""Real-World Execution & Capacity Stress Simulator (`data/v5_real/`).

Eliminates optimistic paper-trading bias by enforcing live Polymarket microstructure:
1. L1→Ln Orderbook Walking VWAP + 50% L1 Competition Snipe Haircut.
2. Multi-Tier Capacity Stress Test ($10 / $100 / $1,000) & Max Positive-EV USD Cap.
3. Delayed Taker Execution (12s real wall-clock wait + fresh CLOB re-check + Missed-Fill log).
4. On-Chain Trade-Tape Verified Passive Maker Orders (0% fee, fills ONLY when strict
   trade-through volume at px <= limit - 0.1¢ reaches >= 2x order size after placement).
5. Realistic L1→Ln depth & haircut enforcement on Synthetic Lock and 95¢ TP exits.
"""

from __future__ import annotations

import datetime as dt
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

from paper_ledger import INITIAL_BANKROLL_USD, summarize_trades
from polymarket_api import (
    estimate_taker_fee_rate,
    fetch_books_parallel,
    fetch_clob_book,
    fetch_market_by_id,
    http_get_json,
    parse_json_list,
    to_float,
)

BASE_DIR = Path(__file__).resolve().parent
REAL_DIR = BASE_DIR / "data" / "v5_real"
META_PATH = REAL_DIR / "meta.json"
TAKER_LEDGER_PATH = REAL_DIR / "taker_trades.jsonl"
MISSED_PATH = REAL_DIR / "missed_fills.jsonl"
MAKER_ORDERS_PATH = REAL_DIR / "maker_orders.jsonl"
MAKER_LEDGER_PATH = REAL_DIR / "maker_trades.jsonl"
CAPACITY_LOG_PATH = REAL_DIR / "capacity_log.jsonl"
EQUITY_PATH = REAL_DIR / "equity_curve.json"

DATA_API_V2 = "https://data-api.polymarket.com/v2"
POOL_CAP_USD = 75.0
EVENT_CAP_USD = 6.0
MAX_LEGS_PER_EVENT = 2
MAX_NEW_PER_RUN = 4
MAKER_EXPIRE_HOURS = 4.0
DEFAULT_L1_HAIRCUT = 0.50
DEFAULT_DELAY_SEC = 12.0


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def _save_jsonl(path: Path, rows: list[dict[str, Any]], cap: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = rows[-cap:] if cap else rows
    with path.open("w", encoding="utf-8") as f:
        for r in data:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _parse_book_levels(book: dict[str, Any] | None, side_action: str) -> list[tuple[float, float]]:
    if not book:
        return []
    raw = book.get("asks") if side_action.upper() == "BUY" else book.get("bids")
    if not isinstance(raw, list):
        return []
    levels: list[tuple[float, float]] = []
    for lvl in raw:
        p = to_float(lvl.get("price"))
        s = to_float(lvl.get("size"), 0.0) or 0.0
        if p is not None and 0.0 < p < 1.0 and s > 0.0:
            levels.append((float(p), float(s)))
    levels.sort(key=lambda x: x[0], reverse=(side_action.upper() != "BUY"))
    return levels


def walk_orderbook_vwap(
    book: dict[str, Any] | None,
    side_action: str = "BUY",
    target_usd: float = 10.0,
    l1_snipe_haircut: float = DEFAULT_L1_HAIRCUT,
) -> dict[str, Any]:
    """Walk L1→Ln CLOB levels with L1 competition haircut to compute exact VWAP fill."""
    levels = _parse_book_levels(book, side_action)
    if not levels or target_usd <= 0:
        return {
            "l1_price": None,
            "vwap_price": None,
            "slippage_cents": 0.0,
            "filled_usd": 0.0,
            "unfilled_usd": round(max(0.0, target_usd), 2),
            "fill_ratio": 0.0,
            "fully_filled": False,
            "levels_consumed": 0,
            "total_book_usd": 0.0,
        }

    l1_price = levels[0][0]
    haircut_mult = max(0.0, min(1.0, 1.0 - l1_snipe_haircut))
    adj_levels = [(p, s * haircut_mult if i == 0 else s) for i, (p, s) in enumerate(levels)]
    total_book_usd = sum(p * s for p, s in adj_levels)

    remaining = float(target_usd)
    filled_usd = 0.0
    filled_shares = 0.0
    consumed = 0

    for p, s in adj_levels:
        if remaining <= 1e-9:
            break
        if s <= 0:
            continue
        lvl_usd = p * s
        take_usd = min(remaining, lvl_usd)
        take_shares = take_usd / p
        filled_usd += take_usd
        filled_shares += take_shares
        remaining -= take_usd
        consumed += 1

    if filled_shares <= 0:
        return {
            "l1_price": round(l1_price, 4),
            "vwap_price": None,
            "slippage_cents": 0.0,
            "filled_usd": 0.0,
            "unfilled_usd": round(target_usd, 2),
            "fill_ratio": 0.0,
            "fully_filled": False,
            "levels_consumed": 0,
            "total_book_usd": round(total_book_usd, 2),
        }

    vwap = filled_usd / filled_shares
    slip = (vwap - l1_price) * 100.0 if side_action.upper() == "BUY" else (l1_price - vwap) * 100.0
    return {
        "l1_price": round(l1_price, 4),
        "vwap_price": round(vwap, 4),
        "slippage_cents": round(max(0.0, slip), 2),
        "filled_usd": round(filled_usd, 2),
        "unfilled_usd": round(max(0.0, target_usd - filled_usd), 2),
        "fill_ratio": round(min(1.0, filled_usd / target_usd), 4),
        "fully_filled": remaining <= 0.01,
        "levels_consumed": consumed,
        "total_book_usd": round(total_book_usd, 2),
    }


def walk_orderbook_shares(
    book: dict[str, Any] | None,
    side_action: str = "BUY",
    target_shares: float = 10.0,
    l1_snipe_haircut: float = DEFAULT_L1_HAIRCUT,
) -> dict[str, Any]:
    """Walk L1→Ln CLOB levels to fill an exact `target_shares` quantity (for exits & locks)."""
    levels = _parse_book_levels(book, side_action)
    if not levels or target_shares <= 0:
        return {"l1_price": None, "vwap_price": None, "slippage_cents": 0.0, "filled_shares": 0.0, "filled_usd": 0.0, "fully_filled": False, "levels_consumed": 0}

    l1_price = levels[0][0]
    haircut_mult = max(0.0, min(1.0, 1.0 - l1_snipe_haircut))
    remaining = float(target_shares)
    filled_shares = 0.0
    filled_usd = 0.0
    consumed = 0

    for i, (p, s) in enumerate(levels):
        if remaining <= 1e-6:
            break
        eff_s = s * haircut_mult if p == l1_price else s
        if eff_s <= 0:
            continue
        take_s = min(remaining, eff_s)
        filled_shares += take_s
        filled_usd += take_s * p
        remaining -= take_s
        consumed += 1

    if filled_shares <= 0:
        return {"l1_price": round(l1_price, 4), "vwap_price": None, "slippage_cents": 0.0, "filled_shares": 0.0, "filled_usd": 0.0, "fully_filled": False, "levels_consumed": 0}

    vwap = filled_usd / filled_shares
    slip = (vwap - l1_price) * 100.0 if side_action.upper() == "BUY" else (l1_price - vwap) * 100.0
    return {
        "l1_price": round(l1_price, 4),
        "vwap_price": round(vwap, 4),
        "slippage_cents": round(max(0.0, slip), 2),
        "filled_shares": round(filled_shares, 4),
        "filled_usd": round(filled_usd, 2),
        "fully_filled": remaining <= 1e-3,
        "levels_consumed": consumed,
    }


def compute_capacity_curve(
    book: dict[str, Any] | None,
    model_prob: float,
    fee_rate: float = 0.01,
    tiers: tuple[float, ...] = (10.0, 100.0, 1000.0),
    l1_snipe_haircut: float = DEFAULT_L1_HAIRCUT,
) -> dict[str, Any]:
    """Stress-test a live orderbook across $10 / $100 / $1,000 order sizes."""
    levels = _parse_book_levels(book, "BUY")
    haircut_mult = max(0.0, min(1.0, 1.0 - l1_snipe_haircut))
    max_ev_usd = 0.0
    for i, (p, s) in enumerate(levels):
        eff_p = p * (1.0 + max(0.0, fee_rate))
        if eff_p <= model_prob - 0.02:
            eff_sz = s * haircut_mult if i == 0 else s
            max_ev_usd += p * eff_sz

    tier_out: dict[str, dict[str, Any]] = {}
    for amt in tiers:
        w = walk_orderbook_vwap(book, "BUY", target_usd=amt, l1_snipe_haircut=l1_snipe_haircut)
        vwap = w["vwap_price"]
        res_edge_pct = None
        viable = False
        if vwap is not None:
            eff = vwap * (1.0 + max(0.0, fee_rate))
            res_edge_pct = round((model_prob - eff) * 100.0, 2)
            viable = bool(w["fully_filled"] and res_edge_pct >= 2.0)
        tier_out[str(int(amt))] = {
            **w,
            "residual_edge_pct": res_edge_pct,
            "viable": viable,
        }

    return {
        "tiers": tier_out,
        "max_positive_ev_usd": round(max_ev_usd, 2),
    }


def run_capacity_stress_audit(
    b1: dict[str, Any],
    b1_low: dict[str, Any] | None,
    now_utc: dt.datetime,
    max_signals: int = 12,
) -> dict[str, Any]:
    """Compute live $10 / $100 / $1,000 capacity stress metrics across active weather signals."""
    cands: list[dict[str, Any]] = []
    for s in (b1.get("verified_signals") or [])[:8]:
        if s.get("token_id"):
            cands.append(s)
    for s in ((b1_low or {}).get("verified_signals") or [])[:6]:
        if s.get("token_id"):
            cands.append(s)
    cands = cands[:max_signals]

    if not cands:
        return {
            "sample_count": 0,
            "tiers": {},
            "median_max_ev_usd": 0.0,
            "signals": [],
        }

    books = fetch_books_parallel([str(s["token_id"]) for s in cands])
    per_sig: list[dict[str, Any]] = []
    max_evs: list[float] = []
    tier_aggs: dict[str, dict[str, Any]] = {
        k: {"viable": 0, "slips": [], "edges": [], "fills": []} for k in ("10", "100", "1000")
    }

    for s in cands:
        tid = str(s["token_id"])
        fee_r = float(s.get("fee_rate") if s.get("fee_rate") is not None else 0.01)
        prob = float(s.get("cal_prob") or 0.0)
        cap = compute_capacity_curve(books.get(tid), model_prob=prob, fee_rate=fee_r)
        max_evs.append(cap["max_positive_ev_usd"])
        for k in ("10", "100", "1000"):
            t = cap["tiers"][k]
            if t["viable"]:
                tier_aggs[k]["viable"] += 1
            if t["vwap_price"] is not None:
                tier_aggs[k]["slips"].append(float(t["slippage_cents"]))
            if t["residual_edge_pct"] is not None:
                tier_aggs[k]["edges"].append(float(t["residual_edge_pct"]))
            tier_aggs[k]["fills"].append(float(t["fill_ratio"]) * 100.0)
        per_sig.append(
            {
                "title": f"{str(s.get('event_title') or '')[:38]} [{s.get('bucket')}]",
                "side": s.get("side"),
                "temp_mode": s.get("temp_mode") or "HIGH",
                "l1_ask": s.get("clob_ask") or s.get("ask"),
                "max_positive_ev_usd": cap["max_positive_ev_usd"],
                "slip_10_c": cap["tiers"]["10"]["slippage_cents"],
                "slip_100_c": cap["tiers"]["100"]["slippage_cents"],
                "slip_1000_c": cap["tiers"]["1000"]["slippage_cents"],
                "viable_10": cap["tiers"]["10"]["viable"],
                "viable_100": cap["tiers"]["100"]["viable"],
                "viable_1000": cap["tiers"]["1000"]["viable"],
            }
        )

    n = len(cands)
    summary_tiers: dict[str, dict[str, Any]] = {}
    for k in ("10", "100", "1000"):
        agg = tier_aggs[k]
        summary_tiers[k] = {
            "viable_pct": round((agg["viable"] / n) * 100.0, 1),
            "avg_fill_pct": round(sum(agg["fills"]) / len(agg["fills"]), 1) if agg["fills"] else 0.0,
            "avg_slip_cents": round(sum(agg["slips"]) / len(agg["slips"]), 2) if agg["slips"] else 0.0,
            "avg_res_edge_pct": round(sum(agg["edges"]) / len(agg["edges"]), 1) if agg["edges"] else 0.0,
        }

    max_evs.sort()
    med_ev = max_evs[len(max_evs) // 2] if max_evs else 0.0
    result = {
        "t": now_utc.isoformat(),
        "sample_count": n,
        "tiers": summary_tiers,
        "median_max_ev_usd": round(med_ev, 2),
        "signals": sorted(per_sig, key=lambda x: -x["max_positive_ev_usd"])[:6],
    }

    cap_log = _load_jsonl(CAPACITY_LOG_PATH)
    cap_log.append(
        {
            "t": now_utc.isoformat(),
            "n": n,
            "med_max_ev": round(med_ev, 2),
            "v10": summary_tiers["10"]["viable_pct"],
            "v100": summary_tiers["100"]["viable_pct"],
            "v1000": summary_tiers["1000"]["viable_pct"],
            "s10": summary_tiers["10"]["avg_slip_cents"],
            "s100": summary_tiers["100"]["avg_slip_cents"],
            "s1000": summary_tiers["1000"]["avg_slip_cents"],
        }
    )
    _save_jsonl(CAPACITY_LOG_PATH, cap_log, cap=200)
    return result


def _min_edge_for_channel(channel: str, side: str) -> float:
    if channel == "METAR_DET":
        return 0.015
    if channel == "BRYCE_SAFE_NO":
        return 0.04
    if channel == "NOSTRADAMUS_TMIN" and side == "NO":
        return 0.06
    return 0.10


def _eligible_candidates(
    approved: list[dict[str, Any]],
    existing_rows: list[dict[str, Any]],
    pending_orders: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    open_rows = [r for r in existing_rows if r.get("status") == "OPEN"]
    pend_rows = [o for o in (pending_orders or []) if o.get("status") == "PENDING"]
    reserved_pending_usd = sum(float(o.get("size_usd") or 0.0) for o in pend_rows)
    open_stake = sum(float(r.get("size_usd") or 0.0) for r in open_rows) + reserved_pending_usd
    realized = sum(float(r.get("pnl_usd") or 0.0) for r in existing_rows if r.get("status") in ("WON", "LOST"))
    free_cash = INITIAL_BANKROLL_USD + realized - open_stake

    seen_keys = {(str(r.get("market_id")), str(r.get("side")).upper()) for r in existing_rows}
    ev_stake: Counter[str] = Counter()
    ev_legs: Counter[str] = Counter()
    for r in open_rows:
        evk = str((r.get("meta") or {}).get("event_title") or "").lower()
        if evk:
            ev_stake[evk] += float(r.get("size_usd") or 0.0)
            ev_legs[evk] += 1
    for o in pend_rows:
        evk = str(o.get("event_title") or "").lower()
        if evk:
            ev_stake[evk] += float(o.get("size_usd") or 0.0)
            ev_legs[evk] += 1

    out: list[dict[str, Any]] = []
    for sig in approved:
        if len(out) >= MAX_NEW_PER_RUN:
            break
        key = (str(sig["market_id"]), str(sig["side"]).upper())
        if key in seen_keys or not sig.get("token_id"):
            continue
        evk = str(sig.get("event_title") or "").lower()
        sz = float(sig.get("size_usd") or 0.0)
        if ev_legs[evk] >= MAX_LEGS_PER_EVENT or ev_stake[evk] + sz > EVENT_CAP_USD:
            continue
        if open_stake + sz > POOL_CAP_USD or free_cash < sz:
            continue
        seen_keys.add(key)
        open_stake += sz
        free_cash -= sz
        ev_stake[evk] += sz
        ev_legs[evk] += 1
        out.append(sig)
    return out


def delayed_taker_execution(
    approved_signals: list[dict[str, Any]],
    taker_rows: list[dict[str, Any]],
    missed_rows: list[dict[str, Any]],
    now_utc: dt.datetime,
    delay_sec: float = DEFAULT_DELAY_SEC,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Wait real wall-clock delay, re-fetch CLOB book, walk L1-Ln with 50% L1 haircut."""
    cands = _eligible_candidates(approved_signals, taker_rows)
    if not cands:
        return [], []

    if delay_sec > 0:
        time.sleep(delay_sec)

    books_t12 = fetch_books_parallel([str(s["token_id"]) for s in cands])
    filled_now: list[dict[str, Any]] = []
    missed_now: list[dict[str, Any]] = []

    for sig in cands:
        tid = str(sig["token_id"])
        book = books_t12.get(tid)
        size_usd = float(sig["size_usd"])
        t0_ask = float(sig["clob_ask"])
        fee_rate = float(sig.get("fee_rate") if sig.get("fee_rate") is not None else 0.01)
        p_blend = float(sig["p_blend"])
        side = str(sig["side"]).upper()
        channel = str(sig["channel"])

        fill = walk_orderbook_vwap(book, "BUY", target_usd=size_usd, l1_snipe_haircut=DEFAULT_L1_HAIRCUT)
        real_vwap = fill["vwap_price"]
        miss_reason = None
        if real_vwap is None:
            miss_reason = "BOOK_EMPTY"
        elif not fill["fully_filled"]:
            miss_reason = "DEPTH_EXHAUSTED_POST_DELAY"
        else:
            real_eff = real_vwap * (1.0 + max(0.0, fee_rate))
            real_edge = p_blend - real_eff
            if real_edge < _min_edge_for_channel(channel, side):
                miss_reason = "PRICE_SNIPED_EDGE_GONE"

        if miss_reason:
            rec = {
                "t": now_utc.isoformat(),
                "channel": channel,
                "title": f"{sig['event_title']} [{sig['bucket']}]",
                "side": side,
                "t0_ask": round(t0_ask, 4),
                "t12_vwap": real_vwap,
                "size_usd": size_usd,
                "fill_ratio": fill["fill_ratio"],
                "reason": miss_reason,
            }
            missed_rows.append(rec)
            missed_now.append(rec)
            continue

        real_eff = real_vwap * (1.0 + max(0.0, fee_rate))
        shares = round(size_usd / real_eff, 4) if real_eff > 0 else 0.0
        slip_vs_t0 = round((real_vwap - t0_ask) * 100.0, 2)
        cap = compute_capacity_curve(book, model_prob=p_blend, fee_rate=fee_rate)

        trade = {
            "opened_at": now_utc.isoformat(),
            "strategy": f"V5R_TAKER_{channel}",
            "market_id": str(sig["market_id"]),
            "title": f"{sig['event_title']} [{sig['bucket']}]",
            "side": side,
            "entry_ask": round(real_vwap, 4),
            "size_usd": round(size_usd, 2),
            "shares": shares,
            "status": "OPEN",
            "settled_at": None,
            "payout_usd": None,
            "pnl_usd": None,
            "mark_price": round(real_vwap, 4),
            "unrealized_pnl_usd": 0.0,
            "meta": {
                "auto": True,
                "exec_mode": "DELAYED_TAKER",
                "channel": channel,
                "event_title": sig["event_title"],
                "yes_token_id": sig.get("yes_token_id", ""),
                "no_token_id": sig.get("no_token_id", ""),
                "fee_rate": fee_rate,
                "t0_ask": round(t0_ask, 4),
                "delay_sec": delay_sec,
                "slippage_vs_t0_cents": slip_vs_t0,
                "levels_consumed": fill["levels_consumed"],
                "capacity_max_ev_usd": cap["max_positive_ev_usd"],
                "p_pred": round(p_blend, 3),
                "cal_prob": sig.get("cal_prob"),
                "reason_cn": f"12s延迟抢单 | T0={t0_ask*100:.1f}¢ → 实吃VWAP={real_vwap*100:.1f}¢ (滑点{slip_vs_t0:+.1f}¢, 吃{fill['levels_consumed']}档)",
            },
        }
        taker_rows.append(trade)
        filled_now.append(trade)

    return filled_now, missed_now


def _maker_vol_through_usd(
    trades_tape: list[dict[str, Any]],
    order_side: str,
    limit_price: float,
    placed_ts: int,
) -> float:
    """Compute strict trade-through USD volume where effective price <= limit_price - 0.001."""
    vol_through = 0.0
    target_side = order_side.upper()
    for t in trades_tape:
        try:
            ts = int(t.get("timestamp") or 0)
            if ts > 1_000_000_000_000:
                ts //= 1000
        except Exception:
            continue
        if ts < placed_ts:
            continue
        raw_px = to_float(t.get("price"))
        sz = to_float(t.get("size"), 0.0) or 0.0
        out = str(t.get("outcome") or "").strip().upper()
        if raw_px is None or sz <= 0 or out not in ("YES", "NO"):
            continue
        eff_px = float(raw_px) if out == target_side else (1.0 - float(raw_px))
        if eff_px <= limit_price - 0.001:
            vol_through += eff_px * float(sz)
    return round(vol_through, 2)


def verify_and_place_maker_orders(
    approved_signals: list[dict[str, Any]],
    maker_orders: list[dict[str, Any]],
    maker_trades: list[dict[str, Any]],
    now_utc: dt.datetime,
    auto_trade: bool = True,
) -> tuple[int, int]:
    """Verify pending Maker orders on real on-chain trade tape, then place new passive bids.

    Returns (filled_now_count, placed_now_count).
    """
    filled_now = 0
    for ord_rec in maker_orders:
        if ord_rec.get("status") != "PENDING":
            continue
        cid = str(ord_rec.get("condition_id") or "")
        placed_ts = int(ord_rec.get("placed_ts") or 0)
        size_usd = float(ord_rec.get("size_usd") or 0.0)
        limit_px = float(ord_rec.get("limit_price") or 0.0)

        vol_through = float(ord_rec.get("vol_through_usd") or 0.0)
        if cid:
            try:
                res = http_get_json(f"{DATA_API_V2}/trades?condition_id={cid}&limit=100", timeout=10)
                tape = res if isinstance(res, list) else (res.get("data") or [])
                vol_through = _maker_vol_through_usd(tape, str(ord_rec["side"]), limit_px, placed_ts)
            except Exception:
                pass
        ord_rec["vol_through_usd"] = vol_through

        if vol_through >= 2.0 * size_usd and limit_px > 0:
            # Re-check free cash & pool cap before flipping PENDING -> FILLED
            cur_open = sum(float(r.get("size_usd") or 0.0) for r in maker_trades if r.get("status") == "OPEN")
            cur_real = sum(float(r.get("pnl_usd") or 0.0) for r in maker_trades if r.get("status") in ("WON", "LOST"))
            cur_free = INITIAL_BANKROLL_USD + cur_real - cur_open
            if cur_open + size_usd > POOL_CAP_USD or cur_free < size_usd:
                ord_rec["status"] = "CANCELLED_NO_CASH"
                ord_rec["expired_at"] = now_utc.isoformat()
                continue
            ord_rec["status"] = "FILLED"
            ord_rec["filled_at"] = now_utc.isoformat()
            shares = round(size_usd / limit_px, 4)
            maker_trades.append(
                {
                    "opened_at": now_utc.isoformat(),
                    "strategy": f"V5R_MAKER_{ord_rec['channel']}",
                    "market_id": str(ord_rec["market_id"]),
                    "title": ord_rec["title"],
                    "side": str(ord_rec["side"]).upper(),
                    "entry_ask": round(limit_px, 4),
                    "size_usd": round(size_usd, 2),
                    "shares": shares,
                    "status": "OPEN",
                    "settled_at": None,
                    "payout_usd": None,
                    "pnl_usd": None,
                    "mark_price": round(limit_px, 4),
                    "unrealized_pnl_usd": 0.0,
                    "meta": {
                        "auto": True,
                        "exec_mode": "VERIFIED_MAKER",
                        "channel": ord_rec["channel"],
                        "event_title": ord_rec["event_title"],
                        "yes_token_id": ord_rec.get("yes_token_id", ""),
                        "no_token_id": ord_rec.get("no_token_id", ""),
                        "fee_rate": 0.0,
                        "vol_through_usd": vol_through,
                        "p_pred": ord_rec.get("p_pred"),
                        "cal_prob": ord_rec.get("cal_prob"),
                        "reason_cn": f"链上成交验真Maker(0%费率) | 挂单{limit_px*100:.1f}¢ | 穿透成交${vol_through:.1f}(≥2×仓位)",
                    },
                }
            )
            filled_now += 1
            continue

        placed_dt = dt.datetime.fromtimestamp(placed_ts, tz=dt.timezone.utc) if placed_ts > 0 else now_utc
        if (now_utc - placed_dt).total_seconds() >= MAKER_EXPIRE_HOURS * 3600.0:
            ord_rec["status"] = "EXPIRED_UNFILLED"
            ord_rec["expired_at"] = now_utc.isoformat()

    placed_now = 0
    if auto_trade:
        existing_keys = {(str(o.get("market_id")), str(o.get("side")).upper()) for o in maker_orders}
        existing_keys |= {(str(r.get("market_id")), str(r.get("side")).upper()) for r in maker_trades}
        filtered = [s for s in approved_signals if (str(s["market_id"]), str(s["side"]).upper()) not in existing_keys]
        cands = _eligible_candidates(filtered, maker_trades, pending_orders=maker_orders)

        for sig in cands:
            t0_ask = float(sig["clob_ask"])
            p_blend = float(sig["p_blend"])
            book = fetch_clob_book(str(sig["token_id"]))
            bids = _parse_book_levels(book, "SELL")
            best_bid = bids[0][0] if bids else None
            if best_bid is not None and best_bid < t0_ask - 0.01:
                limit_px = round(min(t0_ask - 0.02, best_bid + 0.01), 2)
            else:
                limit_px = round(max(0.05, t0_ask - 0.02), 2)
            if limit_px < 0.05 or limit_px >= t0_ask or (p_blend - limit_px) < 0.06:
                continue

            mkt = fetch_market_by_id(str(sig["market_id"]))
            cid = str((mkt or {}).get("conditionId") or (mkt or {}).get("condition_id") or "")
            if not cid:
                continue

            maker_orders.append(
                {
                    "placed_at": now_utc.isoformat(),
                    "placed_ts": int(now_utc.timestamp()),
                    "status": "PENDING",
                    "channel": sig["channel"],
                    "market_id": str(sig["market_id"]),
                    "condition_id": cid,
                    "event_title": sig["event_title"],
                    "title": f"{sig['event_title']} [{sig['bucket']}]",
                    "side": str(sig["side"]).upper(),
                    "yes_token_id": sig.get("yes_token_id", ""),
                    "no_token_id": sig.get("no_token_id", ""),
                    "t0_ask": round(t0_ask, 4),
                    "limit_price": limit_px,
                    "size_usd": float(sig["size_usd"]),
                    "p_pred": round(p_blend, 3),
                    "cal_prob": sig.get("cal_prob"),
                    "vol_through_usd": 0.0,
                }
            )
            placed_now += 1

    return filled_now, placed_now


def settle_realistic_trades(rows: list[dict[str, Any]], now_utc: dt.datetime) -> tuple[int, int, int]:
    """Settle resolved trades & execute Synthetic Lock / 95¢ TP using real L1-Ln VWAP + haircut."""
    settled_now = 0
    locked_now = 0
    tp_now = 0

    for r in rows:
        if r.get("status") != "OPEN":
            continue
        m = fetch_market_by_id(r["market_id"])
        if not m:
            continue
        prices = [to_float(x) for x in parse_json_list(m.get("outcomePrices"))]
        if len(prices) != 2 or prices[0] is None or prices[1] is None:
            continue

        meta = r.setdefault("meta", {})
        is_resolved = bool(m.get("closed")) and (
            (prices[0] >= 0.99 and prices[1] <= 0.01) or (prices[1] >= 0.99 and prices[0] <= 0.01)
        )
        if is_resolved:
            won = (r["side"] == "YES" and prices[0] >= 0.99) or (r["side"] == "NO" and prices[1] >= 0.99)
            outcome_y = 1.0 if won else 0.0
            payout = round(r["shares"] * 1.0, 2) if won else 0.0
            r["status"] = "WON" if won else "LOST"
            r["settled_at"] = now_utc.isoformat()
            r["payout_usd"] = payout
            r["pnl_usd"] = round(payout - r["size_usd"], 2)
            r["mark_price"] = 1.0 if won else 0.0
            r["unrealized_pnl_usd"] = 0.0
            p_raw = meta.get("p_pred")
            if p_raw is None:
                p_raw = meta.get("cal_prob")
            p_pred = float(p_raw) if p_raw is not None else float(r["entry_ask"])
            meta["brier_score"] = round((p_pred - outcome_y) ** 2, 4)
            meta["exit_reason"] = "OFFICIAL_SETTLEMENT"
            settled_now += 1
            continue

        mark = prices[0] if r["side"] == "YES" else prices[1]
        r["mark_price"] = round(mark, 4)
        r["unrealized_pnl_usd"] = round(r["shares"] * mark - r["size_usd"], 2)

        tok_ids = parse_json_list(m.get("clobTokenIds"))
        yes_tok = str(meta.get("yes_token_id") or (tok_ids[0] if len(tok_ids) >= 2 else ""))
        no_tok = str(meta.get("no_token_id") or (tok_ids[1] if len(tok_ids) >= 2 else ""))
        my_tok = yes_tok if r["side"] == "YES" else no_tok
        opp_tok = no_tok if r["side"] == "YES" else yes_tok
        entry_fee = float(meta.get("fee_rate") if meta.get("fee_rate") is not None else 0.0)

        # Realistic Synthetic Lock via exact-share L1-Ln VWAP on opposite ask book
        if opp_tok and float(r["entry_ask"]) <= 0.85:
            opp_book = fetch_clob_book(opp_tok)
            opp_fill = walk_orderbook_shares(opp_book, "BUY", target_shares=float(r["shares"]), l1_snipe_haircut=DEFAULT_L1_HAIRCUT)
            opp_vwap = opp_fill["vwap_price"]
            if opp_fill["fully_filled"] and opp_vwap is not None:
                opp_fee = estimate_taker_fee_rate(m, opp_vwap)
                if opp_fee <= 0.0 and m.get("feesEnabled"):
                    opp_fee = 0.01
                total_lock_cost = float(r["entry_ask"]) * (1.0 + entry_fee) + opp_vwap * (1.0 + opp_fee)
                if total_lock_cost <= 0.93:
                    opp_cost_usd = round(float(opp_fill["filled_usd"]) * (1.0 + opp_fee), 2)
                    net_payout = round(float(r["shares"]) * 1.0 - opp_cost_usd, 2)
                    locked_pnl = round(net_payout - float(r["size_usd"]), 2)
                    if locked_pnl >= 0.15:
                        r["status"] = "WON"
                        r["settled_at"] = now_utc.isoformat()
                        r["payout_usd"] = net_payout
                        r["pnl_usd"] = locked_pnl
                        r["mark_price"] = round(1.0 - opp_vwap, 4)
                        r["unrealized_pnl_usd"] = 0.0
                        meta["exit_reason"] = f"SYNTHETIC_LOCK_{int(round(total_lock_cost * 100))}c"
                        locked_now += 1
                        continue

        # Realistic 95¢ TP fallback via exact-share L1-Ln bid walk
        cur_roi = (mark - float(r["entry_ask"])) / max(0.05, float(r["entry_ask"]))
        if mark >= 0.955 and cur_roi >= 0.18 and my_tok:
            my_book = fetch_clob_book(my_tok)
            bid_fill = walk_orderbook_shares(my_book, "SELL", target_shares=float(r["shares"]), l1_snipe_haircut=DEFAULT_L1_HAIRCUT)
            exit_vwap = bid_fill["vwap_price"]
            if bid_fill["fully_filled"] and exit_vwap is not None and exit_vwap >= 0.94:
                exit_fee = estimate_taker_fee_rate(m, exit_vwap)
                if exit_fee <= 0.0 and m.get("feesEnabled"):
                    exit_fee = 0.01
                payout = round(float(bid_fill["filled_usd"]) * (1.0 - exit_fee), 2)
                r["status"] = "WON"
                r["settled_at"] = now_utc.isoformat()
                r["payout_usd"] = payout
                r["pnl_usd"] = round(payout - float(r["size_usd"]), 2)
                r["mark_price"] = round(exit_vwap, 4)
                r["unrealized_pnl_usd"] = 0.0
                meta["exit_reason"] = "TAKE_PROFIT_95c"
                tp_now += 1

    return settled_now, locked_now, tp_now


def run_execution_reality_cycle(
    b1: dict[str, Any],
    b1_low: dict[str, Any] | None,
    v5_res: dict[str, Any],
    now_utc: dt.datetime,
    auto_trade: bool = True,
    delay_sec: float = DEFAULT_DELAY_SEC,
) -> dict[str, Any]:
    """Run one full Realistic Execution & Capacity Stress cycle (isolated `data/v5_real/`)."""
    meta = _load_json(
        META_PATH,
        {
            "version": "v5_real_execution_lab",
            "started_at": now_utc.isoformat(),
            "delay_sec": delay_sec,
            "l1_snipe_haircut": DEFAULT_L1_HAIRCUT,
            "maker_trade_through_mult": 2.0,
        },
    )
    _save_json(META_PATH, meta)

    taker_rows = _load_jsonl(TAKER_LEDGER_PATH)
    missed_rows = _load_jsonl(MISSED_PATH)
    maker_orders = _load_jsonl(MAKER_ORDERS_PATH)
    maker_trades = _load_jsonl(MAKER_LEDGER_PATH)

    approved = v5_res.get("approved") or []
    capacity = run_capacity_stress_audit(b1, b1_low, now_utc=now_utc, max_signals=12)

    t_filled_now: list[dict[str, Any]] = []
    t_missed_now: list[dict[str, Any]] = []
    if auto_trade:
        t_filled_now, t_missed_now = delayed_taker_execution(
            approved, taker_rows, missed_rows, now_utc=now_utc, delay_sec=delay_sec
        )

    m_filled_now, m_placed_now = verify_and_place_maker_orders(
        approved, maker_orders, maker_trades, now_utc=now_utc, auto_trade=auto_trade
    )

    settle_realistic_trades(taker_rows, now_utc)
    settle_realistic_trades(maker_trades, now_utc)

    _save_jsonl(TAKER_LEDGER_PATH, taker_rows)
    _save_jsonl(MISSED_PATH, missed_rows)
    _save_jsonl(MAKER_ORDERS_PATH, maker_orders)
    _save_jsonl(MAKER_LEDGER_PATH, maker_trades)

    taker_sum = summarize_trades(taker_rows)
    maker_sum = summarize_trades(maker_trades)

    total_t_attempts = len(taker_rows) + len(missed_rows)
    taker_fill_rate = round((len(taker_rows) / total_t_attempts) * 100.0, 1) if total_t_attempts > 0 else None
    missed_rate = round((len(missed_rows) / total_t_attempts) * 100.0, 1) if total_t_attempts > 0 else None
    slips = [float((r.get("meta") or {}).get("slippage_vs_t0_cents") or 0.0) for r in taker_rows]
    avg_slip = round(sum(slips) / len(slips), 2) if slips else None

    resolved_m_orders = [o for o in maker_orders if o.get("status") in ("FILLED", "EXPIRED_UNFILLED")]
    filled_m_orders = [o for o in maker_orders if o.get("status") == "FILLED"]
    pending_m_orders = [o for o in maker_orders if o.get("status") == "PENDING"]
    maker_fill_rate = round((len(filled_m_orders) / len(resolved_m_orders)) * 100.0, 1) if resolved_m_orders else None

    v5_eq = float((v5_res.get("summary") or {}).get("v5_equity_usd") or INITIAL_BANKROLL_USD)
    t_eq = float(taker_sum["equity_usd"])
    m_eq = float(maker_sum["equity_usd"])
    v5_ret = round(((v5_eq - INITIAL_BANKROLL_USD) / INITIAL_BANKROLL_USD) * 100.0, 2)
    t_ret = round(((t_eq - INITIAL_BANKROLL_USD) / INITIAL_BANKROLL_USD) * 100.0, 2)
    m_ret = round(((m_eq - INITIAL_BANKROLL_USD) / INITIAL_BANKROLL_USD) * 100.0, 2)

    curve = _load_json(EQUITY_PATH, [])
    curve.append(
        {
            "t": now_utc.isoformat(),
            "v5_ideal_eq": round(v5_eq, 2),
            "taker_real_eq": round(t_eq, 2),
            "maker_real_eq": round(m_eq, 2),
            "taker_fill_rate": taker_fill_rate,
            "avg_slip_c": avg_slip,
        }
    )
    curve = curve[-500:]
    _save_json(EQUITY_PATH, curve)

    return {
        "meta": meta,
        "ideal_v5_equity": round(v5_eq, 2),
        "ideal_v5_ret_pct": v5_ret,
        "taker": {
            "equity_usd": round(t_eq, 2),
            "ret_pct": t_ret,
            "open_count": int(taker_sum["open_count"]),
            "won_count": int(taker_sum["won_count"]),
            "lost_count": int(taker_sum["lost_count"]),
            "total_fills": len(taker_rows),
            "total_missed": len(missed_rows),
            "attempts": total_t_attempts,
            "fill_rate_pct": taker_fill_rate,
            "missed_rate_pct": missed_rate,
            "avg_slip_cents": avg_slip,
            "filled_now": len(t_filled_now),
            "missed_now": len(t_missed_now),
            "gap_vs_ideal_pct": round(t_ret - v5_ret, 2),
            "recent_missed": missed_rows[-5:],
        },
        "maker": {
            "equity_usd": round(m_eq, 2),
            "ret_pct": m_ret,
            "open_count": int(maker_sum["open_count"]),
            "won_count": int(maker_sum["won_count"]),
            "lost_count": int(maker_sum["lost_count"]),
            "pending_count": len(pending_m_orders),
            "total_fills": len(maker_trades),
            "total_expired": len(resolved_m_orders) - len(filled_m_orders),
            "fill_rate_pct": maker_fill_rate,
            "filled_now": m_filled_now,
            "placed_now": m_placed_now,
            "gap_vs_ideal_pct": round(m_ret - v5_ret, 2),
        },
        "capacity": capacity,
        "equity_curve": curve,
    }
