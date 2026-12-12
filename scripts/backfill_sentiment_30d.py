#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全市场A股近30个交易日真实情绪、连板梯队、昨涨停接力与7档涨跌分布回填脚本
（全市场沪深京无遗漏列表 + 腾讯不复权日K + 最新交易日批量快照校准）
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
    """通过新浪财经接口无遗漏获取全市场沪深京A股代码与名称（带单页重试）"""
    codes_map: Dict[str, str] = {}
    sina_headers = {**HEADERS, "Referer": "https://vip.stock.finance.sina.com.cn/"}

    # hs_a 涵盖沪深主板/创业板/科创板，bz_a 涵盖北交所
    for node in ("hs_a", "bz_a"):
        for page in range(1, 120):
            url = (
                f"https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                f"Market_Center.getHQNodeData?page={page}&num=80&sort=symbol&asc=1&node={node}&_s_r_a=page"
            )
            rows = None
            for attempt in range(3):
                try:
                    resp = requests.get(url, headers=sina_headers, timeout=12)
                    rows = resp.json()
                    break
                except Exception as e:
                    if attempt == 2:
                        print(f"[WARN] 新浪 {node} 第{page}页重试3次仍失败: {e}")
                    time.sleep(0.35 * (attempt + 1))

            if not isinstance(rows, list) or not rows:
                break

            for r in rows:
                sym_raw = str(r.get("symbol") or "").lower()
                c = "".join(ch for ch in str(r.get("code") or "") if ch.isdigit()).zfill(6)
                n = str(r.get("name") or c).strip()
                if len(c) == 6:
                    # 排除 B 股（900xxx / 200xxx）
                    if sym_raw.startswith(("sh900", "sz200")) or c.startswith(("900", "200")):
                        continue
                    codes_map[c] = n

            if len(rows) < 80:
                break
            time.sleep(0.03)

    res = sorted(codes_map.items())
    print(f"[INFO] 新浪全市场沪深京A股列表获取完成: {len(res)} 只")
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


def _limit_prices(code: str, prev_c: float) -> Tuple[float, float]:
    ratio = _limit_ratio(code)
    lu_p = round(prev_c * (1.0 + ratio) + 1e-6, 2)
    ld_p = round(prev_c * (1.0 - ratio) + 1e-6, 2)
    return lu_p, ld_p


def _is_limit_up(code: str, is_st: bool, close_p: float, prev_c: float) -> bool:
    if is_st or prev_c <= 0 or close_p <= 0:
        return False
    lu_p, _ = _limit_prices(code, prev_c)
    return close_p >= lu_p - 0.005


def _is_limit_down(code: str, is_st: bool, close_p: float, prev_c: float) -> bool:
    if is_st or prev_c <= 0 or close_p <= 0:
        return False
    _, ld_p = _limit_prices(code, prev_c)
    return close_p <= ld_p + 0.005


def fetch_single_kline_tencent(
    code: str, name: str, days: int = 25
) -> Tuple[str, str, List[Tuple[str, float, float, float, float, float, float]]]:
    """
    通过腾讯不复权日K接口拉取单只股票近 days 日行情：
    返回 (日期, 开盘价, 收盘价, 最高价, 最低价, 涨跌幅%, 昨收价)
    """
    sym = _to_tencent_sym(code)
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{days}"
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=8)
            payload = resp.json()
            stock_node = (payload.get("data") or {}).get(sym) or {}
            klines = stock_node.get("day") or stock_node.get("qfqday") or []
            bars: List[Tuple[str, float, float, float, float, float, float]] = []
            prev_c = 0.0
            for row in klines:
                if not isinstance(row, list) or len(row) < 6:
                    continue
                d_str = str(row[0])[:10]
                open_p = float(row[1] or 0.0)
                close_p = float(row[2] or 0.0)
                high_p = float(row[3] or close_p)
                low_p = float(row[4] or close_p)
                vol = float(row[5] or 0.0)
                if close_p > 0 and vol > 0 and prev_c > 0:
                    chg_pct = round((close_p - prev_c) / prev_c * 100.0, 2)
                    bars.append((d_str, open_p, close_p, high_p, low_p, chg_pct, prev_c))
                if close_p > 0:
                    prev_c = close_p
            return code, name, bars
        except Exception:
            time.sleep(0.2 * (attempt + 1))
    return code, name, []


def fetch_latest_spot_tencent(codes: List[Tuple[str, str]]) -> Tuple[Optional[str], Dict[str, Dict[str, Any]]]:
    """
    使用腾讯批量快照接口拉取全市场最新一个交易日的精确收盘快照（100%覆盖沪深京）
    返回 (交易日期 YYYY-MM-DD, {code: {name, open, close, high, low, prev_close, chg_pct, amount_yi}})
    """
    name_map = dict(codes)
    syms = [_to_tencent_sym(c) for c, _ in codes]
    chunks = [syms[i : i + 80] for i in range(0, len(syms), 80)]
    spot_map: Dict[str, Dict[str, Any]] = {}
    date_votes: Dict[str, int] = {}

    def _pull_chunk(chunk: List[str]) -> List[Tuple[str, str, Dict[str, Any]]]:
        url = f"https://qt.gtimg.cn/q={','.join(chunk)}"
        out: List[Tuple[str, str, Dict[str, Any]]] = []
        for attempt in range(3):
            try:
                resp = requests.get(url, headers=HEADERS, timeout=10)
                text = resp.content.decode("gbk", errors="ignore")
                for line in text.strip().splitlines():
                    if '="' not in line:
                        continue
                    parts = line.split('="', 1)[1].rstrip('";').split("~")
                    if len(parts) < 38:
                        continue
                    code = str(parts[2]).zfill(6)
                    price = float(parts[3] or 0.0)
                    prev_c = float(parts[4] or 0.0)
                    open_p = float(parts[5] or 0.0)
                    vol = float(parts[6] or 0.0)
                    ts_raw = str(parts[30] or "")
                    chg_pct = float(parts[32] or 0.0)
                    high_p = float(parts[33] or price)
                    low_p = float(parts[34] or price)
                    amt_wan = float(parts[37] or 0.0)
                    if price <= 0 or prev_c <= 0 or vol <= 0:
                        continue
                    d_str = ""
                    if len(ts_raw) >= 8 and ts_raw[:8].isdigit():
                        d_str = f"{ts_raw[:4]}-{ts_raw[4:6]}-{ts_raw[6:8]}"
                    out.append((
                        code,
                        d_str,
                        {
                            "name": name_map.get(code) or str(parts[1] or code).strip(),
                            "open": open_p,
                            "close": price,
                            "high": high_p,
                            "low": low_p,
                            "prev_close": prev_c,
                            "chg_pct": round(chg_pct, 2),
                            "amount_yi": amt_wan / 10000.0,
                        },
                    ))
                return out
            except Exception:
                time.sleep(0.2 * (attempt + 1))
        return out

    with ThreadPoolExecutor(max_workers=16) as pool:
        for batch in pool.map(_pull_chunk, chunks):
            for code, d_str, item in batch:
                spot_map[code] = item
                if d_str:
                    date_votes[d_str] = date_votes.get(d_str, 0) + 1

    latest_date = max(date_votes.items(), key=lambda x: x[1])[0] if date_votes else None
    print(f"[INFO] 腾讯最新快照获取完成: 日期={latest_date}, 有效在市股票={len(spot_map)} 只")
    return latest_date, spot_map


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
    """计算昨日非 ST 涨停股在今日的表现（含早盘开盘均幅与连板晋级率）"""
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
    open_chgs = [
        float(cur["open_chg_pct"])
        for _, cur in matched
        if cur.get("open_chg_pct") is not None
    ]
    zr_open_avg_pct = round(sum(open_chgs) / len(open_chgs), 2) if open_chgs else None
    red_cnt = sum(1 for _, cur in matched if float(cur["chg_pct"]) > 0)
    zr_red_rate_pct = round(red_cnt / n * 100.0, 1)
    promoted_cnt = sum(1 for _, cur in matched if int(cur.get("streak") or 0) >= 2)
    promote_rate_pct = round(promoted_cnt / n * 100.0, 1)

    return {
        "zr_avg_pct": zr_avg_pct,
        "zr_open_avg_pct": zr_open_avg_pct,
        "zr_sample_count": n,
        "zr_red_rate_pct": zr_red_rate_pct,
        "promoted_count": promoted_cnt,
        "promote_rate_pct": promote_rate_pct,
    }


def main() -> None:
    codes = fetch_all_ashare_codes_sina()
    if len(codes) < 3000:
        raise RuntimeError(f"获取股票列表数量异常 ({len(codes)})，终止回填")

    # 1) 拉取腾讯最新一个交易日的全市场批量快照，校准完整在市股票池
    spot_date, spot_map = fetch_latest_spot_tencent(codes)
    if spot_map:
        merged_codes = dict(codes)
        for c, item in spot_map.items():
            merged_codes[c] = item["name"]
        codes = sorted(merged_codes.items())

    # daily_acc[date] = [up, down, flat, non_st_lu, non_st_ld, b0..b6, one_word_up, one_word_dn, broken_lu]
    daily_acc: Dict[str, List[int]] = {}
    daily_turnover: Dict[str, float] = {}
    daily_zt: Dict[str, List[Dict[str, Any]]] = {}
    daily_stocks: Dict[str, Dict[str, Dict[str, Any]]] = {}

    ok_stocks = 0
    done_cnt = 0

    with ThreadPoolExecutor(max_workers=28) as pool:
        futures = [pool.submit(fetch_single_kline_tencent, c, n, 25) for c, n in codes]
        for fut in as_completed(futures):
            code, name, bars = fut.result()
            done_cnt += 1
            if bars:
                ok_stocks += 1
            if done_cnt % 1000 == 0:
                print(f"[PROGRESS] 已扫描 {done_cnt}/{len(codes)} 只（成功 {ok_stocks} 只）...")

            # 如果最新快照有当日数据且日K尚未同步到最新日期，则补入最后一条
            if spot_date and code in spot_map:
                sp = spot_map[code]
                if not bars or bars[-1][0] < spot_date:
                    bars.append((
                        spot_date,
                        sp["open"],
                        sp["close"],
                        sp["high"],
                        sp["low"],
                        sp["chg_pct"],
                        sp["prev_close"],
                    ))
                elif bars[-1][0] == spot_date:
                    bars[-1] = (
                        spot_date,
                        sp["open"],
                        sp["close"],
                        sp["high"],
                        sp["low"],
                        sp["chg_pct"],
                        sp["prev_close"],
                    )

            is_st = ("ST" in name.upper()) or ("退" in name)
            streak = 0

            for d_str, open_p, close_p, high_p, low_p, chg_pct, prev_c in bars:
                acc = daily_acc.get(d_str)
                if acc is None:
                    acc = [0] * 15
                    daily_acc[d_str] = acc

                if chg_pct > 0:
                    acc[0] += 1
                elif chg_pct < 0:
                    acc[1] += 1
                else:
                    acc[2] += 1

                lu_p, ld_p = _limit_prices(code, prev_c)
                is_lu = _is_limit_up(code, is_st, close_p, prev_c)
                is_ld = _is_limit_down(code, is_st, close_p, prev_c)

                if is_lu:
                    acc[3] += 1
                    if low_p >= lu_p - 0.005:
                        acc[12] += 1  # 一字涨停
                    streak += 1
                    daily_zt.setdefault(d_str, []).append({
                        "code": code,
                        "name": name,
                        "streak": streak,
                    })
                else:
                    streak = 0
                    if not is_st and prev_c > 0 and high_p >= lu_p - 0.005:
                        acc[14] += 1  # 曾触涨停但收盘炸板
                    if is_ld:
                        acc[4] += 1
                        if high_p <= ld_p + 0.005:
                            acc[13] += 1  # 一字跌停

                open_chg_pct = round((open_p - prev_c) / prev_c * 100.0, 2) if (open_p > 0 and prev_c > 0) else None
                daily_stocks.setdefault(d_str, {})[code] = {
                    "chg_pct": chg_pct,
                    "open_chg_pct": open_chg_pct,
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

                if d_str == spot_date and code in spot_map:
                    daily_turnover[d_str] = daily_turnover.get(d_str, 0.0) + float(spot_map[code]["amount_yi"])

    print(f"[SUMMARY] 全市场有效拉取 {ok_stocks}/{len(codes)} 只，聚合得到 {len(daily_acc)} 个日期")
    if ok_stocks < 3000:
        raise RuntimeError(f"有效股票数过低 ({ok_stocks})，未覆盖历史文件")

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
        broken_val = acc[14]
        seal_rate = round(lu_val / (lu_val + broken_val) * 100.0, 1) if (lu_val + broken_val) > 0 else None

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

        turnover_val = round(daily_turnover[d_str]) if d_str in daily_turnover else old_rec.get("turnover_yi")

        merged = dict(old_rec)
        merged.update({
            "date": d_str,
            "mmdd": d_str[5:],
            "tag": tag,
            "lu": lu_val,
            "ld": ld_val,
            "one_word_up": acc[12],
            "one_word_dn": acc[13],
            "broken_limit_count": broken_val,
            "seal_rate_pct": seal_rate,
            "turnover_yi": turnover_val,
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
        print(
            f"[OK] {d_str} ({tag}): 涨 {acc[0]} / 平 {acc[2]} / 跌 {acc[1]} | "
            f"一字 {acc[12]}/{acc[13]} | 最高板 {max_board} | 昨涨停早盘 {prev_metrics['zr_open_avg_pct']}"
        )

    final_list = [hist_map[k] for k in sorted(hist_map.keys())[-30:]]
    write_json(HIST_FILE, final_list)
    print(f"[DONE] 全市场真实数据与连板梯队回填完成，共更新 {updated_days} 个交易日")


if __name__ == "__main__":
    main()
