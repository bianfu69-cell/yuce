"""Direction A Scanner: Structural Mispricing, Logic Inversions, Endgame Rules & MM Spreads."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from polymarket_api import (
    best_book_levels,
    estimate_taker_fee_rate,
    fetch_books_parallel,
    fetch_events,
    parse_json_list,
    to_float,
)

RISK_KEYWORDS = [
    "sole discretion",
    "consensus of credible",
    "credible reporting",
    "subjective",
    "rumor",
    "unconfirmed",
    "clarification",
    "may resolve",
]

OBJECTIVE_SOURCES = [
    "aviationweather.gov",
    "binance.com",
    "weather.gov",
    "bls.gov",
    "federalreserve.gov",
    "sec.gov",
    "espn.com",
    "nba.com",
    "nfl.com",
    "coinbase.com",
    "kraken.com",
    "companiesmarketcap.com",
    "lmarena.ai",
    "chatbot arena",
]

MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def parse_iso_utc(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        s = value.replace("Z", "+00:00")
        parsed = dt.datetime.fromisoformat(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except ValueError:
        return None


def market_yes_no_quotes(m: dict[str, Any]) -> dict[str, Any] | None:
    """Extract Yes/No executable ask & bid from Gamma summary fields."""
    if not m.get("active") or m.get("closed") or not m.get("acceptingOrders", True):
        return None
    outcomes = parse_json_list(m.get("outcomes"))
    prices = [to_float(x) for x in parse_json_list(m.get("outcomePrices"))]
    token_ids = parse_json_list(m.get("clobTokenIds"))
    if len(outcomes) != 2 or len(prices) != 2 or len(token_ids) != 2:
        return None
    yes_bid = to_float(m.get("bestBid"))
    yes_ask = to_float(m.get("bestAsk"))
    # Fallback to mid only for display; executable checks strictly require ask/bid
    no_ask = round(1.0 - yes_bid, 4) if yes_bid is not None else None
    no_bid = round(1.0 - yes_ask, 4) if yes_ask is not None else None
    return {
        "market_id": str(m.get("id")),
        "question": m.get("question") or "",
        "group_title": m.get("groupItemTitle") or "",
        "slug": m.get("slug") or "",
        "outcomes": outcomes,
        "yes_mid": prices[0],
        "no_mid": prices[1],
        "yes_bid": yes_bid,
        "yes_ask": yes_ask,
        "no_bid": no_bid,
        "no_ask": no_ask,
        "yes_token": str(token_ids[0]),
        "no_token": str(token_ids[1]),
        "spread": to_float(m.get("spread")),
        "liquidity": to_float(m.get("liquidityNum"), 0.0) or 0.0,
        "volume24hr": to_float(m.get("volume24hr"), 0.0) or 0.0,
        "end_date": parse_iso_utc(m.get("endDate")),
        "fees_enabled": bool(m.get("feesEnabled")),
        "resolution_source": (m.get("resolutionSource") or "").strip(),
        "description": (m.get("description") or "").strip(),
        "uma_status": m.get("umaResolutionStatuses"),
        "raw": m,
    }


def audit_resolution_rule(description: str, resolution_source: str) -> tuple[str, list[str]]:
    """Classify rule clarity as OBJECTIVE / MEDIUM / AMBIGUOUS."""
    text = f"{resolution_source}\n{description}".lower()
    obj_hits = [src for src in OBJECTIVE_SOURCES if src in text]
    risk_hits = [kw for kw in RISK_KEYWORDS if kw in text]
    if "https://" in resolution_source.lower() and not risk_hits:
        return "OBJECTIVE", obj_hits or ["explicit_url_source"]
    if obj_hits and not risk_hits:
        return "OBJECTIVE", obj_hits
    if risk_hits:
        return "AMBIGUOUS", risk_hits
    if obj_hits:
        return "MEDIUM", obj_hits
    return "MEDIUM", ["manual_rule_check_needed"]


def scan_negrisk_arbitrage(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A1: Scan mutually exclusive negRisk events for Buy-All-Yes (<1) or Sell-All-Yes (>1)."""
    opps: list[dict[str, Any]] = []
    for ev in events:
        if not ev.get("negRisk"):
            continue
        raw_mkts = ev.get("markets") or []
        active_mkts = [q for m in raw_mkts if (q := market_yes_no_quotes(m)) is not None]
        if len(active_mkts) < 3:
            continue
        # Ensure we didn't drop closed/resolved winning buckets or incomplete placeholder sets
        closed_mkts = [m for m in raw_mkts if m.get("closed")]
        if closed_mkts:
            # Check if any closed market already resolved YES (=1); if so skip
            resolved_yes = False
            for cm in closed_mkts:
                cp = [to_float(x, 0.0) for x in parse_json_list(cm.get("outcomePrices"))]
                if cp and cp[0] is not None and cp[0] >= 0.99:
                    resolved_yes = True
                    break
            if resolved_yes:
                continue

        asks = [q["yes_ask"] for q in active_mkts]
        bids = [q["yes_bid"] for q in active_mkts]
        mids = [q["yes_mid"] for q in active_mkts if q["yes_mid"] is not None]
        if any(a is None for a in asks) or len(mids) != len(active_mkts):
            continue

        sum_ask = sum(a for a in asks if a is not None)
        sum_bid = sum(b for b in bids if b is not None)
        sum_mid = sum(mids)
        # Estimate total fee cost if buying all YES
        fee_cost = sum(
            (q["yes_ask"] or 0.0) * estimate_taker_fee_rate(q["raw"], q["yes_ask"] or 0.5)
            for q in active_mkts
        )
        net_buy_all_cost = sum_ask + fee_cost
        has_placeholder = any(
            "other" in (q["group_title"] or "").lower()
            or "placeholder" in (q["question"] or "").lower()
            or q["raw"].get("negRiskOther")
            for q in active_mkts
        )
        min_liq = min(q["liquidity"] for q in active_mkts)
        vol24 = to_float(ev.get("volume24hr"), 0.0) or 0.0

        # Flag genuine buy-all-yes arb (< 0.995) OR strong sell-all-yes overround (> 1.015)
        if net_buy_all_cost < 0.995:
            opps.append(
                {
                    "type": "A1_NEGRISK_BUY_ALL_YES",
                    "event_title": ev.get("title"),
                    "event_slug": ev.get("slug"),
                    "num_outcomes": len(active_mkts),
                    "sum_yes_ask": round(sum_ask, 4),
                    "fee_cost": round(fee_cost, 4),
                    "net_cost": round(net_buy_all_cost, 4),
                    "gross_edge_pct": round((1.0 - net_buy_all_cost) * 100, 2),
                    "sum_yes_mid": round(sum_mid, 4),
                    "sum_yes_bid": round(sum_bid, 4),
                    "min_bucket_liq": round(min_liq, 2),
                    "vol24": round(vol24, 2),
                    "has_other_bucket": has_placeholder,
                    "sample_token_ids": [q["yes_token"] for q in active_mkts[:5]],
                    "note": "Check exhaustive outcome coverage & verify book depth on every leg!",
                }
            )
        elif sum_bid > 1.015 and all(b is not None for b in bids):
            opps.append(
                {
                    "type": "A1_NEGRISK_MINT_SELL_ALL_YES",
                    "event_title": ev.get("title"),
                    "event_slug": ev.get("slug"),
                    "num_outcomes": len(active_mkts),
                    "sum_yes_bid": round(sum_bid, 4),
                    "gross_edge_pct": round((sum_bid - 1.0) * 100, 2),
                    "sum_yes_mid": round(sum_mid, 4),
                    "sum_yes_ask": round(sum_ask, 4),
                    "min_bucket_liq": round(min_liq, 2),
                    "vol24": round(vol24, 2),
                    "has_other_bucket": has_placeholder,
                    "sample_token_ids": [q["yes_token"] for q in active_mkts[:5]],
                    "note": "Mint full set ($1) & sell all YES bids (requires negRisk convert/split).",
                }
            )

    opps.sort(key=lambda x: x["gross_edge_pct"], reverse=True)
    return opps


def _extract_date_from_text(text: str, ref_date: dt.date | None = None) -> dt.date | None:
    ref = ref_date or dt.datetime.now(dt.timezone.utc).date()
    m = re.search(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
        r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:,?\s*(202\d))?",
        text.lower(),
    )
    if not m:
        return None
    month = MONTH_MAP[m.group(1)]
    day = int(m.group(2))
    if m.group(3):
        year = int(m.group(3))
    else:
        # If month is earlier than current month by >1 month, it rolls over to next year (e.g. Jan in Dec)
        year = ref.year + 1 if month < ref.month - 1 else ref.year
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def _extract_strike_direction(text: str) -> tuple[str | None, float | None]:
    low = text.lower()
    # Direction: "above"/"reach"/"hit"/"↑" (higher strike => lower prob) vs "dip"/"below"/"↓" (lower strike => lower prob)
    direction = None
    if any(w in low for w in ["above", "reach", "over", "↑"]):
        direction = "UP"
    elif any(w in low for w in ["dip", "below", "under", "↓"]):
        direction = "DOWN"
    m = re.search(r"\$?\s*(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(k|m|b)?\b", low)
    if not m:
        return direction, None
    val = float(m.group(1).replace(",", ""))
    mult = m.group(2)
    if mult == "k":
        val *= 1_000
    elif mult == "m":
        val *= 1_000_000
    elif mult == "b":
        val *= 1_000_000_000
    return direction, val


def _normalize_question_template(question: str) -> str:
    """Replace numbers/dates so only truly identical proposition ladders are compared."""
    s = question.lower().strip()
    s = re.sub(r"\$?\s*\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*[kmb]?", "{NUM}", s)
    s = re.sub(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
        r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\{NUM\}(?:,?\s*\{NUM\})?",
        "{DATE}",
        s,
    )
    return re.sub(r"\s+", " ", s)


def scan_monotonicity_inversions(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A2: Detect logical monotonicity inversions in date-ladder and price-ladder events."""
    inversions: list[dict[str, Any]] = []
    for ev in events:
        if ev.get("negRisk"):
            continue
        raw_mkts = ev.get("markets") or []
        active = [q for m in raw_mkts if (q := market_yes_no_quotes(m)) is not None]
        if len(active) < 2:
            continue

        # 1) Date-ladder check: group by identical normalized question template
        date_groups: dict[str, list[tuple[dt.date, dict[str, Any]]]] = {}
        for q in active:
            label = q["group_title"] or q["question"]
            if " by " in q["question"].lower() or "before " in q["question"].lower():
                d = (
                    (q["end_date"].date() if q["end_date"] else None)
                    or _extract_date_from_text(q["question"])
                    or _extract_date_from_text(label)
                )
                if d:
                    tmpl = _normalize_question_template(q["question"])
                    date_groups.setdefault(tmpl, []).append((d, q))

        for tmpl, date_items in date_groups.items():
            if len(date_items) < 2:
                continue
            date_items.sort(key=lambda x: x[0])
            for i in range(len(date_items) - 1):
                d_early, q_early = date_items[i]
                d_late, q_late = date_items[i + 1]
                if d_early >= d_late:
                    continue
                if q_early["yes_bid"] is not None and q_late["yes_ask"] is not None:
                    diff = q_early["yes_bid"] - q_late["yes_ask"]
                    if diff > 0.005:
                        inversions.append(
                            {
                                "type": "A2_DATE_INVERSION_EXEC",
                                "event_title": ev.get("title"),
                                "early": f"{d_early} (bid={q_early['yes_bid']}, ask={q_early['yes_ask']})",
                                "late": f"{d_late} (bid={q_late['yes_bid']}, ask={q_late['yes_ask']})",
                                "edge_pct": round(diff * 100, 2),
                                "min_liq": round(min(q_early["liquidity"], q_late["liquidity"]), 2),
                                "early_q": q_early["question"],
                                "late_q": q_late["question"],
                            }
                        )

        # 2) Strike-ladder check (same normalized question template, same expiry date, same UP/DOWN direction)
        grouped_strikes: dict[tuple[str, str, str], list[tuple[float, dict[str, Any]]]] = {}
        for q in active:
            # Skip sports O/U lines where Polymarket labels outcomes Over/Under differently per market
            if q["raw"].get("sportsMarketType"):
                continue
            direction, strike = _extract_strike_direction(q["group_title"] or q["question"])
            if not direction:
                direction, strike2 = _extract_strike_direction(q["question"])
                strike = strike if strike is not None else strike2
            if not direction or strike is None:
                continue
            end_key = q["end_date"].strftime("%Y-%m-%d") if q["end_date"] else "unknown"
            tmpl = _normalize_question_template(q["question"])
            grouped_strikes.setdefault((tmpl, direction, end_key), []).append((strike, q))

        for (tmpl, direction, end_key), items in grouped_strikes.items():
            if len(items) < 2:
                continue
            items.sort(key=lambda x: x[0])
            for i in range(len(items) - 1):
                k_low, q_low = items[i]
                k_high, q_high = items[i + 1]
                if k_low >= k_high:
                    continue
                if direction == "UP":
                    # P(above k_low) MUST be >= P(above k_high)
                    # Inversion if bid(high) > ask(low)
                    if q_high["yes_bid"] is not None and q_low["yes_ask"] is not None:
                        diff = q_high["yes_bid"] - q_low["yes_ask"]
                        if diff > 0.005:
                            inversions.append(
                                {
                                    "type": "A2_STRIKE_UP_INVERSION",
                                    "event_title": ev.get("title"),
                                    "easier": f"{k_low:g} (ask={q_low['yes_ask']})",
                                    "harder": f"{k_high:g} (bid={q_high['yes_bid']})",
                                    "edge_pct": round(diff * 100, 2),
                                    "min_liq": round(min(q_low["liquidity"], q_high["liquidity"]), 2),
                                    "end_key": end_key,
                                }
                            )
                else:
                    # DOWN: P(dip to k_high) MUST be >= P(dip to k_low)
                    # Inversion if bid(low) > ask(high)
                    if q_low["yes_bid"] is not None and q_high["yes_ask"] is not None:
                        diff = q_low["yes_bid"] - q_high["yes_ask"]
                        if diff > 0.005:
                            inversions.append(
                                {
                                    "type": "A2_STRIKE_DOWN_INVERSION",
                                    "event_title": ev.get("title"),
                                    "easier": f"{k_high:g} (ask={q_high['yes_ask']})",
                                    "harder": f"{k_low:g} (bid={q_low['yes_bid']})",
                                    "edge_pct": round(diff * 100, 2),
                                    "min_liq": round(min(q_low["liquidity"], q_high["liquidity"]), 2),
                                    "end_key": end_key,
                                }
                            )

    inversions.sort(key=lambda x: x["edge_pct"], reverse=True)
    return inversions


def scan_endgame_opportunities(
    events: list[dict[str, Any]],
    now_utc: dt.datetime | None = None,
    max_days: float = 5.0,
    min_ask: float = 0.91,
    max_ask: float = 0.992,
    min_liq: float = 1000.0,
    verify_top_n: int = 15,
) -> list[dict[str, Any]]:
    """A3: Scan near-expiry high-probability endgame markets with automated rule audit."""
    now = now_utc or dt.datetime.now(dt.timezone.utc)
    candidates: list[dict[str, Any]] = []

    for ev in events:
        ev_title = ev.get("title") or ""
        for m in ev.get("markets") or []:
            # Skip live/upcoming sports props so endgame focuses on true non-sports rule/settlement plays
            if m.get("sportsMarketType") or m.get("gameStartTime"):
                continue
            q = market_yes_no_quotes(m)
            if not q or q["liquidity"] < min_liq or q["end_date"] is None:
                continue
            hours_left = (q["end_date"] - now).total_seconds() / 3600.0
            # Allow recently ended (-48h) up to +max_days
            if hours_left < -48.0 or hours_left > max_days * 24.0:
                continue

            for side, ask, token in [
                ("YES", q["yes_ask"], q["yes_token"]),
                ("NO", q["no_ask"], q["no_token"]),
            ]:
                if ask is None or not (min_ask <= ask <= max_ask):
                    continue
                fee_rate = estimate_taker_fee_rate(m, ask)
                effective_cost = ask * (1.0 + fee_rate)
                if effective_cost >= 0.998:
                    continue
                raw_roi_pct = ((1.0 - effective_cost) / effective_cost) * 100.0
                # Assume at least 12h lockup for settlement even if endDate already passed
                lock_days = max(hours_left / 24.0, 0.5)
                apr_pct = raw_roi_pct * (365.0 / lock_days)
                clarity, reasons = audit_resolution_rule(q["description"], q["resolution_source"])
                candidates.append(
                    {
                        "type": "A3_ENDGAME",
                        "market_id": q["market_id"],
                        "event_title": ev_title,
                        "question": q["question"],
                        "side": side,
                        "outcome_label": q["outcomes"][0] if side == "YES" else q["outcomes"][1],
                        "ask": round(ask, 4),
                        "fee_rate_pct": round(fee_rate * 100, 3),
                        "net_roi_pct": round(raw_roi_pct, 2),
                        "hours_left": round(hours_left, 1),
                        "est_apr_pct": round(apr_pct, 1),
                        "liquidity": round(q["liquidity"], 1),
                        "vol24": round(q["volume24hr"], 1),
                        "rule_clarity": clarity,
                        "rule_tags": reasons,
                        "resolution_source": q["resolution_source"][:120],
                        "token_id": token,
                    }
                )

    # Prioritize OBJECTIVE rules first, then balanced ROI & liquidity
    clarity_rank = {"OBJECTIVE": 0, "MEDIUM": 1, "AMBIGUOUS": 2}
    candidates.sort(key=lambda x: (clarity_rank[x["rule_clarity"]], -x["net_roi_pct"]))

    # Verify live CLOB orderbook depth for top candidates
    top_slice = candidates[:verify_top_n]
    books = fetch_books_parallel([c["token_id"] for c in top_slice])
    verified: list[dict[str, Any]] = []
    for c in top_slice:
        _, _, book_ask, ask_depth_usd = best_book_levels(books.get(c["token_id"]))
        if book_ask is not None:
            c["clob_best_ask"] = round(book_ask, 4)
            c["clob_ask_depth_usd"] = ask_depth_usd
            fee_rate = c["fee_rate_pct"] / 100.0
            eff = book_ask * (1.0 + fee_rate)
            c["net_roi_pct"] = round(((1.0 - eff) / eff) * 100.0, 2) if eff < 1.0 else -1.0
        else:
            c["clob_best_ask"] = None
            c["clob_ask_depth_usd"] = 0.0
        if c["net_roi_pct"] > 0.3 and c["clob_ask_depth_usd"] >= 20.0:
            verified.append(c)

    return verified


def scan_mm_spread_opportunities(events: list[dict[str, Any]], top_n: int = 10) -> list[dict[str, Any]]:
    """A4: Find wide-spread markets with active liquidity rewards & real volume."""
    opps: list[dict[str, Any]] = []
    for ev in events:
        for m in ev.get("markets") or []:
            if m.get("sportsMarketType") or m.get("gameStartTime"):
                continue
            q = market_yes_no_quotes(m)
            if not q or q["yes_bid"] is None or q["yes_ask"] is None:
                continue
            max_spread_rw = to_float(m.get("rewardsMaxSpread"), 0.0) or 0.0
            min_size_rw = to_float(m.get("rewardsMinSize"), 0.0) or 0.0
            spread = round(q["yes_ask"] - q["yes_bid"], 4)
            if spread < 0.02 or q["volume24hr"] < 3000:
                continue
            if q["yes_mid"] is None or not (0.10 <= q["yes_mid"] <= 0.90):
                continue
            opps.append(
                {
                    "type": "A4_MARKET_MAKING",
                    "market_id": q["market_id"],
                    "event_title": ev.get("title"),
                    "question": q["question"],
                    "yes_bid": q["yes_bid"],
                    "yes_ask": q["yes_ask"],
                    "spread_cents": round(spread * 100, 1),
                    "vol24": round(q["volume24hr"], 1),
                    "liquidity": round(q["liquidity"], 1),
                    "rewards_max_spread": max_spread_rw,
                    "rewards_min_size": min_size_rw,
                    "fees_enabled": q["fees_enabled"],
                }
            )
    opps.sort(key=lambda x: (x["rewards_max_spread"] > 0, x["spread_cents"] * (x["vol24"] ** 0.3)), reverse=True)
    return opps[:top_n]


def run_direction_a(pages: int = 2) -> dict[str, Any]:
    """Run all Direction A scans across top active events + targeted vertical tags."""
    events = fetch_events(limit=25, pages=pages, order="volume24hr", ascending=False)
    # Also include diverse non-sports verticals (avoiding 500-market NBA props dominating the cap)
    seen = {str(e.get("id")) for e in events}
    for tag in ("weather", "tech", "ai", "crypto", "finance", "politics", "geopolitics", "economics"):
        try:
            batch = fetch_events(limit=25, pages=1, tag_slug=tag, order="volume24hr", ascending=False)
        except Exception:
            continue
        for ev in batch:
            eid = str(ev.get("id"))
            if eid not in seen:
                seen.add(eid)
                events.append(ev)

    return {
        "events_scanned": len(events),
        "markets_scanned": sum(len(e.get("markets") or []) for e in events),
        "negrisk_arbs": scan_negrisk_arbitrage(events),
        "monotonicity_inversions": scan_monotonicity_inversions(events),
        "endgame_opps": scan_endgame_opportunities(events),
        "mm_spreads": scan_mm_spread_opportunities(events),
    }
