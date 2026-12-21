# Polymarket 挑战者版 (v4) · 独立模拟盘收益总账

> **最后更新时间**：2026-12-21 21:32:32 (UTC+8)  
> **启动时间**：2026-12-19 21:41 (UTC+8) | **v3 锚定净值**：`$127.25`  
> **返回冠军版总账**：[PNL_REPORT.md](./PNL_REPORT.md) | **在线 PK 看板**：https://bianfu69-cell.github.io/yuce/ | **CSV 流水**：`docs/data/trades_v4.csv`

> **v4 五项核心升级**：① 美国站 NWS 反向一票否决；② 贝叶斯盘口融合（双源 78/22、单源 65/35）；③ 黄金入场窗（≤28h、当地时间<17点）+ 单档 YES 高门槛；④ 分级控仓 + B1(≤$70)/B3(≤$20) 分池 + 停用 A4 慢速做市；⑤ 95¢ 含滑点自动止盈。

## 一、v4 核心收益与同期 PK 概览

| 指标 | 数值 |
| :--- | :--- |
| 初始独立本金 | **$100.00** |
| v4 当前净值 / 累计收益率 | **$112.83**（**+$12.83 / +12.83%**） |
| v3 同期收益率（同起跑线） | **-4.17%**（`$127.25` → `$121.94`） |
| 超额收益 Alpha（v4 − v3） | **+17.00%** |
| 已实现盈亏 / 浮动盈亏 | **+$20.96** / **-$8.13** |
| 历史最高净值 / 最大回撤 | **$117.51** / **-10.46%（-$12.29）** |
| 已结算胜率 / 准结算胜率 | **66.7%** / **58.8%（含 0 笔锁胜 / 2 笔锁负）** |
| 自动止盈笔数 (≥95¢) | **10 笔** |
| 盈亏比（Profit Factor） | **1.77** |

## 二、v4 策略分布与归因拆解

| 策略 | 持仓 | 胜 / 负 | 胜率 | 已实现 | 浮动 | 合计 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `B1_WEATHER_V4` | 12 | 10 / 5 | 66.7% | +$20.96 | -$7.24 | **+$13.72** |
| `B3_ORNN_V4` | 3 | 0 / 0 | - | $0.00 | -$0.89 | **-$0.89** |

### B1 归因拆解（不含早期最低温误单）

| 维度 | 准结算胜负 | 胜率 | 盈亏 |
| :--- | :---: | :---: | :---: |
| `A+`（双源共振 / 实测锁定） | 1 胜 / 2 负 | 33.3% | **-$6.23** |
| `A`（单源预测） | 9 胜 / 5 负 | 64.3% | **+$19.34** |
| 方向 `NO` | 10 胜 / 7 负 | 58.8% | **+$13.11** |
| 方向 `YES` | 0 胜 / 0 负 | - | **$0.00** |

## 三、v4 每日收益台账（北京时间 UTC+8）

| 日期 | 日初净值 | 日终/最新净值 | 当日盈亏 | 当日收益率 | 盘中最高 / 最低 | 巡检轮数 | 开仓 / 胜 / 负 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 2026-12-21 | $116.84 | **$112.83** | **-$4.01** | -3.43% | $116.86 / $105.22 | 21 | 13 / 4 / 4 |
| 2026-12-20 | $96.26 | **$116.84** | **+$20.58** | +21.38% | $117.51 / $93.24 | 40 | 11 / 6 / 1 |
| 2026-12-19 | $100.00 | **$96.26** | **-$3.74** | -3.74% | $99.79 / $95.43 | 6 | 6 / 0 / 0 |

## 四、v4 完整模拟交易流水

| 开仓时间 (UTC+8) | 策略 | 市场标的 | 方向 | 买入价 | 现价/退出 | 仓位 | 盈亏 | 状态 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| 2026-12-21 19:13 | `B1_WEATHER_V4` | Highest temperature in Wellington on December 22? [17°C] | **NO** | 50.3¢ | 51.5¢ | $4.28 | **+$0.11** | 持仓中 |
| 2026-12-21 19:13 | `B1_WEATHER_V4` | Highest temperature in Amsterdam on December 22? [9°C] | **NO** | 55.3¢ | 61.0¢ | $5.00 | **+$0.52** | 持仓中 |
| 2026-12-21 17:27 | `B1_WEATHER_V4` | Highest temperature in Helsinki on December 22? [6°C] | **NO** | 53.2¢ | 57.0¢ | $5.00 | **+$0.35** | 持仓中 |
| 2026-12-21 17:27 | `B1_WEATHER_V4` | Highest temperature in Austin on December 21? [68°F to 69°F] | **NO** | 68.2¢ | 68.0¢ | $7.87 | **-$0.03** | 持仓中 |
| 2026-12-21 10:44 | `B3_ORNN_V4` | B300 average rental price in December 2028? [Above $13.00] | **NO** | 61.0¢ | 59.0¢ | $5.00 | **-$0.16** | 持仓中 |
| 2026-12-21 09:53 | `B1_WEATHER_V4` | Highest temperature in Guangzhou on December 21? [15°C] | **NO** | 66.2¢ | 98.7¢ | $5.00 | **+$2.45** | 自动止盈(98C) |
| 2026-12-21 07:28 | `B1_WEATHER_V4` | Highest temperature in Hong Kong on December 21? [15°C] | **NO** | 49.2¢ | 0.6¢ | $3.77 | **-$3.72** | 锁负待结算 |
| 2026-12-21 06:31 | `B1_WEATHER_V4` | Highest temperature in Madrid on December 21? [9°C] | **NO** | 48.2¢ | 37.0¢ | $5.00 | **-$1.17** | 持仓中 |
| 2026-12-21 05:33 | `B1_WEATHER_V4` | Highest temperature in London on December 21? [9°C] | **NO** | 48.2¢ | 28.0¢ | $4.88 | **-$2.05** | 持仓中 |
| 2026-12-21 04:31 | `B1_WEATHER_V4` | Highest temperature in Tokyo on December 21? [5°C] | **NO** | 63.2¢ | 99.0¢ | $5.00 | **+$2.83** | 自动止盈(99C) |
| 2026-12-21 01:41 | `B1_WEATHER_V4` | Highest temperature in Helsinki on December 21? [6°C] | **NO** | 38.2¢ | 53.5¢ | $5.00 | **+$2.00** | 持仓中 |
| 2026-12-21 01:41 | `B1_WEATHER_V4` | Highest temperature in Austin on December 20? [64°F to 65°F] | **NO** | 66.2¢ | 0.0¢ | $6.87 | **-$6.87** | 已结算·负 |
| 2026-12-21 00:47 | `B1_WEATHER_V4` | Highest temperature in Warsaw on December 21? [10°C] | **NO** | 48.2¢ | 99.0¢ | $5.00 | **+$5.26** | 自动止盈(99C) |
| 2026-12-20 23:59 | `B1_WEATHER_V4` | Highest temperature in NYC on December 21? [52°F to 53°F] | **NO** | 39.2¢ | 31.0¢ | $10.00 | **-$2.10** | 持仓中 |
| 2026-12-20 20:25 | `B1_WEATHER_V4` | Highest temperature in Munich on December 21? [6°C] | **NO** | 62.2¢ | 21.5¢ | $5.00 | **-$3.27** | 持仓中 |
| 2026-12-20 19:54 | `B1_WEATHER_V4` | Highest temperature in Lucknow on December 21? [22°C] | **NO** | 65.2¢ | 0.1¢ | $4.14 | **-$4.13** | 锁负待结算 |
| 2026-12-20 18:26 | `B1_WEATHER_V4` | Highest temperature in Paris on December 21? [10°C] | **NO** | 42.2¢ | 95.0¢ | $5.00 | **+$6.25** | 持仓中 |
| 2026-12-20 17:24 | `B1_WEATHER_V4` | Highest temperature in Amsterdam on December 20? [9°C] | **NO** | 27.2¢ | 99.0¢ | $5.00 | **+$13.20** | 自动止盈(99C) |
| 2026-12-20 17:24 | `B1_WEATHER_V4` | Highest temperature in Madrid on December 20? [12°C] | **NO** | 38.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-20 12:10 | `B1_WEATHER_V4` | Highest temperature in Seoul (Incheon) on December 20? [2°C] | **NO** | 42.2¢ | 98.8¢ | $5.00 | **+$6.70** | 自动止盈(98C) |
| 2026-12-20 10:34 | `B1_WEATHER_V4` | Highest temperature in Miami on December 20? [74°F to 75°F] | **NO** | 59.2¢ | 98.5¢ | $10.00 | **+$6.63** | 自动止盈(98C) |
| 2026-12-20 09:59 | `B1_WEATHER_V4` | Highest temperature in Wellington on December 21? [21°C] | **NO** | 65.0¢ | 0.0¢ | $4.39 | **-$4.39** | 已结算·负 |
| 2026-12-20 07:15 | `B1_WEATHER_V4` | Highest temperature in Munich on December 20? [6°C] | **NO** | 72.0¢ | 96.8¢ | $5.00 | **+$1.72** | 自动止盈(96C) |
| 2026-12-20 03:53 | `B1_WEATHER_V4` | Highest temperature in Beijing on December 20? [2°C] | **NO** | 44.0¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-19 23:56 | `B3_ORNN_V4` | H100 average rental price in March 2027? [Above $2.60] | **NO** | 47.0¢ | 44.5¢ | $4.86 | **-$0.26** | 持仓中 |
| 2026-12-19 23:56 | `B1_WEATHER_V4` | Highest temperature in Lucknow on December 20? [21°C] | **NO** | 56.0¢ | 98.0¢ | $5.00 | **+$3.75** | 自动止盈(98C) |
| 2026-12-19 22:56 | `B1_WEATHER_V4` | Highest temperature in Wellington on December 20? [19°C] | **NO** | 60.0¢ | 99.0¢ | $3.95 | **+$2.57** | 自动止盈(99C) |
| 2026-12-19 22:24 | `B1_WEATHER_V4` | Highest temperature in NYC on December 19? [40°F to 41°F] | **NO** | 43.0¢ | 0.0¢ | $5.99 | **-$5.99** | 已结算·负 |
| 2026-12-19 21:42 | `B3_ORNN_V4` | H100 average rental price in January 2027? [Above $2.70] | **NO** | 58.0¢ | 52.5¢ | $5.00 | **-$0.47** | 持仓中 |
| 2026-12-19 21:42 | `B1_WEATHER_V4` | Highest temperature in Hong Kong on December 20? [15°C] | **NO** | 60.0¢ | 97.2¢ | $5.00 | **+$3.10** | 自动止盈(97C) |

## 五、本轮 v4 风控拦截记录

- 🚫 `NO @73.0¢` Highest temperature in Lucknow on December 22? [22°C] — **含费贝叶斯融合后优势仅5.3% (<8%)**
