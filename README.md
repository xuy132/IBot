<div align="center">

# 🌊 观澜量化 · Guanlan Quant

**观澜索源，顺势而为 —— 专业级 Serverless A股微观盘面监测与策略驱动模拟终端**

[![Vue 3](https://img.shields.io/badge/Vue-3.5-4FC08D?style=flat-square&logo=vue.js&logoColor=white)](https://vuejs.org/)
[![Vite](https://img.shields.io/badge/Vite-5.4-646CFF?style=flat-square&logo=vite&logoColor=white)](https://vitejs.dev/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-3.4-06B6D4?style=flat-square&logo=tailwind-css&logoColor=white)](https://tailwindcss.com/)
[![Cloudflare Pages](https://img.shields.io/badge/Cloudflare-Pages_&_Functions-F38020?style=flat-square&logo=cloudflare&logoColor=white)](https://pages.cloudflare.com/)
[![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-自动化引擎-2088FF?style=flat-square&logo=github-actions&logoColor=white)](https://github.com/features/actions)

*零服务器运维 · 微观结构全景 · 时间胶囊回溯 · 策略驱动自动建仓*

</div>

---

## ✨ 核心功能模块

### 1. 顶部三大指数实时栏
- 实时追踪 **上证指数**、**深证成指**、**创业板指** 点位、涨跌幅与成交额。
- **自适应时段轮询**：北京时间交易时段（`09:15–11:32`、`13:00–15:05`）每 **3.5 秒** 自动刷新；盘后与休市降频至 **45 秒**。

### 2. 市场温度 + 微观盘面融合模块（支持「时间胶囊」）
- **时间胶囊（历史快照回溯）**：默认展示 `latest` 最新快照，点击顶部日期胶囊可随时切换历史交易日完整盘面与当时策略信号（默认保留最近 **30 个交易日**）。
- **市场温度与广度**：`0~100°` ECharts 仪表盘、情绪周期阶段标签（`冰点` / `启动` / `分歧` / `主升` / `过热`）、近 5 日情绪周期轨迹、涨/平/跌家数占比条、两市成交额与仓位建议总纲。
- **微观结构指标矩阵**：
  - **非 ST 涨/跌停家数** 与 **一字涨/跌停家数**；
  - **封板率** 与 **炸板数**；
  - **最高连板高度** 与 **连板梯队分布**（`5板+`、`4板`、`3板`、`2板` 横向进度条及代表龙头）；
  - **昨日涨停今日平均表现** 与 **连板晋级率**；
  - **全市场 7 档涨跌幅分布直方图**（`≤-7%`、`-7~-3%`、`-3~0%`、`平盘`、`0~3%`、`3~7%`、`≥7%`）。

### 3. 策略决策流与专业看盘抽屉
- **多源容灾选股引擎**：内置 **东方财富 → 新浪财经 → 腾讯财经批量直连** 三重自动降级机制，基于 `MA5 / MA10 / MA20` 多头排列与温和量比筛选短线趋势标的。
- **TradingView Lightweight Charts 看盘抽屉**：支持点击策略卡片或输入任意 6 位代码查看 **当日分时图** 与 **近 120 日前复权（qfq）日 K 线**，并支持手动委托买卖。

### 4. 策略驱动自动模拟账户（`localStorage` 持久化）
- **自动化信号建仓**：当策略决策流出现新信号（按唯一 `signal.id` 去重）时，系统自动按规则模拟买入，并在持仓与成交流水中记录**信号来源**。
- **可配置风控规则**（点击账户右上角「自动规则」随时调整）：
  - **信号自动买入开关**：默认开启；
  - **单笔买入金额**：默认 **¥10,000**（自动按 `100` 股整数倍向下取整）；
  - **最大同时持仓**：默认 **6 只**；
  - **同股不重复买入**：默认开启。
- **严格 A 股交易制度**：初始资金 **¥100,000**，严格执行 **次自然日 T+1 解锁**、**万分之五佣金（最低 5 元）** 及 **卖出万分之五印花税**；内置 **ECharts 总资产净值曲线**、一键平仓可卖股数及 JSON 备份导入/导出。

---

## 📊 数据结构说明（`public/data/market_state.json`）

```json
{
  "latest": "2026-12-14",
  "snapshots": {
    "2026-12-14": {
      "date": "2026-12-14",
      "updated_at": "2026-12-14 15:05:12",
      "session": "post",
      "market": {
        "temperature": 66.1,
        "tag": "主升",
        "advice": "多头主导 · 建议仓位 60%~75%，聚焦主线连板与均线趋势突破",
        "up_count": 3141,
        "flat_count": 182,
        "down_count": 2188,
        "up_ratio": 0.589,
        "total_amount_yi": 10280.6
      },
      "micro": {
        "distribution": [
          { "bucket": "≤-7%", "count": 28, "type": "down_heavy" },
          { "bucket": "≥7%", "count": 217, "type": "up_heavy" }
        ],
        "limit_up_non_st": 58,
        "limit_down_non_st": 12,
        "limit_up_one_word": 9,
        "limit_down_one_word": 4,
        "seal_rate": 76.3,
        "broken_count": 18,
        "max_streak": 5,
        "streak_ladder": [
          { "height": "5板", "count": 1, "stocks": ["示例高标A"] }
        ],
        "prev_limit_up_today_pct": 2.84,
        "promotion_rate": 31.6,
        "recent_tags": [
          { "date": "12-14", "tag": "主升", "temp": 66.1 }
        ]
      },
      "signals": [
        {
          "id": "2026-12-14-300766",
          "symbol": "sz300766",
          "code": "300766",
          "name": "每日互动",
          "price": 25.28,
          "change_pct": 4.29,
          "turnover": 6.85,
          "strategy": "放量趋势突破",
          "stop_loss": 23.76,
          "take_profit": 28.31,
          "reason": "5/10/20日均线多头排列，温和放量",
          "score": 90,
          "generated_at": "2026-12-14 15:05:12"
        }
      ]
    }
  }
}
