# A股交易相关主题

> ibot 编程学习

**A股交易相关主题学习笔记**

| 核心概念 | 说明 |
|---|---|
| **行情数据** | 价格、成交量、深度等；常用接口：tushare、akshare、tqsdk。 |
| **技术指标** | 均线、MACD、KDJ、RSI 等；可用 `ta-lib` 或 `pandas-ta` 计算。 |
| **交易策略** | 买卖信号、止盈止损、资金管理；可用 `backtrader`、`zipline` 进行回测。 |
| **交易执行** | 通过券商接口（如 `tqsdk`）下单、查询持仓。 |
| **风险控制** | 资金比例、最大回撤、滑点、手续费。 |

---

## 代码示例

### 1. 获取行情数据（tushare）

```python
import tushare as ts
import pandas as pd

ts.set_token('YOUR_TUSHARE_TOKEN')
pro = ts.pro_api()

# 取 2023-01-01 至 2023-12-31 的日线数据
df = pro.daily(ts_code='600000.SH',
               start_date='20230101',
               end_date='20231231')
df = df.sort_values('trade_date')
df.set_index('trade_date', inplace=True)
print(df.head())
```

### 2. 计算技术指标（pandas‑ta）

```python
import pandas_ta as ta

# 计算 20 日均线与 50 日均线
df['ma20'] = ta.sma(df['close'], length=20)
df['ma50'] = ta.sma(df['close'], length=50)

# 计算 MACD
macd = ta.macd(df['close'])
df = df.join(macd)

print(df[['close', 'ma20', 'ma50', 'MACD', 'MACDh', 'MACDs']].tail())
```

### 3. 简单均线交叉策略回测（backtrader）

```python
import backtrader as bt

class MA_Cross(bt.Strategy):
    params = (('fast', 20), ('slow', 50),)

    def __init__(self):
        self.ma_fast = bt.indicators.SimpleMovingAverage(
            self.data.close, period=self.p.fast)
        self.ma_slow = bt.indicators.SimpleMovingAverage(
            self.data.close, period=self.p.slow)
        self.crossover = bt.indicators.CrossOver(self.ma_fast, self.ma_slow)

    def next(self):
        if not self.position:  # 空仓
            if self.crossover > 0:  # 快线向上穿慢线
                self.buy()
        elif self.crossover < 0:  # 快线向下穿慢线
            self.close()

cerebro = bt.Cerebro()
cerebro.addstrategy(MA_Cross)
data = bt.feeds.PandasData(dataname=df)
cerebro.adddata(data)
cerebro.broker.setcash(100000)
cerebro.run()
print('Final Portfolio Value: %.2f' % cerebro.broker.getvalue())
```

### 4. 通过 TQSDK 下单示例

```python
from tqsdk import TqApi, TqSim

api = TqApi(TqSim())  # 真实交易请改为 TqApi(TqAuth('ak','sk'))
symbol = 'SH600000'  # 代码前缀 SH/ SZ
price = api.get_price(symbol).last
order = api.create_order(symbol, direction='BUY', offset='OPEN', price=price, volume=100)
print(order)
api.close()
```

---

## 注意事项

1. **数据来源与质量**  
   - 免费接口（如 tushare）有调用频率限制，数据可能滞后或缺失。  
   - 需要对缺失值、异常值做清洗（`df.dropna()`、`df.replace()`）。

2. **时间序列对齐**  
   - 不同数据源时区不一致，建议统一为 UTC 或中国标准时间。  
   - 交易日历需与行情数据匹配，否则会产生 NaN。

3. **手续费与滑点**  
   - 真实交易时需加上交易所手续费、印花税、券商佣金。  
   - 模拟回测时可使用 `bt.broker.setcommission()` 或自定义手续费模型。

4. **风险控制**  
   - 资金管理：单笔交易不超过总资金 1%–2%。  
   - 最大回撤阈值：如 10% 时自动止损。  
   - 交易时间：A股交易时间 9:30–11:30、13:00–15:00，避免跨日持仓。

5. **API 速率与稳定性**  
   - 生产环境请使用官方券商 SDK（如 TQSDK），并做好重连与异常捕获。  
   - 对接口返回值做错误码检查，避免因网络或接口异常导致程序崩溃。

6. **合规与监管**  
   - 交易策略需遵守证券监管规定，避免违规操纵、内幕交易。  
   - 记录交易日志与策略参数，方便后期审计。

---

**小结**：  
- 先掌握行情获取与清洗。  
- 学会使用 `pandas-ta` 或 `ta-lib` 计算常见指标。  
- 用 `backtrader` 或 `zipline` 进行回测，验证策略有效性。  
- 真实下单时使用券商 SDK，注意手续费、滑点与风险控制。  
- 持续关注数据质量与合规风险，才能稳健盈利。

---
*ibot*