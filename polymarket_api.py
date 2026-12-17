"""Read-only Polymarket Gamma + CLOB API client (zero external dependencies)."""

from __future__ import annotations

import gzip
import json
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

GAMMA_BASE = "https://gamma-api.polymarket.com"
CLOB_BASE = "https://clob.polymarket.com"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PolymarketLab/1.0"


def _read_resp_bytes(resp: Any) -> bytes:
    raw = resp.read()
    if resp.headers.get("Content-Encoding", "").lower() == "gzip":
        return gzip.decompress(raw)
    return raw


def http_get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(_read_resp_bytes(resp).decode("utf-8"))


def http_get_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return _read_resp_bytes(resp).decode("utf-8", errors="replace")


def parse_json_list(val: Any) -> list[Any]:
    if isinstance(val, list):
        return val
    if isinstance(val, str) and val.strip():
        try:
            parsed = json.loads(val)
            return parsed if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            return []
    return []


def to_float(val: Any, default: float | None = None) -> float | None:
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def fetch_events(
    limit: int = 100,
    pages: int = 2,
    tag_slug: str | None = None,
    order: str = "volume24hr",
    ascending: bool = False,
) -> list[dict[str, Any]]:
    """Fetch active open events from Gamma API across pages."""
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for page in range(pages):
        params: dict[str, Any] = {
            "active": "true",
            "closed": "false",
            "limit": limit,
            "offset": page * limit,
            "order": order,
            "ascending": str(ascending).lower(),
        }
        if tag_slug:
            params["tag_slug"] = tag_slug
        url = f"{GAMMA_BASE}/events?{urllib.parse.urlencode(params)}"
        batch = http_get_json(url)
        if not isinstance(batch, list) or not batch:
            break
        for ev in batch:
            eid = str(ev.get("id"))
            if eid not in seen_ids:
                seen_ids.add(eid)
                results.append(ev)
        if len(batch) < limit:
            break
    return results


def fetch_market_by_id(market_id: str) -> dict[str, Any] | None:
    try:
        return http_get_json(f"{GAMMA_BASE}/markets/{market_id}")
    except Exception:
        return None


def fetch_clob_book(token_id: str, timeout: int = 10) -> dict[str, Any] | None:
    """Fetch live orderbook for a specific CLOB token ID."""
    try:
        url = f"{CLOB_BASE}/book?token_id={urllib.parse.quote(str(token_id))}"
        return http_get_json(url, timeout=timeout)
    except Exception:
        return None


def best_book_levels(book: dict[str, Any] | None) -> tuple[float | None, float, float | None, float]:
    """Return (best_bid, bid_size_usd, best_ask, ask_size_usd) from CLOB book.

    CLOB bids are sorted ascending (highest bid last) or unordered; asks sorted descending
    or unordered. We compute max(bids) and min(asks) explicitly to avoid sort-order assumptions.
    """
    if not book:
        return None, 0.0, None, 0.0

    best_bid: float | None = None
    bid_usd = 0.0
    for lvl in book.get("bids", []):
        p = to_float(lvl.get("price"))
        s = to_float(lvl.get("size"), 0.0) or 0.0
        if p is None or s <= 0:
            continue
        if best_bid is None or p > best_bid:
            best_bid = p
            bid_usd = p * s
        elif p == best_bid:
            bid_usd += p * s

    best_ask: float | None = None
    ask_usd = 0.0
    for lvl in book.get("asks", []):
        p = to_float(lvl.get("price"))
        s = to_float(lvl.get("size"), 0.0) or 0.0
        if p is None or s <= 0:
            continue
        if best_ask is None or p < best_ask:
            best_ask = p
            ask_usd = p * s
        elif p == best_ask:
            ask_usd += p * s

    return best_bid, round(bid_usd, 2), best_ask, round(ask_usd, 2)


def fetch_books_parallel(token_ids: list[str], max_workers: int = 12) -> dict[str, dict[str, Any] | None]:
    unique_ids = list(dict.fromkeys(str(t) for t in token_ids if t))
    out: dict[str, dict[str, Any] | None] = {}
    if not unique_ids:
        return out
    with ThreadPoolExecutor(max_workers=min(max_workers, len(unique_ids))) as pool:
        futures = {pool.submit(fetch_clob_book, tid): tid for tid in unique_ids}
        for fut in as_completed(futures):
            tid = futures[fut]
            try:
                out[tid] = fut.result()
            except Exception:
                out[tid] = None
    return out


def estimate_taker_fee_rate(market: dict[str, Any], price: float) -> float:
    """Estimate Polymarket taker fee as a fraction of notional cost at `price`.

    When `feesEnabled` is False (majority of non-crypto-short-term markets), fee is 0.
    When enabled, Polymarket uses curve `fee = shares * rate * (p * (1 - p))^exp`,
    so effective fee rate per dollar spent is roughly `rate * p^(exp-1) * (1-p)^exp`.
    """
    if not market.get("feesEnabled"):
        return 0.0
    sched = market.get("feeSchedule") or {}
    rate = to_float(sched.get("rate"))
    exp = to_float(sched.get("exponent"), 1.0) or 1.0
    if rate is None:
        bps = to_float(market.get("takerBaseFee"), 0.0) or 0.0
        rate = bps / 10000.0
    if rate <= 0 or price <= 0 or price >= 1:
        return 0.0
    fee_per_share = rate * ((price * (1.0 - price)) ** exp)
    return fee_per_share / price
