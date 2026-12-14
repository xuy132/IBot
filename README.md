IBot/
├── .github/
│   └── workflows/
│       └── quant-update.yml          # 北京时间 11:35 / 15:05 自动更新工作流
├── functions/
│   └── api/
│       └── quote.js                  # Cloudflare Pages Functions 行情代理 (realtime/min/kline)
├── public/
│   └── data/
│       └── market_state.json         # 市场温度与策略决策流静态数据
├── scripts/
│   ├── requirements.txt              # Python 量化分析依赖
│   └── generate_signals.py           # 市场温度算法 + 多源容灾选股主脚本
├── src/
│   ├── components/
│   │   ├── IndexHeader.vue           # 顶部三大指数实时栏
│   │   ├── MarketTemperature.vue     # ECharts 市场情绪温度仪表盘
│   │   ├── DecisionStream.vue        # 交易决策流卡片列表与快捷查股
│   │   ├── StockDrawer.vue           # 个股分时/前复权日K抽屉与委托下单
│   │   └── PaperTrading.vue          # 底部模拟实盘持仓与成交流水
│   ├── composables/
│   │   ├── useQuote.js               # 智能时段轮询与行情请求封装
│   │   ├── useMarketState.js         # 策略数据加载与过期检测
│   │   └── usePaperAccount.js        # 模拟账户状态与 T+1 自动解锁引擎
│   ├── utils/
│   │   ├── format.js                 # 价格、涨跌幅、成交额与北京时间工具
│   │   ├── quoteParser.js            # 股票代码归一化与图表时间戳转换
│   │   └── tradingRules.js           # A股交易费率与买卖合法性校验
│   ├── App.vue                       # 主应用布局
│   ├── main.js                       # Vue 入口
│   └── style.css                     # Tailwind CSS 样式入口
├── index.html
├── package.json
├── vite.config.js
├── tailwind.config.js
├── postcss.config.js
└── README.md
