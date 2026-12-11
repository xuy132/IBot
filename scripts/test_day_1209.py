import re
import requests

TARGET_DATE = "2026-12-09"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://lianban.net/days/",
}


def inspect_lianban_day(date_str: str) -> dict:
    url = f"https://lianban.net/days/{date_str}.html"
    out = {
        "url": url,
        "status": None,
        "lu": None,
        "ld": None,
        "max_boards": None,
        "seal_rate_pct": None,
        "broken_count": None,
        "zr_pct": None,
        "turnover_yi": None,
        "raw_snippet": "",
    }
    try:
        r = requests.get(url, headers=HEADERS, timeout=10)
        out["status"] = r.status_code
        if not r.ok:
            return out

        text = re.sub(r"<[^>]+>", " ", r.text)
        text = re.sub(r"\s+", " ", text)
        out["raw_snippet"] = text[:600]

        # 常见文本模式试探（按实际页面文本后续微调）
        m = re.search(r"涨停\s*(\d+)", text)
        if m:
            out["lu"] = int(m.group(1))

        m = re.search(r"跌停\s*(\d+)", text)
        if m:
            out["ld"] = int(m.group(1))

        m = re.search(r"最高板\s*(\d+)\s*板", text)
        if m:
            out["max_boards"] = int(m.group(1))

        m = re.search(r"封板率\s*(\d+(?:\.\d+)?)\s*%", text)
        if m:
            out["seal_rate_pct"] = float(m.group(1))

        m = re.search(r"炸板\s*(\d+)", text)
        if m:
            out["broken_count"] = int(m.group(1))

        m = re.search(r"昨涨停今表现\s*([+-]?\d+(?:\.\d+)?)\s*%", text)
        if m:
            out["zr_pct"] = float(m.group(1))

        m_yi = re.search(r"两市成交\s*(\d+(?:\.\d+)?)\s*亿", text)
        m_wan_yi = re.search(r"两市成交\s*(\d+(?:\.\d+)?)\s*万亿", text)
        if m_yi:
            out["turnover_yi"] = float(m_yi.group(1))
        elif m_wan_yi:
            out["turnover_yi"] = round(float(m_wan_yi.group(1)) * 10000, 1)

    except Exception as e:
        out["error"] = str(e)
    return out


if __name__ == "__main__":
    res = inspect_lianban_day(TARGET_DATE)
    for k, v in res.items():
        if k != "raw_snippet":
            print(f"{k}: {v}")
    print("\n--- 文本片段预览 ---")
    print(res.get("raw_snippet", ""))
