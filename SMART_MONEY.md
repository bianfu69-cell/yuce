# Polymarket 情报部雷达：Smart Money v2 · 老鼠仓集群 & 策略 DNA（自动更新）

> **最后更新时间**：2026-12-20 15:45:38 (UTC+8)  
> **数据来源**：Polymarket Data API v2（天气 Top 50 + 科技/全站 Top 15，已过滤 `vol=0` 假高 ROI 与 `≥95¢` METAR 公共竞速误报）  
> **在线可视化页**：https://bianfu69-cell.github.io/yuce/ → 切换 **`聪明钱追踪`** 标签页

## 一、全局策略 DNA 洞察

- 精选监控钱包：**19 个**（天气 13 · 科技 2 · 全站综合 4 · 红标对冲警示 2）
- 抓获疑似老鼠仓 / 关联集群：**3 组** · 独立共识预警：**7 条**
- 资金效率中位数（ROI）：**25.77%** · 买单平均 NO 占比：**58.2%** · 主流风格：**中段赔率价值派**

## 二、🕵️ 疑似老鼠仓 / 多钱包集群雷达

| 集群类型 | 成员 | 合计30天盈利 | 合计成交额 | 判定证据 |
| :---: | :--- | :---: | :---: | :--- |
| `多钱包并发矩阵` | hello.67(#5) / 0x65f7226a82e093e5115e47ec2f4f7e733cd28b98(#12) / 0xeb1b3ef2729ab7be83e1337ec81f24467c7f87c0(#15) | **$36,564** | $597,356 | 中价(5¢–92¢)跨城<=30s同步命中（中位时差 0s，共8次/7+盘口）；均买价/中位单笔金额/ROI高度孪生（同套代码并发特征） |
| `多钱包并发矩阵` | WeatherClown(#4) / vaguetrader(#21) / mashuuuu(#23) | **$31,760** | $254,081 | 中价(5¢–92¢)跨城<=30s同步命中（中位时差 8s，共9次/5+盘口） |
| `明牌编号分号农场` | OnlyLuckNoBrain(#6) / OnlyLuckNoBrain5(#10) | **$28,238** | $335,284 | 昵称去除末尾数字前缀完全一致（分号轮换农场） |

> **防误报隔离说明（METAR 公共竞速组）**：已将 0x3970ce, Sylar012, ereborminer, niftybadger2041 等 `≥95¢` 同抢账号与真老鼠仓隔离（21 组高价并发）。

## 三、🤝 独立集群去重 · 天气聪明钱共识

- **Highest temperature in Seoul (Incheon) on December 20?** `[1°C]` **`YES`** — **2 个独立派系共识**（UltimaWe4pon, 0x65f7226a82e093e5115e47ec2f4f7e733cd28b98）· 合计持仓 `$1,861` · 均价 `24.3¢`
- **Highest temperature in Taipei on December 20?** `[18°C]` **`NO`** — **2 个独立派系共识**（BryceAlmighty, hello.67）· 合计持仓 `$1,013` · 均价 `83.5¢`
- **Highest temperature in Warsaw on December 21?** `[11°C]` **`NO`** — **2 个独立派系共识**（WeatherClown, UltimaWe4pon）· 合计持仓 `$692` · 均价 `55.0¢`
- **Highest temperature in Chengdu on December 20?** `[11°C]` **`NO`** — **2 个独立派系共识**（tuopushi, BryceAlmighty）· 合计持仓 `$646` · 均价 `93.8¢`
- **Highest temperature in Singapore on December 20?** `[31°C]` **`NO`** — **2 个独立派系共识**（UltimaWe4pon, BryceAlmighty）· 合计持仓 `$357` · 均价 `78.5¢`
- **Highest temperature in Wellington on December 20?** `[18°C]` **`YES`** — **2 个独立派系共识**（UltimaWe4pon, HWReborn）· 合计持仓 `$298` · 均价 `9.9¢`

## 四、精选聪明钱白名单（含腰部高 ROI & 巨鲸祛魅标签）

| 分层 | 排名 | 昵称 | 原型标签 | 30天盈利 | ROI | NO占比 | 中位价 | 中位单笔 | 活跃UTC(发报同步) | 跟踪 |
| :---: | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `WEATHER_TOP` | #1 | [1DVSBSTD](https://polymarket.com/profile/0xeb1d1cd1b31070fb34b1d1de20d700f59c9959b0) | ⚡ 99¢ METAR扫尾派 | **$74,793** | **23.4%** | 96% | 100¢ | $80 | `07Z/19Z/06Z (100%)` | 1天 |
| `WEATHER_TOP` | #2 | [xtxpleasecallme](https://polymarket.com/profile/0xad5353afe30c2da57709e2704ef3ccdcf67eef24) | 🎯 早期低价潜伏巨鲸 | **$51,436** | **33.9%** | 51% | 62¢ | $12 | `09Z/14Z/18Z/03Z (48%)` | 1天 |
| `WEATHER_TOP` | #3 | [cigarettes](https://polymarket.com/profile/0xd218e474776403a330142299f7796e8ba32eb5c9) | 🧭 综合方向巨鲸 | **$18,286** | **12.8%** | 29% | 34¢ | $14 | `04Z/05Z/03Z/02Z (8%)` | 1天 |
| `WEATHER_TOP` | #4 | [WeatherClown](https://polymarket.com/profile/0xf393323ccc3136b4d385eb5e2d80db2aea890459) | 🌤️ 气象模型纯血派 | **$16,162** | **43.3%** | 60% | 65¢ | $18 | `06Z/07Z (100%)` | 1天 |
| `WEATHER_STEALTH_ROI` | #9 | [UltimaWe4pon](https://polymarket.com/profile/0x604640601895b678fe76d0e2a06d5cd1985f3f9d) | 🌤️ 气象模型纯血派 | **$12,772** | **69.4%** | 28% | 26¢ | $23 | `04Z/19Z/05Z/03Z (33%)` | 1天 |
| `WEATHER_STEALTH_ROI` | #13 | [tuopushi](https://polymarket.com/profile/0x6dfbcad2e9b057a0188a6ffac5465c72ee8e8186) | 🌤️ 气象模型纯血派 | **$10,726** | **24.2%** | 66% | 99¢ | $25 | `02Z/08Z/06Z/07Z (63%)` | 1天 |
| `WEATHER_STEALTH_ROI` | #14 | [BryceAlmighty](https://polymarket.com/profile/0x1c5ffac27dcb6bf6ad8e60a23fa9daf2c3cffca2) | 🛡️ 纯血高胜率NO狙击 | **$10,092** | **78.2%** | 100% | 87¢ | $26 | `03Z/01Z/02Z/04Z (51%)` | 1天 |
| `WEATHER_STEALTH_ROI` | #18 | [HWReborn](https://polymarket.com/profile/0xecfffc9a5561ca7588740d47d7da43ea473b5645) | 🌤️ 气象模型纯血派 | **$8,821** | **25.8%** | 52% | 50¢ | $5 | `01Z/06Z/07Z (100%)` | 1天 |
| `WEATHER_TMIN_PRO` | #41 | [bigfunky](https://polymarket.com/profile/0x1d5e0de9cef9c2df5b24ae3ca7828a749cbe64dd) | 🌤️ 气象模型纯血派 | **$4,626** | **30.5%** | 41% | 33¢ | $4 | `07Z/01Z/06Z/02Z (86%)` | 1天 |
| `WEATHER_TMIN_PRO` | #43 | [METARNostradamus](https://polymarket.com/profile/0x6cd2a3a01603eb9b0b18d2d17a330f7521508eaa) | 🌙 最低温蓝海专精 | **$4,525** | **30.7%** | 77% | 72¢ | $13 | `21Z/17Z/19Z/11Z (47%)` | 1天 |
| `WEATHER_CLUSTER` | #5 | [hello.67](https://polymarket.com/profile/0x2e3ecedec4b004c61670f0dcda382ec0da1f0f92) | 🌤️ 气象模型纯血派 | **$15,903** | **13.4%** | 42% | 51¢ | $15 | `01Z/05Z/06Z/04Z (52%)` | 1天 |
| `WEATHER_CLUSTER` | #12 | [0x65f7226a82e093e5115e47ec2f4f7e733cd28b98](https://polymarket.com/profile/0x65f7226a82e093e5115e47ec2f4f7e733cd28b98) | 🌤️ 气象模型纯血派 | **$10,944** | **5.0%** | 49% | 51¢ | $85 | `13Z/02Z/01Z/12Z (64%)` | 1天 |
| `WEATHER_CLUSTER` | #15 | [0xeb1b3ef2729ab7be83e1337ec81f24467c7f87c0](https://polymarket.com/profile/0xeb1b3ef2729ab7be83e1337ec81f24467c7f87c0) | 🌤️ 气象模型纯血派 | **$9,716** | **3.8%** | 40% | 49¢ | $82 | `01Z/07Z/20Z/13Z (60%)` | 1天 |
| `TECH` | #2 | [TheWindKnowsmyName](https://polymarket.com/profile/0x17b8dd10eb8657c495fe04a469c956fcc301d5d1) | 🧭 综合方向巨鲸 | **$86,147** | **11.4%** | 40% | 78¢ | $14 | `05Z/06Z/07Z/04Z (36%)` | 1天 |
| `TECH` | #3 | [imnice](https://polymarket.com/profile/0x99518fa0d201e7542ea2b852809da5a5c8d811bd) | 🧭 综合方向巨鲸 | **$56,051** | **21.5%** | 44% | 59¢ | $932 | `01Z/00Z/06Z/04Z (67%)` | 1天 |
| `OVERALL` | #2 | [0xEaab5847277E54bAC3b3c63d4306F08208Fdb786-1795660926723](https://polymarket.com/profile/0xeaab5847277e54bac3b3c63d4306f08208fdb786) | 🎯 早期低价潜伏巨鲸 | **$3,129,261** | **14288.9%** | 100% | 100¢ | $480 | `02Z (100%)` | 1天 |
| `OVERALL` | #3 | [Robloxlegend2008](https://polymarket.com/profile/0x6ac5bb06a9eb05641fd5e82640268b92f3ab4b6e) | ⚠️ 机构50/50做市对冲·勿盲跟 | **$2,456,754** | **3.5%** | 33% | 49¢ | $6,676 | `00Z/23Z/01Z/16Z (62%)` | 1天 |
| `OVERALL` | #4 | [CoffeeDespiser](https://polymarket.com/profile/0x629c2844d5c0e36774a67fe10dcd43ca31a76c01) | 🎯 早期低价潜伏巨鲸 | **$1,925,168** | **396.4%** | 76% | 85¢ | $952 | `14Z/17Z/15Z/22Z (49%)` | 1天 |
| `OVERALL` | #5 | [0x2c335066FE58fe9237c3d3Dc7b275C2a034a0563-1759935795465](https://polymarket.com/profile/0x2c335066fe58fe9237c3d3dc7b275c2a034a0563) | ⚠️ 机构50/50做市对冲·勿盲跟 | **$1,819,232** | **0.9%** | 100% | 52¢ | $1,198 | `03Z/04Z/02Z/05Z (28%)` | 1天 |

## 五、单城多档 X 光透视（含跨时锁利捕获）

### [1DVSBSTD](https://polymarket.com/profile/0xeb1d1cd1b31070fb34b1d1de20d700f59c9959b0) — ⚡ 99¢ METAR扫尾派
- **Largest IPO by market cap in 2026?** ($6,895)：`Yes` highest IPO Market Cap 2026?(98.7→99.7¢)
- **IPOs before 2027?** ($4,670)：`No` OpenAI IPO before 2027?(98.7→99.8¢) · `No` Stripe IPO before 2027?(98.5→99.8¢) · `No` Discord IPO before 2027?(98.5→99.8¢) · `No` Remote IPO before 2027?(99.0→99.5¢)

### [xtxpleasecallme](https://polymarket.com/profile/0xad5353afe30c2da57709e2704ef3ccdcf67eef24) — 🎯 早期低价潜伏巨鲸
- **Venezuela leader end of 2026?** ($25,695)：`No` the leader of Venezuela end of 2026(94.3→85.9¢) · `Yes` the leader of Venezuela end of 2026(1.8→85.3¢)
- **How many Jensen Huang affairs will be reported by December 31?** ($4,038)：`Yes` reported by December 31(18.2→43.0¢) · `Yes` reported by December 31(9.0→9.6¢) · `Yes` reported by December 31(10.5→10.2¢) · `Yes` reported by December 31(34.1→32.0¢)

### [cigarettes](https://polymarket.com/profile/0xd218e474776403a330142299f7796e8ba32eb5c9) — 🧭 综合方向巨鲸
- **Oscars 2027: Best Actor Nominations** ($25,046)：`No` nominated for Best Actor at the 99th Academy Awards(91.8→97.5¢) · `No` nominated for Best Actor at the 99th Academy Awards(79.8→90.0¢) · `No` nominated for Best Actor at the 99th Academy Awards(88.8→97.4¢) · `No` nominated for Best Actor at the 99th Academy Awards(95.1→96.7¢)
- **Next Prime Minister of Spain?** ($20,132)：`Yes` the next Prime Minister of Spain(96.8→97.2¢)

### [WeatherClown](https://polymarket.com/profile/0xf393323ccc3136b4d385eb5e2d80db2aea890459) — 🌤️ 气象模型纯血派
- **Highest temperature in Shanghai on December 20?** ($698)：`Yes` 8°C(27.4→99.7¢) · `No` 6°C(84.3→100.0¢) · `No` 7°C(47.9→100.0¢)
- **Highest temperature in Wellington on December 21?** ($583)：`No` 23°C(85.0→93.0¢) · `No` 20°C(87.6→81.5¢) · `No` 19°C(92.5→95.2¢)

### [UltimaWe4pon](https://polymarket.com/profile/0x604640601895b678fe76d0e2a06d5cd1985f3f9d) — 🌤️ 气象模型纯血派
- **Highest temperature in Taipei on December 21?** ($744)：`Yes` 16°C(32.6→34.5¢) · `No` 17°C(58.1→56.5¢) · `No` 18°C(86.0→85.5¢)
- **Highest temperature in Warsaw on December 21?** ($719)：`No` 11°C(51.9→58.0¢) · `Yes` 10°C(33.0→42.0¢)

### [tuopushi](https://polymarket.com/profile/0x6dfbcad2e9b057a0188a6ffac5465c72ee8e8186) — 🌤️ 气象模型纯血派
- **Highest temperature in Hong Kong on December 19?** ($8,692)：`Yes` 21°C(99.8→99.9¢) · `No` 20°C(99.9→100.0¢) · `No` 22°C(99.8→100.0¢)
- **Highest temperature in Hong Kong on December 18?** ($1,864)：`No` 23°C(99.5→100.0¢) · `Yes` 22°C(99.3→100.0¢) · `No` 20°C(99.9→100.0¢) · `No` 21°C(75.9→100.0¢)

### [BryceAlmighty](https://polymarket.com/profile/0x1c5ffac27dcb6bf6ad8e60a23fa9daf2c3cffca2) — 🛡️ 纯血高胜率NO狙击
- **Highest temperature in Singapore on December 20?** ($609)：`No` 30°C(77.1→99.7¢) · `No` 31°C(78.8→99.9¢) · `No` 29°C(70.6→98.0¢)
- **Highest temperature in Busan on December 20?** ($527)：`No` 8°C(91.0→99.6¢) · `No` 4°C(80.5→100.0¢) · `No` 5°C(73.8→100.0¢)

### [HWReborn](https://polymarket.com/profile/0xecfffc9a5561ca7588740d47d7da43ea473b5645) — 🌤️ 气象模型纯血派
- **Highest temperature in Hong Kong on December 20?** ($555)：`No` 17°C(93.8→100.0¢) · `No` 16°C(79.8→100.0¢) · `No` 15°C(60.9→99.0¢)
- **Highest temperature in Chicago on December 21?** ($178)：`Yes` between 44°F and 45°F(25.7→51.5¢) · `Yes` between 46°F and 47°F(47.4→34.0¢)

### [bigfunky](https://polymarket.com/profile/0x1d5e0de9cef9c2df5b24ae3ca7828a749cbe64dd) — 🌤️ 气象模型纯血派
- **Eileen Gu citizenship revoked ?** ($497)：`No` Gu citizenship revoked ?(94.0→99.4¢)
- **Will the US confirm that aliens exist by...?** ($200)：`No` liens exist before 2027?(83.0→99.8¢)

### [METARNostradamus](https://polymarket.com/profile/0x6cd2a3a01603eb9b0b18d2d17a330f7521508eaa) — 🌙 最低温蓝海专精
- **Lowest temperature in London on December 20?** ($86)：`No` 6°C(75.9→90.5¢) · `Yes` 7°C(57.0→60.0¢)
- **Lowest temperature in Ankara on December 20?** ($64)：`No` -2°C(76.0→100.0¢) · `No` -1°C(90.0→100.0¢)

### [hello.67](https://polymarket.com/profile/0x2e3ecedec4b004c61670f0dcda382ec0da1f0f92) — 🌤️ 气象模型纯血派
- **Highest temperature in Taipei on December 20?** ($757)：`No` 18°C(75.3→99.8¢)
- **Highest temperature in Seoul (Incheon) on December 20?** ($652)：`No` 3°C(81.7→100.0¢)

### [0x65f7226a82e093e5115e47ec2f4f7e733cd28b98](https://polymarket.com/profile/0x65f7226a82e093e5115e47ec2f4f7e733cd28b98) — 🌤️ 气象模型纯血派
- **Highest temperature in Shenzhen on December 20?** ($1,731)：`Yes` 13°C(20.3→94.5¢) · `No` 15°C(78.2→99.4¢)
- **Highest temperature in Seoul (Incheon) on December 20?** ($1,561)：`Yes` 1°C(19.2→99.2¢)

### [0xeb1b3ef2729ab7be83e1337ec81f24467c7f87c0](https://polymarket.com/profile/0xeb1b3ef2729ab7be83e1337ec81f24467c7f87c0) — 🌤️ 气象模型纯血派
- **Highest temperature in NYC on December 20?** ($922)：`No` between 42°F and 43°F(69.8→75.0¢) · `Yes` between 44°F and 45°F(58.8→65.5¢)
- **Highest temperature in Seattle on December 20?** ($874)：`Yes` between 38°F and 39°F(51.7→69.0¢) · `No` between 40°F and 41°F(59.8→69.0¢)

### [TheWindKnowsmyName](https://polymarket.com/profile/0x17b8dd10eb8657c495fe04a469c956fcc301d5d1) — 🧭 综合方向巨鲸
- **Strait of Hormuz traffic returns to normal by December 31?** ($24,300)：`No` o normal by December 31?(88.7→99.8¢)
- **Will Tiger Woods play in a PGA Tournament in 2026?** ($22,264)：`No`  PGA Tournament in 2026?(94.5→100.0¢)

### [imnice](https://polymarket.com/profile/0x99518fa0d201e7542ea2b852809da5a5c8d811bd) — 🧭 综合方向巨鲸
- **How many Jensen Huang affairs will be reported by December 31?** ($55,688)：`No` reported by December 31(61.8→68.0¢) · `Yes` reported by December 31(11.4→10.2¢)
- **How many Millennium solutions will AI labs announce in 2026?** ($30,728)：`Yes` illennium solutions in 2026?(16.2→81.8¢) · `Yes` illennium solutions in 2026?(1.2→6.5¢) · `Yes` illennium solutions in 2026?(8.3→14.0¢)

### [0xEaab5847277E54bAC3b3c63d4306F08208Fdb786-1795660926723](https://polymarket.com/profile/0xeaab5847277e54bac3b3c63d4306f08208fdb786) — 🎯 早期低价潜伏巨鲸
- **Who will sing the national anthem at the 2027 Big Game?** ($121)：`Yes` anthem at the 2027 Big Game?(0.9→23.5¢) · `Yes` anthem at the 2027 Big Game?(0.9→23.2¢) · `Yes` anthem at the 2027 Big Game?(0.9→32.2¢) · `Yes` anthem at the 2027 Big Game?(0.9→14.5¢)
- **Next Muse Spark Model (1.4+) released on...?** ($120)：`Yes` released(3.1→24.6¢) · `Yes` released(3.1→27.7¢) · `Yes` released(3.1→21.6¢) · `Yes` released(3.1→12.6¢)

### [Robloxlegend2008](https://polymarket.com/profile/0x6ac5bb06a9eb05641fd5e82640268b92f3ab4b6e) — ⚠️ 机构50/50做市对冲·勿盲跟
- **Republican Presidential Nominee 2028** ($4,229,717)：`No` can presidential nomination?(50.0→67.5¢) · `Yes` can presidential nomination?(50.0→32.5¢)
- **NBA: 2026-27 Rookie of the Year** ($4,073)：`No` 6-27 NBA Rookie of the Year?(65.7→58.5¢) · `Yes` 6-27 NBA Rookie of the Year?(13.9→15.5¢) · `No` 6-27 NBA Rookie of the Year?(92.0→82.0¢) · `Yes` 6-27 NBA Rookie of the Year?(32.5→19.5¢)

### [CoffeeDespiser](https://polymarket.com/profile/0x629c2844d5c0e36774a67fe10dcd43ca31a76c01) — 🎯 早期低价潜伏巨鲸
- **Manchester City FC vs. Hull City AFC** ($14,111)：`No`  City AFC win on 2026-12-19?(94.0→100.0¢) · `Yes` r City FC win on 2026-12-19?(78.0→100.0¢)
- **French Presidential Election Winner** ($8,159)：`No` rench presidential election?(56.8→53.8¢) · `Yes` rench presidential election?(0.5→9.5¢) · `Yes` rench presidential election?(0.7→31.6¢) · `Yes` rench presidential election?(1.1→3.2¢)

### [0x2c335066FE58fe9237c3d3Dc7b275C2a034a0563-1759935795465](https://polymarket.com/profile/0x2c335066fe58fe9237c3d3dc7b275c2a034a0563) — ⚠️ 机构50/50做市对冲·勿盲跟
- **Presidential Election Winner 2028** ($5,000,000)：`No` 28 US Presidential Election?(50.0→84.2¢) · `Yes` 28 US Presidential Election?(50.0→15.8¢)
- **Texas Tech vs. Miami (FL)** ($352,492)：`Texas Tech` Spread: Miami (FL) (-7.5)(47.3→100.0¢) · `Texas Tech` Spread: Miami (FL) (-6.5)(40.0→100.0¢)
