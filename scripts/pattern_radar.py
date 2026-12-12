#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scripts/pattern_radar.py
阶段 2 核心脚本：图像选股模式（无状态形态雷达命中 + 20日迷你K线 + 上方套牢筹码比例）。

职责说明：
1. 从 stock/today.json（及 stock/history/ 最新快照）读取候选与精选池标的；
2. 优先复用本地行情缓存或公开日K接口获取近 60 个交易日 OHLCV；
3. 识别 5 类无状态经典技术形态：
   - 箱体突破 (box_breakout)
   - 双底突破 (double_bottom)
   - 20日线缩量回踩 (ma20_pullback)
   - 单阳不破 (single_yang_hold)
   - 红三兵 (three_white_soldiers)
4. 测算当前价格上方的套牢筹码比例（近60日成交额/量加权分布）与近 20 日迷你 K 线序列；
5. 输出至 stock/pattern_radar.json，供前端渲染图像选股雷达卡片。
"""

from __future__ import annotations

import json
import math
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests


REPO_ROOT = Path(__file__).resolve().parent.parent
STOCK_DIR = REPO_ROOT / "stock"
TODAY_FILE = STOCK_DIR / "today.json"
HISTORY_DIR = STOCK_DIR / "history"
CACHE_DIR = STOCK_DIR / "hist_cache"
OUTPUT_FILE = STOCK_DIR / "pattern_radar.json"

PATTERN_DEFS = [
    {"key": "box_breakout", "name": "箱体突破", "desc": "近15日窄幅箱体蓄势后放量突破上沿"},
    {"key": "double_bottom", "name": "双底突破", "desc": "W底右脚抬高放量站稳颈线位"},
    {"key": "ma20_pullback", "name": "20日线缩量回踩", "desc": "上升趋势中缩量回踩20日均线获支撑"},
    {"key": "single_yang_hold", "name": "单阳不破", "desc": "标志性大阳线后连续2~4日缩量横盘不破实体低点"},
    {"key": "three_white_soldiers", "name": "红三兵", "desc": "连续三日温和放量小阳线稳步推升"},
]


def normalize_code(raw: Any) -> str:
    if raw is None:
        return ""
    m = re.search(r"(\d{6})", str(raw).strip())
    return m.group(1) if m else ""


def to_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = str(val).strip().replace("%", "").replace(",", "")
    if not s or s in {"--", "None", "null", "nan", "NaN"}:
        return None
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def market_prefix(code: str) -> str:
    return "sh" if code.startswith(("6", "5", "9")) else "sz"


def load_candidate_pool() -> Tuple[str, List[Dict[str, Any]]]:
    """加载今日或最新一期历史快照中的候选标的池。"""
    payload: Dict[str, Any] = {}
    if TODAY_FILE.exists():
        try:
            payload = json.loads(TODAY_FILE.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[WARN] 读取 stock/today.json 失败: {exc}")

    if not payload and HISTORY_DIR.exists():
        files = sorted(HISTORY_DIR.glob("*.json"))
        if files:
            try:
                payload = json.loads(files[-1].read_text(encoding="utf-8"))
            except Exception as exc:
                print(f"[WARN] 读取历史快照失败: {exc}")

    date_str = str(payload.get("date") or "").strip()
    merged: List[Dict[str, Any]] = []
    seen = set()

    for key in ["items", "candidates", "picks", "pool", "recommendations"]:
        arr = payload.get(key)
        if isinstance(arr, list):
            for row in arr:
                if not isinstance(row, dict):
                    continue
                code = normalize_code(row.get("code") or row.get("symbol"))
                if code and code not in seen:
                    seen.add(code)
                    merged.append(row)

    return date_str, merged


def parse_kline_rows(raw_list: List[Any]) -> List[Dict[str, float]]:
    """统一解析日K数组为 [{date, open, close, high, low, volume}, ...]，按日期升序。"""
    bars: List[Dict[str, float]] = []
    for item in raw_list:
        if isinstance(item, dict):
            d = str(item.get("date") or item.get("day") or item.get("trade_date") or "")[:10]
            o = to_float(item.get("open"))
            c = to_float(item.get("close"))
            h = to_float(item.get("high"))
            l = to_float(item.get("low"))
            v = to_float(item.get("volume") or item.get("vol") or item.get("amount")) or 0.0
        elif isinstance(item, (list, tuple)) and len(item) >= 5:
            d = str(item[0])[:10]
            o = to_float(item[1])
            c = to_float(item[2])
            h = to_float(item[3])
            l = to_float(item[4])
            v = to_float(item[5]) if len(item) > 5 else 0.0
            v = v or 0.0
        elif isinstance(item, str):
            parts = item.split(",")
            if len(parts) < 5:
                continue
            d = parts[0][:10]
            o = to_float(parts[1])
            c = to_float(parts[2])
            h = to_float(parts[3])
            l = to_float(parts[4])
            v = to_float(parts[5]) if len(parts) > 5 else 0.0
            v = v or 0.0
        else:
            continue

        if d and o and c and h and l and o > 0 and c > 0 and h > 0 and l > 0:
            bars.append({
                "date": d,
                "open": round(o, 3),
                "close": round(c, 3),
                "high": round(h, 3),
                "low": round(l, 3),
                "volume": float(v),
            })

    bars.sort(key=lambda x: x["date"])
    return bars


def load_cached_bars(code: str) -> List[Dict[str, float]]:
    """尝试从 stock/hist_cache 中读取已缓存的日K数据。"""
    if not CACHE_DIR.exists():
        return []
    for pat in [f"*{code}*.json", f"*{code}*.csv"]:
        for fp in CACHE_DIR.glob(pat):
            try:
                if fp.suffix == ".json":
                    data = json.loads(fp.read_text(encoding="utf-8"))
                    if isinstance(data, list):
                        bars = parse_kline_rows(data)
                        if len(bars) >= 20:
                            return bars[-60:]
                    elif isinstance(data, dict):
                        for k in ["bars", "klines", "data", "history"]:
                            if isinstance(data.get(k), list):
                                bars = parse_kline_rows(data[k])
                                if len(bars) >= 20:
                                    return bars[-60:]
                elif fp.suffix == ".csv":
                    lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
                    rows = []
                    for line in lines[1:]:
                        cols = [x.strip() for x in line.split(",")]
                        if len(cols) >= 6:
                            rows.append(cols[:6])
                    bars = parse_kline_rows(rows)
                    if len(bars) >= 20:
                        return bars[-60:]
            except Exception:
                continue
    return []


def fetch_tencent_daily_bars(code: str, count: int = 60) -> List[Dict[str, float]]:
    """通过腾讯前复权日K接口拉取近 count 个交易日 K 线。"""
    sym = f"{market_prefix(code)}{code}"
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{count},qfq"
    try:
        resp = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        obj = resp.json()
        node = (obj.get("data") or {}).get(sym) or {}
        raw_days = node.get("qfqday") or node.get("day") or []
        return parse_kline_rows(raw_days)[-count:]
    except Exception as exc:
        print(f"[WARN] 拉取 {sym} 日K失败: {exc}")
        return []


def get_stock_bars(code: str, count: int = 60) -> List[Dict[str, float]]:
    bars = load_cached_bars(code)
    if len(bars) >= 25:
        return bars[-count:]
    fetched = fetch_tencent_daily_bars(code, count=count)
    if fetched:
        time.sleep(0.12)
    return fetched


def calc_overhead_chip_ratio(bars: List[Dict[str, float]]) -> float:
    """
    基于近 60 日成交量加权的价格分布，估算当前收盘价上方的套牢筹码比例（%）。
    数值越低（如 < 20%），说明上方抛压越轻、向上空间越通畅。
    """
    if len(bars) < 5:
        return 0.0
    cur_close = bars[-1]["close"]
    total_vol = 0.0
    above_vol = 0.0

    # 越近期的筹码换手权重略高（线性衰减 0.6 ~ 1.0）
    n = len(bars)
    for idx, b in enumerate(bars):
        w = 0.6 + 0.4 * ((idx + 1) / n)
        vol = max(1.0, b["volume"]) * w
        typical_price = (b["open"] + b["close"] + b["high"] + b["low"]) / 4.0
        total_vol += vol
        if typical_price > cur_close * 1.005:
            above_vol += vol
        elif b["high"] > cur_close > b["low"]:
            # 跨越当前价的 K 线按上半部分比例分摊
            span = max(1e-6, b["high"] - b["low"])
            upper_frac = max(0.0, (b["high"] - cur_close) / span)
            above_vol += vol * upper_frac

    if total_vol <= 0:
        return 0.0
    return round(min(100.0, max(0.0, (above_vol / total_vol) * 100.0)), 1)


def detect_patterns(bars: List[Dict[str, float]]) -> List[Dict[str, str]]:
    """
    无状态形态雷达：基于近 20~30 日量价结构判定命中的 K 线图形。
    """
    if len(bars) < 22:
        return []

    matched: List[Dict[str, str]] = []
    last = bars[-1]
    prev = bars[-2]
    vol_ma5 = sum(b["volume"] for b in bars[-6:-1]) / 5.0 if len(bars) >= 6 else max(1.0, last["volume"])
    ma20 = sum(b["close"] for b in bars[-20:]) / 20.0
    ma20_prev = sum(b["close"] for b in bars[-25:-5]) / 20.0 if len(bars) >= 25 else ma20

    # 1. 箱体突破：前 15 日振幅 <= 14%，今日收盘创近 15 日新高且放量 >= 1.25 倍
    box_slice = bars[-16:-1]
    box_high = max(b["high"] for b in box_slice)
    box_low = min(b["low"] for b in box_slice)
    box_amp = (box_high - box_low) / max(1e-6, box_low)
    if box_amp <= 0.14 and last["close"] > box_high * 0.998 and last["close"] > last["open"] and last["volume"] >= vol_ma5 * 1.25:
        matched.append({"key": "box_breakout", "name": "箱体突破"})

    # 2. 双底突破：近 25 日存在两个阶段低点（右底 >= 左底*0.985），且收盘站上中间颈线高点
    w_slice = bars[-25:-1]
    mid_idx = len(w_slice) // 2
    left_low = min(b["low"] for b in w_slice[:mid_idx])
    right_low = min(b["low"] for b in w_slice[mid_idx:])
    neck_high = max(b["high"] for b in w_slice[mid_idx - 3 : mid_idx + 4])
    if right_low >= left_low * 0.985 and neck_high > left_low * 1.04 and last["close"] >= neck_high * 0.995 and last["close"] > last["open"]:
        matched.append({"key": "double_bottom", "name": "双底突破"})

    # 3. 20日线缩量回踩：20日均线向上，最低价回踩至 20日线 ±1.8% 附近企稳收阳，且缩量
    dist_ma20 = (last["low"] - ma20) / max(1e-6, ma20)
    if ma20 >= ma20_prev and -0.018 <= dist_ma20 <= 0.018 and last["close"] >= ma20 and last["close"] >= last["open"] and last["volume"] <= vol_ma5 * 0.95:
        matched.append({"key": "ma20_pullback", "name": "20日线缩量回踩"})

    # 4. 单阳不破：前 2~4 日内出现 >= 4.5% 放量大阳线，随后几日收盘均守住大阳线开盘价且成交萎缩
    for offset in [2, 3, 4]:
        if len(bars) <= offset + 5:
            continue
        yang = bars[-1 - offset]
        yang_gain = (yang["close"] - yang["open"]) / max(1e-6, yang["open"])
        if yang_gain >= 0.045:
            after_bars = bars[-offset:]
            hold_ok = all(b["close"] >= yang["open"] * 0.995 and b["low"] >= yang["open"] * 0.985 for b in after_bars)
            vol_shrink = all(b["volume"] < yang["volume"] * 0.85 for b in after_bars)
            if hold_ok and vol_shrink:
                matched.append({"key": "single_yang_hold", "name": "单阳不破"})
                break

    # 5. 红三兵：最近 3 日连续收阳，收盘价逐日抬高，且每根实体涨幅在 0.5% ~ 5.5% 之间
    b1, b2, b3 = bars[-3], bars[-2], bars[-1]
    g1 = (b1["close"] - b1["open"]) / max(1e-6, b1["open"])
    g2 = (b2["close"] - b2["open"]) / max(1e-6, b2["open"])
    g3 = (b3["close"] - b3["open"]) / max(1e-6, b3["open"])
    if (
        0.004 <= g1 <= 0.055
        and 0.004 <= g2 <= 0.055
        and 0.004 <= g3 <= 0.065
        and b2["close"] > b1["close"]
        and b3["close"] > b2["close"]
    ):
        matched.append({"key": "three_white_soldiers", "name": "红三兵"})

    return matched


def build_radar() -> Dict[str, Any]:
    snap_date, candidates = load_candidate_pool()
    radar_items: List[Dict[str, Any]] = []
    pattern_counts: Dict[str, int] = {p["key"]: 0 for p in PATTERN_DEFS}

    for row in candidates:
        code = normalize_code(row.get("code") or row.get("symbol"))
        name = str(row.get("name") or code).strip()
        if not code:
            continue

        bars = get_stock_bars(code, count=60)
        if len(bars) < 20:
            continue

        patterns = detect_patterns(bars)
        overhead_pct = calc_overhead_chip_ratio(bars)
        last_bar = bars[-1]
        prev_close = bars[-2]["close"] if len(bars) >= 2 else last_bar["open"]
        day_chg_pct = round(((last_bar["close"] / prev_close) - 1.0) * 100.0, 2) if prev_close > 0 else 0.0

        # 取最近 20 根 K 线用于前端迷你 K 线渲染
        mini_20 = [
            {
                "d": b["date"][5:],
                "o": b["open"],
                "c": b["close"],
                "h": b["high"],
                "l": b["low"],
                "v": round(b["volume"], 1),
            }
            for b in bars[-20:]
        ]

        # 若未命中预设 5 大强形态但属于精选池重点标的，归入“均线多头蓄势”供观察
        if not patterns:
            ma5 = sum(b["close"] for b in bars[-5:]) / 5.0
            ma10 = sum(b["close"] for b in bars[-10:]) / 10.0
            ma20 = sum(b["close"] for b in bars[-20:]) / 20.0
            if last_bar["close"] >= ma5 >= ma10 >= ma20:
                patterns = [{"key": "trend_align", "name": "多头排列蓄势"}]

        for p in patterns:
            if p["key"] in pattern_counts:
                pattern_counts[p["key"]] += 1

        radar_items.append({
            "code": code,
            "name": name,
            "q_score": to_float(row.get("q_score")),
            "strategy": row.get("strategy") or "--",
            "close": last_bar["close"],
            "day_chg_pct": day_chg_pct,
            "overhead_chip_pct": overhead_pct,
            "patterns": patterns,
            "mini_kline_20d": mini_20,
        })

    # 优先把命中经典形态且上方套牢筹码更轻的标的排在前面
    radar_items.sort(
        key=lambda x: (
            -len(x["patterns"]),
            x["overhead_chip_pct"],
            -(x["q_score"] or 0.0),
        )
    )

    pattern_tabs = [
        {
            "key": p["key"],
            "name": p["name"],
            "desc": p["desc"],
            "count": pattern_counts.get(p["key"], 0),
        }
        for p in PATTERN_DEFS
    ]

    return {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "snapshot_date": snap_date or (radar_items[0]["mini_kline_20d"][-1]["d"] if radar_items else ""),
        "scanned_count": len(candidates),
        "matched_count": sum(1 for x in radar_items if x["patterns"]),
        "pattern_tabs": pattern_tabs,
        "items": radar_items,
    }


def main() -> None:
    STOCK_DIR.mkdir(parents=True, exist_ok=True)
    result = build_radar()
    OUTPUT_FILE.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"[OK] 已生成 {OUTPUT_FILE.relative_to(REPO_ROOT)} "
        f"(扫描标的: {result['scanned_count']}, 形态命中: {result['matched_count']})"
    )


if __name__ == "__main__":
    main()
