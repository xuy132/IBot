export const COMMISSION_RATE = 0.0005; // 万分之五佣金
export const STAMP_DUTY_RATE = 0.0005; // 卖出印花税万分之五
export const MIN_COMMISSION = 5.0; // 单笔最低佣金 5 元

export function calcBuyFee(amount) {
  const amt = Number(amount);
  if (!Number.isFinite(amt) || amt <= 0) return 0;
  return Number(Math.max(amt * COMMISSION_RATE, MIN_COMMISSION).toFixed(2));
}

export function calcSellFee(amount) {
  const amt = Number(amount);
  if (!Number.isFinite(amt) || amt <= 0) return 0;
  const commission = Math.max(amt * COMMISSION_RATE, MIN_COMMISSION);
  const stampDuty = amt * STAMP_DUTY_RATE;
  return Number((commission + stampDuty).toFixed(2));
}

export function validateBuyOrder({ cash, price, shares }) {
  const px = Number(price);
  const qty = Number(shares);
  if (!Number.isFinite(px) || px <= 0) {
    return { valid: false, reason: '委托价格必须大于 0' };
  }
  if (!Number.isInteger(qty) || qty <= 0 || qty % 100 !== 0) {
    return { valid: false, reason: '买入数量必须为 100 股整数倍' };
  }
  const amount = px * qty;
  const fee = calcBuyFee(amount);
  const total = amount + fee;
  if (Number(cash) < total) {
    return { valid: false, reason: `可用资金不足（需 ¥${total.toFixed(2)}）` };
  }
  return { valid: true, amount, fee, total };
}

export function validateSellOrder({ availableShares, price, shares }) {
  const px = Number(price);
  const qty = Number(shares);
  if (!Number.isFinite(px) || px <= 0) {
    return { valid: false, reason: '委托价格必须大于 0' };
  }
  if (!Number.isInteger(qty) || qty <= 0 || qty % 100 !== 0) {
    return { valid: false, reason: '卖出数量必须为 100 股整数倍' };
  }
  if (qty > Number(availableShares || 0)) {
    return { valid: false, reason: `超出 T+1 可卖股数（当前可卖 ${availableShares || 0} 股）` };
  }
  const amount = px * qty;
  const fee = calcSellFee(amount);
  const net = amount - fee;
  return { valid: true, amount, fee, net };
}
