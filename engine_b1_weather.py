"""B1 Engine v3: Daytime-Max Station Bias Calibration + Gaussian Ensemble Dressing + NWS Cross-Check."""

from __future__ import annotations

import datetime as dt
import json
import math
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from polymarket_api import (
    best_book_levels,
    estimate_taker_fee_rate,
    fetch_books_parallel,
    fetch_events,
    http_get_json,
    to_float,
)
from scanner_a_structural import market_yes_no_quotes
from scanner_b_vertical import (
    CITY_COORDS,
    extract_metar_icao,
    fetch_metar_json,
    fetch_open_meteo_ensemble,
    norm_cdf,
    parse_bucket_bounds,
    parse_metar_temp_c,
    parse_target_date_from_event,
    round_half_up,
)

DATA_DIR = Path(__file__).resolve().parent / "data"
BIAS_CACHE_PATH = DATA_DIR / "station_bias_history.json"
BIAS_TMIN_CACHE_PATH = DATA_DIR / "station_bias_tmin_history.json"
NWS_GRID_CACHE_PATH = DATA_DIR / "nws_grid_cache.json"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


_HOURLY_CACHE: dict[tuple[float, float, str], tuple[float, dict[str, Any]]] = {}
_HOURLY_LOCK = threading.Lock()
_HOURLY_TTL_SEC = 300.0


def fetch_open_meteo_hourly(lat: float, lon: float, unit: str) -> dict[str, Any] | None:
    key = (round(lat, 3), round(lon, 3), unit)
    now_m = time.monotonic()
    with _HOURLY_LOCK:
        hit = _HOURLY_CACHE.get(key)
        if hit and (now_m - hit[0]) < _HOURLY_TTL_SEC:
            return hit[1]

    temp_unit = "fahrenheit" if unit == "F" else "celsius"
    params = urllib.parse.urlencode(
        {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lon:.4f}",
            "hourly": "temperature_2m",
            "temperature_unit": temp_unit,
            "past_days": 2,
            "forecast_days": 3,
            "timezone": "UTC",
        }
    )
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    for attempt in range(2):
        try:
            data = http_get_json(url, timeout=12)
            if isinstance(data, dict) and "hourly" in data:
                with _HOURLY_LOCK:
                    _HOURLY_CACHE[key] = (time.monotonic(), data)
                return data
        except Exception:
            if attempt == 0:
                time.sleep(1.2)
    return None


def fetch_nws_day_high(
    icao: str,
    lat: float,
    lon: float,
    target_date: dt.date,
    unit: str,
    grid_cache: dict[str, str],
) -> tuple[float | None, str]:
    if not icao or not icao.startswith("K"):
        return None, ""
    try:
        fc_url = grid_cache.get(icao)
        if not fc_url:
            pts = http_get_json(f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}", timeout=10)
            fc_url = pts["properties"]["forecast"]
            grid_cache[icao] = fc_url
        fc = http_get_json(fc_url, timeout=10)
        for p in fc.get("properties", {}).get("periods", []):
            if not p.get("isDaytime"):
                continue
            if (p.get("startTime") or "")[:10] == target_date.isoformat():
                temp = float(p["temperature"])
                p_unit = (p.get("temperatureUnit") or "F").upper()
                if p_unit == "F" and unit == "C":
                    temp = (temp - 32.0) * 5.0 / 9.0
                elif p_unit == "C" and unit == "F":
                    temp = temp * 9.0 / 5.0 + 32.0
                return round(temp, 1), p.get("shortForecast") or ""
    except Exception:
        return None, ""
    return None, ""


def compute_station_bias_v3(
    metar_rows: list[dict[str, Any]],
    hourly_utc: dict[str, Any] | None,
    unit: str,
    station_tz: dt.timezone,
    local_today: dt.date,
    prior_history: list[dict[str, Any]] | None = None,
    today_utc_str: str = "",
) -> tuple[float, float, float, int]:
    """Daytime-peak weighted airport station bias (METAR - OpenMeteo) blended with prior days' rolling memory.

    Returns (blended_bias, raw_live_bias, bias_std, paired_samples).
    Saving `raw_live_bias` (excluding today's prior entry) prevents same-day recursive self-blending!
    """
    if not metar_rows or not hourly_utc or "hourly" not in hourly_utc:
        return 0.0, 0.0, 0.0, 0
    times = hourly_utc["hourly"].get("time") or []
    temps = hourly_utc["hourly"].get("temperature_2m") or []
    model_by_hour: dict[str, float] = {}
    yesterday = local_today - dt.timedelta(days=1)
    model_yest_temps: list[float] = []

    for t_str, val in zip(times, temps):
        if val is None:
            continue
        fval = float(val)
        model_by_hour[t_str[:13]] = fval
        try:
            u_dt = dt.datetime.fromisoformat(t_str).replace(tzinfo=dt.timezone.utc)
            if u_dt.astimezone(station_tz).date() == yesterday:
                model_yest_temps.append(fval)
        except ValueError:
            pass

    weighted_diffs: list[tuple[float, float]] = []
    raw_diffs: list[float] = []
    metar_yest_temps: list[float] = []
    seen_hours: set[str] = set()

    for row in metar_rows:
        temp_c = parse_metar_temp_c(row.get("rawOb") or "")
        obs_epoch = row.get("obsTime")
        if temp_c is None or obs_epoch is None:
            continue
        obs_utc = dt.datetime.fromtimestamp(int(obs_epoch), tz=dt.timezone.utc)
        obs_loc = obs_utc.astimezone(station_tz)
        obs_u = (temp_c * 9.0 / 5.0 + 32.0) if unit == "F" else temp_c
        if obs_loc.date() == yesterday:
            metar_yest_temps.append(obs_u)

        nearest = (obs_utc + dt.timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
        key = nearest.strftime("%Y-%m-%dT%H")
        if key in seen_hours or key not in model_by_hour:
            continue
        seen_hours.add(key)
        diff = obs_u - model_by_hour[key]
        # Daytime heating window gets 2.5x weight because Polymarket resolves on daily HIGH
        w = 2.5 if (10 <= obs_loc.hour <= 17) else 0.6
        weighted_diffs.append((diff, w))
        raw_diffs.append(diff)

    if len(raw_diffs) < 3:
        return 0.0, 0.0, 0.0, len(raw_diffs)

    w_sum = sum(w for _, w in weighted_diffs)
    hourly_bias = sum(d * w for d, w in weighted_diffs) / max(1e-6, w_sum)

    # Blend yesterday's actual daily-max bias if we have enough observations from yesterday
    raw_live_bias = hourly_bias
    if len(metar_yest_temps) >= 12 and len(model_yest_temps) >= 18:
        yest_tmax_bias = max(metar_yest_temps) - max(model_yest_temps)
        raw_live_bias = 0.55 * yest_tmax_bias + 0.45 * hourly_bias

    cap = 5.5 if unit == "F" else 3.2
    raw_live_bias = max(-cap, min(cap, raw_live_bias))
    blended_bias = raw_live_bias

    # Only blend with STRICTLY PRIOR days (exclude today_utc_str so 30-min ticks never double-blend!)
    prior_only = [x for x in (prior_history or []) if x.get("date") != today_utc_str and x.get("bias") is not None]
    if prior_only:
        hist_vals = [float(x["bias"]) for x in prior_only[-14:]]
        weights = [0.85 ** (len(hist_vals) - 1 - i) for i in range(len(hist_vals))]
        hist_mean = sum(v * w for v, w in zip(hist_vals, weights)) / sum(weights)
        blended_bias = 0.65 * raw_live_bias + 0.35 * hist_mean

    mean_raw = sum(raw_diffs) / len(raw_diffs)
    var_raw = sum((d - mean_raw) ** 2 for d in raw_diffs) / max(1, len(raw_diffs) - 1)
    blended_bias = max(-cap, min(cap, blended_bias))
    return round(blended_bias, 2), round(raw_live_bias, 2), round(math.sqrt(var_raw), 2), len(raw_diffs)


def remaining_day_delta(
    hourly_utc: dict[str, Any] | None,
    target_date: dt.date,
    station_tz: dt.timezone,
    local_now: dt.datetime,
) -> float:
    if not hourly_utc or "hourly" not in hourly_utc:
        return 0.0
    times = hourly_utc["hourly"].get("time") or []
    temps = hourly_utc["hourly"].get("temperature_2m") or []
    all_day: list[float] = []
    rem_day: list[float] = []
    for t_str, val in zip(times, temps):
        if val is None:
            continue
        try:
            utc_dt = dt.datetime.fromisoformat(t_str).replace(tzinfo=dt.timezone.utc)
        except ValueError:
            continue
        loc_dt = utc_dt.astimezone(station_tz)
        if loc_dt.date() == target_date:
            v = float(val)
            all_day.append(v)
            if loc_dt >= local_now - dt.timedelta(minutes=30):
                rem_day.append(v)
    if not all_day:
        return 0.0
    if not rem_day:
        return -99.0
    return min(0.0, max(rem_day) - max(all_day))


def dressed_bucket_prob(
    members: list[float],
    lo: float,
    hi: float,
    sigma: float,
    obs_floor_raw: float | None = None,
) -> float:
    """Gaussian Kernel Ensemble Dressing (standard NWP post-processing against under-dispersion).

    Maps continuous temperature T -> Polymarket integer bucket [lo, hi] via half-up cutoffs [lo - 0.5, hi + 0.5].
    When `obs_floor_raw` is set (today already observed max), any density below `obs_floor_raw`
    collapses onto the observed-floor bucket so probabilities remain exact and sum to 1.
    """
    if not members:
        return 0.0
    sig = max(0.25, sigma)
    obs_round = round_half_up(obs_floor_raw) if obs_floor_raw is not None else None
    if obs_round is not None and hi < obs_round:
        return 0.0

    upper_cut = math.inf if math.isinf(hi) else (hi + 0.5)
    lower_cut = -math.inf if math.isinf(lo) else (lo - 0.5)

    total_p = 0.0
    for mu in members:
        p_hi = 1.0 if math.isinf(upper_cut) else norm_cdf((upper_cut - mu) / sig)
        if obs_round is not None and lo <= obs_round <= hi:
            # Observed floor bucket absorbs all probability mass <= upper_cut
            p_lo = 0.0
        else:
            p_lo = 0.0 if math.isinf(lower_cut) else norm_cdf((lower_cut - mu) / sig)
        total_p += max(0.0, p_hi - p_lo)
    return total_p / len(members)


def analyze_weather_event_v3(
    ev: dict[str, Any],
    now_utc: dt.datetime,
    grid_cache: dict[str, str],
    bias_history: dict[str, Any],
) -> dict[str, Any] | None:
    title_low_check = (ev.get("title") or "").lower()
    # Strictly only model daily HIGHEST temperature events (never mix Lowest/precipitation/snowfall with Tmax model!)
    if "highest temperature" not in title_low_check or "lowest" in title_low_check:
        return None
    target_date = parse_target_date_from_event(ev)
    if not target_date:
        return None
    raw_mkts = ev.get("markets") or []
    active = [q for m in raw_mkts if (q := market_yes_no_quotes(m)) is not None]
    if len(active) < 3:
        return None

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
    buckets.sort(key=lambda b: b["low"])

    desc = active[0]["description"]
    res_src = active[0]["resolution_source"]
    is_metar_official = "aviationweather.gov" in (res_src + " " + desc).lower()
    icao = extract_metar_icao(res_src + " " + desc)

    metar_rows: list[dict[str, Any]] = []
    lat: float | None = None
    lon: float | None = None
    if icao:
        metar_rows = fetch_metar_json(icao, hours=48)
        for row in metar_rows:
            if row.get("lat") is not None and row.get("lon") is not None:
                lat, lon = float(row["lat"]), float(row["lon"])
                break
    if lat is None or lon is None:
        title_low = (ev.get("title") or "").lower()
        for city, coords in CITY_COORDS.items():
            if city in title_low:
                lat, lon = coords
                break
    if lat is None or lon is None:
        return None

    ens = fetch_open_meteo_ensemble(lat, lon, unit=unit, forecast_days=5)
    if not ens or "daily" not in ens:
        return None
    hourly_utc = fetch_open_meteo_hourly(lat, lon, unit=unit)

    utc_offset_sec = int(ens.get("utc_offset_seconds", 0))
    station_tz = dt.timezone(dt.timedelta(seconds=utc_offset_sec))
    local_now = now_utc.astimezone(station_tz)
    local_today = local_now.date()

    prior_samples = (bias_history.get(icao or "") or {}).get("samples") if icao else None
    today_utc_str = now_utc.strftime("%Y-%m-%d")
    bias_mean, raw_live_bias, bias_std, bias_samples = compute_station_bias_v3(
        metar_rows, hourly_utc, unit, station_tz, local_today, prior_samples, today_utc_str=today_utc_str
    )
    precision_mode = "0.1C" if "one decimal place" in desc.lower() else "1DEG"
    nws_high, nws_summary = fetch_nws_day_high(icao or "", lat, lon, target_date, unit, grid_cache)

    obs_temps_unit: list[float] = []
    latest_obs_temp: float | None = None
    latest_obs_local: str | None = None
    has_next_day_routine = False
    for row in metar_rows:
        temp_c = parse_metar_temp_c(row.get("rawOb") or "")
        obs_epoch = row.get("obsTime")
        if temp_c is None or obs_epoch is None:
            continue
        obs_local = dt.datetime.fromtimestamp(int(obs_epoch), tz=dt.timezone.utc).astimezone(station_tz)
        t_val = (temp_c * 9.0 / 5.0 + 32.0) if unit == "F" else temp_c
        if latest_obs_temp is None:
            latest_obs_temp = round(t_val, 1)
            latest_obs_local = obs_local.strftime("%m-%d %H:%M")
        if obs_local.date() == target_date:
            obs_temps_unit.append(t_val)
        elif obs_local.date() > target_date:
            has_next_day_routine = True

    obs_max_raw = max(obs_temps_unit) if obs_temps_unit else None
    obs_max_rounded = round_half_up(obs_max_raw) if obs_max_raw is not None else None
    days_ahead = (target_date - local_today).days

    if target_date < local_today and is_metar_official and obs_max_rounded is not None and has_next_day_routine:
        day_status = "COMPLETED_METAR"
    elif target_date == local_today:
        day_status = "IN_PROGRESS"
    elif target_date > local_today:
        day_status = "FUTURE"
    else:
        day_status = "PAST_OTHER"

    daily = ens["daily"]
    dates = daily.get("time") or []
    target_str = target_date.isoformat()
    ens_members: list[float] = []
    if target_str in dates:
        idx = dates.index(target_str)
        for k, vals in daily.items():
            if k.startswith("temperature_2m_max") and isinstance(vals, list) and idx < len(vals) and vals[idx] is not None:
                ens_members.append(float(vals[idx]))

    if not ens_members and day_status != "COMPLETED_METAR":
        return None

    # Only apply remaining-day diurnal adjustment when we have an official METAR floor!
    # Prevents non-METAR stations (e.g., Hong Kong HKO) from collapsing to -99C in the evening.
    if day_status == "IN_PROGRESS" and is_metar_official and obs_max_raw is not None:
        rem_delta = remaining_day_delta(hourly_utc, target_date, station_tz, local_now)
        if rem_delta <= -90.0:
            rem_delta = 0.0
    else:
        rem_delta = 0.0
    raw_ens_mean = round(sum(ens_members) / len(ens_members), 1) if ens_members else None

    effective_shift = bias_mean
    nws_disagreement = 0.0
    if nws_high is not None and raw_ens_mean is not None:
        # Measure genuine NWS vs Bias-Calibrated Model disagreement BEFORE blending!
        nws_disagreement = abs((raw_ens_mean + bias_mean) - nws_high)
        nws_shift = nws_high - raw_ens_mean
        effective_shift = (0.5 * bias_mean + 0.5 * nws_shift) if bias_samples >= 6 else (0.65 * nws_shift)

    # Calibrated members BEFORE floor (floor handled analytically inside dressed_bucket_prob)
    cal_members_pre_floor = [
        m_val + effective_shift + (rem_delta if day_status == "IN_PROGRESS" else 0.0) for m_val in ens_members
    ]
    eff_display_members = [
        max(c, obs_max_raw) if (day_status == "IN_PROGRESS" and is_metar_official and obs_max_raw is not None) else c
        for c in cal_members_pre_floor
    ]
    cal_mean = (
        round(sum(eff_display_members) / len(eff_display_members), 1)
        if eff_display_members
        else (round(obs_max_raw, 1) if obs_max_raw is not None else None)
    )

    # Calibrated dressing uncertainty sigma (anti-overconfidence!)
    if unit == "F":
        base_lead_sigma = 0.8 if (day_status == "IN_PROGRESS" and local_now.hour >= 17) else (1.5 if days_ahead <= 0 else (2.1 if days_ahead == 1 else 2.8))
    else:
        base_lead_sigma = 0.45 if (day_status == "IN_PROGRESS" and local_now.hour >= 17) else (0.85 if days_ahead <= 0 else (1.15 if days_ahead == 1 else 1.55))
        if not is_metar_official:
            base_lead_sigma += 0.15
    dress_sigma = round(
        math.sqrt(base_lead_sigma**2 + (0.5 * min(bias_std, 3.0)) ** 2 + (0.45 * nws_disagreement) ** 2), 2
    )

    bucket_rows: list[dict[str, Any]] = []
    signals: list[dict[str, Any]] = []
    traps_caught = 0
    obs_floor = obs_max_raw if (day_status == "IN_PROGRESS" and is_metar_official) else None

    for b in buckets:
        lo, hi = b["low"], b["high"]
        q = b["q"]

        if day_status == "COMPLETED_METAR" and obs_max_rounded is not None:
            raw_p = 1.0 if (lo <= obs_max_rounded <= hi) else 0.0
            cal_p = raw_p
            kind = "METAR_FINAL"
        else:
            raw_hits = sum(1 for m_val in ens_members if lo <= round_half_up(m_val) <= hi)
            raw_p = raw_hits / len(ens_members)
            cal_p = dressed_bucket_prob(cal_members_pre_floor, lo, hi, dress_sigma, obs_floor_raw=obs_floor)
            if day_status == "IN_PROGRESS" and is_metar_official and obs_max_rounded is not None and hi < obs_max_rounded:
                cal_p = 0.0
                kind = "METAR_DEAD_BUCKET"
            else:
                kind = "CALIBRATED_ENSEMBLE_V3"

        yes_ask = q["yes_ask"]
        no_ask = q["no_ask"]
        yes_mid = q["yes_mid"] or 0.0

        trap_note = ""
        if yes_ask is not None and (raw_p - yes_ask) >= 0.15 and (cal_p - yes_ask) < 0.05:
            trap_note = "偏差陷阱(YES)"
            traps_caught += 1
        elif no_ask is not None and ((1.0 - raw_p) - no_ask) >= 0.15 and ((1.0 - cal_p) - no_ask) < 0.05:
            trap_note = "偏差陷阱(NO)"
            traps_caught += 1

        bucket_rows.append(
            {
                "market_id": q["market_id"],
                "label": q["group_title"],
                "raw_prob": round(raw_p, 3),
                "cal_prob": round(cal_p, 3),
                "market_mid": round(yes_mid, 3),
                "yes_bid": q["yes_bid"],
                "yes_ask": yes_ask,
                "no_ask": no_ask,
                "yes_token": q["yes_token"],
                "no_token": q["no_token"],
                "liquidity": round(q["liquidity"], 1),
                "trap_note": trap_note,
            }
        )

        # Conservative edge threshold & price bounds (avoid extreme pennies unless METAR deterministic)
        is_det = kind in ("METAR_FINAL", "METAR_DEAD_BUCKET")
        min_edge = 0.015 if is_det else 0.08
        for side, prob, ask, tok in [
            ("YES", cal_p, yes_ask, q["yes_token"]),
            ("NO", 1.0 - cal_p, no_ask, q["no_token"]),
        ]:
            if ask is None:
                continue
            if not is_det and not (0.10 <= ask <= 0.88):
                continue
            if is_det and not (0.02 <= ask <= 0.985):
                continue
            fee = estimate_taker_fee_rate(q["raw"], ask)
            if fee <= 0.0 and q["raw"].get("feesEnabled"):
                fee = 0.01
            eff = ask * (1.0 + fee)
            net_edge = prob - eff
            if net_edge < min_edge:
                continue

            nws_agrees = False
            if nws_high is not None:
                nws_in = lo <= round_half_up(nws_high) <= hi
                nws_agrees = (side == "YES" and nws_in) or (side == "NO" and not nws_in)

            if is_det or (nws_agrees and net_edge >= 0.12):
                grade = "A+"
            elif net_edge >= 0.14:
                grade = "A"
            else:
                grade = "B"

            # Apply 0.85x shrinkage haircut to edge before Quarter-Kelly sizing
            shrunk_edge = net_edge * (1.0 if is_det else 0.85)
            kelly_usd = round(min(10.0, max(2.0, 100.0 * 0.25 * (shrunk_edge / max(0.08, 1.0 - eff)))), 2)
            nws_str = f"{nws_high}°{unit}({'同向' if nws_agrees else '反向'})" if nws_high is not None else "无"
            obs_str = f"{obs_max_raw:.1f}°{unit}" if obs_max_raw is not None else "暂无"
            reason_cn = (
                f"实测高 {obs_str} | 偏差 {bias_mean:+.2f}°{unit}(n={bias_samples}) | "
                f"原始{raw_ens_mean}→校准{cal_mean}°{unit}(σ={dress_sigma}) | NWS:{nws_str} | "
                f"胜率{prob*100:.1f}% vs 含费{eff*100:.1f}¢(费{fee*100:.1f}%) → 净优势+{net_edge*100:.1f}%"
            )
            signals.append(
                {
                    "grade": grade,
                    "kind": kind,
                    "precision_mode": precision_mode,
                    "event_title": ev.get("title"),
                    "event_slug": ev.get("slug"),
                    "market_id": q["market_id"],
                    "bucket": q["group_title"],
                    "side": side,
                    "token_id": tok,
                    "yes_token_id": q["yes_token"],
                    "no_token_id": q["no_token"],
                    "icao": icao or "N/A",
                    "unit": unit,
                    "day_status": day_status,
                    "local_time": local_now.strftime("%m-%d %H:%M"),
                    "obs_max": obs_str,
                    "raw_mean": raw_ens_mean,
                    "cal_mean": cal_mean,
                    "station_bias": bias_mean,
                    "bias_samples": bias_samples,
                    "dress_sigma": dress_sigma,
                    "nws_high": nws_high,
                    "nws_agrees": nws_agrees,
                    "raw_prob": round(raw_p if side == "YES" else 1.0 - raw_p, 3),
                    "cal_prob": round(prob, 3),
                    "ask": round(ask, 4),
                    "fee_rate": round(fee, 4),
                    "eff_ask": round(eff, 4),
                    "fee_pct": round(fee * 100, 2),
                    "net_edge_pct": round(net_edge * 100, 1),
                    "ev_roi_pct": round(((prob / eff) - 1.0) * 100, 1),
                    "kelly_usd": kelly_usd,
                    "vol24": round(to_float(ev.get("volume24hr"), 0.0) or 0.0, 0),
                    "is_city_top_pick": False,
                    "reason_cn": reason_cn,
                    "raw_market": None,
                }
            )

    # Mark only the single highest-edge signal per city/event to prevent correlated double-betting
    if signals:
        signals.sort(key=lambda s: (0 if s["grade"] == "A+" else 1, -s["net_edge_pct"]))
        signals[0]["is_city_top_pick"] = True

    return {
        "event_title": ev.get("title"),
        "event_slug": ev.get("slug"),
        "target_date": target_date.isoformat(),
        "icao": icao or "N/A",
        "is_metar_official": is_metar_official,
        "unit": unit,
        "day_status": day_status,
        "local_time": local_now.strftime("%m-%d %H:%M"),
        "latest_obs": f"{latest_obs_temp}°{unit} ({latest_obs_local})" if latest_obs_temp is not None else "暂无",
        "obs_max": f"{obs_max_raw:.1f}°{unit} (取整 {obs_max_rounded})" if obs_max_raw is not None else "暂无",
        "raw_ens_mean": raw_ens_mean,
        "cal_mean": cal_mean,
        "station_bias": bias_mean,
        "raw_live_bias": raw_live_bias,
        "bias_std": bias_std,
        "bias_samples": bias_samples,
        "precision_mode": precision_mode,
        "dress_sigma": dress_sigma,
        "effective_shift": round(effective_shift, 2),
        "nws_high": nws_high,
        "nws_summary": nws_summary,
        "ens_count": len(ens_members),
        "vol24": round(to_float(ev.get("volume24hr"), 0.0) or 0.0, 0),
        "traps_caught": traps_caught,
        "buckets": bucket_rows,
        "signals": signals,
    }


def run_b1_weather_engine(max_events: int = 30) -> dict[str, Any]:
    now_utc = dt.datetime.now(dt.timezone.utc)
    grid_cache = _load_json(NWS_GRID_CACHE_PATH)
    bias_history = _load_json(BIAS_CACHE_PATH)

    evs = fetch_events(limit=max_events, pages=1, tag_slug="weather", order="volume24hr", ascending=False)
    cities: list[dict[str, Any]] = []
    raw_signals: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(analyze_weather_event_v3, ev, now_utc, grid_cache, bias_history) for ev in evs]
        for fut in as_completed(futs):
            try:
                res = fut.result()
                if res:
                    cities.append(res)
                    raw_signals.extend(res["signals"])
                    if res["icao"] != "N/A" and res["bias_samples"] >= 6:
                        entry = bias_history.setdefault(res["icao"], {"unit": res["unit"], "samples": []})
                        day_key = now_utc.strftime("%Y-%m-%d")
                        samples = [x for x in entry["samples"] if x.get("date") != day_key]
                        # Save UNBLENDED raw_live_bias to prevent recursive double-EWMA snowball!
                        samples.append({"date": day_key, "bias": res["raw_live_bias"], "n": res["bias_samples"]})
                        entry["samples"] = samples[-30:]
            except Exception:
                continue

    _save_json(NWS_GRID_CACHE_PATH, grid_cache)
    _save_json(BIAS_CACHE_PATH, bias_history)

    grade_rank = {"A+": 0, "A": 1, "B": 2}
    raw_signals.sort(key=lambda s: (0 if s["is_city_top_pick"] else 1, grade_rank.get(s["grade"], 9), -s["net_edge_pct"]))
    top_slice = raw_signals[:20]
    books = fetch_books_parallel([s["token_id"] for s in top_slice])
    verified: list[dict[str, Any]] = []
    for s in top_slice:
        _, _, book_ask, depth_usd = best_book_levels(books.get(s["token_id"]))
        if book_ask is None or depth_usd < 15.0:
            continue
        is_det = s["kind"] in ("METAR_FINAL", "METAR_DEAD_BUCKET")
        fee_rate = float(s.get("fee_rate") or 0.0)
        eff_ask = book_ask * (1.0 + fee_rate)
        net_edge = s["cal_prob"] - eff_ask
        min_edge = 0.015 if is_det else 0.08
        if net_edge < min_edge:
            continue
        shrunk_edge = net_edge * (1.0 if is_det else 0.85)
        s["clob_ask"] = round(book_ask, 4)
        s["eff_ask"] = round(eff_ask, 4)
        s["fee_pct"] = round(fee_rate * 100, 2)
        s["clob_depth_usd"] = depth_usd
        s["net_edge_pct"] = round(net_edge * 100, 1)
        s["ev_roi_pct"] = round(((s["cal_prob"] / eff_ask) - 1.0) * 100, 1) if eff_ask > 0 else 0.0
        s["kelly_usd"] = round(min(10.0, max(2.0, 100.0 * 0.25 * (shrunk_edge / max(0.08, 1.0 - eff_ask)))), 2)
        nws_str = f"{s['nws_high']}°{s['unit']}({'同向' if s['nws_agrees'] else '反向'})" if s.get("nws_high") is not None else "无"
        s["reason_cn"] = (
            f"实测高 {s['obs_max']} | 偏差 {s['station_bias']:+.2f}°{s['unit']}(n={s['bias_samples']}) | "
            f"原始{s['raw_mean']}→校准{s['cal_mean']}°{s['unit']}(σ={s['dress_sigma']}) | NWS:{nws_str} | "
            f"胜率{s['cal_prob']*100:.1f}% vs 含费{eff_ask*100:.1f}¢(费{fee_rate*100:.1f}%) → 净优势+{net_edge*100:.1f}%"
        )
        verified.append(s)

    cities.sort(key=lambda c: (-len(c["signals"]), -c["vol24"]))
    total_traps = sum(c["traps_caught"] for c in cities)
    return {
        "algo_version": "v3_gaussian_dressing",
        "updated_at": now_utc.isoformat(),
        "cities_analyzed": len(cities),
        "verified_signals": verified,
        "traps_caught": total_traps,
        "cities": cities,
    }


# ==============================================================================
# Lowest-Temperature Blue-Ocean EMOS Engine (decoupled from v3/v4 Tmax engine)
# ==============================================================================

def dressed_bucket_prob_min(
    members: list[float],
    lo: float,
    hi: float,
    sigma: float,
    obs_ceiling_raw: float | None = None,
) -> float:
    """Analytical Gaussian dressing probability for daily LOWEST temperature.

    Exact physical mirror of Tmax: an already-observed METAR reading acts as an
    upper CEILING — the day's minimum can NEVER finish strictly above obs_round.
    """
    if not members:
        return 0.0
    sig = max(0.25, sigma)
    obs_round = round_half_up(obs_ceiling_raw) if obs_ceiling_raw is not None else None
    if obs_round is not None and lo > obs_round:
        return 0.0

    upper_cut = math.inf if math.isinf(hi) else (hi + 0.5)
    lower_cut = -math.inf if math.isinf(lo) else (lo - 0.5)

    total_p = 0.0
    for mu in members:
        if obs_round is not None and lo <= obs_round <= hi:
            # Observed ceiling bucket absorbs all probability mass >= lower_cut
            p_hi = 1.0
        else:
            p_hi = 1.0 if math.isinf(upper_cut) else norm_cdf((upper_cut - mu) / sig)
        p_lo = 0.0 if math.isinf(lower_cut) else norm_cdf((lower_cut - mu) / sig)
        total_p += max(0.0, p_hi - p_lo)
    return total_p / len(members)


def compute_nocturnal_bias(
    metar_rows: list[dict[str, Any]],
    hourly_utc: dict[str, Any] | None,
    unit: str,
    station_tz: dt.timezone,
    local_today: dt.date,
    prior_samples: list[dict[str, Any]] | None = None,
    today_utc_str: str | None = None,
) -> tuple[float, float, float, int]:
    """Nocturnal/dawn weighted station bias (22:00-09:00 local weighted 2.2x).

    Returns (blended_bias, raw_live_bias, weighted_std, sample_count).
    Saves unblended raw_live_bias to prevent recursive double-EWMA snowball.
    """
    if not metar_rows or not hourly_utc or "hourly" not in hourly_utc:
        return 0.0, 0.0, 0.0, 0
    times = hourly_utc["hourly"].get("time") or []
    temps = hourly_utc["hourly"].get("temperature_2m") or []
    fmap: dict[str, float] = {}
    for t_str, val in zip(times, temps):
        if val is not None:
            fmap[t_str[:13]] = float(val)

    diffs: list[float] = []
    weights: list[float] = []
    seen_hours: set[str] = set()
    for row in metar_rows:
        obs_epoch = row.get("obsTime")
        temp_c = parse_metar_temp_c(row.get("rawOb") or "")
        if obs_epoch is None or temp_c is None:
            continue
        obs_utc = dt.datetime.fromtimestamp(int(obs_epoch), tz=dt.timezone.utc)
        obs_loc = obs_utc.astimezone(station_tz)
        if obs_loc.date() > local_today:
            continue
        key = (obs_utc + dt.timedelta(minutes=30)).strftime("%Y-%m-%dT%H")
        if key not in fmap or key in seen_hours:
            continue
        seen_hours.add(key)
        obs_val = (temp_c * 9.0 / 5.0 + 32.0) if unit == "F" else temp_c
        diff = obs_val - fmap[key]
        if abs(diff) > (18.0 if unit == "F" else 10.0):
            continue
        # Nocturnal radiational-cooling hours get 2.2x weight
        w = 2.2 if (obs_loc.hour >= 22 or obs_loc.hour <= 9) else 1.0
        diffs.append(diff)
        weights.append(w)

    if len(diffs) < 4:
        return 0.0, 0.0, 0.0, len(diffs)

    w_sum = sum(weights)
    raw_mean = sum(d * w for d, w in zip(diffs, weights)) / w_sum
    w_var = sum(w * (d - raw_mean) ** 2 for d, w in zip(diffs, weights)) / w_sum
    w_std = math.sqrt(max(0.0, w_var))

    cap = 6.0 if unit == "F" else 3.5
    raw_live_bias = max(-cap, min(cap, raw_mean))

    blended = raw_live_bias
    if prior_samples:
        valid_priors = [
            float(p["bias"])
            for p in prior_samples[-10:]
            if isinstance(p, dict) and p.get("bias") is not None and (not today_utc_str or p.get("date") != today_utc_str)
        ]
        if valid_priors:
            prior_avg = sum(valid_priors) / len(valid_priors)
            blended = 0.65 * raw_live_bias + 0.35 * prior_avg

    return round(blended, 2), round(raw_live_bias, 2), round(w_std, 2), len(diffs)


def remaining_day_delta_min(
    hourly_utc: dict[str, Any] | None,
    target_date: dt.date,
    station_tz: dt.timezone,
    local_now: dt.datetime,
    unit: str = "C",
    obs_min_raw: float | None = None,
) -> tuple[float, bool]:
    """Return (min(rem_vals) - min(full_vals), evening_drop_risk).

    Detects whether a late-evening cold front (20:00-23:59) could drop near/below
    the morning minimum — anchored to BOTH forecast min and observed min, scaled by °C/°F.
    """
    if not hourly_utc or "hourly" not in hourly_utc:
        return 0.0, True
    times = hourly_utc["hourly"].get("time") or []
    temps = hourly_utc["hourly"].get("temperature_2m") or []
    full_vals: list[float] = []
    rem_vals: list[float] = []
    eve_vals: list[float] = []
    for t_str, val in zip(times, temps):
        if val is None:
            continue
        try:
            u_dt = dt.datetime.strptime(t_str[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=dt.timezone.utc)
        except Exception:
            continue
        loc_dt = u_dt.astimezone(station_tz)
        if loc_dt.date() != target_date:
            continue
        fv = float(val)
        full_vals.append(fv)
        if loc_dt >= local_now - dt.timedelta(minutes=30):
            rem_vals.append(fv)
        if loc_dt.hour >= 20:
            eve_vals.append(fv)

    if not full_vals or not rem_vals:
        return 0.0, False
    full_min = min(full_vals)
    rem_min = min(rem_vals)
    margin = 1.8 if unit == "F" else 1.0
    anchor = max(full_min, obs_min_raw) if obs_min_raw is not None else full_min
    evening_drop_risk = bool(eve_vals) and (min(eve_vals) <= anchor + margin)
    # Positive delta means the remaining day stays warmer than the already-passed trough
    return round(max(0.0, rem_min - full_min), 2), evening_drop_risk


def compute_emos_sigma_min(
    members: list[float],
    unit: str,
    days_ahead: int,
    day_status: str,
    local_hour: int,
    evening_drop_risk: bool,
    bias_std: float,
    is_metar_official: bool,
) -> tuple[float, float]:
    """EMOS dynamic sigma incorporating ensemble member spread (PV-forecasting style)."""
    if len(members) >= 2:
        mu = sum(members) / len(members)
        ens_spread = math.sqrt(sum((x - mu) ** 2 for x in members) / len(members))
    else:
        ens_spread = 0.0

    if unit == "F":
        if day_status == "IN_PROGRESS" and local_hour >= 10 and not evening_drop_risk:
            base = 1.0
        elif days_ahead <= 0:
            base = 1.7
        elif days_ahead == 1:
            base = 2.3
        else:
            base = 3.0
    else:
        if day_status == "IN_PROGRESS" and local_hour >= 10 and not evening_drop_risk:
            base = 0.55
        elif days_ahead <= 0:
            base = 0.95
        elif days_ahead == 1:
            base = 1.25
        else:
            base = 1.65
        if not is_metar_official:
            base += 0.15

    sigma = math.sqrt(base**2 + (0.35 * min(ens_spread, 4.0)) ** 2 + (0.5 * min(bias_std, 3.0)) ** 2)
    return round(sigma, 2), round(ens_spread, 2)


def analyze_lowest_temp_event(
    ev: dict[str, Any],
    now_utc: dt.datetime,
    bias_history: dict[str, Any],
) -> dict[str, Any] | None:
    """Analyze a Polymarket daily LOWEST temperature event using EMOS + METAR ceiling."""
    title_low_check = (ev.get("title") or "").lower()
    if "lowest temperature" not in title_low_check or "highest" in title_low_check:
        return None
    target_date = parse_target_date_from_event(ev)
    if not target_date:
        return None
    raw_mkts = ev.get("markets") or []
    active = [q for m in raw_mkts if (q := market_yes_no_quotes(m)) is not None]
    if len(active) < 3:
        return None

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
    buckets.sort(key=lambda b: b["low"])

    desc = active[0]["description"]
    res_src = active[0]["resolution_source"]
    is_metar_official = "aviationweather.gov" in (res_src + " " + desc).lower()
    icao = extract_metar_icao(res_src + " " + desc)

    metar_rows: list[dict[str, Any]] = []
    lat: float | None = None
    lon: float | None = None
    if icao:
        metar_rows = fetch_metar_json(icao, hours=48)
        for row in metar_rows:
            if row.get("lat") is not None and row.get("lon") is not None:
                lat, lon = float(row["lat"]), float(row["lon"])
                break
    if lat is None or lon is None:
        title_low = (ev.get("title") or "").lower()
        for city, coords in CITY_COORDS.items():
            if city in title_low:
                lat, lon = coords
                break
    if lat is None or lon is None:
        return None

    ens = fetch_open_meteo_ensemble(lat, lon, unit=unit, forecast_days=5)
    if not ens or "daily" not in ens:
        return None
    hourly_utc = fetch_open_meteo_hourly(lat, lon, unit=unit)

    utc_offset_sec = int(ens.get("utc_offset_seconds", 0))
    station_tz = dt.timezone(dt.timedelta(seconds=utc_offset_sec))
    local_now = now_utc.astimezone(station_tz)
    local_today = local_now.date()

    prior_samples = (bias_history.get(icao or "") or {}).get("samples") if icao else None
    today_utc_str = now_utc.strftime("%Y-%m-%d")
    bias_mean, raw_live_bias, bias_std, bias_samples = compute_nocturnal_bias(
        metar_rows, hourly_utc, unit, station_tz, local_today, prior_samples, today_utc_str=today_utc_str
    )
    precision_mode = "0.1C" if "one decimal place" in desc.lower() else "1DEG"

    obs_temps_unit: list[float] = []
    latest_obs_temp: float | None = None
    latest_obs_local: str | None = None
    has_next_day_routine = False
    for row in metar_rows:
        temp_c = parse_metar_temp_c(row.get("rawOb") or "")
        obs_epoch = row.get("obsTime")
        if temp_c is None or obs_epoch is None:
            continue
        obs_local = dt.datetime.fromtimestamp(int(obs_epoch), tz=dt.timezone.utc).astimezone(station_tz)
        t_val = (temp_c * 9.0 / 5.0 + 32.0) if unit == "F" else temp_c
        if latest_obs_temp is None:
            latest_obs_temp = round(t_val, 1)
            latest_obs_local = obs_local.strftime("%m-%d %H:%M")
        if obs_local.date() == target_date:
            obs_temps_unit.append(t_val)
        elif obs_local.date() > target_date:
            has_next_day_routine = True

    obs_min_raw = min(obs_temps_unit) if obs_temps_unit else None
    obs_min_rounded = round_half_up(obs_min_raw) if obs_min_raw is not None else None
    days_ahead = (target_date - local_today).days

    if target_date < local_today and is_metar_official and obs_min_rounded is not None and has_next_day_routine:
        day_status = "COMPLETED_METAR"
    elif target_date == local_today:
        day_status = "IN_PROGRESS"
    elif target_date > local_today:
        day_status = "FUTURE"
    else:
        day_status = "PAST_OTHER"

    daily = ens["daily"]
    dates = daily.get("time") or []
    target_str = target_date.isoformat()
    ens_members: list[float] = []
    if target_str in dates:
        idx = dates.index(target_str)
        for k, vals in daily.items():
            if k.startswith("temperature_2m_min") and isinstance(vals, list) and idx < len(vals) and vals[idx] is not None:
                ens_members.append(float(vals[idx]))

    if not ens_members and day_status != "COMPLETED_METAR":
        return None

    evening_drop_risk = False
    if day_status == "IN_PROGRESS" and is_metar_official and obs_min_raw is not None:
        rem_delta, evening_drop_risk = remaining_day_delta_min(
            hourly_utc, target_date, station_tz, local_now, unit=unit, obs_min_raw=obs_min_raw
        )
    else:
        rem_delta = 0.0

    raw_ens_mean = round(sum(ens_members) / len(ens_members), 1) if ens_members else None
    cal_members_pre_ceiling = [m_val + bias_mean + rem_delta for m_val in ens_members]
    eff_display_members = [
        min(c, obs_min_raw) if (day_status == "IN_PROGRESS" and is_metar_official and obs_min_raw is not None) else c
        for c in cal_members_pre_ceiling
    ]
    cal_mean = (
        round(sum(eff_display_members) / len(eff_display_members), 1)
        if eff_display_members
        else (round(obs_min_raw, 1) if obs_min_raw is not None else None)
    )

    dress_sigma, ens_spread = compute_emos_sigma_min(
        ens_members, unit, days_ahead, day_status, local_now.hour, evening_drop_risk, bias_std, is_metar_official
    )

    bucket_rows: list[dict[str, Any]] = []
    signals: list[dict[str, Any]] = []
    traps_caught = 0

    for b in buckets:
        lo, hi, q = b["low"], b["high"], b["q"]
        if day_status == "COMPLETED_METAR" and obs_min_rounded is not None:
            cal_p = 1.0 if lo <= obs_min_rounded <= hi else 0.0
            raw_p = cal_p
            kind = "METAR_FINAL"
        else:
            raw_p = dressed_bucket_prob_min(ens_members, lo, hi, 0.25, None)
            if day_status == "IN_PROGRESS" and is_metar_official and obs_min_rounded is not None and lo > obs_min_rounded:
                cal_p = 0.0
                kind = "METAR_DEAD_BUCKET"
            else:
                ceil = obs_min_raw if (day_status == "IN_PROGRESS" and is_metar_official) else None
                cal_p = dressed_bucket_prob_min(cal_members_pre_ceiling, lo, hi, dress_sigma, obs_ceiling_raw=ceil)
                kind = "EMOS_TMIN_MODEL"

        yes_mid = q["yes_mid"] if q["yes_mid"] is not None else 0.0
        yes_ask = q["yes_ask"]
        no_ask = q["no_ask"]
        trap_note = ""
        if raw_p >= 0.45 and cal_p <= 0.25 and yes_mid >= 0.30:
            trap_note = "过度自信/辐射偏差陷阱"
            traps_caught += 1

        bucket_rows.append(
            {
                "label": q["group_title"],
                "raw_prob": round(raw_p, 3),
                "cal_prob": round(cal_p, 3),
                "market_mid": round(yes_mid, 3),
                "yes_ask": round(yes_ask, 3) if yes_ask is not None else None,
                "no_ask": round(no_ask, 3) if no_ask is not None else None,
                "liquidity": round(q["liquidity"], 1),
                "trap_note": trap_note,
            }
        )

        is_det = kind in ("METAR_FINAL", "METAR_DEAD_BUCKET")
        min_edge = 0.015 if is_det else 0.07
        for side, prob, ask, tok in [
            ("YES", cal_p, yes_ask, q["yes_token"]),
            ("NO", 1.0 - cal_p, no_ask, q["no_token"]),
        ]:
            if ask is None:
                continue
            if not is_det and not (0.12 <= ask <= 0.94):
                continue
            if is_det and not (0.02 <= ask <= 0.985):
                continue
            fee = estimate_taker_fee_rate(q["raw"], ask)
            if fee <= 0.0 and q["raw"].get("feesEnabled"):
                fee = 0.01
            eff = ask * (1.0 + fee)
            net_edge = prob - eff
            if net_edge < min_edge:
                continue

            if is_det:
                grade = "A+"
            elif net_edge >= 0.13 and is_metar_official:
                grade = "A"
            else:
                grade = "B"

            shrunk_edge = net_edge * (1.0 if is_det else 0.80)
            kelly_usd = round(min(6.0, max(2.0, 100.0 * 0.20 * (shrunk_edge / max(0.08, 1.0 - eff)))), 2)
            obs_str = f"{obs_min_raw:.1f}°{unit}" if obs_min_raw is not None else "暂无"
            risk_txt = " | ⚠️晚间冷锋风险" if evening_drop_risk else ""
            reason_cn = (
                f"最低温蓝海 | 实测低 {obs_str} | 夜间偏差 {bias_mean:+.2f}°{unit}(n={bias_samples}) | "
                f"原始{raw_ens_mean}→校准{cal_mean}°{unit}(EMOS σ={dress_sigma}, 离散={ens_spread}){risk_txt} | "
                f"胜率{prob*100:.1f}% vs 含费{eff*100:.1f}¢ → 净优势+{net_edge*100:.1f}%"
            )
            signals.append(
                {
                    "grade": grade,
                    "kind": kind,
                    "temp_mode": "LOW",
                    "precision_mode": precision_mode,
                    "is_metar_official": is_metar_official,
                    "days_ahead": days_ahead,
                    "evening_drop_risk": evening_drop_risk,
                    "event_title": ev.get("title"),
                    "event_slug": ev.get("slug"),
                    "market_id": q["market_id"],
                    "bucket": q["group_title"],
                    "side": side,
                    "token_id": tok,
                    "yes_token_id": q["yes_token"],
                    "no_token_id": q["no_token"],
                    "icao": icao or "N/A",
                    "unit": unit,
                    "day_status": day_status,
                    "local_time": local_now.strftime("%m-%d %H:%M"),
                    "obs_min": obs_str,
                    "raw_mean": raw_ens_mean,
                    "cal_mean": cal_mean,
                    "station_bias": bias_mean,
                    "bias_samples": bias_samples,
                    "dress_sigma": dress_sigma,
                    "ens_spread": ens_spread,
                    "raw_prob": round(raw_p if side == "YES" else 1.0 - raw_p, 3),
                    "cal_prob": round(prob, 3),
                    "ask": round(ask, 4),
                    "fee_rate": round(fee, 4),
                    "eff_ask": round(eff, 4),
                    "fee_pct": round(fee * 100, 2),
                    "net_edge_pct": round(net_edge * 100, 1),
                    "ev_roi_pct": round(((prob / eff) - 1.0) * 100, 1),
                    "kelly_usd": kelly_usd,
                    "vol24": round(to_float(ev.get("volume24hr"), 0.0) or 0.0, 0),
                    "is_city_top_pick": False,
                    "reason_cn": reason_cn,
                }
            )

    if signals:
        signals.sort(key=lambda s: (0 if s["grade"] == "A+" else 1, -s["net_edge_pct"]))
        signals[0]["is_city_top_pick"] = True

    return {
        "event_title": ev.get("title"),
        "event_slug": ev.get("slug"),
        "target_date": target_date.isoformat(),
        "temp_mode": "LOW",
        "icao": icao or "N/A",
        "is_metar_official": is_metar_official,
        "unit": unit,
        "day_status": day_status,
        "local_time": local_now.strftime("%m-%d %H:%M"),
        "latest_obs": f"{latest_obs_temp}°{unit} ({latest_obs_local})" if latest_obs_temp is not None else "暂无",
        "obs_min": f"{obs_min_raw:.1f}°{unit} (取整 {obs_min_rounded})" if obs_min_raw is not None else "暂无",
        "raw_ens_mean": raw_ens_mean,
        "cal_mean": cal_mean,
        "station_bias": bias_mean,
        "raw_live_bias": raw_live_bias,
        "bias_std": bias_std,
        "bias_samples": bias_samples,
        "dress_sigma": dress_sigma,
        "ens_spread": ens_spread,
        "evening_drop_risk": evening_drop_risk,
        "ens_count": len(ens_members),
        "vol24": round(to_float(ev.get("volume24hr"), 0.0) or 0.0, 0),
        "traps_caught": traps_caught,
        "buckets": bucket_rows,
        "signals": signals,
    }


def run_b1_lowest_temp_engine(max_events: int = 16) -> dict[str, Any]:
    """Scan & price Polymarket daily LOWEST temperature blue-ocean markets."""
    now_utc = dt.datetime.now(dt.timezone.utc)
    bias_history = _load_json(BIAS_TMIN_CACHE_PATH)

    all_evs = fetch_events(tag_slug="weather", limit=100, pages=2, order="volume24hr", ascending=False)
    low_evs = [
        e for e in all_evs
        if "lowest temperature" in (e.get("title") or "").lower()
        and "highest" not in (e.get("title") or "").lower()
    ]
    low_evs.sort(key=lambda e: -(to_float(e.get("volume24hr"), 0.0) or 0.0))
    target_evs = low_evs[:max_events]

    def _run_paced(ev: dict[str, Any]) -> dict[str, Any] | None:
        time.sleep(0.1)
        return analyze_lowest_temp_event(ev, now_utc, bias_history)

    cities: list[dict[str, Any]] = []
    raw_signals: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(_run_paced, ev): ev.get("title", "") for ev in target_evs}
        for fut in as_completed(futs):
            try:
                res = fut.result()
                if res:
                    cities.append(res)
                    raw_signals.extend(res["signals"])
                    if res["icao"] != "N/A" and res["bias_samples"] >= 6:
                        entry = bias_history.setdefault(res["icao"], {"unit": res["unit"], "samples": []})
                        day_key = now_utc.strftime("%Y-%m-%d")
                        samples = [x for x in entry["samples"] if x.get("date") != day_key]
                        samples.append({"date": day_key, "bias": res["raw_live_bias"], "n": res["bias_samples"]})
                        entry["samples"] = samples[-30:]
            except Exception as exc:
                print(f"[B1-Lowest] event error ({futs[fut]}): {exc}", flush=True)
                continue

    _save_json(BIAS_TMIN_CACHE_PATH, bias_history)

    grade_rank = {"A+": 0, "A": 1, "B": 2}
    raw_signals.sort(key=lambda s: (0 if s["is_city_top_pick"] else 1, grade_rank.get(s["grade"], 9), -s["net_edge_pct"]))
    top_slice = raw_signals[:20]
    books = fetch_books_parallel([s["token_id"] for s in top_slice])
    verified: list[dict[str, Any]] = []
    for s in top_slice:
        _, _, book_ask, depth_usd = best_book_levels(books.get(s["token_id"]))
        if book_ask is None or depth_usd < 15.0:
            continue
        is_det = s["kind"] in ("METAR_FINAL", "METAR_DEAD_BUCKET")
        fee_rate = float(s.get("fee_rate") or 0.0)
        eff_ask = book_ask * (1.0 + fee_rate)
        net_edge = s["cal_prob"] - eff_ask
        min_edge = 0.015 if is_det else 0.07
        if net_edge < min_edge:
            continue
        shrunk_edge = net_edge * (1.0 if is_det else 0.80)
        s["clob_ask"] = round(book_ask, 4)
        s["eff_ask"] = round(eff_ask, 4)
        s["fee_pct"] = round(fee_rate * 100, 2)
        s["clob_depth_usd"] = depth_usd
        s["net_edge_pct"] = round(net_edge * 100, 1)
        s["ev_roi_pct"] = round(((s["cal_prob"] / eff_ask) - 1.0) * 100, 1) if eff_ask > 0 else 0.0
        s["kelly_usd"] = round(min(6.0, max(2.0, 100.0 * 0.20 * (shrunk_edge / max(0.08, 1.0 - eff_ask)))), 2)
        risk_txt = " | ⚠️晚间冷锋风险" if s.get("evening_drop_risk") else ""
        s["reason_cn"] = (
            f"最低温蓝海 | 实测低 {s['obs_min']} | 夜间偏差 {s['station_bias']:+.2f}°{s['unit']}(n={s['bias_samples']}) | "
            f"原始{s['raw_mean']}→校准{s['cal_mean']}°{s['unit']}(EMOS σ={s['dress_sigma']}, 离散={s['ens_spread']}){risk_txt} | "
            f"胜率{s['cal_prob']*100:.1f}% vs 含费{eff_ask*100:.1f}¢ → 净优势+{net_edge*100:.1f}%"
        )
        verified.append(s)

    cities.sort(key=lambda c: (-len(c["signals"]), -c["vol24"]))
    total_traps = sum(c["traps_caught"] for c in cities)
    return {
        "algo_version": "v5_emos_tmin_ceiling",
        "updated_at": now_utc.isoformat(),
        "scanned_events": len(target_evs),
        "cities_analyzed": len(cities),
        "verified_signals": verified,
        "traps_caught": total_traps,
        "cities": cities,
    }
