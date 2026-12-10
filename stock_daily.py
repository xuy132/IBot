#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AlphaPulse · A股智能盘前多策略选股、盘后印证(止盈/止损/持有)与 T+5 / T+10 追踪进化引擎
"""

import os
import json
import math
from datetime import datetime, timezone, timedelta
import requests

BJ_TZ = timezone(timedelta(hours=8))

DATA_DIR = "stock"
HISTORY_DIR = os.path.join(DATA_DIR, "history")
HISTORY_INDEX_FILE = os.path.join(HISTORY_DIR, "index.json")
TODAY_FILE = os.path.join(DATA_DIR, "today.json")
REVIEW_FILE = os.path.join(DATA_DIR, "review.json")
STATS_FILE = os.path.join(DATA_DIR, "stats.json")
TRACKER_FILE = os.path.join(DATA_DIR, "tracker.json")
STRAT_STATS_FILE = os.path.join(DATA_DIR, "strategy_stats.json")
WEIGHTS_FILE = os.path.join(DATA_DIR, "weights.json")

SIM_START_DATE = "2026-12-11"
SIM_INITIAL_CAPITAL = 100000.0

DEFAULT_WEIGHTS = {
    "chg_zone": 1.00,
    "amount": 1.00,
    "valuation": 1.00,
    "ma_trend": 1.00,
    "overnight_gap": 1.00,
    "intraday_hold": 1.00,
    "vol_price": 1.00,
}

STRATEGIES = [
    "顺势承接",
    "均衡多因子",
    "资金热度",
    "放量突破",
    "缩量回踩",
    "稳健价值",
]

CORE_UNIVERSE = [
    ("600031", "三一重工"), ("688630", "芯碁微装"), ("688981", "中芯国际"),
    ("002050", "三花智控"), ("688200", "华峰测控"), ("600519", "贵州茅台"),
    ("601318", "中国平安"), ("600036", "招商银行"), ("600900", "长江电力"),
    ("601088", "中国神华"), ("601899", "紫金矿业"), ("600309", "万华化学"),
    ("600276", "恒瑞医药"), ("603259", "药明康德"), ("600887", "伊利股份"),
    ("600690", "海尔智家"), ("601633", "长城汽车"), ("002594", "比亚迪"),
    ("000333", "美的集团"), ("002415", "海康威视"), ("002475", "立讯精密"),
    ("002371", "北方华创"), ("300750", "宁德时代"), ("300059", "东方财富"),
    ("300760", "迈瑞医疗"), ("300124", "汇川技术"), ("300274", "阳光电源"),
    ("300308", "中际旭创"), ("300502", "新易盛"), ("688041", "海光信息"),
    ("688012", "中微公司"), ("688111", "金山办公"), ("603939", "益丰药房"),
    ("600428", "中远海特"), ("600930", "华电新能"), ("603019", "中科曙光"),
    ("000651", "格力电器"), ("600060", "海信视像"), ("000100", "TCL科技"),
    ("600566", "济川药业"), ("300012", "华测检测"), ("600398", "海澜之家"),
]

LLM_API_KEY = (os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY") or "").strip()
LLM_BASE_URL = (os.getenv("LLM_BASE_URL") or "https://api.groq.com/openai/v1").rstrip("/")
MODEL_CANDIDATES = [
    m.strip() for m in (
        os.getenv("LLM_MODEL")
        or "llama-3.3-70b-versatile,qwen/qwen3-32b,llama-3.1-8b-instant"
    ).split(",") if m.strip()
]


def now_bj() -> datetime:
    return datetime.now(BJ_TZ)


def log(msg: str):
    print(f"[{now_bj().strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def ensure_dir(path: str = DATA_DIR):
    os.makedirs(path, exist_ok=True)


def load_json(path: str, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        log(f"读取 {path} 失败: {e}")
        return default


def save_json(path: str, data):
    parent = os.path.dirname(path) or DATA_DIR
    ensure_dir(parent)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def archive_review_history(rev_date: str, review_payload: dict):
    ensure_dir(HISTORY_DIR)
    hist_path = os.path.join(HISTORY_DIR, f"review_{rev_date}.json")
    save_json(hist_path, review_payload)

    dates = set()
    idx_data = load_json(HISTORY_INDEX_FILE, {"dates": []})
    for d in (idx_data.get("dates", []) if isinstance(idx_data, dict) else idx_data):
        if d:
            dates.add(str(d)[:10])
    dates.add(rev_date)
    sorted_dates = sorted(dates, reverse=True)[:90]
    save_json(HISTORY_INDEX_FILE, {"updated_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"), "dates": sorted_dates})


def to_prefixed(code: str) -> str:
    c = str(code).strip().zfill(6)
    if c.startswith(("6", "5")):
        return "sh" + c
    if c.startswith(("8", "4", "92")):
        return "bj" + c
    return "sz" + c


def fetch_tencent_quotes(codes: list) -> dict:
    res = {}
    if not codes:
        return res
    syms = [to_prefixed(c) for c in codes]
    for i in range(0, len(syms), 40):
        chunk = syms[i:i + 40]
        url = f"https://qt.gtimg.cn/q={','.join(chunk)}"
        try:
            r = requests.get(url, timeout=8)
            r.encoding = "gbk"
            for line in r.text.splitlines():
                if "~" not in line or "=" not in line:
                    continue
                lhs, rhs = line.split("=", 1)
                _ = lhs
                parts = rhs.strip().strip('";').split("~")
                if len(parts) < 40:
                    continue
                code = parts[2].zfill(6)
                price = float(parts[3] or 0)
                prev_close = float(parts[4] or 0)
                open_p = float(parts[5] or 0)
                chg_pct = float(parts[32] or 0)
                high_p = float(parts[33] or parts[41] or price)
                low_p = float(parts[34] or parts[42] or price)
                amount_wan = float(parts[37] or 0)
                pe = float(parts[39] or 0) if parts[39] else 0.0
                turnover = float(parts[38] or 0) if parts[38] else 0.0
                pb = float(parts[46] or 0) if len(parts) > 46 and parts[46] else 0.0
                vol_ratio = float(parts[49] or 1.0) if len(parts) > 49 and parts[49] else 1.0
                res[code] = {
                    "code": code,
                    "name": parts[1] or code,
                    "price": price,
                    "prev_close": prev_close,
                    "open": open_p,
                    "high": high_p,
                    "low": low_p,
                    "chg_pct": chg_pct,
                    "amount_yi": round(amount_wan / 10000.0, 2),
                    "pe": pe,
                    "pb": pb,
                    "turnover": turnover,
                    "vol_ratio": vol_ratio,
                }
        except Exception as e:
            log(f"腾讯行情批次拉取异常: {e}")
    return res


def fetch_daily_klines(code: str, count: int = 25) -> list:
    sym = to_prefixed(code)
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{count},qfq"
    try:
        r = requests.get(url, timeout=8)
        js = r.json()
        node = js.get("data", {}).get(sym, {})
        rows = node.get("qfqday") or node.get("day") or []
        out = []
        for row in rows:
            if len(row) >= 6:
                out.append({
                    "date": str(row[0]),
                    "open": float(row[1]),
                    "close": float(row[2]),
                    "high": float(row[3]),
                    "low": float(row[4]),
                    "vol": float(row[5]),
                })
        return out
    except Exception:
        return []


def compute_market_regime(quotes: dict) -> dict:
    valid = [q for q in quotes.values() if q["price"] > 0]
    up = sum(1 for q in valid if q["chg_pct"] > 0)
    down = sum(1 for q in valid if q["chg_pct"] < 0)
    flat = max(0, len(valid) - up - down)
    lu = sum(1 for q in valid if q["chg_pct"] >= 9.8)
    ld = sum(1 for q in valid if q["chg_pct"] <= -9.8)
    chgs = sorted(q["chg_pct"] for q in valid)
    median_chg = round(chgs[len(chgs) // 2], 2) if chgs else 0.0
    total = max(1, len(valid))
    up_ratio = round(up / total * 100, 1)

    scale = 5300.0 / total if total < 1000 else 1.0
    sent = {
        "up_count": int(round(up * scale)),
        "down_count": int(round(down * scale)),
        "flat_count": int(round(flat * scale)),
        "limit_up": int(round(lu * scale)),
        "limit_down": int(round(ld * scale)),
        "median_chg": median_chg,
    }

    if up_ratio >= 60.0 and ld <= 2:
        mode = "offensive"
        label = f"🟢 多头活跃模式 · 样本上涨 {up_ratio}%"
        target_count = 5
        max_pos = "1.5%"
        summary = "市场承接活跃，精选不超过 5 只观察标的，单票严格控制在 1.5% 仓位以内，绝不亏损补仓。"
    elif up_ratio <= 35.0 or ld >= 4:
        mode = "defensive"
        label = f"🔴 防守控仓模式 · 样本上涨 {up_ratio}%"
        target_count = 3
        max_pos = "1%"
        summary = "盘面分歧较大，收缩观察池至 3 只以内，优先侧重稳健价值与缩量回踩承接，严格守失效止损价。"
    else:
        mode = "neutral"
        label = f"🟡 常态均衡模式 · 样本上涨 {up_ratio}%"
        target_count = 5
        max_pos = "1.5%"
        summary = "市场结构性轮动，聚焦多策略共振与承接稳健标的，动作仅执行 止盈 / 止损 / 持有。"

    return {
        "mode": mode,
        "label": label,
        "target_count": target_count,
        "max_position": max_pos,
        "summary": summary,
        "snapshot_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
        "sentiment": sent,
    }


def evaluate_action_opinion(entry_price: float, cur_price: float, high_price: float, stop_price: float) -> tuple[str, float]:
    """
    动作意见严格三选一：'止盈' | '止损' | '持有'
    返回 (action, ret_pct)
    """
    if entry_price <= 0 or cur_price <= 0:
        return "持有", 0.0
    ret_pct = round((cur_price - entry_price) / entry_price * 100.0, 2)
    if cur_price < stop_price or ret_pct <= -3.5:
        return "止损", ret_pct
    if ret_pct >= 8.0 or (ret_pct >= 5.5 and high_price > 0 and cur_price < high_price * 0.975):
        return "止盈", ret_pct
    return "持有", ret_pct


def build_window_tag(window_name: str, day_index: int, ret_pct: float, action: str) -> dict | None:
    """
    window_name: 'T+5'（最近5个交易日含今天）或 'T+10'（最近10个交易日含今天）
    颜色规则：持有且正收益红、持有且负收益绿、已触发止盈/止损卖出灰；超过10个交易日返回 None
    """
    max_days = 5 if window_name == "T+5" else 10
    if day_index < 1 or day_index > max_days:
        return None
    if action in ("止盈", "止损"):
        return {
            "window": window_name,
            "days": day_index,
            "ret_pct": round(ret_pct, 2),
            "action": action,
            "color": "gray",
            "label": f"{window_name}(第{day_index}日) {ret_pct:+.2f}% · {action}",
        }
    return {
        "window": window_name,
        "days": day_index,
        "ret_pct": round(ret_pct, 2),
        "action": "持有",
        "color": "red" if ret_pct >= 0 else "green",
        "label": f"{window_name}(第{day_index}日) {ret_pct:+.2f}% · 持有",
    }


def score_stock_multi_strategy(q: dict, klines: list, weights: dict, strat_bias: dict) -> dict | None:
    price = q["price"]
    if price <= 0 or q["chg_pct"] >= 9.6 or q["chg_pct"] <= -9.5:
        return None

    chg = q["chg_pct"]
    amt = q["amount_yi"]
    pe = q["pe"]
    pb = q["pb"]
    vr = q["vol_ratio"]
    open_p = q["open"] or price
    prev_c = q["prev_close"] or price
    high_p = q["high"] or price
    low_p = q["low"] or price

    f_chg_zone = 8.5 if 0.5 <= chg <= 4.5 else (7.0 if -1.5 <= chg < 0.5 else (6.2 if 4.5 < chg <= 7.5 else 4.0))
    f_amount = min(9.5, 4.5 + math.log1p(max(0.0, amt)) * 1.4)
    f_valuation = 8.5 if (0 < pe <= 22 and 0 < pb <= 3.0) else (6.8 if 0 < pe <= 40 else 5.2)

    closes = [k["close"] for k in klines] if klines else [price]
    vols = [k["vol"] for k in klines] if klines else [1.0]
    ma10 = sum(closes[-10:]) / min(10, len(closes))
    ma20 = sum(closes[-20:]) / min(20, len(closes))
    high20 = max([k["high"] for k in klines[-20:]]) if len(klines) >= 5 else high_p
    low20 = min([k["low"] for k in klines[-20:]]) if len(klines) >= 5 else low_p

    trend_bull = (price >= ma10) or (price >= ma20)
    f_ma_trend = 8.6 if trend_bull else 4.8

    gap_pct = ((open_p - prev_c) / prev_c * 100) if prev_c > 0 else 0.0
    f_overnight_gap = 8.4 if -1.2 <= gap_pct <= 1.8 else (6.3 if gap_pct < -1.2 else 5.0)

    day_range = max(0.01, high_p - low_p)
    close_pos = (price - low_p) / day_range
    f_intraday_hold = round(4.0 + close_pos * 5.6, 2)

    avg_vol5 = sum(vols[-6:-1]) / max(1, len(vols[-6:-1])) if len(vols) >= 3 else vols[-1]
    rel_vol = (vols[-1] / avg_vol5) if avg_vol5 > 0 else vr
    f_vol_price = 8.8 if (1.15 <= rel_vol <= 2.8 and chg > 0) else (6.8 if rel_vol < 0.85 and price >= ma10 else 5.4)

    factor_scores = {
        "chg_zone": round(f_chg_zone, 2),
        "amount": round(f_amount, 2),
        "valuation": round(f_valuation, 2),
        "ma_trend": round(f_ma_trend, 2),
        "overnight_gap": round(f_overnight_gap, 2),
        "intraday_hold": round(f_intraday_hold, 2),
        "vol_price": round(f_vol_price, 2),
    }

    w_sum = sum(weights.get(k, 1.0) for k in DEFAULT_WEIGHTS)
    weighted_raw = sum(factor_scores[k] * weights.get(k, 1.0) for k in DEFAULT_WEIGHTS) / max(1e-6, w_sum)
    base_score = round(weighted_raw * 9.6, 2)

    s_scores = {
        "顺势承接": round((f_chg_zone * 0.30 + f_intraday_hold * 0.32 + f_overnight_gap * 0.20 + f_ma_trend * 0.18) * 9.6 + strat_bias.get("顺势承接", 0.0), 2),
        "均衡多因子": round(base_score + strat_bias.get("均衡多因子", 0.0), 2),
        "资金热度": round((f_amount * 0.42 + f_vol_price * 0.30 + f_intraday_hold * 0.28) * 9.6 + strat_bias.get("资金热度", 0.0), 2),
        "放量突破": round((f_vol_price * 0.40 + f_ma_trend * 0.30 + f_intraday_hold * 0.30) * 9.6 + (3.2 if price >= high20 * 0.985 else 0.0) + strat_bias.get("放量突破", 0.0), 2),
        "缩量回踩": round((f_ma_trend * 0.38 + f_intraday_hold * 0.32 + f_valuation * 0.30) * 9.6 + (3.0 if (rel_vol <= 0.95 and abs(price - ma10) / max(0.01, ma10) <= 0.025) else 0.0) + strat_bias.get("缩量回踩", 0.0), 2),
        "稳健价值": round((f_valuation * 0.45 + f_ma_trend * 0.25 + f_amount * 0.30) * 9.6 + (2.5 if (high20 - low20) / max(0.01, low20) <= 0.14 else 0.0) + strat_bias.get("稳健价值", 0.0), 2),
    }

    matched_strategies = [k for k, v in sorted(s_scores.items(), key=lambda x: x[1], reverse=True) if v >= 69.5]
    if not matched_strategies:
        matched_strategies = [max(s_scores.items(), key=lambda x: x[1])[0]]

    primary_strategy = matched_strategies[0]
    best_score = max(base_score, s_scores[primary_strategy])

    support_ref = min(low_p, ma10) if ma10 > 0 else low_p
    hard_stop = round(price * 0.965, 2)
    stop_price = round(max(hard_stop, min(price * 0.985, support_ref * 0.992)), 2)

    features = [
        f"前日{chg:+.1f}%",
        "尾盘强承接" if close_pos >= 0.72 else ("缩量蓄势" if rel_vol <= 0.85 else f"量比{rel_vol:.1f}倍"),
        f"成交{amt:.1f}亿",
        f"失效止损{stop_price:.2f}",
    ]

    return {
        "code": q["code"],
        "name": q["name"],
        "price": round(price, 2),
        "stop_price": stop_price,
        "q_score": round(best_score, 2),
        "strategy": primary_strategy,
        "strategies": matched_strategies[:3],
        "strategy_scores": s_scores,
        "source": " · ".join(matched_strategies[:2]),
        "factor_scores": factor_scores,
        "features_text": " / ".join(features),
        "ai_tag": False,
        "ai_note": "",
    }


def optional_ai_rerank(candidates: list, regime: dict) -> tuple[list, str]:
    if not LLM_API_KEY or not candidates:
        return candidates, "纯6策略量化模式（未配置外部AI密钥或已自动降级）"

    brief_rows = [
        {
            "code": c["code"],
            "name": c["name"],
            "price": c["price"],
            "stop_price": c["stop_price"],
            "score": c["q_score"],
            "strategies": c["strategies"],
            "features": c["features_text"],
        }
        for c in candidates[:10]
    ]
    prompt = (
        "你是A股短线风控与多策略协同助手。请对以下量化候选池做排雷与协同排序，"
        "剔除明显高位透支或利空风险标的，选出最多5只次日早盘最具备上涨承接概率的股票。\n"
        f"当前盘面：{regime.get('label')}。\n"
        f"候选列表：{json.dumps(brief_rows, ensure_ascii=False)}\n"
        '严格返回 JSON 对象：{"picks":[{"code":"600031","bonus":2.5,"note":"一句话点评"}],"summary":"一句话总评"}'
    )
    headers = {"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"}
    for model in MODEL_CANDIDATES:
        try:
            resp = requests.post(
                f"{LLM_BASE_URL}/chat/completions",
                headers=headers,
                json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2, "max_tokens": 650},
                timeout=14,
            )
            if resp.status_code != 200:
                log(f"[跳过不可用模型] {model} HTTP {resp.status_code}")
                continue
            txt = resp.json()["choices"][0]["message"]["content"].strip()
            if "```" in txt:
                txt = txt.split("```")[1].replace("json", "", 1).strip()
            parsed = json.loads(txt)
            picks = {str(p.get("code", "")).zfill(6): p for p in parsed.get("picks", [])}
            if picks:
                for c in candidates:
                    if c["code"] in picks:
                        p = picks[c["code"]]
                        c["ai_tag"] = True
                        c["ai_note"] = str(p.get("note", "AI协同共振"))
                        c["q_score"] = round(c["q_score"] + float(p.get("bonus", 1.5)), 2)
                candidates.sort(key=lambda x: x["q_score"], reverse=True)
                return candidates, f"AI协同已启用 ({model}) · {parsed.get('summary', '')}"
        except Exception as e:
            log(f"[跳过不可用模型] {model}: {e}")
    return candidates, "AI接口暂不可用，已平滑降级为纯6策略量化输出"


def compute_strategy_bias(strat_stats: dict) -> dict:
    bias = {}
    items = strat_stats.get("strategies", {})
    for s in STRATEGIES:
        rec = items.get(s, {})
        cum = float(rec.get("cum_ret_pct", 0.0))
        bias[s] = max(-2.5, min(2.5, round(cum * 0.25, 2)))
    return bias


def build_window_rows(positions: list, ref_quotes: dict, today_str: str) -> tuple[list, list, list]:
    """
    返回：
    - active_positions: 仍处于 '持有' 状态且在最近 10 个交易日内的持仓（不重复加仓）
    - closed_positions: 已触发 '止盈' 或 '止损' 的清仓记录（仅保留 2026-12-11 起算）
    - t10_window_rows: 最近 10 个交易日（含今天）内标的（附带 t5_tag 与 t10_tag）
    """
    active_positions = []
    closed_positions = []
    t10_window_rows = []

    # 收集最近 10 个交易日日期序列（降序，最新在最前）
    all_dates = sorted({
        str(p.get("entry_date") or "")[:10]
        for p in positions
        if p.get("entry_date")
    } | {today_str}, reverse=True)[:10]
    date_rank = {dt: idx + 1 for idx, dt in enumerate(all_dates)}  # 今天为第 1 天，往前推 1..10

    for p in positions:
        code = str(p.get("code", "")).zfill(6)
        entry_date = str(p.get("entry_date") or today_str)[:10]
        if entry_date not in date_rank:
            continue  # 超过最近 10 个交易日不再显示

        day_idx = date_rank[entry_date]
        entry_p = float(p.get("entry_price") or p.get("price") or 0.0)
        q = ref_quotes.get(code)
        cur_p = float(q["price"]) if (q and q["price"] > 0) else float(p.get("last_price") or p.get("close_price") or entry_p)
        high_p = float(q["high"]) if (q and q["high"] > 0) else max(cur_p, float(p.get("high_price") or cur_p))
        stop_p = float(p.get("stop_price") or round(entry_p * 0.965, 2))

        prev_action = p.get("action")
        if prev_action in ("止盈", "止损"):
            action = prev_action
            ret_pct = float(p.get("realized_ret_pct", p.get("cum_ret_pct", 0.0)))
        else:
            action, ret_pct = evaluate_action_opinion(entry_p, cur_p, high_p, stop_p)
            if action == "持有" and ret_pct >= 4.0:
                stop_p = round(max(stop_p, entry_p * 1.002), 2)

        p["last_price"] = round(cur_p, 2)
        p["high_price"] = round(high_p, 2)
        p["stop_price"] = round(stop_p, 2)
        p["cum_ret_pct"] = round(ret_pct, 2)
        p["action"] = action
        p["status"] = "hold" if action == "持有" else "closed"
        if action in ("止盈", "止损") and not p.get("exit_date"):
            p["exit_date"] = today_str
            p["exit_price"] = round(cur_p, 2)
            p["realized_ret_pct"] = round(ret_pct, 2)

        t5_tag = build_window_tag("T+5", day_idx, ret_pct, action) if day_idx <= 5 else None
        t10_tag = build_window_tag("T+10", day_idx, ret_pct, action)

        row_obj = {
            **p,
            "code": code,
            "entry_date": entry_date,
            "entry_price": round(entry_p, 2),
            "close_price": round(cur_p, 2),
            "stop_price": round(stop_p, 2),
            "change_pct": round(ret_pct, 2),
            "action": action,
            "t5_tag": t5_tag,
            "t10_tag": t10_tag,
            "t_tag": t5_tag or t10_tag,
        }
        t10_window_rows.append(row_obj)

        if entry_date >= SIM_START_DATE:
            if action == "持有":
                active_positions.append(row_obj)
            else:
                closed_positions.append(row_obj)

    return active_positions, closed_positions, t10_window_rows


def run_premarket():
    log("开始执行盘前多策略选股（不重复加仓已持有标的，严禁亏损补仓）...")
    weights = load_json(WEIGHTS_FILE, DEFAULT_WEIGHTS.copy())
    strat_stats = load_json(STRAT_STATS_FILE, {"strategies": {}, "history": []})
    tracker = load_json(TRACKER_FILE, {"positions": []})

    codes = [c for c, _ in CORE_UNIVERSE]
    quotes = fetch_tencent_quotes(codes)
    regime = compute_market_regime(quotes)
    strat_bias = compute_strategy_bias(strat_stats)

    today_str = now_bj().strftime("%Y-%m-%d")
    active_pos, closed_pos, t10_rows = build_window_rows(tracker.get("positions", []), quotes, today_str)
    tracker["positions"] = t10_rows
    save_json(TRACKER_FILE, tracker)

    # 已经在“持有”状态的股票早盘不再重复建仓/加仓；近期刚“止损/止盈”的也不重复推新买盘
    held_codes = {p["code"] for p in active_pos}
    recently_exited_codes = {p["code"] for p in closed_pos}

    t_tag_map = {}
    for r in t10_rows:
        t_tag_map[r["code"]] = r.get("t5_tag") or r.get("t10_tag")

    candidates = []
    for code, name in CORE_UNIVERSE:
        if code in held_codes or code in recently_exited_codes:
            continue
        q = quotes.get(code)
        if not q:
            continue
        klines = fetch_daily_klines(code, count=24)
        scored = score_stock_multi_strategy(q, klines, weights, strat_bias)
        if scored:
            candidates.append(scored)

    candidates.sort(key=lambda x: x["q_score"], reverse=True)
    candidates, ai_status = optional_ai_rerank(candidates, regime)

    selected = candidates[:regime["target_count"]]
    items = []
    for idx, it in enumerate(selected):
        conf = "高" if it["q_score"] >= 75.5 or len(it["strategies"]) >= 3 else ("中" if it["q_score"] >= 70.0 else "观察")
        pos_str = regime["max_position"] if conf == "高" else ("1%" if conf == "中" else "0.5%")
        ai_part = f" · 【AI协同】{it['ai_note']}" if it["ai_tag"] and it["ai_note"] else ""
        logic = (
            f"【策略共振】{' + '.join(it['strategies'])}（主：{it['strategy']}） · "
            f"【失效止损价】{it['stop_price']:.2f} · "
            f"【量化特征】{it['features_text']}{ai_part}"
        )
        items.append({
            "rank": idx + 1,
            "code": it["code"],
            "name": it["name"],
            "source": it["source"],
            "strategy": it["strategy"],
            "strategies": it["strategies"],
            "strategy_scores": it["strategy_scores"],
            "ai_tag": it["ai_tag"],
            "price": it["price"],
            "stop_price": it["stop_price"],
            "q_score": it["q_score"],
            "position": pos_str,
            "confidence": conf,
            "factor_scores": it["factor_scores"],
            "t_tag": t_tag_map.get(it["code"]),
            "analysis": logic,
        })

    today_payload = {
        "date": today_str,
        "snapshot_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
        "model": f"6+1多策略协同量化 ({ai_status})",
        "market_regime": regime,
        "weights": weights,
        "items": items,
        "all_candidates_summary": {
            s: sum(1 for c in candidates if s in c["strategies"]) for s in STRATEGIES
        },
    }
    save_json(TODAY_FILE, today_payload)
    log(f"盘前选股完成：共 {len(items)} 只新候选入选，写入 {TODAY_FILE}")


def run_review():
    log("开始执行收盘复盘验证、动作意见(止盈/止损/持有)、T+5/T+10 双窗口更新与 10万模拟账本结算...")
    today_data = load_json(TODAY_FILE, {})
    weights = load_json(WEIGHTS_FILE, DEFAULT_WEIGHTS.copy())
    stats = load_json(STATS_FILE, {"cum_ret_pct": 0.0, "overall_winrate": 0.0, "payoff_ratio": 0.0, "max_drawdown_pct": 0.0, "records": []})
    strat_stats = load_json(STRAT_STATS_FILE, {"strategies": {}, "history": []})
    tracker = load_json(TRACKER_FILE, {"positions": []})

    rev_date = now_bj().strftime("%Y-%m-%d")
    pred_date = today_data.get("date", rev_date)
    pred_items = today_data.get("items", [])

    existing_positions = tracker.get("positions", [])
    held_map = {
        str(p.get("code")).zfill(6): p
        for p in existing_positions
        if p.get("status") == "hold" and p.get("action") == "持有"
    }

    all_codes = list(
        {str(it["code"]).zfill(6) for it in pred_items}
        | {str(p["code"]).zfill(6) for p in existing_positions}
    )
    quotes = fetch_tencent_quotes(all_codes)

    review_items = []
    day_rets = []
    hit_cnt = 0

    for it in pred_items:
        code = str(it["code"]).zfill(6)
        q = quotes.get(code)
        if not q or q["price"] <= 0:
            continue

        # 建仓价优先取当日开盘价 open；已持有标的默认不重复加仓
        already_held = code in held_map
        buy_p = float(held_map[code]["entry_price"]) if already_held else float(q["open"] if q["open"] > 0 else it["price"])
        close_p = float(q["price"])
        high_p = float(q["high"] if q["high"] > 0 else close_p)
        stop_p = float(held_map[code]["stop_price"]) if already_held else float(it.get("stop_price") or round(buy_p * 0.965, 2))

        action, ret_pct = evaluate_action_opinion(buy_p, close_p, high_p, stop_p)
        if action == "持有" and ret_pct >= 4.0:
            stop_p = round(max(stop_p, buy_p * 1.002), 2)

        intraday_chg = round((close_p - (q["open"] if q["open"] > 0 else buy_p)) / (q["open"] if q["open"] > 0 else buy_p) * 100, 2)
        day_rets.append(intraday_chg)
        is_hit = intraday_chg > 0
        if is_hit:
            hit_cnt += 1

        advice_map = {
            "止盈": f"达到止盈/冲高回落条件（当前 {ret_pct:+.2f}%），建议止盈锁利",
            "止损": f"触及失效止损价 {stop_p:.2f} 或回撤超线（当前 {ret_pct:+.2f}%），建议止损离场",
            "持有": f"未破失效止损价 {stop_p:.2f}（当前 {ret_pct:+.2f}%），继续持有观察",
        }

        review_items.append({
            "code": code,
            "name": it["name"],
            "entry_date": held_map[code]["entry_date"] if already_held else pred_date,
            "strategy": it.get("strategy", "顺势承接"),
            "strategies": it.get("strategies", [it.get("strategy", "顺势承接")]),
            "ai_tag": bool(it.get("ai_tag")),
            "ref_price": round(buy_p, 2),
            "close_price": round(close_p, 2),
            "stop_price": round(stop_p, 2),
            "change_pct": intraday_chg,
            "cum_ret_pct": round(ret_pct, 2),
            "hit": is_hit,
            "action": action,
            "advice": advice_map[action],
            "actual": f"{action} · {'上涨' if is_hit else '回调'}",
        })

        if not already_held:
            existing_positions.append({
                "code": code,
                "name": it["name"],
                "entry_date": pred_date,
                "entry_price": round(buy_p, 2),
                "last_price": round(close_p, 2),
                "high_price": round(high_p, 2),
                "stop_price": round(stop_p, 2),
                "cum_ret_pct": round(ret_pct, 2),
                "action": action,
                "status": "hold" if action == "持有" else "closed",
                "exit_date": "" if action == "持有" else rev_date,
                "exit_price": 0.0 if action == "持有" else round(close_p, 2),
                "realized_ret_pct": 0.0 if action == "持有" else round(ret_pct, 2),
                "strategy": it.get("strategy", "顺势承接"),
                "strategies": it.get("strategies", [it.get("strategy", "顺势承接")]),
                "ai_tag": bool(it.get("ai_tag")),
            })

    active_positions, closed_positions, t10_rows = build_window_rows(existing_positions, quotes, rev_date)
    tracker["positions"] = t10_rows
    save_json(TRACKER_FILE, tracker)

    t5_rows = [r for r in t10_rows if r.get("t5_tag") is not None]
    for r in review_items:
        match = next((x for x in t10_rows if x["code"] == r["code"]), None)
        if match:
            r["t5_tag"] = match.get("t5_tag")
            r["t10_tag"] = match.get("t10_tag")
            r["t_tag"] = match.get("t5_tag") or match.get("t10_tag")
            r["action"] = match.get("action", r["action"])

    # 更新分策略累计收益统计
    strat_map = strat_stats.setdefault("strategies", {})
    for s in STRATEGIES:
        strat_map.setdefault(s, {"trades": 0, "wins": 0, "cum_ret_pct": 0.0, "series": []})
    strat_map.setdefault("AI协同精选", {"trades": 0, "wins": 0, "cum_ret_pct": 0.0, "series": []})

    for r in review_items:
        for s in r.get("strategies", []):
            if s in strat_map:
                rec = strat_map[s]
                rec["trades"] += 1
                if r["change_pct"] > 0:
                    rec["wins"] += 1
                rec["cum_ret_pct"] = round(rec["cum_ret_pct"] + r["change_pct"] * 0.25, 2)
        if r.get("ai_tag"):
            ai_rec = strat_map["AI协同精选"]
            ai_rec["trades"] += 1
            if r["change_pct"] > 0:
                ai_rec["wins"] += 1
            ai_rec["cum_ret_pct"] = round(ai_rec["cum_ret_pct"] + r["change_pct"] * 0.25, 2)

    for s, rec in strat_map.items():
        series = rec.setdefault("series", [])
        if series and series[-1].get("date") == rev_date:
            series[-1]["cum_ret_pct"] = rec["cum_ret_pct"]
        else:
            series.append({"date": rev_date, "cum_ret_pct": rec["cum_ret_pct"]})
        rec["series"] = series[-30:]
    save_json(STRAT_STATS_FILE, strat_stats)

    # 更新组合绩效净值
    avg_day_ret = round(sum(day_rets) / len(day_rets), 2) if day_rets else 0.0
    winrate = round(hit_cnt / len(review_items) * 100, 1) if review_items else 0.0

    recs = stats.setdefault("records", [])
    if recs and recs[-1].get("date") == rev_date:
        recs[-1]["ret_pct"] = avg_day_ret
    else:
        recs.append({"date": rev_date, "ret_pct": avg_day_ret})

    nav = 1.0
    peak = 1.0
    max_dd = 0.0
    win_days = 0
    gain_list, loss_list = [], []
    for x in recs:
        rp = float(x.get("ret_pct", 0.0))
        nav *= (1.0 + rp / 100.0)
        peak = max(peak, nav)
        dd = (nav - peak) / peak * 100.0
        max_dd = min(max_dd, dd)
        if rp > 0:
            win_days += 1
            gain_list.append(rp)
        elif rp < 0:
            loss_list.append(abs(rp))

    stats["cum_ret_pct"] = round((nav - 1.0) * 100.0, 2)
    stats["overall_winrate"] = round(win_days / len(recs) * 100.0, 1) if recs else 0.0
    avg_g = sum(gain_list) / len(gain_list) if gain_list else 0.0
    avg_l = sum(loss_list) / len(loss_list) if loss_list else 0.0
    stats["payoff_ratio"] = round(avg_g / avg_l, 2) if avg_l > 0 else (round(avg_g, 2) if avg_g > 0 else 0.0)
    stats["max_drawdown_pct"] = round(max_dd, 2)
    save_json(STATS_FILE, stats)

    evolve_notes = []
    if avg_day_ret >= 0.5:
        old_v = weights["intraday_hold"]
        weights["intraday_hold"] = round(min(1.35, old_v + 0.03), 2)
        evolve_notes.append(f"intraday_hold↑({old_v:.2f}→{weights['intraday_hold']:.2f})")
    elif avg_day_ret < 0:
        old_a = weights["amount"]
        old_v = weights["valuation"]
        weights["amount"] = round(max(0.75, old_a - 0.03), 2)
        weights["valuation"] = round(min(1.35, old_v + 0.03), 2)
        evolve_notes.append(f"amount↓({old_a:.2f}→{weights['amount']:.2f}), valuation↑({old_v:.2f}→{weights['valuation']:.2f})")
    save_json(WEIGHTS_FILE, weights)

    review_payload = {
        "date": rev_date,
        "pred_date": pred_date,
        "total": len(review_items),
        "correct": hit_cnt,
        "winrate": winrate,
        "avg_ret_pct": avg_day_ret,
        "evolve_summary": f"自适应进化完成：{', '.join(evolve_notes) if evolve_notes else '参数稳健保持'}",
        "items": review_items,
        "t5_window": t5_rows,
        "t10_window": t10_rows,
        "active_positions": active_positions,
        "closed_positions": closed_positions,
    }
    save_json(REVIEW_FILE, review_payload)
    archive_review_history(rev_date, review_payload)
    log(f"收盘复盘完成：均幅 {avg_day_ret:+.2f}%，胜率 {winrate:.1f}%，T+5 {len(t5_rows)} 只 / T+10 {len(t10_rows)} 只")


if __name__ == "__main__":
    mode = (os.getenv("RUN_MODE") or "").strip().lower()
    if not mode:
        h = now_bj().hour
        mode = "review" if h >= 14 else "premarket"
    if mode == "review":
        run_review()
    else:
        run_premarket()
