"""Smart Money Wallet Tracking & Strategy DNA Profiler (Polymarket Data API v2, keyless read-only).

Maintains a 30-day rolling database (`data/smart_money/tracker.json`) of top profitable wallets
across WEATHER, TECH, and OVERALL leaderboards, profiles each wallet's Strategy DNA
(NO/YES bias, avg entry price band, sizing, active positions), and outputs `SMART_MONEY.md`.
"""

from __future__ import annotations

import datetime as dt
import json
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


def _fetch_leaderboard(category: str, limit: int = 20) -> list[dict[str, Any]]:
    url = f"{DATA_API_V2}/leaderboard?time_period=month&category={category}&sort_by=PNL&limit={limit}"
    try:
        rows = _extract_rows(http_get_json(url, timeout=12))
        for r in rows:
            r["_category"] = category
        return rows
    except Exception:
        return []


def _fetch_wallet_detail(wallet: dict[str, Any]) -> dict[str, Any]:
    addr = str(wallet["user_id"]).lower()
    pos_rows: list[dict[str, Any]] = []
    trd_rows: list[dict[str, Any]] = []
    try:
        pos_rows = _extract_rows(http_get_json(f"{DATA_API_V2}/positions?user={addr}&limit=15", timeout=12))
    except Exception:
        pass
    try:
        trd_rows = _extract_rows(http_get_json(f"{DATA_API_V2}/trades?user={addr}&limit=30", timeout=12))
    except Exception:
        pass

    # Compute Strategy DNA from recent trades
    buy_trades = [t for t in trd_rows if str(t.get("side") or "").upper() == "BUY"]
    sell_trades = [t for t in trd_rows if str(t.get("side") or "").upper() == "SELL"]
    no_buys = sum(1 for t in buy_trades if str(t.get("outcome") or "").strip().lower() == "no")
    yes_buys = sum(1 for t in buy_trades if str(t.get("outcome") or "").strip().lower() == "yes")
    yn_total = no_buys + yes_buys
    no_ratio = round((no_buys / yn_total) * 100.0, 1) if yn_total > 0 else None
    yes_ratio = round((yes_buys / yn_total) * 100.0, 1) if yn_total > 0 else None

    prices = [float(to_float(t.get("price"), 0.0) or 0.0) for t in buy_trades if (to_float(t.get("price"), 0.0) or 0.0) > 0]
    avg_entry_cents = round((sum(prices) / len(prices)) * 100.0, 1) if prices else None
    notionals = [
        (to_float(t.get("size"), 0.0) or 0.0) * (to_float(t.get("price"), 0.0) or 0.0)
        for t in buy_trades
    ]
    avg_trade_usd = round(sum(notionals) / len(notionals), 0) if notionals else 0.0

    if avg_entry_cents is None:
        style_tag = "长线持仓/待观察"
    elif avg_entry_cents < 35.0:
        style_tag = "低价高赔率狙击手"
    elif avg_entry_cents <= 65.0:
        style_tag = "中段赔率价值派"
    else:
        style_tag = "高胜率稳健派"

    active_positions = []
    for p in pos_rows:
        cur_sz = to_float(p.get("current_size"), 0.0) or 0.0
        cur_val = to_float(p.get("current_value"), 0.0) or 0.0
        if cur_sz <= 0 or cur_val < 5.0:
            continue
        active_positions.append(
            {
                "title": str(p.get("title") or p.get("event_title") or "")[:72],
                "outcome": str(p.get("outcome") or ""),
                "avg_price": round((to_float(p.get("avg_price"), 0.0) or 0.0) * 100.0, 1),
                "current_price": round((to_float(p.get("current_price"), 0.0) or 0.0) * 100.0, 1),
                "current_value": round(cur_val, 0),
                "percent_pnl": round(to_float(p.get("percent_pnl"), 0.0) or 0.0, 1),
            }
        )
    active_positions.sort(key=lambda x: -x["current_value"])

    recent_trades = []
    for t in trd_rows[:6]:
        p = to_float(t.get("price"), 0.0) or 0.0
        sz = to_float(t.get("size"), 0.0) or 0.0
        ts_val = t.get("timestamp")
        ts_iso = ""
        if ts_val:
            try:
                ts_iso = dt.datetime.fromtimestamp(int(ts_val), tz=dt.timezone.utc).astimezone(TZ_CN).strftime("%m-%d %H:%M")
            except Exception:
                ts_iso = ""
        recent_trades.append(
            {
                "time_cn": ts_iso,
                "side": str(t.get("side") or "").upper(),
                "outcome": str(t.get("outcome") or ""),
                "price_cents": round(p * 100.0, 1),
                "usd": round(p * sz, 0),
                "title": str(t.get("title") or "")[:64],
            }
        )

    pnl = float(to_float(wallet.get("pnl"), 0.0) or 0.0)
    vol = float(to_float(wallet.get("volume"), 0.0) or 0.0)
    roi_pct = round((pnl / max(1.0, vol)) * 100.0, 2)

    return {
        "user_id": addr,
        "user_name": str(wallet.get("user_name") or addr[:10]),
        "category": wallet["_category"],
        "rank": int(wallet.get("rank") or 0),
        "verified": bool(wallet.get("verified")),
        "pnl_30d": round(pnl, 0),
        "volume_30d": round(vol, 0),
        "roi_pct": roi_pct,
        "profile_url": f"https://polymarket.com/profile/{addr}",
        "dna": {
            "style_tag": style_tag,
            "no_ratio_pct": no_ratio,
            "yes_ratio_pct": yes_ratio,
            "avg_entry_cents": avg_entry_cents,
            "avg_trade_usd": avg_trade_usd,
            "buy_count": len(buy_trades),
            "sell_count": len(sell_trades),
        },
        "active_positions": active_positions[:5],
        "recent_trades": recent_trades[:5],
    }


def _select_curated_wallets() -> list[dict[str, Any]]:
    quotas = [("WEATHER", 5, 3000.0), ("TECH", 2, 15000.0), ("OVERALL", 3, 20000.0)]
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()

    for cat, quota, min_pnl in quotas:
        rows = _fetch_leaderboard(cat, limit=20)
        picked = 0
        for r in rows:
            addr = str(r.get("user_id") or "").lower()
            if not addr or addr in seen:
                continue
            pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
            vol = float(to_float(r.get("volume"), 0.0) or 0.0)
            roi = (pnl / max(1.0, vol)) * 100.0
            if pnl >= min_pnl and roi >= 4.0:
                seen.add(addr)
                selected.append(r)
                picked += 1
                if picked >= quota:
                    break
        # Relax ROI slightly if a niche leaderboard has fewer than quota passing strict filter
        if picked < quota:
            for r in rows:
                addr = str(r.get("user_id") or "").lower()
                if not addr or addr in seen:
                    continue
                pnl = float(to_float(r.get("pnl"), 0.0) or 0.0)
                if pnl > 0:
                    seen.add(addr)
                    selected.append(r)
                    picked += 1
                    if picked >= quota:
                        break
    return selected


def _write_smart_money_md(result: dict[str, Any]) -> None:
    insights = result.get("dna_insights") or {}
    lines = [
        "# Polymarket 链上聪明钱追踪 & 策略 DNA 画像（自动更新）",
        "",
        f"> **最后更新时间**：{result['updated_at_cn']}  ",
        f"> **数据来源**：Polymarket Data API v2（30 天真实链上盈利榜，过滤高频刷量低 ROI 钱包）  ",
        f"> **在线可视化页**：https://bianfu69-cell.github.io/yuce/ → 切换 **`聪明钱追踪`** 标签页",
        "",
        "## 一、全局策略 DNA 统计洞察",
        "",
        f"- 追踪优质聪明钱总数：**{result['tracked_count']} 个**（天气 {insights.get('weather_count', 0)} · 科技 {insights.get('tech_count', 0)} · 全站综合 {insights.get('overall_count', 0)}）",
        f"- 资金效率中位数（PnL/成交额 ROI）：**{insights.get('avg_roi_pct', 0):.2f}%**",
        f"- 买单平均 NO 方向占比：**{insights.get('avg_no_ratio_pct', '-')}%**（验证是否普遍存在“反情绪买 NO”规律）",
        f"- 主流风格标签：**{insights.get('dominant_style', '-')}**",
        "",
        "## 二、精选聪明钱白名单（按分类排序）",
        "",
        "| 分类 | 排名 | 钱包昵称 | 30天净赚 | ROI | 风格 DNA | NO占比 | 均价 | 跟踪天数 | 期间PnL变化 |",
        "| :---: | :---: | :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: |",
    ]
    for w in result["wallets"]:
        dna = w["dna"]
        no_s = f"{dna['no_ratio_pct']:.0f}%" if dna["no_ratio_pct"] is not None else "-"
        ent_s = f"{dna['avg_entry_cents']:.0f}¢" if dna["avg_entry_cents"] is not None else "-"
        chg = w.get("pnl_change_since_tracked", 0.0)
        chg_s = f"+${chg:,.0f}" if chg > 0 else (f"-${abs(chg):,.0f}" if chg < 0 else "$0")
        lines.append(
            f"| `{w['category']}` | #{w['rank']} | [{w['user_name']}]({w['profile_url']}) | **${w['pnl_30d']:,.0f}** | **{w['roi_pct']:.1f}%** | {dna['style_tag']} | {no_s} | {ent_s} | {w['days_tracked']}天 | {chg_s} |"
        )

    lines += ["", "## 三、各钱包当前重点持仓（前 3 笔）", ""]
    for w in result["wallets"]:
        lines.append(f"### [{w['user_name']}]({w['profile_url']}) (`{w['category']}` · `{w['dna']['style_tag']}`)")
        if w["active_positions"]:
            for p in w["active_positions"][:3]:
                lines.append(
                    f"- `{p['outcome']}` **{p['title']}** — 均价 `{p['avg_price']}¢` → 现价 `{p['current_price']}¢` · 持仓价值 `${p['current_value']:,.0f}` (`{p['percent_pnl']:+.1f}%`)"
                )
        else:
            lines.append("- 暂无活跃大额持仓（可能处于空仓或结算期）。")
        lines.append("")

    SM_MD_PATH.write_text("\n".join(lines), encoding="utf-8")


def run_smart_money_engine() -> dict[str, Any]:
    now_utc = dt.datetime.now(dt.timezone.utc)
    now_cn = now_utc.astimezone(TZ_CN)
    today_str = now_cn.strftime("%Y-%m-%d")

    curated = _select_curated_wallets()
    wallets: list[dict[str, Any]] = []
    if curated:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(_fetch_wallet_detail, w) for w in curated]
            for fut in as_completed(futs):
                try:
                    wallets.append(fut.result())
                except Exception:
                    continue

    cat_order = {"WEATHER": 0, "TECH": 1, "OVERALL": 2}
    wallets.sort(key=lambda w: (cat_order.get(w["category"], 9), w["rank"]))

    # Update 30-day rolling tracker database
    tracker = _load_json(TRACKER_PATH, {})
    for w in wallets:
        addr = w["user_id"]
        rec = tracker.setdefault(addr, {"user_name": w["user_name"], "category": w["category"], "history": []})
        rec["user_name"] = w["user_name"]
        rec["category"] = w["category"]
        hist = [h for h in rec.get("history", []) if h.get("date") != today_str]
        hist.append({"date": today_str, "pnl": w["pnl_30d"], "volume": w["volume_30d"], "roi_pct": w["roi_pct"], "rank": w["rank"]})
        hist = hist[-30:]
        rec["history"] = hist
        w["days_tracked"] = len(hist)
        w["pnl_change_since_tracked"] = round(w["pnl_30d"] - float(hist[0]["pnl"]), 0) if hist else 0.0
        w["history_7d"] = hist[-7:]
    _save_json(TRACKER_PATH, tracker)

    # Aggregate global DNA insights (use median ROI to avoid single-wallet outlier distortion)
    rois = sorted(w["roi_pct"] for w in wallets)
    median_roi = rois[len(rois) // 2] if rois else 0.0
    no_ratios = [w["dna"]["no_ratio_pct"] for w in wallets if w["dna"]["no_ratio_pct"] is not None]
    style_counts: dict[str, int] = {}
    for w in wallets:
        st = w["dna"]["style_tag"]
        style_counts[st] = style_counts.get(st, 0) + 1
    dominant_style = max(style_counts, key=style_counts.get) if style_counts else "-"

    result = {
        "updated_at": now_utc.isoformat(),
        "updated_at_cn": now_cn.strftime("%Y-%m-%d %H:%M:%S (UTC+8)"),
        "tracked_count": len(wallets),
        "dna_insights": {
            "weather_count": sum(1 for w in wallets if w["category"] == "WEATHER"),
            "tech_count": sum(1 for w in wallets if w["category"] == "TECH"),
            "overall_count": sum(1 for w in wallets if w["category"] == "OVERALL"),
            "avg_roi_pct": round(median_roi, 2),
            "avg_no_ratio_pct": round(sum(no_ratios) / len(no_ratios), 1) if no_ratios else None,
            "dominant_style": dominant_style,
        },
        "wallets": wallets,
    }
    _write_smart_money_md(result)
    return result
