const INDEX_NAME_MAP = {
  sh000001: '上证指数',
  sz399001: '深证成指',
  sz399006: '创业板指',
  bj899050: '北证50',
};

function normalizeSymbol(raw = '') {
  const s = String(raw).trim().toLowerCase();
  if (!s) return '';
  if (/^(sh|sz|bj)\d{6}$/.test(s)) return s;
  const digits = s.replace(/\D/g, '');
  if (digits.length !== 6) return s;
  if (digits.startsWith('6')) return `sh${digits}`;
  if (digits.startsWith('4') || digits.startsWith('8') || digits.startsWith('9')) {
    return `bj${digits}`;
  }
  return `sz${digits}`;
}

async function fetchFromTencent(symbols) {
  const url = `https://qt.gtimg.cn/q=${symbols.join(',')}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4500);
  try {
    const res = await fetch(url, {
      signal: controller.signal,
      headers: {
        'User-Agent': 'Mozilla/5.0',
        Referer: 'https://gu.qq.com/',
      },
    });
    if (!res.ok) return {};

    // 关键修复：腾讯接口返回 GBK 编码，用 TextDecoder('gbk') 解码避免中文名称乱码
    const buf = await res.arrayBuffer();
    let text = '';
    try {
      text = new TextDecoder('gbk').decode(buf);
    } catch {
      text = new TextDecoder('utf-8', { fatal: false }).decode(buf);
    }

    const map = {};
    for (const match of text.matchAll(/v_([a-z]{2}\d{6})="([^"]*)";/g)) {
      const sym = match[1];
      const parts = match[2].split('~');
      const rawName = (parts[1] || '').trim();
      const name = INDEX_NAME_MAP[sym] || rawName || sym;
      const price = Number(parts[3]);
      const prevClose = Number(parts[4]);
      const change = Number(parts[31]);
      const changePct = Number(parts[32]);

      if (Number.isFinite(price) && price > 0) {
        const calcChange = Number.isFinite(change)
          ? change
          : Number.isFinite(prevClose) && prevClose > 0
          ? Number((price - prevClose).toFixed(2))
          : 0;
        const calcPct = Number.isFinite(changePct)
          ? changePct
          : Number.isFinite(prevClose) && prevClose > 0
          ? Number((((price - prevClose) / prevClose) * 100).toFixed(2))
          : 0;

        map[sym] = {
          symbol: sym,
          name,
          price,
          prevClose: Number.isFinite(prevClose) ? prevClose : price,
          change: calcChange,
          changePct: calcPct,
          source: 'tencent-gbk',
        };
      }
    }
    return map;
  } finally {
    clearTimeout(timer);
  }
}

async function fetchFromSina(symbols) {
  const url = `https://hq.sinajs.cn/list=${symbols.join(',')}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4500);
  try {
    const res = await fetch(url, {
      signal: controller.signal,
      headers: {
        'User-Agent': 'Mozilla/5.0',
        Referer: 'https://finance.sina.com.cn/',
      },
    });
    if (!res.ok) return {};

    const buf = await res.arrayBuffer();
    let text = '';
    try {
      text = new TextDecoder('gbk').decode(buf);
    } catch {
      text = new TextDecoder('utf-8', { fatal: false }).decode(buf);
    }

    const map = {};
    for (const match of text.matchAll(/var hq_str_([a-z]{2}\d{6})="([^"]*)";/g)) {
      const sym = match[1];
      const parts = match[2].split(',');
      if (parts.length < 4) continue;
      const rawName = (parts[0] || '').trim();
      const name = INDEX_NAME_MAP[sym] || rawName || sym;
      const prevClose = Number(parts[2]);
      const price = Number(parts[3]);

      if (Number.isFinite(price) && price > 0) {
        const change = Number.isFinite(prevClose) && prevClose > 0
          ? Number((price - prevClose).toFixed(2))
          : 0;
        const changePct = Number.isFinite(prevClose) && prevClose > 0
          ? Number((((price - prevClose) / prevClose) * 100).toFixed(2))
          : 0;

        map[sym] = {
          symbol: sym,
          name,
          price,
          prevClose: Number.isFinite(prevClose) ? prevClose : price,
          change,
          changePct,
          source: 'sina-gbk',
        };
      }
    }
    return map;
  } finally {
    clearTimeout(timer);
  }
}

export async function onRequestGet(context) {
  const reqUrl = new URL(context.request.url);
  const rawSymbols = (reqUrl.searchParams.get('symbols') || '')
    .split(',')
    .map(normalizeSymbol)
    .filter(Boolean);

  const defaultIndices = ['sh000001', 'sz399001', 'sz399006'];
  const targetSymbols = Array.from(new Set([...defaultIndices, ...rawSymbols]));

  let quotes = {};
  try {
    quotes = await fetchFromTencent(targetSymbols);
  } catch {
    quotes = {};
  }

  const missing = targetSymbols.filter((s) => !quotes[s]);
  if (missing.length > 0) {
    try {
      const sinaMap = await fetchFromSina(missing);
      quotes = { ...quotes, ...sinaMap };
    } catch {
      // 忽略备用源错误
    }
  }

  const now = new Date();
  const updatedAt = `${now.toLocaleDateString('sv-SE', {
    timeZone: 'Asia/Shanghai',
  })} ${now.toLocaleTimeString('zh-CN', {
    hour12: false,
    timeZone: 'Asia/Shanghai',
  })}`;

  return new Response(
    JSON.stringify({
      ok: true,
      updatedAt,
      data: quotes,
      quotes,
    }),
    {
      status: 200,
      headers: {
        'Content-Type': 'application/json; charset=utf-8',
        'Cache-Control': 'no-store',
      },
    }
  );
}