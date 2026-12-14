# Quant Dashboard · A股量化看板

轻量、自托管、自动化的 A股量化交易看板。

- 顶部：A股三大指数实时行情
- 中部：市场温度 + 策略决策流
- 个股详情：分时图 / 日K线（TradingView Lightweight Charts）
- 底部：模拟实盘交易（支持 T+1、佣金、印花税）
- 部署：GitHub + Cloudflare Pages（零服务器）
- 自动化：GitHub Actions + AKShare 定时更新

---

## 技术栈

| 层级       | 技术                              |
|------------|-----------------------------------|
| 前端       | Vue 3 + Vite + Tailwind CSS       |
| 图表       | Lightweight Charts + ECharts      |
| 行情代理   | Cloudflare Pages Functions        |
| 数据存储   | localStorage（模拟账户）          |
| 自动化     | GitHub Actions + AKShare          |
| 部署       | Cloudflare Pages                  |

---

## 目录结构

```text
quant-dashboard/
├── .github/workflows/quant-update.yml   # 定时任务
├── functions/api/quote.js               # 行情代理
├── public/data/market_state.json        # 市场温度 + 决策流
├── scripts/
│   ├── requirements.txt
│   └── generate_signals.py
├── src/
│   ├── components/                      # 核心组件
│   ├── composables/                     # 逻辑复用
│   ├── utils/                           # 工具函数
│   ├── App.vue
│   └── main.js
├── package.json
├── vite.config.js
└── README.md
