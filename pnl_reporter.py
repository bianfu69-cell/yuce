"""Cloud PnL Reporter: generates PNL_REPORT.md, data/daily_pnl.json, and docs/data/trades.csv."""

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
DOCS_DATA_DIR = BASE_DIR / "docs" / "data"
PNL_MD_PATH = BASE_DIR / "PNL_REPORT.md"
DAILY_PNL_PATH = DATA_DIR / "daily_pnl.json"
TRADES_CSV_PATH = DOCS_DATA_DIR / "trades.csv"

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


def compute_pnl_analytics(
    paper: dict[str, Any],
    mm_sim: dict[str, Any],
    equity_curve: list[dict[str, Any]],
    runs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute comprehensive portfolio PnL stats, drawdown, profit factor, and daily breakdown (UTC+8)."""
    trades = list(reversed(paper.get("trades") or []))  # chronological order
    # Note: paper['trades'] is capped at 50; load full list from disk if available for exact lifetime metrics
    ledger_path = DATA_DIR / "paper_trades.jsonl"
    if ledger_path.exists():
        all_trades = []
        for line in ledger_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    all_trades.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        if all_trades:
            trades = all_trades

    mm_real = float(mm_sim.get("realized_pnl_usd") or 0.0)
    mm_unreal = float(mm_sim.get("unrealized_pnl_usd") or 0.0)
    mm_total = round(mm_real + mm_unreal, 2)

    dir_real = float(paper.get("realized_pnl_usd") or 0.0)
    dir_unreal = float(paper.get("unrealized_pnl_usd") or 0.0)
    total_realized = round(dir_real + mm_real, 2)
    total_unrealized = round(dir_unreal + mm_unreal, 2)
    total_pnl = round(total_realized + total_unrealized, 2)
    total_equity = round(INITIAL_BANKROLL_USD + total_pnl, 2)
    total_return_pct = round((total_pnl / INITIAL_BANKROLL_USD) * 100.0, 2)

    # Peak equity & Max Drawdown from equity curve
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

    # Closed trade performance & Profit Factor
    wins = [float(t.get("pnl_usd") or 0.0) for t in trades if t.get("status") == "WON"]
    losses = [abs(float(t.get("pnl_usd") or 0.0)) for t in trades if t.get("status") == "LOST"]
    open_trades = [t for t in trades if t.get("status") == "OPEN"]
    near_won = [t for t in open_trades if float(t.get("mark_price") or 0.0) >= 0.98]
    near_lost = [t for t in open_trades if float(t.get("mark_price") or 1.0) <= 0.02]

    gross_win = sum(wins)
    gross_loss = sum(losses)
    profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_win > 0 else None)
    avg_win = round(gross_win / len(wins), 2) if wins else 0.0
    avg_loss = round(-gross_loss / len(losses), 2) if losses else 0.0
    closed_cnt = len(wins) + len(losses)
    win_rate = round((len(wins) / closed_cnt) * 100.0, 1) if closed_cnt > 0 else None

    # Effective win rate including near-settled (mark >= 0.98 or <= 0.02)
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

    # Strategy table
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
        "win_rate_pct": win_rate,
        "effective_win_rate_pct": eff_win_rate,
        "avg_win_usd": avg_win,
        "avg_loss_usd": avg_loss,
        "profit_factor": profit_factor,
        "total_cloud_runs": len(runs),
        "strategy_rows": strategy_rows,
        "daily_pnl": list(reversed(daily_list)),
        "all_trades": list(reversed(trades)),
    }


def write_cloud_pnl_artifacts(
    paper: dict[str, Any],
    mm_sim: dict[str, Any],
    equity_curve: list[dict[str, Any]],
    runs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Write PNL_REPORT.md, data/daily_pnl.json, and docs/data/trades.csv; return analytics dict."""
    stats = compute_pnl_analytics(paper, mm_sim, equity_curve, runs)

    # 1) Save data/daily_pnl.json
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

    # 2) Save docs/data/trades.csv (UTF-8 with BOM for Excel compatibility)
    DOCS_DATA_DIR.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["开仓时间(UTC+8)", "结算时间(UTC+8)", "策略", "市场标的", "方向", "买入价", "最新价/结算价", "仓位($)", "股数", "状态", "盈亏($)"])
    for t in stats["all_trades"]:
        pnl = t.get("pnl_usd") if t.get("status") != "OPEN" else t.get("unrealized_pnl_usd")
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
                pnl if pnl is not None else 0.0,
            ]
        )
    TRADES_CSV_PATH.write_bytes(b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8"))

    # 3) Generate human-readable PNL_REPORT.md in repo root
    wr_txt = f"{stats['win_rate_pct']}%" if stats["win_rate_pct"] is not None else "暂无已结算单"
    eff_wr_txt = f"{stats['effective_win_rate_pct']}%（含 {stats['near_settled_won']} 笔 ≥98¢ 锁胜 / {stats['near_settled_lost']} 笔 ≤2¢ 锁负待结算）" if stats["effective_win_rate_pct"] is not None else "-"
    pf_txt = f"{stats['profit_factor']:.2f}" if stats["profit_factor"] is not None else "-"

    lines = [
        "# Polymarket 云端自动模拟盘 · 收益总账（自动更新）",
        "",
        f"> **最后更新时间**：{stats['updated_at_cn']}  ",
        f"> **在线可视化看板**：{PAGES_URL}  ",
        f"> **完整流水下载**：`docs/data/trades.csv`（每 30 分钟由 GitHub Actions 自动刷新、建仓并结算）",
        "",
        "## 一、核心收益总览",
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

    lines += [
        "",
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
        if t.get("status") == "WON":
            st_lbl = "已结算·胜"
        elif t.get("status") == "LOST":
            st_lbl = "已结算·负"
        elif mark_p >= 0.98:
            st_lbl = "锁胜待结算"
        elif mark_p <= 0.02:
            st_lbl = "锁负待结算"
        else:
            st_lbl = "持仓中"
        title_clean = str(t.get("title") or "").replace("|", "/")
        lines.append(
            f"| {_fmt_cn(t.get('opened_at'))} | `{t.get('strategy')}` | {title_clean} | **{t.get('side')}** | {float(t.get('entry_ask') or 0)*100:.1f}¢ | {mark_p*100:.1f}¢ | ${float(t.get('size_usd') or 0):.2f} | **{_signed(pnl)}** | {st_lbl} |"
        )

    slots = list((mm_sim.get("active_slots") or {}).values())
    lines += [
        "",
        "## 五、A4 自动做市运行摘要",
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
