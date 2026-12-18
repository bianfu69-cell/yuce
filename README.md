# Polymarket 量化看盘终端 v3（支持 GitHub Actions 24h 免费云端模拟托管）

- **在线可视化看盘页**：https://bianfu69-cell.github.io/yuce/
- **云端自动更新收益总账**：[PNL_REPORT.md](./PNL_REPORT.md)（每 30 分钟自动更新总净值、最大回撤、胜率、每日台账与全部交易流水）
- **Excel 收益流水 CSV**：[docs/data/trades.csv](./docs/data/trades.csv)

零真钱风险的只读实盘信号与模拟盘实验室，集成三大核心引擎与收益曲线 PK：

1. **B1 天气校准 v3**（[engine_b1_weather.py](file:///C:/Users/shine/.gemini/antigravity/scratch/polymarket-lab/engine_b1_weather.py)）：白天高温加权 METAR 站点偏差 + 30 天滚动记忆 + **高斯核平滑（Ensemble Dressing）防过度自信** + 美国 NWS 官方预报交叉核验 + 单城限开 1 笔防连爆。
2. **B3 官方源 & Ornn 算力量化 v3**（[engine_b3_monitors.py](file:///C:/Users/shine/.gemini/antigravity/scratch/polymarket-lab/engine_b3_monitors.py)）：实时盯盘 6 大官方结算源 + **Ornn H100/B300 月均租金亚洲期权定价模型** + 关键词级 RSS 异动过滤。
3. **A4 自动做市模拟器 v3**（[engine_a4_mm.py](file:///C:/Users/shine/.gemini/antigravity/scratch/polymarket-lab/engine_a4_mm.py)）：真实 CLOB 五档盘口 + **Avellaneda-Stoikov 库存偏斜调价** + 4 重自动熔断撤单强平。

## 一、3 步挂到 GitHub 实现 24 小时自动运行

1. 在 GitHub 上新建一个仓库（例如 `polymarket-quant-lab`，建议 **Public** 以免费使用 GitHub Pages 与无限量公开仓库 Actions）。
2. 在本目录运行以下 3 句命令推送代码（替换成你的仓库地址）：
   ```powershell
   git remote add origin https://github.com/<你的用户名>/polymarket-quant-lab.git
   git branch -M main
   git push -u origin main
   ```
3. 在 GitHub 仓库网页上完成两处一键开启：
   * **开启看盘网站**：进入 `Settings -> Pages -> Build and deployment -> Source` 选 `Deploy from a branch`，分支选 `main`、文件夹选 `/docs`，点 `Save`。1 分钟后即可通过 `https://<你的用户名>.github.io/polymarket-quant-lab/` 随时手机/电脑看盘！
   * **确认定时托管已启用**：进入 `Actions -> Polymarket Quant Autopilot`，点 `Enable workflow`（也可以点 `Run workflow` 立刻手动跑一轮）。之后 GitHub 每 30 分钟自动执行一次 [autopilot.py](file:///C:/Users/shine/.gemini/antigravity/scratch/polymarket-lab/autopilot.py)，自动刷新、模拟建仓、结算并更新网页收益曲线。

## 二、本地实时看盘模式

```powershell
python dashboard_server.py
```

浏览器访问 `http://127.0.0.1:8765`（本地模式支持手动点击模拟买入、一键跑托管与结算）。
