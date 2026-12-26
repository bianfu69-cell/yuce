"""Isolated 10-Strategy Multi-Leg Simulation Arena (v6_arena).

Runs side-by-side with v3/v4/v5/v5_real on GitHub Actions every 30 min without
touching any existing strategy code or ledgers.

Each strategy starts with $1,000.00 virtual bankroll and deploys real multi-leg
baskets (>=2 legs per event/formation) modeled after the verified playbooks across
Weather, Sports, Crypto, Economics, Politics, Finance, Tech & Niche Verticals.

Includes:
- Live Gamma discovery + CLOB orderbook pricing/depth checks
- Polymarket 2026-11-20 fee schedule: fee = shares * feeRate * p * (1 - p)
  (0.05 Sports/Elections, 0.01 Weather/Crypto/Macro/Finance/Tech, 0.0 Maker)
- Automatic settlement via CLOB /markets/{condition_id}, live mark-to-market,
  paired MERGE spread capture (S03), and conservative take-profit exits (S05/S06/S10)
- Atomic persistence to data/v6_arena/state.json, data/v6_arena/equity_curve.json
  and ARENA_V6_REPORT.md
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from polymarket_api import (
    CLOB_BASE,
    best_book_levels,
    fetch_clob_book,
    fetch_events,
    http_get_json,
    parse_json_list,
    to_float,
)

BASE_DIR = Path(__file__).resolve().parent
ARENA_DIR = BASE_DIR / "data" / "v6_arena"
STATE_PATH = ARENA_DIR / "state.json"
CURVE_PATH = ARENA_DIR / "equity_curve.json"
REPORT_PATH = BASE_DIR / "ARENA_V6_REPORT.md"

INITIAL_BANKROLL = 1000.0
MAX_DEPLOYED_PER_STRATEGY = 650.0
MAX_EVENT_CAP = 135.0
MAX_CURVE_POINTS = 500
MAX_POSITIONS_PER_STRATEGY = 80
MAX_ACTION_LOG = 1200


def _log_action(
    state: dict[str, Any],
    *,
    ts: str,
    sid: str,
    action: str,
    event_title: str,
    bucket_label: str,
    side: str,
    shares: float,
    price: float,
    amount_usd: float,
    fee_usd: float,
    pnl_usd: float | None,
    cash_after: float | None,
    detail_cn: str,
) -> None:
    log = state.setdefault("action_log", [])
    log.append({
        "ts": ts,
        "sid": sid,
        "action": action,
        "event_title": str(event_title or "")[:90],
        "bucket_label": str(bucket_label or "")[:56],
        "side": str(side or ""),
        "shares": round(float(shares or 0.0), 2),
        "price": round(float(price or 0.0), 4),
        "amount_usd": round(float(amount_usd or 0.0), 2),
        "fee_usd": round(float(fee_usd or 0.0), 2),
        "pnl_usd": round(float(pnl_usd), 2) if pnl_usd is not None else None,
        "cash_after": round(float(cash_after), 2) if cash_after is not None else None,
        "detail_cn": str(detail_cn or "")[:160],
    })
    if len(log) > MAX_ACTION_LOG:
        del log[:-MAX_ACTION_LOG]


def _ensure_action_log_backfilled(state: dict[str, Any]) -> int:
    """Reconstruct chronological broker-style action_log from existing 57-cycle positions once."""
    if state.get("action_log"):
        return 0
    events: list[dict[str, Any]] = []
    merge_groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for sid, s in state.get("strategies", {}).items():
        for p in s.get("positions", []):
            is_mk = bool(p.get("is_maker"))
            events.append({
                "ts": p.get("opened_at") or state.get("started_at") or "",
                "sid": sid,
                "action": "BUY_MAKER" if is_mk else "BUY_TAKER",
                "event_title": str(p.get("event_title") or "")[:90],
                "bucket_label": str(p.get("bucket_label") or "")[:56],
                "side": str(p.get("side") or ""),
                "shares": round(float(p.get("shares") or 0.0), 2),
                "price": round(float(p.get("entry_price") or 0.0), 4),
                "amount_usd": round(-float(p.get("cost_usd") or 0.0), 2),
                "fee_usd": round(float(p.get("fee_usd") or 0.0), 2),
                "pnl_usd": None,
                "cash_after": None,
                "detail_cn": f"[历史补录] {p.get('reason_cn') or ''}"[:160],
            })
            stt = p.get("status")
            closed_ts = p.get("closed_at") or ""
            if stt == "MERGED" and closed_ts:
                merge_groups.setdefault((sid, p.get("condition_id") or "", closed_ts), []).append(p)
            elif stt in ("WON", "LOST") and closed_ts:
                events.append({
                    "ts": closed_ts,
                    "sid": sid,
                    "action": "SETTLE_WON" if stt == "WON" else "SETTLE_LOST",
                    "event_title": str(p.get("event_title") or "")[:90],
                    "bucket_label": str(p.get("bucket_label") or "")[:56],
                    "side": str(p.get("side") or ""),
                    "shares": round(float(p.get("shares") or 0.0), 2),
                    "price": 1.0 if stt == "WON" else 0.0,
                    "amount_usd": round(float(p.get("payout_usd") or 0.0), 2),
                    "fee_usd": 0.0,
                    "pnl_usd": round(float(p.get("pnl_usd") or 0.0), 2),
                    "cash_after": None,
                    "detail_cn": f"[历史补录] 到期结算 {'赢牌兑付 $1.00/份' if stt == 'WON' else '归零 $0.00/份'}",
                })
            elif stt == "EXITED_TP" and closed_ts:
                sh = float(p.get("shares") or 1.0)
                ex_px = float(p.get("payout_usd") or 0.0) / max(sh, 1e-6)
                events.append({
                    "ts": closed_ts,
                    "sid": sid,
                    "action": "SELL_TP",
                    "event_title": str(p.get("event_title") or "")[:90],
                    "bucket_label": str(p.get("bucket_label") or "")[:56],
                    "side": str(p.get("side") or ""),
                    "shares": round(sh, 2),
                    "price": round(ex_px, 4),
                    "amount_usd": round(float(p.get("payout_usd") or 0.0), 2),
                    "fee_usd": 0.0,
                    "pnl_usd": round(float(p.get("pnl_usd") or 0.0), 2),
                    "cash_after": None,
                    "detail_cn": "[历史补录] 触发波段止盈卖出平仓",
                })

    for (sid, _cid, closed_ts), pair in merge_groups.items():
        p0 = pair[0]
        if len(pair) == 2:
            sh_m = min(float(pair[0].get("shares") or 0), float(pair[1].get("shares") or 0))
            tot_pay = round(sum(float(x.get("payout_usd") or 0) for x in pair), 2)
            tot_pnl = round(sum(float(x.get("pnl_usd") or 0) for x in pair), 2)
            py = next((x for x in pair if x.get("side") == "YES"), pair[0])
            pn = next((x for x in pair if x.get("side") == "NO"), pair[1])
            det = f"[历史补录] 配对合并 YES({py['entry_price']*100:.1f}¢)+NO({pn['entry_price']*100:.1f}¢)={(py['entry_price']+pn['entry_price'])*100:.1f}¢"
        else:
            sh_m = float(p0.get("shares") or 0)
            tot_pay = round(float(p0.get("payout_usd") or 0), 2)
            tot_pnl = round(float(p0.get("pnl_usd") or 0), 2)
            det = "[历史补录] MERGE 合约合并"
        events.append({
            "ts": closed_ts,
            "sid": sid,
            "action": "MERGE",
            "event_title": str(p0.get("event_title") or "")[:90],
            "bucket_label": str(p0.get("bucket_label") or "")[:56],
            "side": "YES+NO",
            "shares": round(sh_m, 2),
            "price": 1.0,
            "amount_usd": tot_pay,
            "fee_usd": 0.0,
            "pnl_usd": tot_pnl,
            "cash_after": None,
            "detail_cn": det[:160],
        })

    events.sort(key=lambda e: e["ts"])
    state["action_log"] = events[-MAX_ACTION_LOG:]
    return len(events)

STRATEGY_SPECS: list[dict[str, str]] = [
    {
        "id": "S01",
        "name_cn": "最低温冷门伏击网",
        "prototype": "OnlyLuckNoBrain2",
        "formation": "阶梯渔网阵",
        "sector": "天气 · 最低温",
        "logic_cn": "在夜间最低温多档位中同时伏击 2–4 个低价冷门 YES（3¢–42¢），赔率错位时赢 1 档覆盖多档成本。",
        "fee_cat": "weather",
    },
    {
        "id": "S02",
        "name_cn": "最高温左NO右YES平移阵",
        "prototype": "OnlyLuckNoBrain1",
        "formation": "阶梯渔网阵",
        "sector": "天气 · 最高温",
        "logic_cn": "同城组合布阵：在偏高估的左侧温度档买 NO，同时在模型预测峰附近买 2 档 YES，吃整体分布平移。",
        "fee_cat": "weather",
    },
    {
        "id": "S03",
        "name_cn": "天气双边MERGE做市抽水机",
        "prototype": "241532532432 / Protrade2",
        "formation": "多结果拆合阵",
        "sector": "天气 · 全城做市",
        "logic_cn": "在 25¢–75¢ 中段天气盘双边被动挂单（YES+NO 合计 ≤99.2¢），配对成交即 MERGE 换回 $1 吃差价与零手续费。",
        "fee_cat": "weather",
    },
    {
        "id": "S04",
        "name_cn": "多档NO→CONVERSION降本阵",
        "prototype": "hello.67",
        "formation": "多结果拆合阵",
        "sector": "天气 · NegRisk多档",
        "logic_cn": "在 ≥6 档天气盘中买入 3–4 个偏离峰值的中段 NO（30¢–86¢），模拟多腿 NegRisk 转换压低等效持有成本。",
        "fee_cat": "weather",
    },
    {
        "id": "S05",
        "name_cn": "体育大小分5档渔网齐射",
        "prototype": "Po1yamory",
        "formation": "阶梯渔网阵",
        "sector": "体育 · NBA/NHL",
        "logic_cn": "锁定有连续多档 O/U 总分线的比赛，同一刻齐射 3–5 个相邻大小分档位（缓冲方差并防止单盘口滑点）。",
        "fee_cat": "sports",
    },
    {
        "id": "S06",
        "name_cn": "加密上下夹心走廊·做空波动",
        "prototype": "Tokor / Sharky6999",
        "formation": "上下夹心走廊阵",
        "sector": "加密 · BTC/ETH",
        "logic_cn": "对照实时现货价，同时买入上方 2 档冲高 NO + 下方 2 档跌破 NO，把币价夹在中间做空散户暴涨暴跌幻想。",
        "fee_cat": "crypto",
    },
    {
        "id": "S07",
        "name_cn": "标普/宏观跨资产分散走廊",
        "prototype": "elmcap2",
        "formation": "上下夹心走廊阵",
        "sector": "金融 · 宏观政治",
        "logic_cn": "把资金分散到 5–6 个互不相关的极端 NO 走廊（84¢–96.5¢），拒碰 >97.5¢ 极薄收益陷阱。",
        "fee_cat": "macro",
    },
    {
        "id": "S08",
        "name_cn": "官宣主盘+关联派生盘连扫",
        "prototype": "scanner",
        "formation": "跨盘口联动阵",
        "sector": "经济 · 政策科技",
        "logic_cn": "寻找已有高确定性主盘（93¢–98.5¢）的事件，连带扫入同事件/同主题反应偏慢的关联派生盘（85¢–98.2¢）。",
        "fee_cat": "macro",
    },
    {
        "id": "S09",
        "name_cn": "多候选人篮子套利+卖边角料",
        "prototype": "pleaseletmealone / rockstarcap",
        "formation": "多结果拆合阵",
        "sector": "政治 · AI/夺冠",
        "logic_cn": "若多候选人 YES 总和 <98.5¢ 直接全篮子套利；否则批量买 4–6 个冷门边缘档 NO（等效做空散户 2¢–8¢ 彩票）。",
        "fee_cat": "politics",
    },
    {
        "id": "S10",
        "name_cn": "冷门赛道跨月/跨档对倒阵",
        "prototype": "occasionalAwareness",
        "formation": "跨盘口联动阵",
        "sector": "另类 · GPU算力/推文/AI",
        "logic_cn": "避开拥挤主盘，潜伏 Ornn H100/B300 算力租金、马斯克发推数与 AI 榜单，跨月份/相邻档位成对布局吃低估回归。",
        "fee_cat": "tech",
    },
]

SPEC_BY_ID = {s["id"]: s for s in STRATEGY_SPECS}


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _fee_rate(fee_cat: str, is_maker: bool = False) -> float:
    if is_maker:
        return 0.0
    if fee_cat in ("sports", "elections"):
        return 0.05
    return 0.01


def _calc_fee_usd(shares: float, price: float, fee_cat: str, is_maker: bool = False) -> float:
    rate = _fee_rate(fee_cat, is_maker=is_maker)
    if rate <= 0.0 or shares <= 0.0 or price <= 0.0 or price >= 1.0:
        return 0.0
    return round(shares * rate * price * (1.0 - price), 4)


def _init_state(now_iso: str) -> dict[str, Any]:
    strategies: dict[str, dict[str, Any]] = {}
    for spec in STRATEGY_SPECS:
        strategies[spec["id"]] = {
            **spec,
            "initial_bankroll": INITIAL_BANKROLL,
            "cash_usd": INITIAL_BANKROLL,
            "realized_pnl_usd": 0.0,
            "unrealized_pnl_usd": 0.0,
            "fees_paid_usd": 0.0,
            "won_count": 0,
            "lost_count": 0,
            "merged_count": 0,
            "exited_count": 0,
            "positions": [],
        }
    return {
        "version": "v6_arena",
        "started_at": now_iso,
        "updated_at": now_iso,
        "cycle_count": 0,
        "strategies": strategies,
    }


def _load_state(now_iso: str) -> dict[str, Any]:
    st = _load_json(STATE_PATH, None)
    if not isinstance(st, dict) or "strategies" not in st:
        return _init_state(now_iso)
    # Backfill any newly added strategy slots cleanly
    for spec in STRATEGY_SPECS:
        if spec["id"] not in st["strategies"]:
            st["strategies"][spec["id"]] = {
                **spec,
                "initial_bankroll": INITIAL_BANKROLL,
                "cash_usd": INITIAL_BANKROLL,
                "realized_pnl_usd": 0.0,
                "unrealized_pnl_usd": 0.0,
                "fees_paid_usd": 0.0,
                "won_count": 0,
                "lost_count": 0,
                "merged_count": 0,
                "exited_count": 0,
                "positions": [],
            }
    return st


def _parse_market_tokens(m: dict[str, Any]) -> tuple[str, str, float, float]:
    """Return (yes_token_id, no_token_id, yes_mid_price, no_mid_price) from Gamma market."""
    toks = parse_json_list(m.get("clobTokenIds"))
    prices = parse_json_list(m.get("outcomePrices"))
    yes_tok = str(toks[0]) if len(toks) > 0 else ""
    no_tok = str(toks[1]) if len(toks) > 1 else ""
    y_px = to_float(prices[0], 0.5) if len(prices) > 0 else 0.5
    n_px = to_float(prices[1], 1.0 - (y_px or 0.5)) if len(prices) > 1 else (1.0 - (y_px or 0.5))
    return yes_tok, no_tok, float(y_px or 0.5), float(n_px or 0.5)


def _gamma_best_ask_bid(m: dict[str, Any], side: str) -> tuple[float | None, float | None]:
    """Return (ask, bid) for YES or NO from Gamma market metadata."""
    y_bid = to_float(m.get("bestBid"), None)
    y_ask = to_float(m.get("bestAsk"), None)
    _, _, y_mid, n_mid = _parse_market_tokens(m)
    if side.upper() == "YES":
        ask = y_ask if (y_ask is not None and 0.001 < y_ask < 0.999) else (y_mid if 0.001 < y_mid < 0.999 else None)
        bid = y_bid if (y_bid is not None and 0.001 < y_bid < 0.999) else (max(0.001, (ask or 0.5) - 0.01) if ask else None)
        return ask, bid
    # NO complement of YES book
    n_ask = round(1.0 - y_bid, 4) if (y_bid is not None and 0.001 < y_bid < 0.999) else (n_mid if 0.001 < n_mid < 0.999 else None)
    n_bid = round(1.0 - y_ask, 4) if (y_ask is not None and 0.001 < y_ask < 0.999) else (max(0.001, (n_ask or 0.5) - 0.01) if n_ask else None)
    return n_ask, n_bid


def _fetch_book_batch(token_ids: list[str], max_workers: int = 8) -> dict[str, tuple[float | None, float, float | None, float]]:
    """Concurrently fetch CLOB top-of-book (bid, bid_usd, ask, ask_usd)."""
    uniq = [t for t in dict.fromkeys(token_ids) if t]
    out: dict[str, tuple[float | None, float, float | None, float]] = {}
    if not uniq:
        return out

    def _one(tid: str):
        bk = fetch_clob_book(tid, timeout=6)
        return tid, best_book_levels(bk)

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [ex.submit(_one, tid) for tid in uniq]
        for fut in as_completed(futs):
            try:
                tid, lvl = fut.result()
                out[tid] = lvl
            except Exception:
                continue
    return out


def _get_crypto_spots() -> dict[str, float]:
    """Fetch live BTC & ETH USD spot prices with US-runner-safe fallbacks."""
    spots: dict[str, float] = {}
    # 1. Binance (fast, but returns 451 on US GitHub Actions runners)
    try:
        data = http_get_json('https://api.binance.com/api/v3/ticker/price?symbols=["BTCUSDT","ETHUSDT"]', timeout=5)
        if isinstance(data, list):
            for it in data:
                sym = it.get("symbol", "")
                px = to_float(it.get("price"))
                if sym == "BTCUSDT" and px:
                    spots["BTC"] = px
                elif sym == "ETHUSDT" and px:
                    spots["ETH"] = px
    except Exception:
        pass

    # 2. Coinbase fallback (US-friendly)
    for coin in ("BTC", "ETH"):
        if coin not in spots:
            try:
                d = http_get_json(f"https://api.coinbase.com/v2/prices/{coin}-USD/spot", timeout=5)
                px = to_float(((d or {}).get("data") or {}).get("amount"))
                if px:
                    spots[coin] = px
            except Exception:
                pass

    # 3. Kraken fallback
    if len(spots) < 2:
        try:
            d = http_get_json("https://api.kraken.com/0/public/Ticker?pair=XBTUSD,ETHUSD", timeout=6)
            res = (d or {}).get("result") or {}
            if "BTC" not in spots and "XXBTZUSD" in res:
                spots["BTC"] = float(res["XXBTZUSD"]["c"][0])
            if "ETH" not in spots and "XETHZUSD" in res:
                spots["ETH"] = float(res["XETHZUSD"]["c"][0])
        except Exception:
            pass
    return spots


def _fetch_tag_safe(tag_slug: str, limit: int = 20, pages: int = 1) -> list[dict[str, Any]]:
    try:
        return fetch_events(limit=limit, pages=pages, tag_slug=tag_slug, order="volume24hr", ascending=False)
    except Exception as exc:
        print(f"[Arena-v6] Gamma fetch warning ({tag_slug}): {exc}", flush=True)
        return []


def _extract_market_label(ev_title: str, m: dict[str, Any]) -> str:
    g = str(m.get("groupItemTitle") or "").strip()
    if g:
        return g
    q = str(m.get("question") or "").strip()
    if ev_title and q.startswith(ev_title):
        return q[len(ev_title):].strip(" -:?[]") or q[:60]
    return q[:64]


def _can_open_leg(strat: dict[str, Any], cid: str, side: str, event_key: str, cost_usd: float) -> bool:
    if cost_usd < 5.0:
        return False
    if strat["cash_usd"] < cost_usd + 10.0:
        return False
    positions = strat["positions"]
    open_pos = [p for p in positions if p.get("status") == "OPEN"]
    if len(open_pos) >= MAX_POSITIONS_PER_STRATEGY:
        return False
    deployed = sum(float(p.get("cost_usd") or 0.0) for p in open_pos)
    if deployed + cost_usd > MAX_DEPLOYED_PER_STRATEGY:
        return False
    ev_deployed = sum(float(p.get("cost_usd") or 0.0) for p in open_pos if p.get("event_key") == event_key)
    if ev_deployed + cost_usd > MAX_EVENT_CAP:
        return False
    # Never duplicate identical (condition_id, side) leg
    for p in positions:
        if p.get("condition_id") == cid and p.get("side") == side:
            return False
    return True


def _open_leg(
    strat: dict[str, Any],
    *,
    now_iso: str,
    cid: str,
    token_id: str,
    event_key: str,
    event_title: str,
    bucket_label: str,
    side: str,
    entry_price: float,
    target_usd: float,
    depth_usd: float | None,
    is_maker: bool,
    reason_cn: str,
    end_date: str = "",
    state_ref: dict[str, Any] | None = None,
) -> bool:
    if not cid or entry_price <= 0.005 or entry_price >= 0.995:
        return False
    size_usd = float(target_usd)
    if depth_usd is not None and depth_usd > 0:
        size_usd = min(size_usd, max(15.0, depth_usd * 0.5))
    size_usd = round(size_usd, 2)
    fee_est = _calc_fee_usd(size_usd / entry_price, entry_price, strat.get("fee_cat", "weather"), is_maker=is_maker)
    total_cost = round(size_usd + fee_est, 2)
    if not _can_open_leg(strat, cid, side, event_key, total_cost):
        return False

    shares = round(size_usd / entry_price, 4)
    strat["cash_usd"] = round(strat["cash_usd"] - total_cost, 4)
    strat["fees_paid_usd"] = round(strat["fees_paid_usd"] + fee_est, 4)
    leg = {
        "leg_id": f"{strat['id']}_{int(time.time()*1000)%10000000}_{len(strat['positions'])+1}",
        "opened_at": now_iso,
        "closed_at": "",
        "status": "OPEN",
        "event_key": event_key,
        "event_title": event_title[:100],
        "bucket_label": bucket_label[:64],
        "condition_id": cid,
        "token_id": str(token_id or ""),
        "side": side.upper(),
        "is_maker": bool(is_maker),
        "entry_price": round(entry_price, 4),
        "current_price": round(entry_price, 4),
        "shares": shares,
        "stake_usd": size_usd,
        "fee_usd": fee_est,
        "cost_usd": total_cost,
        "payout_usd": 0.0,
        "pnl_usd": round(-fee_est, 4),
        "end_date": end_date,
        "reason_cn": reason_cn,
    }
    strat["positions"].append(leg)
    if state_ref is not None:
        _log_action(
            state_ref, ts=now_iso, sid=strat["id"],
            action="BUY_MAKER" if is_maker else "BUY_TAKER",
            event_title=event_title, bucket_label=bucket_label, side=side.upper(),
            shares=shares, price=entry_price, amount_usd=-total_cost, fee_usd=fee_est,
            pnl_usd=None, cash_after=strat["cash_usd"], detail_cn=reason_cn,
        )
    return True


def _resolve_price_with_book(
    m: dict[str, Any],
    side: str,
    books: dict[str, tuple[float | None, float, float | None, float]],
    is_maker: bool = False,
) -> tuple[float | None, float | None, str]:
    """Return (fill_price, depth_usd, token_id) for side."""
    y_tok, n_tok, _, _ = _parse_market_tokens(m)
    tok = y_tok if side.upper() == "YES" else n_tok
    g_ask, g_bid = _gamma_best_ask_bid(m, side)
    if tok in books:
        bid, bid_usd, ask, ask_usd = books[tok]
        if is_maker:
            if bid is not None and 0.01 <= bid <= 0.98:
                # Passive quote improves bid slightly if spread allows
                px = bid
                if ask is not None and ask - bid >= 0.02:
                    px = round(bid + 0.005, 4)
                return px, max(bid_usd, 30.0), tok
        else:
            if ask is not None and 0.005 < ask < 0.995:
                return ask, ask_usd if ask_usd > 0 else None, tok
    if is_maker:
        return g_bid, None, tok
    return g_ask, None, tok


def _settle_and_mark_positions(state: dict[str, Any], now_iso: str) -> dict[str, int]:
    """Concurrently mark open legs to live CLOB prices, auto-MERGE pairs, auto-TP & settle."""
    open_cids: set[str] = set()
    for s in state["strategies"].values():
        for p in s["positions"]:
            if p.get("status") == "OPEN" and p.get("condition_id"):
                open_cids.add(p["condition_id"])

    mkt_info: dict[str, dict[str, Any]] = {}
    if open_cids:
        def _fetch_m(cid: str):
            try:
                return cid, http_get_json(f"{CLOB_BASE}/markets/{cid}", timeout=7)
            except Exception:
                return cid, None

        with ThreadPoolExecutor(max_workers=8) as ex:
            for fut in as_completed([ex.submit(_fetch_m, c) for c in open_cids]):
                cid, info = fut.result()
                if isinstance(info, dict):
                    mkt_info[cid] = info

    settled = 0
    merged = 0
    exited = 0
    tp_enabled = {"S05", "S06", "S10"}

    for sid, s in state["strategies"].items():
        # Step A: Auto-MERGE paired YES + NO open legs on same condition_id (primarily S03)
        by_cid: dict[str, dict[str, dict[str, Any]]] = {}
        for p in s["positions"]:
            if p.get("status") == "OPEN":
                by_cid.setdefault(p["condition_id"], {})[p["side"]] = p

        for cid, pair in by_cid.items():
            if "YES" in pair and "NO" in pair:
                py, pn = pair["YES"], pair["NO"]
                sh_y = float(py.get("shares") or 0.0)
                sh_n = float(pn.get("shares") or 0.0)
                if sh_y <= 0.0 or sh_n <= 0.0:
                    continue
                if py["entry_price"] + pn["entry_price"] < 0.999:
                    sh_m = round(min(sh_y, sh_n), 4)
                    if sh_m < 0.5:
                        continue
                    y_uc = float(py["cost_usd"]) / sh_y
                    n_uc = float(pn["cost_usd"]) / sh_n
                    sum_uc = max(y_uc + n_uc, 1e-6)
                    cost_y_m = round(y_uc * sh_m, 4)
                    cost_n_m = round(n_uc * sh_m, 4)
                    cost_burned = round(cost_y_m + cost_n_m, 4)
                    payout = round(sh_m * 1.0, 4)
                    merge_pnl = round(payout - cost_burned, 4)
                    pay_y = round(payout * (y_uc / sum_uc), 4)
                    pay_n = round(payout - pay_y, 4)
                    pnl_half = round(merge_pnl * 0.5, 4)

                    s["cash_usd"] = round(s["cash_usd"] + payout, 4)
                    s["realized_pnl_usd"] = round(s["realized_pnl_usd"] + merge_pnl, 4)
                    s["merged_count"] += 1

                    leftover_note = ""
                    new_merged_records = []
                    for leg, uc, cost_m, pay_part, orig_sh in (
                        (py, y_uc, cost_y_m, pay_y, sh_y),
                        (pn, n_uc, cost_n_m, pay_n, sh_n),
                    ):
                        rem_sh = round(orig_sh - sh_m, 4)
                        if rem_sh <= 0.05:
                            leg["status"] = "MERGED"
                            leg["closed_at"] = now_iso
                            leg["payout_usd"] = pay_part
                            leg["pnl_usd"] = pnl_half
                        else:
                            # Partial MERGE: record exact merged slice and retain leftover open shares cleanly!
                            merged_slice = dict(leg)
                            merged_slice["leg_id"] = f"{leg['leg_id']}_M{int(time.time())%100000}"
                            merged_slice["status"] = "MERGED"
                            merged_slice["closed_at"] = now_iso
                            merged_slice["shares"] = sh_m
                            merged_slice["stake_usd"] = round(float(leg["stake_usd"]) * (sh_m / orig_sh), 2)
                            merged_slice["cost_usd"] = cost_m
                            merged_slice["fee_usd"] = round(float(leg.get("fee_usd") or 0.0) * (sh_m / orig_sh), 4)
                            merged_slice["payout_usd"] = pay_part
                            merged_slice["pnl_usd"] = pnl_half
                            merged_slice["reason_cn"] = f"部分MERGE已合体 {sh_m:.2f} 份（配对成本 {sum_uc*100:.1f}¢）"
                            new_merged_records.append(merged_slice)

                            leg["shares"] = rem_sh
                            leg["stake_usd"] = round(float(leg["stake_usd"]) * (rem_sh / orig_sh), 2)
                            leg["cost_usd"] = round(max(0.0, float(leg["cost_usd"]) - cost_m), 4)
                            leg["fee_usd"] = round(float(leg.get("fee_usd") or 0.0) * (rem_sh / orig_sh), 4)
                            leg["reason_cn"] = f"已部分MERGE掉 {sh_m:.2f} 份，剩余 {rem_sh:.2f} 份({leg['side']})继续持有"
                            leftover_note = f"；剩余 {rem_sh:.2f} 份 {leg['side']} 单腿续持"
                    if new_merged_records:
                        s["positions"].extend(new_merged_records)
                    _log_action(
                        state, ts=now_iso, sid=sid, action="MERGE",
                        event_title=py.get("event_title") or "",
                        bucket_label=py.get("bucket_label") or "",
                        side="YES+NO", shares=sh_m, price=1.0,
                        amount_usd=payout, fee_usd=0.0, pnl_usd=merge_pnl,
                        cash_after=s["cash_usd"],
                        detail_cn=f"合体 {sh_m:.2f} 对：YES({py['entry_price']*100:.1f}¢)+NO({pn['entry_price']*100:.1f}¢)={sum_uc*100:.1f}¢ → 兑回 ${payout:.2f}，锁利 {merge_pnl:+.2f}{leftover_note}",
                    )
                    merged += 1

        # Step B: Settlement & Live Mark-to-Market
        unreal = 0.0
        for p in s["positions"]:
            if p.get("status") != "OPEN":
                continue
            info = mkt_info.get(p["condition_id"])
            if info and info.get("tokens"):
                toks = info.get("tokens") or []
                closed = bool(info.get("closed"))
                matched_tok = None
                for t in toks:
                    if str(t.get("outcome") or "").upper() == p["side"]:
                        matched_tok = t
                        break
                if matched_tok is None and len(toks) == 2:
                    matched_tok = toks[0] if p["side"] == "YES" else toks[1]

                if matched_tok is not None:
                    live_px = to_float(matched_tok.get("price"), p["current_price"])
                    if live_px is not None:
                        p["current_price"] = round(float(live_px), 4)
                    has_winner = any(t.get("winner") is True for t in toks)
                    if closed and has_winner:
                        won = matched_tok.get("winner") is True
                        payout = round(p["shares"] * (1.0 if won else 0.0), 4)
                        pnl = round(payout - p["cost_usd"], 4)
                        p["status"] = "WON" if won else "LOST"
                        p["closed_at"] = now_iso
                        p["payout_usd"] = payout
                        p["pnl_usd"] = pnl
                        p["current_price"] = 1.0 if won else 0.0
                        s["cash_usd"] = round(s["cash_usd"] + payout, 4)
                        s["realized_pnl_usd"] = round(s["realized_pnl_usd"] + pnl, 4)
                        if won:
                            s["won_count"] += 1
                        else:
                            s["lost_count"] += 1
                        _log_action(
                            state, ts=now_iso, sid=sid,
                            action="SETTLE_WON" if won else "SETTLE_LOST",
                            event_title=p.get("event_title") or "",
                            bucket_label=p.get("bucket_label") or "",
                            side=p["side"], shares=p["shares"], price=1.0 if won else 0.0,
                            amount_usd=payout, fee_usd=0.0, pnl_usd=pnl, cash_after=s["cash_usd"],
                            detail_cn=f"官方结算 {'赢牌兑付 $1.00/份' if won else '输牌归零 $0.00/份'}（原买价 {p['entry_price']*100:.1f}¢）",
                        )
                        settled += 1
                        continue

            # Conservative auto-TP on fast-swing strategies
            cur_px = float(p.get("current_price") or p["entry_price"])
            ent_px = float(p["entry_price"])
            if sid in tp_enabled and ((cur_px >= ent_px + 0.18) or (ent_px <= 0.90 and cur_px >= 0.985)):
                exit_px = max(0.01, round(cur_px - 0.005, 4))
                exit_fee = _calc_fee_usd(p["shares"], exit_px, s.get("fee_cat", "weather"), is_maker=False)
                payout = round(p["shares"] * exit_px - exit_fee, 4)
                pnl = round(payout - p["cost_usd"], 4)
                p["status"] = "EXITED_TP"
                p["closed_at"] = now_iso
                p["payout_usd"] = payout
                p["pnl_usd"] = pnl
                p["fee_usd"] = round(p["fee_usd"] + exit_fee, 4)
                s["fees_paid_usd"] = round(s["fees_paid_usd"] + exit_fee, 4)
                s["cash_usd"] = round(s["cash_usd"] + payout, 4)
                s["realized_pnl_usd"] = round(s["realized_pnl_usd"] + pnl, 4)
                s["exited_count"] += 1
                _log_action(
                    state, ts=now_iso, sid=sid, action="SELL_TP",
                    event_title=p.get("event_title") or "",
                    bucket_label=p.get("bucket_label") or "",
                    side=p["side"], shares=p["shares"], price=exit_px,
                    amount_usd=payout, fee_usd=exit_fee, pnl_usd=pnl, cash_after=s["cash_usd"],
                    detail_cn=f"波段止盈卖出：{p['entry_price']*100:.1f}¢ → {exit_px*100:.1f}¢（扣退出费 ${exit_fee:.2f}）",
                )
                exited += 1
                continue

            mtm_val = p["shares"] * cur_px
            p["pnl_usd"] = round(mtm_val - p["cost_usd"], 4)
            unreal += p["pnl_usd"]

        s["unrealized_pnl_usd"] = round(unreal, 4)

    return {"settled": settled, "merged": merged, "exited": exited}


# ---------------------------------------------------------------------------
# Strategy Entry Engines (S01 ~ S10)
# ---------------------------------------------------------------------------

def _enter_s01_low_temp(strat: dict, b1_low: dict, weather_evs: list, now_iso: str) -> int:
    opened = 0
    # Primary: reuse calibrated lowest-temp signals
    by_city: dict[str, list[dict]] = {}
    for sig in (b1_low.get("verified_signals") or []):
        ask = to_float(sig.get("clob_ask") or sig.get("ask"))
        if sig.get("side", "").upper() == "YES" and ask is not None and 0.03 <= ask <= 0.42:
            by_city.setdefault(str(sig.get("event_title") or ""), []).append(sig)
    for ev_t, sigs in list(by_city.items())[:3]:
        for sig in sorted(sigs, key=lambda x: float(x.get("net_edge_pct") or 0), reverse=True)[:3]:
            ask = float(sig.get("clob_ask") or sig.get("ask"))
            if _open_leg(
                strat, now_iso=now_iso, cid=str(sig.get("condition_id") or sig.get("market_id") or ""),
                token_id=str(sig.get("token_id") or ""), event_key=ev_t.lower(),
                event_title=ev_t, bucket_label=str(sig.get("bucket") or ""), side="YES",
                entry_price=ask, target_usd=22.0, depth_usd=to_float(sig.get("clob_depth_usd")),
                is_maker=True,
                reason_cn=f"最低温校准冷门伏击：模型胜率{float(sig.get('cal_prob') or 0)*100:.1f}% vs 盘口{ask*100:.1f}¢",
            ):
                opened += 1

    # Fallback/Supplement: active lowest-temp Gamma events multi-bucket low-price YES ambush
    low_evs = [e for e in weather_evs if "lowest temperature" in (e.get("title") or "").lower()]
    low_toks = []
    for e in low_evs[:6]:
        for m in (e.get("markets") or []):
            if m.get("active") and not m.get("closed"):
                yt, _, ym, _ = _parse_market_tokens(m)
                if 0.03 <= ym <= 0.42:
                    low_toks.append(yt)
    books = _fetch_book_batch(low_toks[:30])

    cities_added = 0
    for e in low_evs[:6]:
        if opened >= 8 or cities_added >= 3:
            break
        ev_t = str(e.get("title") or "")
        ev_k = str(e.get("slug") or ev_t).lower()
        cands = []
        for m in (e.get("markets") or []):
            if not (m.get("active") and not m.get("closed")):
                continue
            cid = str(m.get("conditionId") or "")
            px, depth, tok = _resolve_price_with_book(m, "YES", books, is_maker=True)
            if px is not None and 0.04 <= px <= 0.40:
                cands.append((abs(px - 0.18), px, depth, cid, tok, _extract_market_label(ev_t, m), str(m.get("endDate") or "")))
        cands.sort(key=lambda x: x[0])
        if len(cands) >= 2:
            leg_ok = 0
            for _, px, depth, cid, tok, lbl, ed in cands[:3]:
                if _open_leg(
                    strat, now_iso=now_iso, cid=cid, token_id=tok, event_key=ev_k,
                    event_title=ev_t, bucket_label=lbl, side="YES", entry_price=px,
                    target_usd=20.0, depth_usd=depth, is_maker=True,
                    reason_cn=f"最低温阶梯伏击：被动挂低价 {px*100:.1f}¢ 等夜间降温错价",
                    end_date=ed,
                ):
                    opened += 1
                    leg_ok += 1
            if leg_ok:
                cities_added += 1
    return opened


def _enter_s02_high_temp_shift(strat: dict, b1: dict, weather_evs: list, now_iso: str) -> int:
    opened = 0
    # Use b1 calibrated signals first (NO on overpriced + YES on peak)
    by_city: dict[str, list[dict]] = {}
    for sig in (b1.get("verified_signals") or []):
        by_city.setdefault(str(sig.get("event_title") or ""), []).append(sig)
    for ev_t, sigs in list(by_city.items())[:3]:
        yes_s = [x for x in sigs if str(x.get("side")).upper() == "YES" and 0.10 <= float(x.get("clob_ask") or x.get("ask") or 0) <= 0.68]
        no_s = [x for x in sigs if str(x.get("side")).upper() == "NO" and 0.30 <= float(x.get("clob_ask") or x.get("ask") or 0) <= 0.88]
        for sig in (yes_s[:2] + no_s[:2]):
            ask = float(sig.get("clob_ask") or sig.get("ask"))
            side = str(sig.get("side")).upper()
            if _open_leg(
                strat, now_iso=now_iso, cid=str(sig.get("condition_id") or sig.get("market_id") or ""),
                token_id=str(sig.get("token_id") or ""), event_key=ev_t.lower(),
                event_title=ev_t, bucket_label=str(sig.get("bucket") or ""), side=side,
                entry_price=ask, target_usd=24.0, depth_usd=to_float(sig.get("clob_depth_usd")),
                is_maker=True,
                reason_cn=f"最高温分布平移：校准{side}净优势 +{float(sig.get('net_edge_pct') or 0):.1f}%",
            ):
                opened += 1

    # Fallback/Supplement using active highest-temp Gamma events (2 YES near peak + 2 NO flanking)
    high_evs = [e for e in weather_evs if "highest temperature" in (e.get("title") or "").lower()]
    if opened < 6 and high_evs:
        toks = []
        for e in high_evs[:5]:
            for m in (e.get("markets") or []):
                if m.get("active") and not m.get("closed"):
                    yt, nt, ym, _ = _parse_market_tokens(m)
                    if 0.12 <= ym <= 0.65:
                        toks.extend([yt, nt])
        books = _fetch_book_batch(toks[:40])
        for e in high_evs[:4]:
            if opened >= 8:
                break
            ev_t = str(e.get("title") or "")
            ev_k = str(e.get("slug") or ev_t).lower()
            mkts = [m for m in (e.get("markets") or []) if m.get("active") and not m.get("closed")]
            scored = []
            for idx, m in enumerate(mkts):
                _, _, ym, _ = _parse_market_tokens(m)
                scored.append((ym, idx, m))
            if len(scored) < 4:
                continue
            scored.sort(key=lambda x: x[0], reverse=True)
            # Top 2 modal buckets as YES; flanking buckets (0.08..0.55) as NO flank
            yes_picks = scored[:2]
            no_picks = [x for x in scored[2:] if 0.08 <= x[0] <= 0.55][:2]
            for _, _, m in yes_picks:
                px, depth, tok = _resolve_price_with_book(m, "YES", books, is_maker=True)
                if px is not None and 0.12 <= px <= 0.68:
                    if _open_leg(
                        strat, now_iso=now_iso, cid=str(m.get("conditionId") or ""),
                        token_id=tok, event_key=ev_k, event_title=ev_t,
                        bucket_label=_extract_market_label(ev_t, m), side="YES",
                        entry_price=px, target_usd=24.0, depth_usd=depth, is_maker=True,
                        reason_cn=f"最高温平移右翼：围绕峰值档挂 YES @ {px*100:.1f}¢",
                        end_date=str(m.get("endDate") or ""),
                    ):
                        opened += 1
            for _, _, m in no_picks:
                px, depth, tok = _resolve_price_with_book(m, "NO", books, is_maker=True)
                if px is not None and 0.40 <= px <= 0.88:
                    if _open_leg(
                        strat, now_iso=now_iso, cid=str(m.get("conditionId") or ""),
                        token_id=tok, event_key=ev_k, event_title=ev_t,
                        bucket_label=_extract_market_label(ev_t, m), side="NO",
                        entry_price=px, target_usd=22.0, depth_usd=depth, is_maker=True,
                        reason_cn=f"最高温平移左翼：对冲相邻高估档挂 NO @ {px*100:.1f}¢",
                        end_date=str(m.get("endDate") or ""),
                    ):
                        opened += 1
    return opened


def _enter_s03_weather_merge_mm(strat: dict, weather_evs: list, now_iso: str) -> int:
    cands = []
    toks = []
    for e in weather_evs[:40]:
        ev_t = str(e.get("title") or "")
        ev_tl = ev_t.lower()
        # Strict weather-only filter (blocks non-weather tagged events like Measles cases in U.S.)
        if not any(k in ev_tl for k in ("temperature", "snow", "rain", "weather", "hurricane", "precipitation", "sea ice")):
            continue
        ev_k = str(e.get("slug") or ev_t).lower()
        for m in (e.get("markets") or []):
            if not (m.get("active") and not m.get("closed")):
                continue
            liq = to_float(m.get("liquidityNum"), 0.0) or 0.0
            yt, nt, ym, _ = _parse_market_tokens(m)
            if 0.25 <= ym <= 0.75 and liq >= 150.0 and yt and nt:
                cands.append((liq, ev_k, ev_t, m, yt, nt))
                toks.extend([yt, nt])
    books = _fetch_book_batch(toks[:50])

    ranked = []
    for liq, ev_k, ev_t, m, yt, nt in cands:
        yb, _, ya, _ = books.get(yt, (None, 0.0, None, 0.0))
        nb, _, na, _ = books.get(nt, (None, 0.0, None, 0.0))
        if yb is None or nb is None:
            yb = _gamma_best_ask_bid(m, "YES")[1]
            nb = _gamma_best_ask_bid(m, "NO")[1]
        if yb is None or nb is None:
            continue
        # Passive bilateral maker quotes (slightly improving bid inside spread)
        y_q = round(yb + 0.005, 4) if (ya is not None and ya - yb >= 0.02) else round(yb, 4)
        n_q = round(nb + 0.005, 4) if (na is not None and na - nb >= 0.02) else round(nb, 4)
        pair_sum = y_q + n_q
        if 0.85 <= pair_sum <= 0.992:
            ranked.append((pair_sum, -liq, ev_k, ev_t, m, yt, nt, y_q, n_q))
    ranked.sort()

    opened = 0
    for pair_sum, _, ev_k, ev_t, m, yt, nt, y_q, n_q in ranked[:4]:
        cid = str(m.get("conditionId") or "")
        lbl = _extract_market_label(ev_t, m)
        ed = str(m.get("endDate") or "")
        spread_c = (1.0 - pair_sum) * 100.0
        # Exact equal-share pairing ($40 total pair budget) so YES & NO merge 1:1 with zero residual risk!
        sh_pair = round(40.0 / pair_sum, 2)
        y_usd = round(sh_pair * y_q, 2)
        n_usd = round(sh_pair * n_q, 2)
        ok_y = _open_leg(
            strat, now_iso=now_iso, cid=cid, token_id=yt, event_key=ev_k,
            event_title=ev_t, bucket_label=lbl, side="YES", entry_price=y_q,
            target_usd=y_usd, depth_usd=None, is_maker=True,
            reason_cn=f"等份MERGE做市(YES {sh_pair:.1f}份)：配对 {(pair_sum*100):.1f}¢，锁 +{spread_c:.1f}¢ 差价",
            end_date=ed,
        )
        ok_n = _open_leg(
            strat, now_iso=now_iso, cid=cid, token_id=nt, event_key=ev_k,
            event_title=ev_t, bucket_label=lbl, side="NO", entry_price=n_q,
            target_usd=n_usd, depth_usd=None, is_maker=True,
            reason_cn=f"等份MERGE做市(NO {sh_pair:.1f}份)：配对 {(pair_sum*100):.1f}¢，锁 +{spread_c:.1f}¢ 差价",
            end_date=ed,
        )
        opened += int(ok_y) + int(ok_n)
    return opened


def _enter_s04_negrisk_conversion(strat: dict, weather_evs: list, now_iso: str) -> int:
    opened = 0
    multi = [e for e in weather_evs if len([m for m in (e.get("markets") or []) if m.get("active") and not m.get("closed")]) >= 6]
    toks = []
    for e in multi[:6]:
        for m in (e.get("markets") or []):
            if m.get("active") and not m.get("closed"):
                _, nt, ym, _ = _parse_market_tokens(m)
                if 0.14 <= ym <= 0.65:
                    toks.append(nt)
    books = _fetch_book_batch(toks[:40])

    cities = 0
    for e in multi[:6]:
        if cities >= 3 or opened >= 9:
            break
        ev_t = str(e.get("title") or "")
        ev_k = str(e.get("slug") or ev_t).lower()
        mkts = [m for m in (e.get("markets") or []) if m.get("active") and not m.get("closed")]
        no_asks = []
        yes_asks = []
        for m in mkts:
            na, _ = _gamma_best_ask_bid(m, "NO")
            ya, _ = _gamma_best_ask_bid(m, "YES")
            if na is not None and ya is not None:
                no_asks.append(na)
                yes_asks.append(ya)
        n_b = len(no_asks)
        if n_b < 6:
            continue
        sum_no = sum(no_asks)
        # Mid-range NO candidates away from extreme dead tails
        cands = []
        for m in mkts:
            px, depth, tok = _resolve_price_with_book(m, "NO", books, is_maker=False)
            ya, _ = _gamma_best_ask_bid(m, "YES")
            if px is not None and 0.25 <= px <= 0.90 and ya is not None:
                # Synthetic conversion edge approximation
                conv_note = f"篮子N={n_b}档 NO和={sum_no:.2f}"
                cands.append((abs(px - 0.65), px, depth, str(m.get("conditionId") or ""), tok, _extract_market_label(ev_t, m), str(m.get("endDate") or ""), conv_note))
        cands.sort(key=lambda x: x[0])
        added_here = 0
        for _, px, depth, cid, tok, lbl, ed, conv_note in cands[:3]:
            if _open_leg(
                strat, now_iso=now_iso, cid=cid, token_id=tok, event_key=ev_k,
                event_title=ev_t, bucket_label=lbl, side="NO", entry_price=px,
                target_usd=25.0, depth_usd=depth, is_maker=False,
                reason_cn=f"NegRisk多档NO降本：{conv_note}，组合买中段 NO @ {px*100:.1f}¢",
                end_date=ed,
            ):
                opened += 1
                added_here += 1
        if added_here:
            cities += 1
    return opened


def _parse_ou_line(q: str) -> float | None:
    m = re.search(r"O/U\s+(\d+(?:\.\d+)?)", q or "", flags=re.IGNORECASE)
    return float(m.group(1)) if m else None


def _enter_s05_sports_ou_ladder(strat: dict, sports_evs: list, now_iso: str) -> int:
    opened = 0
    games_entered = 0
    cand_games = []
    toks = []
    for e in sports_evs:
        ev_t = str(e.get("title") or "")
        ev_k = str(e.get("slug") or ev_t).lower()
        ou_full = []
        ou_1h = []
        for m in (e.get("markets") or []):
            if not (m.get("active") and not m.get("closed")):
                continue
            q = str(m.get("question") or "")
            if "O/U" not in q.upper():
                continue
            line = _parse_ou_line(q)
            if line is None:
                continue
            yt, nt, ym, _ = _parse_market_tokens(m)
            if not (0.28 <= ym <= 0.72):
                continue
            item = (line, m, yt, nt, ym)
            if any(k in q.upper() for k in ("1Q", "2Q", "3Q", "4Q", "1P", "2P", "3P", "PLAYER", "POINTS", "ASSISTS", "REBOUNDS", "BLOCKS", "STEALS", "THREES", "MADE")):
                continue
            # Require genuine game total lines (NBA >= 160, NHL >= 4.0)
            is_nba = "nba" in ev_k
            is_nhl = "nhl" in ev_k
            if is_nba and line < 160.0 and "1H" not in q.upper():
                continue
            if is_nba and line < 80.0 and "1H" in q.upper():
                continue
            if is_nhl and line < 4.0:
                continue
            if "1H" in q.upper():
                ou_1h.append(item)
            else:
                ou_full.append(item)
        ladder = ou_full if len(ou_full) >= 3 else ou_1h
        if len(ladder) >= 3:
            ladder.sort(key=lambda x: x[0])
            # Deduplicate same line keeping highest liquidity
            uniq: dict[float, Any] = {}
            for it in ladder:
                prev = uniq.get(it[0])
                if prev is None or (to_float(it[1].get("liquidityNum"), 0) or 0) > (to_float(prev[1].get("liquidityNum"), 0) or 0):
                    uniq[it[0]] = it
            s_lad = sorted(uniq.values(), key=lambda x: x[0])
            if len(s_lad) >= 3:
                cand_games.append((len(s_lad), ev_k, ev_t, s_lad[:5]))
                for _, _, yt, nt, _ in s_lad[:5]:
                    toks.extend([yt, nt])

    books = _fetch_book_batch(toks[:40])
    cand_games.sort(key=lambda x: x[0], reverse=True)
    for _, ev_k, ev_t, s_lad in cand_games[:3]:
        if games_entered >= 2 or opened >= 9:
            break
        # Pick side with tighter average ask / balanced skew (YES=Over, NO=Under)
        mid_ym = s_lad[len(s_lad) // 2][4]
        chosen_side = "NO" if mid_ym >= 0.50 else "YES"
        dir_cn = "小分(Under)" if chosen_side == "NO" else "大分(Over)"
        leg_ok = 0
        for line, m, yt, nt, _ in s_lad[:5]:
            px, depth, tok = _resolve_price_with_book(m, chosen_side, books, is_maker=False)
            if px is not None and 0.28 <= px <= 0.72:
                if _open_leg(
                    strat, now_iso=now_iso, cid=str(m.get("conditionId") or ""),
                    token_id=tok, event_key=ev_k, event_title=ev_t,
                    bucket_label=f"O/U {line} {dir_cn}", side=chosen_side,
                    entry_price=px, target_usd=24.0, depth_usd=depth, is_maker=False,
                    reason_cn=f"体育5档渔网齐射：同场扫相邻盘口线 {line} {dir_cn} @ {px*100:.1f}¢（含5%体育费率曲线）",
                    end_date=str(m.get("endDate") or ""),
                ):
                    opened += 1
                    leg_ok += 1
        if leg_ok >= 2:
            games_entered += 1
    return opened


def _parse_strike(q: str) -> float | None:
    m = re.search(r"\$([0-9,]+(?:\.[0-9]+)?)", q or "")
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except Exception:
        return None


def _enter_s06_crypto_corridor(strat: dict, crypto_evs: list, spots: dict[str, float], now_iso: str) -> int:
    opened = 0
    price_evs = []
    toks = []
    for e in crypto_evs:
        t_low = (e.get("title") or "").lower()
        coin = "BTC" if "bitcoin" in t_low or "btc" in t_low else ("ETH" if "ethereum" in t_low or "eth" in t_low else "")
        if not coin or not any(k in t_low for k in ("price", "above", "hit", "reach", "dip")):
            continue
        spot = spots.get(coin)
        if not spot:
            continue
        up_cands = []
        dn_cands = []
        for m in (e.get("markets") or []):
            if not (m.get("active") and not m.get("closed")):
                continue
            q = str(m.get("question") or "")
            strike = _parse_strike(q)
            if strike is None:
                continue
            yt, nt, _, nm = _parse_market_tokens(m)
            if not (0.68 <= nm <= 0.95):
                continue
            ql = q.lower()
            is_upper = ("reach" in ql or "above" in ql or "high" in ql) and strike > spot * 1.035
            is_lower = ("dip" in ql or "below" in ql or "low" in ql) and strike < spot * 0.965
            if is_upper:
                up_cands.append((strike, m, nt))
                toks.append(nt)
            elif is_lower:
                dn_cands.append((strike, m, nt))
                toks.append(nt)
        if up_cands and dn_cands:
            up_cands.sort(key=lambda x: x[0])  # nearest upper first
            dn_cands.sort(key=lambda x: x[0], reverse=True)  # nearest lower first
            price_evs.append((str(e.get("slug") or t_low), str(e.get("title") or ""), coin, spot, up_cands[:2], dn_cands[:2]))

    books = _fetch_book_batch(toks[:32])
    for ev_k, ev_t, coin, spot, ups, dns in price_evs[:2]:
        for strike, m, nt in ups:
            px, depth, _ = _resolve_price_with_book(m, "NO", books, is_maker=False)
            if px is not None and 0.68 <= px <= 0.95:
                if _open_leg(
                    strat, now_iso=now_iso, cid=str(m.get("conditionId") or ""),
                    token_id=nt, event_key=ev_k, event_title=ev_t,
                    bucket_label=f"封顶不破 ${strike:,.0f} NO", side="NO",
                    entry_price=px, target_usd=30.0, depth_usd=depth, is_maker=False,
                    reason_cn=f"加密走廊上沿：{coin}现价${spot:,.0f}，做空冲高${strike:,.0f}幻想 @ {px*100:.1f}¢",
                    end_date=str(m.get("endDate") or ""),
                ):
                    opened += 1
        for strike, m, nt in dns:
            px, depth, _ = _resolve_price_with_book(m, "NO", books, is_maker=False)
            if px is not None and 0.68 <= px <= 0.95:
                if _open_leg(
                    strat, now_iso=now_iso, cid=str(m.get("conditionId") or ""),
                    token_id=nt, event_key=ev_k, event_title=ev_t,
                    bucket_label=f"兜底不跌 ${strike:,.0f} NO", side="NO",
                    entry_price=px, target_usd=30.0, depth_usd=depth, is_maker=False,
                    reason_cn=f"加密走廊下沿：{coin}现价${spot:,.0f}，做空暴跌${strike:,.0f}幻想 @ {px*100:.1f}¢",
                    end_date=str(m.get("endDate") or ""),
                ):
                    opened += 1
    return opened


def _enter_s07_macro_diversified_corridor(strat: dict, macro_evs: list, now_iso: str) -> int:
    opened = 0
    picks = []
    toks = []
    for e in macro_evs:
        ev_t = str(e.get("title") or "")
        ev_k = str(e.get("slug") or ev_t).lower()
        for m in (e.get("markets") or []):
            if not (m.get("active") and not m.get("closed")):
                continue
            liq = to_float(m.get("liquidityNum"), 0.0) or 0.0
            _, nt, _, nm = _parse_market_tokens(m)
            # Sweet spot: high probability NO corridor, strictly excluding >97.5c thin traps
            if 0.84 <= nm <= 0.965 and liq >= 400.0 and nt:
                picks.append((-liq, ev_k, ev_t, m, nt))
                toks.append(nt)
    books = _fetch_book_batch(toks[:30])
    picks.sort(key=lambda x: x[0])

    used_evs: dict[str, int] = {}
    for _, ev_k, ev_t, m, nt in picks:
        if opened >= 6:
            break
        cap_ev = 2 if ("spx" in ev_k or "s&p" in ev_t.lower()) else 1
        if used_evs.get(ev_k, 0) >= cap_ev:
            continue
        px, depth, _ = _resolve_price_with_book(m, "NO", books, is_maker=False)
        if px is not None and 0.84 <= px <= 0.965:
            if _open_leg(
                strat, now_iso=now_iso, cid=str(m.get("conditionId") or ""),
                token_id=nt, event_key=ev_k, event_title=ev_t,
                bucket_label=f"{_extract_market_label(ev_t, m)} NO", side="NO",
                entry_price=px, target_usd=35.0, depth_usd=depth, is_maker=False,
                reason_cn=f"跨资产分散走廊：拒碰>97.5¢陷阱，分散持有极端 NO @ {px*100:.1f}¢",
                end_date=str(m.get("endDate") or ""),
            ):
                opened += 1
                used_evs[ev_k] = used_evs.get(ev_k, 0) + 1
    return opened


def _enter_s08_confirmed_linked_sweep(strat: dict, all_evs: list, now_iso: str) -> int:
    opened = 0
    cand_groups = []
    toks = []
    for e in all_evs:
        mkts = [m for m in (e.get("markets") or []) if m.get("active") and not m.get("closed")]
        if len(mkts) < 2:
            continue
        anchors = []
        siblings = []
        for m in mkts:
            yt, nt, ym, nm = _parse_market_tokens(m)
            # Dominant side near confirmation (93c-98.5c)
            if 0.93 <= ym <= 0.985:
                anchors.append((m, "YES", yt, ym))
                toks.append(yt)
            elif 0.93 <= nm <= 0.985:
                anchors.append((m, "NO", nt, nm))
                toks.append(nt)
            elif 0.85 <= ym <= 0.93:
                siblings.append((m, "YES", yt, ym))
                toks.append(yt)
            elif 0.85 <= nm <= 0.93:
                siblings.append((m, "NO", nt, nm))
                toks.append(nt)
        if anchors and (len(anchors) + len(siblings) >= 2):
            ev_t = str(e.get("title") or "")
            ev_k = str(e.get("slug") or ev_t).lower()
            cand_groups.append((len(anchors) + len(siblings), ev_k, ev_t, anchors[:2], siblings[:2]))

    books = _fetch_book_batch(toks[:36])
    cand_groups.sort(key=lambda x: x[0], reverse=True)
    for _, ev_k, ev_t, anchors, siblings in cand_groups[:2]:
        if opened >= 6:
            break
        for m, side, tok, _ in (anchors + siblings)[:3]:
            px, depth, _ = _resolve_price_with_book(m, side, books, is_maker=False)
            if px is None or not (0.85 <= px <= 0.985):
                continue
            fee_pct = _fee_rate(strat.get("fee_cat", "macro"), is_maker=False) * px * (1.0 - px) * 100.0
            margin_pct = (1.0 - px) * 100.0 - fee_pct
            if margin_pct < 0.8:
                continue
            if _open_leg(
                strat, now_iso=now_iso, cid=str(m.get("conditionId") or ""),
                token_id=tok, event_key=ev_k, event_title=ev_t,
                bucket_label=f"{_extract_market_label(ev_t, m)} {side}", side=side,
                entry_price=px, target_usd=35.0, depth_usd=depth, is_maker=False,
                reason_cn=f"主盘+派生盘联动连扫：扣费后净贴水 +{margin_pct:.2f}% @ {px*100:.1f}¢",
                end_date=str(m.get("endDate") or ""),
            ):
                opened += 1
    return opened


def _enter_s09_negrisk_dust_short(strat: dict, multi_evs: list, now_iso: str) -> int:
    opened = 0
    cand_evs = []
    toks = []
    for e in multi_evs:
        tl_low = (e.get("title") or "").lower()
        sl_low = (e.get("slug") or "").lower()
        # Exclude cumulative threshold/price-ladder markets; target true mutually-exclusive NegRisk baskets
        if any(k in tl_low or k in sl_low for k in ("average rental", "above", "hit", "price-will", "default")):
            continue
        mkts = [m for m in (e.get("markets") or []) if m.get("active") and not m.get("closed")]
        if len(mkts) < 6:
            continue
        yes_sum = 0.0
        longshots = []
        for m in mkts:
            yt, nt, ym, nm = _parse_market_tokens(m)
            ya, yb = _gamma_best_ask_bid(m, "YES")
            if ya is not None:
                yes_sum += ya
            if yb is not None and 0.015 <= yb <= 0.085 and 0.91 <= nm <= 0.985:
                longshots.append((yb, m, nt))
                toks.append(nt)
        if yes_sum > 1.015 and len(longshots) >= 2:
            longshots.sort(key=lambda x: x[0], reverse=True)
            cand_evs.append((yes_sum, str(e.get("slug") or ""), str(e.get("title") or ""), longshots[:4]))

    books = _fetch_book_batch(toks[:36])
    cand_evs.sort(key=lambda x: x[0], reverse=True)
    for yes_sum, ev_k, ev_t, shots in cand_evs[:2]:
        if opened >= 8:
            break
        for yb, m, nt in shots:
            px, depth, _ = _resolve_price_with_book(m, "NO", books, is_maker=True)
            if px is not None and 0.91 <= px <= 0.985:
                if _open_leg(
                    strat, now_iso=now_iso, cid=str(m.get("conditionId") or ""),
                    token_id=nt, event_key=ev_k, event_title=ev_t,
                    bucket_label=f"{_extract_market_label(ev_t, m)} NO", side="NO",
                    entry_price=px, target_usd=25.0, depth_usd=depth, is_maker=True,
                    reason_cn=f"NegRisk超额溢价(YES和={yes_sum:.2f})：做空散户{yb*100:.1f}¢冷门彩票",
                    end_date=str(m.get("endDate") or ""),
                ):
                    opened += 1
    return opened


def _enter_s10_niche_cross_month(strat: dict, b3: dict, niche_evs: list, now_iso: str) -> int:
    opened = 0
    # 1. Reuse B3 Ornn GPU Asian-option quant signals if available
    for sig in (b3.get("quant_signals") or [])[:3]:
        ask = to_float(sig.get("clob_ask") or sig.get("ask"))
        side = str(sig.get("side") or "").upper()
        if ask is None or not (0.15 <= ask <= 0.82) or side not in ("YES", "NO"):
            continue
        ev_t = str(sig.get("event_title") or "")
        if _open_leg(
            strat, now_iso=now_iso, cid=str(sig.get("condition_id") or sig.get("market_id") or ""),
            token_id=str(sig.get("token_id") or ""), event_key=ev_t.lower(),
            event_title=ev_t, bucket_label=str(sig.get("label") or ""), side=side,
            entry_price=ask, target_usd=30.0, depth_usd=to_float(sig.get("clob_depth_usd")),
            is_maker=True,
            reason_cn=f"冷门算力租金量化：亚式期权模型优势 +{float(sig.get('net_edge_pct') or 0):.1f}%",
        ):
            opened += 1

    # 2. Scan H100/B300 GPU rental, Elon tweet count, AI model leaderboards for paired mid-range legs
    targets = []
    toks = []
    for e in niche_evs:
        sl = (e.get("slug") or "").lower()
        tl = (e.get("title") or "").lower()
        if not any(k in sl or k in tl for k in ("h100", "b300", "rental", "elon-musk", "tweets", "best-ai", "ai-model", "default")):
            continue
        mids = []
        for m in (e.get("markets") or []):
            if not (m.get("active") and not m.get("closed")):
                continue
            yt, nt, ym, nm = _parse_market_tokens(m)
            if 0.18 <= ym <= 0.78:
                mids.append((abs(ym - 0.45), m, "YES", yt))
                toks.append(yt)
            elif 0.22 <= nm <= 0.78:
                mids.append((abs(nm - 0.55), m, "NO", nt))
                toks.append(nt)
        if len(mids) >= 2:
            mids.sort(key=lambda x: x[0])
            targets.append((sl, str(e.get("title") or ""), mids[:3]))

    books = _fetch_book_batch(toks[:30])
    for ev_k, ev_t, mids in targets[:3]:
        if opened >= 8:
            break
        for _, m, side, tok in mids[:2]:
            px, depth, _ = _resolve_price_with_book(m, side, books, is_maker=True)
            if px is not None and 0.18 <= px <= 0.78:
                if _open_leg(
                    strat, now_iso=now_iso, cid=str(m.get("conditionId") or ""),
                    token_id=tok, event_key=ev_k, event_title=ev_t,
                    bucket_label=f"{_extract_market_label(ev_t, m)} {side}", side=side,
                    entry_price=px, target_usd=28.0, depth_usd=depth, is_maker=True,
                    reason_cn=f"冷门赛道跨档/跨月布阵：低竞争细分盘口中段 {side} @ {px*100:.1f}¢",
                    end_date=str(m.get("endDate") or ""),
                ):
                    opened += 1
    return opened


# ---------------------------------------------------------------------------
# Public Entrypoint & Report Generation
# ---------------------------------------------------------------------------

def _strategy_summary(s: dict[str, Any]) -> dict[str, Any]:
    open_pos = [p for p in s["positions"] if p.get("status") == "OPEN"]
    deployed = round(sum(float(p.get("cost_usd") or 0.0) for p in open_pos), 2)
    open_mtm = round(sum(float(p.get("shares") or 0.0) * float(p.get("current_price") or p.get("entry_price") or 0.0) for p in open_pos), 2)
    equity = round(float(s["cash_usd"]) + open_mtm, 2)
    total_pnl = round(equity - float(s["initial_bankroll"]), 2)
    ret_pct = round(total_pnl / max(1.0, float(s["initial_bankroll"])) * 100.0, 2)
    return {
        "id": s["id"],
        "name_cn": s["name_cn"],
        "prototype": s["prototype"],
        "formation": s["formation"],
        "sector": s["sector"],
        "logic_cn": s["logic_cn"],
        "initial_bankroll": s["initial_bankroll"],
        "cash_usd": round(float(s["cash_usd"]), 2),
        "deployed_usd": deployed,
        "equity_usd": equity,
        "total_pnl_usd": total_pnl,
        "ret_pct": ret_pct,
        "realized_pnl_usd": round(float(s["realized_pnl_usd"]), 2),
        "unrealized_pnl_usd": round(float(s["unrealized_pnl_usd"]), 2),
        "fees_paid_usd": round(float(s["fees_paid_usd"]), 2),
        "won_count": int(s["won_count"]),
        "lost_count": int(s["lost_count"]),
        "merged_count": int(s["merged_count"]),
        "exited_count": int(s["exited_count"]),
        "open_legs": len(open_pos),
        "total_legs": len(s["positions"]),
        "events_count": len({p.get("event_key") for p in open_pos}),
    }


def _write_markdown_report(state: dict[str, Any], rankings: list[dict[str, Any]], total_eq: float, total_pnl: float) -> None:
    lines = [
        "# 十大跨板块多腿阵法竞技场（`v6_arena`）",
        "",
        f"> **更新时间**：`{state['updated_at']}` | **累计轮次**：`{state['cycle_count']}` | **启动时间**：`{state['started_at']}`",
        f"> **总初始资金**：`$10,000.00`（10 策略各 `$1,000`） | **当前总净值**：**`${total_eq:,.2f}`**（**`{total_pnl:+,.2f}` / `{total_pnl/100:+.2f}%`**）",
        "> **费率口径**：严格按 Polymarket `2026-11-20` 新规扣费（体育/选举 `0.05×p(1-p)`，天气/加密/宏观/科技 `0.01×p(1-p)`，被动 Maker `0` 费用）",
        "",
        "---",
        "",
        "## 一、十大阵法实时排行榜",
        "",
        "| 排名 | 策略 | 阵法 | 板块 | 当前净值 | 总盈亏 (收益率) | 已实现 / 浮盈 | 累计手续费 | 胜/负/合/盈 | 在持腿 (事件) |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for idx, r in enumerate(rankings, 1):
        lines.append(
            f"| `#{idx}` | **`{r['id']} {r['name_cn']}`**<br/>*原型：{r['prototype']}* | `{r['formation']}` | {r['sector']} | "
            f"**`${r['equity_usd']:,.2f}`** | **`{r['total_pnl_usd']:+,.2f}`** (`{r['ret_pct']:+.2f}%`) | "
            f"`{r['realized_pnl_usd']:+.2f}` / `{r['unrealized_pnl_usd']:+.2f}` | `${r['fees_paid_usd']:.2f}` | "
            f"`{r['won_count']}/{r['lost_count']}/{r['merged_count']}/{r['exited_count']}` | `{r['open_legs']}` (`{r['events_count']}`) |"
        )
    lines.extend([
        "",
        "---",
        "",
        "## 二、各策略底层多腿逻辑速查",
        "",
    ])
    for r in rankings:
        lines.append(f"- **`{r['id']} {r['name_cn']}`**（{r['formation']} · {r['prototype']}）：{r['logic_cn']}")

    recent_logs = list(reversed(state.get("action_log") or []))[:25]
    lines.extend([
        "",
        "---",
        "",
        "## 三、最近 25 笔逐笔实操审计流水（买 / MERGE 合体 / 卖 / 结算）",
        "",
        "| 时间 (UTC) | 策略 | 动作 | 事件 & 档位 | 方向 | 份额 | 成交价 | 现金流 ($) | 手续费 | 盈亏 ($) | 说明 |",
        "| :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ])
    for ev in recent_logs:
        pnl_s = f"{ev['pnl_usd']:+.2f}" if ev.get("pnl_usd") is not None else "—"
        lines.append(
            f"| `{str(ev.get('ts',''))[:16]}` | `{ev.get('sid')}` | `{ev.get('action')}` | "
            f"{str(ev.get('event_title',''))[:30]} [{str(ev.get('bucket_label',''))[:16]}] | `{ev.get('side')}` | "
            f"`{ev.get('shares',0):.2f}` | `{ev.get('price',0)*100:.1f}¢` | `{ev.get('amount_usd',0):+.2f}` | "
            f"`${ev.get('fee_usd',0):.2f}` | `{pnl_s}` | {ev.get('detail_cn','')} |"
        )
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_v6_arena_cycle(
    b1: dict[str, Any] | None = None,
    b1_low: dict[str, Any] | None = None,
    b3: dict[str, Any] | None = None,
    now_utc: dt.datetime | None = None,
    auto_trade: bool = True,
) -> dict[str, Any]:
    t0 = time.time()
    now_utc = now_utc or dt.datetime.now(dt.timezone.utc)
    now_iso = now_utc.isoformat()
    b1 = b1 or {}
    b1_low = b1_low or {}
    b3 = b3 or {}

    state = _load_state(now_iso)
    _ensure_action_log_backfilled(state)
    # Track newly opened legs across all S01-S10 so every single buy gets an exact action_log row
    pre_leg_ids = {p["leg_id"] for s in state["strategies"].values() for p in s["positions"] if p.get("leg_id")}
    settle_stats = _settle_and_mark_positions(state, now_iso)

    opened_counts: dict[str, int] = {}
    if auto_trade:
        # Parallel fetch active Gamma market catalogs across sectors (weather uses 50x2 to capture lowest-temp events)
        tag_map = {
            "weather": (50, 2),
            "nba": (10, 1),
            "nhl": (8, 1),
            "crypto": (20, 1),
            "finance": (15, 1),
            "economics": (15, 1),
            "politics": (15, 1),
            "tech": (15, 1),
        }
        evs: dict[str, list[dict[str, Any]]] = {}
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = {ex.submit(_fetch_tag_safe, tag, lim, pgs): tag for tag, (lim, pgs) in tag_map.items()}
            for fut in as_completed(futs):
                evs[futs[fut]] = fut.result()
        spots = _get_crypto_spots()
        sports_evs = evs.get("nba", []) + evs.get("nhl", [])
        macro_evs = evs.get("finance", []) + evs.get("economics", []) + evs.get("politics", [])
        all_evs = macro_evs + evs.get("tech", []) + evs.get("crypto", [])
        niche_evs = evs.get("finance", []) + evs.get("tech", []) + evs.get("politics", [])

        st = state["strategies"]
        opened_counts["S01"] = _enter_s01_low_temp(st["S01"], b1_low, evs.get("weather", []), now_iso)
        opened_counts["S02"] = _enter_s02_high_temp_shift(st["S02"], b1, evs.get("weather", []), now_iso)
        opened_counts["S03"] = _enter_s03_weather_merge_mm(st["S03"], evs.get("weather", []), now_iso)
        opened_counts["S04"] = _enter_s04_negrisk_conversion(st["S04"], evs.get("weather", []), now_iso)
        opened_counts["S05"] = _enter_s05_sports_ou_ladder(st["S05"], sports_evs, now_iso)
        opened_counts["S06"] = _enter_s06_crypto_corridor(st["S06"], evs.get("crypto", []), spots, now_iso)
        opened_counts["S07"] = _enter_s07_macro_diversified_corridor(st["S07"], macro_evs, now_iso)
        opened_counts["S08"] = _enter_s08_confirmed_linked_sweep(st["S08"], all_evs, now_iso)
        opened_counts["S09"] = _enter_s09_negrisk_dust_short(st["S09"], all_evs, now_iso)
        opened_counts["S10"] = _enter_s10_niche_cross_month(st["S10"], b3, niche_evs, now_iso)

        # Emit broker-style BUY audit log entries for all newly opened legs this cycle
        for sid, s in st.items():
            for p in s["positions"]:
                if p.get("leg_id") not in pre_leg_ids and p.get("opened_at") == now_iso:
                    _log_action(
                        state, ts=now_iso, sid=sid,
                        action="BUY_MAKER" if p.get("is_maker") else "BUY_TAKER",
                        event_title=p.get("event_title") or "",
                        bucket_label=p.get("bucket_label") or "",
                        side=p.get("side") or "",
                        shares=float(p.get("shares") or 0.0),
                        price=float(p.get("entry_price") or 0.0),
                        amount_usd=-float(p.get("cost_usd") or 0.0),
                        fee_usd=float(p.get("fee_usd") or 0.0),
                        pnl_usd=None,
                        cash_after=None,
                        detail_cn=p.get("reason_cn") or "",
                    )

    state["updated_at"] = now_iso
    state["cycle_count"] = int(state.get("cycle_count", 0)) + 1

    # Recompute summaries after new entries
    rankings = [_strategy_summary(state["strategies"][spec["id"]]) for spec in STRATEGY_SPECS]
    rankings.sort(key=lambda r: r["equity_usd"], reverse=True)
    total_init = INITIAL_BANKROLL * len(STRATEGY_SPECS)
    total_equity = round(sum(r["equity_usd"] for r in rankings), 2)
    total_pnl = round(total_equity - total_init, 2)
    total_open_legs = sum(r["open_legs"] for r in rankings)
    total_fees = round(sum(r["fees_paid_usd"] for r in rankings), 2)

    curve = _load_json(CURVE_PATH, [])
    if not isinstance(curve, list):
        curve = []
    curve.append({
        "t": now_iso,
        "total_equity": total_equity,
        "by_strategy": {r["id"]: {"eq": r["equity_usd"], "ret": r["ret_pct"], "open": r["open_legs"]} for r in rankings},
    })
    curve = curve[-MAX_CURVE_POINTS:]

    _atomic_write_json(STATE_PATH, state)
    _atomic_write_json(CURVE_PATH, curve)
    _write_markdown_report(state, rankings, total_equity, total_pnl)

    # Compact recent positions payload for web dashboard (all open + last 60 closed)
    all_positions: list[dict[str, Any]] = []
    for spec in STRATEGY_SPECS:
        sid = spec["id"]
        sname = spec["name_cn"]
        for p in state["strategies"][sid]["positions"]:
            all_positions.append({
                "strategy_id": sid,
                "strategy_name": sname,
                "formation": spec["formation"],
                **p,
            })
    open_p = [p for p in all_positions if p.get("status") == "OPEN"]
    closed_p = sorted([p for p in all_positions if p.get("status") != "OPEN"], key=lambda x: x.get("closed_at") or "", reverse=True)[:80]
    display_positions = sorted(open_p, key=lambda x: x.get("opened_at") or "", reverse=True) + closed_p

    elapsed = round(time.time() - t0, 1)
    print(
        f"[Arena-v6] Cycle #{state['cycle_count']} done in {elapsed}s | "
        f"Total=${total_equity:,.2f} ({total_pnl:+.2f}) | OpenLegs={total_open_legs} | "
        f"New={sum(opened_counts.values())} {opened_counts} | "
        f"Settled={settle_stats['settled']} Merged={settle_stats['merged']} TP={settle_stats['exited']}",
        flush=True,
    )

    return {
        "updated_at": now_iso,
        "started_at": state["started_at"],
        "cycle_count": state["cycle_count"],
        "initial_bankroll_total": total_init,
        "total_equity_usd": total_equity,
        "total_pnl_usd": total_pnl,
        "total_ret_pct": round(total_pnl / total_init * 100.0, 2),
        "total_open_legs": total_open_legs,
        "total_fees_usd": total_fees,
        "settle_stats": settle_stats,
        "opened_now": opened_counts,
        "leader": rankings[0] if rankings else None,
        "rankings": rankings,
        "equity_curve": curve,
        "positions": display_positions,
        "action_log": list(reversed(state.get("action_log") or []))[:300],
    }


if __name__ == "__main__":
    run_v6_arena_cycle(auto_trade=True)
