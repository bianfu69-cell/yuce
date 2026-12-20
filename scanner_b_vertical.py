"""Direction B Radar: Official-Source Vertical Signals (Weather METAR+Ensemble, Crypto Vol, Tech/AI)."""

from __future__ import annotations

import datetime as dt
import math
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from polymarket_api import (
    best_book_levels,
    estimate_taker_fee_rate,
    fetch_books_parallel,
    fetch_events,
    http_get_json,
    parse_json_list,
    to_float,
)
from scanner_a_structural import MONTH_MAP, market_yes_no_quotes

# Fallback station coordinates for major Polymarket non-METAR weather cities
CITY_COORDS: dict[str, tuple[float, float]] = {
    "hong kong": (22.3019, 114.1742),
    "new york": (40.7772, -73.8726),
    "nyc": (40.7772, -73.8726),
    "london": (51.5053, 0.0553),
    "seoul": (37.4602, 126.4407),
    "tokyo": (35.5494, 139.7798),
    "paris": (49.0097, 2.5479),
    "miami": (25.7959, -80.2870),
    "chicago": (41.9742, -87.9073),
    "dallas": (32.8998, -97.0403),
    "atlanta": (33.6407, -84.4277),
    "seattle": (47.4502, -122.3088),
    "toronto": (43.6777, -79.6248),
    "warsaw": (52.1657, 20.9671),
    "buenos aires": (-34.8222, -58.5358),
    "ankara": (40.1281, 32.9951),
    "wellington": (-41.3272, 174.8053),
}


def round_half_up(x: float) -> int:
    """Polymarket official rounding rule: half values round up toward +infinity."""
    return math.floor(x + 0.5)


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def parse_target_date_from_event(ev: dict[str, Any]) -> dt.date | None:
    """Parse target date safely across year boundaries (check slug with explicit year first)."""
    today = dt.datetime.now(dt.timezone.utc).date()
    date_pat = (
        r"(january|february|march|april|may|june|july|august|september|october|november|december)"
        r"[\s-]+(\d{1,2})(?:[\s,-]+(202\d))?"
    )
    slug = (ev.get("slug") or "").lower()
    title = (ev.get("title") or "").lower()

    # 1) Prefer slug (Polymarket slugs almost always include the explicit 4-digit year, e.g. ...-january-1-2027)
    m = re.search(date_pat, slug)
    if not m or not m.group(3):
        m_title = re.search(date_pat, title)
        if m_title and (m_title.group(3) or not m):
            m = m_title
    if not m:
        return None

    month = MONTH_MAP[m.group(1)]
    day = int(m.group(2))
    if m.group(3):
        year = int(m.group(3))
    else:
        # Dynamic rollover relative to current UTC date (never hardcode 2026!)
        if month < today.month - 2:
            year = today.year + 1
        elif month > today.month + 9:
            year = today.year - 1
        else:
            year = today.year
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def parse_bucket_bounds(label: str) -> tuple[float, float, str] | None:
    """Parse Polymarket weather bucket label into (low, high, unit 'F'|'C').

    Examples:
      '16°C or below' -> (-inf, 16, 'C')
      '17°C'          -> (17, 17, 'C')
      '64-65°F'       -> (64, 65, 'F')
      '-5 to -4°C'    -> (-5, -4, 'C')
      '70°F or higher'-> (70, +inf, 'F')
    """
    s = label.replace("−", "-").replace("–", "-").replace("—", "-").strip()
    unit = "F" if "°F" in s or re.search(r"\bF\b", s) else ("C" if "°C" in s or re.search(r"\bC\b", s) else "")
    if not unit:
        return None
    low_txt = s.lower()

    # 1) Explicit range pattern first so '54-55°F' is NEVER parsed as [54, -55]!
    m_range = re.search(r"(-?\d+)\s*(?:°[CF])?\s*(?:-|to)\s*(-?\d+)", s, flags=re.IGNORECASE)
    if m_range:
        a, b = int(m_range.group(1)), int(m_range.group(2))
        return (float(min(a, b)), float(max(a, b)), unit)

    # 2) Single bound / exact integer bucket
    m_num = re.search(r"-?\d+", s)
    if not m_num:
        return None
    val = float(int(m_num.group(0)))
    if "below" in low_txt or "or less" in low_txt or "under" in low_txt:
        return (-math.inf, val, unit)
    if "higher" in low_txt or "above" in low_txt or "or more" in low_txt or "+" in low_txt:
        return (val, math.inf, unit)
    return (val, val, unit)


def extract_metar_icao(text: str) -> str | None:
    m = re.search(r"aviationweather\.gov/api/data/metar\?[^ \n]*ids=([A-Z0-9]{4})", text)
    if m:
        return m.group(1)
    m2 = re.search(r"\(([A-Z]{4})\)", text)
    if m2:
        return m2.group(1)
    return None


def parse_metar_temp_c(raw_ob: str) -> float | None:
    """Parse METAR temperature strictly per Polymarket's official rule.

    1) Ignore SPECI special reports.
    2) Prefer T-group remark (T + sign digit + 3 tenths digits + 4 dewpoint digits).
    3) Fallback to body integer group XX/YY (M indicates negative).
    """
    if not raw_ob:
        return None
    s = raw_ob.strip()
    if s.startswith("SPECI"):
        return None
    # T-group in remarks (after RMK)
    rmk_part = s.split("RMK", 1)[1] if "RMK" in s else ""
    mt = re.search(r"\bT([01])(\d{3})\d{4}\b", rmk_part)
    if mt:
        sign = -1.0 if mt.group(1) == "1" else 1.0
        return sign * (int(mt.group(2)) / 10.0)
    # Fallback body temp/dewpoint (accept missing dewpoint like 18/// followed by space or end)
    mb = re.search(r"\b(M?\d{2})/(M?\d{2}|/{2})(?=\s|$)", s)
    if mb:
        t_str = mb.group(1)
        if t_str.startswith("M"):
            return -float(int(t_str[1:]))
        return float(int(t_str))
    return None


def fetch_metar_json(icao: str, hours: int = 48) -> list[dict[str, Any]]:
    url = f"https://aviationweather.gov/api/data/metar?ids={urllib.parse.quote(icao)}&hours={hours}&format=json"
    try:
        data = http_get_json(url, timeout=10)
        return data if isinstance(data, list) else []
    except Exception:
        return []


_ENS_CACHE: dict[tuple[float, float, str, int], tuple[float, dict[str, Any]]] = {}
_ENS_LOCK = threading.Lock()
_ENS_TTL_SEC = 300.0


def fetch_open_meteo_ensemble(
    lat: float,
    lon: float,
    unit: str,
    forecast_days: int = 4,
) -> dict[str, Any] | None:
    key = (round(lat, 3), round(lon, 3), unit, int(forecast_days))
    now_m = time.monotonic()
    with _ENS_LOCK:
        hit = _ENS_CACHE.get(key)
        if hit and (now_m - hit[0]) < _ENS_TTL_SEC:
            return hit[1]

    temp_unit = "fahrenheit" if unit == "F" else "celsius"
    params = urllib.parse.urlencode(
        {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lon:.4f}",
            "daily": "temperature_2m_max,temperature_2m_min",
            "models": "ecmwf_ifs025,gfs_seamless,icon_seamless",
            "temperature_unit": temp_unit,
            "timezone": "auto",
            "forecast_days": forecast_days,
        }
    )
    url = f"https://ensemble-api.open-meteo.com/v1/ensemble?{params}"
    for attempt in range(2):
        try:
            data = http_get_json(url, timeout=12)
            if isinstance(data, dict) and "daily" in data:
                with _ENS_LOCK:
                    _ENS_CACHE[key] = (time.monotonic(), data)
                return data
        except Exception:
            if attempt == 0:
                time.sleep(1.2)
    return None


def analyze_single_weather_event(ev: dict[str, Any], now_utc: dt.datetime) -> dict[str, Any] | None:
    target_date = parse_target_date_from_event(ev)
    if not target_date:
        return None
    raw_mkts = ev.get("markets") or []
    active = [q for m in raw_mkts if (q := market_yes_no_quotes(m)) is not None]
    if len(active) < 3:
        return None

    # Parse buckets & unit
    buckets: list[dict[str, Any]] = []
    unit: str | None = None
    for q in active:
        parsed = parse_bucket_bounds(q["group_title"] or q["question"])
        if not parsed:
            continue
        lo, hi, u = parsed
        unit = unit or u
        buckets.append({"low": lo, "high": hi, "unit": u, "q": q})
    if not buckets or not unit:
        return None

    desc = active[0]["description"]
    res_src = active[0]["resolution_source"]
    is_metar_official = "aviationweather.gov" in (res_src + " " + desc).lower()
    icao = extract_metar_icao(res_src + " " + desc)

    # 1) Fetch METAR if station ICAO is present
    metar_rows: list[dict[str, Any]] = []
    lat: float | None = None
    lon: float | None = None
    if icao:
        metar_rows = fetch_metar_json(icao, hours=48)
        for row in metar_rows:
            if row.get("lat") is not None and row.get("lon") is not None:
                lat = float(row["lat"])
                lon = float(row["lon"])
                break

    if lat is None or lon is None:
        title_low = (ev.get("title") or "").lower()
        for city, coords in CITY_COORDS.items():
            if city in title_low:
                lat, lon = coords
                break
    if lat is None or lon is None:
        return None

    # 2) Fetch multi-model ensemble forecast (also gives exact station UTC offset!)
    ens = fetch_open_meteo_ensemble(lat, lon, unit=unit, forecast_days=5)
    if not ens or "daily" not in ens:
        return None

    utc_offset_sec = int(ens.get("utc_offset_seconds", 0))
    station_tz = dt.timezone(dt.timedelta(seconds=utc_offset_sec))
    local_now = now_utc.astimezone(station_tz)
    local_today = local_now.date()

    # 3) Compute official METAR observed max for target_date in station local time
    obs_temps_unit: list[float] = []
    has_next_day_routine = False
    for row in metar_rows:
        raw_ob = row.get("rawOb") or ""
        temp_c = parse_metar_temp_c(raw_ob)
        obs_epoch = row.get("obsTime")
        if temp_c is None or obs_epoch is None:
            continue
        obs_local = dt.datetime.fromtimestamp(int(obs_epoch), tz=dt.timezone.utc).astimezone(station_tz)
        if obs_local.date() == target_date:
            t_val = (temp_c * 9.0 / 5.0 + 32.0) if unit == "F" else temp_c
            obs_temps_unit.append(t_val)
        elif obs_local.date() > target_date:
            has_next_day_routine = True

    obs_max_raw = max(obs_temps_unit) if obs_temps_unit else None
    obs_max_rounded = round_half_up(obs_max_raw) if obs_max_raw is not None else None

    if target_date < local_today and is_metar_official and obs_max_rounded is not None and has_next_day_routine:
        day_status = "COMPLETED_METAR"
    elif target_date == local_today:
        day_status = "IN_PROGRESS"
    elif target_date > local_today:
        day_status = "FUTURE"
    else:
        day_status = "PAST_NON_METAR"

    # 4) Extract ensemble members for target_date
    daily = ens["daily"]
    dates = daily.get("time") or []
    target_str = target_date.isoformat()
    ens_members: list[float] = []
    if target_str in dates:
        idx = dates.index(target_str)
        for k, vals in daily.items():
            if k.startswith("temperature_2m_max") and isinstance(vals, list) and idx < len(vals):
                v = vals[idx]
                if v is not None:
                    ens_members.append(float(v))

    # 5) Compute probability per bucket
    signals: list[dict[str, Any]] = []
    bucket_summary: list[dict[str, Any]] = []
    for b in buckets:
        lo, hi = b["low"], b["high"]
        q = b["q"]

        if day_status == "COMPLETED_METAR" and obs_max_rounded is not None:
            model_prob = 1.0 if (lo <= obs_max_rounded <= hi) else 0.0
            signal_kind = "B1_WEATHER_METAR_FINAL"
        elif ens_members:
            # Fuse observed max floor if today is already underway & official METAR source
            hits = 0
            for m_val in ens_members:
                eff_val = max(m_val, obs_max_raw) if (day_status == "IN_PROGRESS" and is_metar_official and obs_max_raw is not None) else m_val
                r_val = round_half_up(eff_val)
                if lo <= r_val <= hi:
                    hits += 1
            model_prob = hits / len(ens_members)
            # Deterministic dead-bucket check: if observed max already strictly exceeds hi
            if day_status == "IN_PROGRESS" and is_metar_official and obs_max_rounded is not None and hi < obs_max_rounded:
                model_prob = 0.0
                signal_kind = "B1_WEATHER_METAR_DEAD_BUCKET"
            else:
                signal_kind = "B1_WEATHER_ENSEMBLE"
        else:
            continue

        yes_ask = q["yes_ask"]
        no_ask = q["no_ask"]
        bucket_summary.append(
            {
                "label": q["group_title"],
                "model_prob": round(model_prob, 3),
                "yes_bid": q["yes_bid"],
                "yes_ask": yes_ask,
                "no_ask": no_ask,
            }
        )

        # Evaluate YES edge (model_prob > yes_ask) and NO edge ((1 - model_prob) > no_ask)
        min_edge = 0.015 if signal_kind in ("B1_WEATHER_METAR_FINAL", "B1_WEATHER_METAR_DEAD_BUCKET") else 0.10
        if yes_ask is not None and 0.02 <= yes_ask <= 0.985 and (model_prob - yes_ask) >= min_edge:
            fee_rate = estimate_taker_fee_rate(q["raw"], yes_ask)
            eff_cost = yes_ask * (1.0 + fee_rate)
            net_edge = model_prob - eff_cost
            if net_edge >= min_edge:
                signals.append(
                    {
                        "type": signal_kind,
                        "event_title": ev.get("title"),
                        "icao": icao or "N/A",
                        "is_metar_official": is_metar_official,
                        "day_status": day_status,
                        "local_time": local_now.strftime("%Y-%m-%d %H:%M"),
                        "obs_max": f"{obs_max_raw:.1f}°{unit} (round={obs_max_rounded})" if obs_max_raw is not None else "N/A",
                        "ens_count": len(ens_members),
                        "ens_mean": round(sum(ens_members) / len(ens_members), 1) if ens_members else None,
                        "market_id": q["market_id"],
                        "bucket": q["group_title"],
                        "side": "YES",
                        "token_id": q["yes_token"],
                        "model_prob": round(model_prob, 3),
                        "ask": round(yes_ask, 4),
                        "net_edge_pct": round(net_edge * 100, 1),
                        "ev_roi_pct": round(((model_prob / eff_cost) - 1.0) * 100, 1),
                        "liquidity": round(q["liquidity"], 1),
                        "vol24": round(q["volume24hr"], 1),
                    }
                )
        if no_ask is not None and 0.02 <= no_ask <= 0.985 and ((1.0 - model_prob) - no_ask) >= min_edge:
            fee_rate = estimate_taker_fee_rate(q["raw"], no_ask)
            eff_cost = no_ask * (1.0 + fee_rate)
            no_prob = 1.0 - model_prob
            net_edge = no_prob - eff_cost
            if net_edge >= min_edge:
                signals.append(
                    {
                        "type": signal_kind,
                        "event_title": ev.get("title"),
                        "icao": icao or "N/A",
                        "is_metar_official": is_metar_official,
                        "day_status": day_status,
                        "local_time": local_now.strftime("%Y-%m-%d %H:%M"),
                        "obs_max": f"{obs_max_raw:.1f}°{unit} (round={obs_max_rounded})" if obs_max_raw is not None else "N/A",
                        "ens_count": len(ens_members),
                        "ens_mean": round(sum(ens_members) / len(ens_members), 1) if ens_members else None,
                        "market_id": q["market_id"],
                        "bucket": q["group_title"],
                        "side": "NO",
                        "token_id": q["no_token"],
                        "model_prob": round(no_prob, 3),
                        "ask": round(no_ask, 4),
                        "net_edge_pct": round(net_edge * 100, 1),
                        "ev_roi_pct": round(((no_prob / eff_cost) - 1.0) * 100, 1),
                        "liquidity": round(q["liquidity"], 1),
                        "vol24": round(q["volume24hr"], 1),
                    }
                )

    return {
        "event_title": ev.get("title"),
        "icao": icao or "N/A",
        "is_metar_official": is_metar_official,
        "day_status": day_status,
        "obs_max_rounded": obs_max_rounded,
        "ens_count": len(ens_members),
        "ens_mean": round(sum(ens_members) / len(ens_members), 1) if ens_members else None,
        "unit": unit,
        "vol24": round(to_float(ev.get("volume24hr"), 0.0) or 0.0, 1),
        "signals": signals,
        "buckets": bucket_summary,
    }


def scan_weather_radar(max_events: int = 25) -> dict[str, Any]:
    """B1: Scan Polymarket weather events against live METAR + Open-Meteo multi-model ensemble."""
    now_utc = dt.datetime.now(dt.timezone.utc)
    evs = fetch_events(limit=max_events, pages=1, tag_slug="weather", order="volume24hr", ascending=False)
    analyzed: list[dict[str, Any]] = []
    all_signals: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(analyze_single_weather_event, ev, now_utc) for ev in evs]
        for fut in as_completed(futs):
            try:
                res = fut.result()
                if res:
                    analyzed.append(res)
                    all_signals.extend(res["signals"])
            except Exception:
                continue

    # Verify real CLOB orderbook depth for top signals
    all_signals.sort(
        key=lambda x: (
            0 if "METAR" in x["type"] else 1,
            -x["net_edge_pct"],
        )
    )
    top_slice = all_signals[:20]
    books = fetch_books_parallel([s["token_id"] for s in top_slice])
    verified_signals: list[dict[str, Any]] = []
    for s in top_slice:
        _, _, book_ask, depth_usd = best_book_levels(books.get(s["token_id"]))
        if book_ask is not None and depth_usd >= 10.0:
            s["clob_best_ask"] = round(book_ask, 4)
            s["clob_ask_depth_usd"] = depth_usd
            net_edge = s["model_prob"] - book_ask
            s["net_edge_pct"] = round(net_edge * 100, 1)
            s["ev_roi_pct"] = round(((s["model_prob"] / book_ask) - 1.0) * 100, 1) if book_ask > 0 else 0.0
            # Conservative quarter-Kelly on $100 bankroll, capped at $10
            if book_ask < 1.0 and net_edge > 0.015:
                kelly_f = net_edge / (1.0 - book_ask)
                s["quarter_kelly_usd_on_100"] = round(min(10.0, max(1.0, 100.0 * 0.25 * kelly_f)), 2)
                verified_signals.append(s)

    return {
        "events_analyzed": len(analyzed),
        "total_raw_signals": len(all_signals),
        "verified_signals": verified_signals,
        "event_summaries": sorted(analyzed, key=lambda x: x["vol24"], reverse=True)[:10],
    }


def fetch_binance_spot_and_vol(symbol: str) -> tuple[float, float, float] | None:
    """Return (spot_price, vol_24h_ann, vol_7d_ann) from Binance hourly klines."""
    try:
        klines = http_get_json(f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval=1h&limit=169", timeout=10)
        closes = [float(k[4]) for k in klines]
        if len(closes) < 25:
            return None
        rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]

        def ann_vol(arr: list[float]) -> float:
            mean = sum(arr) / len(arr)
            var = sum((r - mean) ** 2 for r in arr) / max(1, len(arr) - 1)
            return math.sqrt(var * 24.0 * 365.0)

        return closes[-1], ann_vol(rets[-24:]), ann_vol(rets)
    except Exception:
        return None


def scan_crypto_vol_radar() -> dict[str, Any]:
    """B2: Compare Polymarket 'above ___ on [date]' crypto prices vs live Binance spot + realized vol."""
    now_utc = dt.datetime.now(dt.timezone.utc)
    asset_map = {"bitcoin": "BTCUSDT", "ethereum": "ETHUSDT", "solana": "SOLUSDT"}
    spot_cache: dict[str, tuple[float, float, float] | None] = {}
    for asset, sym in asset_map.items():
        spot_cache[asset] = fetch_binance_spot_and_vol(sym)

    evs = fetch_events(limit=40, pages=1, tag_slug="crypto", order="volume24hr", ascending=False)
    signals: list[dict[str, Any]] = []
    scanned_events = 0

    for ev in evs:
        title = (ev.get("title") or "").lower()
        if "above" not in title:
            continue
        matched_asset = next((a for a in asset_map if a in title), None)
        if not matched_asset or not spot_cache.get(matched_asset):
            continue
        target_date = parse_target_date_from_event(ev)
        if not target_date:
            continue
        # Binance 12:00 ET (EST in Dec = 17:00 UTC)
        expiry_utc = dt.datetime(target_date.year, target_date.month, target_date.day, 17, 0, tzinfo=dt.timezone.utc)
        hours_left = (expiry_utc - now_utc).total_seconds() / 3600.0
        if hours_left <= 0.25 or hours_left > 168.0:
            continue

        scanned_events += 1
        spot, vol24, vol7d = spot_cache[matched_asset]  # type: ignore[misc]
        t_years = hours_left / (24.0 * 365.0)

        for m in ev.get("markets") or []:
            q = market_yes_no_quotes(m)
            if not q or q["liquidity"] < 1000:
                continue
            km = re.search(r"\$?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)", q["group_title"] or q["question"])
            if not km:
                continue
            strike = float(km.group(1).replace(",", ""))
            if strike <= 0:
                continue

            # Compute conservative probability band across both 24h and 7d realized vol
            probs = []
            for sigma in (max(vol24, 0.15), max(vol7d, 0.15)):
                d2 = (math.log(spot / strike) - 0.5 * sigma * sigma * t_years) / (sigma * math.sqrt(t_years))
                probs.append(norm_cdf(d2))
            p_low, p_high = min(probs), max(probs)

            # Only flag YES if even the CONSERVATIVE lower prob beats ask + fee by >= 4%
            if q["yes_ask"] is not None and 0.03 <= q["yes_ask"] <= 0.97:
                fee = estimate_taker_fee_rate(m, q["yes_ask"])
                eff_ask = q["yes_ask"] * (1.0 + fee)
                if p_low - eff_ask >= 0.04:
                    signals.append(
                        {
                            "type": "B2_CRYPTO_VOL",
                            "asset": matched_asset.upper(),
                            "spot": round(spot, 2),
                            "vol24_pct": round(vol24 * 100, 1),
                            "vol7d_pct": round(vol7d * 100, 1),
                            "hours_left": round(hours_left, 1),
                            "event_title": ev.get("title"),
                            "market_id": q["market_id"],
                            "strike": strike,
                            "side": "YES",
                            "token_id": q["yes_token"],
                            "model_prob_band": f"{p_low:.3f}-{p_high:.3f}",
                            "model_prob": round(p_low, 3),
                            "ask": round(q["yes_ask"], 4),
                            "fee_pct": round(fee * 100, 2),
                            "conservative_edge_pct": round((p_low - eff_ask) * 100, 1),
                            "liquidity": round(q["liquidity"], 1),
                        }
                    )
            # Only flag NO if even (1 - p_high) beats no_ask + fee by >= 4%
            if q["no_ask"] is not None and 0.03 <= q["no_ask"] <= 0.97:
                fee = estimate_taker_fee_rate(m, q["no_ask"])
                eff_ask = q["no_ask"] * (1.0 + fee)
                no_p_low = 1.0 - p_high
                if no_p_low - eff_ask >= 0.04:
                    signals.append(
                        {
                            "type": "B2_CRYPTO_VOL",
                            "asset": matched_asset.upper(),
                            "spot": round(spot, 2),
                            "vol24_pct": round(vol24 * 100, 1),
                            "vol7d_pct": round(vol7d * 100, 1),
                            "hours_left": round(hours_left, 1),
                            "event_title": ev.get("title"),
                            "market_id": q["market_id"],
                            "strike": strike,
                            "side": "NO",
                            "token_id": q["no_token"],
                            "model_prob_band": f"{no_p_low:.3f}-{1.0 - p_low:.3f}",
                            "model_prob": round(no_p_low, 3),
                            "ask": round(q["no_ask"], 4),
                            "fee_pct": round(fee * 100, 2),
                            "conservative_edge_pct": round((no_p_low - eff_ask) * 100, 1),
                            "liquidity": round(q["liquidity"], 1),
                        }
                    )

    signals.sort(key=lambda x: x["conservative_edge_pct"], reverse=True)
    return {
        "spot_snapshot": {
            k.upper(): {
                "spot": round(v[0], 2),
                "vol24_pct": round(v[1] * 100, 1),
                "vol7d_pct": round(v[2] * 100, 1),
            }
            for k, v in spot_cache.items()
            if v
        },
        "events_scanned": scanned_events,
        "signals": signals[:15],
    }


def scan_tech_ai_watchlist() -> list[dict[str, Any]]:
    """B3: Surface high-volume Tech/AI markets with monitorable official resolution sources & recent price moves."""
    evs = fetch_events(limit=25, pages=1, tag_slug="tech", order="volume24hr", ascending=False)
    items: list[dict[str, Any]] = []
    for ev in evs:
        vol24 = to_float(ev.get("volume24hr"), 0.0) or 0.0
        if vol24 < 5000:
            continue
        mkts = [q for m in (ev.get("markets") or []) if (q := market_yes_no_quotes(m)) is not None]
        if not mkts:
            continue
        # Find top leading outcome & biggest 24h mover
        leader = max(mkts, key=lambda q: q["yes_mid"] or 0.0)
        mover = max(mkts, key=lambda q: abs(to_float(q["raw"].get("oneDayPriceChange"), 0.0) or 0.0))
        move_24h = to_float(mover["raw"].get("oneDayPriceChange"), 0.0) or 0.0
        src = leader["resolution_source"]
        if not src:
            urls = re.findall(r"https?://[^\s)\"']+", leader["description"])
            src = urls[0] if urls else "Check description"
        items.append(
            {
                "event_title": ev.get("title"),
                "vol24": round(vol24, 0),
                "num_markets": len(mkts),
                "leader": f"{leader['group_title'] or leader['question'][:40]} ({(leader['yes_mid'] or 0)*100:.1f}%)",
                "biggest_24h_mover": f"{mover['group_title'] or mover['question'][:35]} ({move_24h*100:+.1f}%)",
                "official_source": src[:100],
            }
        )
    return items[:8]


def run_direction_b() -> dict[str, Any]:
    return {
        "weather": scan_weather_radar(max_events=25),
        "crypto": scan_crypto_vol_radar(),
        "tech_ai_watchlist": scan_tech_ai_watchlist(),
    }
