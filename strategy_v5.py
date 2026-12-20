"""Challenger Engine v5 ("学霸融合影子盘"): Isolated $100 Shadow Strategy.

Synthesizes the top 5 verified Smart-Money weather playbooks + PV-style EMOS math:
1. BRYCE_SAFE_NO       (from #18 BryceAlmighty, 70.1% ROI): 74¢–93¢ mispriced high-certainty NO.
2. ULTIMA_CENTER_YES   (from #10 UltimaWe4pon, 63.8% ROI):  15¢–58¢ undervalued center-peak YES.
3. NOSTRADAMUS_TMIN    (from #45 METARNostradamus, 31% ROI): Lowest-temperature blue-ocean EMOS.
4. HWReborn Micro-Size (from #17 HWReborn, 27% ROI, 143 cities): $2.5–$4.5 micro-clips, <=$6/event.
5. Synthetic Lock      (from #4 hello.67 / #5 OnlyLuckNoBrain): cross-time YES+NO <= 93¢ guaranteed lock.
6. Smart Money Boost   (Intel Dept): cluster-deduplicated consensus upgrades signal to A++ (+25% size).
"""

from __future__ import annotations

import datetime as dt
import json
from collections import Counter
from pathlib import Path
from typing import Any

from paper_ledger import INITIAL_BANKROLL_USD, summarize_trades
from polymarket_api import (
    best_book_levels,
    estimate_taker_fee_rate,
    fetch_clob_book,
    fetch_market_by_id,
    parse_json_list,
    to_float,
)
from scanner_b_vertical import parse_bucket_bounds
from strategy_v4 import _hours_until_target_peak

BASE_DIR = Path(__file__).resolve().parent
V5_DIR = BASE_DIR / "data" / "v5"
V5_META_PATH = V5_DIR / "meta.json"
V5_LEDGER_PATH = V5_DIR / "paper_trades.jsonl"
V5_EQUITY_PATH = V5_DIR / "equity_curve.json"
V5_COMPARE_PATH = V5_DIR / "comparison_curve.json"

V5_POOL_CAP = 75.0
V5_EVENT_CAP = 6.0
V5_MAX_LEGS_PER_EVENT = 2
V5_MAX_NEW_PER_RUN = 4
NWP_RELEASE_UTC_HOURS = {0, 1, 2, 6, 7, 8, 12, 13, 14, 18, 19, 20}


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


def load_v5_trades() -> list[dict[str, Any]]:
    if not V5_LEDGER_PATH.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in V5_LEDGER_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


def save_v5_trades(rows: list[dict[str, Any]]) -> None:
    V5_DIR.mkdir(parents=True, exist_ok=True)
    with V5_LEDGER_PATH.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _record_v5_trade(
    rows: list[dict[str, Any]],
    strategy: str,
    market_id: str,
    title: str,
    side: str,
    entry_ask: float,
    size_usd: float,
    meta: dict[str, Any],
) -> bool:
    for r in rows:
        if r.get("market_id") == str(market_id) and r.get("side") == side:
            # Anti-re-entry guard across ALL historical trades (open or closed)
            return False
    fee_rate = float(meta.get("fee_rate") or 0.0)
    eff_entry = entry_ask * (1.0 + max(0.0, fee_rate))
    shares = round(size_usd / eff_entry, 4) if eff_entry > 0 else 0.0
    rows.append(
        {
            "opened_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "strategy": strategy,
            "market_id": str(market_id),
            "title": title,
            "side": side,
            "entry_ask": round(entry_ask, 4),
            "size_usd": round(size_usd, 2),
            "shares": shares,
            "status": "OPEN",
            "settled_at": None,
            "payout_usd": None,
            "pnl_usd": None,
            "mark_price": round(entry_ask, 4),
            "unrealized_pnl_usd": 0.0,
            "meta": meta,
        }
    )
    return True


def _build_consensus_set(smart_money: dict[str, Any] | None) -> set[tuple[str, str, str]]:
    out: set[tuple[str, str, str]] = set()
    if not smart_money:
        return out
    for c in smart_money.get("weather_consensus") or []:
        ev = str(c.get("event_title") or "").strip().lower()
        bk = str(c.get("bucket") or "").strip().lower()
        side = str(c.get("outcome") or "").strip().upper()
        if ev and side in ("YES", "NO"):
            out.add((ev, bk, side))
    return out


def _matches_consensus(
    cons_set: set[tuple[str, str, str]],
    ev_title: str,
    bucket: str,
    side: str,
) -> bool:
    """Strict event-title (including date!) + parsed numeric bucket bounds match."""
    ev_l = " ".join(ev_title.strip().lower().rstrip("?").split())
    bk_l = bucket.strip().lower()
    b_bounds = parse_bucket_bounds(bucket)
    for ce, cb, cs in cons_set:
        if cs != side:
            continue
        ce_norm = " ".join(ce.strip().lower().rstrip("?").split())
        if ce_norm != ev_l:
            continue
        if cb.strip().lower() == bk_l:
            return True
        c_bounds = parse_bucket_bounds(cb)
        if b_bounds is not None and c_bounds is not None and b_bounds == c_bounds:
            return True
    return False


def evaluate_v5_signals(
    b1: dict[str, Any],
    b1_low: dict[str, Any] | None,
    smart_money: dict[str, Any] | None,
    now_utc: dt.datetime,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Score live Tmax + Tmin candidates through v5's Smart-Money channels."""
    cons_set = _build_consensus_set(smart_money)
    nwp_window = now_utc.hour in NWP_RELEASE_UTC_HOURS
    city_tmax = {str(c.get("event_title") or ""): c for c in (b1.get("cities") or [])}
    city_tmin = {str(c.get("event_title") or ""): c for c in ((b1_low or {}).get("cities") or [])}

    approved: list[dict[str, Any]] = []
    vetoed: list[dict[str, Any]] = []

    # 1) Tmax candidates (BRYCE_SAFE_NO, ULTIMA_CENTER_YES, METAR_DET)
    for sig in b1.get("verified_signals") or []:
        title = str(sig.get("event_title") or "")
        if "highest temperature" not in title.lower() or "lowest" in title.lower():
            continue
        city = city_tmax.get(title) or {}
        is_det = sig.get("kind") in ("METAR_FINAL", "METAR_DEAD_BUCKET")
        ask = float(sig.get("clob_ask") or sig.get("ask") or 0.5)
        cal_prob = float(sig.get("cal_prob") or 0.0)
        depth = float(sig.get("clob_depth_usd") or 0.0)
        side = str(sig.get("side") or "NO").upper()
        icao_str = str(sig.get("icao") or "")
        unit = str(sig.get("unit") or "C")
        dress_sigma = float(sig.get("dress_sigma") or 2.0)
        has_nws = sig.get("nws_high") is not None
        nws_agrees = bool(sig.get("nws_agrees"))
        is_us = icao_str.startswith(("K", "PA", "PH")) or unit == "F"
        fee_rate = float(sig.get("fee_rate") if sig.get("fee_rate") is not None else 0.01)
        eff_ask = ask * (1.0 + max(0.0, fee_rate))

        # US NWS fail-closed hard veto
        if is_us and not is_det:
            if not has_nws or not nws_agrees:
                vetoed.append({"title": f"{title} [{sig.get('bucket')}]", "side": side, "ask": ask, "reason": "NWS缺失或反向否决"})
                continue

        hrs_to_peak, loc_hr = _hours_until_target_peak(city.get("target_date"), sig.get("local_time"))
        if is_det:
            p_blend = cal_prob
        elif has_nws and nws_agrees:
            p_blend = 0.78 * cal_prob + 0.22 * ask
        else:
            p_blend = 0.66 * cal_prob + 0.34 * ask
        v5_edge = p_blend - eff_ask

        channel = None
        if is_det and v5_edge >= 0.015 and depth >= 15.0:
            channel = "METAR_DET"
        elif (
            side == "NO"
            and 0.74 <= ask <= 0.93
            and p_blend >= 0.935
            and v5_edge >= 0.045
            and depth >= 20.0
            and (hrs_to_peak is None or hrs_to_peak <= 30.0)
            and not (sig.get("day_status") == "IN_PROGRESS" and loc_hr is not None and loc_hr >= 17)
        ):
            channel = "BRYCE_SAFE_NO"
        elif (
            side == "YES"
            and 0.15 <= ask <= 0.58
            and ((has_nws and nws_agrees) or dress_sigma <= (1.05 if unit == "C" else 1.85))
            and v5_edge >= 0.11
            and p_blend >= 0.30
            and depth >= 20.0
            and (hrs_to_peak is None or hrs_to_peak <= 26.0)
            and not (sig.get("day_status") == "IN_PROGRESS" and loc_hr is not None and loc_hr >= 16)
        ):
            channel = "ULTIMA_CENTER_YES"

        if not channel:
            vetoed.append(
                {
                    "title": f"{title} [{sig.get('bucket')}]",
                    "side": side,
                    "ask": ask,
                    "reason": f"未达v5三通道标准(融合{p_blend*100:.0f}%, 优势{v5_edge*100:.1f}%)",
                }
            )
            continue

        cons_match = _matches_consensus(cons_set, title, str(sig.get("bucket") or ""), side)
        raw_kelly = 100.0 * 0.20 * (v5_edge / max(0.08, 1.0 - eff_ask))
        size_usd = min(4.5, max(2.5, raw_kelly))
        if cons_match:
            size_usd = min(5.5, size_usd * 1.25)
        size_usd = round(size_usd, 2)
        grade = "A++" if cons_match else ("A+" if (channel in ("METAR_DET", "BRYCE_SAFE_NO") or (has_nws and nws_agrees)) else "A")

        reason_cn = (
            f"通道:{channel} | 等级{grade}{' (聪明钱共识加成)' if cons_match else ''} | "
            f"校准{cal_prob*100:.1f}%→融合{p_blend*100:.1f}% vs 含费{eff_ask*100:.1f}¢ → 优势+{v5_edge*100:.1f}%"
            f"{' | NWP发报窗' if nwp_window else ''}"
        )
        approved.append(
            {
                "channel": channel,
                "temp_mode": "HIGH",
                "v5_grade": grade,
                "consensus_match": cons_match,
                "nwp_window": nwp_window,
                "event_title": title,
                "market_id": str(sig["market_id"]),
                "token_id": str(sig.get("token_id") or ""),
                "yes_token_id": str(sig.get("yes_token_id") or ""),
                "no_token_id": str(sig.get("no_token_id") or ""),
                "bucket": sig.get("bucket"),
                "side": side,
                "icao": icao_str,
                "clob_ask": ask,
                "eff_ask": round(eff_ask, 4),
                "fee_rate": round(fee_rate, 4),
                "clob_depth_usd": depth,
                "cal_prob": round(cal_prob, 3),
                "p_blend": round(p_blend, 3),
                "v5_edge_pct": round(v5_edge * 100, 1),
                "size_usd": size_usd,
                "reason_cn": reason_cn,
            }
        )

    # 2) Tmin Blue-Ocean candidates (NOSTRADAMUS_TMIN)
    for sig in (b1_low or {}).get("verified_signals") or []:
        title = str(sig.get("event_title") or "")
        if "lowest temperature" not in title.lower():
            continue
        is_det = sig.get("kind") in ("METAR_FINAL", "METAR_DEAD_BUCKET")
        is_metar = bool(sig.get("is_metar_official"))
        days_ahead = int(sig.get("days_ahead") if sig.get("days_ahead") is not None else 2)
        if not is_metar:
            continue
        if not is_det and days_ahead > 1:
            continue
        if not is_det and sig.get("evening_drop_risk"):
            vetoed.append({"title": f"{title} [{sig.get('bucket')}]", "side": sig.get("side"), "ask": sig.get("clob_ask"), "reason": "最低温晚间冷锋二次探底风险"})
            continue

        ask = float(sig.get("clob_ask") or sig.get("ask") or 0.5)
        cal_prob = float(sig.get("cal_prob") or 0.0)
        depth = float(sig.get("clob_depth_usd") or 0.0)
        side = str(sig.get("side") or "NO").upper()
        fee_rate = float(sig.get("fee_rate") if sig.get("fee_rate") is not None else 0.01)
        eff_ask = ask * (1.0 + max(0.0, fee_rate))
        p_blend = cal_prob if is_det else (0.66 * cal_prob + 0.34 * ask)
        v5_edge = p_blend - eff_ask

        ok_no = side == "NO" and 0.60 <= ask <= 0.94 and p_blend >= 0.85 and v5_edge >= 0.06
        ok_yes = side == "YES" and 0.18 <= ask <= 0.65 and v5_edge >= 0.11
        ok_det = is_det and v5_edge >= 0.015
        if depth < 15.0 or not (ok_det or ok_no or ok_yes):
            continue

        cons_match = _matches_consensus(cons_set, title, str(sig.get("bucket") or ""), side)
        raw_kelly = 100.0 * 0.20 * (v5_edge / max(0.08, 1.0 - eff_ask))
        size_usd = round(min(5.0 if cons_match else 4.0, max(2.5, raw_kelly * (1.25 if cons_match else 1.0))), 2)
        grade = "A++" if cons_match else ("A+" if ok_det else "A")
        city = city_tmin.get(title) or {}
        reason_cn = (
            f"通道:NOSTRADAMUS_TMIN(最低温蓝海) | 等级{grade} | 实测低 {city.get('obs_min', '暂无')} | "
            f"EMOS融合{p_blend*100:.1f}% vs 含费{eff_ask*100:.1f}¢ → 优势+{v5_edge*100:.1f}%"
            f"{' | NWP发报窗' if nwp_window else ''}"
        )
        approved.append(
            {
                "channel": "METAR_DET" if ok_det else "NOSTRADAMUS_TMIN",
                "temp_mode": "LOW",
                "v5_grade": grade,
                "consensus_match": cons_match,
                "nwp_window": nwp_window,
                "event_title": title,
                "market_id": str(sig["market_id"]),
                "token_id": str(sig.get("token_id") or ""),
                "yes_token_id": str(sig.get("yes_token_id") or ""),
                "no_token_id": str(sig.get("no_token_id") or ""),
                "bucket": sig.get("bucket"),
                "side": side,
                "icao": str(sig.get("icao") or "N/A"),
                "clob_ask": ask,
                "eff_ask": round(eff_ask, 4),
                "fee_rate": round(fee_rate, 4),
                "clob_depth_usd": depth,
                "cal_prob": round(cal_prob, 3),
                "p_blend": round(p_blend, 3),
                "v5_edge_pct": round(v5_edge * 100, 1),
                "size_usd": size_usd,
                "reason_cn": reason_cn,
            }
        )

    grade_rank = {"A++": 0, "A+": 1, "A": 2}
    approved.sort(key=lambda x: (grade_rank.get(x["v5_grade"], 9), -x["v5_edge_pct"]))
    return approved, vetoed


def settle_v5_trades(rows: list[dict[str, Any]], now_utc: dt.datetime) -> tuple[int, int, int]:
    """Settle closed markets, execute cross-time Synthetic Locks (<=93¢), or fallback 95¢ TP.

    Returns (settled_now, locked_now, tp_now).
    """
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
            p_pred_raw = meta.get("p_pred")
            if p_pred_raw is None:
                p_pred_raw = meta.get("cal_prob")
            p_pred = float(p_pred_raw) if p_pred_raw is not None else float(r["entry_ask"])
            meta["brier_score"] = round((p_pred - outcome_y) ** 2, 4)
            meta["market_brier"] = round((float(r["entry_ask"]) - outcome_y) ** 2, 4)
            meta["exit_reason"] = "OFFICIAL_SETTLEMENT"
            settled_now += 1
            continue

        # Live mark-to-market
        mark = prices[0] if r["side"] == "YES" else prices[1]
        r["mark_price"] = round(mark, 4)
        r["unrealized_pnl_usd"] = round(r["shares"] * mark - r["size_usd"], 2)

        # Resolve YES/NO CLOB token IDs for opposite-side lock & TP checks
        tok_ids = parse_json_list(m.get("clobTokenIds"))
        yes_tok = str(meta.get("yes_token_id") or (tok_ids[0] if len(tok_ids) >= 2 else ""))
        no_tok = str(meta.get("no_token_id") or (tok_ids[1] if len(tok_ids) >= 2 else ""))
        my_tok = yes_tok if r["side"] == "YES" else no_tok
        opp_tok = no_tok if r["side"] == "YES" else yes_tok
        fee_rate = float(meta.get("fee_rate") if meta.get("fee_rate") is not None else 0.01)

        # Priority 1: hello.67 / OnlyLuckNoBrain Cross-Time Synthetic Lock (YES+NO <= 93¢ incl. fees)
        if opp_tok and float(r["entry_ask"]) <= 0.85:
            opp_book = fetch_clob_book(opp_tok)
            _, _, opp_ask, opp_depth = best_book_levels(opp_book)
            if opp_ask is not None and opp_ask > 0.005:
                opp_fee = estimate_taker_fee_rate(m, opp_ask)
                if opp_fee <= 0.0 and m.get("feesEnabled"):
                    opp_fee = 0.01
                needed_usd = r["shares"] * opp_ask * (1.0 + opp_fee)
                total_lock_cost = float(r["entry_ask"]) * (1.0 + fee_rate) + opp_ask * (1.0 + opp_fee)
                if opp_depth >= needed_usd and total_lock_cost <= 0.93:
                    opp_cost_usd = round(needed_usd, 2)
                    net_payout = round(r["shares"] * 1.0 - opp_cost_usd, 2)
                    locked_pnl = round(net_payout - r["size_usd"], 2)
                    if locked_pnl >= 0.15:
                        r["status"] = "WON"
                        r["settled_at"] = now_utc.isoformat()
                        r["payout_usd"] = net_payout
                        r["pnl_usd"] = locked_pnl
                        r["mark_price"] = round(1.0 - opp_ask, 4)
                        r["unrealized_pnl_usd"] = 0.0
                        meta["exit_reason"] = f"SYNTHETIC_LOCK_{int(round(total_lock_cost * 100))}c"
                        meta["opp_lock_ask"] = round(opp_ask, 4)
                        meta["opp_fee_rate"] = round(opp_fee, 4)
                        meta["lock_cost_cents"] = round(total_lock_cost * 100.0, 1)
                        locked_now += 1
                        continue

        # Priority 2: Real CLOB depth-verified 95¢ take-profit fallback
        cur_roi = (mark - float(r["entry_ask"])) / max(0.05, float(r["entry_ask"]))
        if mark >= 0.955 and cur_roi >= 0.18 and my_tok:
            my_book = fetch_clob_book(my_tok)
            best_bid, bid_depth, _, _ = best_book_levels(my_book)
            if best_bid is not None and best_bid >= 0.94 and bid_depth >= r["shares"] * best_bid:
                exit_px = best_bid * (1.0 - fee_rate)
                payout = round(r["shares"] * exit_px, 2)
                r["status"] = "WON"
                r["settled_at"] = now_utc.isoformat()
                r["payout_usd"] = payout
                r["pnl_usd"] = round(payout - r["size_usd"], 2)
                r["mark_price"] = round(best_bid, 4)
                r["unrealized_pnl_usd"] = 0.0
                meta["exit_reason"] = "TAKE_PROFIT_95c"
                meta["exit_bid"] = round(best_bid, 4)
                tp_now += 1

    return settled_now, locked_now, tp_now


def run_v5_challenger_cycle(
    b1: dict[str, Any],
    b1_low: dict[str, Any] | None,
    smart_money: dict[str, Any] | None,
    v3_total_equity: float,
    v4_total_equity: float,
    now_utc: dt.datetime,
    auto_trade: bool = True,
) -> dict[str, Any]:
    """Execute one isolated cycle of Challenger v5 on the exact same live market snapshot."""
    meta = _load_json(
        V5_META_PATH,
        {
            "version": "v5_scholar_fusion",
            "label": "学霸融合版 v5（最低温 + 纯NO + 低价YES + 微仓 + 跨时锁利）",
            "started_at": now_utc.isoformat(),
            "initial_bankroll_usd": INITIAL_BANKROLL_USD,
        },
    )
    _save_json(V5_META_PATH, meta)

    rows = load_v5_trades()
    approved, vetoed = evaluate_v5_signals(b1, b1_low, smart_money, now_utc)
    placed_now: list[dict[str, Any]] = []

    if auto_trade:
        open_rows = [r for r in rows if r.get("status") == "OPEN"]
        open_stake = sum(float(r.get("size_usd") or 0.0) for r in open_rows)
        realized_so_far = sum(float(r.get("pnl_usd") or 0.0) for r in rows if r.get("status") in ("WON", "LOST"))
        free_cash = INITIAL_BANKROLL_USD + realized_so_far - open_stake

        ev_stake: Counter[str] = Counter()
        ev_legs: Counter[str] = Counter()
        for r in open_rows:
            evk = str((r.get("meta") or {}).get("event_title") or "").lower()
            if evk:
                ev_stake[evk] += float(r.get("size_usd") or 0.0)
                ev_legs[evk] += 1

        added = 0
        for sig in approved:
            if added >= V5_MAX_NEW_PER_RUN:
                break
            evk = str(sig["event_title"] or "").lower()
            if ev_legs[evk] >= V5_MAX_LEGS_PER_EVENT:
                continue
            size = float(sig["size_usd"])
            if ev_stake[evk] + size > V5_EVENT_CAP:
                continue
            if open_stake + size > V5_POOL_CAP or free_cash < size:
                continue

            strat_name = f"V5_{sig['channel']}"
            ok = _record_v5_trade(
                rows,
                strategy=strat_name,
                market_id=sig["market_id"],
                title=f"{sig['event_title']} [{sig['bucket']}]",
                side=sig["side"],
                entry_ask=sig["clob_ask"],
                size_usd=size,
                meta={
                    "auto": True,
                    "channel": sig["channel"],
                    "temp_mode": sig["temp_mode"],
                    "event_title": sig["event_title"],
                    "yes_token_id": sig["yes_token_id"],
                    "no_token_id": sig["no_token_id"],
                    "fee_rate": sig["fee_rate"],
                    "grade": sig["v5_grade"],
                    "cal_prob": sig["cal_prob"],
                    "p_pred": sig["p_blend"],
                    "net_edge_pct": sig["v5_edge_pct"],
                    "nwp_window": sig["nwp_window"],
                    "consensus_match": sig["consensus_match"],
                    "reason_cn": sig["reason_cn"],
                },
            )
            if ok:
                open_stake += size
                free_cash -= size
                ev_stake[evk] += size
                ev_legs[evk] += 1
                added += 1
                placed_now.append(
                    {
                        "channel": sig["channel"],
                        "title": f"{sig['event_title']} [{sig['bucket']}]",
                        "side": sig["side"],
                        "ask": sig["clob_ask"],
                        "size": size,
                    }
                )

    settled_now, locked_now, tp_now = settle_v5_trades(rows, now_utc)
    save_v5_trades(rows)

    paper = summarize_trades(rows)
    v5_equity = round(float(paper["equity_usd"]), 2)
    v5_ret = round(((v5_equity - INITIAL_BANKROLL_USD) / INITIAL_BANKROLL_USD) * 100.0, 2)
    v4_ret = round(((v4_total_equity - INITIAL_BANKROLL_USD) / INITIAL_BANKROLL_USD) * 100.0, 2)
    v3_ret = round(((v3_total_equity - INITIAL_BANKROLL_USD) / INITIAL_BANKROLL_USD) * 100.0, 2)

    lock_total = sum(1 for r in rows if str((r.get("meta") or {}).get("exit_reason") or "").startswith("SYNTHETIC_LOCK_"))
    tp_total = sum(1 for r in rows if (r.get("meta") or {}).get("exit_reason") == "TAKE_PROFIT_95c")

    ch_agg: dict[str, dict[str, Any]] = {}
    for r in rows:
        ch = str((r.get("meta") or {}).get("channel") or "OTHER")
        rec = ch_agg.setdefault(ch, {"count": 0, "open": 0, "won": 0, "lost": 0, "pnl_usd": 0.0})
        rec["count"] += 1
        if r["status"] == "OPEN":
            rec["open"] += 1
            rec["pnl_usd"] += float(r.get("unrealized_pnl_usd") or 0.0)
        elif r["status"] == "WON":
            rec["won"] += 1
            rec["pnl_usd"] += float(r.get("pnl_usd") or 0.0)
        elif r["status"] == "LOST":
            rec["lost"] += 1
            rec["pnl_usd"] += float(r.get("pnl_usd") or 0.0)
    for rec in ch_agg.values():
        rec["pnl_usd"] = round(rec["pnl_usd"], 2)

    curve = _load_json(V5_EQUITY_PATH, [])
    curve.append(
        {
            "t": now_utc.isoformat(),
            "total_equity": v5_equity,
            "realized_pnl": round(float(paper["realized_pnl_usd"]), 2),
            "unrealized_pnl": round(float(paper["unrealized_pnl_usd"]), 2),
            "open_trades": int(paper["open_count"]),
            "won": int(paper["won_count"]),
            "lost": int(paper["lost_count"]),
            "lock_total": lock_total,
            "tp_total": tp_total,
        }
    )
    curve = curve[-500:]
    _save_json(V5_EQUITY_PATH, curve)

    comp = _load_json(V5_COMPARE_PATH, [])
    comp.append(
        {
            "t": now_utc.isoformat(),
            "v3_equity": round(v3_total_equity, 2),
            "v4_equity": round(v4_total_equity, 2),
            "v5_equity": v5_equity,
            "v3_ret_pct": v3_ret,
            "v4_ret_pct": v4_ret,
            "v5_ret_pct": v5_ret,
            "alpha_v5_vs_v3_pct": round(v5_ret - v3_ret, 2),
            "alpha_v5_vs_v4_pct": round(v5_ret - v4_ret, 2),
        }
    )
    comp = comp[-500:]
    _save_json(V5_COMPARE_PATH, comp)

    summary = {
        "v5_equity_usd": v5_equity,
        "v5_ret_pct": v5_ret,
        "v4_equity_usd": round(v4_total_equity, 2),
        "v4_ret_pct": v4_ret,
        "v3_equity_usd": round(v3_total_equity, 2),
        "v3_ret_pct": v3_ret,
        "alpha_v5_vs_v3_pct": round(v5_ret - v3_ret, 2),
        "alpha_v5_vs_v4_pct": round(v5_ret - v4_ret, 2),
        "settled_now": settled_now,
        "locked_now": locked_now,
        "tp_now": tp_now,
        "lock_total": lock_total,
        "tp_total": tp_total,
    }

    return {
        "meta": meta,
        "summary": summary,
        "paper": paper,
        "equity_curve": curve,
        "comparison_curve": comp,
        "approved": approved[:12],
        "vetoed": vetoed[:10],
        "placed_now": placed_now,
        "lock_total": lock_total,
        "tp_total": tp_total,
        "channel_breakdown": ch_agg,
    }
