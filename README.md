# 观澜 · 5万10日风控面板（a-share-10d）

全新项目。零复用旧仓库。面向 **50,000 元** 本金、**最多 1–2 只**、**10 个交易日硬时间止损**、**绝不接受连续亏损超过 1 个月** 的强风控契约。

## 架构

```
GitHub Actions (Asia/Shanghai 双时段)
  ├─ 盘前 06:45 BJT  → 核对昨日快照 + 10日到期离场清单
  └─ 盘后 18:15 BJT  → fetch_market → ledger_10d → ai_review → commit JSON
Cloudflare Pages ← 静态 public/ （中国境内可访问）
```

- **熔断权在 Python**：`allow_trade` / 隔离 / 时间止损由 `ledger_10d.py` 写死，前端只读。
- **数据保真**：空表、超时、缺字段 → `data_verified=false`，禁止 mock/插值/旧快照冒充。
- **Grok**：只消费结构化特征，关闭联网搜索；按 `trade_date` 幂等缓存。

## 你只需要做的事（复制粘贴级）

### 1. 新建私有 GitHub 仓库
例如 `my-a-share-10d`，把本目录全部文件上传。

### 2. Actions 写权限
**Settings → Actions → General → Workflow permissions → Read and write permissions → Save**

### 3. 配置 Secret
**Settings → Secrets and variables → Actions → New repository secret**

| Name | Value |
|------|--------|
| `XAI_API_KEY` | 你的 xAI / Grok API Key |

可选 Variables：`GROK_MODEL`（默认 `grok-3`）

### 4. 手动跑一次
**Actions → Daily 10D Quant Pipeline → Run workflow**  
phase 选 `post`，确认 `public/data/market_snapshot.json` 的 `data_verified` 与 `trade_date`。

### 5. 绑定 Cloudflare Pages
- Framework：None  
- 构建命令：留空  
- 输出目录：`public`  
- 每次 Actions commit 后自动重新部署

## 目录

```
a-share-10d/
├── scripts/
│   ├── fetch_market.py    # 真值抓取 + 交易日校验
│   ├── ledger_10d.py      # 5万账本 + 税费 + 10日/熔断
│   ├── ai_review.py       # Grok（关搜索）+ Schema
│   └── requirements.txt
├── .github/workflows/daily_10d.yml
└── public/
    ├── index.html
    ├── assets/*.js|css
    └── data/
        ├── market_snapshot.json
        ├── signal.json
        └── ledger.json
```

## 硬契约摘要

| 项 | 值 |
|----|-----|
| 本金 | 50,000 |
| 最大持仓 | 1–2 |
| 时间止损 | MAX_HOLD_DAYS = 10 |
| 硬止损 | -5% |
| 隔离 | 连续 2 笔亏损，或近 10 笔胜率 &lt; 30% 且净值亏损 |
| 月度 | 回撤 ≥ 12% 或连续亏损交易日过多 → 隔离 |
| 税费 | 佣金/印花税/过户费双边计入 |

## 双时段 Cron（UTC）

| 北京时间 | UTC Cron | 任务 |
|----------|----------|------|
| 盘前 ≈06:45 | `45 22 * * 0-4` | 昨快照核对 + 强制离场清单 |
| 盘后 ≈18:15 | `15 10 * * 1-5` | 真值抓取 + 账本 + AI 信号 |

## 保真字段约定

每个关键指标应带：

- `source`
- `as_of`
- `mode`: `live` | `eod` | `stale` | `missing` | `provisional`

缺数显示 **—**，并亮保真徽章。禁止补零或复用旧日冒充实时。

## 本地试跑

```bash
cd a-share-10d
python -m venv .venv && source .venv/bin/activate
pip install -r scripts/requirements.txt
python scripts/fetch_market.py
python scripts/ledger_10d.py
# 可选：export XAI_API_KEY=... && python scripts/ai_review.py
```

## 免责

自动化仅用于个人纪律与数据整理，不构成投资建议。实盘前请人工核对。
