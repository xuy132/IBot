import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests


def extract_int(pattern: str, text: str) -> int | None:
    m = re.search(pattern, text)
    if not m:
        return None
    return int(m.group(1).replace(",", ""))


def extract_float(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text)
    if not m:
        return None
    return float(m.group(1))


def main() -> None:
    tz = ZoneInfo("Asia/Shanghai")
    now = datetime.now(tz)
    date_str = now.strftime("%Y-%m-%d")
    short_date = now.strftime("%m-%d")
    updated_at = now.strftime("%Y-%m-%d %H:%M:%S")

    url = "https://q.10jqka.com.cn/"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Referer": "https://q.10jqka.com.cn/",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }

    resp = requests.get(url, headers=headers, timeout=10)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "gbk"
    html = resp.text

    # 剥离标签后提取纯文本，方便匹配同花顺页面上的汇总指标
    plain = re.sub(r"<[^>]+>", " ", html)
    plain = re.sub(r"\s+", " ", plain)

    up_count = extract_int(r"上涨[：:]\s*(\d+)\s*只?", plain)
    down_count = extract_int(r"下跌[：:]\s*(\d+)\s*只?", plain)
    limit_up = extract_int(r"涨停[：:]\s*(\d+)\s*只?", plain)
    limit_down = extract_int(r"跌停[：:]\s*(\d+)\s*只?", plain)
    prev_limit_perf = extract_float(r"今收益[：:]\s*([+-]?\d+(?:\.\d+)?)%", plain)

    if up_count is None or down_count is None:
        raise RuntimeError("未能从同花顺行情中心解析出上涨/下跌家数，请检查页面结构或网络响应")

    flat_count = 0
    sample_count = int(up_count + down_count + flat_count)
    up_ratio_num = (up_count / max(1, sample_count)) * 100.0
    up_ratio_str = f"{up_ratio_num:.1f}%"

    # 结合涨跌占比与昨日涨停表现计算市场温度
    base_temp = 50.0 + (up_ratio_num / 100.0 - 0.45) * 75.0
    if prev_limit_perf is not None:
        base_temp += max(-5.0, min(5.0, prev_limit_perf * 1.5))
    temp_num = round(max(15.0, min(88.0, base_temp)), 1)

    if temp_num >= 68.0:
        regime, tone, max_pos = "主升", "hot", "50%"
        advice = "偏强震荡 · 多数个股走强，按纪律分批参与顺势标的"
    elif temp_num <= 30.0:
        regime, tone, max_pos = "冰点", "cold", "25%"
        advice = "冰点防守 · 建议上限仓位 25%，低仓位分散观察，等待放量确认"
    else:
        regime, tone, max_pos = "震荡", "neutral", "25%"
        advice = "震荡观察 · 建议上限仓位 25%，控制仓位节奏，等待明确方向"

    payload = {
        "updatedAt": updated_at,
        "mode": "ths-live",
        "isRealData": True,
        "meta": {
            "source": "q.10jqka.com.cn",
            "validSampleCount": sample_count,
        },
        "latest": {
            "label": date_str,
            "badge": "最新",
            "sampleCount": sample_count,
            "updatedAt": updated_at,
            "currDay": {
                "date": short_date,
                "regime": regime,
                "temp": f"{temp_num:.1f}°",
                "tone": tone,
            },
            "up": up_count,
            "flat": flat_count,
            "down": down_count,
            "upRatio": up_ratio_str,
            "maxPosition": max_pos,
            "advice": advice,
            "limitStats": {
                "up": limit_up if limit_up is not None else "—",
                "down": limit_down if limit_down is not None else "—",
                "prevLimitPerf": (
                    f"{prev_limit_perf:+.2f}%" if prev_limit_perf is not None else "—"
                ),
            },
        },
    }

    out_path = Path("public/market_sentiment_live.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"已写入同花顺真实快照 -> {out_path}: "
        f"涨 {up_count} / 跌 {down_count} (共 {sample_count}) | "
        f"涨停 {limit_up} / 跌停 {limit_down}"
    )


if __name__ == "__main__":
    main()