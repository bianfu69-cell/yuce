"""Zero-risk paper-trading ledger with live mark-to-market & auto-settlement."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from polymarket_api import fetch_market_by_id, parse_json_list, to_float

LEDGER_PATH = Path(__file__).resolve().parent / "data" / "paper_trades.jsonl"
INITIAL_BANKROLL_USD = 100.0


def load_trades() -> list[dict[str, Any]]:
    if not LEDGER_PATH.exists():
        return []
    rows: list[dict[str, Any]] = []
    with LEDGER_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows


def save_trades(rows: list[dict[str, Any]]) -> None:
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER_PATH.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def clear_trades() -> None:
    if LEDGER_PATH.exists():
        LEDGER_PATH.unlink()


def record_paper_trade(
    strategy: str,
    market_id: str,
    title: str,
    side: str,
    entry_ask: float,
    size_usd: float,
    meta: dict[str, Any] | None = None,
) -> bool:
    """Append a paper trade if no identical OPEN trade exists."""
    rows = load_trades()
    for r in rows:
        if (
            r.get("status") == "OPEN"
            and r.get("strategy") == strategy
            and r.get("market_id") == str(market_id)
            and r.get("side") == side
        ):
            return False
    fee_rate = float((meta or {}).get("fee_rate") or 0.0)
    eff_cost = entry_ask * (1.0 + max(0.0, fee_rate))
    shares = round(size_usd / eff_cost, 4) if eff_cost > 0 else 0.0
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
            "meta": meta or {},
        }
    )
    save_trades(rows)
    return True


def summarize_trades(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_strat: dict[str, dict[str, Any]] = {}
    staked_open = 0.0
    realized_pnl = 0.0
    unrealized_pnl = 0.0
    won_total = 0
    lost_total = 0

    for r in rows:
        st = r["strategy"]
        agg = by_strat.setdefault(
            st,
            {"open": 0, "won": 0, "lost": 0, "staked_open": 0.0, "staked_closed": 0.0, "realized_pnl": 0.0, "unrealized_pnl": 0.0},
        )
        if r["status"] == "OPEN":
            agg["open"] += 1
            agg["staked_open"] = round(agg["staked_open"] + r["size_usd"], 2)
            u_pnl = float(r.get("unrealized_pnl_usd") or 0.0)
            agg["unrealized_pnl"] = round(agg["unrealized_pnl"] + u_pnl, 2)
            staked_open += r["size_usd"]
            unrealized_pnl += u_pnl
        else:
            if r["status"] == "WON":
                agg["won"] += 1
                won_total += 1
            else:
                agg["lost"] += 1
                lost_total += 1
            agg["staked_closed"] = round(agg["staked_closed"] + r["size_usd"], 2)
            r_pnl = float(r.get("pnl_usd") or 0.0)
            agg["realized_pnl"] = round(agg["realized_pnl"] + r_pnl, 2)
            realized_pnl += r_pnl

    closed_total = won_total + lost_total
    win_rate = round((won_total / closed_total) * 100.0, 1) if closed_total > 0 else None
    equity = round(INITIAL_BANKROLL_USD + realized_pnl + unrealized_pnl, 2)
    cash_free = round(INITIAL_BANKROLL_USD + realized_pnl - staked_open, 2)

    return {
        "initial_bankroll": INITIAL_BANKROLL_USD,
        "equity_usd": equity,
        "cash_free_usd": cash_free,
        "staked_open_usd": round(staked_open, 2),
        "realized_pnl_usd": round(realized_pnl, 2),
        "unrealized_pnl_usd": round(unrealized_pnl, 2),
        "total_trades": len(rows),
        "open_count": sum(1 for r in rows if r["status"] == "OPEN"),
        "won_count": won_total,
        "lost_count": lost_total,
        "win_rate_pct": win_rate,
        "by_strategy": by_strat,
        "trades": list(reversed(rows[-50:])),
    }


def settle_open_trades(mark_to_market: bool = True) -> dict[str, Any]:
    """Query Polymarket Gamma API to settle closed paper trades and update mark-to-market on open ones."""
    rows = load_trades()
    settled_now = 0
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
            r["settled_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
            r["payout_usd"] = payout
            r["pnl_usd"] = round(payout - r["size_usd"], 2)
            r["mark_price"] = 1.0 if won else 0.0
            r["unrealized_pnl_usd"] = 0.0
            settled_now += 1
        elif mark_to_market:
            cur_p = prices[0] if r["side"] == "YES" else prices[1]
            r["mark_price"] = round(cur_p, 4)
            r["unrealized_pnl_usd"] = round(r["shares"] * cur_p - r["size_usd"], 2)

    save_trades(rows)
    out = summarize_trades(rows)
    out["settled_now"] = settled_now
    return out
