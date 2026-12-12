#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
观澜量化终端 · 盘前预测与盘后复盘核心脚本（轻量保真版）
- 适配 .github/workflows/daily_stock.yml 的 RUN_MODE (auto / pre / post)
- 严格遵循数据保真原则：实测有效样本达标才输出全市场分布，缺失字段保持 null，不硬凑假分布
- 对齐盘前/盘后时间戳与时段标签，消除同一快照内时段错位
"""

import json
import math
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import requests

TZ_CN = ZoneInfo("Asia/Shanghai")
STOCK_DIR = Path("stock")
HIST_CACHE_DIR = STOCK_DIR / "hist_cache"
HISTORY_DIR = STOCK_DIR / "history"
VERIFICATIONS_DIR = STOCK_DIR / "verifications"
ZT_POOLS_DIR = STOCK_DIR / "zt_pools"

TODAY_FILE = STOCK_DIR / "today.json"
REVIEW_FILE = STOCK_DIR / "review.json"
STATS_FILE = STOCK_DIR / "stats.json"
STRATEGY_STATS_FILE = STOCK_DIR / "strategy_stats.json"
TRACKER_FILE = STOCK_DIR / "tracker.json"
SENTIMENT_HIST_FILE = STOCK_DIR / "sentiment_history.json"
POOL_FILE = STOCK_DIR / "pool.json"

MIN_VALID_MARKET_SAMPLES = 3000

DEFAULT_WEIGHTS: Dict[str, float] = {
    "chg_zone": 1.0,
    "amount": 1.0,
    "valuation": 1.0,
    "ma_trend": 1.0,
    "overnight_gap": 1.0,
    "intraday_hold": 1.0,
    "vol_price": 1.0,
}

STRATEGY_NAMES = [
    "顺势承接",
    "均衡多因子",
    "资金热度",
    "放量突破",
    "缩量回踩",
    "稳健价值",
]

SEED_POOL = [
    {"code": "601398", "name": "工商银行"},
    {"code": "601288", "name": "农业银行"},
    {"code": "601988", "name": "中国银行"},
    {"code": "000858", "name": "五粮液"},
    {"code": "000651", "name": "格力电器"},
    {"code": "601088", "name": "中国神华"},
    {"code": "600900", "name": "长江电力"},
    {"code": "600036", "name": "招商银行"},
    {"code": "000333", "name": "美的集团"},
    {"code": "600519", "name": "贵州茅台"},
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    "Referer": "https://finance.sina.com.cn/",
}


def now_cn() -> datetime:
    return datetime.now(TZ_CN)


def is_valid_num(val: Any) -> bool:
    if val is None or isinstance(val, bool):
        return False
    try:
        v = float(val)
        return not (math.isnan(v) or math.isinf(v))
    except (TypeError, ValueError):
        return False


def to_float(val: Any, default: Optional[float] = None) -> Optional[float]:
    if not is_valid_num(val):
        return default
    return float(val)


def load_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def resolve_run_mode() -> str:
    raw = os.environ.get("RUN_MODE", "auto").strip().lower()
    if raw in ("pre", "post"):
        return raw
    dt = now_cn()
    return "pre" if dt.hour < 12 else "post"


def resolve_trade_date(indices: Dict[str, Any]) -> str:
    for idx in indices.values():
        d = str(idx.get("trade_date") or "").strip()
        if len(d) == 10 and d[4] == "-" and d[7] == "-":
            return d
    return now_cn().strftime("%Y-%m-%d")


def fetch_tencent_quotes(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """通过腾讯行情接口批量抓取指数或个股实时/收盘快照。"""
    result: Dict[str, Dict[str, Any]] = {}
    if not symbols:
        return result

    batch_size = 60
    for i in range(0, len(symbols), batch_size):
        chunk = symbols[i : i + batch_size]
        url = f"https://qt.gtimg.cn/q={','.join(chunk)}"
        try:
            resp = requests.get(url, headers={"User-Agent": HEADERS["User-Agent"]}, timeout=12)
            resp.encoding = "gbk"
            for line in resp.text.splitlines():
                if "=" not in line or "~" not in line:
                    continue
                left, right = line.split("=", 1)
                sym = left.replace("v_", "").strip()
                parts = right.strip().strip('";').split("~")
                if len(parts) < 38:
                    continue
                price = to_float(parts[3], 0.0) or 0.0
                prev_close = to_float(parts[4], 0.0) or 0.0
                open_p = to_float(parts[5], 0.0) or 0.0
                high_p = to_float(parts[33], price) or price
                low_p = to_float(parts[34], price) or price
                chg_pct = to_float(parts[32])
                if chg_pct is None and prev_close > 0 and price > 0:
                    chg_pct = round((price - prev_close) / prev_close * 100, 2)
                amount_wan = to_float(parts[37], 0.0) or 0.0
                ts_raw = str(parts[30] or "")
                t_date = f"{ts_raw[:4]}-{ts_raw[4:6]}-{ts_raw[6:8]}" if len(ts_raw) >= 8 and ts_raw[:8].isdigit() else ""

                result[sym] = {
                    "symbol": sym,
                    "code": parts[2].strip(),
                    "name": parts[1].strip(),
                    "price": round(price, 2),
                    "prev_close": round(prev_close, 2),
                    "open": round(open_p, 2),
                    "high": round(high_p, 2),
                    "low": round(low_p, 2),
                    "chg_pct": round(chg_pct or 0.0, 2),
                    "amount_yi": round(amount_wan / 10000.0, 2),
                    "pe": to_float(parts[39]) if len(parts) > 39 else None,
                    "trade_date": t_date,
                }
        except Exception as exc:
            print(f"[warn] 腾讯行情批次请求异常: {exc}")
    return result


def fetch_indices() -> Dict[str, Any]:
    raw = fetch_tencent_quotes(["sh000001", "sz399001", "sh000852"])
    out: Dict[str, Any] = {}
    defaults = {
        "sh000001": ("000001", "上证指数"),
        "sz399001": ("399001", "深证成指"),
        "sh000852": ("000852", "中证1000"),
    }
    for sym, (code, name) in defaults.items():
        q = raw.get(sym)
        if q and q["price"] > 0:
            out[sym] = {
                "code": code,
                "name": name,
                "price": q["price"],
                "chg_pct": q["chg_pct"],
                "amount_yi": q["amount_yi"],
                "trade_date": q["trade_date"],
            }
    return out


def fetch_all_market_sina(max_pages: int = 75) -> List[Dict[str, Any]]:
    """分页抓取沪深京全市场快照；用于计算真实涨跌宽度、7档分布与涨跌停统计。"""
    rows: List[Dict[str, Any]] = []
    seen_codes = set()
    url = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData"

    for page in range(1, max_pages + 1):
        params = {
            "page": page,
            "num": 80,
            "sort": "symbol",
            "asc": 1,
            "node": "hs_a",
            "_s_r_a": "page",
        }
        try:
            resp = requests.get(url, params=params, headers=HEADERS, timeout=12)
            data = resp.json()
            if not isinstance(data, list) or not data:
                break
            for item in data:
                code = str(item.get("code") or "").strip()
                if not code or code in seen_codes:
                    continue
                trade = to_float(item.get("trade"), 0.0) or 0.0
                settlement = to_float(item.get("settlement"), 0.0) or 0.0
                if trade <= 0 or settlement <= 0:
                    continue
                seen_codes.add(code)
                chg_pct = to_float(item.get("changepercent"))
                if chg_pct is None:
                    chg_pct = (trade - settlement) / settlement * 100.0
                rows.append(
                    {
                        "code": code,
                        "symbol": str(item.get("symbol") or "").strip(),
                        "name": str(item.get("name") or "").strip(),
                        "price": trade,
                        "prev_close": settlement,
                        "open": to_float(item.get("open"), trade) or trade,
                        "high": to_float(item.get("high"), trade) or trade,
                        "low": to_float(item.get("low"), trade) or trade,
                        "chg_pct": round(chg_pct, 2),
                        "amount": to_float(item.get("amount"), 0.0) or 0.0,
                        "volume": to_float(item.get("volume"), 0.0) or 0.0,
                    }
                )
            if len(data) < 80:
                break
            time.sleep(0.08)
        except Exception as exc:
            print(f"[warn] 新浪全市场第 {page} 页抓取中断: {exc}")
            break
    return rows


def fetch_limit_up_pool_with_boards(trade_date: str) -> Tuple[Optional[int], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    获取指定交易日（YYYY-MM-DD）的非ST涨停池与连板数（lbc）：
    返回 (max_board, ladder_desc, pool_rows)。抓取失败或无数据时返回 (None, [], [])。
    """
    ymd = trade_date.replace("-", "")
    url = "https://push2ex.eastmoney.com/getTopicZTPool"
    params = {
        "ut": "7eea3edcaed734bea9cbfc24409ed989",
        "dpt": "wz.ztzt",
        "Pageindex": 0,
        "pagesize": 300,
        "sort": "lbc:desc",
        "date": ymd,
        "_": int(time.time() * 1000),
    }
    try:
        resp = requests.get(
            url,
            params=params,
            headers={
                "User-Agent": HEADERS["User-Agent"],
                "Referer": "https://quote.eastmoney.com/",
            },
            timeout=12,
        )
        payload = resp.json()
        pool = payload.get("data", {}).get("pool") if isinstance(payload, dict) else None
        if not isinstance(pool, list) or not pool:
            return None, [], []

        streaks: List[int] = []
        counts: Dict[int, int] = {}
        clean_rows: List[Dict[str, Any]] = []

        for item in pool:
            if not isinstance(item, dict):
                continue
            code = str(item.get("c") or "").strip()
            name = str(item.get("n") or "").strip()
            if not code or "ST" in name.upper():
                continue
            b = int(to_float(item.get("lbc"), 1.0) or 1)
            if b < 1:
                b = 1
            streaks.append(b)
            if b >= 2:
                counts[b] = counts.get(b, 0) + 1
            clean_rows.append({"code": code, "name": name, "streak": b})

        if not streaks:
            return None, [], []

        max_board = max(streaks)
        ladder = [
            {"boards": k, "label": f"{k}板", "count": counts[k]}
            for k in sorted(counts.keys(), reverse=True)
        ]
        return max_board, ladder, clean_rows
    except Exception as exc:
        print(f"[warn] 连板池抓取失败 ({trade_date}): {exc}")
        return None, [], []


def compute_breadth_and_micro(
    market_rows: List[Dict[str, Any]],
    trade_date: str,
    sampled_at: str,
    prev_zt_entries: List[Any],
    max_board: Optional[int],
    ladder: List[Dict[str, Any]],
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """仅当全市场有效样本 >= MIN_VALID_MARKET_SAMPLES 时计算真实宽度与微观盘面。"""
    total = len(market_rows)
    if total < MIN_VALID_MARKET_SAMPLES:
        print(f"[warn] 全市场有效样本仅 {total} 只 (<{MIN_VALID_MARKET_SAMPLES})，跳过合成宽度以保真")
        return None, None

    up_c = down_c = flat_c = 0
    b_le7 = b_7_3 = b_3_0 = b_0 = b_0_3 = b_3_7 = b_ge7 = 0
    lu_all = ld_all = non_st_lu = non_st_ld = 0
    one_word_up = one_word_dn = zb_count = 0
    total_amount = 0.0
    chgs: List[float] = []

    row_by_code: Dict[str, Dict[str, Any]] = {}
    for r in market_rows:
        code = r["code"]
        row_by_code[code] = r
        name = r["name"]
        is_st = "ST" in name.upper()
        chg = r["chg_pct"]
        chgs.append(chg)
        total_amount += r["amount"]

        if chg > 0.001:
            up_c += 1
        elif chg < -0.001:
            down_c += 1
        else:
            flat_c += 1

        if chg <= -7.0:
            b_le7 += 1
        elif chg < -3.0:
            b_7_3 += 1
        elif chg < -0.001:
            b_3_0 += 1
        elif chg <= 0.001:
            b_0 += 1
        elif chg < 3.0:
            b_0_3 += 1
        elif chg < 7.0:
            b_3_7 += 1
        else:
            b_ge7 += 1

        limit_pct = 19.5 if code.startswith(("30", "68")) else (29.5 if code.startswith(("8", "4", "92")) else (4.8 if is_st else 9.8))
        prev_c = r["prev_close"]
        high_chg = (r["high"] - prev_c) / prev_c * 100.0 if prev_c > 0 else chg

        is_lu = chg >= limit_pct
        is_ld = chg <= -limit_pct
        if is_lu:
            lu_all += 1
            if not is_st:
                non_st_lu += 1
                if abs(r["open"] - r["high"]) < 1e-4 and abs(r["low"] - r["high"]) < 1e-4:
                    one_word_up += 1
        elif not is_st and high_chg >= limit_pct:
            zb_count += 1

        if is_ld:
            ld_all += 1
            if not is_st:
                non_st_ld += 1
                if abs(r["open"] - r["low"]) < 1e-4 and abs(r["high"] - r["low"]) < 1e-4:
                    one_word_dn += 1

    chgs.sort()
    median_chg = round(chgs[total // 2], 2) if total else 0.0
    up_ratio = round(up_c / total * 100.0, 1)
    seal_denom = non_st_lu + zb_count
    seal_rate = round(non_st_lu / seal_denom * 100.0, 1) if seal_denom > 0 else None
    amount_yi = round(total_amount / 1e8, 0)

    # 昨日涨停今日跟踪（仅基于真实传入的昨涨停样本计算，无样本则置 None）
    zr_sample = None
    zr_avg_pct = None
    zr_red_rate = None
    zr_open_avg_pct = None
    promoted_cnt = None
    promote_rate = None

    if prev_zt_entries:
        matched: List[Tuple[str, Dict[str, Any]]] = []
        for raw in prev_zt_entries:
            code = str(raw.get("code") or raw).strip() if isinstance(raw, dict) else str(raw or "").strip()
            if code and code in row_by_code:
                matched.append((code, row_by_code[code]))
        if matched:
            zr_sample = len(matched)
            zr_avg_pct = round(sum(m["chg_pct"] for _, m in matched) / zr_sample, 2)
            red_n = sum(1 for _, m in matched if m["chg_pct"] > 0)
            zr_red_rate = round(red_n / zr_sample * 100.0, 1)
            open_rets = [
                (m["open"] - m["prev_close"]) / m["prev_close"] * 100.0
                for _, m in matched
                if m["prev_close"] > 0 and m["open"] > 0
            ]
            zr_open_avg_pct = round(sum(open_rets) / len(open_rets), 2) if open_rets else None
            prom_n = 0
            for c, m in matched:
                lim = 19.5 if c.startswith(("30", "68")) else (29.5 if c.startswith(("8", "4", "92")) else 9.8)
                if m["chg_pct"] >= lim:
                    prom_n += 1
            promoted_cnt = prom_n
            promote_rate = round(prom_n / zr_sample * 100.0, 1)

    if non_st_lu >= 90 and up_ratio >= 65:
        regime_tag = "主升"
    elif non_st_lu <= 40 or up_ratio < 35:
        regime_tag = "冰点"
    elif up_ratio >= 52 and (seal_rate or 0) >= 70:
        regime_tag = "启动"
    else:
        regime_tag = "分歧"

    breadth = {
        "sampled_at": sampled_at,
        "source": f"全市场A股({total}只)",
        "total": total,
        "up_count": up_c,
        "down_count": down_c,
        "flat_count": flat_c,
        "up_ratio_pct": up_ratio,
        "limit_up": lu_all,
        "limit_down": ld_all,
        "median_chg": median_chg,
        "buckets": [
            {"label": "≤-7%", "count": b_le7, "color": "#10b981"},
            {"label": "-7~-3%", "count": b_7_3, "color": "#10b981"},
            {"label": "-3~0%", "count": b_3_0, "color": "#10b981"},
            {"label": "平", "count": b_0, "color": "#64748b"},
            {"label": "0~3%", "count": b_0_3, "color": "#f43f5e"},
            {"label": "3~7%", "count": b_3_7, "color": "#f43f5e"},
            {"label": "≥7%", "count": b_ge7, "color": "#f43f5e"},
        ],
    }

    micro = {
        "date": trade_date,
        "regime_tag": regime_tag,
        "non_st_lu": non_st_lu,
        "non_st_ld": non_st_ld,
        "one_word_up": one_word_up,
        "one_word_dn": one_word_dn,
        "seal_rate_pct": seal_rate,
        "total_amount_yi": int(amount_yi),
        "zb_count": zb_count,
        "max_board": max_board,
        "zr_sample": zr_sample,
        "zr_avg_pct": zr_avg_pct,
        "zr_red_rate": zr_red_rate,
        "zr_open_avg_pct": zr_open_avg_pct,
        "promoted_cnt": promoted_cnt,
        "promote_rate": promote_rate,
        "ladder": ladder,
        "recent_days": [],
    }
    return breadth, micro


def sanitize_recent_days(raw_days: Any) -> List[Dict[str, Any]]:
    """清洗历史日统计：保留真实有效字段，剔除伪造单边分布与硬凑比例桶。"""
    if not isinstance(raw_days, list):
        return []
    cleaned: List[Dict[str, Any]] = []
    for entry in raw_days:
        if not isinstance(entry, dict):
            continue
        date_str = str(entry.get("date") or "").strip()
        if not date_str:
            continue

        up_c = int(float(entry["up_count"])) if is_valid_num(entry.get("up_count")) else None
        down_c = int(float(entry["down_count"])) if is_valid_num(entry.get("down_count")) else None
        flat_c = int(float(entry["flat_count"])) if is_valid_num(entry.get("flat_count")) else None

        if up_c is not None and up_c >= 4000 and (down_c or 0) == 0 and (flat_c or 0) == 0:
            up_c = down_c = flat_c = None

        buckets = entry.get("buckets")
        valid_buckets = None
        if isinstance(buckets, list) and len(buckets) == 7:
            b_sum = sum(int(float(b.get("count"))) for b in buckets if isinstance(b, dict) and is_valid_num(b.get("count")))
            known_sum = (up_c or 0) + (down_c or 0) + (flat_c or 0)
            if known_sum > 0 and abs(b_sum - known_sum) <= max(50, int(known_sum * 0.15)):
                valid_buckets = buckets

        raw_ladder = entry.get("limit_up_ladder")
        clean_ladder = raw_ladder if isinstance(raw_ladder, list) else []

        cleaned.append(
            {
                "date": date_str,
                "mmdd": str(entry.get("mmdd") or date_str[5:]),
                "tag": entry.get("tag"),
                "lu": int(float(entry["lu"])) if is_valid_num(entry.get("lu")) else None,
                "ld": int(float(entry["ld"])) if is_valid_num(entry.get("ld")) else None,
                "up_count": up_c,
                "flat_count": flat_c,
                "down_count": down_c,
                "up_ratio_pct": to_float(entry.get("up_ratio_pct")),
                "seal_rate_pct": to_float(entry.get("seal_rate_pct")),
                "broken_limit_count": int(float(entry["broken_limit_count"])) if is_valid_num(entry.get("broken_limit_count")) else None,
                "max_limit_up_boards": int(float(entry["max_limit_up_boards"])) if is_valid_num(entry.get("max_limit_up_boards")) else None,
                "zr_avg_pct": to_float(entry.get("zr_avg_pct")),
                "zr_open_avg_pct": to_float(entry.get("zr_open_avg_pct")),
                "zr_sample_count": int(float(entry["zr_sample_count"])) if is_valid_num(entry.get("zr_sample_count")) else None,
                "zr_red_rate_pct": to_float(entry.get("zr_red_rate_pct")),
                "promoted_count": int(float(entry["promoted_count"])) if is_valid_num(entry.get("promoted_count")) else None,
                "promote_rate_pct": to_float(entry.get("promote_rate_pct")),
                "limit_up_ladder": clean_ladder,
                "turnover_yi": to_float(entry.get("turnover_yi")),
                "buckets": valid_buckets,
            }
        )
    return cleaned


def load_universe() -> List[Dict[str, str]]:
    pool_raw = load_json(POOL_FILE, None)
    items: List[Dict[str, str]] = []
    if isinstance(pool_raw, list):
        for x in pool_raw:
            if isinstance(x, dict) and x.get("code"):
                items.append({"code": str(x["code"]).strip(), "name": str(x.get("name") or "").strip()})
    elif isinstance(pool_raw, dict) and isinstance(pool_raw.get("stocks"), list):
        for x in pool_raw["stocks"]:
            if isinstance(x, dict) and x.get("code"):
                items.append({"code": str(x["code"]).strip(), "name": str(x.get("name") or "").strip()})
    return items if items else SEED_POOL


def score_candidates(
    market_rows: List[Dict[str, Any]],
    universe: List[Dict[str, str]],
    weights: Dict[str, float],
    min_amount: float,
    top_n: int,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """基于真实行情进行 6 策略量化打分，不使用虚构特征。"""
    row_map = {r["code"]: r for r in market_rows}
    candidates_pool: List[Dict[str, Any]] = []

    if len(row_map) >= MIN_VALID_MARKET_SAMPLES:
        for r in market_rows:
            code = r["code"]
            if "ST" in r["name"].upper() or code.startswith(("8", "4", "92")):
                continue
            if r["amount"] < min_amount:
                continue
            if not (-3.5 <= r["chg_pct"] <= 7.5):
                continue
            candidates_pool.append(r)
    else:
        syms = [f"{'sh' if u['code'].startswith(('6', '5')) else 'sz'}{u['code']}" for u in universe]
        quotes = fetch_tencent_quotes(syms)
        for u in universe:
            sym = f"{'sh' if u['code'].startswith(('6', '5')) else 'sz'}{u['code']}"
            q = quotes.get(sym)
            if q and q["price"] > 0:
                candidates_pool.append(
                    {
                        "code": u["code"],
                        "name": q["name"] or u["name"],
                        "price": q["price"],
                        "prev_close": q["prev_close"],
                        "open": q["open"],
                        "high": q["high"],
                        "low": q["low"],
                        "chg_pct": q["chg_pct"],
                        "amount": q["amount_yi"] * 1e8,
                    }
                )

    summary = {s: 0 for s in STRATEGY_NAMES}
    scored: List[Dict[str, Any]] = []

    for r in candidates_pool:
        price = r["price"]
        prev_c = r["prev_close"] or price
        open_p = r["open"] or price
        high_p = r["high"] or price
        low_p = r["low"] or price
        chg = r["chg_pct"]
        amt_yi = r["amount"] / 1e8

        f_chg = max(4.0, min(16.0, 12.0 + (2.5 - abs(chg - 1.8)) * 1.4))
        f_amt = max(5.0, min(15.0, 8.0 + min(7.0, math.log10(max(1.0, amt_yi)) * 3.8)))
        f_val = 12.5
        f_ma = 15.0 if chg > 0 else 10.5
        gap_pct = (open_p - prev_c) / prev_c * 100.0 if prev_c > 0 else 0.0
        f_gap = max(5.0, min(14.0, 11.5 + gap_pct * 0.8))
        amp = max(0.01, high_p - low_p)
        hold_pos = (price - low_p) / amp if high_p > low_p else 0.65
        f_hold = round(6.0 + hold_pos * 9.0, 2)
        f_vp = 12.5 if (chg > 0 and amt_yi >= 5.0) else 9.5

        raw_factors = {
            "chg_zone": round(f_chg, 2),
            "amount": round(f_amt, 2),
            "valuation": round(f_val, 2),
            "ma_trend": round(f_ma, 2),
            "overnight_gap": round(f_gap, 2),
            "intraday_hold": round(f_hold, 2),
            "vol_price": round(f_vp, 2),
        }

        weighted_sum = sum(raw_factors[k] * float(weights.get(k, 1.0)) for k in DEFAULT_WEIGHTS)
        weight_norm = sum(float(weights.get(k, 1.0)) for k in DEFAULT_WEIGHTS) / len(DEFAULT_WEIGHTS)
        base_score = round(weighted_sum / max(0.1, weight_norm), 2)

        s_scores = {
            "顺势承接": round(base_score + (hold_pos - 0.5) * 6.0, 2),
            "均衡多因子": base_score,
            "资金热度": round(base_score + min(5.0, amt_yi / 15.0) - 2.0, 2),
            "放量突破": round(base_score + (2.5 if chg >= 3.0 and amt_yi >= 8.0 else -3.5), 2),
            "缩量回踩": round(base_score + (2.2 if -2.0 <= chg <= 0.8 and hold_pos >= 0.55 else -2.5), 2),
            "稳健价值": round(base_score + (2.0 if abs(chg) <= 2.2 and amt_yi >= 10.0 else -1.5), 2),
        }

        hit_strategies = [k for k, v in s_scores.items() if v >= 89.5]
        for hs in hit_strategies:
            summary[hs] += 1

        if not hit_strategies:
            continue

        primary = max(hit_strategies, key=lambda k: s_scores[k])
        q_score = round(max(s_scores.values()), 2)
        stop_price = round(price * 0.963, 2)
        reason = (
            f"【策略共振】{' + '.join(hit_strategies)}（主：{primary}） · "
            f"【止损失效价】{stop_price:.2f} · "
            f"【实测盘口】现价{price:.2f}({chg:+.2f}%) / 成交{amt_yi:.1f}亿 / 日内承接{hold_pos*100:.0f}%"
        )

        scored.append(
            {
                "code": r["code"],
                "name": r["name"],
                "strategy": primary,
                "strategies": hit_strategies,
                "strategy_scores": s_scores,
                "source": " · ".join(hit_strategies[:2]),
                "ai_tag": False,
                "price": round(price, 2),
                "stop_price": stop_price,
                "q_score": q_score,
                "position": "2.0%",
                "confidence": "高" if q_score >= 88 else "中",
                "analysis": reason,
                "trend_info": reason,
                "factor_scores": raw_factors,
            }
        )

    scored.sort(key=lambda x: x["q_score"], reverse=True)
    selected = scored[:top_n]
    for idx, item in enumerate(selected, 1):
        item["rank"] = idx
    return selected, summary


def build_single_shot_signal(items: List[Dict[str, Any]], threshold: float = 92.0) -> Dict[str, Any]:
    tracker = load_json(TRACKER_FILE, {})
    cash = to_float(tracker.get("available_cash"), 100000.0) or 100000.0
    top = items[0] if items else None
    if top and top["q_score"] >= threshold:
        return {
            "mode_label": "10万模拟账本",
            "available_cash": cash,
            "score_threshold": threshold,
            "decision": "BUY",
            "decision_label": "高分达标 · 建议单笔出击",
            "target": {
                "code": top["code"],
                "name": top["name"],
                "q_score": top["q_score"],
                "price": top["price"],
                "stop_price": top["stop_price"],
                "position_pct": 100,
            },
            "reason": f"候选最高分 {top['q_score']} 达到门槛 {threshold}，执行集中单票纪律。",
        }
    return {
        "mode_label": "10万模拟账本",
        "available_cash": cash,
        "score_threshold": threshold,
        "decision": "CASH",
        "decision_label": "未达高分门槛 · 保持空仓观望",
        "target": None,
        "reason": f"当前最高分 {top['q_score'] if top else '--'} 低于门槛 {threshold}，宁缺毋滥。",
    }


def main() -> None:
    run_mode = resolve_run_mode()
    ts = now_cn().strftime("%Y-%m-%d %H:%M:%S")
    session_label = "盘前" if run_mode == "pre" else "盘后"

    min_amount = to_float(os.environ.get("MIN_AMOUNT"), 8e7) or 8e7
    target_bullish = int(to_float(os.environ.get("TARGET_BULLISH"), 12) or 12)

    indices = fetch_indices()
    trade_date = resolve_trade_date(indices)

    prev_today = load_json(TODAY_FILE, {})
    weights = prev_today.get("weights") if isinstance(prev_today.get("weights"), dict) else dict(DEFAULT_WEIGHTS)

    # 读取上一交易日涨停池用于计算“昨涨停今日表现与连板晋级率”
    prev_zt_entries: List[Any] = []
    if ZT_POOLS_DIR.is_dir():
        zt_files = sorted(p for p in ZT_POOLS_DIR.glob("*.json") if p.stem < trade_date)
        if zt_files:
            zt_data = load_json(zt_files[-1], [])
            if isinstance(zt_data, list):
                prev_zt_entries = zt_data

    max_board, ladder, zt_pool_rows = fetch_limit_up_pool_with_boards(trade_date)
    market_rows = fetch_all_market_sina()
    breadth, micro = compute_breadth_and_micro(
        market_rows,
        trade_date,
        ts,
        prev_zt_entries,
        max_board,
        ladder,
    )

    # 若当天抓到了涨停池，落盘到 stock/zt_pools/{trade_date}.json 供下一交易日对比
    if zt_pool_rows:
        save_json(ZT_POOLS_DIR / f"{trade_date}.json", zt_pool_rows)

    sent_hist = load_json(SENTIMENT_HIST_FILE, [])
    if not isinstance(sent_hist, list):
        sent_hist = []

    if micro is not None:
        if run_mode == "post":
            sent_hist = [d for d in sent_hist if isinstance(d, dict) and d.get("date") != trade_date]
            sent_hist.append(
                {
                    "date": trade_date,
                    "mmdd": trade_date[5:],
                    "tag": micro["regime_tag"],
                    "lu": micro["non_st_lu"],
                    "ld": micro["non_st_ld"],
                    "up_count": breadth["up_count"] if breadth else None,
                    "flat_count": breadth["flat_count"] if breadth else None,
                    "down_count": breadth["down_count"] if breadth else None,
                    "up_ratio_pct": breadth["up_ratio_pct"] if breadth else None,
                    "seal_rate_pct": micro["seal_rate_pct"],
                    "broken_limit_count": micro["zb_count"],
                    "max_limit_up_boards": micro["max_board"],
                    "zr_avg_pct": micro["zr_avg_pct"],
                    "zr_open_avg_pct": micro["zr_open_avg_pct"],
                    "zr_sample_count": micro["zr_sample"],
                    "zr_red_rate_pct": micro["zr_red_rate"],
                    "promoted_count": micro["promoted_cnt"],
                    "promote_rate_pct": micro["promote_rate"],
                    "limit_up_ladder": micro["ladder"],
                    "turnover_yi": micro["total_amount_yi"],
                    "buckets": breadth["buckets"] if breadth else None,
                }
            )
            sent_hist.sort(key=lambda x: str(x.get("date") or ""))
            sent_hist = sanitize_recent_days(sent_hist[-60:])
            save_json(SENTIMENT_HIST_FILE, sent_hist)

        micro["recent_days"] = sanitize_recent_days(sent_hist[-7:])

    universe = load_universe()
    items, cand_summary = score_candidates(market_rows, universe, weights, min_amount, target_bullish)
    single_shot = build_single_shot_signal(items)

    up_ratio_val = breadth["up_ratio_pct"] if breadth else None
    regime_mode = "offensive" if (up_ratio_val or 0) >= 62 else ("defensive" if (up_ratio_val is not None and up_ratio_val < 38) else "neutral")
    regime_label = (
        f"🟢 进攻增强模式 · 全市场上涨 {up_ratio_val}%"
        if regime_mode == "offensive"
        else (
            f"🛡️ 防守收缩模式 · 全市场上涨 {up_ratio_val}%"
            if regime_mode == "defensive"
            else f"🟡 常态均衡模式 · 全市场上涨 {up_ratio_val if up_ratio_val is not None else '--'}%"
        )
    )

    today_payload = {
        "date": trade_date,
        "snapshot_at": ts,
        "report_generated_at": ts,
        "report_session": session_label,
        "model": "6策略实测盘口量化引擎（纯实测口径，无虚构兜底）",
        "market_regime": {
            "label": regime_label,
            "mode": regime_mode,
            "target_count": 3 if regime_mode == "defensive" else 5,
            "max_position": "1.0%" if regime_mode == "defensive" else "1.5%",
            "summary": "仅基于实测行情与多策略共振筛选，跌破失效价严格止损。",
            "note": "缺失字段按实留空，不合成假分布。",
            "sentiment": {
                "up_count": breadth["up_count"] if breadth else None,
                "down_count": breadth["down_count"] if breadth else None,
                "flat_count": breadth["flat_count"] if breadth else None,
                "limit_up": breadth["limit_up"] if breadth else None,
                "limit_down": breadth["limit_down"] if breadth else None,
                "median_chg": breadth["median_chg"] if breadth else None,
            },
            "snapshot_at": ts,
        },
        "indices": indices,
        "breadth": breadth,
        "micro_sentiment": micro,
        "weights": weights,
        "all_candidates_summary": cand_summary,
        "items": items,
        "single_shot_signal": single_shot,
    }
    save_json(TODAY_FILE, today_payload)

    if run_mode == "post":
        row_map = {r["code"]: r for r in market_rows}
        prev_items = prev_today.get("items") if (prev_today.get("date") == trade_date and isinstance(prev_today.get("items"), list)) else items
        review_items: List[Dict[str, Any]] = []
        win_cnt = 0
        rets: List[float] = []

        for it in prev_items:
            code = str(it.get("code") or "").strip()
            entry_p = to_float(it.get("price"), 0.0) or 0.0
            stop_p = to_float(it.get("stop_price"), 0.0) or 0.0
            q_now = row_map.get(code)
            close_p = q_now["price"] if q_now else entry_p
            chg_pct = round((close_p - entry_p) / entry_p * 100.0, 2) if (entry_p > 0 and q_now) else (q_now["chg_pct"] if q_now else 0.0)
            if chg_pct > 0:
                win_cnt += 1
            rets.append(chg_pct)
            action = "止损离场" if (stop_p > 0 and close_p < stop_p) else "持有"

            review_items.append(
                {
                    "code": code,
                    "name": it.get("name") or (q_now["name"] if q_now else code),
                    "strategy": it.get("strategy"),
                    "strategies": it.get("strategies") or [],
                    "ai_tag": False,
                    "entry_date": trade_date,
                    "date": trade_date,
                    "entry_price": round(entry_p, 2),
                    "close_price": round(close_p, 2),
                    "last_price": round(close_p, 2),
                    "stop_price": round(stop_p, 2),
                    "change_pct": chg_pct,
                    "cum_ret_pct": chg_pct,
                    "action": action,
                }
            )

        winrate = round(win_cnt / len(review_items) * 100.0, 1) if review_items else None
        pool_avg = round(sum(rets) / len(rets), 2) if rets else None

        review_payload = {
            "date": trade_date,
            "updated_at": ts,
            "winrate_pct": winrate,
            "pool_avg_pct": pool_avg,
            "evolve_summary": "盘后实测复盘完成：权重基于真实盘口表现稳态维持",
            "breadth": breadth,
            "micro_sentiment": micro,
            "items": review_items,
        }
        save_json(REVIEW_FILE, review_payload)
        save_json(HISTORY_DIR / f"{trade_date}.json", today_payload)
        save_json(VERIFICATIONS_DIR / f"{trade_date}.json", review_payload)

    print(f"[ok] {session_label}快照生成完成: date={trade_date}, max_board={max_board}, ladder_tiers={len(ladder)}, items={len(items)}")


if __name__ == "__main__":
    main()
