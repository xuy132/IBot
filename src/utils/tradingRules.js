/**
 * A股模拟实盘交易规则校验与费用计算
 * 规则约定：
 * 1. 数量必须是 100 股的整数倍
 * 2. 买入佣金万五（0.0005），最低 5 元
 * 3. 卖出佣金万五（最低 5 元） + 印花税万五（0.0005，无最低限制）
 * 4. 严格执行 T+1（买入当日 availableShares = 0，次自然日自动解锁）
 */

export const COMMISSION_RATE = 0.0005; // 万分之五
export const MIN_COMMISSION = 5.0;     // 最低 5 元
export const STAMP_TAX_RATE = 0.0005;  // 卖出印花税万分之五

export function calcBuyFee(amount) {
  if (amount <= 0) return 0;
  return Number(Math.max(amount * COMMISSION_RATE, MIN_COMMISSION).toFixed(2));
}

export function calcSellFee(amount) {
  if (amount <= 0) return 0;
  const commission = Math.max(amount * COMMISSION_RATE, MIN_COMMISSION);
  const stampTax = amount * STAMP_TAX_RATE;
  return Number((commission + stampTax).toFixed(2));
}

/**
 * 校验买入订单
 */
export function validateBuyOrder({ price, shares, cash }) {
  const p = Number(price);
  const s = Number(shares);

  if (!Number.isFinite(p) || p <= 0) {
    return { valid: false, message: '无效的委托价格' };
  }
  if (!Number.isInteger(s) || s < 100 || s % 100 !== 0) {
    return { valid: false, message: '买入数量必须为 100 股的整数倍' };
  }

  const amount = Number((p * s).toFixed(2));
  const fee = calcBuyFee(amount);
  const totalCost = Number((amount + fee).toFixed(2));

  if (totalCost > cash) {
    return {
      valid: false,
      message: `可用资金不足（需 ¥${totalCost.toFixed(2)}，当前可用 ¥${cash.toFixed(2)}）`,
    };
  }

  return {
    valid: true,
    amount,
    fee,
    totalCost,
  };
}

/**
 * 校验卖出订单（含 T+1 可用股数检查）
 */
export function validateSellOrder({ price, shares, position }) {
  const p = Number(price);
  const s = Number(shares);

  if (!position || position.shares <= 0) {
    return { valid: false, message: '当前未持有该股票' };
  }
  if (!Number.isFinite(p) || p <= 0) {
    return { valid: false, message: '无效的委托价格' };
  }
  if (!Number.isInteger(s) || s < 100 || s % 100 !== 0) {
    return { valid: false, message: '卖出数量必须为 100 股的整数倍' };
  }
  if (s > position.availableShares) {
    return {
      valid: false,
      message: `T+1 限制：当前可卖 ${position.availableShares} 股（总持仓 ${position.shares} 股，今日买入需次日解锁）`,
    };
  }

  const amount = Number((p * s).toFixed(2));
  const fee = calcSellFee(amount);
  const netProceeds = Number((amount - fee).toFixed(2));

  return {
    valid: true,
    amount,
    fee,
    netProceeds,
  };
}
