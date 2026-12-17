"""Run both Direction A (Structural) and Direction B (Vertical Official Signals) live & compare."""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Any

from paper_ledger import record_paper_trade, settle_open_trades
from scanner_a_structural import run_direction_a
from scanner_b_vertical import run_direction_b

BASE_DIR = Path(__file__).resolve().parent


def log_top_paper_trades(res_a: dict[str, Any], res_b: dict[str, Any]) -> int:
    """Log conservative ($5-$10) paper trades on the cleanest Direction A & B signals."""
    added = 0
    # Direction A: Objective endgame opportunities (net ROI >= 1%, depth >= $50)
    for opp in res_a.get("endgame_opps", []):
        if opp["rule_clarity"] == "OBJECTIVE" and opp["net_roi_pct"] >= 1.0 and opp.get("clob_ask_depth_usd", 0) >= 50:
            ask = opp.get("clob_best_ask") or opp["ask"]
            if record_paper_trade(
                strategy="A_ENDGAME",
                market_id=opp["market_id"],
                title=f"{opp['event_title']} | {opp['question'][:55]}",
                side=opp["side"],
                entry_ask=ask,
                size_usd=10.0,
                meta={"net_roi_pct": opp["net_roi_pct"], "hours_left": opp["hours_left"]},
            ):
                added += 1
                if added >= 3:
                    break

    # Direction B1: Weather METAR & Multi-Model Ensemble verified signals
    b1_added = 0
    for sig in res_b.get("weather", {}).get("verified_signals", []):
        ask = sig.get("clob_best_ask") or sig["ask"]
        size = sig.get("quarter_kelly_usd_on_100", 5.0)
        if record_paper_trade(
            strategy=sig["type"],
            market_id=sig["market_id"],
            title=f"{sig['event_title']} [{sig['bucket']}]",
            side=sig["side"],
            entry_ask=ask,
            size_usd=size,
            meta={
                "model_prob": sig["model_prob"],
                "net_edge_pct": sig["net_edge_pct"],
                "obs_max": sig["obs_max"],
                "ens_mean": sig["ens_mean"],
            },
        ):
            b1_added += 1
            if b1_added >= 5:
                break

    # Direction B2: Crypto vol signals (conservative edge >= 6%)
    b2_added = 0
    for sig in res_b.get("crypto", {}).get("signals", []):
        if sig["conservative_edge_pct"] >= 6.0:
            if record_paper_trade(
                strategy="B2_CRYPTO_VOL",
                market_id=sig["market_id"],
                title=f"{sig['event_title']} [K={sig['strike']:g}]",
                side=sig["side"],
                entry_ask=sig["ask"],
                size_usd=5.0,
                meta={"model_prob_band": sig["model_prob_band"], "edge_pct": sig["conservative_edge_pct"]},
            ):
                b2_added += 1
                if b2_added >= 3:
                    break

    return added + b1_added + b2_added


def print_summary(res_a: dict[str, Any], res_b: dict[str, Any], ledger_summary: dict[str, Any]) -> None:
    print("=" * 78)
    print(f"POLYMARKET LAB LIVE SCAN | {dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 78)

    print(f"\n[DIRECTION A: Structural & Endgame] Scanned {res_a['events_scanned']} events / {res_a['markets_scanned']} markets")
    print(f"  A1 NegRisk Arbitrage (<0.995 or >1.015): {len(res_a['negrisk_arbs'])}")
    for x in res_a["negrisk_arbs"][:5]:
        print(f"    - {x['type']} | edge={x['gross_edge_pct']}% | sumAsk={x['sum_yes_ask']} sumBid={x['sum_yes_bid']} | mkts={x['num_outcomes']} | minLiq=${x['min_bucket_liq']} | {x['event_title']}")

    print(f"  A2 Monotonicity Inversions: {len(res_a['monotonicity_inversions'])}")
    for x in res_a["monotonicity_inversions"][:5]:
        print(f"    - {x['type']} | edge={x['edge_pct']}% | {x['event_title']} | {x.get('early') or x.get('easier')} vs {x.get('late') or x.get('harder')}")

    print(f"  A3 Verified Endgame Opps: {len(res_a['endgame_opps'])}")
    for x in res_a["endgame_opps"][:8]:
        print(
            f"    - [{x['rule_clarity']}] {x['side']}@{x.get('clob_best_ask', x['ask'])} "
            f"(ROI={x['net_roi_pct']}%, depth=${x.get('clob_ask_depth_usd', 0):,.0f}, {x['hours_left']}h) | {x['question'][:60]}"
        )

    print(f"  A4 Wide-Spread MM Opps: {len(res_a['mm_spreads'])}")
    for x in res_a["mm_spreads"][:5]:
        print(
            f"    - spread={x['spread_cents']}c ({x['yes_bid']}/{x['yes_ask']}) | vol24=${x['vol24']:,.0f} "
            f"| rwMaxSpread={x['rewards_max_spread']} | {x['question'][:58]}"
        )

    w = res_b["weather"]
    print(f"\n[DIRECTION B1: Weather Official METAR + Multi-Model Ensemble] Analyzed {w['events_analyzed']} events")
    print(f"  Verified Signals (with CLOB depth >= $10): {len(w['verified_signals'])} (raw={w['total_raw_signals']})")
    for s in w["verified_signals"][:10]:
        print(
            f"    - [{s['type']}] {s['side']} [{s['bucket']}] @{s['clob_best_ask']} (depth=${s['clob_ask_depth_usd']:,.0f}) "
            f"| Model={s['model_prob']*100:.1f}% vs Ask={s['clob_best_ask']*100:.1f}% -> Edge={s['net_edge_pct']:+.1f}% "
            f"| obsMax={s['obs_max']} | ensMean={s['ens_mean']} ({s['ens_count']}m) | {s['event_title']}"
        )

    c = res_b["crypto"]
    print(f"\n[DIRECTION B2: Crypto Spot + Realized Vol Radar] Scanned {c['events_scanned']} events | Spot={c['spot_snapshot']}")
    print(f"  Conservative Signals (>=4% edge across 24h & 7d vol): {len(c['signals'])}")
    for s in c["signals"][:8]:
        print(
            f"    - {s['asset']} {s['side']} K={s['strike']:g} @{s['ask']} (fee={s['fee_pct']}%) "
            f"| Model={s['model_prob_band']} -> Edge={s['conservative_edge_pct']:+.1f}% | {s['hours_left']}h | {s['event_title']}"
        )

    print(f"\n[DIRECTION B3: Tech / AI Monitorable Watchlist]")
    for t in res_b["tech_ai_watchlist"][:6]:
        print(f"    - vol24=${t['vol24']:,.0f} | {t['event_title']} | Lead: {t['leader']} | Move24h: {t['biggest_24h_mover']} | Src: {t['official_source']}")

    print(f"\n[PAPER LEDGER] {json.dumps(ledger_summary, ensure_ascii=False)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Polymarket Read-Only Strategy Lab (Direction A + B)")
    parser.add_argument("--log-paper", action="store_true", help="Record top qualifying signals to paper ledger")
    parser.add_argument("--settle-only", action="store_true", help="Only settle existing paper trades")
    args = parser.parse_args()

    if args.settle_only:
        summary = settle_open_trades()
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return

    res_a = run_direction_a(pages=2)
    res_b = run_direction_b()

    added = 0
    if args.log_paper:
        added = log_top_paper_trades(res_a, res_b)
    ledger_summary = settle_open_trades()
    ledger_summary["newly_logged"] = added

    reports_dir = BASE_DIR / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    snapshot = {
        "scanned_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "direction_a": res_a,
        "direction_b": res_b,
        "paper_ledger": ledger_summary,
    }
    (reports_dir / "latest_scan.json").write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    print_summary(res_a, res_b, ledger_summary)


if __name__ == "__main__":
    main()
