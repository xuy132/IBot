export async function onRequestGet(context) {
  const now = new Date();
  const dateStr = now.toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
  const timeStr = now.toLocaleTimeString('zh-CN', {
    hour12: false,
    timeZone: 'Asia/Shanghai',
  });
  const updatedAt = `${dateStr} ${timeStr}`;

  try {
    const assetUrl = new URL('/market_sentiment_live.json', context.request.url);
    const res = await fetch(assetUrl.toString(), { cache: 'no-store' });

    if (res.ok) {
      const data = await res.json();
      if (data && data.latest && Number(data.latest.sampleCount) > 0) {
        return new Response(
          JSON.stringify({
            ...data,
            mode: 'akshare-real',
            isRealData: true,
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
    }
  } catch {
    // 忽略读取异常，走下方未获取到真实数据响应
  }

  return new Response(
    JSON.stringify({
      updatedAt,
      mode: 'no-real-data',
      isRealData: false,
      message: '未获取到真实全市场行情快照，请先运行 AKShare 数据采集脚本更新 market_sentiment_live.json',
      latest: null,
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