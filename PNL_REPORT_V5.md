# Polymarket 学霸融合版 v5 · 独立影子盘账本（自动更新）

> **最后更新时间**：2027-01-02 18:59:35 (UTC+8)  
> **启动时间**：2026-12-20 15:38 (UTC+8)  
> **核心配方**：`BRYCE_SAFE_NO` (74–93¢纯NO) + `ULTIMA_CENTER_YES` (15–58¢低价YES) + `NOSTRADAMUS_TMIN` (最低温蓝海) + `HWReborn` 微仓分散 + `hello.67` 跨时反向锁利 (`≤93¢`)  
> **返回总账**：[PNL_REPORT.md](./PNL_REPORT.md) | **CSV 下载**：`docs/data/trades_v5.csv`

## 一、v5 核心收益与校准度

| 指标 | 数值 |
| :--- | :--- |
| 独立本金 / 当前净值 | **$100.00** / **$88.56** (**-11.44%**) |
| Alpha vs v3 / vs v4 | **-10.24%** / **-31.96%** |
| 已实现 / 浮动盈亏 | **-$10.83** / **-$0.61** |
| 最大回撤 | **-13.12%** |
| 跨时锁利 / 自动止盈 | **6 笔** / **3 笔** |
| Brier 校准度 (BSS vs 盘口) | **-39.7%** (n=9, 模型=0.4119, 盘口=0.2949) |

## 二、分渠道归因

| 渠道 | 总单数 | 持仓 | 胜 / 负 | 合计盈亏 |
| :--- | :---: | :---: | :---: | :---: |
| `BRYCE_SAFE_NO` | 2 | 0 | 1 / 1 | **-$3.89** |
| `METAR_DET` | 1 | 0 | 0 / 1 | **-$4.50** |
| `NOSTRADAMUS_TMIN` | 16 | 2 | 11 / 3 | **-$4.23** |
| `ULTIMA_CENTER_YES` | 1 | 0 | 1 / 0 | **+$1.18** |

## 三、v5 完整模拟交易流水

| 开仓时间 (UTC+8) | 渠道 | 市场标的 | 方向 | 买入价 | 现价/退出 | 仓位 | 盈亏 | 状态 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| 2027-01-02 11:34 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Tokyo on January 3? [4°C] | **NO** | 77.0¢ | 71.0¢ | $4.00 | **-$0.32** | 持仓中 |
| 2027-01-02 07:01 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Seoul (Incheon) on January 3? [-10°C] | **NO** | 79.0¢ | 73.5¢ | $4.00 | **-$0.29** | 持仓中 |
| 2026-12-30 19:01 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Seoul (Incheon) on December 31? [-6°C] | **NO** | 70.0¢ | 99.9¢ | $4.00 | **+$1.67** | 自动止盈(95c) |
| 2026-12-29 02:00 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Milan on December 29? [-3°C] | **NO** | 79.0¢ | 0.0¢ | $4.00 | **-$4.00** | 已结算·负 |
| 2026-12-28 00:26 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Paris on December 28? [10°C] | **NO** | 80.0¢ | 100.0¢ | $4.00 | **+$0.99** | 已结算·胜 |
| 2026-12-28 00:26 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Karachi on December 28? [5°C] | **NO** | 86.0¢ | 100.0¢ | $4.00 | **+$0.64** | 已结算·胜 |
| 2026-12-26 21:55 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Chengdu on December 27? [0°C] | **NO** | 79.0¢ | 99.9¢ | $4.00 | **+$1.04** | 自动止盈(95c) |
| 2026-12-26 21:55 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Beijing on December 27? [-12°C] | **NO** | 75.0¢ | 0.0¢ | $4.00 | **-$4.00** | 已结算·负 |
| 2026-12-26 14:54 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Karachi on December 26? [9°C] | **NO** | 90.0¢ | 100.0¢ | $4.00 | **+$0.44** | 已结算·胜 |
| 2026-12-25 12:42 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Miami on December 24? [66°F to 67°F] | **NO** | 83.8¢ | 99.4¢ | $4.00 | **+$0.74** | 🔒 跨时锁利(84c) |
| 2026-12-24 22:38 | `V5_BRYCE_SAFE_NO` | Highest temperature in Cape Town on December 25? [33°C] | **NO** | 88.0¢ | 100.0¢ | $4.50 | **+$0.61** | 已结算·胜 |
| 2026-12-24 21:48 | `V5_METAR_DET` | Highest temperature in Karachi on December 24? [25°C] | **NO** | 75.0¢ | 0.0¢ | $4.50 | **-$4.50** | 已结算·负 |
| 2026-12-24 09:51 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Seoul (Incheon) on December 25? [-7°C] | **NO** | 74.0¢ | 82.0¢ | $4.00 | **+$0.41** | 🔒 跨时锁利(92c) |
| 2026-12-24 01:15 | `V5_BRYCE_SAFE_NO` | Highest temperature in Seoul (Incheon) on December 24? [6°C] | **NO** | 84.0¢ | 0.0¢ | $4.50 | **-$4.50** | 已结算·负 |
| 2026-12-23 23:16 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Miami on December 24? [70°F to 71°F] | **NO** | 81.0¢ | 88.8¢ | $4.00 | **+$0.37** | 🔒 跨时锁利(92c) |
| 2026-12-22 17:38 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Tokyo on December 23? [6°C] | **NO** | 78.0¢ | 99.9¢ | $4.00 | **+$1.10** | 自动止盈(95c) |
| 2026-12-22 09:52 | `V5_ULTIMA_CENTER_YES` | Highest temperature in London on December 22? [8°C] | **YES** | 36.0¢ | 46.0¢ | $4.50 | **+$1.18** | 🔒 跨时锁利(90c) |
| 2026-12-22 00:34 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Beijing on December 22? [-12°C] | **NO** | 79.0¢ | 91.0¢ | $4.00 | **+$0.59** | 🔒 跨时锁利(88c) |
| 2026-12-21 13:49 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in Tokyo on December 22? [1°C] | **NO** | 79.0¢ | 87.0¢ | $4.00 | **+$0.39** | 🔒 跨时锁利(92c) |
| 2026-12-20 17:24 | `V5_NOSTRADAMUS_TMIN` | Lowest temperature in NYC on December 20? [34°F to 35°F] | **YES** | 34.0¢ | 0.0¢ | $4.00 | **-$4.00** | 已结算·负 |
