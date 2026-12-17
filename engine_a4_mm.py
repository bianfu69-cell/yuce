"""A4 Engine v3: Wide-Spread Cold-Market Maker Radar + Autonomous Avellaneda-Stoikov Paper-MM Simulator."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from polymarket_api import (
    fetch_books_parallel,
    fetch_events,
    fetch_market_by_id,
    parse_json_list,
    to_float,
)
from scanner_a_structural import market_yes_no_quotes

DATA_DIR = Path(__file__).resolve().parent / "data"
MM_WATCH_PATH = DATA_DIR / "mm_watch.json"
MM_SIM_PATH = DATA_DIR / "mm_sim.json"


def _top_levels(book: dict[str, Any] | None, depth: int = 5) -> tuple[list[dict[str, float]], list[dict[str, float]]]:
    if not book:
        return [], []
    bids = []
    for lvl in book.get("bids", []):
        p = to_float(lvl.get("price"))
        s = to_float(lvl.get("size"), 0.0) or 0.0
        if p is not None and s > 0:
            bids.append({"price": round(p, 4), "size": round(s, 1), "usd": round(p * s, 1)})
    bids.sort(key=lambda x: x["price"], reverse=True)

    asks = []
    for lvl in book.get("asks", []):
        p = to_float(lvl.get("price"))
        s = to_float(lvl.get("size"), 0.0) or 0.0
        if p is not None and s > 0:
            asks.append({"price": round(p, 4), "size": round(s, 1), "usd": round(p * s, 1)})
    asks.sort(key=lambda x: x["price"])
    return bids[:depth], asks[:depth]


def load_mm_watchlist() -> list[dict[str, Any]]:
    if not MM_WATCH_PATH.exists():
        return []
    try:
        return json.loads(MM_WATCH_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def toggle_mm_watchlist(item: dict[str, Any]) -> list[dict[str, Any]]:
    rows = load_mm_watchlist()
    mid = str(item.get("market_id"))
    if any(str(r.get("market_id")) == mid for r in rows):
        rows = [r for r in rows if str(r.get("market_id")) != mid]
    else:
        rows.append(
            {
                "added_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "market_id": mid,
                "event_title": item.get("event_title", ""),
                "question": item.get("question", ""),
                "entry_mid": item.get("yes_mid"),
                "quote_bid": item.get("suggested_bid"),
                "quote_ask": item.get("suggested_ask"),
                "allocated_usd": float(item.get("allocated_usd", 50.0)),
            }
        )
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MM_WATCH_PATH.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    return rows


def load_mm_sim() -> dict[str, Any]:
    if not MM_SIM_PATH.exists():
        return {
            "active_slots": {},
            "realized_pnl_usd": 0.0,
            "unrealized_pnl_usd": 0.0,
            "est_rewards_usd": 0.0,
            "total_fills": 0,
            "kill_saves": 0,
            "events": [],
        }
    try:
        return json.loads(MM_SIM_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {
            "active_slots": {},
            "realized_pnl_usd": 0.0,
            "unrealized_pnl_usd": 0.0,
            "est_rewards_usd": 0.0,
            "total_fills": 0,
            "kill_saves": 0,
            "events": [],
        }


def save_mm_sim(sim: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MM_SIM_PATH.write_text(json.dumps(sim, indent=2, ensure_ascii=False), encoding="utf-8")


def step_paper_mm_sim(markets_out: list[dict[str, Any]], now_utc: dt.datetime) -> dict[str, Any]:
    """Advance autonomous Paper-MM simulator by one cycle with Avellaneda-Stoikov skew & kill-switch flatten."""
    sim = load_mm_sim()
    slots: dict[str, dict[str, Any]] = sim.setdefault("active_slots", {})
    events_log: list[dict[str, Any]] = sim.setdefault("events", [])
    by_mid = {str(m["market_id"]): m for m in markets_out}
    clip_shares = 10.0
    max_inv_shares = 30.0

    # 1) Update existing active slots (fills, inventory skew, kill-switch flatten)
    to_remove: list[str] = []
    for mid, slot in list(slots.items()):
        live = by_mid.get(mid)
        if not live:
            # Check Gamma API if closed/resolved
            raw = fetch_market_by_id(mid)
            if raw and raw.get("closed"):
                prices = [to_float(x) for x in parse_json_list(raw.get("outcomePrices"))]
                if len(prices) == 2 and prices[0] is not None and (prices[0] >= 0.99 or prices[0] <= 0.01):
                    settle_p = 1.0 if prices[0] >= 0.99 else 0.0
                    inv = float(slot.get("inv_shares", 0.0))
                    avg_cost = float(slot.get("avg_cost", 0.0))
                    if inv > 0:
                        pnl = round(inv * (settle_p - avg_cost), 2)
                        sim["realized_pnl_usd"] = round(sim["realized_pnl_usd"] + pnl, 2)
                        events_log.append({"t": now_utc.isoformat(), "type": "SETTLED", "question": slot["question"][:45], "pnl": pnl})
                    to_remove.append(mid)
            continue

        best_bid = float(live["best_bid"])
        best_ask = float(live["best_ask"])
        last_p = to_float(live.get("last_trade_price"))
        my_bid = float(slot["my_bid"])
        my_ask = float(slot["my_ask"])
        inv = float(slot.get("inv_shares", 0.0))
        avg_cost = float(slot.get("avg_cost", 0.0))

        # Kill-Switch enforcement: flatten inventory at best_bid & cancel resting quotes
        if live["kill_status"] == "KILL_SWITCH":
            pnl = 0.0
            if inv > 0:
                pnl = round(inv * (best_bid - avg_cost), 2)
                sim["realized_pnl_usd"] = round(sim["realized_pnl_usd"] + pnl, 2)
            sim["kill_saves"] = int(sim.get("kill_saves", 0)) + 1
            events_log.append(
                {
                    "t": now_utc.isoformat(),
                    "type": "KILL_FLATTEN",
                    "question": slot["question"][:45],
                    "detail": f"触发熔断强平 {inv:.0f} 股 @ {best_bid:.3f}",
                    "pnl": pnl,
                }
            )
            to_remove.append(mid)
            continue

        # Simulate passive Maker Buy Fill if market ask dipped to/through my_bid or last trade hit my_bid
        if inv + clip_shares <= max_inv_shares and (best_ask <= my_bid or (last_p is not None and last_p <= my_bid)):
            new_inv = inv + clip_shares
            avg_cost = (inv * avg_cost + clip_shares * my_bid) / new_inv
            inv = new_inv
            sim["total_fills"] = int(sim.get("total_fills", 0)) + 1
            events_log.append(
                {"t": now_utc.isoformat(), "type": "MAKER_BUY", "question": slot["question"][:45], "detail": f"买单成交 {clip_shares:.0f} 股 @ {my_bid:.3f}", "pnl": 0.0}
            )

        # Simulate passive Maker Sell Fill if holding inventory & market bid rose to/through my_ask
        if inv >= clip_shares and (best_bid >= my_ask or (last_p is not None and last_p >= my_ask)):
            pnl = round(clip_shares * (my_ask - avg_cost), 2)
            inv -= clip_shares
            if inv <= 0:
                avg_cost = 0.0
            sim["realized_pnl_usd"] = round(sim["realized_pnl_usd"] + pnl, 2)
            sim["total_fills"] = int(sim.get("total_fills", 0)) + 1
            events_log.append(
                {"t": now_utc.isoformat(), "type": "MAKER_SELL", "question": slot["question"][:45], "detail": f"卖单成交 {clip_shares:.0f} 股 @ {my_ask:.3f}", "pnl": pnl}
            )

        # Accrue tiny estimated liquidity reward if SAFE_MM and market has active rewards
        if live["kill_status"] == "SAFE_MM" and live.get("rewards_max_spread", 0) > 0:
            sim["est_rewards_usd"] = round(float(sim.get("est_rewards_usd", 0.0)) + 0.01, 2)

        # Avellaneda-Stoikov Inventory Skew: lower quotes when holding inventory to shed risk
        inv_ratio = inv / max_inv_shares
        skew = round(0.02 * inv_ratio, 4)
        new_bid = round(max(0.02, min(best_bid + 0.01, live["yes_mid"] - 0.01) - skew), 4)
        new_ask = round(min(0.98, max(best_ask - 0.01, live["yes_mid"] + 0.01) - skew), 4)
        if new_ask <= new_bid:
            new_ask = round(min(0.98, new_bid + 0.02), 4)

        slot["inv_shares"] = round(inv, 2)
        slot["avg_cost"] = round(avg_cost, 4)
        slot["my_bid"] = new_bid
        slot["my_ask"] = new_ask
        slot["live_mid"] = live["yes_mid"]
        slot["unrealized_pnl"] = round(inv * (live["yes_mid"] - avg_cost), 2) if inv > 0 else 0.0
        slot["live_status"] = live["kill_status"]
        slot["updated_at"] = now_utc.isoformat()

    for mid in to_remove:
        slots.pop(mid, None)

    # 2) Auto-open new SAFE_MM slots up to 3 concurrent markets
    for m in markets_out:
        if len(slots) >= 3:
            break
        mid = str(m["market_id"])
        if mid in slots or m["kill_status"] != "SAFE_MM" or m["spread_cents"] < 3.0:
            continue
        slots[mid] = {
            "opened_at": now_utc.isoformat(),
            "updated_at": now_utc.isoformat(),
            "market_id": mid,
            "question": m["question"],
            "inv_shares": 0.0,
            "avg_cost": 0.0,
            "my_bid": m["suggested_bid"],
            "my_ask": m["suggested_ask"],
            "live_mid": m["yes_mid"],
            "unrealized_pnl": 0.0,
            "live_status": m["kill_status"],
        }
        events_log.append(
            {
                "t": now_utc.isoformat(),
                "type": "MM_START",
                "question": m["question"][:45],
                "detail": f"启动双边挂单 {m['suggested_bid']:.3f}/{m['suggested_ask']:.3f} (点差 {m['spread_cents']}¢)",
                "pnl": 0.0,
            }
        )

    sim["unrealized_pnl_usd"] = round(sum(float(s.get("unrealized_pnl", 0.0)) for s in slots.values()), 2)
    sim["events"] = events_log[-40:]
    save_mm_sim(sim)
    return sim


def run_a4_mm_engine(top_n: int = 16, step_sim: bool = False) -> dict[str, Any]:
    now_utc = dt.datetime.now(dt.timezone.utc)
    events: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tag in ("weather", "tech", "ai", "finance", "politics", "geopolitics", "economics"):
        try:
            for ev in fetch_events(limit=25, pages=1, tag_slug=tag, order="volume24hr", ascending=False):
                eid = str(ev.get("id"))
                if eid not in seen:
                    seen.add(eid)
                    events.append(ev)
        except Exception:
            continue

    candidates: list[dict[str, Any]] = []
    for ev in events:
        for m in ev.get("markets") or []:
            if m.get("sportsMarketType") or m.get("gameStartTime"):
                continue
            q = market_yes_no_quotes(m)
            if not q or q["yes_bid"] is None or q["yes_ask"] is None:
                continue
            if q["yes_mid"] is None or not (0.10 <= q["yes_mid"] <= 0.90):
                continue
            spread = round(q["yes_ask"] - q["yes_bid"], 4)
            rw_max_spread = to_float(m.get("rewardsMaxSpread"), 0.0) or 0.0
            rw_min_size = to_float(m.get("rewardsMinSize"), 0.0) or 0.0
            if spread < 0.02 or q["volume24hr"] < 2000:
                continue
            hours_left = ((q["end_date"] - now_utc).total_seconds() / 3600.0) if q["end_date"] else 999.0
            if hours_left < 2.0:
                continue

            score = (1.5 if rw_max_spread > 0 else 1.0) * (spread * 100.0) * (min(q["volume24hr"], 100000.0) ** 0.35)
            candidates.append(
                {
                    "score": score,
                    "event_title": ev.get("title") or "",
                    "q": q,
                    "raw": m,
                    "spread": spread,
                    "rw_max_spread": rw_max_spread,
                    "rw_min_size": rw_min_size,
                    "hours_left": round(hours_left, 1),
                }
            )

    candidates.sort(key=lambda c: c["score"], reverse=True)
    top_slice = candidates[:top_n]
    books = fetch_books_parallel([c["q"]["yes_token"] for c in top_slice])

    markets_out: list[dict[str, Any]] = []
    safe_count = 0
    caution_count = 0
    kill_count = 0

    for c in top_slice:
        q = c["q"]
        m = c["raw"]
        bids, asks = _top_levels(books.get(q["yes_token"]), depth=5)
        if not bids or not asks:
            continue
        best_bid = bids[0]["price"]
        best_ask = asks[0]["price"]
        spread = round(best_ask - best_bid, 4)
        if spread < 0.015:
            continue

        bid_depth_usd = round(sum(x["usd"] for x in bids), 1)
        ask_depth_usd = round(sum(x["usd"] for x in asks), 1)
        total_depth = max(1.0, bid_depth_usd + ask_depth_usd)
        imbalance_pct = round(((bid_depth_usd - ask_depth_usd) / total_depth) * 100.0, 1)

        tick = to_float(m.get("orderPriceMinTickSize"), 0.01) or 0.01
        mid = round((best_bid + best_ask) / 2.0, 4)
        s_bid = round(min(mid - tick, best_bid + tick), 4)
        s_ask = round(max(mid + tick, best_ask - tick), 4)
        capture_cents = round(max(0.0, (s_ask - s_bid) * 100.0), 1)

        move_1h = round((to_float(m.get("oneHourPriceChange"), 0.0) or 0.0) * 100.0, 1)
        move_24h = round((to_float(m.get("oneDayPriceChange"), 0.0) or 0.0) * 100.0, 1)
        hours_left = c["hours_left"]

        triggers: list[dict[str, str]] = []
        status = "SAFE_MM"
        if abs(move_1h) >= 5.0:
            triggers.append({"rule": "1h剧烈波动熔断", "level": "KILL", "detail": f"1h 波动 {move_1h:+.1f}% (≥5% 触发撤单)"})
            status = "KILL_SWITCH"
        if hours_left <= 12.0:
            triggers.append({"rule": "临近结算熔断", "level": "KILL", "detail": f"剩余 {hours_left}h (≤12h 禁止双边挂单)"})
            status = "KILL_SWITCH"
        if abs(imbalance_pct) >= 70.0:
            triggers.append({"rule": "盘口失衡告警", "level": "WARN", "detail": f"买卖深度失衡 {imbalance_pct:+.0f}% (警惕知情单)"})
            if status != "KILL_SWITCH":
                status = "CAUTION"
        if abs(move_24h) >= 12.0:
            triggers.append({"rule": "24h单边趋势告警", "level": "WARN", "detail": f"24h 趋势 {move_24h:+.1f}% (防单边库存)"})
            if status != "KILL_SWITCH":
                status = "CAUTION"
        if not triggers:
            triggers.append({"rule": "风控全绿", "level": "OK", "detail": "波动平稳、距结算充裕、盘口均衡"})

        if status == "SAFE_MM":
            safe_count += 1
        elif status == "CAUTION":
            caution_count += 1
        else:
            kill_count += 1

        min_capital_for_reward = round(c["rw_min_size"] * mid * 2.0, 1) if c["rw_min_size"] > 0 else 20.0
        markets_out.append(
            {
                "market_id": q["market_id"],
                "event_title": c["event_title"],
                "question": q["question"],
                "yes_mid": round(mid, 4),
                "last_trade_price": to_float(m.get("lastTradePrice")),
                "best_bid": best_bid,
                "best_ask": best_ask,
                "spread_cents": round(spread * 100.0, 1),
                "suggested_bid": s_bid,
                "suggested_ask": s_ask,
                "capture_cents": capture_cents,
                "vol24": round(q["volume24hr"], 0),
                "liquidity": round(q["liquidity"], 0),
                "hours_left": hours_left,
                "move_1h": move_1h,
                "move_24h": move_24h,
                "rewards_max_spread": c["rw_max_spread"],
                "rewards_min_size": c["rw_min_size"],
                "min_capital_for_reward": min_capital_for_reward,
                "fees_enabled": q["fees_enabled"],
                "bid_depth_usd": bid_depth_usd,
                "ask_depth_usd": ask_depth_usd,
                "imbalance_pct": imbalance_pct,
                "top_bids": bids,
                "top_asks": asks,
                "kill_status": status,
                "triggers": triggers,
            }
        )

    status_rank = {"SAFE_MM": 0, "CAUTION": 1, "KILL_SWITCH": 2}
    markets_out.sort(key=lambda x: (status_rank[x["kill_status"]], -(x["rewards_max_spread"] > 0), -x["spread_cents"]))

    watch = load_mm_watchlist()
    by_mid = {x["market_id"]: x for x in markets_out}
    for w in watch:
        live = by_mid.get(str(w["market_id"]))
        if live:
            w["live_mid"] = live["yes_mid"]
            w["live_status"] = live["kill_status"]
            w["live_spread_cents"] = live["spread_cents"]
            w["drift_cents"] = round((live["yes_mid"] - (w.get("entry_mid") or live["yes_mid"])) * 100.0, 1)
        else:
            w["live_status"] = "MONITORING"

    mm_sim = step_paper_mm_sim(markets_out, now_utc) if step_sim else load_mm_sim()
    return {
        "algo_version": "v3_avellaneda_sim",
        "updated_at": now_utc.isoformat(),
        "total_candidates": len(markets_out),
        "safe_count": safe_count,
        "caution_count": caution_count,
        "kill_count": kill_count,
        "markets": markets_out,
        "watchlist": watch,
        "mm_sim": mm_sim,
    }
