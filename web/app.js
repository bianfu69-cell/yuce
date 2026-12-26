let DATA = null;
let IS_STATIC_MODE = false;
let b1Filter = "all";
let a4Filter = "all";
let chartMode = "compare";
let ledgerVer = "v3";
let smartFilter = "all";
let arenaFormFilter = "all";
let arenaStratFilter = "all";
let arenaStatusFilter = "all";
let arenaLogStrat = "all";
let arenaLogType = "all";

const $ = (id) => document.getElementById(id);

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeUrl(url) {
  const s = String(url ?? "").trim();
  return /^https:\/\/[a-zA-Z0-9.-]+/.test(s) ? esc(s) : "#";
}

function fmtNum(v, opts = {}) {
  const n = Number(v);
  if (!Number.isFinite(n)) return "0";
  return n.toLocaleString("en-US", opts);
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

function renderCompareChart(compCurve, v5CompCurve) {
  const wrap = $("equityChartWrap");
  const legend = $("chartLegend");
  const hasV5Pts = Array.isArray(v5CompCurve) && v5CompCurve.length > 0;
  if ((!compCurve || compCurve.length === 0) && !hasV5Pts) {
    legend.innerHTML = "";
    wrap.innerHTML = '<div class="muted" style="padding:28px 0;text-align:center;">尚无多版本对比采样点，等待云端首次运行后自动绘制。</div>';
    return;
  }

  const baseCurve = compCurve && compCurve.length > 0 ? compCurve : v5CompCurve;
  const pts = baseCurve.length === 1 ? [baseCurve[0], baseCurve[0]] : baseCurve;
  const W = 960;
  const H = 205;
  const padL = 56;
  const padR = 52;
  const padT = 18;
  const padB = 28;

  const v3Vals = pts.map((p) => Number(p.v3_synced_pct ?? p.v3_ret_pct ?? 0));
  const v4Vals = pts.map((p) => Number(p.v4_pct ?? p.v4_ret_pct ?? 0));
  const v5Pts = hasV5Pts ? (v5CompCurve.length === 1 ? [v5CompCurve[0], v5CompCurve[0]] : v5CompCurve) : [];
  const v5Vals = v5Pts.map((p) => Number(p.v5_ret_pct || 0));
  const allVals = [0, ...v3Vals, ...v4Vals, ...v5Vals];
  const rawMin = Math.min(...allVals);
  const rawMax = Math.max(...allVals);
  const minV = rawMin === rawMax ? rawMin - 2 : rawMin - Math.max(0.8, (rawMax - rawMin) * 0.15);
  const maxV = rawMin === rawMax ? rawMax + 2 : rawMax + Math.max(0.8, (rawMax - rawMin) * 0.15);
  const span = Math.max(1, maxV - minV);

  const xOf = (i, len) => padL + (i / Math.max(1, len - 1)) * (W - padL - padR);
  const yOf = (v) => padT + (1 - (v - minV) / span) * (H - padT - padB);

  // Align v5 points onto the exact same timestamp X-axis as v3/v4
  const parseTs = (iso) => {
    const ms = Date.parse(iso || "");
    return Number.isFinite(ms) ? ms : null;
  };
  const allTs = [...pts, ...v5Pts].map((p) => parseTs(p.t)).filter((v) => v !== null);
  const tMin = allTs.length ? Math.min(...allTs) : 0;
  const tMax = allTs.length ? Math.max(...allTs) : 1;
  const tSpan = Math.max(1, tMax - tMin);
  const xByTime = (p, i, len) => {
    const ts = parseTs(p.t);
    if (ts !== null && allTs.length >= 2 && tMax > tMin) {
      return padL + ((ts - tMin) / tSpan) * (W - padL - padR);
    }
    return xOf(i, len);
  };

  const v3Path = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xByTime(p, i, pts.length).toFixed(1)},${yOf(Number(p.v3_synced_pct ?? p.v3_ret_pct ?? 0)).toFixed(1)}`).join(" ");
  const v4Path = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xByTime(p, i, pts.length).toFixed(1)},${yOf(Number(p.v4_pct ?? p.v4_ret_pct ?? 0)).toFixed(1)}`).join(" ");
  const v5Path = v5Pts.length
    ? v5Pts.map((p, i) => `${i === 0 ? "M" : "L"}${xByTime(p, i, v5Pts.length).toFixed(1)},${yOf(Number(p.v5_ret_pct || 0)).toFixed(1)}`).join(" ")
    : "";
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
    .map((i) => `<text x="${xByTime(pts[i], i, pts.length).toFixed(1)}" y="${H - 6}" fill="#8ea1c2" font-size="11" text-anchor="middle">${fmtTimeLocal(pts[i].t)}</text>`)
    .join("");

  const v3Dots = pts
    .map((p, i) => {
      const v = Number(p.v3_synced_pct ?? p.v3_ret_pct ?? 0);
      return `<circle cx="${xByTime(p, i, pts.length).toFixed(1)}" cy="${yOf(v).toFixed(1)}" r="${i === pts.length - 1 ? 4 : 2}" fill="#38bdf8"><title>${fmtTimeLocal(p.t)} | v3 ${v >= 0 ? "+" : ""}${v.toFixed(2)}% ($${Number(p.v3_equity).toFixed(2)})</title></circle>`;
    })
    .join("");
  const v4Dots = pts
    .map((p, i) => {
      const v = Number(p.v4_pct ?? p.v4_ret_pct ?? 0);
      return `<circle cx="${xByTime(p, i, pts.length).toFixed(1)}" cy="${yOf(v).toFixed(1)}" r="${i === pts.length - 1 ? 4.2 : 2.1}" fill="#10b981"><title>${fmtTimeLocal(p.t)} | v4 ${v >= 0 ? "+" : ""}${v.toFixed(2)}% ($${Number(p.v4_equity).toFixed(2)})</title></circle>`;
    })
    .join("");
  const v5Dots = v5Pts
    .map((p, i) => {
      const v = Number(p.v5_ret_pct || 0);
      return `<circle cx="${xByTime(p, i, v5Pts.length).toFixed(1)}" cy="${yOf(v).toFixed(1)}" r="${i === v5Pts.length - 1 ? 4.5 : 2.3}" fill="#a855f7"><title>${fmtTimeLocal(p.t)} | v5 学霸版 ${v >= 0 ? "+" : ""}${v.toFixed(2)}% ($${Number(p.v5_equity).toFixed(2)})</title></circle>`;
    })
    .join("");

  const last = pts[pts.length - 1];
  const v3Last = Number(last.v3_synced_pct ?? last.v3_ret_pct ?? 0);
  const v4Last = Number(last.v4_pct ?? last.v4_ret_pct ?? 0);
  const v5Last = v5Pts.length ? Number(v5Pts[v5Pts.length - 1].v5_ret_pct || 0) : null;
  legend.innerHTML = `
    <span class="legend-item"><span class="legend-dot" style="background:#38bdf8"></span>冠军 v3：<strong class="${v3Last >= 0 ? "text-cyan" : "text-red"}">${v3Last >= 0 ? "+" : ""}${v3Last.toFixed(2)}%</strong></span>
    <span class="legend-item"><span class="legend-dot" style="background:#10b981"></span>挑战者 v4：<strong class="${v4Last >= 0 ? "text-green" : "text-red"}">${v4Last >= 0 ? "+" : ""}${v4Last.toFixed(2)}%</strong></span>
    ${v5Last !== null ? `<span class="legend-item"><span class="legend-dot" style="background:#a855f7"></span>学霸融合 v5：<strong class="${v5Last >= 0 ? "text-purple" : "text-red"}">${v5Last >= 0 ? "+" : ""}${v5Last.toFixed(2)}%</strong></span>` : ""}
    <span class="legend-item"><span class="legend-dot" style="background:#f59e0b"></span>0.0% 基准</span>
  `;

  wrap.innerHTML = `
    <svg class="equity-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
      ${gridSvg}
      <line x1="${padL}" y1="${y0.toFixed(1)}" x2="${W - padR}" y2="${y0.toFixed(1)}" stroke="#f59e0b" stroke-width="1" stroke-dasharray="5,4" opacity="0.7" />
      <path d="${v3Path}" fill="none" stroke="#38bdf8" stroke-width="2" stroke-linejoin="round" stroke-dasharray="4,2" />
      <path d="${v4Path}" fill="none" stroke="#10b981" stroke-width="2.3" stroke-linejoin="round" />
      ${v5Path ? `<path d="${v5Path}" fill="none" stroke="#a855f7" stroke-width="2.7" stroke-linejoin="round" />` : ""}
      ${v3Dots}
      ${v4Dots}
      ${v5Dots}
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
  const { b1, b3, a4, equity_curve, v4, v5, v5_real, ic_review } = DATA;
  const hasV4 = Boolean(v4 && v4.summary);
  const hasV5 = Boolean(v5 && v5.summary);

  // Render IC Strategic Direction Review Gate Banner
  if ($("icReviewBanner")) {
    if (ic_review && ic_review.headline_cn) {
      $("icReviewBanner").style.display = "block";
      $("icReviewBanner").className = "ic-banner card " + (ic_review.status === "EARLY_REVIEW_ALERT" ? "alert" : (ic_review.status === "READY_FOR_REVIEW" ? "ready" : ""));
      const alHtml = (ic_review.alerts || []).length
        ? `<div class="veto-list" style="margin-top:6px;">${ic_review.alerts.map((a) => `<span class="pill pill-warn">⚠️ ${esc(a)}</span>`).join("")}</div>`
        : "";
      $("icReviewBanner").innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
          <div><strong>🧭 投委会方向复评提醒：</strong>${esc(ic_review.headline_cn)}</div>
          <span class="pill pill-neutral">运行 ${Number(ic_review.days_elapsed || 0).toFixed(1)}/${ic_review.target_days || 14} 天 · 进度 ${Number(ic_review.progress_pct || 0).toFixed(0)}%</span>
        </div>
        ${alHtml}
      `;
    } else {
      $("icReviewBanner").style.display = "none";
    }
  }

  // Render Real-World Execution & $10/$100/$1,000 Capacity Stress Lab
  if ($("execRealityPanel")) {
    if (v5_real && v5_real.taker && Object.keys(v5_real.taker).length > 0 && v5_real.maker && Object.keys(v5_real.maker).length > 0) {
      const tk = v5_real.taker || {};
      const mk = v5_real.maker || {};
      const cap = v5_real.capacity || {};
      const ct = cap.tiers || {};
      const tkFr = tk.fill_rate_pct !== null && tk.fill_rate_pct !== undefined ? `${tk.fill_rate_pct}%` : "待尝试";
      const tkSl = tk.avg_slip_cents !== null && tk.avg_slip_cents !== undefined ? `${Number(tk.avg_slip_cents) >= 0 ? "+" : ""}${tk.avg_slip_cents}¢` : "-";
      const mkFr = mk.fill_rate_pct !== null && mk.fill_rate_pct !== undefined ? `${mk.fill_rate_pct}%` : "待验真";
      const tierRows = ["10", "100", "1000"].filter((k) => ct[k]).map((k) => {
        const t = ct[k];
        return `<tr>
          <td><strong>$${Number(k).toLocaleString()}</strong></td>
          <td class="${t.viable_pct >= 70 ? "text-green" : (t.viable_pct >= 30 ? "text-amber" : "text-red")}"><strong>${t.viable_pct}%</strong></td>
          <td>${t.avg_fill_pct}%</td>
          <td>${t.avg_slip_cents}¢</td>
          <td class="${t.avg_res_edge_pct >= 5 ? "text-green" : "text-red"}">${t.avg_res_edge_pct >= 0 ? "+" : ""}${t.avg_res_edge_pct}%</td>
        </tr>`;
      }).join("");
      $("execRealityPanel").style.display = "grid";
      $("execRealityPanel").innerHTML = `
        <div class="card">
          <div class="sig-head">
            <div class="sig-title">🧪 实盘级成交仿真（理想 v5 vs 12s延迟抢单 vs 链上验真Maker）</div>
            <span class="pill pill-safe">扣50% L1被抢</span>
          </div>
          <table class="cap-table">
            <thead><tr><th>执行口径</th><th>净值</th><th>成交率</th><th>滑点 / 状态</th><th>vs 理想</th></tr></thead>
            <tbody>
              <tr>
                <td>理想 v5（L1即时）</td>
                <td class="text-purple"><strong>$${Number(v5_real.ideal_v5_equity || 100).toFixed(2)}</strong></td>
                <td>100%</td>
                <td class="muted">基准对照</td>
                <td>-</td>
              </tr>
              <tr>
                <td>12s延迟 Taker</td>
                <td class="${Number(tk.ret_pct || 0) >= 0 ? "text-green" : "text-red"}"><strong>$${Number(tk.equity_usd || 100).toFixed(2)}</strong></td>
                <td>${tkFr} (漏${tk.total_missed || 0})</td>
                <td>${tkSl}</td>
                <td>${Number(tk.gap_vs_ideal_pct || 0) >= 0 ? "+" : ""}${Number(tk.gap_vs_ideal_pct || 0).toFixed(2)}%</td>
              </tr>
              <tr>
                <td>链上验真 Maker</td>
                <td class="text-cyan"><strong>$${Number(mk.equity_usd || 100).toFixed(2)}</strong></td>
                <td>${mkFr} (过${mk.total_expired || 0})</td>
                <td>挂单 ${mk.pending_count || 0} (0%费)</td>
                <td>${Number(mk.gap_vs_ideal_pct || 0) >= 0 ? "+" : ""}${Number(mk.gap_vs_ideal_pct || 0).toFixed(2)}%</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="card">
          <div class="sig-head">
            <div class="sig-title">📊 $10 / $100 / $1,000 容量压力实验室</div>
            <span class="pill pill-lock">中位正EV容量 $${Number(cap.median_max_ev_usd || 0).toFixed(0)}</span>
          </div>
          <table class="cap-table">
            <thead><tr><th>下单档位</th><th>可执行信号占比</th><th>平均成交度</th><th>VWAP滑点</th><th>剩余净优势</th></tr></thead>
            <tbody>${tierRows || '<tr><td colspan="5" class="muted">等待本轮活信号采集盘口深度...</td></tr>'}</tbody>
          </table>
          <div class="muted" style="margin-top:6px;font-size:11.5px;">基于 ${cap.sample_count || 0} 个最新天气活信号 L1→Ln 真实深度（已扣除 50% 卖一被更快机器抢单）。</div>
        </div>
      `;
    } else {
      $("execRealityPanel").style.display = "none";
    }
  }

  // Render 3-way PK cards (Champion v3 vs Challenger v4 vs Scholar Fusion v5)
  if (hasV4) {
    const s4 = v4.summary;
    const v3r = DATA.pnl_report || {};
    const v4r = v4.pnl_report || {};
    const s5 = hasV5 ? v5.summary : null;
    const v5r = hasV5 ? (v5.pnl_report || {}) : {};
    const alpha = Number(s4.alpha_v4_vs_v3_pct || 0);
    const alphaBadge = alpha > 0.05
      ? `<span class="pill pill-safe">🟢 v4 领先 v3 +${alpha.toFixed(2)}%</span>`
      : alpha < -0.05
      ? `<span class="pill pill-a">🔵 v3 领先 v4 ${(alpha * -1).toFixed(2)}%</span>`
      : `<span class="pill pill-neutral">⚪ v3/v4 持平</span>`;

    $("versionPkHeader").style.display = "flex";
    $("versionPkGrid").style.display = "grid";
    $("versionPkGrid").classList.toggle("three-col", hasV5);
    $("versionPkMeta").textContent = hasV5
      ? `投委会三版本同台 PK ｜ v3 冻结基准 · v4 独立 $100 · v5 学霸融合独立 $100（最低温 + 纯NO + 低价YES + 跨时锁利）`
      : `自 ${fmtTimeLocal(v4.meta && v4.meta.started_at)} 起平行运行 ｜ v3 锚定 $${Number(s4.v3_anchor_equity_usd || 100).toFixed(2)} ｜ v4 独立本金 $100.00`;
    $("versionPkAlphaPill").innerHTML = hasV5
      ? `${alphaBadge} <span class="pill pill-v5">🟣 v5 ${Number(s5.v5_ret_pct || 0) >= 0 ? "+" : ""}${Number(s5.v5_ret_pct || 0).toFixed(2)}%</span>`
      : alphaBadge;

    const v3EffWr = v3r.effective_win_rate_pct !== null && v3r.effective_win_rate_pct !== undefined ? `${v3r.effective_win_rate_pct}%` : "-";
    const v4EffWr = v4r.effective_win_rate_pct !== null && v4r.effective_win_rate_pct !== undefined ? `${v4r.effective_win_rate_pct}%` : "-";
    const v3Bss = v3r.brier && v3r.brier.brier_skill_pct !== null && v3r.brier.brier_skill_pct !== undefined ? `${v3r.brier.brier_skill_pct >= 0 ? "+" : ""}${v3r.brier.brier_skill_pct}%` : "-";
    const v4Bss = v4r.brier && v4r.brier.brier_skill_pct !== null && v4r.brier.brier_skill_pct !== undefined ? `${v4r.brier.brier_skill_pct >= 0 ? "+" : ""}${v4r.brier.brier_skill_pct}%` : "-";
    const v3Sync = Number(s4.v3_synced_return_pct || 0);
    const v4Ret = Number(s4.v4_return_pct || 0);

    const v5CardHtml = hasV5
      ? (() => {
          const v5Ret = Number(s5.v5_ret_pct || 0);
          const v5EffWr = v5r.effective_win_rate_pct !== null && v5r.effective_win_rate_pct !== undefined ? `${v5r.effective_win_rate_pct}%` : "-";
          const v5Bss = v5r.brier && v5r.brier.brier_skill_pct !== null && v5r.brier.brier_skill_pct !== undefined ? `${v5r.brier.brier_skill_pct >= 0 ? "+" : ""}${v5r.brier.brier_skill_pct}%` : "待累积";
          return `
            <div class="pk-card v5">
              <div class="pk-head">
                <div class="pk-title">🟣 学霸融合 v5（SmartMoney DNA）</div>
                <span class="pill pill-v5">独立本金 $100</span>
              </div>
              <div class="pk-metrics">
                <div><div class="m-lbl">独立净值</div><div class="m-val text-purple">$${Number(s5.v5_equity_usd || 100).toFixed(2)}</div></div>
                <div><div class="m-lbl">累计收益率</div><div class="m-val ${v5Ret >= 0 ? "text-green" : "text-red"}">${v5Ret >= 0 ? "+" : ""}${v5Ret.toFixed(2)}%</div></div>
                <div><div class="m-lbl">最大回撤</div><div class="m-val text-amber">-${Number(v5r.max_drawdown_pct || 0).toFixed(2)}%</div></div>
                <div><div class="m-lbl">准结算胜率</div><div class="m-val">${v5EffWr}</div></div>
                <div><div class="m-lbl">Brier 技巧分</div><div class="m-val text-cyan">${v5Bss}</div></div>
                <div><div class="m-lbl">锁利 / 止盈</div><div class="m-val text-cyan">${Number(v5.lock_total || 0)} / ${Number(v5.tp_total || 0)}</div></div>
              </div>
            </div>
          `;
        })()
      : "";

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
          <div><div class="m-lbl">Brier 技巧分</div><div class="m-val text-cyan">${v3Bss}</div></div>
          <div><div class="m-lbl">盈亏比 (PF)</div><div class="m-val">${v3r.profit_factor ? Number(v3r.profit_factor).toFixed(2) : "-"}</div></div>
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
          <div><div class="m-lbl">Brier 技巧分</div><div class="m-val text-cyan">${v4Bss}</div></div>
          <div><div class="m-lbl">自动止盈(≥95¢)</div><div class="m-val text-cyan">${Number(v4.tp_total || 0)} 笔</div></div>
        </div>
      </div>
      ${v5CardHtml}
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
  if (chartMode === "compare" && (hasV4 || hasV5)) {
    renderCompareChart(hasV4 ? (v4.comparison_curve || []) : [], hasV5 ? (v5.comparison_curve || []) : []);
  } else if (chartMode === "v5_equity" && hasV5) {
    renderEquityChart(v5.equity_curve || [], "v5 学霸融合独立净值 ($)");
  } else if (chartMode === "v4_equity" && hasV4) {
    renderEquityChart(v4.equity_curve || [], "v4 独立净值 ($)");
  } else {
    renderEquityChart(equity_curve || [], "v3 冠军版历史净值 ($)");
  }

  // Select active ledger & PnL report based on ledgerVer toggle (v3 / v4 / v5)
  const activeVer = ledgerVer === "v5" && hasV5 ? "v5" : (ledgerVer === "v4" && hasV4 ? "v4" : "v3");
  const paper = activeVer === "v5" ? (v5.paper || {}) : (activeVer === "v4" ? (v4.paper || {}) : (DATA.paper || {}));
  const pnl_report = activeVer === "v5" ? v5.pnl_report : (activeVer === "v4" ? v4.pnl_report : DATA.pnl_report);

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
          t.status === "WON" && exitR.startsWith("SYNTHETIC_LOCK_")
            ? `<span class="pill pill-lock">🔒 跨时锁利(${esc(exitR.replace("SYNTHETIC_LOCK_", ""))})</span>`
            : t.status === "WON" && exitR.startsWith("TAKE_PROFIT_")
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

  // Render Lowest-Temperature Blue-Ocean Radar (EMOS ceiling engine)
  const b1Low = DATA.b1_low || {};
  const lowSigs = b1Low.verified_signals || [];
  const lowCities = b1Low.cities || [];
  if ($("b1LowMeta")) {
    $("b1LowMeta").textContent = `已扫描 ${b1Low.cities_analyzed || 0} 城 · 可执行信号 ${lowSigs.length} 个`;
  }
  if ($("b1LowSignals")) {
    $("b1LowSignals").innerHTML = lowSigs.length
      ? lowSigs.slice(0, 6).map((s) => {
          const biasNum = Number(s.station_bias || 0);
          return `
          <div class="sig-card">
            <div class="sig-head">
              <div><span class="pill pill-v5">最低温蓝海</span> ${gradeBadge(s.grade)} <span class="pill pill-neutral">${esc(s.icao)}</span></div>
              <span class="muted">${esc(s.local_time)}</span>
            </div>
            <div class="sig-title">${esc(s.event_title)}</div>
            <div class="muted">档位 <strong>${esc(s.bucket)}</strong> · <strong class="${s.side === "YES" ? "text-green" : "text-red"}">${s.side}</strong> · 实测低 ${esc(s.obs_min)} · 夜间偏差 ${biasNum >= 0 ? "+" : ""}${biasNum}°${s.unit} · EMOS σ=${s.dress_sigma}${s.evening_drop_risk ? " · ⚠️冷锋风险" : ""}</div>
            <div class="sig-metrics">
              <div><div class="m-lbl">EMOS 校准概率</div><div class="m-val text-purple">${(s.cal_prob * 100).toFixed(1)}%</div></div>
              <div><div class="m-lbl">CLOB实盘卖价</div><div class="m-val">${(s.clob_ask * 100).toFixed(1)}¢</div></div>
              <div><div class="m-lbl">净优势</div><div class="m-val text-green">+${s.net_edge_pct}%</div></div>
            </div>
          </div>`;
        }).join("")
      : '<div class="card muted">当前最低温蓝海暂无 ≥7% 净优势信号（持续扫描中...）</div>';
  }
  if ($("b1LowCities")) {
    $("b1LowCities").innerHTML = lowCities.slice(0, 8).map((c) => `
      <div class="card">
        <div class="sig-head">
          <div>
            <div class="sig-title">${esc(c.event_title)}</div>
            <div class="muted">站点 ${esc(c.icao)} · 当地 ${esc(c.local_time)} · 24h ${fmtUsd(c.vol24)} · EMOS σ=${c.dress_sigma ?? "-"}°${c.unit} (离散 ${c.ens_spread ?? "-"})</div>
          </div>
          ${c.evening_drop_risk ? '<span class="pill pill-warn">⚠️冷锋风险</span>' : '<span class="pill pill-v5">天花板锁定</span>'}
        </div>
        <div class="city-meta-grid">
          <div><div class="m-lbl">夜间辐射偏差</div><div class="m-val text-cyan">${Number(c.station_bias || 0) >= 0 ? "+" : ""}${Number(c.station_bias || 0)}°${c.unit}</div></div>
          <div><div class="m-lbl">原始 → 校准低点</div><div class="m-val">${c.raw_ens_mean ?? "-"} → <span class="text-purple">${c.cal_mean ?? "-"}°${c.unit}</span></div></div>
          <div><div class="m-lbl">METAR 实测低</div><div class="m-val">${esc(c.obs_min)}</div></div>
          <div><div class="m-lbl">信号数</div><div class="m-val">${(c.signals || []).length}</div></div>
        </div>
      </div>
    `).join("");
  }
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
  const families = sm.family_dossiers || [];
  const clusters = sm.clusters || [];
  const race = sm.metar_race_group || {};
  const cons = sm.weather_consensus || [];
  let wallets = sm.wallets || [];

  if (smartFilter === "HEDGE_WARN") {
    wallets = wallets.filter((w) => w.dna && w.dna.is_warning_hedge);
  } else if (smartFilter === "EARLY_ASYMMETRIC") {
    wallets = wallets.filter((w) => w.dna && w.dna.archetype === "EARLY_ASYMMETRIC");
  } else if (smartFilter === "WEATHER_TMIN_PRO") {
    wallets = wallets.filter((w) => (w.tier === "WEATHER_TMIN_PRO") || (w.dna && w.dna.archetype === "WEATHER_TMIN_PRO"));
  } else if (smartFilter === "WEATHER_CLUSTER") {
    wallets = wallets.filter((w) => Boolean(w.cluster_id));
  } else if (smartFilter === "MAKER_PASSIVE") {
    wallets = wallets.filter((w) => w.dna && w.dna.execution_mode === "MAKER_PASSIVE");
  } else if (smartFilter === "WEATHER_DEEP_ROI") {
    wallets = wallets.filter((w) => w.tier === "WEATHER_DEEP_ROI");
  } else if (smartFilter !== "all") {
    wallets = wallets.filter((w) => w.tier === smartFilter || w.category === smartFilter);
  }

  const avgNo = ins.avg_no_ratio_pct !== null && ins.avg_no_ratio_pct !== undefined ? `${ins.avg_no_ratio_pct}%` : "-";
  const staleBadge = sm.stale_fallback ? ` <span class="pill pill-warn" style="margin-left:6px;">${esc(sm.fallback_note_cn || "沿用上一轮有效快照")}</span>` : "";
  if ($("smartBanner")) {
    $("smartBanner").innerHTML = `<strong>情报部雷达（Smart Money v3）：</strong>已监控 <strong>${sm.tracked_count || 0}</strong> 个代表性钱包（深榜腰部 <strong>${ins.deep_roi_count || 0}</strong> · 被动Maker <strong>${ins.maker_count || 0}</strong> · 自动扩列家族 <strong>${families.length}</strong> 组 · 老鼠仓集群 <strong>${clusters.length}</strong> 组 · 独立共识 <strong>${cons.length}</strong> 条 · 红标对冲警示 <strong>${ins.hedge_warn_count || 0}</strong> 个）。非对冲群体 ROI 中位数 <strong>${Number(ins.avg_roi_pct || 0).toFixed(1)}%</strong> · 平均 NO 占比 <strong>${avgNo}</strong>。${staleBadge}`;
  }
  if ($("smartMeta")) {
    $("smartMeta").textContent = `最近同步：${sm.updated_at_cn || fmtTimeLocal(sm.updated_at)} · 实时 /v2/activity + 月榜Top150/总榜Top100 + 执行DNA显微解剖`;
  }

  // Family Matrix Dossiers Panel (100% Dynamic Automated Expansion)
  if ($("smartFamilyPanel")) {
    $("smartFamilyPanel").innerHTML = families.length
      ? families.map((f) => {
          const rowsHtml = (f.members || []).map((m) => {
            const lhTxt = m.median_lead_hours !== null && m.median_lead_hours !== undefined ? `${m.median_lead_hours >= 0 ? "+" : ""}${m.median_lead_hours}h` : "-";
            const wrTxt = m.city_win_rate_pct !== null && m.city_win_rate_pct !== undefined ? `${m.city_win_rate_pct}% (${m.settled_cities || 0}城)` : "-";
            const sroiTxt = m.sample_realized_roi_pct !== null && m.sample_realized_roi_pct !== undefined ? `${m.sample_realized_roi_pct >= 0 ? "+" : ""}${m.sample_realized_roi_pct}%` : "-";
            const rwTot = Number(m.reward_usd || 0) + Number(m.maker_rebate_usd || 0);
            const stCls = m.status_tag === "活跃" ? "pill-safe" : "pill-neutral";
            const execCls = m.execution_mode === "MAKER_PASSIVE" ? "pill-a" : (m.execution_mode === "TAKER_SWEEPER" ? "pill-warn" : "pill-neutral");
            return `
              <tr>
                <td><a href="${safeUrl(m.profile_url)}" target="_blank" rel="noopener noreferrer" style="color:var(--cyan);text-decoration:none;font-weight:600;">${esc(m.user_name)}</a></td>
                <td class="muted">${esc(m.created_at || "-")}</td>
                <td>${esc(m.role_cn || "-")}</td>
                <td><span class="pill ${execCls}">${esc(m.execution_label || "-")}</span></td>
                <td><span class="pill pill-neutral">${esc(m.lead_window_tag || "-")} ${esc(lhTxt)}</span></td>
                <td class="${Number(m.sample_realized_roi_pct || 0) >= 0 ? "text-green" : "text-red"}">${esc(wrTxt)} · ${esc(sroiTxt)}</td>
                <td class="${Number(m.pnl_all || 0) >= 0 ? "text-green" : "text-red"}"><strong>$${fmtNum(m.pnl_all)}</strong></td>
                <td class="muted">$${fmtNum(Math.round(rwTot))}</td>
                <td><span class="pill ${stCls}">${esc(m.status_tag || "-")}</span></td>
              </tr>
            `;
          }).join("");
          return `
            <div class="card family-card">
              <div class="sig-head">
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                  <span class="pill pill-v5">🧬 家族矩阵</span>
                  <span class="sig-title">${esc(f.family_name)}</span>
                  <span class="pill pill-neutral">${fmtNum(f.active_count)}/${fmtNum(f.member_count)} 活跃</span>
                </div>
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                  <span class="pill pill-lock">官方奖励 $${fmtNum(Math.round(Number(f.combined_reward_usd || 0)))}</span>
                  <strong class="text-green">合计历史净利 $${fmtNum(f.combined_pnl_all_time)}</strong>
                </div>
              </div>
              <div class="muted" style="margin:6px 0 10px;font-size:12px;">${esc(f.summary_cn || "")} · 30天合计 $${fmtNum(f.combined_pnl_30d)} · 全周期ROI ${esc(f.combined_roi_all_pct ?? 0)}%</div>
              <div class="table-wrap">
                <table class="data-table family-table">
                  <thead>
                    <tr>
                      <th>子号</th><th>注册日</th><th>角色分工</th><th>执行模式</th><th>提前量</th><th>城日胜率 · 样本ROI</th><th>历史净利</th><th>奖励+返佣</th><th>状态</th>
                    </tr>
                  </thead>
                  <tbody>${rowsHtml}</tbody>
                </table>
              </div>
            </div>
          `;
        }).join("")
      : '<div class="card muted">本轮暂未检测到活跃纯天气多号家族（将在云端每轮自动全榜扫描扩列）</div>';
  }

  // Sybil Cluster Radar Panel
  if ($("smartClusterPanel")) {
    const clusterCards = clusters.map((c) => {
      const memHtml = (c.members || []).map((m) =>
        `<span class="pill pill-neutral">${esc(m.user_name)} (#${m.rank} · $${Number(m.pnl_30d || 0).toLocaleString()} · 均价${m.avg_entry_cents ?? "-"}¢ · 中位$${m.median_trade_usd ?? "-"})</span>`
      ).join(" ");
      const coHtml = (c.sample_cotrades || []).slice(0, 3).map((co) =>
        `<div class="sm-pos-row"><span class="muted">dt=${co.dt_s}s · ${esc(co.side)} ${esc(co.outcome)} · ${esc(co.title)}</span><span>${co.p_a}¢/$${co.usd_a} ↔ ${co.p_b}¢/$${co.usd_b}</span></div>`
      ).join("");
      return `
        <div class="card cluster-card">
          <div class="sig-head">
            <div><span class="pill pill-warn">🕵️ ${esc(c.cluster_type)}</span> <span class="sig-title" style="margin-left:6px;">${esc(c.label)}</span></div>
            <strong class="text-green">合计 $${Number(c.combined_pnl_30d).toLocaleString()}/月</strong>
          </div>
          <div class="muted" style="margin-top:6px;font-size:12px;">${esc(c.evidence_cn)}</div>
          <div class="dna-pills">${memHtml}</div>
          ${coHtml ? `<div class="linked-box"><div class="linked-title">同步成交样本（中价 5¢–92¢）</div>${coHtml}</div>` : ""}
        </div>
      `;
    });
    if (race.members && race.members.length) {
      clusterCards.push(`
        <div class="card">
          <div class="sig-head">
            <span class="pill pill-neutral">⚡ 防误报隔离 · METAR 公共竞速组</span>
            <span class="muted">${race.hit_market_pairs || 0} 组高价并发</span>
          </div>
          <div class="muted" style="margin-top:8px;font-size:12px;">${esc(race.explanation_cn || "")}</div>
          <div class="dna-pills">${race.members.slice(0, 8).map((n) => `<span class="pill pill-neutral">${esc(n)}</span>`).join("")}</div>
        </div>
      `);
    }
    $("smartClusterPanel").innerHTML = clusterCards.length
      ? clusterCards.join("")
      : '<div class="card muted">本轮暂未检测到满足 3 重门槛的中价同步老鼠仓集群</div>';
  }

  // Cluster-deduplicated Weather Consensus Strip
  if ($("smartConsensusStrip")) {
    if (cons.length) {
      $("smartConsensusStrip").style.display = "block";
      $("smartConsensusStrip").innerHTML = `
        <div><strong>🤝 独立派系共识信号（${cons.length} 条，多号集群只算 1 票）：</strong></div>
        <div class="veto-list">${cons.slice(0, 6).map((cs) =>
          `<span class="pill pill-lock">${cs.independent_votes}票 · ${esc(cs.outcome)} [${esc(cs.bucket)}] · ${esc(String(cs.event_title || "").slice(0, 28))} (${cs.avg_entry_cents}¢ / $${Number(cs.total_usd || 0).toLocaleString()})</span>`
        ).join("")}</div>
      `;
    } else {
      $("smartConsensusStrip").style.display = "none";
    }
  }

  $("smartMoneyCards").innerHTML = wallets.length
    ? wallets
        .map((w) => {
          const dna = w.dna || {};
          const noTxt = dna.no_ratio_pct !== null && dna.no_ratio_pct !== undefined ? `NO占比 ${dna.no_ratio_pct.toFixed(0)}%` : "NO占比 -";
          const avgTxt = dna.avg_entry_cents !== null && dna.avg_entry_cents !== undefined ? `均买 ${dna.avg_entry_cents.toFixed(0)}¢` : "均买 -";
          const medTxt = dna.median_trade_usd ? `中位单 $${Number(dna.median_trade_usd).toLocaleString()}` : "中位单 -";
          const hrsTxt = (dna.top_utc_hours || []).length ? `UTC ${dna.top_utc_hours.slice(0, 3).join("/")} (发报${Number(dna.nwp_aligned_pct || 0).toFixed(0)}%)` : "";
          const leadPill = dna.lead_window_tag && dna.lead_window_tag !== "-" ? `<span class="pill pill-neutral">${esc(dna.lead_window_tag)}${dna.median_lead_hours !== null && dna.median_lead_hours !== undefined ? ` (${dna.median_lead_hours >= 0 ? "+" : ""}${dna.median_lead_hours}h)` : ""}</span>` : "";
          const execPill = dna.execution_label ? `<span class="pill ${dna.execution_mode === "MAKER_PASSIVE" ? "pill-a" : (dna.execution_mode === "TAKER_SWEEPER" ? "pill-warn" : "pill-neutral")}">${esc(dna.execution_label)}</span>` : "";
          const structPill = dna.portfolio_structure_label && dna.portfolio_structure !== "SINGLE_LEG" ? `<span class="pill pill-neutral">${esc(dna.portfolio_structure_label)}</span>` : "";
          const rwTotal = Number(dna.reward_usd || 0) + Number(dna.maker_rebate_usd || 0);
          const rwPill = rwTotal >= 1 ? `<span class="pill pill-lock">奖励 $${Math.round(rwTotal).toLocaleString()}</span>` : "";
          const wrPill = (dna.settled_cities || 0) >= 3 && dna.city_win_rate_pct !== null && dna.city_win_rate_pct !== undefined
            ? `<span class="pill pill-neutral">实测 ${dna.city_win_rate_pct}% (${dna.settled_cities}城${dna.sample_realized_roi_pct !== null && dna.sample_realized_roi_pct !== undefined ? ` / ${dna.sample_realized_roi_pct >= 0 ? "+" : ""}${dna.sample_realized_roi_pct}%` : ""})</span>`
            : "";
          const chg = Number(w.pnl_change_since_tracked || 0);
          const chgTxt = chg > 0 ? `+$${chg.toLocaleString()}` : chg < 0 ? `-$${Math.abs(chg).toLocaleString()}` : "$0";
          const archCls = dna.is_warning_hedge ? "pill-warn-hedge" : (dna.archetype === "WEATHER_TMIN_PRO" ? "pill-v5" : (dna.archetype === "EARLY_ASYMMETRIC" ? "pill-aplus" : "pill-safe"));

          const xrayHtml = (w.city_xray || []).slice(0, 3).map((ev) => {
            const lockBadge = ev.has_synthetic_lock
              ? `<span class="pill pill-lock">🔒 锁利 ${ev.lock_cost_cents}¢ (+${ev.locked_roi_pct}%)</span>`
              : (ev.is_multi_bucket_spread ? `<span class="pill pill-neutral">${ev.leg_count}档组合</span>` : "");
            const legsHtml = (ev.legs || []).slice(0, 4).map((l) => `
              <div class="sm-pos-row">
                <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
                  <span class="pill ${String(l.outcome).toLowerCase() === "no" ? "pill-trap" : "pill-a"}">${esc(l.outcome)}</span>
                  ${esc(l.bucket)}
                </span>
                <span style="white-space:nowrap;">${l.avg_price}→${l.current_price}¢ · <strong>$${Number(l.current_value).toLocaleString()}</strong> <span class="${l.percent_pnl >= 0 ? "text-green" : "text-red"}">(${l.percent_pnl >= 0 ? "+" : ""}${l.percent_pnl}%)</span></span>
              </div>
            `).join("");
            return `<div class="xray-city"><div class="xray-head"><span>${esc(ev.event_title)}</span><span>${lockBadge} $${Number(ev.total_value).toLocaleString()}</span></div>${legsHtml}</div>`;
          }).join("");

          const trdHtml = (w.recent_trades || []).slice(0, 3).map((tr) => `
            <div class="sm-pos-row">
              <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
                <span class="pill ${tr.side === "BUY" ? "pill-safe" : "pill-neutral"}">${esc(tr.side)}</span>
                ${esc(tr.outcome)} · ${esc(tr.title)}
              </span>
              <span class="muted" style="white-space:nowrap;">${esc(tr.time_cn)} · ${tr.price_cents}¢ ($${tr.usd})</span>
            </div>
          `).join("");

          const catBadge = w.category === "WEATHER" ? "pill-a" : w.category === "CRYPTO" ? "pill-v5" : w.category === "TECH" ? "pill-b" : "pill-aplus";
          const vs = dna.value_score || {};
          const vsCls = vs.grade === "S" ? "pill-grade-s" : vs.grade === "A" ? "pill-aplus" : vs.grade === "WARN" ? "pill-warn-hedge" : "pill-neutral";
          return `
            <div class="card">
              <div class="sig-head">
                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                  <span class="pill ${catBadge}">${esc(w.category)} #${w.rank}</span>
                  <span class="sig-title">${esc(w.user_name)}</span>
                  ${w.cluster_id ? `<span class="pill pill-warn">关联集群</span>` : ""}
                </div>
                <a href="${safeUrl(w.profile_url)}" target="_blank" rel="noopener noreferrer" style="color:var(--cyan);font-size:12px;text-decoration:none;">链上主页 ↗</a>
              </div>
              <div class="dna-pills" style="margin-top:6px;">
                <span class="pill ${archCls}">${esc(dna.archetype_label || dna.style_tag || "-")}</span>
                ${vs.grade ? `<span class="pill ${vsCls}" title="${esc(vs.summary_cn || "")}">价值评级 ${esc(vs.grade)} · 容量${esc(vs.capacity_tier || "-")} · 左尾${esc(vs.tail_risk || "-")}</span>` : ""}
              </div>
              <div class="sig-metrics" style="margin-top:10px;">
                <div><div class="m-lbl">30天净盈利</div><div class="m-val text-green">$${fmtNum(w.pnl_30d)}</div></div>
                <div><div class="m-lbl">资金效率 (ROI)</div><div class="m-val text-cyan">${esc(w.roi_pct)}%</div></div>
                <div><div class="m-lbl">追踪 ${fmtNum(w.days_tracked || 1)} 天变化</div><div class="m-val">${esc(chgTxt)}</div></div>
              </div>
              <div class="dna-pills">
                ${execPill}
                ${leadPill}
                ${structPill}
                ${rwPill}
                ${wrPill}
                <span class="pill pill-neutral">${noTxt}</span>
                <span class="pill pill-neutral">${avgTxt}</span>
                <span class="pill pill-neutral">${medTxt}</span>
                <span class="pill pill-neutral">均${dna.legs_per_city || 0}档/城</span>
                ${hrsTxt ? `<span class="pill pill-neutral">${esc(hrsTxt)}</span>` : ""}
                <span class="pill pill-neutral">买${dna.buy_count || 0}/卖${dna.sell_count || 0}</span>
              </div>
              <div class="linked-box">
                <div class="linked-title">🔍 单城多档 X 光透视（前 3 城）</div>
                ${xrayHtml || '<div class="muted">暂无活跃持仓</div>'}
              </div>
              <div class="linked-box">
                <div class="linked-title">最新链上买卖（近 3 笔）</div>
                <div class="mini-list" style="margin:4px 0 0;">${trdHtml || '<div class="muted">暂无近期成交</div>'}</div>
              </div>
            </div>
          `;
        })
        .join("")
    : '<div class="card muted">当前筛选条件下暂无聪明钱记录</div>';
}

const ARENA_COLORS = {
  S01: "#38bdf8", S02: "#0ea5e9", S03: "#10b981", S04: "#34d399", S05: "#60a5fa",
  S06: "#a78bfa", S07: "#c084fc", S08: "#f59e0b", S09: "#22d3ee", S10: "#fb7185",
};

function arenaFormBadge(f) {
  const cls = f === "阶梯渔网阵" ? "form-ladder" : (f === "上下夹心走廊阵" ? "form-corridor" : (f === "跨盘口联动阵" ? "form-link" : "form-arb"));
  return `<span class="form-badge ${cls}">${esc(f)}</span>`;
}

function renderArenaChart(curve, rankings) {
  const wrap = $("arenaChartWrap");
  const leg = $("arenaChartLegend");
  if (!wrap || !leg) return;
  const ids = (rankings || []).map((r) => r.id);
  leg.innerHTML = (rankings || []).map((r) =>
    `<span style="display:inline-flex;align-items:center;gap:5px;margin-right:10px;font-size:11.5px;">` +
    `<i style="display:inline-block;width:10px;height:3px;border-radius:2px;background:${ARENA_COLORS[r.id] || "#94a3b8"}"></i>` +
    `${esc(r.id)} (${r.ret_pct >= 0 ? "+" : ""}${Number(r.ret_pct || 0).toFixed(2)}%)</span>`
  ).join("");
  if (!curve || curve.length < 2) {
    wrap.innerHTML = `<div class="muted" style="padding:18px;font-size:13px;">已采集 ${curve ? curve.length : 0} 个点位；云端每 30 分钟自动更新，满 2 个点位后自动绘出 10 条收益率曲线。</div>`;
    return;
  }
  const W = 960, H = 260, padL = 48, padR = 20, padT = 16, padB = 28;
  const vals = [0];
  curve.forEach((pt) => ids.forEach((id) => {
    const v = pt.by_strategy && pt.by_strategy[id] ? Number(pt.by_strategy[id].ret || 0) : 0;
    vals.push(v);
  }));
  let minV = Math.min(...vals), maxV = Math.max(...vals);
  if (Math.abs(maxV - minV) < 0.5) { minV -= 0.5; maxV += 0.5; }
  const xOf = (i) => padL + (i / Math.max(1, curve.length - 1)) * (W - padL - padR);
  const yOf = (v) => padT + ((maxV - v) / (maxV - minV)) * (H - padT - padB);
  const zeroY = yOf(0);
  const paths = ids.map((id) => {
    const d = curve.map((pt, i) => {
      const v = pt.by_strategy && pt.by_strategy[id] ? Number(pt.by_strategy[id].ret || 0) : 0;
      return `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yOf(v).toFixed(1)}`;
    }).join(" ");
    return `<path d="${d}" fill="none" stroke="${ARENA_COLORS[id] || "#94a3b8"}" stroke-width="2" opacity="0.92" />`;
  }).join("");
  const grid = [minV, 0, maxV].map((gv) =>
    `<line x1="${padL}" y1="${yOf(gv).toFixed(1)}" x2="${W - padR}" y2="${yOf(gv).toFixed(1)}" stroke="rgba(148,163,184,0.18)" stroke-dasharray="${gv === 0 ? "4 3" : "2 4"}" />` +
    `<text x="${padL - 6}" y="${(yOf(gv) + 4).toFixed(1)}" text-anchor="end" fill="#94a3b8" font-size="11">${gv.toFixed(1)}%</text>`
  ).join("");
  wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">${grid}<line x1="${padL}" y1="${zeroY.toFixed(1)}" x2="${W - padR}" y2="${zeroY.toFixed(1)}" stroke="rgba(226,232,240,0.3)" />${paths}<text x="${padL}" y="${H - 8}" fill="#94a3b8" font-size="11">${esc(fmtTimeLocal(curve[0].t))}</text><text x="${W - padR}" y="${H - 8}" text-anchor="end" fill="#94a3b8" font-size="11">${esc(fmtTimeLocal(curve[curve.length - 1].t))}</text></svg>`;
}

function renderArenaActionLog(a) {
  const sel = $("arenaLogStrat");
  if (sel && sel.options.length <= 1 && Array.isArray(a.rankings)) {
    a.rankings.slice().sort((x, y) => x.id.localeCompare(y.id)).forEach((r) => {
      const opt = document.createElement("option");
      opt.value = r.id;
      opt.textContent = `${r.id} ${r.name_cn}`;
      sel.appendChild(opt);
    });
  }
  const body = $("arenaActionLogBody");
  if (!body) return;
  const actMap = {
    BUY_MAKER: ["挂买·M", "pill-a"],
    BUY_TAKER: ["吃单买", "pill-b"],
    MERGE: ["MERGE合体", "pill-aplus"],
    SELL_TP: ["止盈卖", "pill-grade-s"],
    SETTLE_WON: ["结算赢", "pill-a"],
    SETTLE_LOST: ["结算亏", "pill-red"],
  };
  const rows = (a.action_log || []).filter((e) => {
    if (arenaLogStrat !== "all" && e.sid !== arenaLogStrat) return false;
    if (arenaLogType !== "all" && !String(e.action || "").startsWith(arenaLogType)) return false;
    return true;
  });
  body.innerHTML = rows.slice(0, 150).map((e) => {
    const [lbl, cls] = actMap[e.action] || [e.action || "-", ""];
    const amt = Number(e.amount_usd || 0);
    const aCls = amt > 0 ? "pnl-pos" : (amt < 0 ? "pnl-neg" : "");
    const pVal = e.pnl_usd;
    const pHtml = (pVal === null || pVal === undefined) ? '<span class="muted">—</span>' : `<span class="${pVal > 0 ? "pnl-pos" : (pVal < 0 ? "pnl-neg" : "")}">${fmtSignedUsd(pVal)}</span>`;
    return `<tr>
      <td style="white-space:nowrap;font-size:11.5px;">${esc(fmtTimeLocal(e.ts))}</td>
      <td style="white-space:nowrap;"><b>${esc(e.sid)}</b></td>
      <td><span class="pill ${cls}">${esc(lbl)}</span></td>
      <td><div style="font-size:12px;">${esc(e.event_title)}</div><div class="muted" style="font-size:11px;">${esc(e.bucket_label)}</div></td>
      <td style="white-space:nowrap;font-size:11.5px;">${esc(e.side)}</td>
      <td style="white-space:nowrap;font-size:12px;">${Number(e.shares || 0).toFixed(2)}</td>
      <td style="white-space:nowrap;font-size:12px;">${(Number(e.price || 0) * 100).toFixed(1)}¢</td>
      <td class="${aCls}" style="white-space:nowrap;font-size:12px;">${fmtSignedUsd(amt)}</td>
      <td style="white-space:nowrap;font-size:12px;">$${Number(e.fee_usd || 0).toFixed(2)}</td>
      <td style="white-space:nowrap;font-size:12px;">${pHtml}</td>
      <td style="min-width:200px;font-size:11.5px;" class="muted">${esc(e.detail_cn)}</td>
    </tr>`;
  }).join("") || '<tr><td colspan="11" class="muted" style="text-align:center;padding:18px;">暂无匹配的操作流水记录</td></tr>';
}

function renderArena() {
  const a = DATA && DATA.v6_arena;
  if (!a || !Array.isArray(a.rankings)) return;
  const badge = $("badgeArena");
  if (badge) badge.textContent = String(a.rankings.length || 10);

  const totEq = Number(a.total_equity_usd || 10000);
  const totPnl = Number(a.total_pnl_usd || 0);
  const totRet = Number(a.total_ret_pct || 0);
  const eqEl = $("arenaTotalEq");
  if (eqEl) eqEl.textContent = `$${fmtNum(totEq, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const metaEl = $("arenaTotalMeta");
  if (metaEl) metaEl.textContent = `总盈亏 ${fmtSignedUsd(totPnl)} (${totRet >= 0 ? "+" : ""}${totRet.toFixed(2)}%) · 累计手续费 $${Number(a.total_fees_usd || 0).toFixed(2)}`;
  const openEl = $("arenaOpenLegs");
  if (openEl) openEl.textContent = String(a.total_open_legs || 0);
  const cycEl = $("arenaCycleMeta");
  if (cycEl) cycEl.textContent = `已运行 ${a.cycle_count || 0} 轮 · 更新于 ${fmtTimeLocal(a.updated_at)}`;

  const leader = a.leader || a.rankings[0];
  if (leader && $("arenaLeaderName")) {
    $("arenaLeaderName").textContent = `${leader.id} ${leader.name_cn}`;
    $("arenaLeaderMeta").textContent = `净值 $${fmtNum(leader.equity_usd, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} (${leader.ret_pct >= 0 ? "+" : ""}${Number(leader.ret_pct).toFixed(2)}%)`;
  }
  const totW = a.rankings.reduce((s, r) => s + Number(r.won_count || 0) + Number(r.lost_count || 0), 0);
  const totM = a.rankings.reduce((s, r) => s + Number(r.merged_count || 0), 0);
  const totE = a.rankings.reduce((s, r) => s + Number(r.exited_count || 0), 0);
  if ($("arenaSettleStat")) $("arenaSettleStat").textContent = `${totW} / ${totM} / ${totE}`;

  renderArenaChart(a.equity_curve || [], a.rankings);
  renderArenaActionLog(a);

  // Populate strategy dropdown once / keep selection
  const sel = $("arenaStratSelect");
  if (sel && sel.options.length <= 1) {
    a.rankings.slice().sort((x, y) => x.id.localeCompare(y.id)).forEach((r) => {
      const opt = document.createElement("option");
      opt.value = r.id;
      opt.textContent = `${r.id} ${r.name_cn}`;
      sel.appendChild(opt);
    });
  }

  // Ranking table
  const rkBody = $("arenaRankingBody");
  if (rkBody) {
    const filteredR = a.rankings.filter((r) => arenaFormFilter === "all" || r.formation === arenaFormFilter);
    rkBody.innerHTML = filteredR.map((r) => {
      const rank = a.rankings.indexOf(r) + 1;
      const pCls = r.total_pnl_usd > 0 ? "pnl-pos" : (r.total_pnl_usd < 0 ? "pnl-neg" : "");
      return `<tr>
        <td><b>#${rank}</b></td>
        <td><b>${esc(r.id)} ${esc(r.name_cn)}</b><div class="muted" style="font-size:11px;">原型：${esc(r.prototype)}</div></td>
        <td>${arenaFormBadge(r.formation)}</td>
        <td style="white-space:nowrap;">${esc(r.sector)}</td>
        <td><b>$${fmtNum(r.equity_usd, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</b></td>
        <td class="${pCls}"><b>${fmtSignedUsd(r.total_pnl_usd)}</b> <span style="font-size:11px;">(${r.ret_pct >= 0 ? "+" : ""}${Number(r.ret_pct).toFixed(2)}%)</span></td>
        <td style="white-space:nowrap;font-size:12px;">${fmtSignedUsd(r.realized_pnl_usd)} / ${fmtSignedUsd(r.unrealized_pnl_usd)}</td>
        <td>$${Number(r.fees_paid_usd || 0).toFixed(2)}</td>
        <td style="white-space:nowrap;">${r.won_count}/${r.lost_count}/${r.merged_count}/${r.exited_count}</td>
        <td>${r.open_legs} <span class="muted" style="font-size:11px;">(${r.events_count}盘)</span></td>
        <td style="min-width:220px;font-size:11.5px;" class="muted">${esc(r.logic_cn)}</td>
      </tr>`;
    }).join("");
  }

  // Positions blotter
  const posBody = $("arenaPositionsBody");
  if (posBody) {
    const pos = (a.positions || []).filter((p) => {
      if (arenaStratFilter !== "all" && p.strategy_id !== arenaStratFilter) return false;
      if (arenaStatusFilter === "OPEN" && p.status !== "OPEN") return false;
      if (arenaStatusFilter === "CLOSED" && p.status === "OPEN") return false;
      return true;
    });
    posBody.innerHTML = pos.slice(0, 140).map((p) => {
      const pCls = Number(p.pnl_usd || 0) > 0 ? "pnl-pos" : (Number(p.pnl_usd || 0) < 0 ? "pnl-neg" : "");
      const sideCls = p.side === "YES" ? "pill-a" : "pill-b";
      const tSpan = p.closed_at ? `${fmtTimeLocal(p.opened_at)}<div class="muted" style="font-size:10.5px;">→ ${fmtTimeLocal(p.closed_at)}</div>` : `${fmtTimeLocal(p.opened_at)}<div class="muted" style="font-size:10.5px;">→ 持仓中</div>`;
      const payStr = p.status === "OPEN" ? "未结算" : `$${Number(p.payout_usd || 0).toFixed(2)}`;
      return `<tr>
        <td style="white-space:nowrap;font-size:11.5px;">${tSpan}</td>
        <td style="white-space:nowrap;"><b>${esc(p.strategy_id)}</b><div class="muted" style="font-size:11px;">${esc(p.formation)}</div></td>
        <td><div style="font-size:12px;">${esc(p.event_title)}</div><div class="muted" style="font-size:11px;">${esc(p.bucket_label)}</div></td>
        <td><span class="pill ${sideCls}">${esc(p.side)}${p.is_maker ? "·M" : ""}</span></td>
        <td style="white-space:nowrap;font-size:12px;"><b>${Number(p.shares || 0).toFixed(2)}</b></td>
        <td style="white-space:nowrap;font-size:12px;">${(Number(p.entry_price || 0) * 100).toFixed(1)}¢ → ${(Number(p.current_price || 0) * 100).toFixed(1)}¢</td>
        <td style="white-space:nowrap;font-size:12px;">$${Number(p.cost_usd || 0).toFixed(2)} → ${payStr} <div class="muted" style="font-size:10.5px;">费 $${Number(p.fee_usd || 0).toFixed(2)}</div></td>
        <td class="${pCls}" style="white-space:nowrap;">${fmtSignedUsd(p.pnl_usd)}</td>
        <td><span class="pill">${esc(p.status)}</span></td>
        <td style="min-width:190px;font-size:11.5px;" class="muted">${esc(p.reason_cn)}</td>
      </tr>`;
    }).join("") || '<tr><td colspan="10" class="muted" style="text-align:center;padding:18px;">暂无匹配的多腿仓位记录</td></tr>';
  }
}

function renderAll() {
  if (!DATA) return;
  renderHeaderAndKpis();
  renderOverview();
  renderB1();
  renderB3();
  renderA4();
  renderSmartMoney();
  renderArena();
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

  if ($("arenaFormFilters")) {
    $("arenaFormFilters").addEventListener("click", (e) => {
      const chip = e.target.closest(".chip");
      if (!chip) return;
      arenaFormFilter = chip.dataset.form;
      $("arenaFormFilters").querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c === chip));
      if (DATA) renderArena();
    });
  }
  if ($("arenaStatusFilters")) {
    $("arenaStatusFilters").addEventListener("click", (e) => {
      const chip = e.target.closest(".chip");
      if (!chip) return;
      arenaStatusFilter = chip.dataset.st;
      $("arenaStatusFilters").querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c === chip));
      if (DATA) renderArena();
    });
  }
  if ($("arenaStratSelect")) {
    $("arenaStratSelect").addEventListener("change", (e) => {
      arenaStratFilter = e.target.value;
      if (DATA) renderArena();
    });
  }
  if ($("arenaLogType")) {
    $("arenaLogType").addEventListener("click", (e) => {
      const chip = e.target.closest(".chip");
      if (!chip) return;
      arenaLogType = chip.dataset.act;
      $("arenaLogType").querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c === chip));
      if (DATA) renderArena();
    });
  }
  if ($("arenaLogStrat")) {
    $("arenaLogStrat").addEventListener("change", (e) => {
      arenaLogStrat = e.target.value;
      if (DATA) renderArena();
    });
  }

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
