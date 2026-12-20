"""Cloud PnL Reporter: generates PNL_REPORT.md (v3 + v3 vs v4 PK), PNL_REPORT_V4.md, daily JSONs & CSVs."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
from pathlib import Path
from typing import Any

from paper_ledger import INITIAL_BANKROLL_USD

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
V4_DIR = DATA_DIR / "v4"
V5_DIR = DATA_DIR / "v5"
DOCS_DATA_DIR = BASE_DIR / "docs" / "data"
PNL_MD_PATH = BASE_DIR / "PNL_REPORT.md"
PNL_V4_MD_PATH = BASE_DIR / "PNL_REPORT_V4.md"
PNL_V5_MD_PATH = BASE_DIR / "PNL_REPORT_V5.md"
DAILY_PNL_PATH = DATA_DIR / "daily_pnl.json"
V4_DAILY_PNL_PATH = V4_DIR / "daily_pnl.json"
V5_DAILY_PNL_PATH = V5_DIR / "daily_pnl.json"
TRADES_CSV_PATH = DOCS_DATA_DIR / "trades.csv"
TRADES_V4_CSV_PATH = DOCS_DATA_DIR / "trades_v4.csv"
TRADES_V5_CSV_PATH = DOCS_DATA_DIR / "trades_v5.csv"

TZ_CN = dt.timezone(dt.timedelta(hours=8))
PAGES_URL = "https://bianfu69-cell.github.io/yuce/"


def _to_cn_dt(iso: str | None) -> dt.datetime | None:
    if not iso:
        return None
    try:
        parsed = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(TZ_CN)
    except ValueError:
        return None


def _fmt_cn(iso: str | None) -> str:
    d = _to_cn_dt(iso)
    return d.strftime("%Y-%m-%d %H:%M") if d else "-"


def _signed(v: float) -> str:
    return f"+${v:.2f}" if v > 0 else (f"-${abs(v):.2f}" if v < 0 else "$0.00")


def _signed_pct(v: float) -> str:
    return f"+{v:.2f}%" if v > 0 else f"{v:.2f}%"


def _compute_brier_stats(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute Brier Score & Brier Skill Score vs market entry ask on binary resolved/near-settled trades."""
    m_sq: list[float] = []
    mkt_sq: list[float] = []
    for t in trades:
        meta = t.get("meta") or {}
        exit_r = str(meta.get("exit_reason") or "")
        # Exclude early synthetic locks / 95c TP from binary outcome distortion
        if exit_r.startswith("SYNTHETIC_LOCK_") or exit_r.startswith("TAKE_PROFIT_"):
            continue
        st = t.get("status")
        mp = float(t.get("mark_price") or 0.0)
        if st == "WON" or (st == "OPEN" and mp >= 0.98):
            y = 1.0
        elif st == "LOST" or (st == "OPEN" and mp <= 0.02):
            y = 0.0
        else:
            continue
        p_pred = meta.get("p_pred")
        if p_pred is None:
            p_pred = meta.get("p_blend")
        if p_pred is None:
            p_pred = meta.get("cal_prob")
        if p_pred is None:
            continue
        ask = float(t.get("entry_ask") or 0.0)
        if ask <= 0.0:
            continue
        m_sq.append((float(p_pred) - y) ** 2)
        mkt_sq.append((ask - y) ** 2)

    if not m_sq:
        return {"count": 0, "model_brier": None, "market_brier": None, "brier_skill_pct": None}
    mb = sum(m_sq) / len(m_sq)
    kb = sum(mkt_sq) / len(mkt_sq)
    bss = round((1.0 - (mb / kb)) * 100.0, 1) if kb > 0 else None
    return {
        "count": len(m_sq),
        "model_brier": round(mb, 4),
        "market_brier": round(kb, 4),
        "brier_skill_pct": bss,
    }


def _compute_b1_attribution(trades: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Compute B1 decided-trade attribution by Grade (A+/A) and Side (NO/YES)."""
    decided: list[tuple[str, dict[str, Any], float]] = []
    for t in trades:
        if not str(t.get("strategy", "")).startswith("B1_"):
            continue
        # Exclude legacy Lowest-temperature bug trade from strategy-rule attribution
        if "lowest temperature" in str(t.get("title") or "").lower():
            continue
        st = t.get("status")
        mp = float(t.get("mark_price") or 0.0)
        if st == "WON" or (st == "OPEN" and mp >= 0.98):
            res = "WIN"
        elif st == "LOST" or (st == "OPEN" and mp <= 0.02):
            res = "LOSS"
        else:
            continue
        pnl = float(t.get("pnl_usd") or 0.0) if st != "OPEN" else float(t.get("unrealized_pnl_usd") or 0.0)
        decided.append((res, t, pnl))

    def _agg(pred) -> dict[str, Any]:
        sub = [(r, p) for r, t, p in decided if pred(t)]
        w = sum(1 for r, _ in sub if r == "WIN")
        l = sum(1 for r, _ in sub if r == "LOSS")
        wr = round((w / (w + l)) * 100.0, 1) if (w + l) > 0 else None
        return {"won": w, "lost": l, "win_rate_pct": wr, "pnl_usd": round(sum(p for _, p in sub), 2)}

    return {
        "grade_aplus": _agg(lambda t: (t.get("meta") or {}).get("grade") == "A+"),
        "grade_a": _agg(lambda t: (t.get("meta") or {}).get("grade") == "A"),
        "side_no": _agg(lambda t: str(t.get("side") or "").upper() == "NO"),
        "side_yes": _agg(lambda t: str(t.get("side") or "").upper() == "YES"),
    }


def compute_pnl_analytics(
    paper: dict[str, Any],
    mm_sim: dict[str, Any],
    equity_curve: list[dict[str, Any]],
    runs: list[dict[str, Any]],
    ledger_path: Path | None = None,
    include_a4: bool = True,
) -> dict[str, Any]:
    """Compute comprehensive portfolio PnL stats, drawdown, profit factor, attribution, and daily breakdown (UTC+8)."""
    trades = list(reversed(paper.get("trades") or []))
    target_ledger = ledger_path or (DATA_DIR / "paper_trades.jsonl")
    if target_ledger.exists():
        all_trades = []
        for line in target_ledger.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    all_trades.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        if all_trades:
            trades = all_trades

    mm_real = float(mm_sim.get("realized_pnl_usd") or 0.0) if include_a4 else 0.0
    mm_unreal = float(mm_sim.get("unrealized_pnl_usd") or 0.0) if include_a4 else 0.0
    mm_total = round(mm_real + mm_unreal, 2)

    dir_real = float(paper.get("realized_pnl_usd") or 0.0)
    dir_unreal = float(paper.get("unrealized_pnl_usd") or 0.0)
    total_realized = round(dir_real + mm_real, 2)
    total_unrealized = round(dir_unreal + mm_unreal, 2)
    total_pnl = round(total_realized + total_unrealized, 2)
    total_equity = round(INITIAL_BANKROLL_USD + total_pnl, 2)
    total_return_pct = round((total_pnl / INITIAL_BANKROLL_USD) * 100.0, 2)

    peak = INITIAL_BANKROLL_USD
    max_dd_pct = 0.0
    max_dd_usd = 0.0
    for pt in equity_curve:
        eq = float(pt.get("total_equity") or INITIAL_BANKROLL_USD)
        if eq > peak:
            peak = eq
        dd_usd = peak - eq
        dd_pct = (dd_usd / peak) * 100.0 if peak > 0 else 0.0
        if dd_pct > max_dd_pct:
            max_dd_pct = dd_pct
            max_dd_usd = dd_usd
    if total_equity > peak:
        peak = total_equity

    wins = [float(t.get("pnl_usd") or 0.0) for t in trades if t.get("status") == "WON"]
    losses = [abs(float(t.get("pnl_usd") or 0.0)) for t in trades if t.get("status") == "LOST"]
    open_trades = [t for t in trades if t.get("status") == "OPEN"]
    near_won = [t for t in open_trades if float(t.get("mark_price") or 0.0) >= 0.98]
    near_lost = [t for t in open_trades if float(t.get("mark_price") or 1.0) <= 0.02]
    tp_trades = sum(1 for t in trades if str((t.get("meta") or {}).get("exit_reason") or "").startswith("TAKE_PROFIT_"))
    lock_trades = sum(1 for t in trades if str((t.get("meta") or {}).get("exit_reason") or "").startswith("SYNTHETIC_LOCK_"))

    gross_win = sum(wins)
    gross_loss = sum(losses)
    profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_win > 0 else None)
    avg_win = round(gross_win / len(wins), 2) if wins else 0.0
    avg_loss = round(-gross_loss / len(losses), 2) if losses else 0.0
    closed_cnt = len(wins) + len(losses)
    win_rate = round((len(wins) / closed_cnt) * 100.0, 1) if closed_cnt > 0 else None

    eff_wins = len(wins) + len(near_won)
    eff_losses = len(losses) + len(near_lost)
    eff_total = eff_wins + eff_losses
    eff_win_rate = round((eff_wins / eff_total) * 100.0, 1) if eff_total > 0 else None

    # Daily PnL Breakdown (UTC+8 Beijing Time)
    by_day: dict[str, dict[str, Any]] = {}
    for pt in equity_curve:
        d = _to_cn_dt(pt.get("t"))
        if not d:
            continue
        day_str = d.strftime("%Y-%m-%d")
        eq = float(pt.get("total_equity") or INITIAL_BANKROLL_USD)
        row = by_day.setdefault(
            day_str,
            {
                "date": day_str,
                "start_equity": eq,
                "end_equity": eq,
                "high_equity": eq,
                "low_equity": eq,
                "runs": 0,
                "trades_opened": 0,
                "trades_won": 0,
                "trades_lost": 0,
                "b1_pnl": 0.0,
                "b3_pnl": 0.0,
                "a4_pnl": 0.0,
            },
        )
        row["end_equity"] = eq
        row["high_equity"] = max(row["high_equity"], eq)
        row["low_equity"] = min(row["low_equity"], eq)
        row["runs"] += 1
        row["b1_pnl"] = float(pt.get("b1_pnl") or 0.0)
        row["b3_pnl"] = float(pt.get("b3_pnl") or 0.0)
        row["a4_pnl"] = float(pt.get("a4_pnl") or 0.0)

    for t in trades:
        od = _to_cn_dt(t.get("opened_at"))
        if od:
            dk = od.strftime("%Y-%m-%d")
            if dk in by_day:
                by_day[dk]["trades_opened"] += 1
        sd = _to_cn_dt(t.get("settled_at"))
        if sd:
            sk = sd.strftime("%Y-%m-%d")
            if sk in by_day:
                if t.get("status") == "WON":
                    by_day[sk]["trades_won"] += 1
                elif t.get("status") == "LOST":
                    by_day[sk]["trades_lost"] += 1

    daily_list: list[dict[str, Any]] = []
    prev_close = INITIAL_BANKROLL_USD
    for day_str in sorted(by_day.keys()):
        row = by_day[day_str]
        open_eq = prev_close
        close_eq = round(row["end_equity"], 2)
        day_pnl = round(close_eq - open_eq, 2)
        day_ret = round((day_pnl / open_eq) * 100.0, 2) if open_eq > 0 else 0.0
        row["open_equity"] = round(open_eq, 2)
        row["close_equity"] = close_eq
        row["day_pnl_usd"] = day_pnl
        row["day_return_pct"] = day_ret
        row["high_equity"] = round(row["high_equity"], 2)
        row["low_equity"] = round(row["low_equity"], 2)
        daily_list.append(row)
        prev_close = close_eq

    strategy_rows: list[dict[str, Any]] = []
    for strat_key, agg in sorted((paper.get("by_strategy") or {}).items()):
        w_cnt = int(agg.get("won") or 0)
        l_cnt = int(agg.get("lost") or 0)
        wr = round((w_cnt / (w_cnt + l_cnt)) * 100.0, 1) if (w_cnt + l_cnt) > 0 else None
        r_p = round(float(agg.get("realized_pnl") or 0.0), 2)
        u_p = round(float(agg.get("unrealized_pnl") or 0.0), 2)
        strategy_rows.append(
            {
                "strategy": strat_key,
                "open": int(agg.get("open") or 0),
                "won": w_cnt,
                "lost": l_cnt,
                "win_rate_pct": wr,
                "realized_pnl": r_p,
                "unrealized_pnl": u_p,
                "total_pnl": round(r_p + u_p, 2),
            }
        )
    if include_a4:
        strategy_rows.append(
            {
                "strategy": "A4_MM_SIM",
                "open": len(mm_sim.get("active_slots") or {}),
                "won": int(mm_sim.get("total_fills") or 0),
                "lost": int(mm_sim.get("kill_saves") or 0),
                "win_rate_pct": None,
                "realized_pnl": round(mm_real, 2),
                "unrealized_pnl": round(mm_unreal, 2),
                "total_pnl": mm_total,
            }
        )

    return {
        "updated_at_cn": dt.datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M:%S (UTC+8)"),
        "initial_bankroll_usd": INITIAL_BANKROLL_USD,
        "total_equity_usd": total_equity,
        "total_pnl_usd": total_pnl,
        "total_return_pct": total_return_pct,
        "realized_pnl_usd": total_realized,
        "unrealized_pnl_usd": total_unrealized,
        "peak_equity_usd": round(peak, 2),
        "max_drawdown_usd": round(max_dd_usd, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "total_trades": len(trades),
        "open_trades": len(open_trades),
        "won_trades": len(wins),
        "lost_trades": len(losses),
        "near_settled_won": len(near_won),
        "near_settled_lost": len(near_lost),
        "tp_trades": tp_trades,
        "lock_trades": lock_trades,
        "brier": _compute_brier_stats(trades),
        "win_rate_pct": win_rate,
        "effective_win_rate_pct": eff_win_rate,
        "avg_win_usd": avg_win,
        "avg_loss_usd": avg_loss,
        "profit_factor": profit_factor,
        "total_cloud_runs": len(runs),
        "attribution": _compute_b1_attribution(trades),
        "strategy_rows": strategy_rows,
        "daily_pnl": list(reversed(daily_list)),
        "all_trades": list(reversed(trades)),
    }


def _write_trades_csv(path: Path, trades: list[dict[str, Any]]) -> None:
    DOCS_DATA_DIR.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["开仓时间(UTC+8)", "结算时间(UTC+8)", "策略", "市场标的", "方向", "买入价", "最新价/结算价", "仓位($)", "股数", "状态", "退出方式", "盈亏($)"])
    for t in trades:
        pnl = t.get("pnl_usd") if t.get("status") != "OPEN" else t.get("unrealized_pnl_usd")
        exit_reason = str((t.get("meta") or {}).get("exit_reason") or "")
        writer.writerow(
            [
                _fmt_cn(t.get("opened_at")),
                _fmt_cn(t.get("settled_at")),
                t.get("strategy", ""),
                t.get("title", ""),
                t.get("side", ""),
                t.get("entry_ask", ""),
                t.get("mark_price", ""),
                t.get("size_usd", ""),
                t.get("shares", ""),
                t.get("status", ""),
                exit_reason,
                pnl if pnl is not None else 0.0,
            ]
        )
    path.write_bytes(b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8"))


def _format_trade_status(t: dict[str, Any]) -> str:
    st = t.get("status")
    mp = float(t.get("mark_price") or 0.0)
    exit_r = str((t.get("meta") or {}).get("exit_reason") or "")
    if st == "WON" and exit_r.startswith("SYNTHETIC_LOCK_"):
        return f"🔒 跨时锁利({exit_r.replace('SYNTHETIC_LOCK_', '')})"
    if st == "WON" and exit_r.startswith("TAKE_PROFIT_"):
        return f"自动止盈({exit_r.replace('TAKE_PROFIT_', '')})"
    if st == "WON":
        return "已结算·胜"
    if st == "LOST":
        return "已结算·负"
    if mp >= 0.98:
        return "锁胜待结算"
    if mp <= 0.02:
        return "锁负待结算"
    return "持仓中"


def _attribution_md_lines(attr: dict[str, dict[str, Any]]) -> list[str]:
    def _row(label: str, item: dict[str, Any]) -> str:
        wr = f"{item['win_rate_pct']}%" if item.get("win_rate_pct") is not None else "-"
        return f"| {label} | {item['won']} 胜 / {item['lost']} 负 | {wr} | **{_signed(item['pnl_usd'])}** |"

    return [
        "### B1 归因拆解（不含早期最低温误单）",
        "",
        "| 维度 | 准结算胜负 | 胜率 | 盈亏 |",
        "| :--- | :---: | :---: | :---: |",
        _row("`A+`（双源共振 / 实测锁定）", attr["grade_aplus"]),
        _row("`A`（单源预测）", attr["grade_a"]),
        _row("方向 `NO`", attr["side_no"]),
        _row("方向 `YES`", attr["side_yes"]),
        "",
    ]


def write_v4_pnl_artifacts(
    v4_res: dict[str, Any],
    v3_stats: dict[str, Any] | None,
    runs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Write data/v4/daily_pnl.json, docs/data/trades_v4.csv, and PNL_REPORT_V4.md."""
    v4_stats = compute_pnl_analytics(
        paper=v4_res["paper"],
        mm_sim={},
        equity_curve=v4_res["equity_curve"],
        runs=runs,
        ledger_path=V4_DIR / "paper_trades.jsonl",
        include_a4=False,
    )

    V4_DIR.mkdir(parents=True, exist_ok=True)
    V4_DAILY_PNL_PATH.write_text(
        json.dumps(
            {
                "updated_at_cn": v4_stats["updated_at_cn"],
                "meta": v4_res.get("meta") or {},
                "summary": {k: v for k, v in v4_stats.items() if k not in ("daily_pnl", "all_trades")},
                "daily_pnl": v4_stats["daily_pnl"],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    _write_trades_csv(TRADES_V4_CSV_PATH, v4_stats["all_trades"])

    s = v4_res.get("summary") or {}
    meta = v4_res.get("meta") or {}
    wr_txt = f"{v4_stats['win_rate_pct']}%" if v4_stats["win_rate_pct"] is not None else "暂无已结算单"
    eff_wr_txt = (
        f"{v4_stats['effective_win_rate_pct']}%（含 {v4_stats['near_settled_won']} 笔锁胜 / {v4_stats['near_settled_lost']} 笔锁负）"
        if v4_stats["effective_win_rate_pct"] is not None
        else "-"
    )
    pf_txt = f"{v4_stats['profit_factor']:.2f}" if v4_stats["profit_factor"] is not None else "-"

    lines = [
        "# Polymarket 挑战者版 (v4) · 独立模拟盘收益总账",
        "",
        f"> **最后更新时间**：{v4_stats['updated_at_cn']}  ",
        f"> **启动时间**：{_fmt_cn(meta.get('started_at'))} (UTC+8) | **v3 锚定净值**：`${float(s.get('v3_anchor_equity_usd') or 100):.2f}`  ",
        f"> **返回冠军版总账**：[PNL_REPORT.md](./PNL_REPORT.md) | **在线 PK 看板**：{PAGES_URL} | **CSV 流水**：`docs/data/trades_v4.csv`",
        "",
        "> **v4 五项核心升级**：① 美国站 NWS 反向一票否决；② 贝叶斯盘口融合（双源 78/22、单源 65/35）；③ 黄金入场窗（≤28h、当地时间<17点）+ 单档 YES 高门槛；④ 分级控仓 + B1(≤$70)/B3(≤$20) 分池 + 停用 A4 慢速做市；⑤ 95¢ 含滑点自动止盈。",
        "",
        "## 一、v4 核心收益与同期 PK 概览",
        "",
        "| 指标 | 数值 |",
        "| :--- | :--- |",
        f"| 初始独立本金 | **${v4_stats['initial_bankroll_usd']:.2f}** |",
        f"| v4 当前净值 / 累计收益率 | **${v4_stats['total_equity_usd']:.2f}**（**{_signed(v4_stats['total_pnl_usd'])} / {_signed_pct(v4_stats['total_return_pct'])}**） |",
        f"| v3 同期收益率（同起跑线） | **{_signed_pct(float(s.get('v3_synced_return_pct') or 0.0))}**（`${float(s.get('v3_anchor_equity_usd') or 100):.2f}` → `${float(s.get('v3_current_equity_usd') or 100):.2f}`） |",
        f"| 超额收益 Alpha（v4 − v3） | **{_signed_pct(float(s.get('alpha_v4_vs_v3_pct') or 0.0))}** |",
        f"| 已实现盈亏 / 浮动盈亏 | **{_signed(v4_stats['realized_pnl_usd'])}** / **{_signed(v4_stats['unrealized_pnl_usd'])}** |",
        f"| 历史最高净值 / 最大回撤 | **${v4_stats['peak_equity_usd']:.2f}** / **-{v4_stats['max_drawdown_pct']:.2f}%（-${v4_stats['max_drawdown_usd']:.2f}）** |",
        f"| 已结算胜率 / 准结算胜率 | **{wr_txt}** / **{eff_wr_txt}** |",
        f"| 自动止盈笔数 (≥95¢) | **{v4_stats['tp_trades']} 笔** |",
        f"| 盈亏比（Profit Factor） | **{pf_txt}** |",
        "",
        "## 二、v4 策略分布与归因拆解",
        "",
        "| 策略 | 持仓 | 胜 / 负 | 胜率 | 已实现 | 浮动 | 合计 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for sr in v4_stats["strategy_rows"]:
        wr_s = f"{sr['win_rate_pct']}%" if sr["win_rate_pct"] is not None else "-"
        lines.append(
            f"| `{sr['strategy']}` | {sr['open']} | {sr['won']} / {sr['lost']} | {wr_s} | {_signed(sr['realized_pnl'])} | {_signed(sr['unrealized_pnl'])} | **{_signed(sr['total_pnl'])}** |"
        )
    lines.append("")
    lines.extend(_attribution_md_lines(v4_stats["attribution"]))

    lines += [
        "## 三、v4 每日收益台账（北京时间 UTC+8）",
        "",
        "| 日期 | 日初净值 | 日终/最新净值 | 当日盈亏 | 当日收益率 | 盘中最高 / 最低 | 巡检轮数 | 开仓 / 胜 / 负 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for d in v4_stats["daily_pnl"]:
        lines.append(
            f"| {d['date']} | ${d['open_equity']:.2f} | **${d['close_equity']:.2f}** | **{_signed(d['day_pnl_usd'])}** | {_signed_pct(d['day_return_pct'])} | ${d['high_equity']:.2f} / ${d['low_equity']:.2f} | {d['runs']} | {d['trades_opened']} / {d['trades_won']} / {d['trades_lost']} |"
        )

    lines += [
        "",
        "## 四、v4 完整模拟交易流水",
        "",
        "| 开仓时间 (UTC+8) | 策略 | 市场标的 | 方向 | 买入价 | 现价/退出 | 仓位 | 盈亏 | 状态 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for t in v4_stats["all_trades"]:
        is_open = t.get("status") == "OPEN"
        pnl = float(t.get("unrealized_pnl_usd") or 0.0) if is_open else float(t.get("pnl_usd") or 0.0)
        mark_p = float(t.get("mark_price") or 0.0)
        title_clean = str(t.get("title") or "").replace("|", "/")
        lines.append(
            f"| {_fmt_cn(t.get('opened_at'))} | `{t.get('strategy')}` | {title_clean} | **{t.get('side')}** | {float(t.get('entry_ask') or 0)*100:.1f}¢ | {mark_p*100:.1f}¢ | ${float(t.get('size_usd') or 0):.2f} | **{_signed(pnl)}** | {_format_trade_status(t)} |"
        )
    if not v4_stats["all_trades"]:
        lines.append("| - | - | 刚启动，等待满足 v4 严格风控的信号入场 | - | - | - | - | - | - |")

    vetoed = v4_res.get("vetoed_b1") or []
    lines += ["", "## 五、本轮 v4 风控拦截记录", ""]
    if vetoed:
        for v in vetoed:
            lines.append(f"- 🚫 `{v['side']} @{float(v['ask'])*100:.1f}¢` {v['title']} — **{v['reason']}**")
    else:
        lines.append("- 本轮无被拦截的候选信号。")
    lines.append("")

    PNL_V4_MD_PATH.write_text("\n".join(lines), encoding="utf-8")
    return v4_stats


def write_v5_pnl_artifacts(
    v5_res: dict[str, Any],
    runs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Write independent PNL_REPORT_V5.md, data/v5/daily_pnl.json, and docs/data/trades_v5.csv."""
    v5_stats = compute_pnl_analytics(
        paper=v5_res["paper"],
        mm_sim={},
        equity_curve=v5_res["equity_curve"],
        runs=runs,
        ledger_path=V5_DIR / "paper_trades.jsonl",
        include_a4=False,
    )
    V5_DIR.mkdir(parents=True, exist_ok=True)
    V5_DAILY_PNL_PATH.write_text(
        json.dumps(
            {
                "updated_at_cn": v5_stats["updated_at_cn"],
                "summary": {k: v for k, v in v5_stats.items() if k not in ("daily_pnl", "all_trades")},
                "daily_pnl": v5_stats["daily_pnl"],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    _write_trades_csv(TRADES_V5_CSV_PATH, v5_stats["all_trades"])

    s5 = v5_res.get("summary") or {}
    br = v5_stats.get("brier") or {}
    bss_s = f"{br['brier_skill_pct']:+.1f}%" if br.get("brier_skill_pct") is not None else "待累积"
    lines = [
        "# Polymarket 学霸融合版 v5 · 独立影子盘账本（自动更新）",
        "",
        f"> **最后更新时间**：{v5_stats['updated_at_cn']}  ",
        f"> **启动时间**：{_fmt_cn((v5_res.get('meta') or {}).get('started_at'))} (UTC+8)  ",
        f"> **核心配方**：`BRYCE_SAFE_NO` (74–93¢纯NO) + `ULTIMA_CENTER_YES` (15–58¢低价YES) + `NOSTRADAMUS_TMIN` (最低温蓝海) + `HWReborn` 微仓分散 + `hello.67` 跨时反向锁利 (`≤93¢`)  ",
        f"> **返回总账**：[PNL_REPORT.md](./PNL_REPORT.md) | **CSV 下载**：`docs/data/trades_v5.csv`",
        "",
        "## 一、v5 核心收益与校准度",
        "",
        "| 指标 | 数值 |",
        "| :--- | :--- |",
        f"| 独立本金 / 当前净值 | **${v5_stats['initial_bankroll_usd']:.2f}** / **${v5_stats['total_equity_usd']:.2f}** (**{_signed_pct(v5_stats['total_return_pct'])}**) |",
        f"| Alpha vs v3 / vs v4 | **{_signed_pct(float(s5.get('alpha_v5_vs_v3_pct') or 0.0))}** / **{_signed_pct(float(s5.get('alpha_v5_vs_v4_pct') or 0.0))}** |",
        f"| 已实现 / 浮动盈亏 | **{_signed(v5_stats['realized_pnl_usd'])}** / **{_signed(v5_stats['unrealized_pnl_usd'])}** |",
        f"| 最大回撤 | **-{v5_stats['max_drawdown_pct']:.2f}%** |",
        f"| 跨时锁利 / 自动止盈 | **{v5_stats['lock_trades']} 笔** / **{v5_stats['tp_trades']} 笔** |",
        f"| Brier 校准度 (BSS vs 盘口) | **{bss_s}** (n={br.get('count', 0)}, 模型={br.get('model_brier')}, 盘口={br.get('market_brier')}) |",
        "",
        "## 二、分渠道归因",
        "",
        "| 渠道 | 总单数 | 持仓 | 胜 / 负 | 合计盈亏 |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for ch, rec in sorted((v5_res.get("channel_breakdown") or {}).items()):
        lines.append(f"| `{ch}` | {rec['count']} | {rec['open']} | {rec['won']} / {rec['lost']} | **{_signed(rec['pnl_usd'])}** |")
    if not (v5_res.get("channel_breakdown")):
        lines.append("| - | 0 | 0 | 0 / 0 | $0.00 |")

    lines += [
        "",
        "## 三、v5 完整模拟交易流水",
        "",
        "| 开仓时间 (UTC+8) | 渠道 | 市场标的 | 方向 | 买入价 | 现价/退出 | 仓位 | 盈亏 | 状态 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for t in v5_stats["all_trades"]:
        is_open = t.get("status") == "OPEN"
        pnl = float(t.get("unrealized_pnl_usd") or 0.0) if is_open else float(t.get("pnl_usd") or 0.0)
        mark_p = float(t.get("mark_price") or 0.0)
        title_clean = str(t.get("title") or "").replace("|", "/")
        lines.append(
            f"| {_fmt_cn(t.get('opened_at'))} | `{t.get('strategy')}` | {title_clean} | **{t.get('side')}** | {float(t.get('entry_ask') or 0)*100:.1f}¢ | {mark_p*100:.1f}¢ | ${float(t.get('size_usd') or 0):.2f} | **{_signed(pnl)}** | {_format_trade_status(t)} |"
        )
    if not v5_stats["all_trades"]:
        lines.append("| - | - | 刚启动，等待满足 v5 三通道门槛的信号入场 | - | - | - | - | - | - |")
    lines.append("")

    PNL_V5_MD_PATH.write_text("\n".join(lines), encoding="utf-8")
    return v5_stats


def compute_strategic_review_status(
    v4_res: dict[str, Any] | None,
    v4_stats: dict[str, Any] | None,
    v5_res: dict[str, Any] | None,
    v5_stats: dict[str, Any] | None,
    v5_real: dict[str, Any] | None,
    now_utc: dt.datetime,
) -> dict[str, Any]:
    """Track 14-day / 30-settled IC Strategic Direction Review Gate + early red-flag alerts."""
    target_days = 14
    target_settled = 30

    start_iso = ((v5_res or {}).get("meta") or {}).get("started_at") or ((v4_res or {}).get("meta") or {}).get("started_at")
    days_elapsed = 0.0
    if start_iso:
        try:
            sdt = dt.datetime.fromisoformat(str(start_iso).replace("Z", "+00:00"))
            if sdt.tzinfo is None:
                sdt = sdt.replace(tzinfo=dt.timezone.utc)
            days_elapsed = max(0.0, (now_utc - sdt).total_seconds() / 86400.0)
        except Exception:
            days_elapsed = 0.0

    settled_v4 = int((v4_stats or {}).get("won_trades", 0)) + int((v4_stats or {}).get("lost_trades", 0))
    settled_v5 = int((v5_stats or {}).get("won_trades", 0)) + int((v5_stats or {}).get("lost_trades", 0))
    max_settled = max(settled_v4, settled_v5)

    alerts: list[str] = []
    if v5_real:
        tk = v5_real.get("taker") or {}
        mk = v5_real.get("maker") or {}
        if int(tk.get("attempts") or 0) >= 10 and (tk.get("missed_rate_pct") or 0.0) > 40.0:
            alerts.append(f"抢单漏单率 {tk['missed_rate_pct']:.1f}% (>40%)：云端延迟偏高，建议评估 Maker 挂单或本地/VPS 节点")
        if int(tk.get("total_fills") or 0) >= 5 and (tk.get("avg_slip_cents") or 0.0) > 3.0:
            alerts.append(f"延迟抢单平均滑点 +{tk['avg_slip_cents']:.2f}¢ (>3¢)：浅盘口侵蚀严重，建议缩仓或扩容至 CRYPTO")
        combined_fills = int(tk.get("total_fills") or 0) + int(mk.get("total_fills") or 0)
        if combined_fills >= 15 and float(mk.get("ret_pct") or 0.0) - float(tk.get("ret_pct") or 0.0) > 3.0:
            alerts.append("链上验真 Maker 显著跑赢 Taker (>3%)：建议把主执行路径切换为 0 费率被动限价挂单")

    for lbl, st in [("v4", v4_stats), ("v5", v5_stats)]:
        br = (st or {}).get("brier") or {}
        bss = br.get("brier_skill_pct")
        if int(br.get("count") or 0) >= 20 and bss is not None and float(bss) < -5.0:
            alerts.append(f"{lbl} 模型 Brier 校准技巧分 {bss:+.1f}% (<-5%)：概率劣于市场盘口，需回炉重校 EMOS")

    if days_elapsed >= target_days or max_settled >= target_settled:
        status = "READY_FOR_REVIEW"
        headline = f"🔔 已达投委会方向复评节点（已运行 {days_elapsed:.1f} 天 / 最高结算 {max_settled} 笔），请召开全团队复评！"
    elif alerts:
        status = "EARLY_REVIEW_ALERT"
        headline = f"⚠️ 触发 {len(alerts)} 条提前方向复评警报（距常规复评节点剩余 {max(0.0, target_days - days_elapsed):.1f} 天）"
    else:
        status = "ON_TRACK"
        headline = f"🟢 实验按计划推进中（距 14 天 / 30 笔方向复评还剩 {max(0.0, target_days - days_elapsed):.1f} 天）"

    return {
        "status": status,
        "headline_cn": headline,
        "days_elapsed": round(days_elapsed, 1),
        "target_days": target_days,
        "settled_v4": settled_v4,
        "settled_v5": settled_v5,
        "target_settled": target_settled,
        "progress_pct": round(min(100.0, max((days_elapsed / target_days) * 100.0, (max_settled / target_settled) * 100.0)), 1),
        "alerts": alerts,
        "next_review_checklist": [
            "对比理想 v5 vs 12s延迟抢单 Taker vs 链上验真 Maker 净值差与滑点吞噬",
            "复核 $10 / $100 / $1,000 容量压力曲线，确定实盘目标体量",
            "基于 CRYPTO_PLAYBOOKS.md 决议是否立项 v6（周线期权障碍定价 C1 + 尾部纯 NO C2）",
            "执行冠军/挑战者晋升、参数调优或淘汰回滚决议",
        ],
    }


def write_cloud_pnl_artifacts(
    paper: dict[str, Any],
    mm_sim: dict[str, Any],
    equity_curve: list[dict[str, Any]],
    runs: list[dict[str, Any]],
    v4_res: dict[str, Any] | None = None,
    v4_stats: dict[str, Any] | None = None,
    v5_res: dict[str, Any] | None = None,
    v5_stats: dict[str, Any] | None = None,
    v5_real: dict[str, Any] | None = None,
    ic_review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write PNL_REPORT.md (Champion v3 + v3 vs v4 PK), data/daily_pnl.json, and docs/data/trades.csv."""
    stats = compute_pnl_analytics(paper, mm_sim, equity_curve, runs, ledger_path=DATA_DIR / "paper_trades.jsonl", include_a4=True)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DAILY_PNL_PATH.write_text(
        json.dumps(
            {
                "updated_at_cn": stats["updated_at_cn"],
                "summary": {k: v for k, v in stats.items() if k not in ("daily_pnl", "all_trades")},
                "daily_pnl": stats["daily_pnl"],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    _write_trades_csv(TRADES_CSV_PATH, stats["all_trades"])

    wr_txt = f"{stats['win_rate_pct']}%" if stats["win_rate_pct"] is not None else "暂无已结算单"
    eff_wr_txt = f"{stats['effective_win_rate_pct']}%（含 {stats['near_settled_won']} 笔 ≥98¢ 锁胜 / {stats['near_settled_lost']} 笔 ≤2¢ 锁负待结算）" if stats["effective_win_rate_pct"] is not None else "-"
    pf_txt = f"{stats['profit_factor']:.2f}" if stats["profit_factor"] is not None else "-"

    lines = [
        "# Polymarket 云端自动模拟盘 · 收益总账（自动更新）",
        "",
        f"> **最后更新时间**：{stats['updated_at_cn']}  ",
        f"> **在线可视化看板**：{PAGES_URL}  ",
        f"> **版本对比账本**：[PNL_REPORT_V4.md](./PNL_REPORT_V4.md) · [PNL_REPORT_V5.md](./PNL_REPORT_V5.md) | **加密研究**：[CRYPTO_PLAYBOOKS.md](./CRYPTO_PLAYBOOKS.md) | **CSV 下载**：`docs/data/trades.csv` / `trades_v4.csv` / `trades_v5.csv`",
        "",
    ]

    if ic_review:
        lines += [
            f"> **投委会方向复评提醒**：{ic_review['headline_cn']}（进度 `{ic_review['progress_pct']}%` · `v4` 结算 {ic_review['settled_v4']} 笔 · `v5` 结算 {ic_review['settled_v5']} 笔）",
            "",
        ]
        for al in ic_review.get("alerts") or []:
            lines.append(f"> - ⚠️ {al}")
        if ic_review.get("alerts"):
            lines.append("")

    if v5_real:
        tk = v5_real.get("taker") or {}
        mk = v5_real.get("maker") or {}
        cap = v5_real.get("capacity") or {}
        ct = cap.get("tiers") or {}
        tk_fr = f"{tk['fill_rate_pct']}%" if tk.get("fill_rate_pct") is not None else "待成交"
        tk_sl = f"{tk['avg_slip_cents']:+.2f}¢" if tk.get("avg_slip_cents") is not None else "-"
        mk_fr = f"{mk['fill_rate_pct']}%" if mk.get("fill_rate_pct") is not None else "待成交"
        lines += [
            "## 实盘级成交仿真 & `$10 / $100 / $1,000` 容量压力测试（`v5_real`）",
            "",
            "| 执行口径 | 独立净值 | 收益率 | 成交率 | 平均滑点 / 挂单中 | vs 理想 v5 差距 |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |",
            f"| 理想 v5（基准对照） | **${v5_real.get('ideal_v5_equity', 100):.2f}** | {_signed_pct(float(v5_real.get('ideal_v5_ret_pct') or 0.0))} | 100% | L1 即时价 | 基准 |",
            f"| 12s延迟抢单 Taker (`v5_real_taker`) | **${tk.get('equity_usd', 100):.2f}** | {_signed_pct(float(tk.get('ret_pct') or 0.0))} | {tk_fr} (漏{tk.get('total_missed', 0)}) | {tk_sl} | {_signed_pct(float(tk.get('gap_vs_ideal_pct') or 0.0))} |",
            f"| 链上成交验真 Maker (`v5_real_maker`) | **${mk.get('equity_usd', 100):.2f}** | {_signed_pct(float(mk.get('ret_pct') or 0.0))} | {mk_fr} (过期{mk.get('total_expired', 0)}) | 挂单 {mk.get('pending_count', 0)} 笔 (0%费) | {_signed_pct(float(mk.get('gap_vs_ideal_pct') or 0.0))} |",
            "",
            f"> **容量压力快照**（中位最大正 EV 容量 **`${cap.get('median_max_ev_usd', 0):.2f}`**，样本 {cap.get('sample_count', 0)} 个活信号）："
            + " · ".join(
                f"`${k}` 可行 `{ct[k]['viable_pct']}%` / 滑点 `{ct[k]['avg_slip_cents']}¢`"
                for k in ("10", "100", "1000")
                if k in ct
            ),
            "",
        ]

    if v4_res and v4_stats:
        s4 = v4_res.get("summary") or {}
        alpha = float(s4.get("alpha_v4_vs_v3_pct") or 0.0)
        leader = "🟢 **v4 暂时领先**" if alpha > 0.05 else ("🔵 **v3 暂时领先**" if alpha < -0.05 else "⚪ **起跑线持平**")
        v3_eff = f"{stats['effective_win_rate_pct']}%" if stats["effective_win_rate_pct"] is not None else "-"
        v4_eff = f"{v4_stats['effective_win_rate_pct']}%" if v4_stats["effective_win_rate_pct"] is not None else "-"
        v4_pf = f"{v4_stats['profit_factor']:.2f}" if v4_stats["profit_factor"] is not None else "-"
        v3_br = (stats.get("brier") or {}).get("brier_skill_pct")
        v4_br = (v4_stats.get("brier") or {}).get("brier_skill_pct")
        v3_br_s = f"{v3_br:+.1f}%" if v3_br is not None else "-"
        v4_br_s = f"{v4_br:+.1f}%" if v4_br is not None else "-"
        if v5_res and v5_stats:
            s5 = v5_res.get("summary") or {}
            v5_eff = f"{v5_stats['effective_win_rate_pct']}%" if v5_stats["effective_win_rate_pct"] is not None else "-"
            v5_pf = f"{v5_stats['profit_factor']:.2f}" if v5_stats["profit_factor"] is not None else "-"
            v5_br = (v5_stats.get("brier") or {}).get("brier_skill_pct")
            v5_br_s = f"{v5_br:+.1f}%" if v5_br is not None else "-"
            lines += [
                "## 零、🏆 投委会三版本同台 PK（v3 冠军 vs v4 挑战者 vs v5 学霸融合）",
                "",
                f"> 详见组织制度 [QUANT_ORG_SOP.md](./QUANT_ORG_SOP.md) ｜ 套路百科 [PLAYBOOK_ENCYCLOPEDIA.md](./PLAYBOOK_ENCYCLOPEDIA.md)",
                "",
                "| 对比指标 | 冠军版 v3 | 挑战者版 v4 | 学霸融合版 v5 |",
                "| :--- | :---: | :---: | :---: |",
                f"| 当前净值 | **${stats['total_equity_usd']:.2f}** | **${v4_stats['total_equity_usd']:.2f}** | **${v5_stats['total_equity_usd']:.2f}** |",
                f"| 累计收益率 | **{_signed_pct(stats['total_return_pct'])}** | **{_signed_pct(float(s4.get('v4_return_pct') or 0.0))}** | **{_signed_pct(float(s5.get('v5_ret_pct') or 0.0))}** |",
                f"| 已实现 / 浮动盈亏 | {_signed(stats['realized_pnl_usd'])} / {_signed(stats['unrealized_pnl_usd'])} | {_signed(v4_stats['realized_pnl_usd'])} / {_signed(v4_stats['unrealized_pnl_usd'])} | {_signed(v5_stats['realized_pnl_usd'])} / {_signed(v5_stats['unrealized_pnl_usd'])} |",
                f"| 最大回撤 | -{stats['max_drawdown_pct']:.2f}% | -{v4_stats['max_drawdown_pct']:.2f}% | -{v5_stats['max_drawdown_pct']:.2f}% |",
                f"| 准结算胜率 | {v3_eff} | {v4_eff} | {v5_eff} |",
                f"| 盈亏比 (PF) | {pf_txt} | {v4_pf} | {v5_pf} |",
                f"| Brier 校准技巧分 (BSS) | {v3_br_s} | {v4_br_s} | {v5_br_s} |",
                f"| 锁利 / 自动止盈 | 0 / 0 | 0 / {v4_stats['tp_trades']} | **{v5_stats['lock_trades']} / {v5_stats['tp_trades']}** |",
                "",
                "👉 [v4 账本 → PNL_REPORT_V4.md](./PNL_REPORT_V4.md) ｜ [v5 账本 → PNL_REPORT_V5.md](./PNL_REPORT_V5.md)",
                "",
            ]
        else:
            lines += [
                "## 零、🏆 冠军版 (v3) vs 挑战者版 (v4) 同期实盘 PK",
                "",
                f"> 自 **{_fmt_cn((v4_res.get('meta') or {}).get('started_at'))} (UTC+8)** 起双版本平行实盘对比（v3 锚定净值 `${float(s4.get('v3_anchor_equity_usd') or 100):.2f}`，v4 独立本金 `$100.00`）｜当前状态：{leader}（Alpha **{_signed_pct(alpha)}**）",
                "",
                "| 对比指标 | 冠军版 v3（保留原逻辑） | 挑战者版 v4（独立影子盘） |",
                "| :--- | :---: | :---: |",
                f"| 当前净值 | **${stats['total_equity_usd']:.2f}** | **${v4_stats['total_equity_usd']:.2f}** |",
                f"| **同期收益率（同起跑线）** | **{_signed_pct(float(s4.get('v3_synced_return_pct') or 0.0))}** | **{_signed_pct(float(s4.get('v4_return_pct') or 0.0))}** |",
                f"| 超额收益 Alpha (v4 − v3) | 基准 | **{_signed_pct(alpha)}** |",
                f"| 已实现 / 浮动盈亏 | {_signed(stats['realized_pnl_usd'])} / {_signed(stats['unrealized_pnl_usd'])} | {_signed(v4_stats['realized_pnl_usd'])} / {_signed(v4_stats['unrealized_pnl_usd'])} |",
                f"| 最大回撤 | -{stats['max_drawdown_pct']:.2f}% | -{v4_stats['max_drawdown_pct']:.2f}% |",
                f"| 准结算胜率 | {v3_eff} | {v4_eff} |",
                f"| 盈亏比 (PF) | {pf_txt} | {v4_pf} |",
                f"| 自动止盈笔数 | 0 笔 | {v4_stats['tp_trades']} 笔 |",
                "",
                "👉 [查看 v4 完整独立账本与拦截日志 → PNL_REPORT_V4.md](./PNL_REPORT_V4.md)",
                "",
            ]

    lines += [
        "## 一、v3 冠军版核心收益总览",
        "",
        "| 指标 | 数值 |",
        "| :--- | :--- |",
        f"| 初始模拟本金 | **${stats['initial_bankroll_usd']:.2f}** |",
        f"| 当前综合净值 | **${stats['total_equity_usd']:.2f}**（总收益 **{_signed(stats['total_pnl_usd'])} / {_signed_pct(stats['total_return_pct'])}**） |",
        f"| 已实现盈亏 / 浮动盈亏 | **{_signed(stats['realized_pnl_usd'])}** / **{_signed(stats['unrealized_pnl_usd'])}** |",
        f"| 历史最高净值 / 最大回撤 | **${stats['peak_equity_usd']:.2f}** / **-{stats['max_drawdown_pct']:.2f}%（-${stats['max_drawdown_usd']:.2f}）** |",
        f"| 已结算胜率 | **{wr_txt}**（胜 {stats['won_trades']} / 负 {stats['lost_trades']}，持仓中 {stats['open_trades']} 笔） |",
        f"| 准结算综合胜率 | **{eff_wr_txt}** |",
        f"| 盈亏比（Profit Factor） | **{pf_txt}**（均赢 {_signed(stats['avg_win_usd'])} / 均亏 {_signed(stats['avg_loss_usd'])}） |",
        f"| 累计云端自动巡检轮数 | **{stats['total_cloud_runs']} 轮** |",
        "",
        "## 二、三策略收益对比（B1 vs B3 vs A4）",
        "",
        "| 策略 | 当前持仓/槽位 | 胜 / 负（A4为成交/熔断） | 胜率 | 已实现盈亏 | 浮动盈亏 | 合计盈亏 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for sr in stats["strategy_rows"]:
        wr_s = f"{sr['win_rate_pct']}%" if sr["win_rate_pct"] is not None else "-"
        lines.append(
            f"| `{sr['strategy']}` | {sr['open']} | {sr['won']} / {sr['lost']} | {wr_s} | {_signed(sr['realized_pnl'])} | {_signed(sr['unrealized_pnl'])} | **{_signed(sr['total_pnl'])}** |"
        )
    lines.append("")
    lines.extend(_attribution_md_lines(stats["attribution"]))

    lines += [
        "## 三、每日收益台账（北京时间 UTC+8）",
        "",
        "| 日期 | 日初净值 | 日终/最新净值 | 当日盈亏 | 当日收益率 | 盘中最高 / 最低 | 巡检轮数 | 开仓 / 胜 / 负 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for d in stats["daily_pnl"]:
        lines.append(
            f"| {d['date']} | ${d['open_equity']:.2f} | **${d['close_equity']:.2f}** | **{_signed(d['day_pnl_usd'])}** | {_signed_pct(d['day_return_pct'])} | ${d['high_equity']:.2f} / ${d['low_equity']:.2f} | {d['runs']} | {d['trades_opened']} / {d['trades_won']} / {d['trades_lost']} |"
        )

    lines += [
        "",
        "## 四、完整模拟交易流水（按开仓时间倒序）",
        "",
        "| 开仓时间 (UTC+8) | 策略 | 市场标的 | 方向 | 买入价 | 现价/结算 | 仓位 | 盈亏 | 状态 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for t in stats["all_trades"]:
        is_open = t.get("status") == "OPEN"
        pnl = float(t.get("unrealized_pnl_usd") or 0.0) if is_open else float(t.get("pnl_usd") or 0.0)
        mark_p = float(t.get("mark_price") or 0.0)
        title_clean = str(t.get("title") or "").replace("|", "/")
        lines.append(
            f"| {_fmt_cn(t.get('opened_at'))} | `{t.get('strategy')}` | {title_clean} | **{t.get('side')}** | {float(t.get('entry_ask') or 0)*100:.1f}¢ | {mark_p*100:.1f}¢ | ${float(t.get('size_usd') or 0):.2f} | **{_signed(pnl)}** | {_format_trade_status(t)} |"
        )

    slots = list((mm_sim.get("active_slots") or {}).values())
    lines += [
        "",
        "## 五、A4 自动做市运行摘要（仅 v3 冠军版保留）",
        "",
        f"- 活跃做市槽位：**{len(slots)} / 3** | 累计成交：**{mm_sim.get('total_fills', 0)} 次** | 自动熔断保护：**{mm_sim.get('kill_saves', 0)} 次** | 估算流动性奖励：**${float(mm_sim.get('est_rewards_usd') or 0):.2f}**",
    ]
    for sl in slots:
        lines.append(
            f"- 槽位 `{sl.get('question', '')}`：偏斜报价 `{float(sl.get('my_bid') or 0)*100:.1f}¢ / {float(sl.get('my_ask') or 0)*100:.1f}¢`，库存 `{sl.get('inv_shares', 0)}` 股，状态 `{sl.get('live_status', '-')}`"
        )
    lines.append("")

    PNL_MD_PATH.write_text("\n".join(lines), encoding="utf-8")
    return stats
