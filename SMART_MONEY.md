# Polymarket 情报部雷达：Smart Money v2 · 老鼠仓集群 & 策略 DNA（自动更新）

> **最后更新时间**：2026-12-20 17:24:18 (UTC+8)  
> **数据来源**：Polymarket Data API v2（天气 Top 50 + 加密 Top 30 + 科技/全站 Top 15，已过滤 `vol=0` 假高 ROI 与 `≥95¢` METAR 公共竞速误报）  
> **在线可视化页**：https://bianfu69-cell.github.io/yuce/ → 切换 **`聪明钱追踪`** 标签页

## 一、全局策略 DNA 洞察

- 精选监控钱包：**22 个**（天气 12 · 加密 4 · 科技 2 · 全站综合 4 · 红标对冲警示 2）
- 抓获疑似老鼠仓 / 关联集群：**3 组** · 独立共识预警：**6 条**
- 资金效率中位数（ROI）：**32.20%** · 买单平均 NO 占比：**58.0%** · 主流风格：**中段赔率价值派**

## 二、🕵️ 疑似老鼠仓 / 多钱包集群雷达

| 集群类型 | 成员 | 合计30天盈利 | 合计成交额 | 判定证据 |
| :---: | :--- | :---: | :---: | :--- |
| `多钱包并发矩阵` | hello.67(#7) / 0x65f7226a82e093e5115e47ec2f4f7e733cd28b98(#15) / 0xeb1b3ef2729ab7be83e1337ec81f24467c7f87c0(#19) | **$34,183** | $597,356 | 中价(5¢–92¢)跨城<=30s同步命中（中位时差 0s，共8次/7+盘口）；均买价/中位单笔金额/ROI高度孪生（同套代码并发特征） |
| `明牌编号分号农场` | OnlyLuckNoBrain(#8) / OnlyLuckNoBrain5(#12) | **$27,394** | $335,284 | 昵称去除末尾数字前缀完全一致（分号轮换农场） |
| `多钱包并发矩阵` | WeatherClown(#3) / mashuuuu(#21) | **$25,875** | $122,299 | 中价(5¢–92¢)跨城<=30s同步命中（中位时差 8s，共3次/3+盘口） |

> **防误报隔离说明（METAR 公共竞速组）**：已将 0x3970ce, Sylar012 等 `≥95¢` 同抢账号与真老鼠仓隔离（4 组高价并发）。

## 三、🤝 独立集群去重 · 天气聪明钱共识

- **Highest temperature in Seoul (Incheon) on December 20?** `[1°C]` **`YES`** — **2 个独立派系共识**（UltimaWe4pon, 0x65f7226a82e093e5115e47ec2f4f7e733cd28b98）· 合计持仓 `$1,869` · 均价 `24.3¢`
- **Highest temperature in Taipei on December 20?** `[18°C]` **`NO`** — **2 个独立派系共识**（BryceAlmighty, hello.67）· 合计持仓 `$1,014` · 均价 `83.5¢`
- **Highest temperature in Warsaw on December 21?** `[11°C]` **`NO`** — **2 个独立派系共识**（WeatherClown, UltimaWe4pon）· 合计持仓 `$788` · 均价 `55.0¢`
- **Highest temperature in Chengdu on December 20?** `[11°C]` **`NO`** — **2 个独立派系共识**（tuopushi, BryceAlmighty）· 合计持仓 `$648` · 均价 `93.8¢`
- **Highest temperature in Singapore on December 20?** `[31°C]` **`NO`** — **2 个独立派系共识**（UltimaWe4pon, BryceAlmighty）· 合计持仓 `$357` · 均价 `78.5¢`
- **Highest temperature in Wellington on December 20?** `[18°C]` **`YES`** — **2 个独立派系共识**（UltimaWe4pon, HWReborn）· 合计持仓 `$299` · 均价 `9.9¢`

## 四、精选聪明钱白名单（含腰部高 ROI & 巨鲸祛魅标签）

| 分层 | 排名 | 昵称 | 原型标签 | 30天盈利 | ROI | NO占比 | 中位价 | 中位单笔 | 活跃UTC(发报同步) | 跟踪 |
| :---: | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `WEATHER_TOP` | #1 | [1DVSBSTD](https://polymarket.com/profile/0xeb1d1cd1b31070fb34b1d1de20d700f59c9959b0) | ⚡ 99¢ METAR扫尾派 | **$87,965** | **27.5%** | 100% | 100¢ | $116 | `08Z/07Z/09Z (86%)` | 1天 |
| `WEATHER_TOP` | #2 | [xtxpleasecallme](https://polymarket.com/profile/0xad5353afe30c2da57709e2704ef3ccdcf67eef24) | 🎯 早期低价潜伏巨鲸 | **$50,956** | **33.5%** | 53% | 63¢ | $12 | `09Z/14Z/18Z/08Z (48%)` | 1天 |
| `WEATHER_TOP` | #3 | [WeatherClown](https://polymarket.com/profile/0xf393323ccc3136b4d385eb5e2d80db2aea890459) | 🌤️ 气象模型纯血派 | **$17,578** | **47.1%** | 48% | 44¢ | $10 | `08Z/09Z/07Z/06Z (77%)` | 1天 |
| `WEATHER_TOP` | #4 | [tuopushi](https://polymarket.com/profile/0x6dfbcad2e9b057a0188a6ffac5465c72ee8e8186) | 🌤️ 气象模型纯血派 | **$17,440** | **39.4%** | 60% | 99¢ | $26 | `02Z/08Z/06Z/07Z (63%)` | 1天 |
| `WEATHER_STEALTH_ROI` | #10 | [UltimaWe4pon](https://polymarket.com/profile/0x604640601895b678fe76d0e2a06d5cd1985f3f9d) | 🌤️ 气象模型纯血派 | **$12,765** | **69.3%** | 29% | 27¢ | $24 | `04Z/07Z/05Z/08Z (35%)` | 1天 |
| `WEATHER_STEALTH_ROI` | #16 | [BryceAlmighty](https://polymarket.com/profile/0x1c5ffac27dcb6bf6ad8e60a23fa9daf2c3cffca2) | 🛡️ 纯血高胜率NO狙击 | **$10,345** | **80.2%** | 100% | 87¢ | $26 | `03Z/02Z/04Z/05Z (51%)` | 1天 |
| `WEATHER_STEALTH_ROI` | #20 | [HWReborn](https://polymarket.com/profile/0xecfffc9a5561ca7588740d47d7da43ea473b5645) | 🌤️ 气象模型纯血派 | **$8,461** | **24.7%** | 52% | 50¢ | $5 | `01Z/06Z/07Z (100%)` | 1天 |
| `WEATHER_STEALTH_ROI` | #38 | [bigfunky](https://polymarket.com/profile/0x1d5e0de9cef9c2df5b24ae3ca7828a749cbe64dd) | 🌤️ 气象模型纯血派 | **$4,879** | **32.2%** | 36% | 31¢ | $4 | `07Z/08Z/06Z/02Z (86%)` | 1天 |
| `WEATHER_TMIN_PRO` | #42 | [METARNostradamus](https://polymarket.com/profile/0x6cd2a3a01603eb9b0b18d2d17a330f7521508eaa) | 🌙 最低温蓝海专精 | **$4,572** | **31.0%** | 77% | 72¢ | $13 | `21Z/17Z/19Z/11Z (47%)` | 1天 |
| `WEATHER_CLUSTER` | #7 | [hello.67](https://polymarket.com/profile/0x2e3ecedec4b004c61670f0dcda382ec0da1f0f92) | 🌤️ 气象模型纯血派 | **$15,000** | **12.6%** | 32% | 43¢ | $10 | `09Z/05Z/01Z/06Z (40%)` | 1天 |
| `WEATHER_CLUSTER` | #15 | [0x65f7226a82e093e5115e47ec2f4f7e733cd28b98](https://polymarket.com/profile/0x65f7226a82e093e5115e47ec2f4f7e733cd28b98) | 🌤️ 气象模型纯血派 | **$10,612** | **4.8%** | 49% | 51¢ | $85 | `13Z/02Z/01Z/12Z (64%)` | 1天 |
| `WEATHER_CLUSTER` | #19 | [0xeb1b3ef2729ab7be83e1337ec81f24467c7f87c0](https://polymarket.com/profile/0xeb1b3ef2729ab7be83e1337ec81f24467c7f87c0) | 🌤️ 气象模型纯血派 | **$8,571** | **3.3%** | 40% | 49¢ | $82 | `01Z/07Z/20Z/13Z (60%)` | 1天 |
| `CRYPTO` | #1 | [cornboy](https://polymarket.com/profile/0xa1637e689a20a163ff07daab425c610c5ea44dd3) | 📊 加密期权障碍定价派 | **$841,513** | **73.8%** | 60% | 81¢ | $47 | `08Z/09Z/07Z (67%)` | 1天 |
| `CRYPTO` | #3 | [LlamaLoco0000](https://polymarket.com/profile/0x93fb8127a1b21a112b11af936361225df0563e4a) | 🧭 综合方向巨鲸 | **$471,361** | **107.1%** | 20% | 19¢ | $963 | `22Z/21Z/04Z/00Z (36%)` | 1天 |
| `CRYPTO` | #4 | [Sharky6999](https://polymarket.com/profile/0x751a2b86cab503496efd325c8344e10159349ea1) | 🛡️ 加密错价NO收割 | **$420,829** | **25.9%** | 86% | 94¢ | $16 | `17Z/08Z/16Z/14Z (48%)` | 1天 |
| `CRYPTO` | #5 | [soft4never](https://polymarket.com/profile/0xd1049158a102840ce595efc6ab683a0cb6fbacef) | 🧭 综合方向巨鲸 | **$379,467** | **31.3%** | 59% | 91¢ | $2,510 | `06Z/13Z/15Z/21Z (63%)` | 1天 |
| `TECH` | #2 | [TheWindKnowsmyName](https://polymarket.com/profile/0x17b8dd10eb8657c495fe04a469c956fcc301d5d1) | 🧭 综合方向巨鲸 | **$86,836** | **11.5%** | 39% | 79¢ | $14 | `05Z/06Z/09Z/07Z (44%)` | 1天 |
| `TECH` | #3 | [imnice](https://polymarket.com/profile/0x99518fa0d201e7542ea2b852809da5a5c8d811bd) | 🧭 综合方向巨鲸 | **$55,873** | **21.4%** | 44% | 59¢ | $932 | `01Z/00Z/06Z/04Z (67%)` | 1天 |
| `OVERALL` | #2 | [0xEaab5847277E54bAC3b3c63d4306F08208Fdb786-1795660926723](https://polymarket.com/profile/0xeaab5847277e54bac3b3c63d4306f08208fdb786) | 🎯 早期低价潜伏巨鲸 | **$3,134,472** | **14312.6%** | 100% | 100¢ | $480 | `02Z (100%)` | 1天 |
| `OVERALL` | #3 | [Robloxlegend2008](https://polymarket.com/profile/0x6ac5bb06a9eb05641fd5e82640268b92f3ab4b6e) | ⚠️ 机构50/50做市对冲·勿盲跟 | **$2,456,752** | **3.5%** | 33% | 49¢ | $6,676 | `00Z/23Z/01Z/16Z (62%)` | 1天 |
| `OVERALL` | #4 | [CoffeeDespiser](https://polymarket.com/profile/0x629c2844d5c0e36774a67fe10dcd43ca31a76c01) | 🎯 早期低价潜伏巨鲸 | **$1,925,099** | **396.4%** | 76% | 85¢ | $952 | `14Z/17Z/15Z/22Z (49%)` | 1天 |
| `OVERALL` | #5 | [0x2c335066FE58fe9237c3d3Dc7b275C2a034a0563-1759935795465](https://polymarket.com/profile/0x2c335066fe58fe9237c3d3dc7b275c2a034a0563) | ⚠️ 机构50/50做市对冲·勿盲跟 | **$1,836,440** | **0.9%** | 100% | 52¢ | $1,103 | `03Z/04Z/07Z/05Z (27%)` | 1天 |

## 五、单城多档 X 光透视（含跨时锁利捕获）

### [1DVSBSTD](https://polymarket.com/profile/0xeb1d1cd1b31070fb34b1d1de20d700f59c9959b0) — ⚡ 99¢ METAR扫尾派
- **Largest IPO by market cap in 2026?** ($6,899)：`Yes` highest IPO Market Cap 2026?(98.7→99.7¢)
- **OpenAI IPO Closing Market Cap** ($3,936)：`Yes` ot IPO by December 31, 2026?(98.6→99.7¢)

### [xtxpleasecallme](https://polymarket.com/profile/0xad5353afe30c2da57709e2704ef3ccdcf67eef24) — 🎯 早期低价潜伏巨鲸
- **Venezuela leader end of 2026?** ($25,709)：`No` the leader of Venezuela end of 2026(94.3→86.0¢) · `Yes` the leader of Venezuela end of 2026(1.8→85.0¢)
- **How many Jensen Huang affairs will be reported by December 31?** ($4,171)：`Yes` reported by December 31(18.2→43.1¢) · `Yes` reported by December 31(9.0→9.6¢) · `Yes` reported by December 31(10.5→10.8¢) · `Yes` reported by December 31(34.1→37.0¢)

### [WeatherClown](https://polymarket.com/profile/0xf393323ccc3136b4d385eb5e2d80db2aea890459) — 🌤️ 气象模型纯血派
- **Highest temperature in Shanghai on December 20?** ($699)：`Yes` 8°C(27.4→100.0¢) · `No` 6°C(84.3→100.0¢) · `No` 7°C(47.9→100.0¢)
- **Highest temperature in Wellington on December 21?** ($568)：`No` 23°C(85.0→94.5¢) · `No` 20°C(87.6→74.0¢) · `No` 19°C(92.5→94.8¢)

### [tuopushi](https://polymarket.com/profile/0x6dfbcad2e9b057a0188a6ffac5465c72ee8e8186) — 🌤️ 气象模型纯血派
- **Highest temperature in Hong Kong on December 19?** ($8,692)：`Yes` 21°C(99.8→99.9¢) · `No` 20°C(99.9→100.0¢) · `No` 22°C(99.8→100.0¢)
- **Highest temperature in Guangzhou on December 20?** ($6,122)：`No` 12°C(99.8→99.8¢) · `Yes` 10°C(99.6→99.8¢) · `No` 9°C(97.7→100.0¢) · `No` 11°C(98.9→99.8¢)

### [UltimaWe4pon](https://polymarket.com/profile/0x604640601895b678fe76d0e2a06d5cd1985f3f9d) — 🌤️ 气象模型纯血派
- **Highest temperature in Warsaw on December 21?** ($813)：`No` 11°C(51.9→66.0¢) · `Yes` 10°C(33.0→46.5¢)
- **Highest temperature in Taipei on December 21?** ($747)：`Yes` 16°C(32.6→34.5¢) · `No` 17°C(58.1→56.5¢) · `No` 18°C(86.0→88.0¢)

### [BryceAlmighty](https://polymarket.com/profile/0x1c5ffac27dcb6bf6ad8e60a23fa9daf2c3cffca2) — 🛡️ 纯血高胜率NO狙击
- **Highest temperature in Singapore on December 20?** ($612)：`No` 30°C(77.1→99.8¢) · `No` 31°C(78.8→99.9¢) · `No` 29°C(70.6→99.8¢)
- **Highest temperature in Busan on December 20?** ($528)：`No` 8°C(91.0→100.0¢) · `No` 4°C(80.5→100.0¢) · `No` 5°C(73.8→100.0¢)

### [HWReborn](https://polymarket.com/profile/0xecfffc9a5561ca7588740d47d7da43ea473b5645) — 🌤️ 气象模型纯血派
- **Highest temperature in Hong Kong on December 20?** ($556)：`No` 17°C(93.8→100.0¢) · `No` 16°C(79.8→100.0¢) · `No` 15°C(60.9→99.8¢)
- **Highest temperature in Chicago on December 21?** ($180)：`Yes` between 44°F and 45°F(25.7→50.0¢) · `Yes` between 46°F and 47°F(47.4→36.5¢)

### [bigfunky](https://polymarket.com/profile/0x1d5e0de9cef9c2df5b24ae3ca7828a749cbe64dd) — 🌤️ 气象模型纯血派
- **Eileen Gu citizenship revoked ?** ($497)：`No` Gu citizenship revoked ?(94.0→99.4¢)
- **Will the US confirm that aliens exist by...?** ($200)：`No` liens exist before 2027?(83.0→99.8¢)

### [METARNostradamus](https://polymarket.com/profile/0x6cd2a3a01603eb9b0b18d2d17a330f7521508eaa) — 🌙 最低温蓝海专精
- **Lowest temperature in NYC on December 20?** ($83)：`Yes` between 32°F and 33°F(32.8→59.5¢) · `Yes` between 34°F and 35°F(38.6→33.0¢)
- **Lowest temperature in Ankara on December 20?** ($64)：`No` -2°C(76.0→100.0¢) · `No` -1°C(90.0→100.0¢)

### [hello.67](https://polymarket.com/profile/0x2e3ecedec4b004c61670f0dcda382ec0da1f0f92) — 🌤️ 气象模型纯血派
- **Highest temperature in Taipei on December 20?** ($758)：`No` 18°C(75.3→100.0¢)
- **Highest temperature in Seoul (Incheon) on December 20?** ($652)：`No` 3°C(81.7→100.0¢)

### [0x65f7226a82e093e5115e47ec2f4f7e733cd28b98](https://polymarket.com/profile/0x65f7226a82e093e5115e47ec2f4f7e733cd28b98) — 🌤️ 气象模型纯血派
- **Highest temperature in Shenzhen on December 20?** ($1,796)：`Yes` 13°C(20.3→99.8¢) · `No` 15°C(78.2→100.0¢)
- **Highest temperature in Seoul (Incheon) on December 20?** ($1,568)：`Yes` 1°C(19.2→99.7¢)

### [0xeb1b3ef2729ab7be83e1337ec81f24467c7f87c0](https://polymarket.com/profile/0xeb1b3ef2729ab7be83e1337ec81f24467c7f87c0) — 🌤️ 气象模型纯血派
- **Highest temperature in NYC on December 20?** ($964)：`No` between 42°F and 43°F(69.8→79.0¢) · `Yes` between 44°F and 45°F(58.8→68.0¢)
- **Highest temperature in Milan on December 20?** ($898)：`Yes` 8°C(21.0→52.5¢)

### [cornboy](https://polymarket.com/profile/0xa1637e689a20a163ff07daab425c610c5ea44dd3) — 📊 加密期权障碍定价派
- **What price will Bitcoin hit in December?** ($198,380)：`No` n reach $57,500 in December?(86.6→92.0¢) · `No` n reach $55,000 in December?(80.9→85.5¢) · `No` n reach $52,500 in December?(79.8→73.5¢) · `Yes` n reach $47,500 in December?(83.0→82.5¢)
- **What price will Bitcoin hit in 2026?** ($112,708)：`No` 55,000 by December 31, 2026?(84.1→86.0¢) · `No` 60,000 by December 31, 2026?(93.2→96.6¢) · `No` 20,000 by December 31, 2026?(98.4→99.8¢) · `No` 65,000 by December 31, 2026?(97.2→98.4¢)

### [LlamaLoco0000](https://polymarket.com/profile/0x93fb8127a1b21a112b11af936361225df0563e4a) — 🧭 综合方向巨鲸
- **French Presidential Election Winner** ($772,033)：`No` rench presidential election?(59.1→53.8¢) · `No` rench presidential election?(89.8→68.8¢) · `Yes` rench presidential election?(11.6→9.5¢) · `Yes` rench presidential election?(3.8→0.4¢)
- **Will the Iranian regime fall before 2028?** ($39,795)：`Yes` regime fall before 2028?(19.3→16.5¢)

### [Sharky6999](https://polymarket.com/profile/0x751a2b86cab503496efd325c8344e10159349ea1) — 🛡️ 加密错价NO收割
- **What price will Bitcoin hit in 2026?** ($424,771)：`No` 90,000 by December 31, 2026?(95.4→99.8¢) · `No` 00,000 by December 31, 2026?(96.1→99.7¢) · `No` 95,000 by December 31, 2026?(96.7→99.9¢) · `No` 60,000 by December 31, 2026?(95.0→96.6¢)
- **What price will Bitcoin hit in December?** ($194,764)：`No` n reach $60,000 in December?(94.7→96.7¢) · `No` n reach $57,500 in December?(90.1→92.0¢) · `No` n reach $65,000 in December?(97.4→98.0¢) · `No` n reach $62,500 in December?(96.7→97.5¢)

### [soft4never](https://polymarket.com/profile/0xd1049158a102840ce595efc6ab683a0cb6fbacef) — 🧭 综合方向巨鲸
- **What price will Bitcoin hit in 2026?** ($311,355)：`No` 90,000 by December 31, 2026?(96.4→99.8¢) · `No` 30,000 by December 31, 2026?(94.3→97.6¢) · `No` 25,000 by December 31, 2026?(96.2→99.4¢) · `No` 60,000 by December 31, 2026?(94.3→96.6¢)
- **What price will Bitcoin hit in December?** ($231,704)：`No` n reach $67,500 in December?(89.0→98.6¢) · `No` n reach $65,000 in December?(83.0→98.0¢) · `No` n reach $70,000 in December?(92.4→99.0¢) · `No` n reach $62,500 in December?(85.7→97.5¢)

### [TheWindKnowsmyName](https://polymarket.com/profile/0x17b8dd10eb8657c495fe04a469c956fcc301d5d1) — 🧭 综合方向巨鲸
- **Strait of Hormuz traffic returns to normal by December 31?** ($24,300)：`No` o normal by December 31?(88.7→99.8¢)
- **Will Tiger Woods play in a PGA Tournament in 2026?** ($22,264)：`No`  PGA Tournament in 2026?(94.5→100.0¢)

### [imnice](https://polymarket.com/profile/0x99518fa0d201e7542ea2b852809da5a5c8d811bd) — 🧭 综合方向巨鲸
- **How many Jensen Huang affairs will be reported by December 31?** ($51,893)：`No` reported by December 31(61.8→63.0¢) · `Yes` reported by December 31(11.4→10.8¢)
- **How many Millennium solutions will AI labs announce in 2026?** ($30,331)：`Yes` illennium solutions in 2026?(16.2→80.7¢) · `Yes` illennium solutions in 2026?(1.2→6.3¢) · `Yes` illennium solutions in 2026?(8.3→13.0¢)

### [0xEaab5847277E54bAC3b3c63d4306F08208Fdb786-1795660926723](https://polymarket.com/profile/0xeaab5847277e54bac3b3c63d4306f08208fdb786) — 🎯 早期低价潜伏巨鲸
- **Who will sing the national anthem at the 2027 Big Game?** ($121)：`Yes` anthem at the 2027 Big Game?(0.9→24.3¢) · `Yes` anthem at the 2027 Big Game?(0.9→24.1¢) · `Yes` anthem at the 2027 Big Game?(0.9→28.6¢) · `Yes` anthem at the 2027 Big Game?(0.9→14.5¢)
- **Next Muse Spark Model (1.4+) released on...?** ($120)：`Yes` released(3.1→24.4¢) · `Yes` released(3.1→27.7¢) · `Yes` released(3.1→21.6¢) · `Yes` released(3.1→12.6¢)

### [Robloxlegend2008](https://polymarket.com/profile/0x6ac5bb06a9eb05641fd5e82640268b92f3ab4b6e) — ⚠️ 机构50/50做市对冲·勿盲跟
- **Republican Presidential Nominee 2028** ($4,473,208)：`No` can presidential nomination?(50.0→67.5¢) · `Yes` can presidential nomination?(50.0→32.5¢)
- **NBA: 2026-27 Rookie of the Year** ($4,073)：`No` 6-27 NBA Rookie of the Year?(65.7→58.5¢) · `Yes` 6-27 NBA Rookie of the Year?(13.9→15.5¢) · `No` 6-27 NBA Rookie of the Year?(92.0→82.0¢) · `Yes` 6-27 NBA Rookie of the Year?(32.5→19.4¢)

### [CoffeeDespiser](https://polymarket.com/profile/0x629c2844d5c0e36774a67fe10dcd43ca31a76c01) — 🎯 早期低价潜伏巨鲸
- **Manchester City FC vs. Hull City AFC** ($14,111)：`No`  City AFC win on 2026-12-19?(94.0→100.0¢) · `Yes` r City FC win on 2026-12-19?(78.0→100.0¢)
- **French Presidential Election Winner** ($8,149)：`No` rench presidential election?(56.8→53.8¢) · `Yes` rench presidential election?(0.5→9.5¢) · `Yes` rench presidential election?(0.7→31.1¢) · `Yes` rench presidential election?(1.1→3.2¢)

### [0x2c335066FE58fe9237c3d3Dc7b275C2a034a0563-1759935795465](https://polymarket.com/profile/0x2c335066fe58fe9237c3d3dc7b275c2a034a0563) — ⚠️ 机构50/50做市对冲·勿盲跟
- **Presidential Election Winner 2028** ($5,000,000)：`No` 28 US Presidential Election?(50.0→84.2¢) · `Yes` 28 US Presidential Election?(50.0→15.8¢)
- **Pro Football: NFC East Champion** ($110,052)：`No` wboys win the 2026 NFC East?(51.0→95.9¢)
