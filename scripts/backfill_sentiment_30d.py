#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全市场A股近30个交易日真实情绪、连板梯队、昨涨停接力与7档涨跌分布回填脚本
（新浪全市场列表 + 腾讯日K线高速版）
- 专为 GitHub Actions 海外节点优化，绕开东方财富 IP 限制
- 精确聚合每日真实涨跌平家数、非ST涨跌停、最高连板、连板梯队、昨涨停晋级率及7档 buckets
"""

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
STOCK_DIR = BASE_DIR / "stock"
HIST_FILE = STOCK_DIR / "sentiment_history.json"
STOCK_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
}


def load_json_safe(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: Path, data: Any) -> None:
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def fetch_all_ashare_codes_sina() -> List[Tuple[str, str]]:
    """通过新浪财经接口获取全市场沪深京A股代码与名称"""
    codes_map: Dict[str, str] = {}
    sina_headers = {**HEADERS, "Referer": "https://vip.stock.finance.sina.com.cn/"}
    for node in ("hs_a", "bz_a"):
        for page in range(1, 80):
            url = (
                f"https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                f"Market_Center.getHQNodeData?page={page}&num=80&sort=symbol&asc=1&node={node}&_s_r_a=page"
            )
            try:
                resp = requests.get(url, headers=sina_headers, timeout=10)
                rows = resp.json()
            except Exception as e:
                print(f"[WARN] 新浪 {node} 第{page}页中断: {e}")
                break
            if not isinstance(rows, list) or not rows:
                break
            for r in rows:
                c = "".join(ch for ch in str(r.get("code") or "") if ch.isdigit()).zfill(6)
                n = str(r.get("name") or c).strip()
                if len(c) == 6:
                    codes_map[c] = n
            if len(rows) < 80:
                break
            time.sleep(0.05)
    res = sorted(codes_map.items())
    print(f"[INFO] 新浪全市场A股列表获取完成: {len(res)} 只")
    return res


def _to_tencent_sym(code: str) -> str:
    if code.startswith(("6", "5", "9")):
        return f"sh{code}"
    if code.startswith(("8", "4", "92")):
        return f"bj{code}"
    return f"sz{code}"


def _limit_ratio(code: str) -> float:
    if code.startswith(("8", "4", "92")):
        return 0.30
    if code.startswith(("300", "301", "688", "689")):
        return 0.20
    return 0.10


def _is_limit_up(code: str, is_st: bool, close_p: float, prev_c: float) -> bool:
    if is_st or prev_c <= 0 or close_p <= 0:
        return False
    ratio = _limit_ratio(code)
    lu_p = round(prev_c * (1.0 + ratio) + 1e-6, 2)
    return close_p >= lu_p - 0.005


def _is_limit_down(code: str, is_st: bool, close_p: float, prev_c: float) -> bool:
    if is_st or prev_c <= 0 or close_p <= 0:
        return False
    ratio = _limit_ratio(code)
    ld_p = round(prev_c * (1.0 - ratio) + 1e-6, 2)
    return close_p <= ld_p + 0.005


def fetch_single_kline_tencent(code: str, name: str, days: int = 24) -> Tuple[str, str, List[Tuple[str, float, float, float]]]:
    """通过腾讯财经日K接口拉取单只股票近 days 日行情：(日期, 收盘价, 涨跌幅%, 昨收价)"""
    sym = _to_tencent_sym(code)
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{days},qfq"
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=8)
            payload = resp.json()
            stock_node = (payload.get("data") or {}).get(sym) or {}
            klines = stock_node.get("qfqday") or stock_node.get("day") or []
            bars: List[Tuple[str, float, float, float]] = []
            prev_c = 0.0
            for row in klines:
                if not isinstance(row, list) or len(row) < 6:
                    continue
                d_str = str(row[0])[:10]
                close_p = float(row[2] or 0.0)
                vol = float(row[5] or 0.0)
                if close_p > 0 and vol > 0 and prev_c > 0:
                    chg_pct = round((close_p - prev_c) / prev_c * 100.0, 2)
                    bars.append((d_str, close_p, chg_pct, prev_c))
                if close_p > 0:
                    prev_c = close_p
            return code, name, bars
        except Exception:
            time.sleep(0.2 * (attempt + 1))
    return code, name, []


def _classify_tag(lu: int, ld: int, up_ratio: float) -> str:
    if lu < 45 and (ld >= 25 or up_ratio < 25.0):
        return "冰点"
    if lu >= 85 and ld <= 10 and up_ratio >= 55.0:
        return "主升"
    if lu >= 65 and ld <= 8 and up_ratio >= 55.0:
        return "启动"
    return "分歧"


def _build_ladder(day_zt_records: List[Dict[str, Any]]) -> Tuple[Optional[int], List[Dict[str, Any]]]:
    """根据当日所有非 ST 涨停股的连板数 streak 生成最高板与 >=2 连板梯队"""
    if not day_zt_records:
        return None, []
    streaks = [int(r["streak"]) for r in day_zt_records if int(r.get("streak") or 0) >= 1]
    if not streaks:
        return None, []
    max_board = max(streaks)
    counts: Dict[int, int] = {}
    for b in streaks:
        if b >= 2:
            counts[b] = counts.get(b, 0) + 1
    ladder = [
        {"boards": k, "label": f"{k}板", "count": counts[k]}
        for k in sorted(counts.keys(), reverse=True)
    ]
    return max_board, ladder


def _compute_prev_zt_metrics(
    prev_zt_records: List[Dict[str, Any]],
    today_stock_map: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """计算昨日非 ST 涨停股在今日的表现与连板晋级率"""
    if not prev_zt_records:
        return {
            "zr_avg_pct": None,
            "zr_open_avg_pct": None,
            "zr_sample_count": None,
            "zr_red_rate_pct": None,
            "promoted_count": None,
            "promote_rate_pct": None,
        }

    matched = [
        (prev_item, today_stock_map[prev_item["code"]])
        for prev_item in prev_zt_records
        if prev_item.get("code") in today_stock_map
    ]
    if not matched:
        return {
            "zr_avg_pct": None,
            "zr_open_avg_pct": None,
            "zr_sample_count": None,
            "zr_red_rate_pct": None,
            "promoted_count": None,
            "promote_rate_pct": None,
        }

    n = len(matched)
    zr_avg_pct = round(sum(float(cur["chg_pct"]) for _, cur in matched) / n, 2)
    red_cnt = sum(1 for _, cur in matched if float(cur["chg_pct"]) > 0)
    zr_red_rate_pct = round(red_cnt / n * 100.0, 1)
    promoted_cnt = sum(1 for _, cur in matched if int(cur.get("streak") or 0) >= 2)
    promote_rate_pct = round(promoted_cnt / n * 100.0, 1)

    return {
        "zr_avg_pct": zr_avg_pct,
        "zr_open_avg_pct": None,
        "zr_sample_count": n,
        "zr_red_rate_pct": zr_red_rate_pct,
        "promoted_count": promoted_cnt,
        "promote_rate_pct": promote_rate_pct,
    }


def main() -> None:
    codes = fetch_all_ashare_codes_sina()
    if len(codes) < 3000:
        raise RuntimeError(f"获取股票列表数量异常 ({len(codes)})，终止回填")

    # daily_acc[date] = [up, down, flat, non_st_lu, non_st_ld, b0, b1, b2, b3, b4, b5, b6]
    daily_acc: Dict[str, List[int]] = {}
    # daily_zt[date] = [{"code": ..., "name": ..., "streak": ...}, ...]
    daily_zt: Dict[str, List[Dict[str, Any]]] = {}
    # daily_stocks[date][code] = {"chg_pct": ..., "streak": ...}
    daily_stocks: Dict[str, Dict[str, Dict[str, Any]]] = {}

    ok_stocks = 0
    done_cnt = 0

    with ThreadPoolExecutor(max_workers=28) as pool:
        futures = [pool.submit(fetch_single_kline_tencent, c, n, 24) for c, n in codes]
        for fut in as_completed(futures):
            code, name, bars = fut.result()
            done_cnt += 1
            if bars:
                ok_stocks += 1
            if done_cnt % 1000 == 0:
                print(f"[PROGRESS] 已扫描 {done_cnt}/{len(codes)} 只（成功 {ok_stocks} 只）...")

            is_st = ("ST" in name.upper()) or ("退" in name)
            streak = 0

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

                is_lu = _is_limit_up(code, is_st, close_p, prev_c)
                is_ld = _is_limit_down(code, is_st, close_p, prev_c)

                if is_lu:
                    acc[3] += 1
                    streak += 1
                    daily_zt.setdefault(d_str, []).append({
                        "code": code,
                        "name": name,
                        "streak": streak,
                    })
                else:
                    streak = 0
                    if is_ld:
                        acc[4] += 1

                daily_stocks.setdefault(d_str, {})[code] = {
                    "chg_pct": chg_pct,
                    "streak": streak,
                }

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

    print(f"[SUMMARY] 腾讯K线成功拉取 {ok_stocks}/{len(codes)} 只，聚合得到 {len(daily_acc)} 个日期")
    if ok_stocks < 3000:
        raise RuntimeError(f"腾讯K线有效股票数过低 ({ok_stocks})，未覆盖历史文件")

    existing = load_json_safe(HIST_FILE, [])
    hist_map: Dict[str, Dict[str, Any]] = {}
    if isinstance(existing, list):
        for item in existing:
            if isinstance(item, dict) and item.get("date"):
                hist_map[str(item["date"])] = item

    sorted_dates = sorted(daily_acc.keys())
    prev_date_str: Optional[str] = None
    updated_days = 0

    for d_str in sorted_dates:
        acc = daily_acc[d_str]
        total = acc[0] + acc[1] + acc[2]
        if total < 4500:
            continue

        old_rec = hist_map.get(d_str, {})
        up_ratio = round(acc[0] / total * 100.0, 1)
        lu_val = acc[3]
        ld_val = acc[4]
        tag = old_rec.get("tag") if (d_str >= "2026-12-09" and old_rec.get("tag")) else _classify_tag(lu_val, ld_val, up_ratio)

        max_board, ladder = _build_ladder(daily_zt.get(d_str, []))
        prev_zt_list = daily_zt.get(prev_date_str, []) if prev_date_str else []
        prev_metrics = _compute_prev_zt_metrics(prev_zt_list, daily_stocks.get(d_str, {}))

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
            "max_limit_up_boards": max_board,
            "limit_up_ladder": ladder,
            **prev_metrics,
            "buckets": buckets,
        })
        hist_map[d_str] = merged
        prev_date_str = d_str
        updated_days += 1
        print(f"[OK] {d_str} ({tag}): 涨 {acc[0]} / 平 {acc[2]} / 跌 {acc[1]} | 最高板 {max_board} | 梯队 {len(ladder)}档")

    final_list = [hist_map[k] for k in sorted(hist_map.keys())[-30:]]
    write_json(HIST_FILE, final_list)
    print(f"[DONE] 真实全市场日线与连板梯队回填完成，共更新 {updated_days} 个交易日")


if __name__ == "__main__":
    main()
