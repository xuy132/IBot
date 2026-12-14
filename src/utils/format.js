export function formatPrice(val, digits = 2) {
  const num = Number(val);
  if (!Number.isFinite(num)) return '--';
  return num.toFixed(digits);
}

export function formatPct(val) {
  const num = Number(val);
  if (!Number.isFinite(num)) return '--';
  const prefix = num > 0 ? '+' : '';
  return `${prefix}${num.toFixed(2)}%`;
}

export function formatChange(val, digits = 2) {
  const num = Number(val);
  if (!Number.isFinite(num)) return '--';
  const prefix = num > 0 ? '+' : '';
  return `${prefix}${num.toFixed(digits)}`;
}

export function formatAmount(valInWan) {
  const num = Number(valInWan);
  if (!Number.isFinite(num) || num <= 0) return '--';
  if (num >= 10000) {
    return `${(num / 10000).toFixed(2)}亿`;
  }
  return `${num.toFixed(0)}万`;
}

export function getPriceColorClass(changeVal) {
  const num = Number(changeVal);
  if (!Number.isFinite(num) || num === 0) return 'text-slate-300';
  return num > 0 ? 'text-red-500' : 'text-emerald-400';
}

export function getBeijingDateStr(dateObj = new Date()) {
  const bjStr = dateObj.toLocaleString('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  });
  return bjStr.slice(0, 10);
}

export function getBeijingTimeStr(dateObj = new Date()) {
  return dateObj.toLocaleTimeString('en-GB', {
    timeZone: 'Asia/Shanghai',
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}
