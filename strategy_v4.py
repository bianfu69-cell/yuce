"""Challenger Engine v4 (Isolated A/B Shadow Strategy running parallel to frozen Champion v3).

Key v4 upgrades derived from 3-day v3 live trade attribution autopsy:
1. US NWS Hard Veto: Reject any US weather trade where official NWS disagrees.
2. Bayesian Market-Prior Blending: Shrink model probs toward market ask (0.78/0.22 US dual, 0.65/0.35 single-source).
3. Golden Entry Window & Strict YES Bar: Skip >28h premature entries, skip >=17:00 local forecast bets, strict YES (>=72% & >=14% edge).
4. Tiered Sizing + Split Pools + Zero A4 MM Drag: A+ up to $10, single-source A capped at $5; B1 pool <=$70, B3 pool <=$20, A4=$0.
5. Automated 95c Take-Profit Lock: Realize profits when mark >= 95c & ROI >= 20% using conservative exit bid (-1c spread) to free capital.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from paper_ledger import INITIAL_BANKROLL_USD, summarize_trades
from polymarket_api import best_book_levels, fetch_clob_book, fetch_market_by_id, parse_json_list, to_float

BASE_DIR = Path(__file__).resolve().parent
V4_DIR = BASE_DIR / "data" / "v4"
V4_META_PATH = V4_DIR / "meta.json"
V4_LEDGER_PATH = V4_DIR / "paper_trades.jsonl"
V4_EQUITY_PATH = V4_DIR / "equity_curve.json"
V4_COMPARE_PATH = V4_DIR / "comparison_curve.json"

V4_B1_POOL_CAP = 70.0
V4_B3_POOL_CAP = 20.0
V4_MAX_NEW_B1_PER_RUN = 2
V4_MAX_NEW_B3_PER_RUN = 1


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


def load_v4_trades() -> list[dict[str, Any]]:
    if not V4_LEDGER_PATH.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in V4_LEDGER_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


def save_v4_trades(rows: list[dict[str, Any]]) -> None:
    V4_DIR.mkdir(parents=True, exist_ok=True)
    with V4_LEDGER_PATH.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _record_v4_trade(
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
        if r.get("status") == "OPEN" and r.get("market_id") == str(market_id) and r.get("side") == side:
            return False
    shares = round(size_usd / entry_ask, 4) if entry_ask > 0 else 0.0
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


def _hours_until_target_peak(target_date_str: str | None, local_time_str: str | None) -> tuple[float | None, int | None]:
    """Compute approximate hours from station local_time ('MM-DD HH:MM') to target_date 15:00 local peak."""
    if not target_date_str or not local_time_str:
        return None, None
    try:
        target_d = dt.date.fromisoformat(target_date_str)
        parts = local_time_str.strip().split()
        mm, dd = map(int, parts[0].split("-"))
        hh, mi = map(int, parts[1].split(":"))
        loc_year = target_d.year
        if target_d.month == 1 and mm == 12:
            loc_year -= 1
        elif target_d.month == 12 and mm == 1:
            loc_year += 1
        loc_dt = dt.datetime(loc_year, mm, dd, hh, mi)
        peak_dt = dt.datetime(target_d.year, target_d.month, target_d.day, 15, 0)
        return round((peak_dt - loc_dt).total_seconds() / 3600.0, 1), hh
    except Exception:
        return None, None


def evaluate_b1_v4_signals(b1: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Filter & re-score live B1 signals through v4's 5 rules. Returns (approved, vetoed)."""
    city_by_title = {str(c.get("event_title") or ""): c for c in (b1.get("cities") or [])}
    approved: list[dict[str, Any]] = []
    vetoed: list[dict[str, Any]] = []

    for sig in b1.get("verified_signals") or []:
        if not sig.get("is_city_top_pick"):
            continue
        title = str(sig.get("event_title") or "")
        if "highest temperature" not in title.lower() or "lowest" in title.lower():
            continue

        city = city_by_title.get(title) or {}
        is_det = sig.get("kind") in ("METAR_FINAL", "METAR_DEAD_BUCKET")
        ask = float(sig.get("clob_ask") or sig.get("ask") or 0.5)
        cal_prob = float(sig.get("cal_prob") or 0.0)
        depth = float(sig.get("clob_depth_usd") or 0.0)
        has_nws = sig.get("nws_high") is not None
        nws_agrees = bool(sig.get("nws_agrees"))
        side = str(sig.get("side") or "NO").upper()
        icao_str = str(sig.get("icao") or "")
        is_us_station = icao_str.startswith(("K", "PA", "PH")) or str(sig.get("unit") or "") == "F"
        fee_rate = float(sig.get("fee_rate") if sig.get("fee_rate") is not None else 0.01)
        eff_ask = ask * (1.0 + max(0.0, fee_rate))

        # Rule 1: US NWS Fail-Closed Hard Veto (block both disagreement AND missing evening/500 NWS!)
        if is_us_station and not is_det:
            if not has_nws:
                vetoed.append({"title": f"{title} [{sig.get('bucket')}]", "side": side, "ask": ask, "reason": "美站NWS官方预报缺失(防傍晚空值漏放)"})
                continue
            if not nws_agrees:
                vetoed.append({"title": f"{title} [{sig.get('bucket')}]", "side": side, "ask": ask, "reason": "美站NWS官方预报反向否决"})
                continue

        # Rule 2: Golden Entry Window
        hrs_to_peak, loc_hr = _hours_until_target_peak(city.get("target_date"), sig.get("local_time"))
        if not is_det:
            if hrs_to_peak is not None and hrs_to_peak > 28.0:
                vetoed.append({"title": f"{title} [{sig.get('bucket')}]", "side": side, "ask": ask, "reason": f"入场过早(>28h)"})
                continue
            if sig.get("day_status") == "IN_PROGRESS" and loc_hr is not None and loc_hr >= 17:
                vetoed.append({"title": f"{title} [{sig.get('bucket')}]", "side": side, "ask": ask, "reason": "当地已傍晚(>=17点)禁预报逆势"})
                continue

        # Rule 3: Bayesian Market-Prior Blending (anti-microclimate overconfidence)
        if is_det:
            p_blend = cal_prob
            v4_grade = "A+"
        elif has_nws and nws_agrees:
            p_blend = 0.78 * cal_prob + 0.22 * ask
            v4_grade = "A+"
        else:
            p_blend = 0.65 * cal_prob + 0.35 * ask
            v4_grade = "A"

        v4_edge = p_blend - eff_ask
        min_edge = 0.015 if is_det else 0.08
        if v4_edge < min_edge:
            vetoed.append({"title": f"{title} [{sig.get('bucket')}]", "side": side, "ask": ask, "reason": f"含费贝叶斯融合后优势仅{v4_edge*100:.1f}% (<8%)"})
            continue

        # Rule 4: Strict single-bucket YES bar
        if side == "YES" and not is_det and (p_blend < 0.72 or v4_edge < 0.14):
            vetoed.append({"title": f"{title} [{sig.get('bucket')}]", "side": side, "ask": ask, "reason": f"单档YES门槛不足(融合{p_blend*100:.0f}%, 优势{v4_edge*100:.1f}%)"})
            continue

        if depth < 20.0:
            vetoed.append({"title": f"{title} [{sig.get('bucket')}]", "side": side, "ask": ask, "reason": f"盘口深度不足(${depth:.0f})"})
            continue

        # Rule 5: Tiered Quarter-Kelly Sizing (A+ up to $10, single-source A capped at $5)
        raw_kelly = 100.0 * 0.25 * (v4_edge / max(0.10, 1.0 - eff_ask))
        if v4_grade == "A+":
            size_usd = round(min(10.0, max(4.0, raw_kelly)), 2)
        else:
            size_usd = round(min(5.0, max(2.5, raw_kelly * 0.7)), 2)

        nws_lbl = f"{sig.get('nws_high')}°{sig.get('unit')}({'同向' if nws_agrees else '反向'})" if has_nws else "无"
        reason_cn = (
            f"等级{v4_grade} | 实测高 {sig.get('obs_max', '暂无')} | 偏差 {float(sig.get('station_bias') or 0):+.2f}° | "
            f"校准{cal_prob*100:.1f}%→贝叶斯融合{p_blend*100:.1f}% | NWS:{nws_lbl} | "
            f"含费价{eff_ask*100:.1f}¢(费{fee_rate*100:.1f}%) → 净优势+{v4_edge*100:.1f}%"
        )

        approved.append(
            {
                "v4_grade": v4_grade,
                "kind": sig.get("kind"),
                "event_title": title,
                "market_id": str(sig["market_id"]),
                "token_id": str(sig.get("token_id") or ""),
                "bucket": sig.get("bucket"),
                "side": side,
                "icao": icao_str,
                "clob_ask": ask,
                "eff_ask": round(eff_ask, 4),
                "fee_rate": round(fee_rate, 4),
                "clob_depth_usd": depth,
                "cal_prob": round(cal_prob, 3),
                "p_blend": round(p_blend, 3),
                "v4_edge_pct": round(v4_edge * 100, 1),
                "size_usd": size_usd,
                "station_bias": sig.get("station_bias"),
                "dress_sigma": sig.get("dress_sigma"),
                "nws_high": sig.get("nws_high"),
                "hours_to_peak": hrs_to_peak,
                "reason_cn": reason_cn,
            }
        )

    approved.sort(key=lambda x: (0 if x["v4_grade"] == "A+" else 1, -x["v4_edge_pct"]))
    return approved, vetoed


def settle_v4_trades(rows: list[dict[str, Any]], now_utc: dt.datetime) -> tuple[int, int]:
    """Settle closed markets AND execute automated 95c Take-Profit lock with conservative exit spread."""
    settled_now = 0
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

        is_resolved = bool(m.get("closed")) and (
            (prices[0] >= 0.99 and prices[1] <= 0.01) or (prices[1] >= 0.99 and prices[0] <= 0.01)
        )
        if is_resolved:
            won = (r["side"] == "YES" and prices[0] >= 0.99) or (r["side"] == "NO" and prices[1] >= 0.99)
            payout = round(r["shares"] * 1.0, 2) if won else 0.0
            r["status"] = "WON" if won else "LOST"
            r["settled_at"] = now_utc.isoformat()
            r["payout_usd"] = payout
            r["pnl_usd"] = round(payout - r["size_usd"], 2)
            r["mark_price"] = 1.0 if won else 0.0
            r["unrealized_pnl_usd"] = 0.0
            r.setdefault("meta", {})["exit_reason"] = "OFFICIAL_RESOLUTION"
            settled_now += 1
            continue

        cur_p = prices[0] if r["side"] == "YES" else prices[1]
        r["mark_price"] = round(cur_p, 4)
        u_pnl = round(r["shares"] * cur_p - r["size_usd"], 2)
        r["unrealized_pnl_usd"] = u_pnl

        # Rule 5: Automated 95c Take-Profit Lock — STRICTLY require real executable bid >= 0.94!
        roi_pct = (u_pnl / r["size_usd"]) if r["size_usd"] > 0 else 0.0
        if cur_p >= 0.95 and roi_pct >= 0.20:
            exit_p: float | None = None
            tok = str((r.get("meta") or {}).get("token_id") or "")
            if tok:
                book = fetch_clob_book(tok)
                book_bid, bid_usd, _, _ = best_book_levels(book)
                if book_bid is not None and book_bid >= 0.94 and bid_usd >= (r["shares"] * book_bid * 0.5):
                    exit_p = round(min(0.99, book_bid), 4)
            else:
                # Legacy trades without token_id: require Gamma executable bid >= 0.94 (never fabricate a fill!)
                yes_bid = to_float(m.get("bestBid"))
                yes_ask = to_float(m.get("bestAsk"))
                gamma_exit = yes_bid if r["side"] == "YES" else (1.0 - yes_ask if yes_ask is not None else None)
                if gamma_exit is not None and gamma_exit >= 0.94:
                    exit_p = round(min(0.99, gamma_exit), 4)

            if exit_p is not None:
                payout = round(r["shares"] * exit_p, 2)
                r["status"] = "WON"
                r["settled_at"] = now_utc.isoformat()
                r["payout_usd"] = payout
                r["pnl_usd"] = round(payout - r["size_usd"], 2)
                r["mark_price"] = exit_p
                r["unrealized_pnl_usd"] = 0.0
                r.setdefault("meta", {})["exit_reason"] = f"TAKE_PROFIT_{int(exit_p*100)}C"
                settled_now += 1
                tp_now += 1

    return settled_now, tp_now


def run_v4_challenger_cycle(
    b1: dict[str, Any],
    b3: dict[str, Any],
    v3_total_equity: float,
    now_utc: dt.datetime,
    auto_trade: bool = True,
) -> dict[str, Any]:
    """Advance isolated v4 Challenger on the exact same live market tick as Champion v3."""
    V4_DIR.mkdir(parents=True, exist_ok=True)
    meta = _load_json(V4_META_PATH, None)
    if not meta:
        meta = {
            "version": "v4.0-challenger",
            "started_at": now_utc.isoformat(),
            "initial_bankroll_usd": INITIAL_BANKROLL_USD,
            "v3_anchor_equity_usd": round(v3_total_equity, 2),
        }
        _save_json(V4_META_PATH, meta)

    rows = load_v4_trades()
    approved_b1, vetoed_b1 = evaluate_b1_v4_signals(b1)
    placed_now: list[dict[str, Any]] = []

    if auto_trade:
        open_rows = [r for r in rows if r.get("status") == "OPEN"]
        b1_open_usd = sum(float(r.get("size_usd") or 0.0) for r in open_rows if str(r.get("strategy", "")).startswith("B1_"))
        b3_open_usd = sum(float(r.get("size_usd") or 0.0) for r in open_rows if str(r.get("strategy", "")).startswith("B3_"))
        v4_realized = sum(float(r.get("pnl_usd") or 0.0) for r in rows if r.get("status") != "OPEN")
        v4_cash_free = INITIAL_BANKROLL_USD + v4_realized - (b1_open_usd + b3_open_usd)
        # Track ALL ever-traded events (including TP'd/closed) so v4 NEVER re-enters after taking profit!
        traded_events = {str((r.get("meta") or {}).get("event_title") or "").lower() for r in rows if (r.get("meta") or {}).get("event_title")}

        # 1) B1 v4 approved entries (split B1 pool <= $70 + free cash check)
        b1_added = 0
        for s in approved_b1:
            if b1_added >= V4_MAX_NEW_B1_PER_RUN:
                break
            ev_key = s["event_title"].lower()
            if ev_key in traded_events:
                continue
            if b1_open_usd + s["size_usd"] > V4_B1_POOL_CAP or s["size_usd"] > v4_cash_free:
                continue
            ok = _record_v4_trade(
                rows,
                strategy="B1_WEATHER_V4",
                market_id=s["market_id"],
                title=f"{s['event_title']} [{s['bucket']}]",
                side=s["side"],
                entry_ask=s["eff_ask"],
                size_usd=s["size_usd"],
                meta={
                    "auto": True,
                    "version": "v4",
                    "event_title": s["event_title"],
                    "token_id": s.get("token_id", ""),
                    "raw_ask": s["clob_ask"],
                    "fee_pct": round(s.get("fee_rate", 0.01) * 100, 2),
                    "grade": s["v4_grade"],
                    "cal_prob": s["cal_prob"],
                    "p_blend": s["p_blend"],
                    "net_edge_pct": s["v4_edge_pct"],
                    "station_bias": s["station_bias"],
                    "dress_sigma": s["dress_sigma"],
                    "reason_cn": s["reason_cn"],
                },
            )
            if ok:
                b1_open_usd += s["size_usd"]
                v4_cash_free -= s["size_usd"]
                traded_events.add(ev_key)
                b1_added += 1
                placed_now.append({"strategy": "B1_WEATHER_V4", "title": f"{s['event_title']} [{s['bucket']}]", "side": s["side"], "ask": s["eff_ask"], "size": s["size_usd"]})

        # 2) B3 Ornn quant entries (split B3 pool <= $20 + free cash check)
        b3_added = 0
        for q in b3.get("quant_signals") or []:
            if b3_added >= V4_MAX_NEW_B3_PER_RUN:
                break
            if float(q.get("net_edge_pct", 0)) < 10.0 or float(q.get("clob_depth_usd", 0)) < 25.0:
                continue
            ev_key = str(q.get("event_title") or "").lower()
            if ev_key in traded_events:
                continue
            size = min(5.0, float(q.get("kelly_usd") or 4.0))
            if b3_open_usd + size > V4_B3_POOL_CAP or size > v4_cash_free:
                continue
            ask = float(q.get("clob_ask") or q.get("ask") or 0.5)
            reason_b3 = f"Ornn算力指数 {q.get('spot_info','')} | 保守胜率{float(q.get('model_prob',0))*100:.1f}% vs 卖价{ask*100:.1f}¢ → 净优势+{q.get('net_edge_pct')}%"
            ok = _record_v4_trade(
                rows,
                strategy="B3_ORNN_V4",
                market_id=str(q["market_id"]),
                title=f"{q['event_title']} [{q['label']}]",
                side=str(q["side"]),
                entry_ask=ask,
                size_usd=size,
                meta={
                    "auto": True,
                    "version": "v4",
                    "event_title": q["event_title"],
                    "token_id": str(q.get("token_id") or ""),
                    "model_prob": q["model_prob"],
                    "net_edge_pct": q["net_edge_pct"],
                    "spot_info": q["spot_info"],
                    "reason_cn": reason_b3,
                },
            )
            if ok:
                b3_open_usd += size
                v4_cash_free -= size
                traded_events.add(ev_key)
                b3_added += 1
                placed_now.append({"strategy": "B3_ORNN_V4", "title": f"{q['event_title']} [{q['label']}]", "side": q["side"], "ask": ask, "size": size})

    settled_now, tp_now = settle_v4_trades(rows, now_utc)
    save_v4_trades(rows)
    paper_v4 = summarize_trades(rows)
    paper_v4["settled_now"] = settled_now
    paper_v4["tp_now"] = tp_now

    b1_pnl = 0.0
    b3_pnl = 0.0
    for st, agg in (paper_v4.get("by_strategy") or {}).items():
        p = float(agg.get("realized_pnl", 0.0)) + float(agg.get("unrealized_pnl", 0.0))
        if st.startswith("B1_"):
            b1_pnl += p
        elif st.startswith("B3_"):
            b3_pnl += p
    v4_equity = round(float(paper_v4.get("equity_usd") or INITIAL_BANKROLL_USD), 2)
    tp_total = sum(1 for r in rows if str((r.get("meta") or {}).get("exit_reason") or "").startswith("TAKE_PROFIT_"))

    curve_v4 = _load_json(V4_EQUITY_PATH, [])
    curve_v4.append(
        {
            "t": now_utc.isoformat(),
            "total_equity": v4_equity,
            "b1_pnl": round(b1_pnl, 2),
            "b3_pnl": round(b3_pnl, 2),
            "a4_pnl": 0.0,
            "open_trades": int(paper_v4.get("open_count", 0)),
            "won": int(paper_v4.get("won_count", 0)),
            "lost": int(paper_v4.get("lost_count", 0)),
        }
    )
    curve_v4 = curve_v4[-500:]
    _save_json(V4_EQUITY_PATH, curve_v4)

    v3_anchor = float(meta.get("v3_anchor_equity_usd") or v3_total_equity or 100.0)
    v3_synced_pct = round(((v3_total_equity - v3_anchor) / max(1.0, v3_anchor)) * 100.0, 2)
    v4_pct = round(((v4_equity - INITIAL_BANKROLL_USD) / INITIAL_BANKROLL_USD) * 100.0, 2)
    alpha_pct = round(v4_pct - v3_synced_pct, 2)

    comp_curve = _load_json(V4_COMPARE_PATH, [])
    comp_curve.append(
        {
            "t": now_utc.isoformat(),
            "v3_equity": round(v3_total_equity, 2),
            "v4_equity": v4_equity,
            "v3_synced_pct": v3_synced_pct,
            "v4_pct": v4_pct,
            "alpha_pct": alpha_pct,
        }
    )
    comp_curve = comp_curve[-500:]
    _save_json(V4_COMPARE_PATH, comp_curve)

    return {
        "meta": meta,
        "paper": paper_v4,
        "equity_curve": curve_v4,
        "comparison_curve": comp_curve,
        "approved_b1": approved_b1,
        "vetoed_b1": vetoed_b1[:12],
        "placed_now": placed_now,
        "tp_total": tp_total,
        "summary": {
            "v4_equity_usd": v4_equity,
            "v4_return_pct": v4_pct,
            "v3_anchor_equity_usd": round(v3_anchor, 2),
            "v3_current_equity_usd": round(v3_total_equity, 2),
            "v3_synced_return_pct": v3_synced_pct,
            "alpha_v4_vs_v3_pct": alpha_pct,
            "b1_pnl": round(b1_pnl, 2),
            "b3_pnl": round(b3_pnl, 2),
            "tp_total": tp_total,
        },
    }
