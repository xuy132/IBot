import { ref, computed, watch } from 'vue';
import { getBeijingDateStr, getBeijingTimeStr } from '../utils/format';
import { normalizeSymbol, stripExchangePrefix } from '../utils/quoteParser';
import {
  calcBuyFee,
  calcSellFee,
  getOperationPhase,
  getTemperaturePositionCap,
} from '../utils/tradingRules';

const STORAGE_KEY = 'guanlan_quant_ledger_v3';
const INITIAL_CASH = 100000;

const DEFAULT_RULES = {
  buyAmountPerOrder: 10000, // 单笔默认买入 10,000 元
  maxPositions: 6, // 最大同时持仓 6 只
  stopLossPct: 6.0, // 默认刚性止损 6%
  takeProfitPct: 12.0, // 默认目标止盈 12%
  trailingDrawdownPct: 3.5, // 浮盈超8%后回撤3.5%移动止盈
  enablePyramidAdd: true, // 允许顺势浮盈加仓（每只最多加仓1次）
  useTempCap: true, // 启用市场温度动态总仓位上限
};

function createDefaultLedger() {
  const today = getBeijingDateStr();
  return {
    initialCash: INITIAL_CASH,
    cash: INITIAL_CASH,
    totalFees: 0, // 累计总交易费用（双向万五累加）
    totalBuyFees: 0, // 累计买入费用
    totalSellFees: 0, // 累计卖出费用
    winTrades: 0, // 盈利平仓笔数
    lossTrades: 0, // 亏损平仓笔数
    lastSettlementDate: today,
    rules: { ...DEFAULT_RULES },
    positions: {},
    orders: [],
    processedSignalIds: [],
    equityHistory: [
      { date: today, totalAssets: INITIAL_CASH, cash: INITIAL_CASH, totalFees: 0 },
    ],
  };
}

function settlePositionsByDate(ledger) {
  const today = getBeijingDateStr();
  if (ledger.lastSettlementDate !== today) {
    for (const sym of Object.keys(ledger.positions)) {
      const pos = ledger.positions[sym];
      pos.availableShares = pos.shares;
      pos.todayBoughtShares = 0;
    }
    ledger.lastSettlementDate = today;
  }
  return ledger;
}

function loadLedgerFromStorage() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return createDefaultLedger();
    const parsed = JSON.parse(raw);
    const base = createDefaultLedger();
    const merged = {
      ...base,
      ...parsed,
      rules: { ...DEFAULT_RULES, ...(parsed.rules || {}) },
      positions: parsed.positions && typeof parsed.positions === 'object' ? parsed.positions : {},
      orders: Array.isArray(parsed.orders) ? parsed.orders : [],
      processedSignalIds: Array.isArray(parsed.processedSignalIds) ? parsed.processedSignalIds : [],
      equityHistory:
        Array.isArray(parsed.equityHistory) && parsed.equityHistory.length
          ? parsed.equityHistory
          : base.equityHistory,
    };
    return settlePositionsByDate(merged);
  } catch {
    return createDefaultLedger();
  }
}

export function usePaperAccount() {
  const account = ref(loadLedgerFromStorage());

  watch(
    account,
    (val) => {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(val));
      } catch {
        // 忽略存储配额限制
      }
    },
    { deep: true }
  );

  const operationPhase = computed(() => getOperationPhase(getBeijingDateStr()));

  const positionList = computed(() =>
    Object.values(account.value.positions || {}).filter((p) => Number(p.shares) > 0)
  );

  const holdingSymbols = computed(() => positionList.value.map((p) => p.symbol));

  function updateRules(partialRules) {
    const next = {
      ...account.value.rules,
      ...partialRules,
    };
    next.buyAmountPerOrder = Math.max(1000, Number(next.buyAmountPerOrder) || 10000);
    next.maxPositions = Math.min(20, Math.max(1, Number(next.maxPositions) || 6));
    next.stopLossPct = Math.min(20, Math.max(2, Number(next.stopLossPct) || 6));
    next.takeProfitPct = Math.min(50, Math.max(4, Number(next.takeProfitPct) || 12));
    next.trailingDrawdownPct = Math.min(15, Math.max(1.5, Number(next.trailingDrawdownPct) || 3.5));
    next.enablePyramidAdd = Boolean(next.enablePyramidAdd);
    next.useTempCap = Boolean(next.useTempCap);
    account.value.rules = next;
  }

  function calcCurrentAssets(quotesMap = {}) {
    let marketVal = 0;
    for (const pos of positionList.value) {
      const livePx = Number(quotesMap?.[pos.symbol]?.price) || Number(pos.avgCost) || 0;
      marketVal += livePx * Number(pos.shares || 0);
    }
    const totalAssets = Number((Number(account.value.cash) + marketVal).toFixed(2));
    return { totalAssets, marketVal: Number(marketVal.toFixed(2)) };
  }

  function recordEquitySnapshot(quotesMap = {}) {
    settlePositionsByDate(account.value);
    const today = getBeijingDateStr();
    const { totalAssets } = calcCurrentAssets(quotesMap);
    const list = account.value.equityHistory;
    const last = list[list.length - 1];
    if (last && last.date === today) {
      last.totalAssets = totalAssets;
      last.cash = Number(account.value.cash);
      last.totalFees = Number(account.value.totalFees || 0);
    } else {
      list.push({
        date: today,
        totalAssets,
        cash: Number(account.value.cash),
        totalFees: Number(account.value.totalFees || 0),
      });
      if (list.length > 120) list.shift();
    }
  }

  /**
   * 内部执行买入（支持：OPEN 开仓 / ADD 顺势加仓）
   */
  function executeAutoBuy({
    actionType = 'OPEN', // 'OPEN' | 'ADD'
    symbol,
    name = '',
    price,
    shares,
    stopLoss,
    takeProfit,
    signalId = '',
    strategy = '',
    signalSource = '',
    quotesMap = {},
  }) {
    settlePositionsByDate(account.value);
    const sym = normalizeSymbol(symbol);
    const code = stripExchangePrefix(sym);
    const px = Number(price);
    const qty = Number(shares);

    if (!/^(sh|sz|bj)\d{6}$/.test(sym) || !Number.isFinite(px) || px <= 0) return null;
    if (!Number.isInteger(qty) || qty < 100 || qty % 100 !== 0) return null;

    const amount = Number((px * qty).toFixed(2));
    const fee = calcBuyFee(amount); // 不足1万按1万算，最低5元
    const totalCost = Number((amount + fee).toFixed(2));

    if (account.value.cash < totalCost) return null;

    account.value.cash = Number((account.value.cash - totalCost).toFixed(2));
    account.value.totalBuyFees = Number(((account.value.totalBuyFees || 0) + fee).toFixed(2));
    account.value.totalFees = Number(((account.value.totalFees || 0) + fee).toFixed(2));

    const existing = account.value.positions[sym];
    const nowStr = `${getBeijingDateStr()} ${getBeijingTimeStr()}`;

    if (existing) {
      const prevShares = Number(existing.shares || 0);
      const prevCostTotal = Number(existing.avgCost || 0) * prevShares;
      const nextShares = prevShares + qty;
      existing.shares = nextShares;
      existing.avgCost = Number(((prevCostTotal + amount + fee) / nextShares).toFixed(4));
      existing.todayBoughtShares = Number(existing.todayBoughtShares || 0) + qty;
      existing.addCount = Number(existing.addCount || 0) + 1;
      existing.highestPrice = Math.max(Number(existing.highestPrice || px), px);
      existing.stopLoss = Number(stopLoss) || Number((existing.avgCost * (1 - account.value.rules.stopLossPct / 100)).toFixed(2));
      existing.takeProfit = Number(takeProfit) || Number((existing.avgCost * (1 + account.value.rules.takeProfitPct / 100)).toFixed(2));
      existing.updatedAt = nowStr;
    } else {
      const unitCost = Number(((amount + fee) / qty).toFixed(4));
      account.value.positions[sym] = {
        symbol: sym,
        code,
        name: name || code,
        shares: qty,
        availableShares: 0, // A股 T+1：当日买入不可卖
        todayBoughtShares: qty,
        avgCost: unitCost,
        highestPrice: px,
        addCount: 0,
        stopLoss: Number(stopLoss) || Number((px * (1 - account.value.rules.stopLossPct / 100)).toFixed(2)),
        takeProfit: Number(takeProfit) || Number((px * (1 + account.value.rules.takeProfitPct / 100)).toFixed(2)),
        signalId,
        strategy: strategy || '量化趋势策略',
        signalSource: signalSource || '策略自动信号',
        openedAt: nowStr,
        updatedAt: nowStr,
      };
    }

    const order = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      time: nowStr,
      date: getBeijingDateStr(),
      action: actionType, // 'OPEN' | 'ADD'
      side: 'BUY',
      symbol: sym,
      code,
      name: name || existing?.name || code,
      price: px,
      shares: qty,
      amount,
      fee,
      realizedPnl: null,
      strategy: strategy || existing?.strategy || '量化策略',
      signalSource: signalSource || existing?.signalSource || '策略自动信号',
    };
    account.value.orders.unshift(order);
    recordEquitySnapshot(quotesMap);

    const actionLabel = actionType === 'ADD' ? '顺势加仓' : '自动开仓';
    return `[${actionLabel}] ${order.name} ${qty}股 @ ¥${px.toFixed(2)} (费¥${fee.toFixed(2)})`;
  }

  /**
   * 内部执行卖出（支持：TAKE_PROFIT 止盈 / STOP_LOSS 止损 / CLEAR 清仓）
   */
  function executeAutoSell({
    actionType = 'CLEAR', // 'TAKE_PROFIT' | 'STOP_LOSS' | 'CLEAR'
    symbol,
    price,
    reasonDetail = '',
    quotesMap = {},
  }) {
    settlePositionsByDate(account.value);
    const sym = normalizeSymbol(symbol);
    const pos = account.value.positions[sym];
    if (!pos || pos.shares <= 0) return null;

    // 严格遵守 T+1：仅卖出已解锁可用股数（整百股）
    const sellQty = Math.floor(Number(pos.availableShares || 0) / 100) * 100;
    if (sellQty < 100) return null;

    const px = Number(price);
    if (!Number.isFinite(px) || px <= 0) return null;

    const amount = Number((px * sellQty).toFixed(2));
    const fee = calcSellFee(amount); // 卖出同样万分之五，不足1万按1万算，最低5元
    const netProceeds = Number((amount - fee).toFixed(2));

    const costBasis = Number((Number(pos.avgCost || px) * sellQty).toFixed(2));
    const realizedPnl = Number((netProceeds - costBasis).toFixed(2));

    account.value.cash = Number((account.value.cash + netProceeds).toFixed(2));
    account.value.totalSellFees = Number(((account.value.totalSellFees || 0) + fee).toFixed(2));
    account.value.totalFees = Number(((account.value.totalFees || 0) + fee).toFixed(2));

    if (realizedPnl >= 0) {
      account.value.winTrades = Number(account.value.winTrades || 0) + 1;
    } else {
      account.value.lossTrades = Number(account.value.lossTrades || 0) + 1;
    }

    pos.shares = Number(pos.shares) - sellQty;
    pos.availableShares = Number(pos.availableShares) - sellQty;
    pos.updatedAt = `${getBeijingDateStr()} ${getBeijingTimeStr()}`;

    const isFullCleared = pos.shares <= 0;
    if (isFullCleared) {
      delete account.value.positions[sym];
    }

    const actionMap = {
      TAKE_PROFIT: '止盈清仓',
      STOP_LOSS: '止损清仓',
      CLEAR: '风控清仓',
    };

    const order = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      time: `${getBeijingDateStr()} ${getBeijingTimeStr()}`,
      date: getBeijingDateStr(),
      action: actionType,
      side: 'SELL',
      symbol: sym,
      code: pos.code,
      name: pos.name,
      price: px,
      shares: sellQty,
      amount,
      fee,
      realizedPnl,
      strategy: pos.strategy || '量化风控',
      signalSource: reasonDetail || actionMap[actionType] || '自动平仓',
    };
    account.value.orders.unshift(order);
    recordEquitySnapshot(quotesMap);

    const pnlSign = realizedPnl >= 0 ? '+' : '';
    return `[${actionMap[actionType]}] ${pos.name} ${sellQty}股 @ ¥${px.toFixed(2)} (净盈亏 ${pnlSign}¥${realizedPnl.toFixed(2)} | 费¥${fee.toFixed(2)})`;
  }

  /**
   * 观澜量化 · 全自动无人干预闭环引擎：
   * 1) 巡检现有持仓：更新最高价 -> 触发止损 / 目标止盈 / 移动止盈 / 市场过热风控清仓
   * 2) 扫描策略新信号：结合市场温度动态仓位上限 -> 执行自动开仓或浮盈顺势加仓
   */
  function runAutonomousEngine({ signals = [], quotesMap = {}, market = {} }) {
    settlePositionsByDate(account.value);
    const logs = [];
    const rules = account.value.rules;
    const temp = Number(market?.temperature ?? 50);
    const tempCap = getTemperaturePositionCap(temp);

    // 第一步：持仓风控巡检（止损 / 止盈 / 清仓，严格受 T+1 约束）
    for (const pos of [...positionList.value]) {
      const livePx = Number(quotesMap?.[pos.symbol]?.price) || 0;
      if (livePx <= 0) continue;

      // 更新持仓期最高价用于移动止盈
      if (livePx > Number(pos.highestPrice || pos.avgCost)) {
        pos.highestPrice = livePx;
      }

      if (Number(pos.availableShares || 0) < 100) continue;

      const pnlPct = ((livePx - pos.avgCost) / pos.avgCost) * 100;
      const peakPnlPct = ((pos.highestPrice - pos.avgCost) / pos.avgCost) * 100;
      const drawdownFromPeakPct =
        pos.highestPrice > 0 ? ((pos.highestPrice - livePx) / pos.highestPrice) * 100 : 0;

      // 1. 刚性止损
      if (livePx <= Number(pos.stopLoss) || pnlPct <= -rules.stopLossPct) {
        const msg = executeAutoSell({
          actionType: 'STOP_LOSS',
          symbol: pos.symbol,
          price: livePx,
          reasonDetail: `触发止损 (${pnlPct.toFixed(2)}%)`,
          quotesMap,
        });
        if (msg) logs.push(msg);
        continue;
      }

      // 2. 目标止盈
      if (livePx >= Number(pos.takeProfit) || pnlPct >= rules.takeProfitPct) {
        const msg = executeAutoSell({
          actionType: 'TAKE_PROFIT',
          symbol: pos.symbol,
          price: livePx,
          reasonDetail: `达成目标止盈 (+${pnlPct.toFixed(2)}%)`,
          quotesMap,
        });
        if (msg) logs.push(msg);
        continue;
      }

      // 3. 移动止盈（曾经浮盈超过 8%，随后自高点回撤超 trailingDrawdownPct）
      if (peakPnlPct >= 8.0 && drawdownFromPeakPct >= rules.trailingDrawdownPct && pnlPct > 2.0) {
        const msg = executeAutoSell({
          actionType: 'TAKE_PROFIT',
          symbol: pos.symbol,
          price: livePx,
          reasonDetail: `移动止盈锁利 (峰值+${peakPnlPct.toFixed(1)}%回撤${drawdownFromPeakPct.toFixed(1)}%)`,
          quotesMap,
        });
        if (msg) logs.push(msg);
        continue;
      }

      // 4. 市场极端过热（温度 >= 82°）且个股已有可观浮盈（>= 5%）时主动锁定利润清仓
      if (temp >= 82 && pnlPct >= 5.0) {
        const msg = executeAutoSell({
          actionType: 'CLEAR',
          symbol: pos.symbol,
          price: livePx,
          reasonDetail: `市场过热(${temp}°)锁定浮盈清仓`,
          quotesMap,
        });
        if (msg) logs.push(msg);
      }
    }

    // 第二步：扫描策略信号执行自动开仓 / 顺势加仓
    if (Array.isArray(signals) && signals.length > 0) {
      for (const sig of signals) {
        const sym = normalizeSymbol(sig.symbol || sig.code);
        if (!sym) continue;

        const sigId = sig.id || `${sig.generated_at || getBeijingDateStr()}-${sym}`;
        if (account.value.processedSignalIds.includes(sigId)) {
          continue;
        }

        account.value.processedSignalIds.push(sigId);
        if (account.value.processedSignalIds.length > 600) {
          account.value.processedSignalIds.shift();
        }

        const livePx = Number(quotesMap?.[sym]?.price) || Number(sig.price) || 0;
        if (livePx <= 0) continue;

        const { totalAssets, marketVal } = calcCurrentAssets(quotesMap);
        const currentPosRatio = totalAssets > 0 ? marketVal / totalAssets : 0;

        // 温度仓位风控拦截
        if (rules.useTempCap && currentPosRatio >= tempCap.maxRatio) {
          continue;
        }

        const lots = Math.floor(rules.buyAmountPerOrder / (livePx * 100));
        const shares = lots * 100;
        if (shares < 100) continue;

        const existingPos = account.value.positions[sym];

        if (existingPos && existingPos.shares > 0) {
          // 同一股票不重复开仓；仅当开启顺势加仓、浮盈在 4%~9% 且温度处于启动/主升期才加仓 1 次
          const curPnlPct = ((livePx - existingPos.avgCost) / existingPos.avgCost) * 100;
          if (
            rules.enablePyramidAdd &&
            Number(existingPos.addCount || 0) < 1 &&
            curPnlPct >= 4.0 &&
            curPnlPct <= 9.0 &&
            temp >= 30 &&
            temp < 76
          ) {
            const addMsg = executeAutoBuy({
              actionType: 'ADD',
              symbol: sym,
              name: quotesMap?.[sym]?.name || sig.name,
              price: livePx,
              shares,
              stopLoss: sig.stop_loss,
              takeProfit: sig.take_profit,
              signalId: sigId,
              strategy: sig.strategy || '趋势顺势加仓',
              signalSource: `${sig.strategy || '策略信号'} · 浮盈+${curPnlPct.toFixed(1)}%加仓`,
              quotesMap,
            });
            if (addMsg) logs.push(addMsg);
          }
          continue;
        }

        // 检查最大同时持仓上限
        if (positionList.value.length >= rules.maxPositions) {
          continue;
        }

        // 执行新标的自动开仓
        const openMsg = executeAutoBuy({
          actionType: 'OPEN',
          symbol: sym,
          name: quotesMap?.[sym]?.name || sig.name,
          price: livePx,
          shares,
          stopLoss: sig.stop_loss,
          takeProfit: sig.take_profit,
          signalId: sigId,
          strategy: sig.strategy || '量化策略',
          signalSource: `${sig.strategy || '策略信号'} (${sig.generated_at || sigId})`,
          quotesMap,
        });
        if (openMsg) logs.push(openMsg);
      }
    }

    recordEquitySnapshot(quotesMap);
    return logs;
  }

  function exportAccountJson() {
    return JSON.stringify(account.value, null, 2);
  }

  return {
    account,
    operationPhase,
    positionList,
    holdingSymbols,
    updateRules,
    recordEquitySnapshot,
    runAutonomousEngine,
    exportAccountJson,
  };
}
