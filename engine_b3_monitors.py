"""B3 Engine v3: Official Source Watchers + Quantitative Fair-Value Signals (Ornn GPU & Market Cap)."""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import math
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from polymarket_api import (
    best_book_levels,
    estimate_taker_fee_rate,
    fetch_books_parallel,
    fetch_events,
    http_get_text,
    to_float,
)
from scanner_a_structural import MONTH_MAP, market_yes_no_quotes
from scanner_b_vertical import norm_cdf

DATA_DIR = Path(__file__).resolve().parent / "data"
STATE_PATH = DATA_DIR / "b3_state.json"
ALERTS_PATH = DATA_DIR / "b3_alerts.jsonl"

CRITICAL_RSS_KEYWORDS = [
    "ceo", "resign", "step down", "succeed", "successor",
    "gpt-5", "gpt-6", "claude", "opus", "o3", "o4", "gemini",
    "launch", "release", "introducing", "announc", "earnings", "acquir",
]


def _load_state() -> dict[str, Any]:
    if not STATE_PATH.exists():
        return {}
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def _append_alert(alert: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with ALERTS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(alert, ensure_ascii=False) + "\n")


def load_recent_alerts(limit: int = 30) -> list[dict[str, Any]]:
    if not ALERTS_PATH.exists():
        return []
    lines = ALERTS_PATH.read_text(encoding="utf-8").splitlines()
    out: list[dict[str, Any]] = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return list(reversed(out))


def _poll_ornn_gpu(gpu: str, url: str) -> dict[str, Any]:
    t0 = dt.datetime.now(dt.timezone.utc)
    body = http_get_text(url, timeout=12)
    latency_ms = int((dt.datetime.now(dt.timezone.utc) - t0).total_seconds() * 1000)
    m = re.search(rf"{gpu}\s+Price:\s*\$([0-9.]+)/hr\s*\(([^)]+)\)", body, re.I)
    if m:
        price = float(m.group(1))
        as_of = m.group(2).strip()
        summary = f"{gpu} 指数: ${price:.2f}/hr (数据日期 {as_of})"
        fingerprint = f"{price:.2f}|{as_of}"
        metrics = {"gpu": gpu, "price_per_hr": price, "as_of": as_of}
    else:
        summary = f"{gpu} 页面可达，未匹配到标题价格"
        fingerprint = hashlib.md5(body[:2000].encode()).hexdigest()
        metrics = {"gpu": gpu}
    return {
        "id": f"ornn_{gpu.lower()}",
        "name": f"Ornn {gpu} 官方算力租金指数",
        "category": "AI 算力",
        "source_url": url,
        "status": "OK",
        "latency_ms": latency_ms,
        "summary": summary,
        "fingerprint": fingerprint,
        "metrics": metrics,
        "match_keywords": [f"{gpu.lower()} average rental price", gpu.lower()],
    }


def _poll_companies_market_cap() -> dict[str, Any]:
    url = "https://companiesmarketcap.com/"
    t0 = dt.datetime.now(dt.timezone.utc)
    body = http_get_text(url, timeout=12)
    latency_ms = int((dt.datetime.now(dt.timezone.utc) - t0).total_seconds() * 1000)
    pattern = re.compile(
        r'class="company-name">([^<]+)</div><div class="company-code"><span class="rank">(\d+)</span>([^<]+)</div>'
        r'.*?data-sort="(\d+)">',
        re.S,
    )
    top5 = []
    for name, rank, ticker, raw_cap in pattern.findall(body)[:5]:
        cap_num = int(raw_cap)
        cap_disp = f"${cap_num / 1e12:.3f} T" if cap_num >= 1e12 else f"${cap_num / 1e9:.1f} B"
        top5.append(
            {
                "rank": int(rank),
                "name": html.unescape(name.strip()),
                "ticker": ticker.strip(),
                "cap_usd": cap_num,
                "cap_display": cap_disp,
            }
        )
    if len(top5) >= 2:
        gap_pct = (top5[0]["cap_usd"] - top5[1]["cap_usd"]) / max(1, top5[1]["cap_usd"]) * 100.0
        summary = f"#1 {top5[0]['name']} ({top5[0]['cap_display']}) 领先 #2 {top5[1]['name']} ({top5[1]['cap_display']}) +{gap_pct:.2f}%"
        fingerprint = f"{top5[0]['ticker']}|{top5[1]['ticker']}|{round(gap_pct, 1)}"
    else:
        summary = "市值榜可达，未提取到前五数据"
        fingerprint = "empty"
    return {
        "id": "companies_market_cap",
        "name": "CompaniesMarketCap 全球市值实时榜",
        "category": "科技龙头",
        "source_url": url,
        "status": "OK",
        "latency_ms": latency_ms,
        "summary": summary,
        "fingerprint": fingerprint,
        "metrics": {"top5": top5},
        "match_keywords": ["largest company"],
    }


def _poll_lmarena() -> dict[str, Any]:
    url = "https://lmarena.ai/"
    t0 = dt.datetime.now(dt.timezone.utc)
    body = http_get_text(url, timeout=12)
    latency_ms = int((dt.datetime.now(dt.timezone.utc) - t0).total_seconds() * 1000)
    m = re.search(r"Some of the latest models on Arena include ([^<]+?)\.\s*(?:<!--|<)", body)
    latest_models = m.group(1).strip() if m else ""
    models_list = [x.strip() for x in re.split(r",|\band\b", latest_models) if x.strip()] if latest_models else []
    summary = f"最新上线榜单模型: {', '.join(models_list[:5])}" if models_list else "LMArena 官网正常在线"
    fingerprint = "|".join(models_list) or hashlib.md5(body[:4000].encode()).hexdigest()
    return {
        "id": "lmarena",
        "name": "LMArena (Chatbot Arena) 官方榜单源",
        "category": "大模型排行",
        "source_url": url,
        "status": "OK",
        "latency_ms": latency_ms,
        "summary": summary,
        "fingerprint": fingerprint,
        "metrics": {"latest_models": models_list},
        "match_keywords": ["best ai model"],
    }


def _poll_rss(source_id: str, name: str, category: str, url: str, keywords: list[str]) -> dict[str, Any]:
    t0 = dt.datetime.now(dt.timezone.utc)
    body = http_get_text(url, timeout=12)
    latency_ms = int((dt.datetime.now(dt.timezone.utc) - t0).total_seconds() * 1000)
    root = ET.fromstring(body)
    headlines = []
    for item in root.findall(".//item")[:5]:
        title = html.unescape((item.findtext("title") or "").strip())
        low = title.lower()
        is_crit = any(kw in low for kw in CRITICAL_RSS_KEYWORDS)
        headlines.append(
            {
                "title": title,
                "pub_date": (item.findtext("pubDate") or "").strip(),
                "link": (item.findtext("link") or "").strip(),
                "critical": is_crit,
            }
        )
    latest = headlines[0]["title"] if headlines else "无最新公告"
    summary = f"最新公告: {latest}"
    fingerprint = headlines[0]["title"] if headlines else "empty"
    return {
        "id": source_id,
        "name": name,
        "category": category,
        "source_url": url,
        "status": "OK",
        "latency_ms": latency_ms,
        "summary": summary,
        "fingerprint": fingerprint,
        "metrics": {"headlines": headlines},
        "match_keywords": keywords,
    }


def _poll_safe(fn, *args) -> dict[str, Any]:
    try:
        return fn(*args)
    except Exception as exc:
        return {
            "id": str(args[0]) if args else fn.__name__,
            "name": str(args[1]) if len(args) > 1 else fn.__name__,
            "category": "官方源",
            "source_url": str(args[3]) if len(args) > 3 else "",
            "status": "ERROR",
            "latency_ms": 0,
            "summary": f"抓取异常: {exc}",
            "fingerprint": "error",
            "metrics": {},
            "match_keywords": [],
        }


def _compute_ornn_quant_signals(
    sources: list[dict[str, Any]],
    events: list[dict[str, Any]],
    now_utc: dt.datetime,
) -> list[dict[str, Any]]:
    """Quantitative Asian-option monthly-average fair value for Ornn H100/B300 rental markets."""
    gpu_spots: dict[str, float] = {}
    for s in sources:
        m = s.get("metrics") or {}
        if m.get("gpu") and m.get("price_per_hr"):
            gpu_spots[str(m["gpu"]).lower()] = float(m["price_per_hr"])

    raw_sigs: list[dict[str, Any]] = []
    for ev in events:
        title = ev.get("title") or ""
        t_low = title.lower()
        gpu = next((g for g in gpu_spots if f"{g} average rental price" in t_low), None)
        if not gpu:
            continue
        spot = gpu_spots[gpu]
        # Extract target month & year from title (e.g., "December 2026" or "January 2027")
        mm = re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\s+(202\d)", t_low)
        if not mm:
            continue
        t_month = MONTH_MAP[mm.group(1)]
        t_year = int(mm.group(2))
        month_start = dt.date(t_year, t_month, 1)
        next_m = dt.date(t_year + 1, 1, 1) if t_month == 12 else dt.date(t_year, t_month + 1, 1)
        month_end = next_m - dt.timedelta(days=1)
        today = now_utc.date()
        # Only price FUTURE months where 0 days are realized yet; skip in-progress months without MTD daily history!
        if today >= month_start:
            continue

        # Effective time-to-average for a future month (Asian option variance scaling)
        days_to_start = max(1, (month_start - today).days)
        total_days_in_m = (month_end - month_start).days + 1
        t_eff_years = (days_to_start / 365.0) + (total_days_in_m / 365.0) / 3.0
        # Wider conservative vol band (25% to 55%) for multi-month GPU rental markets
        vols = (0.25, 0.55)

        for m in ev.get("markets") or []:
            q = market_yes_no_quotes(m)
            if not q or q["liquidity"] < 1500:
                continue
            sm = re.search(r"(above|below)\s*\$?\s*(\d+(?:\.\d+)?)", (q["group_title"] or q["question"]).lower())
            if not sm:
                continue
            direction = sm.group(1)
            strike = float(sm.group(2))
            if strike <= 0:
                continue

            probs_above = []
            for vol in vols:
                d2 = (math.log(spot / strike) - 0.5 * vol * vol * t_eff_years) / (vol * math.sqrt(t_eff_years))
                probs_above.append(norm_cdf(d2))
            p_yes_lo, p_yes_hi = (min(probs_above), max(probs_above)) if direction == "above" else (1.0 - max(probs_above), 1.0 - min(probs_above))

            for side, p_cons, ask, tok in [
                ("YES", p_yes_lo, q["yes_ask"], q["yes_token"]),
                ("NO", 1.0 - p_yes_hi, q["no_ask"], q["no_token"]),
            ]:
                if ask is None or not (0.10 <= ask <= 0.88):
                    continue
                fee = estimate_taker_fee_rate(m, ask)
                eff = ask * (1.0 + fee)
                edge = p_cons - eff
                if edge >= 0.08:
                    raw_sigs.append(
                        {
                            "strategy": "B3_ORNN_QUANT",
                            "event_title": title,
                            "market_id": q["market_id"],
                            "label": q["group_title"] or q["question"][:45],
                            "side": side,
                            "token_id": tok,
                            "spot_info": f"{gpu.upper()} 实测 ${spot:.2f}/hr",
                            "model_prob": round(p_cons, 3),
                            "ask": round(ask, 4),
                            "net_edge_pct": round(edge * 100, 1),
                            "kelly_usd": round(min(8.0, max(2.0, 100.0 * 0.2 * (edge / max(0.1, 1.0 - eff)))), 2),
                        }
                    )

    # Verify CLOB depth on top 8 signals & keep max 1 per event
    raw_sigs.sort(key=lambda x: -x["net_edge_pct"])
    top_slice = raw_sigs[:8]
    books = fetch_books_parallel([s["token_id"] for s in top_slice])
    verified: list[dict[str, Any]] = []
    seen_events: set[str] = set()
    for s in top_slice:
        if s["event_title"] in seen_events:
            continue
        _, _, book_ask, depth_usd = best_book_levels(books.get(s["token_id"]))
        if book_ask is None or depth_usd < 20.0:
            continue
        net_edge = s["model_prob"] - book_ask
        if net_edge < 0.08:
            continue
        s["clob_ask"] = round(book_ask, 4)
        s["clob_depth_usd"] = depth_usd
        s["net_edge_pct"] = round(net_edge * 100, 1)
        verified.append(s)
        seen_events.add(s["event_title"])
    return verified


def run_b3_monitor_engine() -> dict[str, Any]:
    now_utc = dt.datetime.now(dt.timezone.utc)
    prev_state = _load_state()
    new_state = dict(prev_state)
    new_alerts: list[dict[str, Any]] = []

    tasks = [
        (_poll_lmarena,),
        (_poll_ornn_gpu, "B300", "https://data.ornn.com/markets/b300"),
        (_poll_ornn_gpu, "H100", "https://data.ornn.com/markets/h100-sxm"),
        (_poll_companies_market_cap,),
        (
            _poll_rss,
            "nvidia_newsroom",
            "NVIDIA 官方新闻室 RSS",
            "核心人事/财报",
            "https://nvidianews.nvidia.com/releases.xml",
            ["jensen huang", "nvidia"],
        ),
        (
            _poll_rss,
            "openai_news",
            "OpenAI 官方博客 RSS",
            "大模型发布",
            "https://openai.com/news/rss.xml",
            ["openai", "gpt", "best ai model"],
        ),
    ]

    sources: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(_poll_safe, t[0], *t[1:]) for t in tasks]
        for fut in as_completed(futs):
            sources.append(fut.result())

    order_ids = ["lmarena", "ornn_b300", "ornn_h100", "companies_market_cap", "nvidia_newsroom", "openai_news"]
    sources.sort(key=lambda s: order_ids.index(s["id"]) if s["id"] in order_ids else 99)

    events: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for tag in ("tech", "ai", "finance"):
        try:
            for ev in fetch_events(limit=20, pages=1, tag_slug=tag, order="volume24hr", ascending=False):
                eid = str(ev.get("id"))
                if eid not in seen_ids:
                    seen_ids.add(eid)
                    events.append(ev)
        except Exception:
            continue

    for src in sources:
        matched_events: list[dict[str, Any]] = []
        kws = src.get("match_keywords") or []
        for ev in events:
            title_low = (ev.get("title") or "").lower()
            if any(k in title_low for k in kws):
                mkts = [q for m in (ev.get("markets") or []) if (q := market_yes_no_quotes(m)) is not None]
                if not mkts:
                    continue
                mkts.sort(key=lambda q: q["yes_mid"] or 0.0, reverse=True)
                top_outcomes = [
                    {
                        "market_id": q["market_id"],
                        "label": q["group_title"] or q["question"][:42],
                        "yes_mid": round((q["yes_mid"] or 0.0) * 100, 1),
                        "yes_ask": q["yes_ask"],
                        "no_ask": q["no_ask"],
                        "move_1h": round((to_float(q["raw"].get("oneHourPriceChange"), 0.0) or 0.0) * 100, 1),
                        "move_24h": round((to_float(q["raw"].get("oneDayPriceChange"), 0.0) or 0.0) * 100, 1),
                    }
                    for q in mkts[:5]
                ]
                matched_events.append(
                    {
                        "event_title": ev.get("title"),
                        "event_slug": ev.get("slug"),
                        "vol24": round(to_float(ev.get("volume24hr"), 0.0) or 0.0, 0),
                        "top_outcomes": top_outcomes,
                    }
                )
        matched_events.sort(key=lambda e: e["vol24"], reverse=True)
        src["linked_markets"] = matched_events[:3]

        old_fp = prev_state.get(src["id"], {}).get("fingerprint")
        if src["status"] == "OK" and old_fp and old_fp != src["fingerprint"]:
            # For RSS feeds, only fire HIGH alert if headline matches critical keywords
            is_rss = src["id"] in ("nvidia_newsroom", "openai_news")
            top_crit = bool((src.get("metrics", {}).get("headlines") or [{}])[0].get("critical")) if is_rss else True
            alert = {
                "timestamp": now_utc.isoformat(),
                "level": "HIGH" if top_crit else "INFO",
                "source_id": src["id"],
                "source_name": src["name"],
                "message": f"官方源更新: {src['summary']}",
                "linked_event": matched_events[0]["event_title"] if matched_events else "",
            }
            _append_alert(alert)
            new_alerts.append(alert)

        if src["status"] == "OK":
            new_state[src["id"]] = {
                "fingerprint": src["fingerprint"],
                "summary": src["summary"],
                "updated_at": now_utc.isoformat(),
            }

    for ev in events[:12]:
        for m in ev.get("markets") or []:
            q = market_yes_no_quotes(m)
            if not q or q["volume24hr"] < 5000:
                continue
            m1h = (to_float(m.get("oneHourPriceChange"), 0.0) or 0.0) * 100.0
            if abs(m1h) >= 5.0:
                alert_key = f"move1h_{q['market_id']}_{now_utc.strftime('%Y%m%d%H')}"
                if not prev_state.get(alert_key):
                    alert = {
                        "timestamp": now_utc.isoformat(),
                        "level": "WARN",
                        "source_id": "polymarket_1h_move",
                        "source_name": "盘口1小时异动雷达",
                        "message": f"{ev.get('title')} [{q['group_title'] or q['question'][:30]}] 1h变动 {m1h:+.1f}% (现价 {(q['yes_mid'] or 0)*100:.1f}%)",
                        "linked_event": ev.get("title"),
                    }
                    _append_alert(alert)
                    new_alerts.append(alert)
                    new_state[alert_key] = True

    quant_signals = _compute_ornn_quant_signals(sources, events, now_utc)
    _save_state(new_state)
    return {
        "algo_version": "v3_ornn_asian_quant",
        "updated_at": now_utc.isoformat(),
        "sources": sources,
        "quant_signals": quant_signals,
        "new_alerts_count": len(new_alerts),
        "recent_alerts": load_recent_alerts(limit=25),
    }
