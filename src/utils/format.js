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

export function isTradingTime(dateObj = new Date()) {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Shanghai',
    weekday: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(dateObj);

  const map = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  if (map.weekday === 'Sat' || map.weekday === 'Sun') return false;

  const hh = Number(map.hour);
  const mm = Number(map.minute);
  const mins = hh * 60 + mm;

  const isMorning = mins >= 9 * 60 + 15 && mins <= 11 * 60 + 32;
  const isAfternoon = mins >= 13 * 60 && mins <= 15 * 60 + 5;
  return isMorning || isAfternoon;
}
