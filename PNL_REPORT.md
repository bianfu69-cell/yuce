# Polymarket 云端自动模拟盘 · 收益总账（自动更新）

> **最后更新时间**：2026-12-19 21:14:39 (UTC+8)  
> **在线可视化看板**：https://bianfu69-cell.github.io/yuce/  
> **完整流水下载**：`docs/data/trades.csv`（每 30 分钟由 GitHub Actions 自动刷新、建仓并结算）

## 一、核心收益总览

| 指标 | 数值 |
| :--- | :--- |
| 初始模拟本金 | **$100.00** |
| 当前综合净值 | **$129.83**（总收益 **+$29.83 / +29.83%**） |
| 已实现盈亏 / 浮动盈亏 | **+$14.08** / **+$15.75** |
| 历史最高净值 / 最大回撤 | **$145.83** / **-13.58%（-$19.81）** |
| 已结算胜率 | **54.5%**（胜 6 / 负 5，持仓中 8 笔） |
| 准结算综合胜率 | **57.1%（含 2 笔 ≥98¢ 锁胜 / 1 笔 ≤2¢ 锁负待结算）** |
| 盈亏比（Profit Factor） | **1.40**（均赢 +$9.07 / 均亏 -$7.80） |
| 累计云端自动巡检轮数 | **72 轮** |

## 二、三策略收益对比（B1 vs B3 vs A4）

| 策略 | 当前持仓/槽位 | 胜 / 负（A4为成交/熔断） | 胜率 | 已实现盈亏 | 浮动盈亏 | 合计盈亏 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `B1_WEATHER_V3` | 5 | 6 / 5 | 54.5% | +$15.45 | +$13.78 | **+$29.23** |
| `B3_ORNN_QUANT` | 3 | 0 / 0 | - | $0.00 | +$1.37 | **+$1.37** |
| `A4_MM_SIM` | 3 | 12 / 8 | - | -$1.37 | +$0.60 | **-$0.77** |

## 三、每日收益台账（北京时间 UTC+8）

| 日期 | 日初净值 | 日终/最新净值 | 当日盈亏 | 当日收益率 | 盘中最高 / 最低 | 巡检轮数 | 开仓 / 胜 / 负 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 2026-12-19 | $139.85 | **$129.83** | **-$10.02** | -7.16% | $145.83 / $126.02 | 29 | 6 / 1 / 3 |
| 2026-12-18 | $130.14 | **$139.85** | **+$9.71** | +7.46% | $141.95 / $127.49 | 29 | 4 / 5 / 1 |
| 2026-12-17 | $100.00 | **$130.14** | **+$30.14** | +30.14% | $130.14 / $91.58 | 14 | 9 / 0 / 1 |

## 四、完整模拟交易流水（按开仓时间倒序）

| 开仓时间 (UTC+8) | 策略 | 市场标的 | 方向 | 买入价 | 现价/结算 | 仓位 | 盈亏 | 状态 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| 2026-12-19 21:14 | `B1_WEATHER_V3` | Highest temperature in Hong Kong on December 20? [15°C] | **NO** | 60.0¢ | 57.5¢ | $8.00 | **-$0.33** | 持仓中 |
| 2026-12-19 17:02 | `B1_WEATHER_V3` | Highest temperature in NYC on December 19? [40°F to 41°F] | **NO** | 31.0¢ | 31.0¢ | $7.99 | **$0.00** | 持仓中 |
| 2026-12-19 15:38 | `B3_ORNN_QUANT` | H100 average rental price in March 2027? [Above $2.80] | **NO** | 60.0¢ | 59.0¢ | $5.17 | **-$0.09** | 持仓中 |
| 2026-12-19 06:00 | `B1_WEATHER_V3` | Highest temperature in Wellington on December 19? [21°C] | **YES** | 51.0¢ | 0.0¢ | $6.99 | **-$6.99** | 已结算·负 |
| 2026-12-19 03:17 | `B1_WEATHER_V3` | Highest temperature in Lucknow on December 19? [20°C] | **NO** | 61.0¢ | 100.0¢ | $8.00 | **+$5.11** | 锁胜待结算 |
| 2026-12-19 00:30 | `B1_WEATHER_V3` | Highest temperature in Houston on December 18? [64-65°F] | **NO** | 70.0¢ | 100.0¢ | $8.00 | **+$3.43** | 已结算·胜 |
| 2026-12-18 19:26 | `B1_WEATHER_V3` | Highest temperature in Hong Kong on December 19? [20°C] | **NO** | 32.0¢ | 100.0¢ | $8.00 | **+$16.99** | 锁胜待结算 |
| 2026-12-18 16:37 | `B1_WEATHER_V3` | Highest temperature in Shanghai on December 19? [9°C] | **NO** | 35.0¢ | 0.1¢ | $8.00 | **-$7.99** | 锁负待结算 |
| 2026-12-18 05:02 | `B1_WEATHER_V3` | Lowest temperature in Tokyo on December 18? [6°C] | **NO** | 76.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-18 04:24 | `B1_WEATHER_V3` | Highest temperature in Atlanta on December 18? [54-55°F] | **NO** | 46.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-17 22:17 | `B1_WEATHER_V3` | Highest temperature in Seoul (Incheon) on December 18? [6°C] | **NO** | 21.0¢ | 100.0¢ | $8.00 | **+$30.10** | 已结算·胜 |
| 2026-12-17 15:30 | `B3_ORNN_QUANT` | H100 average rental price in January 2027? [Above $2.70] | **NO** | 47.0¢ | 57.5¢ | $4.53 | **+$1.01** | 持仓中 |
| 2026-12-17 15:30 | `B1_WEATHER_V3` | Highest temperature in Lucknow on December 18? [21°C] | **NO** | 60.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |
| 2026-12-17 15:30 | `B1_WEATHER_V3` | Highest temperature in Tokyo on December 17? [9°C] | **YES** | 70.0¢ | 100.0¢ | $8.00 | **+$3.43** | 已结算·胜 |
| 2026-12-17 14:04 | `B3_ORNN_QUANT` | H100 average rental price in June 2027? [Above $2.80] | **NO** | 51.0¢ | 55.5¢ | $5.10 | **+$0.45** | 持仓中 |
| 2026-12-17 11:04 | `B1_WEATHER_V3` | Highest temperature in San Francisco on December 17? [56-57°F] | **NO** | 66.0¢ | 100.0¢ | $8.00 | **+$4.12** | 已结算·胜 |
| 2026-12-17 11:04 | `B1_WEATHER_V3` | Highest temperature in Houston on December 17? [64-65°F] | **NO** | 55.0¢ | 100.0¢ | $8.00 | **+$6.55** | 已结算·胜 |
| 2026-12-17 10:24 | `B1_WEATHER_V3` | Highest temperature in Lucknow on December 17? [21°C] | **NO** | 54.0¢ | 100.0¢ | $8.00 | **+$6.81** | 已结算·胜 |
| 2026-12-17 10:24 | `B1_WEATHER_V3` | Highest temperature in Miami on December 16? [72-73°F] | **NO** | 34.0¢ | 0.0¢ | $8.00 | **-$8.00** | 已结算·负 |

## 五、A4 自动做市运行摘要

- 活跃做市槽位：**3 / 3** | 累计成交：**12 次** | 自动熔断保护：**8 次** | 估算流动性奖励：**$0.23**
- 槽位 `Will the Fear & Greed Index be between 56 and 65 on December 24?`：偏斜报价 `9.7¢ / 14.4¢`，库存 `0.0` 股，状态 `SAFE_MM`
- 槽位 `Will the average Ornn H200 rental price in December 2026 be above $5.50?`：偏斜报价 `56.8¢ / 60.2¢`，库存 `30.0` 股，状态 `SAFE_MM`
- 槽位 `Next Claude Opus (5.6+) released by January 8, 2027?`：偏斜报价 `79.0¢ / 84.0¢`，库存 `0.0` 股，状态 `SAFE_MM`
