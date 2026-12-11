#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全市场A股近30个交易日真实情绪与7档涨跌分布回填脚本
- 并发拉取全市场5300+只A股近25日日线K线，精确聚合每日真实涨跌平家数、非ST涨跌停及7档buckets
- 自动修复 2026-12-01 ~ 2026-12-08 等占位记录（up_count=5300, down_count=0）
- 保留 2026-12-09 / 12-10 / 12-11 等已验证实盘快照不被破坏
"""

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import requests

BASE_DIR = Path(__file__).resolve().parent.parent
STOCK_DIR = BASE_DIR / "stock"
HIST_FILE = STOCK_DIR / "sentiment_history.json"
STOCK_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Referer": "https://quote.eastmoney.com/",
}


def load_json_safe(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: Path, data):
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def fetch_all_ashare_codes() -> list[tuple[str, str]]:
    """拉取全市场沪深京A股代码与名称列表"""
    url = "https://push2.eastmoney.com/api/qt/clist/get"
    params = {
        "pn": 1,
        "pz": 6000,
        "po": 1,
        "np": 1,
        "ut": "bd1d9ddb04089700cf9c27f6f7426281",
        "fltt": 2,
        "invt": 2,
        "fid": "f12",
        "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048",
        "fields": "f12,f14",
    }
    resp = requests.get(url, params=params, headers=HEADERS, timeout=20)
    diff = resp.json().get("data", {}).get("diff", [])
    res = []
    for item in diff:
        c = str(item.get("f12", "")).strip()
        n = str(item.get("f14", "")).strip()
        if len(c) == 6 and c.isdigit():
            res.append((c, n))
    print(f"[INFO] 获取全市场A股列表成功: {len(res)} 只")
    return res


def _limit_ratio(code: str) -> float:
    if code.startswith(("8", "4", "92")):
        return 0.30
    if code.startswith(("300", "301", "688", "689")):
        return 0.20
    return 0.10


def fetch_single_kline(code: str, name: str, lmt: int = 20) -> tuple[str, str, list[tuple[str, float, float, float]]]:
    """拉取单只股票近 lmt 日日线：(日期, 收盘价, 涨跌幅%, 昨收价)"""
    secid = ("1." if code.startswith(("6", "5", "9")) else "0.") + code
    url = (
        f"https://push2his.eastmoney.com/api/qt/stock/kline/get?"
        f"secid={secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59"
        f"&klt=101&fqt=1&end=20500101&lmt={lmt}"
    )
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=8)
            klines = (resp.json().get("data") or {}).get("klines") or []
            bars = []
            prev_c = 0.0
            for row in klines:
                parts = str(row).split(",")
                if len(parts) < 9:
                    continue
                d_str = parts[0]
                close_p = float(parts[2] or 0.0)
                chg_pct = float(parts[8] or 0.0)
                vol = float(parts[5] or 0.0)
                if close_p > 0 and vol > 0:
                    bars.append((d_str, close_p, chg_pct, prev_c))
                if close_p > 0:
                    prev_c = close_p
            return code, name, bars
        except Exception:
            time.sleep(0.25 * (attempt + 1))
    return code, name, []


def _classify_tag(lu: int, ld: int, up_ratio: float) -> str:
    if lu < 45 and (ld >= 25 or up_ratio < 25.0):
        return "冰点"
    if lu >= 85 and ld <= 10 and up_ratio >= 55.0:
        return "主升"
    if lu >= 65 and ld <= 8 and up_ratio >= 55.0:
        return "启动"
    return "分歧"


def main():
    codes = fetch_all_ashare_codes()
    if not codes:
        print("[ERROR] 未获取到股票列表，退出")
        return

    # 按日期聚合每日统计桶
    # stats[date] = [up, down, flat, non_st_lu, non_st_ld, b0, b1, b2, b3, b4, b5, b6]
    daily_acc: dict[str, list[int]] = {}

    done_cnt = 0
    with ThreadPoolExecutor(max_workers=24) as pool:
        futures = [pool.submit(fetch_single_kline, c, n, 20) for c, n in codes]
        for fut in as_completed(futures):
            code, name, bars = fut.result()
            done_cnt += 1
            if done_cnt % 1000 == 0:
                print(f"[PROGRESS] 已拉取 {done_cnt}/{len(codes)} 只...")
            is_st = ("ST" in name.upper()) or ("退" in name)
            ratio = _limit_ratio(code)

            for d_str, close_p, chg_pct, prev_c in bars:
                acc = daily_acc.get(d_str)
                if acc is None:
                    acc = [0] * 12
                    daily_acc[d_str] = acc

                if chg_pct > 0:
                    acc[0] += 1
                elif chg_pct < 0:
                    acc[1] += 1
                else:
                    acc[2] += 1

                # 非ST涨跌停精确判定
                if not is_st and prev_c > 0:
                    lu_p = round(prev_c * (1.0 + ratio) + 1e-6, 2)
                    ld_p = round(prev_c * (1.0 - ratio) + 1e-6, 2)
                    if close_p >= lu_p - 0.005:
                        acc[3] += 1
                    elif close_p <= ld_p + 0.005:
                        acc[4] += 1

                # 7档涨跌分布
                if chg_pct <= -7.0:
                    acc[5] += 1
                elif chg_pct < -3.0:
                    acc[6] += 1
                elif chg_pct < 0.0:
                    acc[7] += 1
                elif chg_pct == 0.0:
                    acc[8] += 1
                elif chg_pct <= 3.0:
                    acc[9] += 1
                elif chg_pct < 7.0:
                    acc[10] += 1
                else:
                    acc[11] += 1

    existing = load_json_safe(HIST_FILE, [])
    hist_map: dict[str, dict] = {}
    if isinstance(existing, list):
        for item in existing:
            if isinstance(item, dict) and item.get("date"):
                hist_map[str(item["date"])] = item

    updated_days = 0
    for d_str, acc in sorted(daily_acc.items()):
        total = acc[0] + acc[1] + acc[2]
        if total < 4500:
            continue
        old_rec = hist_map.get(d_str, {})
        # 若该日期已有真实且非占位的数据（例如已人工校准的 12-09 或盘后实时抓取的 12-10/12-11），保留其非空扩展字段并更新真实分布
        up_ratio = round(acc[0] / total * 100.0, 1)
        lu_val = acc[3] if acc[3] > 0 else int(old_rec.get("lu") or 0)
        ld_val = acc[4] if acc[4] > 0 else int(old_rec.get("ld") or 0)
        tag = old_rec.get("tag") if (d_str >= "2026-12-09" and old_rec.get("tag")) else _classify_tag(lu_val, ld_val, up_ratio)

        buckets = [
            {"label": "≤-7%", "count": acc[5], "color": "#10b981"},
            {"label": "-7~-3%", "count": acc[6], "color": "#10b981"},
            {"label": "-3~0%", "count": acc[7], "color": "#10b981"},
            {"label": "平", "count": acc[8], "color": "#64748b"},
            {"label": "0~3%", "count": acc[9], "color": "#f43f5e"},
            {"label": "3~7%", "count": acc[10], "color": "#f43f5e"},
            {"label": "≥7%", "count": acc[11], "color": "#f43f5e"},
        ]

        merged = dict(old_rec)
        merged.update({
            "date": d_str,
            "mmdd": d_str[5:],
            "tag": tag,
            "lu": lu_val,
            "ld": ld_val,
            "up_count": acc[0],
            "down_count": acc[1],
            "flat_count": acc[2],
            "up_ratio_pct": up_ratio,
            "buckets": buckets,
        })
        hist_map[d_str] = merged
        updated_days += 1
        print(f"[OK] {d_str} ({tag}): 涨 {acc[0]} / 平 {acc[2]} / 跌 {acc[1]} (涨停 {lu_val} / 跌停 {ld_val})")

    final_list = [hist_map[k] for k in sorted(hist_map.keys())[-30:]]
    write_json(HIST_FILE, final_list)
    print(f"[DONE] 真实全市场日线回填完成，共更新 {updated_days} 个交易日，已保存至 {HIST_FILE}")


if __name__ == "__main__":
    main()
