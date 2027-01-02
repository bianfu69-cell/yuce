# Polymarket 挑战者版 (v4) · 独立模拟盘收益总账

> **最后更新时间**：2027-01-02 11:34:38 (UTC+8)  
> **启动时间**：2026-12-19 21:41 (UTC+8) | **v3 锚定净值**：`$127.25`  
> **返回冠军版总账**：[PNL_REPORT.md](./PNL_REPORT.md) | **在线 PK 看板**：https://bianfu69-cell.github.io/yuce/ | **CSV 流水**：`docs/data/trades_v4.csv`

> **v4 五项核心升级**：① 美国站 NWS 反向一票否决；② 贝叶斯盘口融合（双源 78/22、单源 65/35）；③ 黄金入场窗（≤28h、当地时间<17点）+ 单档 YES 高门槛；④ 分级控仓 + B1(≤$70)/B3(≤$20) 分池 + 停用 A4 慢速做市；⑤ 95¢ 含滑点自动止盈。

## 一、v4 核心收益与同期 PK 概览

| 指标 | 数值 |
| :--- | :--- |
| 初始独立本金 | **$100.00** |
| v4 当前净值 / 累计收益率 | **$108.94**（**+$8.94 / +8.94%**） |
| v3 同期收益率（同起跑线） | **-22.77%**（`$127.25` → `$98.27`） |
| 超额收益 Alpha（v4 − v3） | **+31.71%** |
| 已实现盈亏 / 浮动盈亏 | **+$36.25** / **-$27.31** |
| 历史最高净值 / 最大回撤 | **$168.17** / **-35.22%（-$59.23）** |
| 已结算胜率 / 准结算胜率 | **55.3%** / **53.8%（含 0 笔锁胜 / 3 笔锁负）** |
| 自动止盈笔数 (≥95¢) | **54 笔** |
| 盈亏比（Profit Factor） | **1.12** |

## 二、v4 策略分布与归因拆解

| 策略 | 持仓 | 胜 / 负 | 胜率 | 已实现 | 浮动 | 合计 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `B1_WEATHER_V4` | 9 | 57 / 46 | 55.3% | +$36.25 | -$30.47 | **+$5.78** |
| `B3_ORNN_V4` | 4 | 0 / 0 | - | $0.00 | +$3.16 | **+$3.16** |

### B1 归因拆解（不含早期最低温误单）

| 维度 | 准结算胜负 | 胜率 | 盈亏 |
| :--- | :---: | :---: | :---: |
| `A+`（双源共振 / 实测锁定） | 20 胜 / 18 负 | 52.6% | **-$15.59** |
| `A`（单源预测） | 37 胜 / 31 负 | 54.4% | **+$21.88** |
| 方向 `NO` | 57 胜 / 49 负 | 53.8% | **+$6.29** |
| 方向 `YES` | 0 胜 / 0 负 | - | **$0.00** |

## 三、v4 每日收益台账（北京时间 UTC+8）

| 日期 | 日初净值 | 日终/最新净值 | 当日盈亏 | 当日收益率 | 盘中最高 / 最低 | 巡检轮数 | 开仓 / 胜 / 负 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 2027-01-02 | $134.97 | **$108.94** | **-$26.03** | -19.29% | $132.23 / $108.94 | 3 | 4 / 1 / 0 |
| 2027-01-01 | $114.68 | **$134.97** | **+$20.29** | +17.69% | $134.97 / $129.98 | 3 | 6 / 5 / 2 |
| 2026-12-31 | $125.90 | **$114.68** | **-$11.22** | -8.91% | $117.24 / $114.22 | 4 | 6 / 2 / 3 |
| 2026-12-30 | $133.90 | **$125.90** | **-$8.00** | -5.97% | $138.52 / $123.98 | 4 | 5 / 3 / 2 |
| 2026-12-29 | $133.31 | **$133.90** | **+$0.59** | +0.44% | $133.90 / $129.45 | 3 | 6 / 1 / 5 |
| 2026-12-28 | $160.82 | **$133.31** | **-$27.51** | -17.11% | $168.17 / $133.31 | 4 | 4 / 3 / 2 |
| 2026-12-27 | $148.64 | **$160.82** | **+$12.18** | +8.19% | $160.82 / $155.21 | 4 | 5 / 3 / 1 |
| 2026-12-26 | $157.52 | **$148.64** | **-$8.88** | -5.64% | $155.81 / $144.84 | 4 | 5 / 2 / 4 |
| 2026-12-25 | $135.76 | **$157.52** | **+$21.76** | +16.03% | $157.80 / $125.78 | 26 | 7 / 6 / 1 |
| 2026-12-24 | $118.23 | **$135.76** | **+$17.53** | +14.83% | $135.76 / $108.65 | 25 | 11 / 6 / 10 |
| 2026-12-23 | $99.27 | **$118.23** | **+$18.96** | +19.10% | $124.81 / $101.62 | 26 | 14 / 8 / 5 |
| 2026-12-22 | $108.68 | **$99.27** | **-$9.41** | -8.66% | $116.24 / $95.62 | 26 | 12 / 6 / 6 |
| 2026-12-21 | $116.84 | **$108.68** | **-$8.16** | -6.98% | $116.86 / $105.22 | 23 | 14 / 5 / 4 |
| 2026-12-20 | $96.26 | **$116.84** | **+$20.58** | +21.38% | $117.51 / $93.24 | 40 | 11 / 6 / 1 |
| 2026-12-19 | $100.00 | **$96.26** | **-$3.74** | -3.74% | $99.79 / $95.43 | 6 | 6 / 0 / 0 |

## 四、v4 完整模拟交易流水

| 开仓时间 (UTC+8) | 策略 | 市场标的 | 方向 | 买入价 | 现价/退出 | 仓位 | 盈亏 | 状态 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| 2027-01-02 07:01 | `B1_WEATHER_V4` | Highest temperature in London on January 2? [5°C] | **NO** | 45.2¢ | 45.5¢ | $5.00 | **+$0.03** | 持仓中 |
| 2027-01-02 07:01 | `B1_WEATHER_V4` | Highest temperature in Chicago on January 2? [40°F to 41°F] | **NO** | 49.2¢ | 48.0¢ | $8.75 | **-$0.22** | 持仓中 |
| 2027-01-02 01:38 | `B1_WEATHER_V4` | Highest temperature in Buenos Aires on January 2? [31°C] | **NO** | 45.2¢ | 42.0¢ | $5.00 | **-$0.36** | 持仓中 |
| 2027-01-02 01:38 | `B1_WEATHER_V4` | Highest temperature in Austin on January 2? [76°F to 77°F] | **NO** | 54.2¢ | 63.0¢ | $10.00 | **+$1.61** | 持仓中 |
| 2027-01-01 17:28 | `B1_WEATHER_V4` | Highest temperature in Lucknow on January 2? [21°C] | **NO** | 53.2¢ | 45.5¢ | $5.00 | **-$0.73** | 持仓中 |
| 2027-01-01 17:28 | `B1_WEATHER_V4` | Highest temperature in Tokyo on January 2? [11°C] | **NO** | 46.2¢ | 38.5¢ | $5.00 | **-$0.84** | 持仓中 |
| 2027-01-01 10:00 | `B1_WEATHER_V4` | Highest temperature in Houston on January 1? [78°F to 79°F] | **NO** | 63.2¢ | 0.1¢ | $10.00 | **-$9.99** | 锁负待结算 |
| 2027-01-01 10:00 | `B1_WEATHER_V4` | Highest temperature in Atlanta on January 1? [58°F to 59°F] | **NO** | 58.2¢ | 0.1¢ | $10.00 | **-$9.99** | 锁负待结算 |
| 2027-01-01 05:28 | `B1_WEATHER_V4` | Highest temperature in Madrid on January 1? [11°C] | **NO** | 52.2¢ | 99.0¢ | $5.00 | **+$4.47** | 自动止盈(99C) |
| 2027-01-01 05:28 | `B1_WEATHER_V4` | Highest temperature in Miami on January 1? [74°F to 75°F] | **NO** | 29.2¢ | 0.1¢ | $10.00 | **-$9.98** | 锁负待结算 |
| 2026-12-31 23:07 | `B1_WEATHER_V4` | Highest temperature in Taipei on January 1? [18°C] | **NO** | 53.2¢ | 98.2¢ | $5.00 | **+$4.22** | 自动止盈(98C) |
| 2026-12-31 23:07 | `B1_WEATHER_V4` | Highest temperature in Shenzhen on January 1? [19°C] | **NO** | 49.2¢ | 99.0¢ | $5.00 | **+$5.05** | 自动止盈(99C) |
| 2026-12-31 08:15 | `B1_WEATHER_V4` | Highest temperature in Houston on December 31? [70°F to 71°F] | **NO** | 60.2¢ | 99.0¢ | $8.09 | **+$5.21** | 自动止盈(99C) |
| 2026-12-31 08:15 | `B1_WEATHER_V4` | Highest temperature in San Francisco on December 31? [58°F to 59°F] | **NO** | 57.2¢ | 99.0¢ | $7.75 | **+$5.65** | 自动止盈(99C) |
| 2026-12-31 02:38 | `B1_WEATHER_V4` | Highest temperature in Miami on December 31? [72°F to 73°F] | **NO** | 56.2¢ | 99.0¢ | $10.00 | **+$7.60** | 自动止盈(99C) |
| 2026-12-31 02:38 | `B1_WEATHER_V4` | Highest temperature in Atlanta on December 31? [52°F to 53°F] | **NO** | 39.2¢ | 0.0¢ | $10.00 | **-$10.00** | 已结算·负 |
| 2026-12-30 19:01 | `B1_WEATHER_V4` | Highest temperature in Taipei on December 31? [26°C or higher] | **NO** | 65.4¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-30 11:11 | `B1_WEATHER_V4` | Highest temperature in Milan on December 30? [5°C] | **NO** | 55.2¢ | 99.0¢ | $5.00 | **+$3.96** | 自动止盈(99C) |
| 2026-12-30 11:11 | `B1_WEATHER_V4` | Highest temperature in Miami on December 30? [64°F to 65°F] | **NO** | 71.2¢ | 100.0¢ | $8.15 | **+$3.30** | 已结算·胜 |
| 2026-12-30 00:57 | `B1_WEATHER_V4` | Highest temperature in Hong Kong on December 30? [21°C] | **NO** | 42.2¢ | 99.0¢ | $5.00 | **+$6.72** | 自动止盈(99C) |
| 2026-12-30 00:57 | `B1_WEATHER_V4` | Highest temperature in NYC on December 30? [44°F to 45°F] | **NO** | 38.2¢ | 0.0¢ | $10.00 | **-$10.00** | 已结算·负 |
| 2026-12-29 16:58 | `B1_WEATHER_V4` | Highest temperature in Tokyo on December 30? [10°C] | **NO** | 42.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-29 16:58 | `B1_WEATHER_V4` | Highest temperature in Dallas on December 29? [58°F to 59°F] | **NO** | 51.2¢ | 98.7¢ | $7.95 | **+$7.36** | 自动止盈(98C) |
| 2026-12-29 09:37 | `B1_WEATHER_V4` | Highest temperature in Houston on December 29? [62°F to 63°F] | **NO** | 72.2¢ | 99.0¢ | $8.72 | **+$3.24** | 自动止盈(99C) |
| 2026-12-29 09:37 | `B1_WEATHER_V4` | Highest temperature in NYC on December 29? [46°F to 47°F] | **NO** | 39.2¢ | 0.0¢ | $10.00 | **-$10.00** | 已结算·负 |
| 2026-12-29 02:00 | `B1_WEATHER_V4` | Highest temperature in Beijing on December 29? [5°C] | **NO** | 48.3¢ | 99.0¢ | $5.00 | **+$5.26** | 自动止盈(99C) |
| 2026-12-29 02:00 | `B1_WEATHER_V4` | Highest temperature in Atlanta on December 29? [48°F to 49°F] | **NO** | 49.2¢ | 0.0¢ | $10.00 | **-$10.00** | 已结算·负 |
| 2026-12-28 08:27 | `B1_WEATHER_V4` | Highest temperature in Helsinki on December 28? [4°C] | **NO** | 32.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-28 04:51 | `B1_WEATHER_V4` | Highest temperature in Mexico City on December 28? [22°C] | **NO** | 32.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-28 00:26 | `B1_WEATHER_V4` | Highest temperature in Guangzhou on December 28? [19°C] | **NO** | 73.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-28 00:26 | `B1_WEATHER_V4` | Highest temperature in Houston on December 27? [64°F to 65°F] | **NO** | 42.2¢ | 0.0¢ | $10.00 | **-$10.00** | 已结算·负 |
| 2026-12-27 10:09 | `B1_WEATHER_V4` | Highest temperature in Toronto on December 27? [4°C] | **NO** | 56.2¢ | 99.0¢ | $5.00 | **+$3.80** | 自动止盈(99C) |
| 2026-12-27 10:09 | `B1_WEATHER_V4` | Highest temperature in Seoul (Incheon) on December 27? [3°C] | **NO** | 63.2¢ | 100.0¢ | $5.00 | **+$2.91** | 已结算·胜 |
| 2026-12-27 06:34 | `B1_WEATHER_V4` | Highest temperature in Los Angeles on December 27? [70°F to 71°F] | **NO** | 44.2¢ | 0.0¢ | $10.00 | **-$10.00** | 已结算·负 |
| 2026-12-27 02:34 | `B1_WEATHER_V4` | Highest temperature in Miami on December 27? [78°F to 79°F] | **NO** | 64.2¢ | 0.0¢ | $9.16 | **-$9.16** | 已结算·负 |
| 2026-12-27 02:34 | `B1_WEATHER_V4` | Highest temperature in Atlanta on December 27? [44°F to 45°F] | **NO** | 57.2¢ | 100.0¢ | $10.00 | **+$7.47** | 已结算·胜 |
| 2026-12-26 21:55 | `B1_WEATHER_V4` | Highest temperature in London on December 27? [12°C] | **NO** | 32.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-26 14:54 | `B1_WEATHER_V4` | Highest temperature in Guangzhou on December 27? [16°C] | **NO** | 62.2¢ | 99.0¢ | $5.00 | **+$2.95** | 自动止盈(99C) |
| 2026-12-26 08:46 | `B1_WEATHER_V4` | Highest temperature in Denver on December 26? [42°F to 43°F] | **NO** | 46.2¢ | 0.0¢ | $9.93 | **-$9.93** | 已结算·负 |
| 2026-12-26 04:44 | `B1_WEATHER_V4` | Highest temperature in Houston on December 26? [70°F to 71°F] | **NO** | 50.2¢ | 99.0¢ | $10.00 | **+$9.70** | 自动止盈(99C) |
| 2026-12-26 04:44 | `B1_WEATHER_V4` | Highest temperature in NYC on December 26? [48°F to 49°F] | **NO** | 41.2¢ | 98.9¢ | $10.00 | **+$13.98** | 自动止盈(98C) |
| 2026-12-25 20:04 | `B1_WEATHER_V4` | Highest temperature in Wellington on December 26? [18°C] | **NO** | 48.2¢ | 99.0¢ | $4.84 | **+$5.09** | 自动止盈(99C) |
| 2026-12-25 19:29 | `B1_WEATHER_V4` | Highest temperature in Paris on December 25? [12°C] | **NO** | 44.3¢ | 98.9¢ | $4.61 | **+$5.69** | 自动止盈(98C) |
| 2026-12-25 09:51 | `B1_WEATHER_V4` | Highest temperature in Los Angeles on December 25? [64°F to 65°F] | **NO** | 32.2¢ | 0.0¢ | $10.00 | **-$10.00** | 已结算·负 |
| 2026-12-25 06:00 | `B1_WEATHER_V4` | Highest temperature in Miami on December 25? [66°F to 67°F] | **NO** | 77.2¢ | 97.4¢ | $10.00 | **+$2.62** | 自动止盈(97C) |
| 2026-12-25 03:16 | `B1_WEATHER_V4` | Highest temperature in Chicago on December 25? [36°F to 37°F] | **NO** | 45.2¢ | 0.0¢ | $10.00 | **-$10.00** | 已结算·负 |
| 2026-12-25 00:35 | `B1_WEATHER_V4` | Highest temperature in Beijing on December 25? [-1°C] | **NO** | 52.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-25 00:35 | `B1_WEATHER_V4` | Highest temperature in NYC on December 25? [54°F to 55°F] | **NO** | 72.2¢ | 96.9¢ | $10.00 | **+$3.42** | 自动止盈(96C) |
| 2026-12-24 23:36 | `B1_WEATHER_V4` | Highest temperature in Sao Paulo on December 25? [36°C] | **NO** | 60.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-24 21:48 | `B1_WEATHER_V4` | Highest temperature in Karachi on December 24? [25°C] | **NO** | 75.1¢ | 0.0¢ | $10.00 | **-$10.00** | 已结算·负 |
| 2026-12-24 19:34 | `B1_WEATHER_V4` | Highest temperature in Tokyo on December 25? [10°C] | **NO** | 53.2¢ | 99.0¢ | $5.00 | **+$4.30** | 自动止盈(99C) |
| 2026-12-24 18:42 | `B1_WEATHER_V4` | Highest temperature in Hong Kong on December 25? [20°C] | **NO** | 48.2¢ | 95.0¢ | $5.00 | **+$4.85** | 自动止盈(95C) |
| 2026-12-24 12:41 | `B1_WEATHER_V4` | Highest temperature in Chongqing on December 25? [10°C] | **NO** | 60.2¢ | 97.8¢ | $4.59 | **+$2.86** | 自动止盈(97C) |
| 2026-12-24 08:37 | `B1_WEATHER_V4` | Highest temperature in Wellington on December 25? [22°C] | **NO** | 50.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-24 08:37 | `B1_WEATHER_V4` | Highest temperature in Houston on December 24? [52°F to 53°F] | **NO** | 54.2¢ | 96.3¢ | $9.33 | **+$7.23** | 自动止盈(96C) |
| 2026-12-24 06:02 | `B1_WEATHER_V4` | Highest temperature in Miami on December 24? [84°F to 85°F] | **NO** | 28.2¢ | 99.0¢ | $10.00 | **+$25.11** | 自动止盈(99C) |
| 2026-12-24 04:05 | `B1_WEATHER_V4` | Highest temperature in Helsinki on December 24? [3°C] | **NO** | 47.2¢ | 99.0¢ | $5.00 | **+$5.48** | 自动止盈(99C) |
| 2026-12-24 02:05 | `B1_WEATHER_V4` | Highest temperature in Austin on December 24? [54°F to 55°F] | **NO** | 43.2¢ | 97.7¢ | $10.00 | **+$12.59** | 自动止盈(97C) |
| 2026-12-24 01:15 | `B1_WEATHER_V4` | Highest temperature in Chicago on December 23? [56°F to 57°F] | **NO** | 50.2¢ | 99.0¢ | $7.48 | **+$7.26** | 自动止盈(99C) |
| 2026-12-23 23:16 | `B1_WEATHER_V4` | Highest temperature in Tokyo on December 24? [16°C] | **NO** | 61.2¢ | 0.0¢ | $4.03 | **-$4.03** | 已结算·负 |
| 2026-12-23 19:30 | `B1_WEATHER_V4` | Highest temperature in Seoul (Incheon) on December 24? [6°C] | **NO** | 59.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-23 17:39 | `B1_WEATHER_V4` | Highest temperature in Madrid on December 23? [13°C] | **NO** | 51.2¢ | 99.0¢ | $5.00 | **+$4.66** | 自动止盈(99C) |
| 2026-12-23 16:43 | `B1_WEATHER_V4` | Highest temperature in Toronto on December 23? [13°C] | **NO** | 66.2¢ | 97.2¢ | $5.00 | **+$2.34** | 自动止盈(97C) |
| 2026-12-23 12:40 | `B1_WEATHER_V4` | Highest temperature in Austin on December 23? [60°F to 61°F] | **NO** | 68.2¢ | 99.0¢ | $10.00 | **+$4.52** | 自动止盈(99C) |
| 2026-12-23 09:51 | `B1_WEATHER_V4` | Highest temperature in Hong Kong on December 23? [23°C] | **NO** | 42.2¢ | 99.0¢ | $5.00 | **+$6.72** | 自动止盈(99C) |
| 2026-12-23 08:42 | `B1_WEATHER_V4` | Highest temperature in Wellington on December 24? [20°C] | **NO** | 51.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-23 07:58 | `B1_WEATHER_V4` | Highest temperature in Helsinki on December 23? [3°C] | **NO** | 27.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-23 07:58 | `B1_WEATHER_V4` | Highest temperature in Houston on December 23? [72°F to 73°F] | **NO** | 59.2¢ | 0.0¢ | $10.00 | **-$10.00** | 已结算·负 |
| 2026-12-23 05:08 | `B3_ORNN_V4` | B300 average rental price in January 2027? [Above $10.50] | **NO** | 54.0¢ | 89.5¢ | $4.56 | **+$3.00** | 持仓中 |
| 2026-12-23 05:08 | `B1_WEATHER_V4` | Highest temperature in Wuhan on December 23? [8°C] | **NO** | 69.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-23 04:12 | `B1_WEATHER_V4` | Highest temperature in Dallas on December 22? [70°F to 71°F] | **NO** | 60.2¢ | 99.0¢ | $10.00 | **+$6.44** | 自动止盈(99C) |
| 2026-12-23 01:14 | `B1_WEATHER_V4` | Highest temperature in Paris on December 23? [10°C] | **NO** | 32.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-23 00:16 | `B1_WEATHER_V4` | Highest temperature in Beijing on December 23? [6°C] | **NO** | 55.2¢ | 99.0¢ | $5.00 | **+$3.96** | 自动止盈(99C) |
| 2026-12-22 19:30 | `B1_WEATHER_V4` | Highest temperature in Amsterdam on December 23? [11°C] | **NO** | 37.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-22 18:36 | `B1_WEATHER_V4` | Highest temperature in Munich on December 23? [5°C] | **NO** | 47.2¢ | 99.0¢ | $5.00 | **+$5.48** | 自动止盈(99C) |
| 2026-12-22 15:55 | `B1_WEATHER_V4` | Highest temperature in Shanghai on December 23? [12°C] | **NO** | 49.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-22 12:39 | `B1_WEATHER_V4` | Highest temperature in Seoul (Incheon) on December 23? [9°C] | **NO** | 60.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-22 10:40 | `B1_WEATHER_V4` | Highest temperature in Hong Kong on December 22? [19°C] | **NO** | 50.2¢ | 0.0¢ | $4.46 | **-$4.46** | 已结算·负 |
| 2026-12-22 09:52 | `B1_WEATHER_V4` | Highest temperature in Beijing on December 22? [4°C] | **NO** | 45.2¢ | 98.5¢ | $5.00 | **+$5.88** | 自动止盈(98C) |
| 2026-12-22 08:48 | `B1_WEATHER_V4` | Highest temperature in Warsaw on December 22? [6°C] | **NO** | 49.2¢ | 99.0¢ | $3.93 | **+$3.97** | 自动止盈(99C) |
| 2026-12-22 08:48 | `B1_WEATHER_V4` | Highest temperature in Los Angeles on December 22? [58°F to 59°F] | **NO** | 42.2¢ | 99.0¢ | $10.00 | **+$13.44** | 自动止盈(99C) |
| 2026-12-22 07:29 | `B1_WEATHER_V4` | Highest temperature in Tokyo on December 22? [10°C] | **NO** | 53.2¢ | 0.0¢ | $4.99 | **-$4.99** | 已结算·负 |
| 2026-12-22 07:29 | `B1_WEATHER_V4` | Highest temperature in London on December 22? [9°C] | **NO** | 38.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-22 07:00 | `B1_WEATHER_V4` | Highest temperature in Wellington on December 23? [21°C] | **NO** | 59.2¢ | 99.0¢ | $5.00 | **+$3.36** | 自动止盈(99C) |
| 2026-12-22 00:34 | `B1_WEATHER_V4` | Highest temperature in Tel Aviv on December 22? [23°C] | **NO** | 50.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-21 23:36 | `B1_WEATHER_V4` | Highest temperature in Lucknow on December 22? [22°C] | **NO** | 68.2¢ | 0.0¢ | $4.64 | **-$4.64** | 已结算·负 |
| 2026-12-21 19:13 | `B1_WEATHER_V4` | Highest temperature in Wellington on December 22? [17°C] | **NO** | 50.3¢ | 99.0¢ | $4.28 | **+$4.15** | 自动止盈(99C) |
| 2026-12-21 19:13 | `B1_WEATHER_V4` | Highest temperature in Amsterdam on December 22? [9°C] | **NO** | 55.3¢ | 98.1¢ | $5.00 | **+$3.87** | 自动止盈(98C) |
| 2026-12-21 17:27 | `B1_WEATHER_V4` | Highest temperature in Helsinki on December 22? [6°C] | **NO** | 53.2¢ | 96.6¢ | $5.00 | **+$4.07** | 自动止盈(96C) |
| 2026-12-21 17:27 | `B1_WEATHER_V4` | Highest temperature in Austin on December 21? [68°F to 69°F] | **NO** | 68.2¢ | 99.0¢ | $7.87 | **+$3.55** | 自动止盈(99C) |
| 2026-12-21 10:44 | `B3_ORNN_V4` | B300 average rental price in December 2028? [Above $13.00] | **NO** | 61.0¢ | 62.0¢ | $5.00 | **+$0.08** | 持仓中 |
| 2026-12-21 09:53 | `B1_WEATHER_V4` | Highest temperature in Guangzhou on December 21? [15°C] | **NO** | 66.2¢ | 98.7¢ | $5.00 | **+$2.45** | 自动止盈(98C) |
| 2026-12-21 07:28 | `B1_WEATHER_V4` | Highest temperature in Hong Kong on December 21? [15°C] | **NO** | 49.2¢ | 0.0¢ | $3.77 | **-$3.77** | 已结算·负 |
| 2026-12-21 06:31 | `B1_WEATHER_V4` | Highest temperature in Madrid on December 21? [9°C] | **NO** | 48.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-21 05:33 | `B1_WEATHER_V4` | Highest temperature in London on December 21? [9°C] | **NO** | 48.2¢ | 0.0¢ | $4.88 | **-$4.88** | 已结算·负 |
| 2026-12-21 04:31 | `B1_WEATHER_V4` | Highest temperature in Tokyo on December 21? [5°C] | **NO** | 63.2¢ | 99.0¢ | $5.00 | **+$2.83** | 自动止盈(99C) |
| 2026-12-21 01:41 | `B1_WEATHER_V4` | Highest temperature in Helsinki on December 21? [6°C] | **NO** | 38.2¢ | 99.0¢ | $5.00 | **+$7.94** | 自动止盈(99C) |
| 2026-12-21 01:41 | `B1_WEATHER_V4` | Highest temperature in Austin on December 20? [64°F to 65°F] | **NO** | 66.2¢ | 0.0¢ | $6.87 | **-$6.87** | 已结算·负 |
| 2026-12-21 00:47 | `B1_WEATHER_V4` | Highest temperature in Warsaw on December 21? [10°C] | **NO** | 48.2¢ | 99.0¢ | $5.00 | **+$5.26** | 自动止盈(99C) |
| 2026-12-20 23:59 | `B1_WEATHER_V4` | Highest temperature in NYC on December 21? [52°F to 53°F] | **NO** | 39.2¢ | 0.0¢ | $10.00 | **-$10.00** | 已结算·负 |
| 2026-12-20 20:25 | `B1_WEATHER_V4` | Highest temperature in Munich on December 21? [6°C] | **NO** | 62.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-20 19:54 | `B1_WEATHER_V4` | Highest temperature in Lucknow on December 21? [22°C] | **NO** | 65.2¢ | 0.0¢ | $4.14 | **-$4.14** | 已结算·负 |
| 2026-12-20 18:26 | `B1_WEATHER_V4` | Highest temperature in Paris on December 21? [10°C] | **NO** | 42.2¢ | 97.9¢ | $5.00 | **+$6.59** | 自动止盈(97C) |
| 2026-12-20 17:24 | `B1_WEATHER_V4` | Highest temperature in Amsterdam on December 20? [9°C] | **NO** | 27.2¢ | 99.0¢ | $5.00 | **+$13.20** | 自动止盈(99C) |
| 2026-12-20 17:24 | `B1_WEATHER_V4` | Highest temperature in Madrid on December 20? [12°C] | **NO** | 38.2¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-20 12:10 | `B1_WEATHER_V4` | Highest temperature in Seoul (Incheon) on December 20? [2°C] | **NO** | 42.2¢ | 98.8¢ | $5.00 | **+$6.70** | 自动止盈(98C) |
| 2026-12-20 10:34 | `B1_WEATHER_V4` | Highest temperature in Miami on December 20? [74°F to 75°F] | **NO** | 59.2¢ | 98.5¢ | $10.00 | **+$6.63** | 自动止盈(98C) |
| 2026-12-20 09:59 | `B1_WEATHER_V4` | Highest temperature in Wellington on December 21? [21°C] | **NO** | 65.0¢ | 0.0¢ | $4.39 | **-$4.39** | 已结算·负 |
| 2026-12-20 07:15 | `B1_WEATHER_V4` | Highest temperature in Munich on December 20? [6°C] | **NO** | 72.0¢ | 96.8¢ | $5.00 | **+$1.72** | 自动止盈(96C) |
| 2026-12-20 03:53 | `B1_WEATHER_V4` | Highest temperature in Beijing on December 20? [2°C] | **NO** | 44.0¢ | 0.0¢ | $5.00 | **-$5.00** | 已结算·负 |
| 2026-12-19 23:56 | `B3_ORNN_V4` | H100 average rental price in March 2027? [Above $2.60] | **NO** | 47.0¢ | 46.5¢ | $4.86 | **-$0.05** | 持仓中 |
| 2026-12-19 23:56 | `B1_WEATHER_V4` | Highest temperature in Lucknow on December 20? [21°C] | **NO** | 56.0¢ | 98.0¢ | $5.00 | **+$3.75** | 自动止盈(98C) |
| 2026-12-19 22:56 | `B1_WEATHER_V4` | Highest temperature in Wellington on December 20? [19°C] | **NO** | 60.0¢ | 99.0¢ | $3.95 | **+$2.57** | 自动止盈(99C) |
| 2026-12-19 22:24 | `B1_WEATHER_V4` | Highest temperature in NYC on December 19? [40°F to 41°F] | **NO** | 43.0¢ | 0.0¢ | $5.99 | **-$5.99** | 已结算·负 |
| 2026-12-19 21:42 | `B3_ORNN_V4` | H100 average rental price in January 2027? [Above $2.70] | **NO** | 58.0¢ | 59.5¢ | $5.00 | **+$0.13** | 持仓中 |
| 2026-12-19 21:42 | `B1_WEATHER_V4` | Highest temperature in Hong Kong on December 20? [15°C] | **NO** | 60.0¢ | 97.2¢ | $5.00 | **+$3.10** | 自动止盈(97C) |

## 五、本轮 v4 风控拦截记录

- 🚫 `NO @54.0¢` Highest temperature in Atlanta on January 3? [54°F to 55°F] — **入场过早(>28h)**
- 🚫 `NO @37.0¢` Highest temperature in NYC on January 2? [42°F to 43°F] — **美站NWS官方预报反向否决**
- 🚫 `NO @57.0¢` Highest temperature in Tokyo on January 2? [11°C] — **盘口深度不足($20)**
- 🚫 `NO @52.0¢` Highest temperature in Paris on January 3? [6°C] — **入场过早(>28h)**
- 🚫 `NO @64.0¢` Highest temperature in Ankara on January 3? [10°C] — **入场过早(>28h)**
- 🚫 `NO @65.0¢` Highest temperature in Manila on January 3? [31°C] — **含费贝叶斯融合后优势仅7.3% (<8%)**
- 🚫 `NO @70.0¢` Highest temperature in Chongqing on January 3? [10°C] — **含费贝叶斯融合后优势仅6.4% (<8%)**
