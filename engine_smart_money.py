"""Smart Money v3: Real-Time Activity Intel, Dynamic Family Matrix & Micro-Execution DNA.

Polymarket Data API v2 + Gamma API (100% keyless, read-only, zero manual seed list):
1. Uses real-time `/v2/activity?user=` (TRADE + REDEEM + REWARD + MAKER_REBATE + MERGE/SPLIT)
   instead of lagging `/v2/trades?user=`.
2. Cursor-paginates WEATHER Month Top 150 + All-Time Top 100 + CRYPTO Top 30 + TECH/OVERALL Top 15.
3. Automatically discovers multi-account numbered/named families via leaderboard prefix scan +
   Gamma `/public-search?search_profiles=true` and builds full `family_dossiers`.
4. Extracts 4D micro-execution DNA:
   - Execution mode: Passive Maker (exact 1¢ limits + resting fills + REWARD) vs Active Taker
   - Lead-time window: T-1 pre-positioning vs T-0 intraday sniper
   - Portfolio structure: DIST_SHIFT_SPREAD (Left NO + Right YES), MERGE_ARB, QUICK_FLIP_NO
   - Settled city-day win rate, sample realized ROI, and dormant/redeem-only isolation
5. Preserves Last-Known-Good (LKG) snapshot if Data API is rate-limited or geo-restricted.
6. Remains 100% backward compatible with `strategy_v5.py` (`weather_consensus`, `clusters`, `wallets`).
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import time
import urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from polymarket_api import http_get_json, to_float

BASE_DIR = Path(__file__).resolve().parent
SM_DIR = BASE_DIR / "data" / "smart_money"
TRACKER_PATH = SM_DIR / "tracker.json"
LKG_SNAPSHOT_PATH = SM_DIR / "last_snapshot.json"
SM_MD_PATH = BASE_DIR / "SMART_MONEY.md"

DATA_API_V2 = "https://data-api.polymarket.com/v2"
GAMMA_API = "https://gamma-api.polymarket.com"
TZ_CN = dt.timezone(dt.timedelta(hours=8))

NWP_RELEASE_UTC_HOURS = {0, 1, 2, 6, 7, 8, 12, 13, 14, 18, 19, 20}
SPORTS_KEYWORDS = (
    " vs. ", " vs ", "nba", "nfl", "nhl", "mlb", "ufc", "soccer", "premier league",
    "champions league", "la liga", "serie a", "bundesliga", "cs2", "dota", "lol ",
    "valorant", "spread:", "o/u ", "over/under", "fc ", "win on 202", "moneyline",
)
MONTH_MAP = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}
GENERIC_PREFIXES = {
    "trader", "player", "crypto", "wallet", "polymarket", "bettor", "whale", "lucky",
    "user", "anon", "money", "profit", "alpha", "trade", "trades", "market", "maker",
}
CITY_UTC_OFFSETS: dict[str, int] = {
    "tokyo": 9, "seoul": 9, "busan": 9, "osaka": 9,
    "shanghai": 8, "beijing": 8, "shenzhen": 8, "hong kong": 8, "taipei": 8,
    "wuhan": 8, "chengdu": 8, "chongqing": 8, "singapore": 8, "manila": 8, "kuala lumpur": 8,
    "wellington": 13, "auckland": 13, "sydney": 11, "melbourne": 11,
    "lucknow": 5, "mumbai": 5, "delhi": 5, "moscow": 3, "ankara": 3, "istanbul": 3, "tel aviv": 2, "helsinki": 2,
    "munich": 1, "paris": 1, "amsterdam": 1, "warsaw": 1, "madrid": 1, "berlin": 1, "milan": 1, "rome": 1,
    "london": 0, "dublin": 0, "lisbon": 0,
    "sao paulo": -3, "buenos aires": -3,
    "new york": -5, "nyc": -5, "miami": -5, "atlanta": -5, "toronto": -5, "panama city": -5,
    "chicago": -6, "dallas": -6, "houston": -6, "austin": -6, "mexico city": -6,
    "denver": -7, "phoenix": -7,
    "los angeles": -8, "seattle": -8, "san francisco": -8, "las vegas": -8,
}


def _safe_float(val: Any, default: float | None = None) -> float | None:
    out = to_float(val, None)
    if out is None or not math.isfinite(out):
        return default
    return out


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    os.replace(tmp, path)


def _extract_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
    return []


def _pct_val(sorted_vals: list[float], q: float) -> float | None:
    if not sorted_vals:
        return None
    idx = min(len(sorted_vals) - 1, max(0, int(len(sorted_vals) * q)))
    return sorted_vals[idx]


def _safe_ts(val: Any) -> int:
    try:
        ts = int(val)
        if ts > 1_000_000_000_000:
            ts //= 1000
        return ts
    except Exception:
        return 0


def _root_prefix(name: str) -> str:
    nm = str(name or "").strip().lower()
    if not nm or nm.startswith("0x"):
        return ""
    return re.sub(r"[-_.\s]*\d+$", "", nm).strip()


def _parse_event_midnight_utc(slug: str, title: str = "") -> dt.datetime | None:
    """Parse target calendar date local midnight (converted to UTC) from slug or title."""
    city_key = _extract_city_key(title or slug.replace("-", " "))
    offset_h = 0
    for ck, off in CITY_UTC_OFFSETS.items():
        if ck in city_key:
            offset_h = off
            break

    for text, pat in (
        ((slug or "").lower(), r"on-([a-z]+)-(\d{1,2})-(\d{4})"),
        ((title or "").lower(), r"on\s+([a-z]+)\s+(\d{1,2}),?\s+(\d{4})"),
    ):
        m = re.search(pat, text)
        if m:
            mo = MONTH_MAP.get(m.group(1))
            day = int(m.group(2))
            yr = int(m.group(3))
            if mo and 1 <= day <= 31:
                try:
                    local_mid = dt.datetime(yr, mo, day, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=offset_h)))
                    return local_mid.astimezone(dt.timezone.utc)
                except ValueError:
                    return None
    return None


def _is_weather_text(title: str, slug: str = "") -> bool:
    tl = title.lower()
    sl = slug.lower()
    return (
        "highest temperature" in tl
        or "lowest temperature" in tl
        or "temperature in " in tl
        or "weather" in sl
        or "rainfall" in tl
        or "snowfall" in tl
    )


def _extract_city_key(title: str) -> str:
    tl = title.lower()
    for marker in ("highest temperature in ", "lowest temperature in ", "temperature in "):
        if marker in tl:
            rest = tl.split(marker, 1)[1]
            return rest.split(" on ", 1)[0].split(" be ", 1)[0].strip()
    return tl[:32]


def _extract_bucket_label(title: str, event_title: str = "") -> str:
    tl = title.strip()
    if " be " in tl:
        part = tl.split(" be ", 1)[1]
        part = part.split(" on ", 1)[0].strip().rstrip("?")
        if part:
            return part
    if event_title and tl.startswith(event_title[:20]):
        return tl[-24:]
    return tl[-28:]


def _activity_to_trades(acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [a for a in acts if str(a.get("type") or "TRADE").upper() == "TRADE"]


def _fetch_leaderboard(
    category: str,
    limit: int = 100,
    time_period: str = "month",
    max_rows: int | None = None,
) -> list[dict[str, Any]]:
    """Fetch leaderboard rows using Data API v2 cursor pagination (limit<=100/page)."""
    target = max(1, int(max_rows if max_rows is not None else limit))
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    seen_ids: set[str] = set()
    seen_cursors: set[str] = set()
    max_pages = max(1, (target + 99) // 100) + 1

    for _ in range(max_pages):
        remaining = target - len(rows)
        if remaining <= 0:
            break
        page_lim = min(100, remaining)
        url = (
            f"{DATA_API_V2}/leaderboard?time_period={urllib.parse.quote(time_period)}"
            f"&category={urllib.parse.quote(category)}&sort_by=PNL&limit={page_lim}"
        )
        if cursor:
            url += f"&cursor={urllib.parse.quote(cursor)}"
        try:
            payload = http_get_json(url, timeout=8)
        except Exception:
            break
        batch = _extract_rows(payload)
        if not batch:
            break
        for r in batch:
            uid = str(r.get("user_id") or "").lower()
            if uid and uid in seen_ids:
                continue
            if uid:
                seen_ids.add(uid)
            r["_category"] = category
            r["_time_period"] = time_period
            rows.append(r)
        pag = payload.get("pagination") if isinstance(payload, dict) else {}
        nxt = str(pag.get("next_cursor") or "") if isinstance(pag, dict) else ""
        if not isinstance(pag, dict) or not pag.get("has_more") or not nxt or nxt in seen_cursors:
            break
        seen_cursors.add(nxt)
        cursor = nxt

    return rows[:target]


def _fetch_user_lb_row(addr: str, category: str = "WEATHER", time_period: str = "all") -> dict[str, Any] | None:
    url = (
        f"{DATA_API_V2}/leaderboard?time_period={urllib.parse.quote(time_period)}"
        f"&category={urllib.parse.quote(category)}&sort_by=PNL&user={urllib.parse.quote(addr)}"
    )
    try:
        payload = http_get_json(url, timeout=10)
    except Exception:
        return None
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, dict):
            return data
        if isinstance(data, list) and data and isinstance(data[0], dict):
            return data[0]
    return None


def _fetch_activity(addr: str, max_rows: int = 250, act_type: str | None = None) -> list[dict[str, Any]]:
    """Fetch real-time `/v2/activity?user=` with cursor & row deduplication."""
    target = max(1, int(max_rows))
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()
    seen_keys: set[tuple[Any, ...]] = set()
    max_pages = max(1, (target + 99) // 100) + 1

    for _ in range(max_pages):
        remaining = target - len(rows)
        if remaining <= 0:
            break
        page_lim = min(100, remaining)
        url = f"{DATA_API_V2}/activity?user={urllib.parse.quote(addr)}&limit={page_lim}"
        if act_type:
            url += f"&type={urllib.parse.quote(act_type)}"
        if cursor:
            url += f"&cursor={urllib.parse.quote(cursor)}"
        try:
            payload = http_get_json(url, timeout=8)
        except Exception:
            break
        batch = _extract_rows(payload)
        if not batch:
            break
        for a in batch:
            dedup_k = (
                str(a.get("transaction_hash") or ""),
                str(a.get("condition_id") or ""),
                str(a.get("type") or ""),
                str(a.get("side") or ""),
                str(a.get("outcome") or ""),
                _safe_ts(a.get("timestamp")),
                round(float(_safe_float(a.get("size"), 0.0) or 0.0), 4),
            )
            if dedup_k[0] and dedup_k in seen_keys:
                continue
            if dedup_k[0]:
                seen_keys.add(dedup_k)
            rows.append(a)
        pag = payload.get("pagination") if isinstance(payload, dict) else {}
        nxt = str(pag.get("next_cursor") or "") if isinstance(pag, dict) else ""
        if not isinstance(pag, dict) or not pag.get("has_more") or not nxt or nxt in seen_cursors:
            break
        seen_cursors.add(nxt)
        cursor = nxt

    return rows[:target]


def _fetch_reward_totals(addr: str, now_utc: dt.datetime | None = None, lookback_days: int = 45) -> tuple[float, float]:
    """Sum recent (<= lookback_days, up to 100 entries each) REWARD and MAKER_REBATE payouts in USDC."""
    now_ts = int((now_utc or dt.datetime.now(dt.timezone.utc)).timestamp())
    cutoff_ts = now_ts - lookback_days * 86400
    rw_rows = _fetch_activity(addr, max_rows=100, act_type="REWARD")
    rb_rows = _fetch_activity(addr, max_rows=100, act_type="MAKER_REBATE")
    reward_usd = sum(
        float(_safe_float(r.get("usdc_size"), 0.0) or 0.0)
        for r in rw_rows
        if (_safe_ts(r.get("timestamp")) == 0 or _safe_ts(r.get("timestamp")) >= cutoff_ts)
    )
    rebate_usd = sum(
        float(_safe_float(r.get("usdc_size"), 0.0) or 0.0)
        for r in rb_rows
        if (_safe_ts(r.get("timestamp")) == 0 or _safe_ts(r.get("timestamp")) >= cutoff_ts)
    )
    return round(reward_usd, 2), round(rebate_usd, 2)


def _fetch_profile_meta(addr: str) -> dict[str, Any]:
    url = f"{GAMMA_API}/public-profile?address={urllib.parse.quote(addr)}"
    try:
        payload = http_get_json(url, timeout=8)
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _search_gamma_profiles(prefix: str) -> list[dict[str, Any]]:
    """Search Gamma public profiles matching exact root prefix (handles None entries safely)."""
    pref_l = prefix.strip().lower()
    if len(pref_l) < 5 or pref_l in GENERIC_PREFIXES or pref_l.startswith("0x"):
        return []
    url = f"{GAMMA_API}/public-search?q={urllib.parse.quote(prefix)}&search_profiles=true&limit_per_type=50"
    try:
        payload = http_get_json(url, timeout=10)
    except Exception:
        return []
    if not isinstance(payload, dict):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in payload.get("profiles") or []:
        if not isinstance(p, dict):
            continue
        addr = str(p.get("proxyWallet") or "").strip().lower()
        name = str(p.get("name") or "").strip()
        if not addr or addr in seen or not name:
            continue
        if _root_prefix(name) == pref_l:
            seen.add(addr)
            out.append({"user_id": addr, "user_name": name, "pseudonym": str(p.get("pseudonym") or "")})
    return out


def _fetch_positions(addr: str, limit: int = 40) -> list[dict[str, Any]]:
    try:
        return _extract_rows(http_get_json(f"{DATA_API_V2}/positions?user={urllib.parse.quote(addr)}&limit={limit}", timeout=12))
    except Exception:
        return []


def _compute_wallet_dna(
    acts: list[dict[str, Any]],
    pos_rows: list[dict[str, Any]],
    wallet: dict[str, Any],
    reward_usd: float = 0.0,
    maker_rebate_usd: float = 0.0,
    now_utc: dt.datetime | None = None,
) -> dict[str, Any]:
    now_dt = now_utc or dt.datetime.now(dt.timezone.utc)
    now_ts = int(now_dt.timestamp())

    trd_rows = _activity_to_trades(acts)
    buy_trades = [t for t in trd_rows if str(t.get("side") or "").upper() == "BUY"]
    sell_trades = [t for t in trd_rows if str(t.get("side") or "").upper() == "SELL"]
    redeem_rows = [a for a in acts if str(a.get("type") or "").upper() == "REDEEM"]
    merge_count = sum(1 for a in acts if str(a.get("type") or "").upper() == "MERGE")
    is_redeem_only = (
        (len(buy_trades) == 0 and len(redeem_rows) >= 5)
        or (len(redeem_rows) >= 20 * max(1, len(buy_trades)))
    )

    no_buys = sum(1 for t in buy_trades if str(t.get("outcome") or "").strip().lower() == "no")
    yes_buys = sum(1 for t in buy_trades if str(t.get("outcome") or "").strip().lower() == "yes")
    yn_total = no_buys + yes_buys
    no_ratio = round((no_buys / yn_total) * 100.0, 1) if yn_total > 0 else None
    yes_ratio = round((yes_buys / yn_total) * 100.0, 1) if yn_total > 0 else None

    prices = sorted(
        float(to_float(t.get("price"), 0.0) or 0.0) * 100.0
        for t in buy_trades
        if (to_float(t.get("price"), 0.0) or 0.0) > 0
    )
    sell_prices = sorted(
        float(to_float(t.get("price"), 0.0) or 0.0) * 100.0
        for t in sell_trades
        if (to_float(t.get("price"), 0.0) or 0.0) > 0
    )
    notionals = sorted(
        float(to_float(t.get("usdc_size"), None) if to_float(t.get("usdc_size"), None) is not None else ((to_float(t.get("size"), 0.0) or 0.0) * (to_float(t.get("price"), 0.0) or 0.0)))
        for t in buy_trades
        if (to_float(t.get("size"), 0.0) or 0.0) > 0
    )

    avg_entry_cents = round(sum(prices) / len(prices), 1) if prices else None
    p25_price = round(_pct_val(prices, 0.25), 1) if prices else None
    p50_price = round(_pct_val(prices, 0.50), 1) if prices else None
    p75_price = round(_pct_val(prices, 0.75), 1) if prices else None
    p50_sell_cents = round(_pct_val(sell_prices, 0.50), 1) if sell_prices else None

    avg_trade_usd = round(sum(notionals) / len(notionals), 1) if notionals else 0.0
    median_trade_usd = round(_pct_val(notionals, 0.50) or 0.0, 1) if notionals else 0.0
    p25_trade_usd = round(_pct_val(notionals, 0.25) or 0.0, 1) if notionals else 0.0
    p90_trade_usd = round(_pct_val(notionals, 0.90) or 0.0, 1) if notionals else 0.0

    # Weather / Tmax / Tmin counts, lead-time, execution fingerprint & legs per event
    w_count = 0
    high_cnt = 0
    low_cnt = 0
    ev_legs: dict[str, set[tuple[str, str]]] = defaultdict(set)
    ev_dir_buckets: dict[str, dict[str, set[str]]] = defaultdict(lambda: {"yes": set(), "no": set()})
    hour_counts: Counter[int] = Counter()
    nwp_hits = 0
    ts_total = 0
    lead_hours: list[float] = []
    by_cid_prices: dict[str, list[tuple[int, float]]] = defaultdict(list)
    exact_int_px = 0
    px_total = 0
    last_trade_ts = 0

    for t in trd_rows:
        ts = _safe_ts(t.get("timestamp"))
        if ts > last_trade_ts:
            last_trade_ts = ts
        px_raw = float(_safe_float(t.get("price"), 0.0) or 0.0)
        if px_raw > 0:
            px_c = px_raw * 100.0
            px_total += 1
            if abs(px_c - round(px_c)) < 0.01:
                exact_int_px += 1
            cid = str(t.get("condition_id") or t.get("conditionId") or "")
            out_k = str(t.get("outcome") or "").strip().lower()
            side_k = str(t.get("side") or "").strip().upper()
            if cid and ts > 0:
                by_cid_prices[(cid, out_k, side_k)].append((ts, round(px_c, 2)))

    for t in buy_trades:
        ttl = str(t.get("title") or "")
        slug = str(t.get("event_slug") or t.get("slug") or "")
        tl = ttl.lower()
        is_w = _is_weather_text(ttl, slug)
        if is_w:
            w_count += 1
        if "highest temperature" in tl:
            high_cnt += 1
        elif "lowest temperature" in tl:
            low_cnt += 1
        ev_key = slug or _extract_city_key(ttl)
        cid = str(t.get("condition_id") or t.get("conditionId") or ttl[:30])
        out_l = str(t.get("outcome") or "").strip().lower()
        ev_legs[ev_key].add((cid, out_l))
        if is_w and out_l in ("yes", "no"):
            ev_dir_buckets[ev_key][out_l].add(cid)

        ts = _safe_ts(t.get("timestamp"))
        if ts > 0:
            hr = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).hour
            hour_counts[hr] += 1
            ts_total += 1
            if hr in NWP_RELEASE_UTC_HOURS:
                nwp_hits += 1
            if is_w:
                ev_dt = _parse_event_midnight_utc(slug, ttl)
                if ev_dt is not None:
                    lh = (ev_dt.timestamp() - ts) / 3600.0
                    if -48.0 <= lh <= 168.0:
                        lead_hours.append(lh)

    # Dimension 1: Execution fingerprint (Passive Maker vs Active Taker)
    exact_1c_pct = round((exact_int_px / px_total) * 100.0, 1) if px_total > 0 else 0.0
    resting_cids = 0
    total_multi_cids = 0
    for fills in by_cid_prices.values():
        if len(fills) >= 3:
            total_multi_cids += 1
            px_cnt = Counter(f[1] for f in fills)
            top_px, top_n = px_cnt.most_common(1)[0]
            same_ts = [f[0] for f in fills if f[1] == top_px]
            if top_n >= 2 and (max(same_ts) - min(same_ts)) >= 60:
                resting_cids += 1
    resting_limit_ratio = round(resting_cids / total_multi_cids, 3) if total_multi_cids > 0 else 0.0

    # Fallback: include REWARD rows inside `acts` if caller didn't pre-sum them
    if reward_usd <= 0.0:
        reward_usd = round(
            sum(float(to_float(a.get("usdc_size"), 0.0) or 0.0) for a in acts if str(a.get("type") or "").upper() == "REWARD"),
            2,
        )
    if maker_rebate_usd <= 0.0:
        maker_rebate_usd = round(
            sum(float(to_float(a.get("usdc_size"), 0.0) or 0.0) for a in acts if str(a.get("type") or "").upper() == "MAKER_REBATE"),
            2,
        )

    if is_redeem_only or not trd_rows:
        execution_mode = "UNKNOWN"
        execution_label = "📦 仅兑付/待成交"
    elif exact_1c_pct >= 80.0 and (resting_limit_ratio >= 0.35 or reward_usd >= 20.0):
        execution_mode = "MAKER_PASSIVE"
        execution_label = "🧱 被动Maker限价"
    elif exact_1c_pct <= 40.0 and resting_limit_ratio < 0.15:
        execution_mode = "TAKER_SWEEPER"
        execution_label = "⚡ 主动Taker扫盘"
    else:
        execution_mode = "HYBRID"
        execution_label = "🔀 混合执行"

    # Dimension 2: Entry lead-time window
    lead_hours.sort()
    median_lead_hours = round(_pct_val(lead_hours, 0.50), 1) if lead_hours else None
    if median_lead_hours is None:
        lead_window_tag = "-"
    elif median_lead_hours >= 6.0:
        lead_window_tag = "T-1 提前铺网"
    elif median_lead_hours >= 0.0:
        lead_window_tag = "临夜窗口"
    else:
        lead_window_tag = "T-0 当日盘中"

    # Compute weather_ratio_pct BEFORE structure checks (P0-1: 0 buys => 0.0, NEVER 100.0!)
    weather_ratio_pct = round((w_count / len(buy_trades)) * 100.0, 1) if buy_trades else 0.0

    # Dimension 3: Portfolio structure (QUICK_FLIP_NO / DIST_SHIFT_SPREAD / MERGE_ARB)
    dist_shift_events = 0
    for dirs in ev_dir_buckets.values():
        yes_cids, no_cids = dirs["yes"], dirs["no"]
        if yes_cids and no_cids and (yes_cids != no_cids):
            dist_shift_events += 1
    no_buy_cids = {
        str(t.get("condition_id") or t.get("conditionId") or "")
        for t in buy_trades
        if str(t.get("outcome") or "").strip().lower() == "no"
    }
    no_sell_matching = sum(
        1 for t in sell_trades
        if str(t.get("outcome") or "").strip().lower() == "no"
        and str(t.get("condition_id") or t.get("conditionId") or "") in no_buy_cids
    )
    is_quick_flip_no = (
        len(sell_trades) >= 10
        and no_sell_matching >= 5
        and (no_ratio or 0.0) >= 80.0
        and (avg_entry_cents or 0.0) >= 90.0
        and (p50_sell_cents or 0.0) >= 98.0
    )
    if is_redeem_only:
        portfolio_structure = "REDEEM_ONLY"
        portfolio_structure_label = "仅兑付"
    elif is_quick_flip_no:
        portfolio_structure = "QUICK_FLIP_NO"
        portfolio_structure_label = "🔄 96→99¢快转周转"
    elif merge_count >= 3 and weather_ratio_pct >= 50.0:
        portfolio_structure = "MERGE_ARB"
        portfolio_structure_label = "♻️ 链上Merge套利"
    elif dist_shift_events >= 2:
        portfolio_structure = "DIST_SHIFT_SPREAD"
        portfolio_structure_label = "📐 概率平移组合(左NO+右YES)"
    elif (no_ratio or 0.0) >= 85.0 and len(buy_trades) >= 5:
        portfolio_structure = "PURE_NO"
        portfolio_structure_label = "🛡️ 纯NO狙击"
    elif (yes_ratio or 0.0) >= 85.0 and len(buy_trades) >= 5:
        portfolio_structure = "PURE_YES"
        portfolio_structure_label = "🎯 纯YES狙击"
    else:
        portfolio_structure = "SINGLE_LEG"
        portfolio_structure_label = "常规单腿"

    # Dimension 4: Settled event win rate, sample realized ROI & dormancy
    # Guard against truncation bias: weather-only, strict event_slug, drop oldest date, require >=3d old
    # Keep ret==0.0 events older than 3d so losing cities are NEVER dropped (no survivorship bias!)
    cutoff_date = (now_dt - dt.timedelta(days=3)).date()
    ev_cash: dict[str, dict[str, Any]] = defaultdict(lambda: {"cost": 0.0, "ret": 0.0, "date": None})
    seen_event_dates: list[dt.date] = []
    for a in acts:
        es = str(a.get("event_slug") or "")
        ttl = str(a.get("title") or "")
        if not es or not _is_weather_text(ttl, es):
            continue
        at = str(a.get("type") or "TRADE").upper()
        usd = float(
            _safe_float(a.get("usdc_size"), None)
            if _safe_float(a.get("usdc_size"), None) is not None
            else ((_safe_float(a.get("size"), 0.0) or 0.0) * (_safe_float(a.get("price"), 0.0) or 0.0))
        )
        if at == "TRADE":
            if ev_cash[es]["date"] is None:
                ed = _parse_event_midnight_utc(es, ttl)
                if ed is not None:
                    ev_cash[es]["date"] = ed.date()
                    seen_event_dates.append(ed.date())
            side = str(a.get("side") or "").upper()
            if side == "BUY":
                ev_cash[es]["cost"] += usd
            elif side == "SELL":
                ev_cash[es]["ret"] += usd
        elif at == "REDEEM":
            if ev_cash[es]["date"] is None:
                ed = _parse_event_midnight_utc(es, ttl)
                if ed is not None:
                    ev_cash[es]["date"] = ed.date()
                    seen_event_dates.append(ed.date())
            ev_cash[es]["ret"] += usd

    min_date_boundary = min(seen_event_dates) if len(set(seen_event_dates)) >= 2 else None
    settled_list = [
        v for v in ev_cash.values()
        if v["date"] is not None
        and v["date"] < cutoff_date
        and (min_date_boundary is None or v["date"] > min_date_boundary)
        and v["cost"] >= 15.0
    ]
    settled_cities = len(settled_list)
    wins = sum(1 for v in settled_list if v["ret"] > v["cost"])
    tot_cost = sum(v["cost"] for v in settled_list)
    tot_ret = sum(v["ret"] for v in settled_list)
    city_win_rate_pct = round((wins / settled_cities) * 100.0, 1) if settled_cities >= 5 else None
    sample_realized_roi_pct = round(((tot_ret - tot_cost) / tot_cost) * 100.0, 1) if (settled_cities >= 5 and tot_cost > 0) else None

    if last_trade_ts > 0:
        last_trade_date = dt.datetime.fromtimestamp(last_trade_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d")
        days_since_last_trade = max(0, int((now_ts - last_trade_ts) / 86400))
    else:
        last_trade_date = "-"
        days_since_last_trade = 999
    is_dormant = days_since_last_trade >= 14
    legs_per_city = round(sum(len(v) for v in ev_legs.values()) / max(1, len(ev_legs)), 2) if ev_legs else 0.0
    top_utc_hours = [f"{h:02d}Z" for h, _ in hour_counts.most_common(4)]
    nwp_aligned_pct = round((nwp_hits / ts_total) * 100.0, 1) if ts_total > 0 else 0.0

    # Archetype classification (anti-blind-copy warning + redeem/dormant isolation)
    pnl = float(to_float(wallet.get("pnl"), 0.0) or 0.0)
    vol = float(to_float(wallet.get("volume"), 0.0) or 0.0)
    roi = (pnl / max(1.0, vol)) * 100.0

    active_pos = [p for p in pos_rows if (to_float(p.get("current_value"), 0.0) or 0.0) >= 5.0]
    by_cid: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    sports_pos = 0
    early_win_pos = 0
    total_open_upnl = 0.0
    for p in active_pos:
        cid = str(p.get("condition_id") or p.get("conditionId") or "")
        out = str(p.get("outcome") or "").strip().lower()
        if cid and out in ("yes", "no"):
            by_cid[cid][out] = p
        tl = (str(p.get("title") or "") + " " + str(p.get("event_title") or "")).lower()
        if any(kw in tl for kw in SPORTS_KEYWORDS):
            sports_pos += 1
        avg_p = float(to_float(p.get("avg_price"), 0.0) or 0.0)
        ppnl = float(to_float(p.get("percent_pnl"), 0.0) or 0.0)
        if 0 < avg_p <= 0.15 and ppnl >= 100.0:
            early_win_pos += 1
        cur_val = float(to_float(p.get("current_value"), 0.0) or 0.0)
        cost_basis = (to_float(p.get("current_size"), 0.0) or 0.0) * avg_p
        if cost_basis > 0:
            total_open_upnl += cur_val - cost_basis

    has_5050_split = False
    for sides_map in by_cid.values():
        if "yes" in sides_map and "no" in sides_map:
            py = float(to_float(sides_map["yes"].get("avg_price"), 0.0) or 0.0)
            pn = float(to_float(sides_map["no"].get("avg_price"), 0.0) or 0.0)
            vy = float(to_float(sides_map["yes"].get("current_value"), 0.0) or 0.0)
            vn = float(to_float(sides_map["no"].get("current_value"), 0.0) or 0.0)
            if 0.42 <= py <= 0.58 and 0.42 <= pn <= 0.58 and vy >= 5000.0 and vn >= 5000.0:
                has_5050_split = True
                break

    crypto_barrier_cnt = 0
    crypto_updown_cnt = 0
    for t in buy_trades:
        tl = str(t.get("title") or "").lower()
        if any(k in tl for k in ("between", "reach", "dip", "above", "below")):
            crypto_barrier_cnt += 1
        if "up or down" in tl:
            crypto_updown_cnt += 1
    cat_upper = str(wallet.get("_category") or "").upper()
    buy_n = max(1, len(buy_trades))

    sports_ratio = (sports_pos / len(active_pos)) if active_pos else 0.0
    is_warning_hedge = False
    if is_redeem_only:
        archetype = "REDEEM_FARM"
        archetype_label = "📦 仅兑付/无主动买入·隔离"
    elif has_5050_split or (vol >= 10_000_000.0 and roi < 5.0):
        archetype = "MM_HEDGE"
        archetype_label = "⚠️ 机构50/50做市对冲·勿盲跟"
        is_warning_hedge = True
    elif sports_ratio >= 0.40 and (vol >= 500_000.0 or (pnl > 0 and total_open_upnl < -0.5 * pnl)):
        archetype = "SPORTS_CROSS_HEDGE"
        archetype_label = "⚠️ 疑似跨所体育对冲·勿盲跟"
        is_warning_hedge = True
    elif cat_upper == "WEATHER" and (is_dormant or (len(buy_trades) >= 10 and weather_ratio_pct < 30.0)):
        archetype = "RETIRED_OR_PIVOTED"
        archetype_label = "💤 休眠或已转非天气赛道"
    elif weather_ratio_pct >= 75.0 and low_cnt > high_cnt and low_cnt >= 10:
        archetype = "WEATHER_TMIN_PRO"
        archetype_label = "🌙 最低温蓝海专精"
    elif weather_ratio_pct >= 75.0 and avg_entry_cents is not None and avg_entry_cents >= 95.0:
        archetype = "METAR_SWEEPER"
        archetype_label = "⚡ 99¢ METAR扫尾派"
    elif (
        weather_ratio_pct >= 75.0
        and no_ratio is not None
        and no_ratio >= 85.0
        and avg_entry_cents is not None
        and avg_entry_cents < 95.0
    ):
        archetype = "WEATHER_PURE_NO"
        archetype_label = "🛡️ 纯血高胜率NO狙击"
    elif weather_ratio_pct >= 75.0:
        archetype = "WEATHER_MODEL_PRO"
        archetype_label = "🌤️ 气象模型纯血派"
    elif cat_upper == "CRYPTO" and (crypto_updown_cnt / buy_n) >= 0.50:
        archetype = "CRYPTO_UPDOWN"
        archetype_label = "⏱️ 加密短周期波动派"
    elif cat_upper == "CRYPTO" and no_ratio is not None and no_ratio >= 75.0 and avg_entry_cents is not None and avg_entry_cents < 95.0:
        archetype = "CRYPTO_PURE_NO"
        archetype_label = "🛡️ 加密错价NO收割"
    elif cat_upper == "CRYPTO" and (crypto_barrier_cnt / buy_n) >= 0.60:
        archetype = "CRYPTO_BARRIER_PRO"
        archetype_label = "📊 加密期权障碍定价派"
    elif early_win_pos >= 2:
        archetype = "EARLY_ASYMMETRIC"
        archetype_label = "🎯 早期低价潜伏巨鲸"
    else:
        archetype = "DIRECTIONAL_WHALE"
        archetype_label = "🧭 综合方向巨鲸"

    # 6-Dimension Institutional Value Scorecard (summary badge)
    if is_warning_hedge:
        v_grade, v_tail, v_sum = "WARN", "未知(对冲)", "对手腿疑在外盘或50/50做市，禁止单腿盲跟"
    elif archetype in ("REDEEM_FARM", "RETIRED_OR_PIVOTED"):
        v_grade, v_tail, v_sum = "C", "失效", "仅兑付或已休眠/转赛道，仅作历史档案对照"
    elif avg_entry_cents is not None and avg_entry_cents >= 95.0:
        v_grade, v_tail, v_sum = "C", "高(左尾)", "高胜率低盈亏比扫尾，单次黑天鹅回吐极大"
    elif archetype in ("CRYPTO_BARRIER_PRO", "CRYPTO_PURE_NO", "WEATHER_TMIN_PRO") and roi >= 25.0:
        v_grade, v_tail, v_sum = "S", "低–中", "有外部客观定价锚、高ROI且低雷同"
    elif archetype in ("WEATHER_PURE_NO", "WEATHER_MODEL_PRO", "EARLY_ASYMMETRIC") and (roi >= 20.0 or (execution_mode == "MAKER_PASSIVE" and reward_usd >= 100.0)):
        v_grade, v_tail, v_sum = "A", "中", "具备可学习结构优势，适合观察复刻DNA"
    elif archetype == "CRYPTO_UPDOWN":
        v_grade, v_tail, v_sum = "C", "高(延迟)", "短周期延迟极度敏感，不适合低频云端作业"
    else:
        v_grade, v_tail, v_sum = "B", "中", "常规盈利样本，需继续累积30天稳定性"

    if cat_upper in ("CRYPTO", "OVERALL", "TECH"):
        cap_tier = "高($1k+)"
    elif execution_mode == "MAKER_PASSIVE" or median_trade_usd >= 50.0:
        cap_tier = "中($100+)"
    else:
        cap_tier = "浅($10–$50)"

    value_score = {
        "grade": v_grade,
        "capacity_tier": cap_tier,
        "tail_risk": v_tail,
        "summary_cn": v_sum,
    }

    if avg_entry_cents is None:
        style_tag = "长线持仓/待观察"
    elif avg_entry_cents < 35.0:
        style_tag = "低价高赔率狙击手"
    elif avg_entry_cents <= 65.0:
        style_tag = "中段赔率价值派"
    elif avg_entry_cents < 95.0:
        style_tag = "高确定性错价派"
    else:
        style_tag = "99¢ 死档扫尾派"

    return {
        "style_tag": style_tag,
        "archetype": archetype,
        "archetype_label": archetype_label,
        "is_warning_hedge": is_warning_hedge,
        "is_redeem_only": is_redeem_only,
        "is_dormant": is_dormant,
        "last_trade_date": last_trade_date,
        "days_since_last_trade": days_since_last_trade,
        "execution_mode": execution_mode,
        "execution_label": execution_label,
        "exact_1c_pct": exact_1c_pct,
        "resting_limit_ratio": resting_limit_ratio,
        "reward_usd": round(reward_usd, 2),
        "maker_rebate_usd": round(maker_rebate_usd, 2),
        "median_lead_hours": median_lead_hours,
        "lead_window_tag": lead_window_tag,
        "portfolio_structure": portfolio_structure,
        "portfolio_structure_label": portfolio_structure_label,
        "dist_shift_events": dist_shift_events,
        "merge_count": merge_count,
        "settled_cities": settled_cities,
        "city_win_rate_pct": city_win_rate_pct,
        "sample_realized_roi_pct": sample_realized_roi_pct,
        "value_score": value_score,
        "no_ratio_pct": no_ratio,
        "yes_ratio_pct": yes_ratio,
        "avg_entry_cents": avg_entry_cents,
        "p25_price_cents": p25_price,
        "p50_price_cents": p50_price,
        "p75_price_cents": p75_price,
        "avg_trade_usd": avg_trade_usd,
        "median_trade_usd": median_trade_usd,
        "p25_trade_usd": p25_trade_usd,
        "p90_trade_usd": p90_trade_usd,
        "legs_per_city": legs_per_city,
        "weather_ratio_pct": weather_ratio_pct,
        "highest_temp_count": high_cnt,
        "lowest_temp_count": low_cnt,
        "top_utc_hours": top_utc_hours,
        "nwp_aligned_pct": nwp_aligned_pct,
        "buy_count": len(buy_trades),
        "sell_count": len(sell_trades),
    }


def _synthesize_member_role_cn(dna: dict[str, Any]) -> str:
    if dna.get("is_redeem_only"):
        return "仅兑付归档号"
    hi = int(dna.get("highest_temp_count") or 0)
    lo = int(dna.get("lowest_temp_count") or 0)
    temp_s = "最低温蓝海" if lo > hi and lo >= 10 else ("最高温" if hi >= 10 else "综合天气")
    mlh = dna.get("median_lead_hours")
    lead_s = "T-1" if (mlh is not None and mlh >= 6.0) else ("T-0" if (mlh is not None and mlh < 0.0) else "全时段")
    if dna.get("execution_mode") == "MAKER_PASSIVE":
        exec_s = "被动Maker"
    elif dna.get("execution_mode") == "TAKER_SWEEPER":
        exec_s = "主动Taker"
    else:
        exec_s = "混合执行"
    dir_s = "纯YES " if (dna.get("yes_ratio_pct") or 0) >= 92.0 else ("纯NO " if (dna.get("no_ratio_pct") or 0) >= 92.0 else "")
    dorm_s = "(休眠/停机)" if dna.get("is_dormant") else ""
    if dna.get("portfolio_structure") == "MERGE_ARB":
        return f"{temp_s} Merge套利{dorm_s}"
    if (dna.get("avg_entry_cents") or 100.0) < 20.0 and dna.get("is_dormant"):
        return f"{temp_s} 低价实验号{dorm_s}"
    return f"{temp_s} {lead_s} {dir_s}{exec_s}{dorm_s}".replace("  ", " ")


def _build_family_dossiers(
    month_rows: list[dict[str, Any]],
    all_rows: list[dict[str, Any]],
    activity_cache: dict[str, list[dict[str, Any]]],
    reward_cache: dict[str, tuple[float, float]],
    weather_profiles: list[dict[str, Any]],
    tracker: dict[str, Any],
    now_utc: dt.datetime,
    deadline: float | None = None,
) -> list[dict[str, Any]]:
    """100% dynamic automated family discovery & forensic autopsy (zero manual seeds)."""
    wp_by_addr = {p["user_id"]: p for p in weather_profiles}
    all_by_addr = {str(r.get("user_id") or "").lower(): r for r in all_rows if r.get("user_id")}
    month_by_addr = {str(r.get("user_id") or "").lower(): r for r in month_rows if r.get("user_id")}

    # 1. Discover candidate root prefixes dynamically from Month Top 150 + All-Time Top 100
    prefix_counts: dict[str, set[str]] = defaultdict(set)
    prefix_display: dict[str, str] = {}
    prefix_score: dict[str, float] = defaultdict(float)

    for src_w, rows in ((1.5, month_rows), (1.0, all_rows)):
        for r in rows:
            uid = str(r.get("user_id") or "").lower()
            nm = str(r.get("user_name") or "").strip()
            pref = _root_prefix(nm)
            if not uid or len(pref) < 5 or pref in GENERIC_PREFIXES:
                continue
            prefix_counts[pref].add(uid)
            prefix_display.setdefault(pref, re.sub(r"[-_.\s]*\d+$", "", nm).strip() or pref)
            prefix_score[pref] += max(0.0, float(to_float(r.get("pnl"), 0.0) or 0.0)) * src_w

    # Exclude prefixes whose already-probed members are purely REDEEM_FARM (e.g. rocky42001..25)
    cand_prefixes: list[str] = []
    multi_prefs = [p for p, addrs in prefix_counts.items() if len(addrs) >= 2]
    multi_prefs.sort(key=lambda p: -prefix_score[p])
    for p in multi_prefs:
        sample_dps = [wp_by_addr[a] for a in prefix_counts[p] if a in wp_by_addr]
        if sample_dps and all(d["dna"].get("is_redeem_only") or d["dna"].get("archetype") == "RETIRED_OR_PIVOTED" for d in sample_dps):
            continue
        cand_prefixes.append(p)

    # Also probe top 8 active pure-weather leaders (len>=7) to catch hidden sibling farms
    active_leads = [
        p for p in weather_profiles
        if not p["dna"].get("is_redeem_only")
        and p["dna"].get("archetype") != "RETIRED_OR_PIVOTED"
        and p["dna"].get("weather_ratio_pct", 0.0) >= 75.0
        and p["rank"] <= 50
    ]
    active_leads.sort(key=lambda x: -x["pnl_30d"])
    for p in active_leads[:8]:
        pref = _root_prefix(p["user_name"])
        if len(pref) >= 7 and pref not in GENERIC_PREFIXES and pref not in cand_prefixes:
            cand_prefixes.append(pref)

    cand_prefixes = cand_prefixes[:10]
    if not cand_prefixes:
        return []

    # 2. Expand each candidate prefix via Gamma public-search (parallel, max_workers=6)
    expanded: dict[str, dict[str, dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(_search_gamma_profiles, prefix_display.get(pref, pref)): pref for pref in cand_prefixes}
        for fut in as_completed(futs):
            pref = futs[fut]
            members: dict[str, dict[str, Any]] = {}
            for uid in prefix_counts.get(pref, set()):
                base_r = month_by_addr.get(uid) or all_by_addr.get(uid) or {}
                members[uid] = {"user_id": uid, "user_name": str(base_r.get("user_name") or uid[:10])}
            try:
                for hit in fut.result():
                    members[hit["user_id"]] = hit
            except Exception:
                pass
            if len(members) >= 2:
                expanded[pref] = members

    if not expanded:
        return []

    # Keep top 4 families by leaderboard combined PnL (max 6 members each, sorted by leaderboard PnL/presence!)
    ranked_fams = sorted(expanded.items(), key=lambda kv: -prefix_score.get(kv[0], 0.0))[:4]
    dormant_cache: dict[str, dict[str, Any]] = tracker.setdefault("_dormant_family_cache", {})
    now_iso = now_utc.isoformat()

    def _profile_member(pref: str, mem: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        if deadline is not None and time.monotonic() > deadline:
            return None, None
        addr = mem["user_id"]
        cached = dormant_cache.get(addr)
        if isinstance(cached, dict) and cached.get("cached_at"):
            try:
                age_d = (now_utc - dt.datetime.fromisoformat(cached["cached_at"])).total_seconds() / 86400.0
                if age_d < 7.0 and isinstance(cached.get("record"), dict) and "buy_count" in cached["record"]:
                    return cached["record"], None
            except Exception:
                pass

        acts = activity_cache.get(addr)
        if acts is None:
            acts = _fetch_activity(addr, max_rows=300)
        all_r = all_by_addr.get(addr) or _fetch_user_lb_row(addr, "WEATHER", "all") or {}
        mon_r = month_by_addr.get(addr) or _fetch_user_lb_row(addr, "WEATHER", "month") or {}
        meta = _fetch_profile_meta(addr)
        rw_usd, rb_usd = reward_cache.get(addr) or _fetch_reward_totals(addr, now_utc=now_utc)

        lb_stub = {"_category": "WEATHER", "pnl": mon_r.get("pnl") or all_r.get("pnl") or 0.0, "volume": mon_r.get("volume") or all_r.get("volume") or 0.0}
        dna = _compute_wallet_dna(acts, [], lb_stub, reward_usd=rw_usd, maker_rebate_usd=rb_usd, now_utc=now_utc)

        pnl_all = round(float(_safe_float(all_r.get("pnl"), 0.0) or 0.0), 0)
        vol_all = round(float(_safe_float(all_r.get("volume"), 0.0) or 0.0), 0)
        roi_all = round((pnl_all / vol_all) * 100.0, 2) if vol_all > 0 else 0.0
        pnl_30d = round(float(_safe_float(mon_r.get("pnl"), 0.0) or 0.0), 0)
        vol_30d = round(float(_safe_float(mon_r.get("volume"), 0.0) or 0.0), 0)
        roi_30d = round((pnl_30d / vol_30d) * 100.0, 2) if vol_30d > 0 else 0.0
        created_raw = str(meta.get("createdAt") or "")
        created_at = created_raw[:10] if len(created_raw) >= 10 else "-"

        if dna["days_since_last_trade"] >= 30:
            status_tag = "停机档案"
        elif dna["is_dormant"]:
            status_tag = "近期休眠"
        else:
            status_tag = "活跃"

        rec = {
            "user_id": addr,
            "user_name": str(meta.get("name") or mem["user_name"] or addr[:10]),
            "profile_url": f"https://polymarket.com/profile/{addr}",
            "created_at": created_at,
            "status_tag": status_tag,
            "role_cn": _synthesize_member_role_cn(dna),
            "pnl_all": pnl_all,
            "vol_all": vol_all,
            "roi_all_pct": roi_all,
            "pnl_30d": pnl_30d,
            "roi_30d_pct": roi_30d,
            "execution_mode": dna["execution_mode"],
            "execution_label": dna["execution_label"],
            "exact_1c_pct": dna["exact_1c_pct"],
            "resting_limit_ratio": dna["resting_limit_ratio"],
            "median_lead_hours": dna["median_lead_hours"],
            "lead_window_tag": dna["lead_window_tag"],
            "portfolio_structure": dna["portfolio_structure"],
            "portfolio_structure_label": dna["portfolio_structure_label"],
            "settled_cities": dna["settled_cities"],
            "city_win_rate_pct": dna["city_win_rate_pct"],
            "sample_realized_roi_pct": dna["sample_realized_roi_pct"],
            "reward_usd": dna["reward_usd"],
            "maker_rebate_usd": dna["maker_rebate_usd"],
            "highest_temp_count": dna["highest_temp_count"],
            "lowest_temp_count": dna["lowest_temp_count"],
            "buy_count": dna["buy_count"],
            "weather_ratio_pct": dna["weather_ratio_pct"],
            "is_redeem_only": dna["is_redeem_only"],
            "is_dormant": dna["is_dormant"],
            "last_trade_date": dna["last_trade_date"],
        }
        cache_update = None
        if dna["days_since_last_trade"] >= 30 and dna["last_trade_date"] != "-":
            cache_update = {"addr": addr, "cached_at": now_iso, "record": rec}
        elif addr in reward_cache:
            pass
        rec["_rw_pair"] = (rw_usd, rb_usd)
        return rec, cache_update

    dossiers: list[dict[str, Any]] = []
    tasks: list[tuple[str, dict[str, Any]]] = []
    for pref, mems in ranked_fams:
        sorted_mems = sorted(
            mems.values(),
            key=lambda x: (
                -int(x["user_id"] in month_by_addr or x["user_id"] in all_by_addr),
                -float(_safe_float((all_by_addr.get(x["user_id"]) or month_by_addr.get(x["user_id"]) or {}).get("pnl"), 0.0) or 0.0),
                x["user_name"],
            ),
        )[:6]
        for m in sorted_mems:
            tasks.append((pref, m))

    fam_results: dict[str, list[dict[str, Any]]] = defaultdict(list)
    pending_cache_updates: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(_profile_member, pref, m): pref for pref, m in tasks}
        for fut in as_completed(futs):
            pref = futs[fut]
            try:
                rec, c_upd = fut.result()
                if rec:
                    rw_pair = rec.pop("_rw_pair", None)
                    if rw_pair is not None:
                        reward_cache[rec["user_id"]] = rw_pair
                    fam_results[pref].append(rec)
                if c_upd:
                    pending_cache_updates.append(c_upd)
            except Exception:
                continue

    # Main-thread mutation only (fixes P1-4 thread safety!)
    for upd in pending_cache_updates:
        dormant_cache[upd["addr"]] = {"cached_at": upd["cached_at"], "record": upd["record"]}

    for pref, mem_list in fam_results.items():
        if len(mem_list) < 2:
            continue
        # P0-1 fix: require >=1 active pure-weather member with >=5 real buys (excludes aenews/empty accounts!)
        genuine = [
            m for m in mem_list
            if not m["is_redeem_only"]
            and int(m.get("buy_count") or 0) >= 5
            and m["weather_ratio_pct"] >= 60.0
            and not m["is_dormant"]
        ]
        if not genuine:
            continue
        mem_list.sort(key=lambda m: (m["created_at"] if m["created_at"] != "-" else "9999-99-99", m["user_name"]))
        comb_all = round(sum(m["pnl_all"] for m in mem_list), 0)
        comb_30d = round(sum(m["pnl_30d"] for m in mem_list), 0)
        comb_vol = round(sum(m["vol_all"] for m in mem_list), 0)
        comb_rw = round(sum(m["reward_usd"] + m["maker_rebate_usd"] for m in mem_list), 2)
        active_cnt = sum(1 for m in mem_list if not m["is_dormant"])
        maker_cnt = sum(1 for m in mem_list if m["execution_mode"] == "MAKER_PASSIVE")
        taker_cnt = sum(1 for m in mem_list if m["execution_mode"] == "TAKER_SWEEPER")
        tmin_cnt = sum(1 for m in mem_list if m["lowest_temp_count"] > m["highest_temp_count"] and m["lowest_temp_count"] >= 10)
        summary_parts = [f"共 {len(mem_list)} 号（{active_cnt} 活跃）"]
        if maker_cnt or taker_cnt:
            summary_parts.append(f"含 {maker_cnt} 被动Maker / {taker_cnt} 主动Taker")
        if tmin_cnt:
            summary_parts.append(f"专设 {tmin_cnt} 个最低温蓝海号")
        if comb_rw >= 50:
            summary_parts.append(f"近期官方奖励+返佣 ${comb_rw:,.0f}")
        dossiers.append(
            {
                "prefix": pref,
                "family_name": prefix_display.get(pref, pref),
                "member_count": len(mem_list),
                "active_count": active_cnt,
                "combined_pnl_all_time": comb_all,
                "combined_pnl_30d": comb_30d,
                "combined_vol_all_time": comb_vol,
                "combined_roi_all_pct": round((comb_all / comb_vol) * 100.0, 2) if comb_vol > 0 else 0.0,
                "combined_reward_usd": comb_rw,
                "summary_cn": " · ".join(summary_parts),
                "members": mem_list,
            }
        )

    dossiers.sort(key=lambda d: -d["combined_pnl_all_time"])
    return dossiers


def _build_city_xray(pos_rows: list[dict[str, Any]], max_events: int = 5) -> list[dict[str, Any]]:
    """Group active positions by event_title & detect cross-time YES+NO < $1.00 synthetic locks."""
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in pos_rows:
        cur_sz = to_float(p.get("current_size"), 0.0) or 0.0
        cur_val = to_float(p.get("current_value"), 0.0) or 0.0
        if cur_sz <= 0 or cur_val < 5.0:
            continue
        ev_title = str(p.get("event_title") or p.get("title") or "").strip()[:120]
        grouped[ev_title].append(p)

    xray: list[dict[str, Any]] = []
    for ev_title, rows in grouped.items():
        legs = []
        by_cid: dict[str, dict[str, tuple[float, float]]] = defaultdict(dict)
        total_val = 0.0
        for p in rows:
            out = str(p.get("outcome") or "").strip()
            avg_c = round((to_float(p.get("avg_price"), 0.0) or 0.0) * 100.0, 1)
            cur_c = round((to_float(p.get("current_price"), 0.0) or 0.0) * 100.0, 1)
            cur_sz = to_float(p.get("current_size"), 0.0) or 0.0
            val = round(to_float(p.get("current_value"), 0.0) or 0.0, 0)
            ppnl = round(to_float(p.get("percent_pnl"), 0.0) or 0.0, 1)
            cid = str(p.get("condition_id") or p.get("conditionId") or "")
            if cid and out.lower() in ("yes", "no") and avg_c > 0 and cur_sz > 0:
                by_cid[cid][out.lower()] = (avg_c, cur_sz)
            total_val += val
            legs.append(
                {
                    "outcome": out,
                    "bucket": _extract_bucket_label(str(p.get("title") or ""), ev_title),
                    "avg_price": avg_c,
                    "current_price": cur_c,
                    "current_value": val,
                    "percent_pnl": ppnl,
                }
            )
        legs.sort(key=lambda x: -x["current_value"])

        has_lock = False
        best_lock_cost = None
        best_lock_roi = None
        for sides in by_cid.values():
            if "yes" in sides and "no" in sides:
                py, sy = sides["yes"]
                pn, sn = sides["no"]
                cost = py + pn
                if 1.0 < cost < 98.0 and min(sy, sn) >= 0.25 * max(sy, sn):
                    if best_lock_cost is None or cost < best_lock_cost:
                        has_lock = True
                        best_lock_cost = round(cost, 1)
                        best_lock_roi = round((100.0 / cost - 1.0) * 100.0, 1)

        xray.append(
            {
                "event_title": ev_title,
                "leg_count": len(legs),
                "total_value": round(total_val, 0),
                "is_multi_bucket_spread": len(legs) >= 2,
                "has_synthetic_lock": has_lock,
                "lock_cost_cents": best_lock_cost,
                "locked_roi_pct": best_lock_roi,
                "legs": legs[:6],
            }
        )

    xray.sort(key=lambda x: (-int(x["has_synthetic_lock"]), -x["total_value"]))
    return xray[:max_events]


def _are_dna_compatible(pa: dict[str, Any], pb: dict[str, Any]) -> bool:
    """Reject chaining heterogeneous bots caught in the same 06Z NWP rush hour."""
    da, db = pa.get("dna") or {}, pb.get("dna") or {}
    wa = float(da.get("weather_ratio_pct") or 0.0)
    wb = float(db.get("weather_ratio_pct") or 0.0)
    if min(wa, wb) < 70.0:
        return False
    ea, eb = da.get("avg_entry_cents"), db.get("avg_entry_cents")
    if ea is not None and eb is not None and abs(float(ea) - float(eb)) > 25.0:
        return False
    sa, ba = int(da.get("sell_count") or 0), int(da.get("buy_count") or 0)
    sb, bb = int(db.get("sell_count") or 0), int(db.get("buy_count") or 0)
    sra = sa / max(1, ba + sa)
    srb = sb / max(1, bb + sb)
    if (sra >= 0.30 and srb <= 0.05) or (srb >= 0.30 and sra <= 0.05):
        return False
    return True


def _detect_sybil_clusters(profiles: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Detect tight multi-wallet Sybil clusters while blocking 06Z rush-hour hairballs & >=95c METAR races."""
    active_profiles = [p for p in profiles if not p["dna"].get("is_redeem_only")]
    by_addr = {p["user_id"]: p for p in active_profiles}
    mid_events: dict[tuple[str, str, str], list[tuple[int, str, float, float, str, str]]] = defaultdict(list)
    high_events: dict[tuple[str, str, str], list[tuple[int, str, float, float, str]]] = defaultdict(list)

    for p in active_profiles:
        addr = p["user_id"]
        for t in p["trades"]:
            cid = str(t.get("condition_id") or t.get("conditionId") or "")
            if not cid:
                continue
            out = str(t.get("outcome") or "").strip()
            side = str(t.get("side") or "").upper()
            ts = _safe_ts(t.get("timestamp"))
            price = float(to_float(t.get("price"), 0.0) or 0.0)
            usd = float(to_float(t.get("usdc_size"), None) if to_float(t.get("usdc_size"), None) is not None else (price * float(to_float(t.get("size"), 0.0) or 0.0)))
            ttl = str(t.get("title") or "")
            if ts <= 0 or price <= 0:
                continue
            if 0.05 <= price <= 0.92:
                mid_events[(cid, out, side)].append((ts, addr, price, usd, ttl[:56], _extract_city_key(ttl)))
            elif price >= 0.95:
                high_events[(cid, out, side)].append((ts, addr, price, usd, ttl[:56]))

    # Tightened mid-price co-timing window: <= 3s (blocks 06Z NWP rush-hour coincidences!)
    mid_hits: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for (cid, out, side), evs in mid_events.items():
        evs.sort(key=lambda x: x[0])
        for i in range(len(evs)):
            for j in range(i + 1, len(evs)):
                dt_s = evs[j][0] - evs[i][0]
                if dt_s > 3:
                    break
                a, b = evs[i][1], evs[j][1]
                if a == b:
                    continue
                pair = tuple(sorted([a, b]))
                mid_hits[pair].append(
                    {
                        "dt_s": dt_s,
                        "cid": cid,
                        "city": evs[i][5],
                        "outcome": out,
                        "side": side,
                        "title": evs[i][4],
                        "p_a": round(evs[i][2] * 100.0, 1),
                        "p_b": round(evs[j][2] * 100.0, 1),
                        "usd_a": round(evs[i][3], 0),
                        "usd_b": round(evs[j][3], 0),
                    }
                )

    high_hit_pairs: dict[tuple[str, str], set[str]] = defaultdict(set)
    for (cid, out, side), evs in high_events.items():
        evs.sort(key=lambda x: x[0])
        for i in range(len(evs)):
            for j in range(i + 1, len(evs)):
                if evs[j][0] - evs[i][0] > 30:
                    break
                a, b = evs[i][1], evs[j][1]
                if a != b:
                    high_hit_pairs[tuple(sorted([a, b]))].add(cid)

    metar_race_addrs: set[str] = set()
    metar_race_hits = 0
    for (a, b), cids in high_hit_pairs.items():
        if len(cids) >= 3:
            metar_race_addrs.add(a)
            metar_race_addrs.add(b)
            metar_race_hits += len(cids)
    metar_race_group = {
        "members": sorted([by_addr[a]["user_name"] for a in metar_race_addrs if a in by_addr]),
        "hit_market_pairs": metar_race_hits,
        "explanation_cn": (
            "已自动隔离 ≥95¢ 档位 30 秒内同抢群体与 06Z NWP 发报早高峰异构碰撞："
            "仅保留同构策略在 ≤3s 内跨多城高频同步的真集群。"
        ),
    }

    edges: dict[tuple[str, str], set[str]] = defaultdict(set)
    edge_weights: dict[tuple[str, str], int] = {}
    pair_cid_sets: dict[tuple[str, str], set[str]] = {}
    pair_uniq_cids: dict[tuple[str, str], int] = {}
    pair_med_dt: dict[tuple[str, str], int] = {}
    pair_cotrades: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    pair_all_dts: dict[tuple[str, str], list[int]] = defaultdict(list)

    for pair, hits in mid_hits.items():
        a, b = pair
        if a not in by_addr or b not in by_addr:
            continue
        if not _are_dna_compatible(by_addr[a], by_addr[b]):
            continue
        uniq_cids = {h["cid"] for h in hits}
        uniq_cities = {h["city"] for h in hits}
        dts = sorted(h["dt_s"] for h in hits)
        med_dt = dts[len(dts) // 2] if dts else 99
        strong_broad = len(uniq_cids) >= 4 and len(uniq_cities) >= 3 and len(hits) >= 6
        tight_sync = len(uniq_cids) >= 3 and len(uniq_cities) >= 2 and med_dt <= 1 and len(hits) >= 5
        if strong_broad or tight_sync:
            edges[pair].add("mid_cotime")
            edge_weights[pair] = len(uniq_cids) * 10 + len(hits)
            pair_cid_sets[pair] = uniq_cids
            pair_uniq_cids[pair] = len(uniq_cids)
            pair_med_dt[pair] = med_dt
            pair_all_dts[pair] = dts
            pair_cotrades[pair] = sorted(hits, key=lambda x: x["dt_s"])[:4]

    for i in range(len(active_profiles)):
        for j in range(i + 1, len(active_profiles)):
            pa, pb = active_profiles[i], active_profiles[j]
            a, b = pa["user_id"], pb["user_id"]
            pair = tuple(sorted([a, b]))

            na = _root_prefix(pa["user_name"])
            nb = _root_prefix(pb["user_name"])
            if len(na) >= 6 and na == nb and na not in GENERIC_PREFIXES:
                edges[pair].add("name_farm")
                edge_weights[pair] = edge_weights.get(pair, 0) + 100

            da, db = pa["dna"], pb["dna"]
            ea, eb = da.get("avg_entry_cents"), db.get("avg_entry_cents")
            ma, mb = da.get("median_trade_usd") or 0.0, db.get("median_trade_usd") or 0.0
            same_mode_or_merge = (
                (da.get("execution_mode") and da.get("execution_mode") == db.get("execution_mode"))
                or (int(da.get("merge_count") or 0) >= 5 and int(db.get("merge_count") or 0) >= 5)
            )
            if (
                _are_dna_compatible(pa, pb)
                and da.get("weather_ratio_pct", 0) >= 85.0
                and db.get("weather_ratio_pct", 0) >= 85.0
                and ea is not None
                and eb is not None
                and ea < 92.0
                and eb < 92.0
                and ma >= 10.0
                and mb >= 10.0
                and abs(ea - eb) <= 3.0
                and 0.70 <= (ma / mb) <= 1.43
                and abs(pa["roi_pct"] - pb["roi_pct"]) <= 4.0
                and same_mode_or_merge
            ):
                edges[pair].add("twin_dna")
                edge_weights[pair] = edge_weights.get(pair, 0) + 25

    # Partition into (a) exact connected components for named sibling farms, and
    # (b) greedy dense-clique clusters for behavioral edges (breaks transitive hairballs!)
    raw_comps: list[set[str]] = []
    assigned: set[str] = set()

    # Phase 1: named sibling farms (always grouped cleanly)
    name_adj: dict[str, set[str]] = defaultdict(set)
    for (a, b), rs in edges.items():
        if "name_farm" in rs:
            name_adj[a].add(b)
            name_adj[b].add(a)
    for node in name_adj:
        if node in assigned:
            continue
        comp: set[str] = set()
        stack = [node]
        comp.add(node)
        while stack:
            cur = stack.pop()
            for nxt in name_adj[cur]:
                if nxt not in comp and nxt not in assigned:
                    comp.add(nxt)
                    stack.append(nxt)
        if len(comp) >= 2:
            raw_comps.append(comp)
            assigned |= comp

    # Phase 2: greedy dense clusters for mid_cotime / twin_dna
    behav_edges = [
        (edge_weights.get(p, 0), p)
        for p, rs in edges.items()
        if "name_farm" not in rs and p[0] not in assigned and p[1] not in assigned
    ]
    behav_edges.sort(key=lambda x: -x[0])

    adj_behav: dict[str, set[str]] = defaultdict(set)
    for _, (a, b) in behav_edges:
        adj_behav[a].add(b)
        adj_behav[b].add(a)

    for _, (u, v) in behav_edges:
        if u in assigned or v in assigned:
            continue
        comp = {u, v}
        while True:
            cands: set[str] = set()
            for m in comp:
                for nxt in adj_behav.get(m, ()):
                    if nxt not in comp and nxt not in assigned:
                        cands.add(nxt)
            best_w = None
            best_score = -1
            for w in cands:
                # Must be DNA-compatible with ALL current members of comp
                if not all(_are_dna_compatible(by_addr[w], by_addr[m]) for m in comp if w in by_addr and m in by_addr):
                    continue
                direct_links = [tuple(sorted([w, m])) for m in comp if tuple(sorted([w, m])) in edges]
                req_links = max(2, math.ceil(0.5 * len(comp)))
                has_dense = len(direct_links) >= req_links
                has_super_triangle_edge = (
                    len(comp) == 2
                    and any(pair_uniq_cids.get(lk, 0) >= 6 and pair_med_dt.get(lk, 99) <= 1 for lk in direct_links)
                )
                if has_dense or has_super_triangle_edge:
                    sc = sum(edge_weights.get(lk, 0) for lk in direct_links)
                    if sc > best_score:
                        best_score = sc
                        best_w = w
            if best_w is None:
                break
            comp.add(best_w)
        if len(comp) >= 2:
            raw_comps.append(comp)
            assigned |= comp

    clusters: list[dict[str, Any]] = []
    for comp_set in raw_comps:
        comp_reasons: set[str] = set()
        samples: list[dict[str, Any]] = []
        all_dts: list[int] = []
        uniq_m_set: set[str] = set()
        for (a, b), rs in edges.items():
            if a in comp_set and b in comp_set:
                comp_reasons |= rs
                cts = pair_cotrades.get((a, b), [])
                samples.extend(cts)
                uniq_m_set.update(pair_cid_sets.get((a, b), set()))
                all_dts.extend(pair_all_dts.get((a, b), []))
        samples.sort(key=lambda x: x["dt_s"])

        members = [by_addr[a] for a in comp_set if a in by_addr]
        members.sort(key=lambda m: -m["pnl_30d"])
        combined_pnl = round(sum(m["pnl_30d"] for m in members), 0)
        combined_vol = round(sum(m["volume_30d"] for m in members), 0)

        if "mid_cotime" in comp_reasons:
            c_type = "多钱包并发矩阵"
        elif "name_farm" in comp_reasons:
            c_type = "明牌编号分号农场"
        else:
            c_type = "孪生DNA机器人群"

        reason_parts = []
        if "mid_cotime" in comp_reasons:
            dts = sorted(all_dts) if all_dts else sorted(s["dt_s"] for s in samples)
            med_dt = dts[len(dts) // 2] if dts else 0
            uniq_m = len(uniq_m_set)
            reason_parts.append(f"中价(5¢–92¢)跨城<=3s同构高频同步（中位时差 {med_dt}s，共{len(dts)}次/{uniq_m}盘口）")
        if "name_farm" in comp_reasons:
            reason_parts.append("昵称去除末尾数字前缀完全一致（分号轮换农场）")
        if "twin_dna" in comp_reasons:
            reason_parts.append("均买价/中位单笔金额/ROI高度孪生（同套代码并发特征）")

        label = " + ".join(m["user_name"][:22] for m in members[:3])
        if len(members) > 3:
            label += f" 等{len(members)}号"

        clusters.append(
            {
                "cluster_id": f"cluster_{len(clusters) + 1}",
                "label": label,
                "cluster_type": c_type,
                "reasons": sorted(comp_reasons),
                "combined_pnl_30d": combined_pnl,
                "combined_vol_30d": combined_vol,
                "evidence_cn": "；".join(reason_parts),
                "members": [
                    {
                        "user_id": m["user_id"],
                        "user_name": m["user_name"],
                        "rank": m["rank"],
                        "pnl_30d": round(m["pnl_30d"], 0),
                        "roi_pct": m["roi_pct"],
                        "median_trade_usd": m["dna"].get("median_trade_usd", 0.0),
                        "avg_entry_cents": m["dna"].get("avg_entry_cents"),
                    }
                    for m in members
                ],
                "sample_cotrades": samples[:4],
            }
        )

    clusters.sort(key=lambda c: -c["combined_pnl_30d"])
    for idx, c in enumerate(clusters, 1):
        c["cluster_id"] = f"cluster_{idx}"
    return clusters, metar_race_group


def _build_weather_consensus(wallets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cluster-deduplicated consensus: a multi-wallet Sybil cluster counts as ONLY 1 independent vote."""
    agg: dict[tuple[str, str, str], dict[str, Any]] = {}
    for w in wallets:
        dna = w.get("dna") or {}
        if dna.get("is_redeem_only") or dna.get("archetype") == "RETIRED_OR_PIVOTED":
            continue
        if dna.get("weather_ratio_pct", 0.0) < 75.0:
            continue
        avg_c = dna.get("avg_entry_cents")
        if avg_c is not None and avg_c >= 95.0:
            continue
        voter_key = w.get("cluster_id") or w["user_id"]
        for ev in w.get("city_xray") or []:
            ev_t = ev["event_title"]
            if not _is_weather_text(ev_t):
                continue
            for leg in ev.get("legs") or []:
                if leg["current_value"] < 25.0:
                    continue
                key = (ev_t, leg["bucket"], leg["outcome"].upper())
                rec = agg.setdefault(
                    key,
                    {
                        "event_title": ev_t,
                        "bucket": leg["bucket"],
                        "outcome": leg["outcome"].upper(),
                        "voters": set(),
                        "wallet_names": [],
                        "total_usd": 0.0,
                        "avg_prices": [],
                    },
                )
                if voter_key not in rec["voters"]:
                    rec["voters"].add(voter_key)
                    rec["wallet_names"].append(w["user_name"])
                rec["total_usd"] += float(leg["current_value"])
                if leg["avg_price"] > 0:
                    rec["avg_prices"].append(float(leg["avg_price"]))

    out = []
    for rec in agg.values():
        if len(rec["voters"]) >= 2:
            out.append(
                {
                    "event_title": rec["event_title"],
                    "bucket": rec["bucket"],
                    "outcome": rec["outcome"],
                    "independent_votes": len(rec["voters"]),
                    "wallets": rec["wallet_names"][:4],
                    "total_usd": round(rec["total_usd"], 0),
                    "avg_entry_cents": round(sum(rec["avg_prices"]) / len(rec["avg_prices"]), 1) if rec["avg_prices"] else 0.0,
                }
            )
    out.sort(key=lambda x: (-x["independent_votes"], -x["total_usd"]))
    return out[:10]


def _format_recent_trades(trd_rows: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    out = []
    for t in trd_rows[:limit]:
        p = to_float(t.get("price"), 0.0) or 0.0
        sz = to_float(t.get("size"), 0.0) or 0.0
        usd = to_float(t.get("usdc_size"), None)
        if usd is None:
            usd = p * sz
        ts_val = _safe_ts(t.get("timestamp"))
        ts_iso = ""
        if ts_val > 0:
            try:
                ts_iso = dt.datetime.fromtimestamp(ts_val, tz=dt.timezone.utc).astimezone(TZ_CN).strftime("%m-%d %H:%M")
            except Exception:
                ts_iso = ""
        out.append(
            {
                "time_cn": ts_iso,
                "side": str(t.get("side") or "").upper(),
                "outcome": str(t.get("outcome") or ""),
                "price_cents": round(p * 100.0, 1),
                "usd": round(float(usd), 0),
                "title": str(t.get("title") or "")[:64],
            }
        )
    return out


def _format_active_positions(pos_rows: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    active = []
    for p in pos_rows:
        cur_sz = to_float(p.get("current_size"), 0.0) or 0.0
        cur_val = to_float(p.get("current_value"), 0.0) or 0.0
        if cur_sz <= 0 or cur_val < 5.0:
            continue
        active.append(
            {
                "title": str(p.get("title") or p.get("event_title") or "")[:72],
                "outcome": str(p.get("outcome") or ""),
                "avg_price": round((to_float(p.get("avg_price"), 0.0) or 0.0) * 100.0, 1),
                "current_price": round((to_float(p.get("current_price"), 0.0) or 0.0) * 100.0, 1),
                "current_value": round(cur_val, 0),
                "percent_pnl": round(to_float(p.get("percent_pnl"), 0.0) or 0.0, 1),
            }
        )
    active.sort(key=lambda x: -x["current_value"])
    return active[:limit]


def _write_smart_money_md(result: dict[str, Any]) -> None:
    ins = result.get("dna_insights") or {}
    families = result.get("family_dossiers") or []
    clusters = result.get("clusters") or []
    race = result.get("metar_race_group") or {}
    cons = result.get("weather_consensus") or []

    lines = [
        "# Polymarket 情报部雷达：Smart Money v3 · 家族矩阵解剖 & 执行DNA（自动更新）",
        "",
        f"> **最后更新时间**：{result['updated_at_cn']}  ",
        "> **数据来源**：Polymarket Data API v2 实时 `/v2/activity`（天气月榜 Top 150 + 总榜 Top 100 + 加密 Top 30 + 科技/全站 Top 15；已全自动隔离仅兑付号、`≥95¢` METAR 公共竞速与休眠/转赛道号）  ",
        "> **在线可视化页**：https://bianfu69-cell.github.io/yuce/ → 切换 **`聪明钱追踪`** 标签页",
        "",
        "## 一、全局策略 DNA 洞察",
        "",
        f"- 精选监控钱包：**{result['tracked_count']} 个**（天气 {ins.get('weather_count', 0)} · 深榜腰部 {ins.get('deep_roi_count', 0)} · 被动Maker {ins.get('maker_count', 0)} · 加密 {ins.get('crypto_count', 0)} · 科技 {ins.get('tech_count', 0)} · 全站综合 {ins.get('overall_count', 0)} · 红标对冲警示 {ins.get('hedge_warn_count', 0)}）",
        f"- 自动扩列多号家族：**{len(families)} 组** · 老鼠仓集群：**{len(clusters)} 组** · 独立共识预警：**{len(cons)} 条**",
        f"- 资金效率中位数（ROI）：**{ins.get('avg_roi_pct', 0):.2f}%** · 买单平均 NO 占比：**{ins.get('avg_no_ratio_pct', '-')}%** · 主流风格：**{ins.get('dominant_style', '-')}**",
        "",
        "## 二、🧬 天气高手家族分号矩阵解剖（全自动动态扩列）",
        "",
    ]
    if families:
        for fam in families:
            lines += [
                f"### {fam['family_name']}（{fam['summary_cn']} · 合计历史净利 **${fam['combined_pnl_all_time']:,.0f}** · 30天 **${fam['combined_pnl_30d']:,.0f}**）",
                "",
                "| 账号 | 注册日 | 角色定位 | 执行模式 | 提前量 | 组合结构 | 城日胜率 / 样本ROI | 历史净利 | 官方奖励 | 状态 |",
                "| :--- | :---: | :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: |",
            ]
            for m in fam["members"]:
                lh_s = f"{m['median_lead_hours']:+.1f}h" if m.get("median_lead_hours") is not None else "-"
                wr_s = f"{m['city_win_rate_pct']:.1f}% ({m['settled_cities']}城)" if m.get("city_win_rate_pct") is not None else "-"
                sroi_s = f"{m['sample_realized_roi_pct']:+.1f}%" if m.get("sample_realized_roi_pct") is not None else "-"
                rw_tot = float(m.get("reward_usd") or 0) + float(m.get("maker_rebate_usd") or 0)
                lines.append(
                    f"| [{m['user_name']}]({m['profile_url']}) | `{m['created_at']}` | {m['role_cn']} | {m['execution_label']} | `{m['lead_window_tag']}` ({lh_s}) | {m['portfolio_structure_label']} | {wr_s} / {sroi_s} | **${m['pnl_all']:,.0f}** | ${rw_tot:,.0f} | {m['status_tag']} |"
                )
            lines.append("")
    else:
        lines.append("- 本轮暂未检测到满足条件的活跃纯天气多号家族。")

    lines += ["## 三、🕵️ 疑似老鼠仓 / 多钱包集群雷达", ""]
    if clusters:
        lines += [
            "| 集群类型 | 成员 | 合计30天盈利 | 合计成交额 | 判定证据 |",
            "| :---: | :--- | :---: | :---: | :--- |",
        ]
        for c in clusters:
            mem_s = " / ".join(f"{m['user_name']}(#{m['rank']})" for m in c["members"])
            lines.append(
                f"| `{c['cluster_type']}` | {mem_s} | **${c['combined_pnl_30d']:,.0f}** | ${c['combined_vol_30d']:,.0f} | {c['evidence_cn']} |"
            )
    else:
        lines.append("- 本轮暂无新增满足 3 重门槛的中价同步老鼠仓集群。")

    if race.get("members"):
        lines += [
            "",
            f"> **防误报隔离说明（METAR 公共竞速组）**：已将 {', '.join(race['members'][:8])} 等 `≥95¢` 同抢账号与真老鼠仓隔离（{race.get('hit_market_pairs', 0)} 组高价并发）。",
        ]

    if cons:
        lines += ["", "## 四、🤝 独立集群去重 · 天气聪明钱共识", ""]
        for cs in cons[:6]:
            lines.append(
                f"- **{cs['event_title']}** `[{cs['bucket']}]` **`{cs['outcome']}`** — **{cs['independent_votes']} 个独立派系共识**（{', '.join(cs['wallets'])}）· 合计持仓 `${cs['total_usd']:,.0f}` · 均价 `{cs['avg_entry_cents']}¢`"
            )

    lines += [
        "",
        "## 五、精选聪明钱白名单（含深榜腰部、Maker/Taker 执行DNA & 巨鲸祛魅）",
        "",
        "| 分层 | 排名 | 昵称 | 原型标签 | 执行模式(提前量) | 组合结构 | 30天盈利 | ROI | NO占比 | 中位单笔 | 追踪 |",
        "| :---: | :---: | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for w in result["wallets"]:
        dna = w["dna"]
        no_s = f"{dna['no_ratio_pct']:.0f}%" if dna["no_ratio_pct"] is not None else "-"
        med_s = f"${dna['median_trade_usd']:,.0f}" if dna.get("median_trade_usd") else "-"
        lh_s = f"{dna['median_lead_hours']:+.1f}h" if dna.get("median_lead_hours") is not None else "-"
        exec_s = f"{dna.get('execution_label', '-')} ({lh_s})"
        lines.append(
            f"| `{w.get('tier', w['category'])}` | #{w['rank']} | [{w['user_name']}]({w['profile_url']}) | {dna['archetype_label']} | {exec_s} | {dna.get('portfolio_structure_label', '-')} | **${w['pnl_30d']:,.0f}** | **{w['roi_pct']:.1f}%** | {no_s} | {med_s} | {w['days_tracked']}天 |"
        )

    lines += ["", "## 六、单城多档 X 光透视（含跨时锁利捕获）", ""]
    for w in result["wallets"]:
        xray = w.get("city_xray") or []
        if not xray:
            continue
        lines.append(f"### [{w['user_name']}]({w['profile_url']}) — {w['dna']['archetype_label']} · {w['dna'].get('execution_label', '-')}")
        for ev in xray[:2]:
            lock_tag = f" 🔒 **跨时锁利 {ev['lock_cost_cents']}¢ (稳赚+{ev['locked_roi_pct']}%)**" if ev.get("has_synthetic_lock") else ""
            legs_s = " · ".join(f"`{l['outcome']}` {l['bucket']}({l['avg_price']}→{l['current_price']}¢)" for l in ev["legs"][:4])
            lines.append(f"- **{ev['event_title']}** (${ev['total_value']:,.0f}){lock_tag}：{legs_s}")
        lines.append("")

    SM_MD_PATH.write_text("\n".join(lines), encoding="utf-8")


def _fallback_snapshot_if_available(reason_cn: str) -> dict[str, Any] | None:
    lkg = _load_json(LKG_SNAPSHOT_PATH, None)
    if isinstance(lkg, dict) and lkg.get("wallets"):
        lkg["stale_fallback"] = True
        lkg["fallback_note_cn"] = reason_cn
        return lkg
    return None


def run_smart_money_engine() -> dict[str, Any]:
    now_utc = dt.datetime.now(dt.timezone.utc)
    now_cn = now_utc.astimezone(TZ_CN)
    today_str = now_cn.strftime("%Y-%m-%d")
    deadline = time.monotonic() + 120.0
    prev_lkg = _load_json(LKG_SNAPSHOT_PATH, None)
    prev_wallet_count = len(prev_lkg.get("wallets") or []) if isinstance(prev_lkg, dict) else 0

    # 1. Fetch deep leaderboards via cursor pagination
    w_rows = _fetch_leaderboard("WEATHER", limit=150, time_period="month", max_rows=150)
    w_all_rows = _fetch_leaderboard("WEATHER", limit=100, time_period="all", max_rows=100)
    c_rows = _fetch_leaderboard("CRYPTO", limit=30, time_period="month", max_rows=30)
    t_rows = _fetch_leaderboard("TECH", limit=15, time_period="month", max_rows=15)
    o_rows = _fetch_leaderboard("OVERALL", limit=15, time_period="month", max_rows=15)

    # P1-1 fix: require healthy weather leaderboard floor before touching LKG
    if len(w_rows) < 10:
        fb = _fallback_snapshot_if_available(
            "本轮天气排行榜拉取不足/暂不可达（可能限流或地区限制），自动保留上一轮有效情报快照"
        )
        if fb is not None:
            return fb

    # 2. Build probe list: Month Top 30 + up to 12 high-ROI candidates from #31-#150 + top active All-Time Top 20
    w_probe: list[dict[str, Any]] = list(w_rows[:30])
    seen_probe = {str(r.get("user_id") or "").lower() for r in w_probe if r.get("user_id")}

    deep_cands: list[tuple[float, dict[str, Any]]] = []
    for r in w_rows[30:]:
        uid = str(r.get("user_id") or "").lower()
        if not uid or uid in seen_probe:
            continue
        pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
        vol = float(to_float(r.get("volume"), 0.0) or 0.0)
        roi = (pnl / vol) * 100.0 if vol > 0 else 0.0
        if vol >= 5000.0 and pnl >= 1500.0 and roi >= 25.0:
            deep_cands.append((roi, r))
    deep_cands.sort(key=lambda x: -x[0])
    for _, r in deep_cands[:12]:
        uid = str(r.get("user_id") or "").lower()
        seen_probe.add(uid)
        w_probe.append(r)

    # Include top All-Time weather legends (e.g. HighTempTation) if not already probed
    all_added = 0
    for r in w_all_rows[:20]:
        if all_added >= 6:
            break
        uid = str(r.get("user_id") or "").lower()
        if not uid or uid in seen_probe:
            continue
        seen_probe.add(uid)
        r_copy = dict(r)
        r_copy["_from_all_time"] = True
        w_probe.append(r_copy)
        all_added += 1

    # Fetch real-time /v2/activity (TRADE + REDEEM + REWARD + MERGE) in parallel
    activity_cache: dict[str, list[dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {
            pool.submit(_fetch_activity, str(r.get("user_id") or "").lower(), 250): r
            for r in w_probe if r.get("user_id")
        }
        for fut in as_completed(futs):
            r = futs[fut]
            addr = str(r.get("user_id") or "").lower()
            try:
                activity_cache[addr] = fut.result()
            except Exception:
                activity_cache[addr] = []

    # 3. Build weather profiles & run anti-false-positive Sybil Cluster Radar
    weather_profiles: list[dict[str, Any]] = []
    for r in w_probe:
        addr = str(r.get("user_id") or "").lower()
        if not addr:
            continue
        pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
        vol = float(to_float(r.get("volume"), 0.0) or 0.0)
        roi_pct = round((pnl / vol) * 100.0, 2) if vol > 0 else 0.0
        acts = activity_cache.get(addr, [])
        trd = _activity_to_trades(acts)
        dna = _compute_wallet_dna(acts, [], r, now_utc=now_utc)
        weather_profiles.append(
            {
                "row": r,
                "user_id": addr,
                "user_name": str(r.get("user_name") or addr[:10]),
                "rank": int(r.get("rank") or 0),
                "pnl_30d": pnl,
                "volume_30d": vol,
                "roi_pct": roi_pct,
                "acts": acts,
                "trades": trd,
                "dna": dna,
                "from_all_time": bool(r.get("_from_all_time")),
            }
        )

    clusters, metar_race_group = _detect_sybil_clusters([p for p in weather_profiles if not p["from_all_time"]])
    addr_to_cluster: dict[str, str] = {}
    for c in clusters:
        for m in c["members"]:
            addr_to_cluster[m["user_id"]] = c["cluster_id"]

    # 4. Load tracker & run 100% dynamic automated family matrix discovery
    tracker = _load_json(TRACKER_PATH, {})
    reward_cache: dict[str, tuple[float, float]] = {}
    family_dossiers = _build_family_dossiers(
        w_rows, w_all_rows, activity_cache, reward_cache, weather_profiles, tracker, now_utc, deadline=deadline
    )

    # 5. Curate tiered watchlist (filter out REDEEM_FARM & RETIRED_OR_PIVOTED from active tiers)
    active_wp = [
        p for p in weather_profiles
        if not p["dna"].get("is_redeem_only")
        and p["dna"].get("archetype") != "RETIRED_OR_PIVOTED"
    ]
    curated: list[tuple[dict[str, Any], str]] = []
    seen: set[str] = set()

    def _add(row: dict[str, Any], tier: str) -> bool:
        addr = str(row.get("user_id") or "").lower()
        if not addr or addr in seen:
            return False
        seen.add(addr)
        curated.append((row, tier))
        return True

    # 5a. WEATHER_TOP (up to 4 active monthly leaders)
    cnt = 0
    for p in active_wp:
        if not p["from_all_time"] and p["rank"] <= 10 and p["volume_30d"] >= 10000.0 and p["pnl_30d"] >= 5000.0:
            if _add(p["row"], "WEATHER_TOP"):
                cnt += 1
                if cnt >= 4:
                    break

    # 5b. WEATHER_TMIN_PRO (up to 2, exclude All-Time rows from 30d ROI filter)
    tmin_cands = [
        p for p in active_wp
        if not p["from_all_time"]
        and p["dna"]["lowest_temp_count"] >= 15
        and p["volume_30d"] >= 5000.0
        and p["roi_pct"] >= 15.0
    ]
    tmin_cands.sort(key=lambda x: -x["roi_pct"])
    for p in tmin_cands[:2]:
        _add(p["row"], "WEATHER_TMIN_PRO")

    # 5c. WEATHER_STEALTH_ROI (#6-#50 waist-tier high ROI, up to 5)
    stealth = [
        p for p in active_wp
        if p["user_id"] not in seen
        and not p["from_all_time"]
        and 6 <= p["rank"] <= 50
        and p["volume_30d"] >= 10000.0
        and p["roi_pct"] >= 15.0
        and p["dna"]["weather_ratio_pct"] >= 75.0
        and (p["dna"]["avg_entry_cents"] or 0.0) < 95.0
    ]
    stealth.sort(key=lambda x: -x["roi_pct"])
    for p in stealth[:5]:
        _add(p["row"], "WEATHER_STEALTH_ROI")

    # 5d. WEATHER_DEEP_ROI (#51-#150 deep waist gems + active All-Time legends, up to 4)
    deep_gems = [
        p for p in active_wp
        if p["user_id"] not in seen
        and ((p["rank"] > 50 and not p["from_all_time"]) or p["from_all_time"])
        and p["dna"]["weather_ratio_pct"] >= 75.0
        and p["volume_30d"] >= 5000.0
    ]
    deep_gems.sort(key=lambda x: (-int(x["from_all_time"]), -x["roi_pct"]))
    for p in deep_gems[:4]:
        _add(p["row"], "WEATHER_DEEP_ROI")

    # 5e. WEATHER_CLUSTER (up to 3 additional Sybil cluster members)
    cl_added = 0
    for c in clusters:
        for m in c["members"]:
            if cl_added >= 3:
                break
            wp = next((p for p in active_wp if p["user_id"] == m["user_id"]), None)
            if wp and _add(wp["row"], "WEATHER_CLUSTER"):
                cl_added += 1

    # 5f. CRYPTO (up to 4)
    c_added = 0
    for r in c_rows:
        pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
        vol = float(to_float(r.get("volume"), 0.0) or 0.0)
        roi = (pnl / vol) * 100.0 if vol > 0 else 0.0
        if pnl >= 50000.0 and vol >= 30000.0 and roi >= 15.0 and _add(r, "CRYPTO"):
            c_added += 1
            if c_added >= 4:
                break

    # 5g. TECH (top 2)
    t_added = 0
    for r in t_rows:
        pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
        vol = float(to_float(r.get("volume"), 0.0) or 0.0)
        if pnl >= 10000.0 and vol >= 10000.0 and _add(r, "TECH"):
            t_added += 1
            if t_added >= 2:
                break

    # 5h. OVERALL (top 4 — keep hedge/MM whales visible with red warnings)
    o_added = 0
    for r in o_rows:
        pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
        vol = float(to_float(r.get("volume"), 0.0) or 0.0)
        if pnl >= 20000.0 and vol >= 10000.0 and _add(r, "OVERALL"):
            o_added += 1
            if o_added >= 4:
                break

    # 6. Enrich curated wallets with live positions, real-time activity, and reward totals
    def _enrich(item: tuple[dict[str, Any], str]) -> dict[str, Any] | None:
        if time.monotonic() > deadline:
            return None
        row, tier = item
        addr = str(row["user_id"]).lower()
        pos_rows = _fetch_positions(addr, limit=40)
        acts = activity_cache.get(addr)
        if acts is None:
            acts = _fetch_activity(addr, max_rows=150)
        trd_rows = _activity_to_trades(acts)
        rw_usd, rb_usd = (0.0, 0.0)
        if row.get("_category") == "WEATHER":
            rw_usd, rb_usd = reward_cache.get(addr) or _fetch_reward_totals(addr, now_utc=now_utc)
        eff_row = dict(row)
        pnl_all_time = None
        if row.get("_from_all_time"):
            pnl_all_time = round(float(_safe_float(row.get("pnl"), 0.0) or 0.0), 0)
            mon_r = _fetch_user_lb_row(addr, "WEATHER", "month")
            if isinstance(mon_r, dict) and mon_r.get("user_id") and _safe_float(mon_r.get("volume")) is not None:
                eff_row["pnl"] = mon_r.get("pnl", 0.0)
                eff_row["volume"] = mon_r.get("volume", 0.0)
                eff_row["rank"] = mon_r.get("rank") or row.get("rank") or 0
            else:
                # Never leak All-Time PnL/Vol into 30d columns!
                eff_row["pnl"] = 0.0
                eff_row["volume"] = 0.0
        dna = _compute_wallet_dna(acts, pos_rows, eff_row, reward_usd=rw_usd, maker_rebate_usd=rb_usd, now_utc=now_utc)
        pnl = float(_safe_float(eff_row.get("pnl"), 0.0) or 0.0)
        vol = float(_safe_float(eff_row.get("volume"), 0.0) or 0.0)
        roi_pct = round((pnl / vol) * 100.0, 2) if vol > 0 else 0.0
        return {
            "user_id": addr,
            "user_name": str(row.get("user_name") or addr[:10]),
            "category": row["_category"],
            "tier": tier,
            "cluster_id": addr_to_cluster.get(addr),
            "rank": int(eff_row.get("rank") or 0),
            "verified": bool(row.get("verified")),
            "pnl_30d": round(pnl, 0),
            "volume_30d": round(vol, 0),
            "pnl_all_time": pnl_all_time,
            "roi_pct": roi_pct,
            "profile_url": f"https://polymarket.com/profile/{addr}",
            "dna": dna,
            "city_xray": _build_city_xray(pos_rows, max_events=5),
            "active_positions": _format_active_positions(pos_rows, limit=5),
            "recent_trades": _format_recent_trades(trd_rows, limit=5),
        }

    wallets: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_enrich, it) for it in curated]
        for fut in as_completed(futs):
            try:
                res_w = fut.result()
                if res_w is not None:
                    wallets.append(res_w)
            except Exception:
                continue

    w_cnt = sum(1 for w in wallets if w["category"] == "WEATHER")
    if w_cnt < 5 or len(wallets) < max(5, prev_wallet_count // 2):
        fb = _fallback_snapshot_if_available(
            f"本轮情报样本不足（天气={w_cnt}, 总计={len(wallets)}），自动保留上一轮有效情报快照"
        )
        if fb is not None:
            return fb

    tier_order = {
        "WEATHER_TOP": 0,
        "WEATHER_STEALTH_ROI": 1,
        "WEATHER_DEEP_ROI": 2,
        "WEATHER_TMIN_PRO": 3,
        "WEATHER_CLUSTER": 4,
        "CRYPTO": 5,
        "TECH": 6,
        "OVERALL": 7,
    }
    wallets.sort(key=lambda w: (tier_order.get(w.get("tier", ""), 9), w["rank"]))

    # 7. Update 30-day rolling tracker database
    for w in wallets:
        addr = w["user_id"]
        rec = tracker.setdefault(addr, {"user_name": w["user_name"], "category": w["category"], "history": []})
        rec["user_name"] = w["user_name"]
        rec["category"] = w["category"]
        rec["archetype"] = w["dna"]["archetype"]
        rec["execution_mode"] = w["dna"].get("execution_mode")
        rec["cluster_id"] = w.get("cluster_id")
        hist = [h for h in rec.get("history", []) if h.get("date") != today_str]
        hist.append({"date": today_str, "pnl": w["pnl_30d"], "volume": w["volume_30d"], "roi_pct": w["roi_pct"], "rank": w["rank"]})
        hist = hist[-30:]
        rec["history"] = hist
        w["days_tracked"] = len(hist)
        w["pnl_change_since_tracked"] = round(w["pnl_30d"] - float(hist[0]["pnl"]), 0) if hist else 0.0
        w["history_7d"] = hist[-7:]
    tracker["_meta_last_clusters"] = [
        {"date": today_str, "label": c["label"], "type": c["cluster_type"], "combined_pnl": c["combined_pnl_30d"]}
        for c in clusters[:8]
    ]
    tracker["_meta_last_families"] = [
        {"date": today_str, "family_name": f["family_name"], "members": f["member_count"], "combined_pnl_all": f["combined_pnl_all_time"]}
        for f in family_dossiers[:6]
    ]
    _save_json(TRACKER_PATH, tracker)

    # 8. Independent-cluster weather consensus
    weather_consensus = _build_weather_consensus(wallets)

    # 9. Aggregate global DNA insights
    non_hedge = [w for w in wallets if not w["dna"]["is_warning_hedge"]]
    rois = sorted(w["roi_pct"] for w in (non_hedge or wallets))
    median_roi = rois[len(rois) // 2] if rois else 0.0
    no_ratios = [w["dna"]["no_ratio_pct"] for w in non_hedge if w["dna"]["no_ratio_pct"] is not None]
    style_counts: dict[str, int] = {}
    for w in non_hedge:
        st = w["dna"]["style_tag"]
        style_counts[st] = style_counts.get(st, 0) + 1
    dominant_style = max(style_counts, key=style_counts.get) if style_counts else "-"

    result = {
        "updated_at": now_utc.isoformat(),
        "updated_at_cn": now_cn.strftime("%Y-%m-%d %H:%M:%S (UTC+8)"),
        "tracked_count": len(wallets),
        "stale_fallback": False,
        "dna_insights": {
            "weather_count": sum(1 for w in wallets if w["category"] == "WEATHER"),
            "crypto_count": sum(1 for w in wallets if w["category"] == "CRYPTO"),
            "tech_count": sum(1 for w in wallets if w["category"] == "TECH"),
            "overall_count": sum(1 for w in wallets if w["category"] == "OVERALL"),
            "stealth_count": sum(1 for w in wallets if w.get("tier") == "WEATHER_STEALTH_ROI"),
            "deep_roi_count": sum(1 for w in wallets if w.get("tier") == "WEATHER_DEEP_ROI"),
            "maker_count": sum(1 for w in wallets if w["dna"].get("execution_mode") == "MAKER_PASSIVE"),
            "tmin_count": sum(1 for w in wallets if w["dna"]["archetype"] == "WEATHER_TMIN_PRO"),
            "hedge_warn_count": sum(1 for w in wallets if w["dna"]["is_warning_hedge"]),
            "family_count": len(family_dossiers),
            "cluster_count": len(clusters),
            "consensus_count": len(weather_consensus),
            "avg_roi_pct": round(median_roi, 2),
            "avg_no_ratio_pct": round(sum(no_ratios) / len(no_ratios), 1) if no_ratios else None,
            "dominant_style": dominant_style,
        },
        "family_dossiers": family_dossiers,
        "clusters": clusters,
        "metar_race_group": metar_race_group,
        "weather_consensus": weather_consensus,
        "wallets": wallets,
    }
    _save_json(LKG_SNAPSHOT_PATH, result)
    _write_smart_money_md(result)
    return result
