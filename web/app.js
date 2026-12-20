let DATA = null;
let IS_STATIC_MODE = false;
let b1Filter = "all";
let a4Filter = "all";
let chartMode = "compare";
let ledgerVer = "v3";
let smartFilter = "all";

const $ = (id) => document.getElementById(id);

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtUsd(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "-";
  const n = Number(v);
  if (Math.abs(n) >= 1000) return "$" + n.toLocaleString("en-US", { maximumFractionDigits: 0 });
  return "$" + n.toFixed(2);
}

function fmtSignedUsd(v) {
  const n = Number(v || 0);
  const sign = n > 0 ? "+" : "";
  return `${sign}$${n.toFixed(2)}`;
}

function fmtTimeLocal(iso) {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
}

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.remove("show"), 3200);
}

async function apiPost(url, body = {}) {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return r.json();
}

async function fetchSnapshot() {
  const isLocalHost = ["127.0.0.1", "localhost"].includes(window.location.hostname);
  if (isLocalHost && !IS_STATIC_MODE) {
    try {
      const r = await fetch("/api/overview", { cache: "no-store" });
      if (r.ok) return r.json();
    } catch (_) {
      // fallback to static snapshot
    }
  }
  IS_STATIC_MODE = true;
  document.body.classList.add("static-mode");
  const r = await fetch(`./data/snapshot.json?t=${Date.now()}`, { cache: "no-store" });
  return r.json();
}

async function placePaperTrade(payload) {
  if (IS_STATIC_MODE) {
    showToast("当前为 GitHub 云端静态看盘模式，由 GitHub Actions 每 30 分钟自动执行建仓");
    return;
  }
  const res = await apiPost("/api/paper/trade", payload);
  if (res.created) {
    showToast(`模拟买入成功：${payload.side} @${payload.entry_ask} ($${payload.size_usd})`);
  } else {
    showToast("该标的已有同方向模拟持仓，跳过重复下单");
  }
  await loadOverview();
}

function buildTradeReason(t) {
  const m = t.meta || {};
  if (m.reason_cn) return m.reason_cn;
  const parts = [];
  if (m.grade) parts.push(`等级 ${m.grade}`);
  if (m.spot_info) parts.push(m.spot_info);
  if (m.cal_prob !== undefined) parts.push(`校准胜率 ${(Number(m.cal_prob) * 100).toFixed(1)}%`);
  if (m.p_blend !== undefined) parts.push(`贝叶斯融合 ${(Number(m.p_blend) * 100).toFixed(1)}%`);
  if (m.model_prob !== undefined) parts.push(`保守模型 ${(Number(m.model_prob) * 100).toFixed(1)}%`);
  if (m.net_edge_pct !== undefined) parts.push(`净优势 +${m.net_edge_pct}%`);
  if (m.station_bias !== undefined) parts.push(`站点偏差 ${Number(m.station_bias) >= 0 ? "+" : ""}${m.station_bias}°`);
  if (m.dress_sigma !== undefined) parts.push(`σ=${m.dress_sigma}`);
  if (m.fee_pct) parts.push(`手续费 ${m.fee_pct}%`);
  return parts.length ? parts.join(" · ") : "历史模拟单";
}

function gradeBadge(grade) {
  if (grade === "A+") return '<span class="pill pill-aplus">A+ 双源/实测</span>';
  if (grade === "A") return '<span class="pill pill-a">A 强优势</span>';
  return '<span class="pill pill-b">B 中等优势</span>';
}

function killBadge(status) {
  if (status === "SAFE_MM") return '<span class="pill pill-safe">🟢 绿灯可做市</span>';
  if (status === "CAUTION") return '<span class="pill pill-warn">🟡 黄灯警戒</span>';
  return '<span class="pill pill-kill">🔴 红灯熔断</span>';
}

function renderCompareChart(compCurve) {
  const wrap = $("equityChartWrap");
  const legend = $("chartLegend");
  if (!compCurve || compCurve.length === 0) {
    legend.innerHTML = "";
    wrap.innerHTML = '<div class="muted" style="padding:28px 0;text-align:center;">尚无 v3 vs v4 对比采样点，等待云端首次双线运行后自动绘制。</div>';
    return;
  }

  const pts = compCurve.length === 1 ? [compCurve[0], compCurve[0]] : compCurve;
  const W = 960;
  const H = 205;
  const padL = 56;
  const padR = 52;
  const padT = 18;
  const padB = 28;

  const v3Vals = pts.map((p) => Number(p.v3_synced_pct || 0));
  const v4Vals = pts.map((p) => Number(p.v4_pct || 0));
  const allVals = [0, ...v3Vals, ...v4Vals];
  const rawMin = Math.min(...allVals);
  const rawMax = Math.max(...allVals);
  const minV = rawMin === rawMax ? rawMin - 2 : rawMin - Math.max(0.8, (rawMax - rawMin) * 0.15);
  const maxV = rawMin === rawMax ? rawMax + 2 : rawMax + Math.max(0.8, (rawMax - rawMin) * 0.15);
  const span = Math.max(1, maxV - minV);

  const xOf = (i) => padL + (i / Math.max(1, pts.length - 1)) * (W - padL - padR);
  const yOf = (v) => padT + (1 - (v - minV) / span) * (H - padT - padB);

  const v3Path = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yOf(Number(p.v3_synced_pct || 0)).toFixed(1)}`).join(" ");
  const v4Path = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yOf(Number(p.v4_pct || 0)).toFixed(1)}`).join(" ");
  const y0 = yOf(0);

  const yTicks = [minV, (minV + maxV) / 2, maxV];
  const gridSvg = yTicks
    .map((v) => {
      const y = yOf(v);
      return `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="#1e2c48" stroke-dasharray="3,4" />
              <text x="${padL - 8}" y="${(y + 4).toFixed(1)}" fill="#8ea1c2" font-size="11" text-anchor="end">${v > 0 ? "+" : ""}${v.toFixed(1)}%</text>`;
    })
    .join("");

  const xLabels = [0, Math.floor((pts.length - 1) / 2), pts.length - 1]
    .filter((v, idx, arr) => arr.indexOf(v) === idx)
    .map((i) => `<text x="${xOf(i).toFixed(1)}" y="${H - 6}" fill="#8ea1c2" font-size="11" text-anchor="middle">${fmtTimeLocal(pts[i].t)}</text>`)
    .join("");

  const v3Dots = pts
    .map((p, i) => `<circle cx="${xOf(i).toFixed(1)}" cy="${yOf(Number(p.v3_synced_pct || 0)).toFixed(1)}" r="${i === pts.length - 1 ? 4 : 2}" fill="#38bdf8"><title>${fmtTimeLocal(p.t)} | v3 同期 ${Number(p.v3_synced_pct) >= 0 ? "+" : ""}${Number(p.v3_synced_pct).toFixed(2)}% (净值 $${Number(p.v3_equity).toFixed(2)})</title></circle>`)
    .join("");
  const v4Dots = pts
    .map((p, i) => `<circle cx="${xOf(i).toFixed(1)}" cy="${yOf(Number(p.v4_pct || 0)).toFixed(1)}" r="${i === pts.length - 1 ? 4.5 : 2.2}" fill="#10b981"><title>${fmtTimeLocal(p.t)} | v4 独立 ${Number(p.v4_pct) >= 0 ? "+" : ""}${Number(p.v4_pct).toFixed(2)}% (净值 $${Number(p.v4_equity).toFixed(2)} | Alpha ${Number(p.alpha_pct) >= 0 ? "+" : ""}${Number(p.alpha_pct).toFixed(2)}%)</title></circle>`)
    .join("");

  const last = pts[pts.length - 1];
  const v3Last = Number(last.v3_synced_pct || 0);
  const v4Last = Number(last.v4_pct || 0);
  const alphaLast = Number(last.alpha_pct || 0);
  legend.innerHTML = `
    <span class="legend-item"><span class="legend-dot" style="background:#38bdf8"></span>冠军版 v3 同期：<strong class="${v3Last >= 0 ? "text-cyan" : "text-red"}">${v3Last >= 0 ? "+" : ""}${v3Last.toFixed(2)}%</strong></span>
    <span class="legend-item"><span class="legend-dot" style="background:#10b981"></span>挑战者版 v4 独立：<strong class="${v4Last >= 0 ? "text-green" : "text-red"}">${v4Last >= 0 ? "+" : ""}${v4Last.toFixed(2)}%</strong></span>
    <span class="legend-item"><span class="legend-dot" style="background:#f59e0b"></span>0.0% 同起跑基准</span>
    <span class="pill ${alphaLast >= 0 ? "pill-safe" : "pill-a"}">Alpha (v4−v3): ${alphaLast >= 0 ? "+" : ""}${alphaLast.toFixed(2)}%</span>
  `;

  wrap.innerHTML = `
    <svg class="equity-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
      ${gridSvg}
      <line x1="${padL}" y1="${y0.toFixed(1)}" x2="${W - padR}" y2="${y0.toFixed(1)}" stroke="#f59e0b" stroke-width="1" stroke-dasharray="5,4" opacity="0.7" />
      <path d="${v3Path}" fill="none" stroke="#38bdf8" stroke-width="2" stroke-linejoin="round" stroke-dasharray="4,2" />
      <path d="${v4Path}" fill="none" stroke="#10b981" stroke-width="2.6" stroke-linejoin="round" />
      ${v3Dots}
      ${v4Dots}
      ${xLabels}
    </svg>
  `;
}

function renderEquityChart(curve, label = "净值 ($)") {
  const wrap = $("equityChartWrap");
  $("chartLegend").innerHTML = `<span class="legend-item"><span class="legend-dot" style="background:#10b981"></span>${esc(label)}</span><span class="legend-item"><span class="legend-dot" style="background:#f59e0b"></span>$100.0 初始本金基准</span>`;
  if (!curve || curve.length === 0) {
    wrap.innerHTML = '<div class="muted" style="padding:28px 0;text-align:center;">尚无净值曲线采样点。</div>';
    return;
  }

  const pts = curve.length === 1 ? [curve[0], curve[0]] : curve;
  const W = 960;
  const H = 200;
  const padL = 56;
  const padR = 52;
  const padT = 18;
  const padB = 28;
  const vals = pts.map((p) => Number(p.total_equity || 100));
  const minV = Math.min(98, ...vals) - 1;
  const maxV = Math.max(102, ...vals) + 1;
  const span = Math.max(1, maxV - minV);

  const xOf = (i) => padL + (i / Math.max(1, pts.length - 1)) * (W - padL - padR);
  const yOf = (v) => padT + (1 - (v - minV) / span) * (H - padT - padB);

  const linePath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yOf(Number(p.total_equity || 100)).toFixed(1)}`).join(" ");
  const areaPath = `${linePath} L${xOf(pts.length - 1).toFixed(1)},${H - padB} L${xOf(0).toFixed(1)},${H - padB} Z`;
  const y100 = yOf(100);
  const lastVal = vals[vals.length - 1];
  const strokeColor = lastVal >= 100 ? "#10b981" : "#ef4444";

  const yTicks = [minV, (minV + maxV) / 2, maxV];
  const gridSvg = yTicks
    .map((v) => {
      const y = yOf(v);
      return `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="#1e2c48" stroke-dasharray="3,4" />
              <text x="${padL - 8}" y="${(y + 4).toFixed(1)}" fill="#8ea1c2" font-size="11" text-anchor="end">$${v.toFixed(1)}</text>`;
    })
    .join("");

  const xLabels = [0, Math.floor((pts.length - 1) / 2), pts.length - 1]
    .filter((v, idx, arr) => arr.indexOf(v) === idx)
    .map((i) => `<text x="${xOf(i).toFixed(1)}" y="${H - 6}" fill="#8ea1c2" font-size="11" text-anchor="middle">${fmtTimeLocal(pts[i].t)}</text>`)
    .join("");

  const dots = pts
    .map((p, i) => `<circle cx="${xOf(i).toFixed(1)}" cy="${yOf(Number(p.total_equity || 100)).toFixed(1)}" r="${i === pts.length - 1 ? 4.5 : 2.5}" fill="${strokeColor}"><title>${fmtTimeLocal(p.t)} | 总净值 $${Number(p.total_equity).toFixed(2)} (B1 ${fmtSignedUsd(p.b1_pnl)}, B3 ${fmtSignedUsd(p.b3_pnl)}, A4 ${fmtSignedUsd(p.a4_pnl)})</title></circle>`)
    .join("");

  wrap.innerHTML = `
    <svg class="equity-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
      <defs>
        <linearGradient id="eqGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${strokeColor}" stop-opacity="0.28" />
          <stop offset="100%" stop-color="${strokeColor}" stop-opacity="0.01" />
        </linearGradient>
      </defs>
      ${gridSvg}
      <line x1="${padL}" y1="${y100.toFixed(1)}" x2="${W - padR}" y2="${y100.toFixed(1)}" stroke="#f59e0b" stroke-width="1" stroke-dasharray="5,4" opacity="0.7" />
      <path d="${areaPath}" fill="url(#eqGrad)" />
      <path d="${linePath}" fill="none" stroke="${strokeColor}" stroke-width="2.5" stroke-linejoin="round" />
      ${dots}
      ${xLabels}
    </svg>
  `;
}

function renderHeaderAndKpis() {
  const { b1, b3, a4, paper, refreshing = {}, server_time, autopilot = {} } = DATA;
  const isBusy = refreshing.b1 || refreshing.b3 || refreshing.a4;
  const pill = $("syncStatus");
  pill.classList.toggle("loading", isBusy);

  if (IS_STATIC_MODE) {
    $("syncText").textContent = `☁️ 云端快照 · ${fmtTimeLocal(server_time)}`;
    const banner = $("modeBanner");
    banner.style.display = "flex";
    banner.innerHTML = `<div><strong>☁️ GitHub Actions 24h 自动托管模式</strong> · 已累计自动巡检 <strong>${autopilot.total_runs || 0}</strong> 轮 · 最近更新：${fmtTimeLocal(server_time)}（每 30 分钟云端自动扫描、风控模拟下单并自动结算）</div>`;
  } else if (isBusy) {
    const mods = ["b1", "b3", "a4"].filter((m) => refreshing[m]).map((m) => m.toUpperCase()).join("/");
    $("syncText").textContent = `实盘拉取中 (${mods})...`;
  } else {
    $("syncText").textContent = `本地实时 · ${fmtTimeLocal(server_time)}`;
  }

  const b1Count = (b1.verified_signals || []).length;
  const b3Ok = (b3.sources || []).filter((s) => s.status === "OK").length;
  const b3Total = (b3.sources || []).length || 6;
  const b3Quant = (b3.quant_signals || []).length;
  const a4Safe = a4.safe_count || 0;
  const mmSim = a4.mm_sim || {};
  const mmSlots = Object.keys(mmSim.active_slots || {}).length;

  $("badgeB1").textContent = b1Count;
  $("badgeB3").textContent = b3Quant + (b3.recent_alerts || []).length;
  $("badgeA4").textContent = a4Safe;
  const smCount = (DATA.smart_money && DATA.smart_money.tracked_count) || 0;
  if ($("badgeSmart")) $("badgeSmart").textContent = smCount;

  const combinedEq = Number(autopilot.combined_equity_usd || paper.equity_usd || 100);
  const sp = autopilot.strategy_pnl || { b1: 0, b3: 0, a4: 0 };
  $("kpiEquity").textContent = `$${combinedEq.toFixed(2)}`;
  $("kpiEquity").className = "kpi-value " + (combinedEq > 100 ? "text-green" : combinedEq < 100 ? "text-red" : "");
  const wr = paper.win_rate_pct !== null && paper.win_rate_pct !== undefined ? ` · 胜率 ${paper.win_rate_pct}%` : "";
  $("kpiPnlMeta").textContent = `B1 ${fmtSignedUsd(sp.b1)} · B3 ${fmtSignedUsd(sp.b3)} · A4 ${fmtSignedUsd(sp.a4)}${wr}`;

  $("kpiB1Count").textContent = `${b1Count} 个`;
  $("kpiB1Meta").textContent = `覆盖 ${b1.cities_analyzed || 0} 城市 · 已拦截 ${b1.traps_caught || 0} 个偏差陷阱`;

  $("kpiB3Count").textContent = `${b3Ok} / ${b3Total}`;
  $("kpiB3Meta").textContent = `Ornn 算力量化 ${b3Quant} 信号 · 告警 ${(b3.recent_alerts || []).length} 条`;

  $("kpiA4Count").textContent = `${a4Safe} 绿灯`;
  $("kpiA4Meta").textContent = `自动做市 ${mmSlots} 槽 · 成交 ${mmSim.total_fills || 0} 次 · 熔断保护 ${mmSim.kill_saves || 0} 次`;

  $("autopilotMeta").textContent = `累计自动运行 ${autopilot.total_runs || 0} 轮 · 净值采样 ${(DATA.equity_curve || []).length} 个点 · 模拟持仓 ${paper.open_count || 0} 单 (胜 ${paper.won_count || 0} / 负 ${paper.lost_count || 0})`;
  $("strategyPkPills").innerHTML = `
    <span class="pill ${sp.b1 >= 0 ? "pill-a" : "pill-kill"}">B1 天气：${fmtSignedUsd(sp.b1)}</span>
    <span class="pill ${sp.b3 >= 0 ? "pill-b" : "pill-kill"}">B3 官方量化：${fmtSignedUsd(sp.b3)}</span>
    <span class="pill ${sp.a4 >= 0 ? "pill-safe" : "pill-kill"}">A4 自动做市：${fmtSignedUsd(sp.a4)}</span>
  `;
}

function renderOverview() {
  const { b1, b3, a4, equity_curve, v4 } = DATA;
  const hasV4 = Boolean(v4 && v4.summary);

  // Render Champion v3 vs Challenger v4 side-by-side PK cards
  if (hasV4) {
    const s4 = v4.summary;
    const v3r = DATA.pnl_report || {};
    const v4r = v4.pnl_report || {};
    const alpha = Number(s4.alpha_v4_vs_v3_pct || 0);
    const alphaBadge = alpha > 0.05
      ? `<span class="pill pill-safe">🟢 v4 暂时领先 ${alpha >= 0 ? "+" : ""}${alpha.toFixed(2)}%</span>`
      : alpha < -0.05
      ? `<span class="pill pill-a">🔵 v3 暂时领先 ${(alpha * -1).toFixed(2)}%</span>`
      : `<span class="pill pill-neutral">⚪ 同起跑线持平 (0.00%)</span>`;

    $("versionPkHeader").style.display = "flex";
    $("versionPkGrid").style.display = "grid";
    $("versionPkMeta").textContent = `自 ${fmtTimeLocal(v4.meta && v4.meta.started_at)} 起平行运行 ｜ v3 锚定 $${Number(s4.v3_anchor_equity_usd || 100).toFixed(2)} ｜ v4 独立本金 $100.00`;
    $("versionPkAlphaPill").innerHTML = alphaBadge;

    const v3EffWr = v3r.effective_win_rate_pct !== null && v3r.effective_win_rate_pct !== undefined ? `${v3r.effective_win_rate_pct}%` : "-";
    const v4EffWr = v4r.effective_win_rate_pct !== null && v4r.effective_win_rate_pct !== undefined ? `${v4r.effective_win_rate_pct}%` : "-";
    const v3Sync = Number(s4.v3_synced_return_pct || 0);
    const v4Ret = Number(s4.v4_return_pct || 0);

    $("versionPkGrid").innerHTML = `
      <div class="pk-card">
        <div class="pk-head">
          <div class="pk-title">🔵 冠军版 v3（冻结原逻辑）</div>
          <span class="pill pill-a">Tag: v3.0-champion</span>
        </div>
        <div class="pk-metrics">
          <div><div class="m-lbl">当前净值</div><div class="m-val text-cyan">$${Number(v3r.total_equity_usd || s4.v3_current_equity_usd || 100).toFixed(2)}</div></div>
          <div><div class="m-lbl">同期收益率</div><div class="m-val ${v3Sync >= 0 ? "text-green" : "text-red"}">${v3Sync >= 0 ? "+" : ""}${v3Sync.toFixed(2)}%</div></div>
          <div><div class="m-lbl">最大回撤</div><div class="m-val text-amber">-${Number(v3r.max_drawdown_pct || 0).toFixed(2)}%</div></div>
          <div><div class="m-lbl">准结算胜率</div><div class="m-val">${v3EffWr}</div></div>
          <div><div class="m-lbl">盈亏比 (PF)</div><div class="m-val">${v3r.profit_factor ? Number(v3r.profit_factor).toFixed(2) : "-"}</div></div>
          <div><div class="m-lbl">含 A4 做市</div><div class="m-val">是 (3槽)</div></div>
        </div>
      </div>
      <div class="pk-card challenger">
        <div class="pk-head">
          <div class="pk-title">🟢 挑战者版 v4（5项升级影子盘）</div>
          <span class="pill pill-safe">独立本金 $100</span>
        </div>
        <div class="pk-metrics">
          <div><div class="m-lbl">独立净值</div><div class="m-val text-green">$${Number(s4.v4_equity_usd || 100).toFixed(2)}</div></div>
          <div><div class="m-lbl">累计收益率</div><div class="m-val ${v4Ret >= 0 ? "text-green" : "text-red"}">${v4Ret >= 0 ? "+" : ""}${v4Ret.toFixed(2)}%</div></div>
          <div><div class="m-lbl">最大回撤</div><div class="m-val text-amber">-${Number(v4r.max_drawdown_pct || 0).toFixed(2)}%</div></div>
          <div><div class="m-lbl">准结算胜率</div><div class="m-val">${v4EffWr}</div></div>
          <div><div class="m-lbl">盈亏比 (PF)</div><div class="m-val">${v4r.profit_factor ? Number(v4r.profit_factor).toFixed(2) : "-"}</div></div>
          <div><div class="m-lbl">自动止盈(≥95¢)</div><div class="m-val text-cyan">${Number(v4.tp_total || 0)} 笔</div></div>
        </div>
      </div>
    `;

    const vetoed = v4.vetoed_b1 || [];
    if (vetoed.length) {
      $("v4VetoStrip").style.display = "block";
      $("v4VetoStrip").innerHTML = `
        <div><strong>🛡️ v4 本轮风控拦截 ${vetoed.length} 个候选信号</strong>（NWS反向否决 / 过早入场 / 融合优势不足 / YES高门槛）：</div>
        <div class="veto-list">${vetoed.map((v) => `<span class="pill pill-trap">${esc(v.side)} @${(Number(v.ask) * 100).toFixed(0)}¢ · ${esc(v.title.slice(0, 32))} — ${esc(v.reason)}</span>`).join("")}</div>
      `;
    } else {
      $("v4VetoStrip").style.display = "none";
    }
  } else {
    $("versionPkHeader").style.display = "none";
    $("versionPkGrid").style.display = "none";
    $("v4VetoStrip").style.display = "none";
  }

  // Render chart according to selected mode
  if (chartMode === "compare" && hasV4) {
    renderCompareChart(v4.comparison_curve || []);
  } else if (chartMode === "v4_equity" && hasV4) {
    renderEquityChart(v4.equity_curve || [], "v4 独立净值 ($)");
  } else {
    renderEquityChart(equity_curve || [], "v3 冠军版历史净值 ($)");
  }

  // Select active ledger & PnL report based on ledgerVer toggle (v3 vs v4)
  const activeVer = ledgerVer === "v4" && hasV4 ? "v4" : "v3";
  const paper = activeVer === "v4" ? v4.paper : DATA.paper;
  const pnl_report = activeVer === "v4" ? v4.pnl_report : DATA.pnl_report;

  // Render 6-metric PnL risk strip & daily PnL table
  if (pnl_report) {
    const rPnl = Number(pnl_report.realized_pnl_usd || 0);
    const uPnl = Number(pnl_report.unrealized_pnl_usd || 0);
    const effWr = pnl_report.effective_win_rate_pct !== null && pnl_report.effective_win_rate_pct !== undefined
      ? `${pnl_report.effective_win_rate_pct}%`
      : "-";
    const pf = pnl_report.profit_factor !== null && pnl_report.profit_factor !== undefined
      ? Number(pnl_report.profit_factor).toFixed(2)
      : "-";
    $("pnlRiskStrip").innerHTML = `
      <div class="pnl-metric"><div class="m-lbl">${activeVer.toUpperCase()} 已实现盈亏</div><div class="m-val ${rPnl >= 0 ? "text-green" : "text-red"}">${fmtSignedUsd(rPnl)}</div></div>
      <div class="pnl-metric"><div class="m-lbl">${activeVer.toUpperCase()} 浮动盈亏</div><div class="m-val ${uPnl >= 0 ? "text-green" : "text-red"}">${fmtSignedUsd(uPnl)}</div></div>
      <div class="pnl-metric"><div class="m-lbl">历史最高净值</div><div class="m-val text-cyan">$${Number(pnl_report.peak_equity_usd || 100).toFixed(2)}</div></div>
      <div class="pnl-metric"><div class="m-lbl">最大回撤</div><div class="m-val text-amber">-${Number(pnl_report.max_drawdown_pct || 0).toFixed(2)}%</div></div>
      <div class="pnl-metric"><div class="m-lbl">准结算胜率</div><div class="m-val text-green">${effWr} <span class="muted" style="font-size:10px;">(锁胜${pnl_report.near_settled_won || 0})</span></div></div>
      <div class="pnl-metric"><div class="m-lbl">盈亏比 (PF)</div><div class="m-val">${pf}</div></div>
    `;

    const days = pnl_report.daily_pnl || [];
    $("dailyPnlBody").innerHTML = days.length
      ? days
          .map((d) => {
            const p = Number(d.day_pnl_usd || 0);
            const ret = Number(d.day_return_pct || 0);
            return `
              <tr>
                <td><strong>${esc(d.date)}</strong></td>
                <td>$${Number(d.open_equity).toFixed(2)}</td>
                <td><strong>$${Number(d.close_equity).toFixed(2)}</strong></td>
                <td class="${p > 0 ? "text-green" : p < 0 ? "text-red" : ""}"><strong>${fmtSignedUsd(p)}</strong></td>
                <td class="${ret > 0 ? "text-green" : ret < 0 ? "text-red" : ""}">${ret > 0 ? "+" : ""}${ret.toFixed(2)}%</td>
                <td class="muted">$${Number(d.high_equity).toFixed(2)} / $${Number(d.low_equity).toFixed(2)}</td>
                <td>${d.runs} 轮</td>
                <td>${d.trades_opened} / <span class="text-green">${d.trades_won}</span> / <span class="text-red">${d.trades_lost}</span></td>
              </tr>
            `;
          })
          .join("")
      : '<tr><td colspan="8" class="empty-cell">暂无每日台账</td></tr>';
  }

  const cards = [];
  for (const s of (b1.verified_signals || []).slice(0, 2)) {
    const payload = JSON.stringify({
      strategy: "B1_WEATHER_V3",
      market_id: s.market_id,
      title: `${s.event_title} [${s.bucket}]`,
      side: s.side,
      entry_ask: s.clob_ask,
      size_usd: s.kelly_usd,
      meta: { event_title: s.event_title, grade: s.grade },
    });
    cards.push(`
      <div class="sig-card">
        <div class="sig-head">
          <div><span class="pill pill-a">B1 天气 v3</span> ${s.is_city_top_pick ? '<span class="pill pill-aplus">★ 单城首选</span>' : ""}</div>
          ${gradeBadge(s.grade)}
        </div>
        <div class="sig-title">${esc(s.event_title)}</div>
        <div class="muted">档位 <strong>${esc(s.bucket)}</strong> · <strong class="${s.side === "YES" ? "text-green" : "text-red"}">${s.side}</strong> · 站点 ${esc(s.icao)} (偏差 ${s.station_bias >= 0 ? "+" : ""}${s.station_bias}°${s.unit}, σ=${s.dress_sigma})</div>
        <div class="sig-metrics">
          <div><div class="m-lbl">高斯校准概率</div><div class="m-val text-cyan">${(s.cal_prob * 100).toFixed(1)}%</div></div>
          <div><div class="m-lbl">盘口卖价</div><div class="m-val">${(s.clob_ask * 100).toFixed(1)}¢</div></div>
          <div><div class="m-lbl">净优势</div><div class="m-val text-green">+${s.net_edge_pct}%</div></div>
        </div>
        <div class="sig-foot">
          <span>CLOB深度 ${fmtUsd(s.clob_depth_usd)} · 凯利 $${s.kelly_usd}</span>
          <button class="btn btn-buy local-only" data-trade='${esc(payload)}'>模拟买入 $${s.kelly_usd}</button>
        </div>
      </div>
    `);
  }

  for (const q of (b3.quant_signals || []).slice(0, 2)) {
    const payload = JSON.stringify({
      strategy: "B3_ORNN_QUANT",
      market_id: q.market_id,
      title: `${q.event_title} [${q.label}]`,
      side: q.side,
      entry_ask: q.clob_ask,
      size_usd: q.kelly_usd,
      meta: { event_title: q.event_title },
    });
    cards.push(`
      <div class="sig-card">
        <div class="sig-head">
          <span class="pill pill-b">B3 算力量化</span>
          <span class="pill pill-safe">${esc(q.spot_info)}</span>
        </div>
        <div class="sig-title">${esc(q.event_title)}</div>
        <div class="muted">档位 <strong>${esc(q.label)}</strong> · 方向 <strong class="${q.side === "YES" ? "text-green" : "text-red"}">${q.side}</strong></div>
        <div class="sig-metrics">
          <div><div class="m-lbl">保守理论概率</div><div class="m-val text-cyan">${(q.model_prob * 100).toFixed(1)}%</div></div>
          <div><div class="m-lbl">盘口卖价</div><div class="m-val">${(q.clob_ask * 100).toFixed(1)}¢</div></div>
          <div><div class="m-lbl">保守净优势</div><div class="m-val text-green">+${q.net_edge_pct}%</div></div>
        </div>
        <div class="sig-foot">
          <span>CLOB深度 ${fmtUsd(q.clob_depth_usd)}</span>
          <button class="btn btn-buy local-only" data-trade='${esc(payload)}'>模拟买入 $${q.kelly_usd}</button>
        </div>
      </div>
    `);
  }

  for (const m of (a4.markets || []).filter((x) => x.kill_status === "SAFE_MM").slice(0, 2)) {
    cards.push(`
      <div class="sig-card">
        <div class="sig-head">
          <span class="pill pill-safe">A4 自动做市</span>
          ${killBadge(m.kill_status)}
        </div>
        <div class="sig-title">${esc(m.question)}</div>
        <div class="sig-metrics">
          <div><div class="m-lbl">当前点差</div><div class="m-val text-cyan">${m.spread_cents}¢</div></div>
          <div><div class="m-lbl">建议双边挂单</div><div class="m-val">${(m.suggested_bid * 100).toFixed(0)}/${(m.suggested_ask * 100).toFixed(0)}¢</div></div>
          <div><div class="m-lbl">24h成交</div><div class="m-val">${fmtUsd(m.vol24)}</div></div>
        </div>
        <div class="sig-foot">
          <span>1h波动 ${m.move_1h >= 0 ? "+" : ""}${m.move_1h}% · 距结算 ${m.hours_left}h</span>
          <button class="btn btn-sm btn-ghost" onclick="switchTab('a4')">看做市面板 →</button>
        </div>
      </div>
    `);
  }

  $("overviewHighlights").innerHTML = cards.length
    ? cards.join("")
    : '<div class="card muted">暂无高置信精选信号，系统正在持续监控中...</div>';

  const strats = Object.entries(paper.by_strategy || {});
  $("stratSummary").innerHTML = strats
    .map(([k, v]) => {
      const pnl = Number(v.realized_pnl || 0) + Number(v.unrealized_pnl || 0);
      return `<div class="strat-box"><strong>${esc(k)}</strong> · 持仓 ${v.open} / 胜 ${v.won} / 负 ${v.lost} · 总盈亏 <strong class="${pnl >= 0 ? "text-green" : "text-red"}">${fmtSignedUsd(pnl)}</strong></div>`;
    })
    .join("");

  const trades = paper.trades || [];
  if (!trades.length) {
    $("paperTableBody").innerHTML = '<tr><td colspan="9" class="empty-cell">暂无模拟持仓</td></tr>';
  } else {
    $("paperTableBody").innerHTML = trades
      .map((t) => {
        const isOpen = t.status === "OPEN";
        const pnl = isOpen ? Number(t.unrealized_pnl_usd || 0) : Number(t.pnl_usd || 0);
        const mp = Number(t.mark_price ?? 0.5);
        const exitR = String((t.meta && t.meta.exit_reason) || "");
        const stBadge =
          t.status === "WON" && exitR.startsWith("TAKE_PROFIT_")
            ? `<span class="pill pill-aplus">自动止盈(${esc(exitR.replace("TAKE_PROFIT_", ""))})</span>`
            : t.status === "WON"
            ? '<span class="pill pill-safe">已结算 · 胜</span>'
            : t.status === "LOST"
            ? '<span class="pill pill-kill">已结算 · 负</span>'
            : mp >= 0.98
            ? '<span class="pill pill-aplus">锁胜待结算</span>'
            : mp <= 0.02
            ? '<span class="pill pill-kill">锁负待结算</span>'
            : '<span class="pill pill-a">持仓中</span>';
        const autoTag = t.meta && t.meta.auto ? ' <span class="pill pill-aplus">自动</span>' : "";
        const reasonTxt = buildTradeReason(t);
        return `
          <tr>
            <td>${fmtTimeLocal(t.opened_at)}</td>
            <td><span class="pill pill-neutral">${esc(t.strategy)}</span>${autoTag}</td>
            <td><div>${esc(t.title)}</div><div class="trade-reason">白盒依据：${esc(reasonTxt)}</div></td>
            <td><strong class="${t.side === "YES" ? "text-green" : "text-red"}">${t.side}</strong></td>
            <td>${(Number(t.entry_ask) * 100).toFixed(1)}¢</td>
            <td>${t.mark_price !== undefined ? (Number(t.mark_price) * 100).toFixed(1) + "¢" : "-"}</td>
            <td>$${Number(t.size_usd).toFixed(2)}</td>
            <td class="${pnl > 0 ? "text-green" : pnl < 0 ? "text-red" : ""}"><strong>${fmtSignedUsd(pnl)}</strong></td>
            <td>${stBadge}</td>
          </tr>
        `;
      })
      .join("");
  }
}

function renderB1() {
  const { b1 } = DATA;
  const signals = b1.verified_signals || [];
  $("b1SignalCards").innerHTML = signals.length
    ? signals
        .map((s) => {
          const payload = JSON.stringify({
            strategy: "B1_WEATHER_V3",
            market_id: s.market_id,
            title: `${s.event_title} [${s.bucket}]`,
            side: s.side,
            entry_ask: s.clob_ask,
            size_usd: s.kelly_usd,
            meta: { event_title: s.event_title, grade: s.grade, cal_prob: s.cal_prob },
          });
          const nwsTxt = s.nws_high !== null && s.nws_high !== undefined ? `NWS ${s.nws_high}°${s.unit}` : "非美站点";
          return `
            <div class="sig-card">
              <div class="sig-head">
                <div>${gradeBadge(s.grade)} ${s.is_city_top_pick ? '<span class="pill pill-aplus">★ 首选</span>' : ""} <span class="pill pill-neutral">${esc(s.icao)}</span></div>
                <span class="muted">${esc(s.local_time)}</span>
              </div>
              <div class="sig-title">${esc(s.event_title)}</div>
              <div class="muted">档位 <strong>${esc(s.bucket)}</strong> · <strong class="${s.side === "YES" ? "text-green" : "text-red"}">${s.side}</strong> · ${nwsTxt} · 跑道偏差 ${s.station_bias >= 0 ? "+" : ""}${s.station_bias}°${s.unit} · 平滑 σ=${s.dress_sigma}</div>
              <div class="sig-metrics">
                <div><div class="m-lbl">高斯校准 (原始)</div><div class="m-val text-cyan">${(s.cal_prob * 100).toFixed(1)}% <span class="muted" style="font-size:11px;">(${(s.raw_prob * 100).toFixed(0)}%)</span></div></div>
                <div><div class="m-lbl">CLOB实盘卖价</div><div class="m-val">${(s.clob_ask * 100).toFixed(1)}¢</div></div>
                <div><div class="m-lbl">净优势</div><div class="m-val text-green">+${s.net_edge_pct}%</div></div>
              </div>
              <div class="sig-foot">
                <span>深度 ${fmtUsd(s.clob_depth_usd)} · 实测高 ${esc(s.obs_max)}</span>
                <button class="btn btn-buy local-only" data-trade='${esc(payload)}'>模拟买入 $${s.kelly_usd}</button>
              </div>
            </div>
          `;
        })
        .join("")
    : '<div class="card muted">经 v3 高斯平滑去过度自信后，当前暂无 ≥8% 净优势且深度充足的天气信号（这是好事，避免低质量硬冲）。</div>';

  let cities = b1.cities || [];
  if (b1Filter === "signal") cities = cities.filter((c) => (c.signals || []).length > 0);
  if (b1Filter === "trap") cities = cities.filter((c) => (c.traps_caught || 0) > 0);
  if (b1Filter === "us") cities = cities.filter((c) => c.nws_high !== null && c.nws_high !== undefined);

  $("b1CityCards").innerHTML = cities.length
    ? cities
        .map((c) => {
          const activeBuckets = (c.buckets || []).filter((b) => b.cal_prob >= 0.015 || b.raw_prob >= 0.015 || b.market_mid >= 0.03);
          const rowsHtml = activeBuckets
            .map((b) => {
              const rawW = Math.min(100, Math.round(b.raw_prob * 100));
              const calW = Math.min(100, Math.round(b.cal_prob * 100));
              const mktLeft = Math.min(98, Math.round(b.market_mid * 100));
              const trapTag = b.trap_note ? `<span class="pill pill-trap" style="margin-left:4px;">${esc(b.trap_note)}</span>` : "";
              return `
                <div class="bucket-row">
                  <div class="bucket-lbl">${esc(b.label)}</div>
                  <div class="bar-track" title="原始 ${(b.raw_prob * 100).toFixed(0)}% | 高斯校准 ${(b.cal_prob * 100).toFixed(0)}% | 盘口 ${(b.market_mid * 100).toFixed(0)}%">
                    <div class="bar-raw" style="width:${rawW}%"></div>
                    <div class="bar-cal" style="width:${calW}%"></div>
                    <div class="bar-mkt-marker" style="left:${mktLeft}%"></div>
                  </div>
                  <div class="bucket-nums">校<strong class="text-cyan">${(b.cal_prob * 100).toFixed(0)}%</strong> / 盘<strong class="text-amber">${(b.market_mid * 100).toFixed(0)}%</strong>${trapTag}</div>
                </div>
              `;
            })
            .join("");

          return `
            <div class="card">
              <div class="sig-head">
                <div>
                  <div class="sig-title">${esc(c.event_title)}</div>
                  <div class="muted">站点 ${esc(c.icao)} · 当地 ${esc(c.local_time)} · 24h ${fmtUsd(c.vol24)} · 高斯平滑 σ=${c.dress_sigma ?? "-"}°${c.unit}</div>
                </div>
                <div>
                  ${c.traps_caught > 0 ? `<span class="pill pill-trap">拦截 ${c.traps_caught} 陷阱</span>` : ""}
                  ${(c.signals || []).length > 0 ? `<span class="pill pill-aplus">${c.signals.length} 信号</span>` : ""}
                </div>
              </div>
              <div class="city-meta-grid">
                <div><div class="m-lbl">高温加权站点偏差</div><div class="m-val ${Math.abs(c.station_bias) >= 1.5 ? "text-amber" : "text-cyan"}">${c.station_bias >= 0 ? "+" : ""}${c.station_bias}°${c.unit} <span class="muted" style="font-size:10px;">(n=${c.bias_samples})</span></div></div>
                <div><div class="m-lbl">原始 → 校准均温</div><div class="m-val">${c.raw_ens_mean ?? "-"} → <span class="text-cyan">${c.cal_mean ?? "-"}°${c.unit}</span></div></div>
                <div><div class="m-lbl">NWS 官方高点</div><div class="m-val">${c.nws_high !== null && c.nws_high !== undefined ? c.nws_high + "°" + c.unit : "非美站点"}</div></div>
                <div><div class="m-lbl">METAR 今日实测高</div><div class="m-val">${esc(c.obs_max)}</div></div>
              </div>
              <div class="bucket-list">${rowsHtml || '<div class="muted">暂无活跃概率档位</div>'}</div>
            </div>
          `;
        })
        .join("")
    : '<div class="card muted">当前筛选条件下无城市数据</div>';
}

function renderB3() {
  const { b3 } = DATA;
  const quants = b3.quant_signals || [];
  $("b3QuantCards").innerHTML = quants.length
    ? quants
        .map((q) => {
          const payload = JSON.stringify({
            strategy: "B3_ORNN_QUANT",
            market_id: q.market_id,
            title: `${q.event_title} [${q.label}]`,
            side: q.side,
            entry_ask: q.clob_ask,
            size_usd: q.kelly_usd,
            meta: { event_title: q.event_title },
          });
          return `
            <div class="sig-card">
              <div class="sig-head">
                <span class="pill pill-b">Ornn 亚洲期权定价</span>
                <span class="pill pill-safe">${esc(q.spot_info)}</span>
              </div>
              <div class="sig-title">${esc(q.event_title)}</div>
              <div class="muted">档位 <strong>${esc(q.label)}</strong> · 方向 <strong class="${q.side === "YES" ? "text-green" : "text-red"}">${q.side}</strong></div>
              <div class="sig-metrics">
                <div><div class="m-lbl">保守理论概率</div><div class="m-val text-cyan">${(q.model_prob * 100).toFixed(1)}%</div></div>
                <div><div class="m-lbl">CLOB卖价</div><div class="m-val">${(q.clob_ask * 100).toFixed(1)}¢</div></div>
                <div><div class="m-lbl">保守净优势</div><div class="m-val text-green">+${q.net_edge_pct}%</div></div>
              </div>
              <div class="sig-foot">
                <span>CLOB深度 ${fmtUsd(q.clob_depth_usd)}</span>
                <button class="btn btn-buy local-only" data-trade='${esc(payload)}'>模拟买入 $${q.kelly_usd}</button>
              </div>
            </div>
          `;
        })
        .join("")
    : '<div class="card muted">当前 Ornn B300/H100 盘口与实测租金指数基本一致，暂无 ≥8% 保守错价。</div>';

  const alerts = b3.recent_alerts || [];
  $("b3AlertFeed").innerHTML = alerts.length
    ? alerts
        .map(
          (a) => `
          <div class="alert-item">
            <span class="pill ${a.level === "HIGH" ? "pill-kill" : a.level === "WARN" ? "pill-warn" : "pill-neutral"}">${a.level === "HIGH" ? "重要变更" : a.level === "WARN" ? "盘口异动" : "常规更新"}</span>
            <span class="muted">${fmtTimeLocal(a.timestamp)}</span>
            <strong>${esc(a.source_name)}</strong>
            <span>${esc(a.message)}</span>
          </div>
        `
        )
        .join("")
    : '<div class="muted">官方源目前运行平稳，暂未触发高优先级变更告警。</div>';

  $("b3SourceCards").innerHTML = (b3.sources || [])
    .map((s) => {
      let detailHtml = "";
      if (s.metrics && s.metrics.top5 && s.metrics.top5.length) {
        detailHtml = `<div class="mini-list">${s.metrics.top5
          .map((c) => `<div class="mini-item"><span>#${c.rank} <strong>${esc(c.name)}</strong> (${esc(c.ticker)})</span><strong class="text-cyan">${esc(c.cap_display)}</strong></div>`)
          .join("")}</div>`;
      } else if (s.metrics && s.metrics.headlines && s.metrics.headlines.length) {
        detailHtml = `<div class="mini-list">${s.metrics.headlines
          .slice(0, 3)
          .map((h) => `<div class="mini-item"><span>${h.critical ? '<span class="pill pill-kill" style="margin-right:4px;">关键</span>' : ""}${esc(h.title)}</span><span class="muted" style="white-space:nowrap;">${esc((h.pub_date || "").slice(5, 16))}</span></div>`)
          .join("")}</div>`;
      } else if (s.metrics && s.metrics.latest_models && s.metrics.latest_models.length) {
        detailHtml = `<div class="mini-list"><div class="mini-item"><span>榜单最新收录</span><strong>${esc(s.metrics.latest_models.join(" · "))}</strong></div></div>`;
      }

      const linkedHtml = (s.linked_markets || [])
        .map((lk) => {
          const outs = (lk.top_outcomes || [])
            .slice(0, 4)
            .map((o) => {
              const mv = o.move_24h;
              const mvCls = mv > 0 ? "text-green" : mv < 0 ? "text-red" : "muted";
              return `
                <div class="outcome-row">
                  <span>${esc(o.label)}</span>
                  <div style="display:flex;align-items:center;gap:8px;">
                    <strong>${o.yes_mid}%</strong>
                    <span class="${mvCls}">24h ${mv >= 0 ? "+" : ""}${mv}%</span>
                  </div>
                </div>
              `;
            })
            .join("");
          return `<div class="linked-box"><div class="linked-title">${esc(lk.event_title)} <span class="muted">· 24h ${fmtUsd(lk.vol24)}</span></div>${outs}</div>`;
        })
        .join("");

      return `
        <div class="card">
          <div class="sig-head">
            <div><span class="pill pill-b">${esc(s.category)}</span> <span class="sig-title" style="margin-left:6px;">${esc(s.name)}</span></div>
            <span class="pill ${s.status === "OK" ? "pill-safe" : "pill-kill"}">${s.status === "OK" ? `在线 ${s.latency_ms}ms` : "异常"}</span>
          </div>
          <div class="b3-summary">${esc(s.summary)}</div>
          ${detailHtml}
          ${linkedHtml || '<div class="muted" style="margin-top:8px;">暂无匹配活跃盘口</div>'}
          <div class="sig-foot" style="margin-top:10px;">
            <a href="${esc(s.source_url)}" target="_blank" style="color:var(--cyan);text-decoration:none;">打开官方源网页 ↗</a>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderA4() {
  const { a4 } = DATA;
  const sim = a4.mm_sim || {};
  const slots = Object.values(sim.active_slots || {});
  const mmPnl = Number(sim.realized_pnl_usd || 0) + Number(sim.unrealized_pnl_usd || 0);
  $("mmSimMeta").textContent = `已实现点差 ${fmtSignedUsd(sim.realized_pnl_usd)} · 浮动 ${fmtSignedUsd(sim.unrealized_pnl_usd)} · 估算奖励 ${fmtUsd(sim.est_rewards_usd)} · 累计成交 ${sim.total_fills || 0} 次 · 熔断强平 ${sim.kill_saves || 0} 次`;

  const slotsHtml = slots.length
    ? slots
        .map(
          (sl) => `
          <div class="mini-item" style="padding:9px 10px;">
            <div>
              <div><strong>${esc(sl.question)}</strong></div>
              <div class="muted">偏斜报价 ${(sl.my_bid * 100).toFixed(1)} / ${(sl.my_ask * 100).toFixed(1)}¢ · 库存 ${sl.inv_shares} 股 (均价 ${(sl.avg_cost * 100).toFixed(1)}¢)</div>
            </div>
            <strong class="${(sl.unrealized_pnl || 0) >= 0 ? "text-green" : "text-red"}">${fmtSignedUsd(sl.unrealized_pnl)}</strong>
          </div>
        `
        )
        .join("")
    : '<div class="muted">当前无活跃自动做市槽位（会在下次自动托管检测到绿灯宽点差盘口时自动开启）</div>';

  const eventsHtml = (sim.events || [])
    .slice(-8)
    .reverse()
    .map(
      (ev) => `
      <div class="mini-item">
        <span><span class="pill ${ev.type === "KILL_FLATTEN" ? "pill-kill" : ev.type === "MAKER_SELL" ? "pill-safe" : "pill-a"}">${esc(ev.type)}</span> ${esc(ev.question)} · ${esc(ev.detail || "")}</span>
        <span class="muted">${fmtTimeLocal(ev.t)}</span>
      </div>
    `
    )
    .join("");

  $("a4SimPanel").innerHTML = `
    <div class="card">
      <div class="sig-head"><div class="sig-title">活跃做市槽位 (${slots.length}/3)</div><strong class="${mmPnl >= 0 ? "text-green" : "text-red"}">总做市盈亏 ${fmtSignedUsd(mmPnl)}</strong></div>
      <div class="mini-list">${slotsHtml}</div>
    </div>
    <div class="card">
      <div class="sig-head"><div class="sig-title">自动做市成交 &amp; 熔断强平流水</div><span class="muted">Avellaneda-Stoikov 库存偏斜</span></div>
      <div class="mini-list">${eventsHtml || '<div class="muted">暂无做市流水</div>'}</div>
    </div>
  `;

  let mkts = a4.markets || [];
  if (a4Filter !== "all") mkts = mkts.filter((m) => m.kill_status === a4Filter);

  $("a4MarketCards").innerHTML = mkts.length
    ? mkts
        .map((m) => {
          const maxUsd = Math.max(1, ...(m.top_bids || []).map((x) => x.usd), ...(m.top_asks || []).map((x) => x.usd));
          const bidsHtml = (m.top_bids || [])
            .map((b) => `<div class="ob-row ob-bid"><div class="ob-bar" style="width:${Math.min(100, Math.round((b.usd / maxUsd) * 100))}%"></div><span class="text-green">${(b.price * 100).toFixed(1)}¢</span><span>$${b.usd.toFixed(0)}</span></div>`)
            .join("");
          const asksHtml = (m.top_asks || [])
            .map((a) => `<div class="ob-row ob-ask"><div class="ob-bar" style="width:${Math.min(100, Math.round((a.usd / maxUsd) * 100))}%"></div><span class="text-red">${(a.price * 100).toFixed(1)}¢</span><span>$${a.usd.toFixed(0)}</span></div>`)
            .join("");
          const triggersHtml = (m.triggers || [])
            .map((t) => `<span class="pill ${t.level === "KILL" ? "pill-kill" : t.level === "WARN" ? "pill-warn" : "pill-safe"}">${esc(t.rule)}：${esc(t.detail)}</span>`)
            .join("");

          return `
            <div class="card">
              <div class="sig-head">
                <div>${killBadge(m.kill_status)} ${m.rewards_max_spread > 0 ? '<span class="pill pill-a" style="margin-left:4px;">有官方做市奖励</span>' : ""}</div>
                <span class="muted">剩余 ${m.hours_left}h · 24h ${fmtUsd(m.vol24)}</span>
              </div>
              <div class="sig-title" style="margin-top:8px;">${esc(m.question)}</div>
              <div class="sig-metrics" style="margin-top:10px;">
                <div><div class="m-lbl">盘口点差</div><div class="m-val text-cyan">${m.spread_cents}¢</div></div>
                <div><div class="m-lbl">建议双边挂单</div><div class="m-val">${(m.suggested_bid * 100).toFixed(1)} / ${(m.suggested_ask * 100).toFixed(1)}¢</div></div>
                <div><div class="m-lbl">单轮吃差</div><div class="m-val text-green">+${m.capture_cents}¢</div></div>
              </div>
              <div class="ob-wrap">
                <div class="ob-side"><div class="ob-side-head"><span>买盘前5档</span><span>$${m.bid_depth_usd}</span></div>${bidsHtml}</div>
                <div class="ob-side"><div class="ob-side-head"><span>卖盘前5档</span><span>$${m.ask_depth_usd}</span></div>${asksHtml}</div>
              </div>
              <div class="trigger-list">${triggersHtml}</div>
              <div class="sig-foot" style="margin-top:8px;">
                <span>盘口失衡 ${m.imbalance_pct >= 0 ? "+" : ""}${m.imbalance_pct}% · 奖励门槛约 $${m.min_capital_for_reward}</span>
              </div>
            </div>
          `;
        })
        .join("")
    : '<div class="card muted">当前风控筛选条件下无盘口</div>';
}

function renderSmartMoney() {
  const sm = DATA.smart_money || {};
  const ins = sm.dna_insights || {};
  let wallets = sm.wallets || [];
  if (smartFilter !== "all") wallets = wallets.filter((w) => w.category === smartFilter);

  const avgNo = ins.avg_no_ratio_pct !== null && ins.avg_no_ratio_pct !== undefined ? `${ins.avg_no_ratio_pct}%` : "-";
  if ($("smartBanner")) {
    $("smartBanner").innerHTML = `<strong>聪明钱追踪（Smart Money Lab）：</strong>已筛选 <strong>${sm.tracked_count || 0}</strong> 个高 ROI 顶级钱包（平均 ROI <strong>${Number(ins.avg_roi_pct || 0).toFixed(1)}%</strong> · 平均 NO 方向占比 <strong>${avgNo}</strong> · 主流风格 <strong>${esc(ins.dominant_style || "-")}</strong>）。连续追踪 30 天即可验证真实持久胜率并反推其交易 DNA。`;
  }
  if ($("smartMeta")) {
    $("smartMeta").textContent = `最近同步：${sm.updated_at_cn || fmtTimeLocal(sm.updated_at)} · 每轮托管自动沉淀 30 天跟踪库 (data/smart_money/tracker.json)`;
  }

  $("smartMoneyCards").innerHTML = wallets.length
    ? wallets
        .map((w) => {
          const dna = w.dna || {};
          const noTxt = dna.no_ratio_pct !== null && dna.no_ratio_pct !== undefined ? `NO占比 ${dna.no_ratio_pct.toFixed(0)}%` : "NO占比 -";
          const avgTxt = dna.avg_entry_cents !== null && dna.avg_entry_cents !== undefined ? `均买价 ${dna.avg_entry_cents.toFixed(0)}¢` : "均买价 -";
          const chg = Number(w.pnl_change_since_tracked || 0);
          const chgTxt = chg > 0 ? `+$${chg.toLocaleString()}` : chg < 0 ? `-$${Math.abs(chg).toLocaleString()}` : "$0";
          const posHtml = (w.active_positions || [])
            .map(
              (p) => `
              <div class="sm-pos-row">
                <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
                  <span class="pill ${String(p.outcome).toLowerCase() === "no" ? "pill-trap" : "pill-a"}">${esc(p.outcome)}</span>
                  ${esc(p.title)}
                </span>
                <span style="white-space:nowrap;">${p.avg_price}→${p.current_price}¢ · <strong>$${Number(p.current_value).toLocaleString()}</strong> <span class="${p.percent_pnl >= 0 ? "text-green" : "text-red"}">(${p.percent_pnl >= 0 ? "+" : ""}${p.percent_pnl}%)</span></span>
              </div>
            `
            )
            .join("");
          const trdHtml = (w.recent_trades || [])
            .slice(0, 3)
            .map(
              (tr) => `
              <div class="sm-pos-row">
                <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
                  <span class="pill ${tr.side === "BUY" ? "pill-safe" : "pill-neutral"}">${esc(tr.side)}</span>
                  ${esc(tr.outcome)} · ${esc(tr.title)}
                </span>
                <span class="muted" style="white-space:nowrap;">${esc(tr.time_cn)} · ${tr.price_cents}¢ ($${tr.usd})</span>
              </div>
            `
            )
            .join("");
          const catBadge = w.category === "WEATHER" ? "pill-a" : w.category === "TECH" ? "pill-b" : "pill-aplus";
          return `
            <div class="card">
              <div class="sig-head">
                <div>
                  <span class="pill ${catBadge}">${esc(w.category)} #${w.rank}</span>
                  <span class="sig-title" style="margin-left:6px;">${esc(w.user_name)}</span>
                </div>
                <a href="${esc(w.profile_url)}" target="_blank" style="color:var(--cyan);font-size:12px;text-decoration:none;">链上主页 ↗</a>
              </div>
              <div class="sig-metrics" style="margin-top:10px;">
                <div><div class="m-lbl">30天净盈利</div><div class="m-val text-green">$${Number(w.pnl_30d).toLocaleString()}</div></div>
                <div><div class="m-lbl">资金效率 (ROI)</div><div class="m-val text-cyan">${w.roi_pct}%</div></div>
                <div><div class="m-lbl">追踪 ${w.days_tracked || 1} 天变化</div><div class="m-val">${chgTxt}</div></div>
              </div>
              <div class="dna-pills">
                <span class="pill pill-safe">${esc(dna.style_tag || "-")}</span>
                <span class="pill pill-neutral">${noTxt}</span>
                <span class="pill pill-neutral">${avgTxt}</span>
                <span class="pill pill-neutral">均单 $${Number(dna.avg_trade_usd || 0).toLocaleString()}</span>
                <span class="pill pill-neutral">买${dna.buy_count || 0} / 卖${dna.sell_count || 0}</span>
              </div>
              <div class="linked-box">
                <div class="linked-title">当前重仓（前 5 笔）</div>
                <div class="mini-list" style="margin:4px 0 0;">${posHtml || '<div class="muted">暂无活跃持仓</div>'}</div>
              </div>
              <div class="linked-box">
                <div class="linked-title">最新链上买卖（近 3 笔）</div>
                <div class="mini-list" style="margin:4px 0 0;">${trdHtml || '<div class="muted">暂无近期成交</div>'}</div>
              </div>
            </div>
          `;
        })
        .join("")
    : '<div class="card muted">当前筛选赛道暂无聪明钱记录（将在下次云端托管自动拉取更新）</div>';
}

function renderAll() {
  if (!DATA) return;
  renderHeaderAndKpis();
  renderOverview();
  renderB1();
  renderB3();
  renderA4();
  renderSmartMoney();
}

async function loadOverview() {
  try {
    DATA = await fetchSnapshot();
    renderAll();
  } catch (err) {
    console.error(err);
  }
}

function switchTab(tabName) {
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabName}`));
}

window.switchTab = switchTab;

document.addEventListener("DOMContentLoaded", () => {
  $("navTabs").addEventListener("click", (e) => {
    const btn = e.target.closest(".tab");
    if (btn) switchTab(btn.dataset.tab);
  });

  $("b1Filters").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    b1Filter = chip.dataset.filter;
    $("b1Filters").querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c === chip));
    renderB1();
  });

  $("a4Filters").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    a4Filter = chip.dataset.filter;
    $("a4Filters").querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c === chip));
    renderA4();
  });

  $("smartFilters").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    smartFilter = chip.dataset.filter;
    $("smartFilters").querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c === chip));
    if (DATA) renderSmartMoney();
  });

  $("chartModeSwitch").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    chartMode = chip.dataset.mode;
    $("chartModeSwitch").querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c === chip));
    if (DATA) renderOverview();
  });

  $("ledgerVersionSwitch").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    ledgerVer = chip.dataset.ver;
    $("ledgerVersionSwitch").querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c === chip));
    if (DATA) renderOverview();
  });

  document.body.addEventListener("click", async (e) => {
    const tradeBtn = e.target.closest("[data-trade]");
    if (tradeBtn) {
      await placePaperTrade(JSON.parse(tradeBtn.dataset.trade));
    }
  });

  $("btnAutopilot").addEventListener("click", async () => {
    await apiPost("/api/autopilot");
    showToast("已启动一轮完整 v3 自动托管（刷新+建仓+结算+更新收益曲线）...");
    await loadOverview();
  });
  $("btnRefreshAll").addEventListener("click", async () => {
    await apiPost("/api/refresh?module=all");
    showToast("已触发 B1 / B3 / A4 数据刷新...");
    await loadOverview();
  });
  $("btnRefreshB1").addEventListener("click", async () => {
    await apiPost("/api/refresh?module=b1");
    showToast("正在刷新 B1 天气 v3...");
    await loadOverview();
  });
  $("btnRefreshB3").addEventListener("click", async () => {
    await apiPost("/api/refresh?module=b3");
    showToast("正在刷新 B3 官方源与算力量化...");
    await loadOverview();
  });
  $("btnRefreshA4").addEventListener("click", async () => {
    await apiPost("/api/refresh?module=a4");
    showToast("正在刷新 A4 五档盘口...");
    await loadOverview();
  });

  const handleSettle = async () => {
    showToast("正在拉取实盘估值并结算...");
    await apiPost("/api/paper/settle");
    showToast("模拟盘估值与结算已更新");
    await loadOverview();
  };
  $("btnSettlePaper").addEventListener("click", handleSettle);
  $("btnSettleTable").addEventListener("click", handleSettle);

  $("btnClearPaper").addEventListener("click", async () => {
    await apiPost("/api/paper/clear");
    showToast("模拟盘已重置为 $100");
    await loadOverview();
  });

  loadOverview();
  setInterval(loadOverview, IS_STATIC_MODE ? 60000 : 12000);
});
