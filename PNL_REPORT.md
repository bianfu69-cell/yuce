# Polymarket 云端自动模拟盘 · 收益总账（自动更新）

> **最后更新时间**：2027-01-02 11:34:59 (UTC+8)  
> **在线可视化看板**：https://bianfu69-cell.github.io/yuce/  
> **版本对比账本**：[PNL_REPORT_V4.md](./PNL_REPORT_V4.md) · [PNL_REPORT_V5.md](./PNL_REPORT_V5.md) | **加密研究**：[CRYPTO_PLAYBOOKS.md](./CRYPTO_PLAYBOOKS.md) | **CSV 下载**：`docs/data/trades.csv` / `trades_v4.csv` / `trades_v5.csv`

> **投委会方向复评提醒**：🔔 已达投委会方向复评节点（已运行 12.8 天 / 最高结算 103 笔），请召开全团队复评！（进度 `100.0%` · `v4` 结算 103 笔 · `v5` 结算 18 笔）

> - ⚠️ 链上验真 Maker 显著跑赢 Taker (>3%)：建议把主执行路径切换为 0 费率被动限价挂单
> - ⚠️ v4 模型 Brier 校准技巧分 -86.0% (<-5%)：概率劣于市场盘口，需回炉重校 EMOS

## 实盘级成交仿真 & `$10 / $100 / $1,000` 容量压力测试（`v5_real`）

| 执行口径 | 独立净值 | 收益率 | 成交率 | 平均滑点 / 挂单中 | vs 理想 v5 差距 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| 理想 v5（基准对照） | **$89.05** | -10.95% | 100% | L1 即时价 | 基准 |
| 12s延迟抢单 Taker (`v5_real_taker`) | **$88.41** | -11.59% | 100.0% (漏0) | +0.03¢ | -0.64% |
| 链上成交验真 Maker (`v5_real_maker`) | **$97.67** | -2.33% | 60.0% (过期8) | 挂单 1 笔 (0%费) | +8.62% |

> **容量压力快照**（中位最大正 EV 容量 **`$1838.97`**，样本 12 个活信号）：`$10` 可行 `100.0%` / 滑点 `0.01¢` · `$100` 可行 `100.0%` / 滑点 `2.23¢` · `$1000` 可行 `83.3%` / 滑点 `12.21¢`

## 零、🏆 投委会三版本同台 PK（v3 冠军 vs v4 挑战者 vs v5 学霸融合）

> 详见组织制度 [QUANT_ORG_SOP.md](./QUANT_ORG_SOP.md) ｜ 套路百科 [PLAYBOOK_ENCYCLOPEDIA.md](./PLAYBOOK_ENCYCLOPEDIA.md)

| 对比指标 | 冠军版 v3 | 挑战者版 v4 | 学霸融合版 v5 |
| :--- | :---: | :---: | :---: |
| 当前净值 | **$98.27** | **$108.94** | **$89.05** |
| 累计收益率 | **-1.73%** | **+8.94%** | **-10.95%** |
| 已实现 / 浮动盈亏 | +$9.02 / -$10.75 | +$36.25 / -$27.31 | -$10.83 / -$0.12 |
| 最大回撤 | -39.43% | -35.22% | -13.12% |
| 准结算胜率 | 46.4% | 53.8% | 72.2% |
| 盈亏比 (PF) | 1.05 | 1.12 | 0.48 |
| Brier 校准技巧分 (BSS) | -48.9% | -86.0% | -39.7% |
| 锁利 / 自动止盈 | 0 / 0 | 0 / 54 | **6 / 3** |

👉 [v4 账本 → PNL_REPORT_V4.md](./PNL_REPORT_V4.md) ｜ [v5 账本 → PNL_REPORT_V5.md](./PNL_REPORT_V5.md)

## 一、v3 冠军版核心收益总览

| 指标 | 数值 |
| :--- | :--- |
| 初始模拟本金 | **$100.00** |
| 当前综合净值 | **$98.27**（总收益 **-$1.73 / -1.73%**） |
| 已实现盈亏 / 浮动盈亏 | **+$9.02** / **-$10.75** |
| 历史最高净值 / 最大回撤 | **$161.82** / **-39.43%（-$63.80）** |
| 已结算胜率 | **48.1%**（胜 26 / 负 28，持仓中 9 笔） |
| 准结算综合胜率 | **46.4%（含 0 笔 ≥98¢ 锁胜 / 2 笔 ≤2¢ 锁负待结算）** |
| 盈亏比（Profit Factor） | **1.05**（均赢 +$8.88 / 均亏 -$7.82） |
| 累计云端自动巡检轮数 | **100 轮** |

## 二、三策略收益对比（B1 vs B3 vs A4）

| 策略 | 当前持仓/槽位 | 胜 / 负（A4为成交/熔断） | 胜率 | 已实现盈亏 | 浮动盈亏 | 合计盈亏 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `B1_WEATHER_V3` | 5 | 26 / 28 | 48.1% | +$11.91 | -$15.46 | **-$3.55** |
| `B3_ORNN_QUANT` | 4 | 0 / 0 | - | $0.00 | +$4.51 | **+$4.51** |
| `A4_MM_SIM` | 3 | 24 / 19 | - | -$2.89 | +$0.20 | **-$2.69** |

### B1 归因拆解（不含早期最低温误单）

| 维度 | 准结算胜负 | 胜率 | 盈亏 |
| :--- | :---: | :---: | :---: |
| `A+`（双源共振 / 实测锁定） | 15 胜 / 15 负 | 50.0% | **-$13.07** |
| `A`（单源预测） | 11 胜 / 14 负 | 44.0% | **+$17.00** |
| 方向 `NO` | 25 胜 / 28 负 | 47.2% | **+$7.49** |
| 方向 `YES` | 1 胜 / 1 负 | 50.0% | **-$3.56** |

## 三、每日收益台账（北京时间 UTC+8）

| 日期 | 日初净值 | 日终/最新净值 | 当日盈亏 | 当日收益率 | 盘中最高 / 最低 | 巡检轮数 | 开仓 / 胜 / 负 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 2027-01-02 | $112.13 | **$98.27** | **-$13.86** | -12.36% | $107.69 / $98.02 | 3 | 3 / 0 / 0 |
| 2027-01-01 | $104.36 | **$112.13** | **+$7.77** | +7.45% | $112.13 / $107.76 | 3 | 1 / 2 / 1 |
| 2026-12-31 | $123.83 | **$104.36** | **-$19.47** | -15.72% | $111.55 / $103.87 | 4 | 4 / 0 / 2 |
| 2026-12-30 | $136.80 | **$123.83** | **-$12.97** | -9.48% | $140.45 / $121.93 | 4 | 2 / 1 / 2 |
| 2026-12-29 | $147.96 | **$136.80** | **-$11.16** | -7.54% | $147.57 / $135.06 | 3 | 3 / 0 / 4 |
| 2026-12-28 | $159.75 | **$147.96** | **-$11.79** | -7.38% | $161.82 / $147.96 | 4 | 3 / 1 / 0 |
| 2026-12-27 | $153.98 | **$159.75** | **+$5.77** | +3.75% | $159.75 / $148.96 | 4 | 1 / 2 / 1 |
| 2026-12-26 | $151.53 | **$153.98** | **+$2.45** | +1.62% | $153.98 / $147.55 | 4 | 2 / 2 / 1 |
| 2026-12-25 | $129.53 | **$151.53** | **+$22.00** | +16.98% | $154.70 / $125.62 | 26 | 2 / 2 / 0 |
| 2026-12-24 | $116.35 | **$129.53** | **+$13.18** | +11.33% | $129.53 / $116.75 | 25 | 5 / 3 / 2 |
| 2026-12-23 | $109.37 | **$116.35** | **+$6.98** | +6.38% | $116.35 / $98.70 | 26 | 5 / 1 / 3 |
| 2026-12-22 | $115.04 | **$109.37** | **-$5.67** | -4.93% | $117.01 / $98.53 | 26 | 5 / 2 / 3 |
| 2026-12-21 | $119.03 | **$115.04** | **-$3.99** | -3.35% | $123.94 / $113.54 | 23 | 5 / 3 / 2 |
| 2026-12-20 | $126.68 | **$119.03** | **-$7.65** | -6.04% | $130.42 / $117.28 | 40 | 3 / 1 / 2 |
| 2026-12-19 | $139.85 | **$126.68** | **-$13.17** | -9.42% | $145.83 / $125.00 | 35 | 6 / 1 / 3 |
| 2026-12-18 | $130.14 | **$139.85** | **+$9.71** | +7.46% | $141.95 / $127.49 | 29 | 4 / 5 / 1 |
| 2026-12-17 | $100.00 | **$130.14** | **+$30.14** | +30.14% | $130.14 / $91.58 | 14 | 9 / 0 / 1 |

## 四、完整模拟交易流水（按开仓时间倒序）

| 开仓时间 (UTC+8) | 策略 | 市场标的 | 方向 | 买入价 | 现价/结算 | 仓位 | 盈亏 | 状态 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| 2027-01-02 07:01 | `B1_WEATHER_V3` | Highest temperature in Chicago on January 2? [40°F to 41°F] | **NO** | 49.0¢ | 48.0¢ | $8.00 | **-$0.20** | 持仓中 |
| 2027-01-02 01:38 | `B1_WEATHER_V3` | Highest temperature in Buenos Aires on January 2? [31°C] | **NO** | 45.0¢ | 42.0¢ | $8.00 | **-$0.57** | 持仓中 |
| 2027-01-02 01:38 | `B1_WEATHER_V3` | Highest temperature in Austin on January 2? [76°F to 77°F] | **NO** | 54.0¢ | 63.0¢ | $8.00 | **+$1.29** | 持仓中 |
| 2027-01-01 05:28 | `B1_WEATHER_V3` | Highest temperature in Miami on January 1? [74°F to 75°F] | **NO** | 29.0¢ | 0.1¢ | $8.00 | **-$7.99** | 锁负待结算 |
| 2026-12-31 23:07 | `B1_WEATHER_V3` | Highest temperature in Atlanta on January 1? [58°F to 59°F] | **NO** | 57.0¢ | 0.1¢ | $8.00 | **-$7.99** | 锁负待结算 |
| 2026-12-31 08:15 | `B1_WEATHER_V3` | Highest temperature in San Francisco on December 31? [58°F to 59°F] | **NO** | 57.0¢ | 100.0¢ | $8.00 | **+$5.97** | 已结算·胜 |
| 2026-12-31 02:38 | `B1_WEATHER_V3` | Highest temperature in Miami on December 31? [72°F to 73°F] | **NO** | 56.0¢ | 100.0¢ | $8.00 | **+$6.22** | 已结算·胜 |
| 2026-12-31 02:38 | `B1_WEATHER_V3` | Highest temperature in Atlanta on December 31? [52°F to 53°F] | **NO** | 39.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-30 00:57 | `B1_WEATHER_V3` | Highest temperature in Dallas on December 30? [62°F to 63°F] | **NO** | 45.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-30 00:57 | `B1_WEATHER_V3` | Highest temperature in NYC on December 30? [44°F to 45°F] | **NO** | 38.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-29 09:37 | `B1_WEATHER_V3` | Highest temperature in Houston on December 29? [62°F to 63°F] | **NO** | 72.0¢ | 100.0¢ | $8.00 | **+$3.08** | 已结算·胜 |
| 2026-12-29 09:37 | `B1_WEATHER_V3` | Highest temperature in NYC on December 29? [46°F to 47°F] | **NO** | 39.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-29 02:00 | `B1_WEATHER_V3` | Highest temperature in Atlanta on December 29? [48°F to 49°F] | **NO** | 49.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-28 04:51 | `B1_WEATHER_V3` | Highest temperature in NYC on December 28? [48°F to 49°F] | **NO** | 45.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-28 00:26 | `B1_WEATHER_V3` | Highest temperature in Austin on December 28? [66°F to 67°F] | **NO** | 46.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-28 00:26 | `B1_WEATHER_V3` | Highest temperature in Houston on December 27? [64°F to 65°F] | **NO** | 42.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-27 02:34 | `B1_WEATHER_V3` | Highest temperature in Atlanta on December 27? [44°F to 45°F] | **NO** | 57.0¢ | 100.0¢ | $8.00 | **+$5.97** | 已结算·胜 |
| 2026-12-26 21:55 | `B1_WEATHER_V3` | Highest temperature in NYC on December 26? [48°F to 49°F] | **NO** | 64.0¢ | 100.0¢ | $8.00 | **+$4.46** | 已结算·胜 |
| 2026-12-26 21:55 | `B1_WEATHER_V3` | Highest temperature in Los Angeles on December 27? [70°F to 71°F] | **NO** | 55.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-25 16:43 | `B1_WEATHER_V3` | Highest temperature in Austin on December 26? [74°F to 75°F] | **NO** | 34.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-25 15:56 | `B1_WEATHER_V3` | Highest temperature in Dallas on December 26? [68°F to 69°F] | **NO** | 38.0¢ | 100.0¢ | $8.00 | **+$12.92** | 已结算·胜 |
| 2026-12-24 20:36 | `B1_WEATHER_V3` | Highest temperature in Dallas on December 25? [60°F to 61°F] | **NO** | 33.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-24 18:42 | `B1_WEATHER_V3` | Highest temperature in Miami on December 25? [64°F to 65°F] | **NO** | 75.0¢ | 100.0¢ | $8.00 | **+$2.64** | 已结算·胜 |
| 2026-12-24 16:45 | `B1_WEATHER_V3` | Highest temperature in NYC on December 25? [54°F to 55°F] | **NO** | 78.0¢ | 100.0¢ | $8.00 | **+$2.23** | 已结算·胜 |
| 2026-12-24 08:37 | `B1_WEATHER_V3` | Highest temperature in Austin on December 24? [54°F to 55°F] | **NO** | 44.0¢ | 100.0¢ | $8.00 | **+$10.08** | 已结算·胜 |
| 2026-12-24 08:37 | `B1_WEATHER_V3` | Highest temperature in Miami on December 24? [84°F to 85°F] | **NO** | 28.0¢ | 100.0¢ | $8.00 | **+$20.37** | 已结算·胜 |
| 2026-12-23 18:38 | `B1_WEATHER_V3` | Highest temperature in Madrid on December 23? [13°C] | **NO** | 52.0¢ | 100.0¢ | $8.00 | **+$7.31** | 已结算·胜 |
| 2026-12-23 15:54 | `B1_WEATHER_V3` | Highest temperature in Wellington on December 24? [20°C] | **NO** | 50.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-23 10:39 | `B1_WEATHER_V3` | Highest temperature in Houston on December 23? [70°F to 71°F] | **NO** | 50.0¢ | 100.0¢ | $8.00 | **+$7.92** | 已结算·胜 |
| 2026-12-23 05:08 | `B3_ORNN_QUANT` | B300 average rental price in January 2027? [Above $10.50] | **NO** | 54.0¢ | 89.5¢ | $4.56 | **+$3.00** | 持仓中 |
| 2026-12-23 01:14 | `B1_WEATHER_V3` | Highest temperature in Los Angeles on December 23? [62°F to 63°F] | **NO** | 31.0¢ | 100.0¢ | $8.00 | **+$17.63** | 已结算·胜 |
| 2026-12-22 15:55 | `B1_WEATHER_V3` | Highest temperature in Amsterdam on December 23? [11°C] | **NO** | 41.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-22 08:48 | `B1_WEATHER_V3` | Highest temperature in Miami on December 22? [78°F to 79°F] | **NO** | 40.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-22 08:48 | `B1_WEATHER_V3` | Highest temperature in Los Angeles on December 22? [58°F to 59°F] | **NO** | 42.0¢ | 100.0¢ | $8.00 | **+$10.94** | 已结算·胜 |
| 2026-12-22 08:00 | `B1_WEATHER_V3` | Highest temperature in Tokyo on December 22? [10°C] | **NO** | 52.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-22 07:29 | `B1_WEATHER_V3` | Highest temperature in London on December 22? [9°C] | **NO** | 38.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-21 12:49 | `B1_WEATHER_V3` | Highest temperature in Munich on December 21? [6°C] | **NO** | 61.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-21 12:49 | `B1_WEATHER_V3` | Highest temperature in Madrid on December 21? [9°C] | **NO** | 44.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-21 05:33 | `B1_WEATHER_V3` | Highest temperature in Los Angeles on December 20? [70°F to 71°F] | **NO** | 14.0¢ | 0.0¢ | $3.95 | **-$3.95** | 已结算·负 |
| 2026-12-21 04:31 | `B1_WEATHER_V3` | Highest temperature in Helsinki on December 21? [6°C] | **NO** | 34.0¢ | 100.0¢ | $8.00 | **+$15.38** | 已结算·胜 |
| 2026-12-21 01:41 | `B1_WEATHER_V3` | Highest temperature in NYC on December 21? [52°F to 53°F] | **NO** | 34.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-20 15:40 | `B1_WEATHER_V3` | Highest temperature in Paris on December 21? [10°C] | **NO** | 46.0¢ | 100.0¢ | $8.00 | **+$9.29** | 已结算·胜 |
| 2026-12-20 04:55 | `B1_WEATHER_V3` | Highest temperature in Beijing on December 20? [2°C] | **NO** | 47.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-20 01:23 | `B1_WEATHER_V3` | Highest temperature in Lucknow on December 20? [21°C] | **NO** | 55.0¢ | 100.0¢ | $8.00 | **+$6.55** | 已结算·胜 |
| 2026-12-19 21:14 | `B1_WEATHER_V3` | Highest temperature in Hong Kong on December 20? [15°C] | **NO** | 60.0¢ | 100.0¢ | $8.00 | **+$5.33** | 已结算·胜 |
| 2026-12-19 17:02 | `B1_WEATHER_V3` | Highest temperature in NYC on December 19? [40°F to 41°F] | **NO** | 31.0¢ | 0.0¢ | $7.99 | **-$7.99** | 已结算·负 |
| 2026-12-19 15:38 | `B3_ORNN_QUANT` | H100 average rental price in March 2027? [Above $2.80] | **NO** | 60.0¢ | 59.5¢ | $5.17 | **-$0.04** | 持仓中 |
| 2026-12-19 06:00 | `B1_WEATHER_V3` | Highest temperature in Wellington on December 19? [21°C] | **YES** | 51.0¢ | 0.0¢ | $6.99 | **-$6.99** | 已结算·负 |
| 2026-12-19 03:17 | `B1_WEATHER_V3` | Highest temperature in Lucknow on December 19? [20°C] | **NO** | 61.0¢ | 100.0¢ | $8.00 | **+$5.11** | 已结算·胜 |
| 2026-12-19 00:30 | `B1_WEATHER_V3` | Highest temperature in Houston on December 18? [64-65°F] | **NO** | 70.0¢ | 100.0¢ | $8.00 | **+$3.43** | 已结算·胜 |
| 2026-12-18 19:26 | `B1_WEATHER_V3` | Highest temperature in Hong Kong on December 19? [20°C] | **NO** | 32.0¢ | 100.0¢ | $8.00 | **+$17.00** | 已结算·胜 |
| 2026-12-18 16:37 | `B1_WEATHER_V3` | Highest temperature in Shanghai on December 19? [9°C] | **NO** | 35.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-18 05:02 | `B1_WEATHER_V3` | Lowest temperature in Tokyo on December 18? [6°C] | **NO** | 76.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-18 04:24 | `B1_WEATHER_V3` | Highest temperature in Atlanta on December 18? [54-55°F] | **NO** | 46.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-17 22:17 | `B1_WEATHER_V3` | Highest temperature in Seoul (Incheon) on December 18? [6°C] | **NO** | 21.0¢ | 100.0¢ | $8.00 | **+$30.10** | 已结算·胜 |
| 2026-12-17 15:30 | `B3_ORNN_QUANT` | H100 average rental price in January 2027? [Above $2.70] | **NO** | 47.0¢ | 59.5¢ | $4.53 | **+$1.20** | 持仓中 |
| 2026-12-17 15:30 | `B1_WEATHER_V3` | Highest temperature in Lucknow on December 18? [21°C] | **NO** | 60.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-17 15:30 | `B1_WEATHER_V3` | Highest temperature in Tokyo on December 17? [9°C] | **YES** | 70.0¢ | 100.0¢ | $8.00 | **+$3.43** | 已结算·胜 |
| 2026-12-17 14:04 | `B3_ORNN_QUANT` | H100 average rental price in June 2027? [Above $2.80] | **NO** | 51.0¢ | 54.5¢ | $5.10 | **+$0.35** | 持仓中 |
| 2026-12-17 11:04 | `B1_WEATHER_V3` | Highest temperature in San Francisco on December 17? [56-57°F] | **NO** | 66.0¢ | 100.0¢ | $8.00 | **+$4.12** | 已结算·胜 |
| 2026-12-17 11:04 | `B1_WEATHER_V3` | Highest temperature in Houston on December 17? [64-65°F] | **NO** | 55.0¢ | 100.0¢ | $8.00 | **+$6.55** | 已结算·胜 |
| 2026-12-17 10:24 | `B1_WEATHER_V3` | Highest temperature in Lucknow on December 17? [21°C] | **NO** | 54.0¢ | 100.0¢ | $8.00 | **+$6.81** | 已结算·胜 |
| 2026-12-17 10:24 | `B1_WEATHER_V3` | Highest temperature in Miami on December 16? [72-73°F] | **NO** | 34.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |

## 五、A4 自动做市运行摘要（仅 v3 冠军版保留）

- 活跃做市槽位：**3 / 3** | 累计成交：**24 次** | 自动熔断保护：**19 次** | 估算流动性奖励：**$0.53**
- 槽位 `Will Nscale default before 2028?`：偏斜报价 `31.0¢ / 33.0¢`，库存 `0.0` 股，状态 `SAFE_MM`
- 槽位 `Will OpenAI’s market cap be between $1.25T and $1.5T at market close on IPO day by December 31, 2027?`：偏斜报价 `22.3¢ / 26.3¢`，库存 `10.0` 股，状态 `SAFE_MM`
- 槽位 `Will Crude Oil reach a new all-time high by March 31, 2027?`：偏斜报价 `12.0¢ / 14.0¢`，库存 `0.0` 股，状态 `SAFE_MM`
