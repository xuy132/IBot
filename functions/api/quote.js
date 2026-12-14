/**
 * Cloudflare Pages Functions: A股实时行情、分时与前复权日K线代理
 * 路由: GET /api/quote?type=realtime|min|kline&symbol=sh000001,sz399001
 */

const CACHE_TTL_SECONDS = 2; // 边缘缓存有效期（秒），对应 1.5~2 秒防刷策略

const CORS_HEADERS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type',
  'Content-Type': 'application/json; charset=utf-8',
};

/**
 * 统一 JSON 响应构造器
 */
function jsonResponse(payload, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      ...CORS_HEADERS,
      ...extraHeaders,
    },
  });
}

/**
 * 标准化股票代码格式（确保带有 sh / sz / bj 前缀且小写）
 */
function normalizeSymbol(raw) {
  const s = String(raw || '').trim().toLowerCase();
  if (!s) return '';
  if (/^(sh|sz|bj)\d{6}$/.test(s)) return s;
  if (/^\d{6}$/.test(s)) {
    if (s.startsWith('6')) return `sh${s}`;
    if (s.startsWith('0') || s.startsWith('3')) return `sz${s}`;
    if (s.startsWith('4') || s.startsWith('8') || s.startsWith('9')) return `bj${s}`;
  }
  return s;
}

/**
 * 1. 获取实时行情（支持批量，如 sh000001,sz399001,sz399006）
 * 数据源：腾讯财经 qt.gtimg.cn (GBK 编码)
 */
async function fetchTencentRealtime(symbols) {
  const url = `https://qt.gtimg.cn/q=${symbols.join(',')}`;
  const resp = await fetch(url, {
    headers: {
      'Referer': 'https://gu.qq.com/',
      'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    },
  });

  if (!resp.ok) {
    throw new Error(`Tencent realtime HTTP ${resp.status}`);
  }

  // 腾讯实时行情返回 GBK 编码，必须显式解码否则中文名称乱码
  const buffer = await resp.arrayBuffer();
  const text = new TextDecoder('gbk').decode(buffer);

  const result = {};
  const lines = text.split(';').map((l) => l.trim()).filter(Boolean);

  for (const line of lines) {
    // 格式示例: v_sh000001="1~上证指数~000001~3125.68~3110.25~3112.30~285000000~..."
    const match = line.match(/^v_([a-z]{2}\d{6})="(.*)"$/);
    if (!match) continue;

    const symbol = match[1];
    const parts = match[2].split('~');
    if (parts.length < 38) continue;

    const name = parts[1] || symbol;
    const price = parseFloat(parts[3]) || 0;
    const preClose = parseFloat(parts[4]) || 0;
    const open = parseFloat(parts[5]) || 0;
    // 腾讯接口第 6 项为成交量（单位：手，1手=100股），第 37 项为成交额（单位：万元）
    const volumeLots = parseFloat(parts[6]) || 0;
    const rawTime = parts[30] || ''; // 格式如 20261213150000
    const change = parseFloat(parts[31]) || Number((price - preClose).toFixed(2));
    const changePct = parseFloat(parts[32]) || (preClose > 0 ? Number(((change / preClose) * 100).toFixed(2)) : 0);
    const high = parseFloat(parts[33]) || price;
    const low = parseFloat(parts[34]) || price;
    const amountWan = parseFloat(parts[37]) || 0;

    let formattedTime = '';
    if (rawTime.length >= 14) {
      formattedTime = `${rawTime.slice(8, 10)}:${rawTime.slice(10, 12)}:${rawTime.slice(12, 14)}`;
    }

    result[symbol] = {
      symbol,
      name,
      price,
      preClose,
      open,
      high,
      low,
      change,
      changePct,
      volume: Math.round(volumeLots * 100), // 转换为股数
      amount: Math.round(amountWan * 10000), // 转换为元
      time: formattedTime,
    };
  }

  if (Object.keys(result).length === 0) {
    throw new Error('Tencent realtime parsed empty data');
  }

  return result;
}

/**
 * 2. 获取当日分时数据（不复权）
 * 数据源：腾讯财经 web.ifzq.gtimg.cn
 */
async function fetchTencentMin(symbol) {
  const url = `https://web.ifzq.gtimg.cn/appstock/app/minute/query?code=${symbol}`;
  const resp = await fetch(url, {
    headers: {
      'Referer': 'https://gu.qq.com/',
      'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    },
  });

  if (!resp.ok) {
    throw new Error(`Tencent minute HTTP ${resp.status}`);
  }

  const json = await resp.json();
  const stockNode = json?.data?.[symbol];
  if (!stockNode || !stockNode.data || !Array.isArray(stockNode.data.data)) {
    throw new Error(`Tencent minute invalid structure for ${symbol}`);
  }

  // 提取昨收价（优先从 qt 节点读取，兜底取首个有效点位）
  const qtRow = stockNode.qt?.[symbol];
  const preClose = qtRow && qtRow[4] ? parseFloat(qtRow[4]) : 0;

  const rawPoints = stockNode.data.data;
  const points = [];
  let prevCumVolume = 0;

  for (const row of rawPoints) {
    // 腾讯分时行格式: "0930 1682.50 1200 2019000.00" (时间 价格 累计成交量 累计成交额)
    const parts = String(row).trim().split(/\s+/);
    if (parts.length < 3) continue;

    const hhmm = parts[0];
    const time = hhmm.length === 4 ? `${hhmm.slice(0, 2)}:${hhmm.slice(2, 4)}` : hhmm;
    const price = parseFloat(parts[1]) || 0;
    const cumVolume = parseFloat(parts[2]) || 0;

    // 计算当前分钟的增量成交量（单位：手 -> 股）
    const deltaVolume = Math.max(0, cumVolume - prevCumVolume) * 100;
    prevCumVolume = cumVolume;

    points.push({
      time,
      price,
      volume: Math.round(deltaVolume),
    });
  }

  return {
    symbol,
    preClose: preClose || (points[0]?.price ?? 0),
    points,
  };
}

/**
 * 3. 获取日 K 线数据（统一前复权 qfq）
 * 数据源：腾讯财经 web.ifzq.gtimg.cn
 */
async function fetchTencentKline(symbol, count = 120) {
  // 参数格式: code=sh600519,day,,,120,qfq
  const url = `https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=${symbol},day,,,${count},qfq`;
  const resp = await fetch(url, {
    headers: {
      'Referer': 'https://gu.qq.com/',
      'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    },
  });

  if (!resp.ok) {
    throw new Error(`Tencent kline HTTP ${resp.status}`);
  }

  const json = await resp.json();
  const stockNode = json?.data?.[symbol];
  if (!stockNode) {
    throw new Error(`Tencent kline invalid structure for ${symbol}`);
  }

  // 腾讯前复权字段在部分指数/个股中可能返回 qfqday 或 day
  const rawList = stockNode.qfqday || stockNode.day;
  if (!Array.isArray(rawList)) {
    throw new Error(`Tencent kline missing day array for ${symbol}`);
  }

  const klines = rawList
    .map((item) => {
      // 格式: ["2026-12-01", "1650.00", "1675.50", "1688.00", "1645.00", "12500.00"]
      // 顺序: [0:日期, 1:开盘, 2:收盘, 3:最高, 4:最低, 5:成交量(手)]
      if (!Array.isArray(item) || item.length < 6) return null;
      return {
        time: String(item[0]),
        open: parseFloat(item[1]) || 0,
        close: parseFloat(item[2]) || 0,
        high: parseFloat(item[3]) || 0,
        low: parseFloat(item[4]) || 0,
        volume: Math.round((parseFloat(item[5]) || 0) * 100), // 手转股
      };
    })
    .filter(Boolean);

  return {
    symbol,
    klines,
  };
}

/**
 * [预留扩展位] Fallback 数据源接口
 * 后续若腾讯接口出现频发限流，可在此接入新浪 (hq.sinajs.cn) 或东方财富 (push2.eastmoney.com)
 */
async function fetchFallbackQuote(type, symbols) {
  // TODO: 实现新浪/东财降级解析逻辑
  throw new Error(`Fallback source not implemented yet for type=${type}, symbols=${symbols.join(',')}`);
}

/**
 * Cloudflare Pages Functions 主入口
 */
export async function onRequest(context) {
  const { request } = context;

  // 处理 CORS 预检请求
  if (request.method === 'OPTIONS') {
    return new Response(null, { status: 204, headers: CORS_HEADERS });
  }

  if (request.method !== 'GET') {
    return jsonResponse({ code: 405, message: 'Method Not Allowed' }, 405);
  }

  const url = new URL(request.url);
  const type = (url.searchParams.get('type') || 'realtime').trim().toLowerCase();
  const rawSymbol = url.searchParams.get('symbol') || '';
  const symbols = rawSymbol
    .split(',')
    .map(normalizeSymbol)
    .filter(Boolean);

  if (symbols.length === 0) {
    return jsonResponse({ code: 400, message: 'Missing required parameter: symbol' }, 400);
  }

  if (!['realtime', 'min', 'kline'].includes(type)) {
    return jsonResponse({ code: 400, message: `Unsupported type: ${type}` }, 400);
  }

  // 构造标准化缓存键（避免参数顺序不同导致缓存穿透）
  const cacheUrl = new URL(url.origin + url.pathname);
  cacheUrl.searchParams.set('type', type);
  cacheUrl.searchParams.set('symbol', symbols.join(','));
  const cacheKey = new Request(cacheUrl.toString(), { method: 'GET' });

  // 1. 尝试命中 Cloudflare 边缘缓存
  const cache = caches.default;
  const cachedResp = await cache.match(cacheKey);
  if (cachedResp) {
    const hitHeaders = new Headers(cachedResp.headers);
    hitHeaders.set('X-Cache', 'HIT');
    return new Response(cachedResp.body, {
      status: cachedResp.status,
      headers: hitHeaders,
    });
  }

  // 2. 缓存未命中，请求上游数据源
  try {
    let data;
    let source = 'tencent';

    try {
      if (type === 'realtime') {
        data = await fetchTencentRealtime(symbols);
      } else if (type === 'min') {
        data = await fetchTencentMin(symbols[0]);
      } else if (type === 'kline') {
        const count = Math.min(Math.max(parseInt(url.searchParams.get('count') || '120', 10), 20), 500);
        data = await fetchTencentKline(symbols[0], count);
      }
    } catch (primaryErr) {
      // 主源失败时尝试触发 Fallback 钩子（当前第一版将抛出并进入统一错误响应）
      console.error('[quote.js] Primary source failed:', primaryErr.message);
      data = await fetchFallbackQuote(type, symbols);
      source = 'fallback';
    }

    const payload = {
      code: 0,
      source,
      ts: Date.now(),
      data,
    };

    const response = jsonResponse(payload, 200, {
      'Cache-Control': `public, max-age=${CACHE_TTL_SECONDS}, s-maxage=${CACHE_TTL_SECONDS}`,
      'X-Cache': 'MISS',
    });

    // 异步写入边缘缓存，不阻塞当前响应返回
    context.waitUntil(cache.put(cacheKey, response.clone()));

    return response;
  } catch (err) {
    return jsonResponse(
      {
        code: 500,
        message: '上游行情接口暂时不可用',
        detail: err.message,
        ts: Date.now(),
      },
      502
    );
  }
}
