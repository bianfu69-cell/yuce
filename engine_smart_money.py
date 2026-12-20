"""Smart Money v2: On-Chain Intelligence, Sybil Cluster Radar & Strategy DNA Profiler.

Polymarket Data API v2 (100% keyless, read-only):
1. Scans WEATHER Top 50, TECH Top 15, and OVERALL Top 15 monthly leaderboards.
2. Separates TRUE multi-wallet Sybil clusters (5¢-92¢ mid-price <=30s co-timing, named
   sibling farms, twin-DNA bots) from FALSE-POSITIVE public METAR races (>=95¢ sweepers).
3. Classifies mega-whale archetypes (MM_HEDGE 50/50 split, SPORTS_CROSS_HEDGE, EARLY_ASYMMETRIC,
   WEATHER_TMIN_PRO, WEATHER_PURE_NO, METAR_SWEEPER, WEATHER_MODEL_PRO).
4. Builds Per-City Multi-Bucket X-Ray views highlighting cross-time YES+NO < $1.00 locks.
5. Emits cluster-deduplicated Smart Money Weather Consensus signals.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from polymarket_api import http_get_json, to_float

BASE_DIR = Path(__file__).resolve().parent
SM_DIR = BASE_DIR / "data" / "smart_money"
TRACKER_PATH = SM_DIR / "tracker.json"
SM_MD_PATH = BASE_DIR / "SMART_MONEY.md"

DATA_API_V2 = "https://data-api.polymarket.com/v2"
TZ_CN = dt.timezone(dt.timedelta(hours=8))

NWP_RELEASE_UTC_HOURS = {0, 1, 2, 6, 7, 8, 12, 13, 14, 18, 19, 20}
SPORTS_KEYWORDS = (
    " vs. ", " vs ", "nba", "nfl", "nhl", "mlb", "ufc", "soccer", "premier league",
    "champions league", "la liga", "serie a", "bundesliga", "cs2", "dota", "lol ",
    "valorant", "spread:", "o/u ", "over/under", "fc ", "win on 202", "moneyline",
)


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


def _extract_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return data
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


def _fetch_leaderboard(category: str, limit: int = 20) -> list[dict[str, Any]]:
    url = f"{DATA_API_V2}/leaderboard?time_period=month&category={category}&sort_by=PNL&limit={limit}"
    try:
        rows = _extract_rows(http_get_json(url, timeout=12))
        for r in rows:
            r["_category"] = category
        return rows
    except Exception:
        return []


def _fetch_trades(addr: str, limit: int = 100) -> list[dict[str, Any]]:
    try:
        return _extract_rows(http_get_json(f"{DATA_API_V2}/trades?user={addr}&limit={limit}", timeout=12))
    except Exception:
        return []


def _fetch_positions(addr: str, limit: int = 40) -> list[dict[str, Any]]:
    try:
        return _extract_rows(http_get_json(f"{DATA_API_V2}/positions?user={addr}&limit={limit}", timeout=12))
    except Exception:
        return []


def _compute_wallet_dna(
    trd_rows: list[dict[str, Any]],
    pos_rows: list[dict[str, Any]],
    wallet: dict[str, Any],
) -> dict[str, Any]:
    buy_trades = [t for t in trd_rows if str(t.get("side") or "").upper() == "BUY"]
    sell_trades = [t for t in trd_rows if str(t.get("side") or "").upper() == "SELL"]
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
    notionals = sorted(
        (to_float(t.get("size"), 0.0) or 0.0) * (to_float(t.get("price"), 0.0) or 0.0)
        for t in buy_trades
        if (to_float(t.get("size"), 0.0) or 0.0) > 0
    )

    avg_entry_cents = round(sum(prices) / len(prices), 1) if prices else None
    p25_price = round(_pct_val(prices, 0.25), 1) if prices else None
    p50_price = round(_pct_val(prices, 0.50), 1) if prices else None
    p75_price = round(_pct_val(prices, 0.75), 1) if prices else None

    avg_trade_usd = round(sum(notionals) / len(notionals), 1) if notionals else 0.0
    median_trade_usd = round(_pct_val(notionals, 0.50) or 0.0, 1) if notionals else 0.0
    p25_trade_usd = round(_pct_val(notionals, 0.25) or 0.0, 1) if notionals else 0.0
    p90_trade_usd = round(_pct_val(notionals, 0.90) or 0.0, 1) if notionals else 0.0

    # Weather / Tmax / Tmin counts & legs per event
    w_count = 0
    high_cnt = 0
    low_cnt = 0
    ev_legs: dict[str, set[tuple[str, str]]] = defaultdict(set)
    hour_counts: Counter[int] = Counter()
    nwp_hits = 0
    ts_total = 0

    for t in buy_trades:
        ttl = str(t.get("title") or "")
        slug = str(t.get("event_slug") or t.get("slug") or "")
        tl = ttl.lower()
        if _is_weather_text(ttl, slug):
            w_count += 1
        if "highest temperature" in tl:
            high_cnt += 1
        elif "lowest temperature" in tl:
            low_cnt += 1
        ev_key = slug or _extract_city_key(ttl)
        cid = str(t.get("condition_id") or t.get("conditionId") or ttl[:30])
        ev_legs[ev_key].add((cid, str(t.get("outcome") or "")))

        ts = _safe_ts(t.get("timestamp"))
        if ts > 0:
            hr = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).hour
            hour_counts[hr] += 1
            ts_total += 1
            if hr in NWP_RELEASE_UTC_HOURS:
                nwp_hits += 1

    weather_ratio_pct = round((w_count / len(buy_trades)) * 100.0, 1) if buy_trades else (100.0 if wallet.get("_category") == "WEATHER" else 0.0)
    legs_per_city = round(sum(len(v) for v in ev_legs.values()) / max(1, len(ev_legs)), 2) if ev_legs else 0.0
    top_utc_hours = [f"{h:02d}Z" for h, _ in hour_counts.most_common(4)]
    nwp_aligned_pct = round((nwp_hits / ts_total) * 100.0, 1) if ts_total > 0 else 0.0

    # Archetype classification (anti-blind-copy warning system!)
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

    # Crypto sub-classification counts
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
    if has_5050_split or (vol >= 10_000_000.0 and roi < 5.0):
        archetype = "MM_HEDGE"
        archetype_label = "⚠️ 机构50/50做市对冲·勿盲跟"
        is_warning_hedge = True
    elif sports_ratio >= 0.40 and (vol >= 500_000.0 or (pnl > 0 and total_open_upnl < -0.5 * pnl)):
        archetype = "SPORTS_CROSS_HEDGE"
        archetype_label = "⚠️ 疑似跨所体育对冲·勿盲跟"
        is_warning_hedge = True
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
    elif avg_entry_cents is not None and avg_entry_cents >= 95.0:
        v_grade, v_tail, v_sum = "C", "高(左尾)", "高胜率低盈亏比扫尾，单次黑天鹅回吐极大"
    elif archetype in ("CRYPTO_BARRIER_PRO", "CRYPTO_PURE_NO", "WEATHER_TMIN_PRO") and roi >= 25.0:
        v_grade, v_tail, v_sum = "S", "低–中", "有外部客观定价锚、高ROI且低雷同"
    elif archetype in ("WEATHER_PURE_NO", "WEATHER_MODEL_PRO", "EARLY_ASYMMETRIC") and roi >= 20.0:
        v_grade, v_tail, v_sum = "A", "中", "具备可学习结构优势，适合观察复刻DNA"
    elif archetype == "CRYPTO_UPDOWN":
        v_grade, v_tail, v_sum = "C", "高(延迟)", "短周期延迟极度敏感，不适合低频云端作业"
    else:
        v_grade, v_tail, v_sum = "B", "中", "常规盈利样本，需继续累积30天稳定性"

    if cat_upper in ("CRYPTO", "OVERALL", "TECH"):
        cap_tier = "高($1k+)"
    elif median_trade_usd >= 50.0:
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


def _build_city_xray(pos_rows: list[dict[str, Any]], max_events: int = 5) -> list[dict[str, Any]]:
    """Group active positions by event_title & detect cross-time YES+NO < $1.00 synthetic locks."""
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in pos_rows:
        cur_sz = to_float(p.get("current_size"), 0.0) or 0.0
        cur_val = to_float(p.get("current_value"), 0.0) or 0.0
        if cur_sz <= 0 or cur_val < 5.0:
            continue
        ev_title = str(p.get("event_title") or p.get("title") or "").strip()[:72]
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

        # Detect exact-market synthetic lock (YES + NO < 98c with matched share sizes, ignore dust legs)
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


def _detect_sybil_clusters(profiles: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Detect real multi-wallet Sybil clusters while isolating >=95c METAR broadcast races."""
    by_addr = {p["user_id"]: p for p in profiles}
    mid_events: dict[tuple[str, str, str], list[tuple[int, str, float, float, str, str]]] = defaultdict(list)
    high_events: dict[tuple[str, str, str], list[tuple[int, str, float, float, str]]] = defaultdict(list)

    for p in profiles:
        addr = p["user_id"]
        for t in p["trades"]:
            cid = str(t.get("condition_id") or t.get("conditionId") or "")
            if not cid:
                continue
            out = str(t.get("outcome") or "").strip()
            side = str(t.get("side") or "").upper()
            ts = _safe_ts(t.get("timestamp"))
            price = float(to_float(t.get("price"), 0.0) or 0.0)
            usd = price * float(to_float(t.get("size"), 0.0) or 0.0)
            ttl = str(t.get("title") or "")
            if ts <= 0 or price <= 0:
                continue
            if 0.05 <= price <= 0.92:
                mid_events[(cid, out, side)].append((ts, addr, price, usd, ttl[:56], _extract_city_key(ttl)))
            elif price >= 0.95:
                high_events[(cid, out, side)].append((ts, addr, price, usd, ttl[:56]))

    # 1. Mid-price co-timing pairs (genuine model/matrix coordination)
    mid_hits: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for (cid, out, side), evs in mid_events.items():
        evs.sort(key=lambda x: x[0])
        for i in range(len(evs)):
            for j in range(i + 1, len(evs)):
                dt_s = evs[j][0] - evs[i][0]
                if dt_s > 30:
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

    # 2. High-price (>=95c) METAR broadcast race isolation (NEVER treat as Sybil!)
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
        "members": sorted(
            [by_addr[a]["user_name"] for a in metar_race_addrs if a in by_addr]
        ),
        "hit_market_pairs": metar_race_hits,
        "explanation_cn": (
            "已自动隔离 ≥95¢ 档位 30 秒内同抢群体：此类同步源于全球独立 METAR 机器人"
            "同时收到 NOAA 机场实测报文后的条件反射竞速，并非同一伙人的老鼠仓。"
        ),
    }

    # 3. Build edges across 3 independent anti-false-positive evidence types
    edges: dict[tuple[str, str], set[str]] = defaultdict(set)
    pair_cotrades: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    pair_all_dts: dict[tuple[str, str], list[int]] = defaultdict(list)
    generic_prefixes = {"trader", "player", "crypto", "wallet", "polymarket", "bettor", "whale", "lucky"}

    for pair, hits in mid_hits.items():
        uniq_cids = {h["cid"] for h in hits}
        uniq_cities = {h["city"] for h in hits}
        if len(uniq_cids) >= 2 or len(uniq_cities) >= 2:
            edges[pair].add("mid_cotime")
            pair_all_dts[pair] = [h["dt_s"] for h in hits]
            pair_cotrades[pair] = sorted(hits, key=lambda x: x["dt_s"])[:4]

    for i in range(len(profiles)):
        for j in range(i + 1, len(profiles)):
            pa, pb = profiles[i], profiles[j]
            a, b = pa["user_id"], pb["user_id"]
            pair = tuple(sorted([a, b]))

            # Named sibling farm (e.g., OnlyLuckNoBrain & OnlyLuckNoBrain5)
            na = re.sub(r"\d+$", "", pa["user_name"].strip().lower())
            nb = re.sub(r"\d+$", "", pb["user_name"].strip().lower())
            if len(na) >= 6 and na == nb and not na.startswith("0x") and na not in generic_prefixes:
                edges[pair].add("name_farm")

            # Twin-DNA bot similarity (exclude 95c+ sweepers to avoid colliding identical 99.9c bots)
            da, db = pa["dna"], pb["dna"]
            ea, eb = da.get("avg_entry_cents"), db.get("avg_entry_cents")
            ma, mb = da.get("median_trade_usd") or 0.0, db.get("median_trade_usd") or 0.0
            if (
                da.get("weather_ratio_pct", 0) >= 85.0
                and db.get("weather_ratio_pct", 0) >= 85.0
                and ea is not None
                and eb is not None
                and ea < 92.0
                and eb < 92.0
                and ma >= 20.0
                and mb >= 20.0
                and abs(ea - eb) <= 3.0
                and 0.85 <= (ma / mb) <= 1.18
                and abs(pa["roi_pct"] - pb["roi_pct"]) <= 3.0
            ):
                edges[pair].add("twin_dna")

    # 4. Connected components (union-find)
    adj: dict[str, set[str]] = defaultdict(set)
    for (a, b) in edges:
        adj[a].add(b)
        adj[b].add(a)

    visited: set[str] = set()
    clusters: list[dict[str, Any]] = []
    for node in adj:
        if node in visited:
            continue
        comp: list[str] = []
        stack = [node]
        visited.add(node)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for nxt in adj[cur]:
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append(nxt)
        if len(comp) < 2:
            continue

        comp_set = set(comp)
        comp_reasons: set[str] = set()
        samples: list[dict[str, Any]] = []
        all_dts: list[int] = []
        for (a, b), rs in edges.items():
            if a in comp_set and b in comp_set:
                comp_reasons |= rs
                samples.extend(pair_cotrades.get((a, b), []))
                all_dts.extend(pair_all_dts.get((a, b), []))
        samples.sort(key=lambda x: x["dt_s"])

        members = [by_addr[a] for a in comp if a in by_addr]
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
            uniq_m = len({s["cid"] for s in samples})
            reason_parts.append(f"中价(5¢–92¢)跨城<=30s同步命中（中位时差 {med_dt}s，共{len(dts)}次/{uniq_m}+盘口）")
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
    """Cluster-deduplicated consensus: a 3-wallet Sybil cluster counts as ONLY 1 independent vote."""
    agg: dict[tuple[str, str, str], dict[str, Any]] = {}
    for w in wallets:
        dna = w.get("dna") or {}
        if dna.get("weather_ratio_pct", 0.0) < 75.0:
            continue
        avg_c = dna.get("avg_entry_cents")
        if avg_c is not None and avg_c >= 95.0:
            continue  # Exclude 99c dead-bucket sweepers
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
                "usd": round(p * sz, 0),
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
    clusters = result.get("clusters") or []
    race = result.get("metar_race_group") or {}
    cons = result.get("weather_consensus") or []

    lines = [
        "# Polymarket 情报部雷达：Smart Money v2 · 老鼠仓集群 & 策略 DNA（自动更新）",
        "",
        f"> **最后更新时间**：{result['updated_at_cn']}  ",
        f"> **数据来源**：Polymarket Data API v2（天气 Top 50 + 加密 Top 30 + 科技/全站 Top 15，已过滤 `vol=0` 假高 ROI 与 `≥95¢` METAR 公共竞速误报）  ",
        f"> **在线可视化页**：https://bianfu69-cell.github.io/yuce/ → 切换 **`聪明钱追踪`** 标签页",
        "",
        "## 一、全局策略 DNA 洞察",
        "",
        f"- 精选监控钱包：**{result['tracked_count']} 个**（天气 {ins.get('weather_count', 0)} · 加密 {ins.get('crypto_count', 0)} · 科技 {ins.get('tech_count', 0)} · 全站综合 {ins.get('overall_count', 0)} · 红标对冲警示 {ins.get('hedge_warn_count', 0)}）",
        f"- 抓获疑似老鼠仓 / 关联集群：**{len(clusters)} 组** · 独立共识预警：**{len(cons)} 条**",
        f"- 资金效率中位数（ROI）：**{ins.get('avg_roi_pct', 0):.2f}%** · 买单平均 NO 占比：**{ins.get('avg_no_ratio_pct', '-')}%** · 主流风格：**{ins.get('dominant_style', '-')}**",
        "",
        "## 二、🕵️ 疑似老鼠仓 / 多钱包集群雷达",
        "",
    ]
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
        lines += ["", "## 三、🤝 独立集群去重 · 天气聪明钱共识", ""]
        for cs in cons[:6]:
            lines.append(
                f"- **{cs['event_title']}** `[{cs['bucket']}]` **`{cs['outcome']}`** — **{cs['independent_votes']} 个独立派系共识**（{', '.join(cs['wallets'])}）· 合计持仓 `${cs['total_usd']:,.0f}` · 均价 `{cs['avg_entry_cents']}¢`"
            )

    lines += [
        "",
        "## 四、精选聪明钱白名单（含腰部高 ROI & 巨鲸祛魅标签）",
        "",
        "| 分层 | 排名 | 昵称 | 原型标签 | 30天盈利 | ROI | NO占比 | 中位价 | 中位单笔 | 活跃UTC(发报同步) | 跟踪 |",
        "| :---: | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for w in result["wallets"]:
        dna = w["dna"]
        no_s = f"{dna['no_ratio_pct']:.0f}%" if dna["no_ratio_pct"] is not None else "-"
        p50_s = f"{dna['p50_price_cents']:.0f}¢" if dna["p50_price_cents"] is not None else "-"
        med_s = f"${dna['median_trade_usd']:,.0f}" if dna.get("median_trade_usd") else "-"
        hrs = "/".join(dna.get("top_utc_hours") or []) or "-"
        nwp_s = f"{hrs} ({dna.get('nwp_aligned_pct', 0):.0f}%)"
        lines.append(
            f"| `{w.get('tier', w['category'])}` | #{w['rank']} | [{w['user_name']}]({w['profile_url']}) | {dna['archetype_label']} | **${w['pnl_30d']:,.0f}** | **{w['roi_pct']:.1f}%** | {no_s} | {p50_s} | {med_s} | `{nwp_s}` | {w['days_tracked']}天 |"
        )

    lines += ["", "## 五、单城多档 X 光透视（含跨时锁利捕获）", ""]
    for w in result["wallets"]:
        xray = w.get("city_xray") or []
        if not xray:
            continue
        lines.append(f"### [{w['user_name']}]({w['profile_url']}) — {w['dna']['archetype_label']}")
        for ev in xray[:2]:
            lock_tag = f" 🔒 **跨时锁利 {ev['lock_cost_cents']}¢ (稳赚+{ev['locked_roi_pct']}%)**" if ev.get("has_synthetic_lock") else ""
            legs_s = " · ".join(f"`{l['outcome']}` {l['bucket']}({l['avg_price']}→{l['current_price']}¢)" for l in ev["legs"][:4])
            lines.append(f"- **{ev['event_title']}** (${ev['total_value']:,.0f}){lock_tag}：{legs_s}")
        lines.append("")

    SM_MD_PATH.write_text("\n".join(lines), encoding="utf-8")


def run_smart_money_engine() -> dict[str, Any]:
    now_utc = dt.datetime.now(dt.timezone.utc)
    now_cn = now_utc.astimezone(TZ_CN)
    today_str = now_cn.strftime("%Y-%m-%d")

    # 1. Fetch monthly leaderboards (Weather Top 50, Crypto Top 30, Tech/Overall Top 15)
    w_rows = _fetch_leaderboard("WEATHER", limit=50)
    c_rows = _fetch_leaderboard("CRYPTO", limit=30)
    t_rows = _fetch_leaderboard("TECH", limit=15)
    o_rows = _fetch_leaderboard("OVERALL", limit=15)

    # 2. Fetch trades (limit=100) for Weather Top 30 + selected high-ROI #31-#50 candidates
    w_probe = list(w_rows[:30])
    for r in w_rows[30:]:
        pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
        vol = float(to_float(r.get("volume"), 0.0) or 0.0)
        if vol >= 10000.0 and pnl >= 3500.0 and (pnl / vol) * 100.0 >= 20.0:
            w_probe.append(r)
    w_probe = w_probe[:38]

    trades_cache: dict[str, list[dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(_fetch_trades, str(r.get("user_id") or "").lower(), 100): r for r in w_probe if r.get("user_id")}
        for fut in as_completed(futs):
            r = futs[fut]
            addr = str(r.get("user_id") or "").lower()
            try:
                trades_cache[addr] = fut.result()
            except Exception:
                trades_cache[addr] = []

    # 3. Build preliminary profiles for Weather Top 38 & run Sybil Cluster Radar
    weather_profiles: list[dict[str, Any]] = []
    for r in w_probe:
        addr = str(r.get("user_id") or "").lower()
        if not addr:
            continue
        pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
        vol = float(to_float(r.get("volume"), 0.0) or 0.0)
        roi_pct = round((pnl / vol) * 100.0, 2) if vol > 0 else 0.0
        trd = trades_cache.get(addr, [])
        dna = _compute_wallet_dna(trd, [], r)
        weather_profiles.append(
            {
                "row": r,
                "user_id": addr,
                "user_name": str(r.get("user_name") or addr[:10]),
                "rank": int(r.get("rank") or 0),
                "pnl_30d": pnl,
                "volume_30d": vol,
                "roi_pct": roi_pct,
                "trades": trd,
                "dna": dna,
            }
        )

    clusters, metar_race_group = _detect_sybil_clusters(weather_profiles)
    addr_to_cluster: dict[str, str] = {}
    for c in clusters:
        for m in c["members"]:
            addr_to_cluster[m["user_id"]] = c["cluster_id"]

    # 4. Curate tiered watchlist (Weather Top + Waist High-ROI + Tmin Pro + Clusters + Tech + Overall)
    curated: list[tuple[dict[str, Any], str]] = []
    seen: set[str] = set()

    def _add(row: dict[str, Any], tier: str) -> bool:
        addr = str(row.get("user_id") or "").lower()
        if not addr or addr in seen:
            return False
        seen.add(addr)
        curated.append((row, tier))
        return True

    # 4a. WEATHER_TOP (up to 4)
    cnt = 0
    for p in weather_profiles:
        if p["rank"] <= 6 and p["volume_30d"] >= 10000.0 and p["pnl_30d"] >= 5000.0:
            if _add(p["row"], "WEATHER_TOP"):
                cnt += 1
                if cnt >= 4:
                    break

    # 4b. Ensure highest-ROI WEATHER_TMIN_PRO (e.g. METARNostradamus) is included
    tmin_cands = [
        p for p in weather_profiles
        if p["dna"]["lowest_temp_count"] >= 15 and p["volume_30d"] >= 5000.0 and p["roi_pct"] >= 15.0
    ]
    tmin_cands.sort(key=lambda x: -x["roi_pct"])
    for p in tmin_cands[:2]:
        _add(p["row"], "WEATHER_TMIN_PRO")

    # 4c. WEATHER_STEALTH_ROI (waist-tier pure-weather high-ROI gems, up to 5)
    stealth = [
        p for p in weather_profiles
        if p["user_id"] not in seen
        and p["rank"] >= 6
        and p["volume_30d"] >= 10000.0
        and p["roi_pct"] >= 15.0
        and p["dna"]["weather_ratio_pct"] >= 75.0
        and (p["dna"]["avg_entry_cents"] or 0.0) < 95.0
    ]
    stealth.sort(key=lambda x: -x["roi_pct"])
    for p in stealth[:5]:
        _add(p["row"], "WEATHER_STEALTH_ROI")

    # 4d. WEATHER_CLUSTER (up to 3 additional Sybil cluster members)
    cl_added = 0
    for c in clusters:
        for m in c["members"]:
            if cl_added >= 3:
                break
            wp = next((p for p in weather_profiles if p["user_id"] == m["user_id"]), None)
            if wp and _add(wp["row"], "WEATHER_CLUSTER"):
                cl_added += 1

    # 4d-2. CRYPTO (up to 4 high-ROI non-zero-vol specialists, e.g. cornboy / hqb.prediction)
    c_added = 0
    for r in c_rows:
        pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
        vol = float(to_float(r.get("volume"), 0.0) or 0.0)
        roi = (pnl / vol) * 100.0 if vol > 0 else 0.0
        if pnl >= 50000.0 and vol >= 30000.0 and roi >= 15.0 and _add(r, "CRYPTO"):
            c_added += 1
            if c_added >= 4:
                break

    # 4e. TECH (top 2)
    t_added = 0
    for r in t_rows:
        pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
        vol = float(to_float(r.get("volume"), 0.0) or 0.0)
        if pnl >= 10000.0 and vol >= 10000.0 and _add(r, "TECH"):
            t_added += 1
            if t_added >= 2:
                break

    # 4f. OVERALL (top 4 — KEEP hedge/MM whales visible with red warning tags!)
    o_added = 0
    for r in o_rows:
        pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
        vol = float(to_float(r.get("volume"), 0.0) or 0.0)
        if pnl >= 20000.0 and vol >= 10000.0 and _add(r, "OVERALL"):
            o_added += 1
            if o_added >= 4:
                break

    # 5. Fetch positions (limit=40) & missing trades (for Tech/Overall) in parallel
    def _enrich(item: tuple[dict[str, Any], str]) -> dict[str, Any]:
        row, tier = item
        addr = str(row["user_id"]).lower()
        pos_rows = _fetch_positions(addr, limit=40)
        trd_rows = trades_cache.get(addr)
        if trd_rows is None:
            trd_rows = _fetch_trades(addr, limit=60)
        dna = _compute_wallet_dna(trd_rows, pos_rows, row)
        pnl = float(to_float(row.get("pnl"), 0.0) or 0.0)
        vol = float(to_float(row.get("volume"), 0.0) or 0.0)
        roi_pct = round((pnl / vol) * 100.0, 2) if vol > 0 else 0.0
        cid = addr_to_cluster.get(addr)
        return {
            "user_id": addr,
            "user_name": str(row.get("user_name") or addr[:10]),
            "category": row["_category"],
            "tier": tier,
            "cluster_id": cid,
            "rank": int(row.get("rank") or 0),
            "verified": bool(row.get("verified")),
            "pnl_30d": round(pnl, 0),
            "volume_30d": round(vol, 0),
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
                wallets.append(fut.result())
            except Exception:
                continue

    tier_order = {
        "WEATHER_TOP": 0,
        "WEATHER_STEALTH_ROI": 1,
        "WEATHER_TMIN_PRO": 2,
        "WEATHER_CLUSTER": 3,
        "CRYPTO": 4,
        "TECH": 5,
        "OVERALL": 6,
    }
    wallets.sort(key=lambda w: (tier_order.get(w.get("tier", ""), 9), w["rank"]))

    # 6. Update 30-day rolling tracker database
    tracker = _load_json(TRACKER_PATH, {})
    for w in wallets:
        addr = w["user_id"]
        rec = tracker.setdefault(addr, {"user_name": w["user_name"], "category": w["category"], "history": []})
        rec["user_name"] = w["user_name"]
        rec["category"] = w["category"]
        rec["archetype"] = w["dna"]["archetype"]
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
    _save_json(TRACKER_PATH, tracker)

    # 7. Independent-cluster weather consensus
    weather_consensus = _build_weather_consensus(wallets)

    # 8. Aggregate global DNA insights (median ROI avoids single-wallet outlier distortion)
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
        "dna_insights": {
            "weather_count": sum(1 for w in wallets if w["category"] == "WEATHER"),
            "crypto_count": sum(1 for w in wallets if w["category"] == "CRYPTO"),
            "tech_count": sum(1 for w in wallets if w["category"] == "TECH"),
            "overall_count": sum(1 for w in wallets if w["category"] == "OVERALL"),
            "stealth_count": sum(1 for w in wallets if w.get("tier") == "WEATHER_STEALTH_ROI"),
            "tmin_count": sum(1 for w in wallets if w["dna"]["archetype"] == "WEATHER_TMIN_PRO"),
            "hedge_warn_count": sum(1 for w in wallets if w["dna"]["is_warning_hedge"]),
            "cluster_count": len(clusters),
            "consensus_count": len(weather_consensus),
            "avg_roi_pct": round(median_roi, 2),
            "avg_no_ratio_pct": round(sum(no_ratios) / len(no_ratios), 1) if no_ratios else None,
            "dominant_style": dominant_style,
        },
        "clusters": clusters,
        "metar_race_group": metar_race_group,
        "weather_consensus": weather_consensus,
        "wallets": wallets,
    }
    _write_smart_money_md(result)
    return result
