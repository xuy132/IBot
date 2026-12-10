#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
盘前预测今日（大盘20日均线 + 微观情绪联合风控 + 6+1多策略协同 + 7维量价交叉因子）
+ 当日复盘（可成交性过滤 + 真实开盘收益口径 + 止盈/止损/持有动作判决）
+ 策略因子自适应进化 + 前端 JSON 同步输出
"""

import json
import os
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import akshare as ak
import pandas as pd
import requests
from openai import OpenAI

BASE_DIR = Path(__file__).resolve().parent
STOCK_DIR = BASE_DIR / "stock"
POOL_FILE = STOCK_DIR / "pool.json"

# 前端直接读取的标准根路径
FRONT_TODAY_JSON = STOCK_DIR / "today.json"
FRONT_REVIEW_JSON = STOCK_DIR / "review.json"
FRONT_STATS_JSON = STOCK_DIR / "stats.json"
FRONT_STRAT_STATS_JSON = STOCK_DIR / "strategy_stats.json"
FRONT_TRACKER_JSON = STOCK_DIR / "tracker.json"
FRONT_SENTIMENT_HIST_JSON = STOCK_DIR / "sentiment_history.json"
FRONT_HISTORY_DIR = STOCK_DIR / "history"

MARKET_DIR = STOCK_DIR / "market"
SPOT_LATEST_PARQUET = MARKET_DIR / "latest_spot.parquet"
SPOT_LATEST_JSON = MARKET_DIR / "latest_spot.json"

PRED_DIR = STOCK_DIR / "predictions"
PRED_LATEST = PRED_DIR / "latest"
PRED_ARCHIVE = PRED_DIR / "archive"

VERI_DIR = STOCK_DIR / "verifications"
VERI_LATEST = VERI_DIR / "latest.md"
VERI_LATEST_JSON = VERI_DIR / "latest.json"
VERI_ARCHIVE = VERI_DIR / "archive"

LEARN_DIR = STOCK_DIR / "learning"
LEARN_LATEST = LEARN_DIR / "latest.md"
LEARN_ARCHIVE = LEARN_DIR / "archive"
WEIGHTS_FILE = LEARN_DIR / "weights.json"

STATS_DIR = STOCK_DIR / "stats"
WINRATE_FILE = STATS_DIR / "winrate.md"
DAILY_RETURNS_FILE = STATS_DIR / "daily_returns.json"
SPOT_CACHE = STOCK_DIR / "spot_cache.parquet"
HIST_CACHE_DIR = STOCK_DIR / "hist_cache"

LLM_API_KEY = (os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY") or "").strip()
LLM_BASE_URL = (os.getenv("LLM_BASE_URL") or "https://api.groq.com/openai/v1").strip()
RAW_MODELS = (
    os.getenv("LLM_MODEL")
    or os.getenv("GROQ_MODEL")
    or "openai/gpt-oss-120b,openai/gpt-oss-20b,llama-3.3-70b-versatile,llama-3.1-8b-instant"
)
MODEL_CANDIDATES = [m.strip() for m in RAW_MODELS.split(",") if m.strip()]

TARGET_BULLISH = int(os.getenv("TARGET_BULLISH", "12"))
QUANT_TOP_N = int(os.getenv("QUANT_TOP_N", "36"))
HIST_SCORE_TOP_N = int(os.getenv("HIST_SCORE_TOP_N", "30"))
MIN_AMOUNT = float(os.getenv("MIN_AMOUNT", "8e7"))
USE_ALPHASIFT = os.getenv("USE_ALPHASIFT", "1").strip() not in ("0", "false", "False")
ALPHASIFT_STRATEGY = os.getenv("ALPHASIFT_STRATEGY", "balanced_alpha").strip()
BJ = ZoneInfo("Asia/Shanghai")

DEFAULT_WEIGHTS = {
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
    "AI协同精选",
]

DISCLAIMER = """
【重要免责声明】
本系统仅供学习与研究使用，不构成任何投资建议。
「今日上涨推荐池」仅为公开数据与模型给出的候选，不保证当日上涨。
股市有风险，投资需谨慎。请独立判断并自行承担一切后果。
""".strip()

ACTIVE_MODEL = None
LLM_OK = 0
LLM_FAIL = 0
LLM_FIRST_ERROR = ""


def log(msg: str):
    print(msg, flush=True)


def now_bj() -> datetime:
    return datetime.now(BJ)


def today_bj_str() -> str:
    return now_bj().strftime("%Y-%m-%d")


def ensure_dirs():
    for d in [
        STOCK_DIR, FRONT_HISTORY_DIR, MARKET_DIR,
        PRED_LATEST, PRED_ARCHIVE, VERI_ARCHIVE,
        LEARN_ARCHIVE, STATS_DIR, HIST_CACHE_DIR,
    ]:
        d.mkdir(parents=True, exist_ok=True)


def archive_dir(root: Path, date_str: str | None = None) -> Path:
    d_str = date_str or today_bj_str()
    y, m, d = d_str.split("-")
    p = root / y / m / d
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_text(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def load_json_safe(path: Path, default=None):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        log(f"读取 JSON 失败 ({path}): {e}")
        return default


def _safe_float(val, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        f = float(val)
        return f if f == f else default
    except Exception:
        return default


# ================= 0. 东财微观盘面与连板梯队快照 =================

def _em_pool_get(endpoint: str, date_str_compact: str) -> list:
    url = (
        f"https://push2ex.eastmoney.com/getTopic{endpoint}"
        f"?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt"
        f"&Pageindex=0&pagesize=500&sort=fbt:asc&date={date_str_compact}"
    )
    try:
        r = requests.get(url, timeout=8, headers={"Referer": "https://quote.eastmoney.com/"})
        data = r.json().get("data") or {}
        return data.get("pool") or []
    except Exception as e:
        log(f"东财 {endpoint} 拉取异常: {e}")
        return []


def _is_non_st(item: dict) -> bool:
    name = str(item.get("n") or item.get("name") or "").upper()
    return ("ST" not in name) and ("退" not in name)


def build_micro_sentiment_snapshot(trade_date_str: str, breadth_stats: dict, indices_map: dict | None = None) -> dict:
    """
    生成 A 股微观盘面与情绪分布快照，并滚动维护最近交易日温度标签（供前端展示 前5日 + 今日实时 共6天）
    """
    indices_map = indices_map or {}
    compact_dt = trade_date_str.replace("-", "")
    zt_raw = [x for x in _em_pool_get("ZTPool", compact_dt) if _is_non_st(x)]
    dt_raw = [x for x in _em_pool_get("DTPool", compact_dt) if _is_non_st(x)]
    zb_raw = [x for x in _em_pool_get("ZBPool", compact_dt) if _is_non_st(x)]
    zr_raw = [x for x in _em_pool_get("ZRZTPool", compact_dt) if _is_non_st(x)]

    lu_cnt = len(zt_raw) if zt_raw else int(breadth_stats.get("limit_up", 0))
    ld_cnt = len(dt_raw) if dt_raw else int(breadth_stats.get("limit_down", 0))
    zb_cnt = len(zb_raw)

    one_word_up = sum(
        1 for x in zt_raw
        if int(x.get("zbc") or 0) == 0 and float(x.get("l") or 0) >= float(x.get("p") or 0) > 0
    )
    one_word_dn = sum(
        1 for x in dt_raw
        if int(x.get("oc") or 0) == 0 and float(x.get("h") or 0) <= float(x.get("p") or 0) > 0
    )

    seal_rate = round(lu_cnt / max(1, lu_cnt + zb_cnt) * 100.0, 1) if (lu_cnt + zb_cnt) > 0 else 0.0

    ladder_counter = {}
    max_board = 1 if lu_cnt > 0 else 0
    for x in zt_raw:
        lb = int(x.get("lbc") or 1)
        if lb > max_board:
            max_board = lb
        if lb >= 2:
            ladder_counter[lb] = ladder_counter.get(lb, 0) + 1
    ladder_list = [{"board": b, "count": ladder_counter[b]} for b in sorted(ladder_counter.keys(), reverse=True)]

    zr_cnt = len(zr_raw)
    if zr_cnt > 0:
        zr_chgs = [float(x.get("zdp") or 0) for x in zr_raw]
        zr_avg_pct = round(sum(zr_chgs) / zr_cnt, 2)
        zr_red_rate = round(sum(1 for v in zr_chgs if v > 0) / zr_cnt * 100.0, 1)
        zr_open_pcts = []
        for x in zr_raw:
            yc = float(x.get("yc") or 0)
            op = float(x.get("o") or 0)
            if yc > 0 and op > 0:
                zr_open_pcts.append((op - yc) / yc * 100.0)
        zr_open_avg = round(sum(zr_open_pcts) / len(zr_open_pcts), 2) if zr_open_pcts else 0.0
        promoted_cnt = sum(1 for x in zr_raw if int(x.get("lbc") or 0) >= 2)
        promote_rate = round(promoted_cnt / zr_cnt * 100.0, 1)
    else:
        zr_avg_pct, zr_red_rate, zr_open_avg, promoted_cnt, promote_rate = 0.0, 0.0, 0.0, 0, 0.0

    sh_amt = float((indices_map.get("sh000001") or {}).get("amount_yi") or 0)
    sz_amt = float((indices_map.get("sz399001") or {}).get("amount_yi") or 0)
    total_amount_yi = round(sh_amt + sz_amt)

    up_ratio = float(breadth_stats.get("up_ratio_pct", 50.0))
    if lu_cnt < 45 and (ld_cnt >= 25 or up_ratio < 25.0 or seal_rate < 62.0):
        regime_tag = "冰点"
    elif lu_cnt >= 85 and ld_cnt <= 10 and seal_rate >= 72.0:
        regime_tag = "主升"
    elif lu_cnt >= 65 and ld_cnt <= 8 and up_ratio >= 55.0:
        regime_tag = "启动"
    else:
        regime_tag = "分歧"

    hist_list = load_json_safe(FRONT_SENTIMENT_HIST_JSON, [])
    if not isinstance(hist_list, list):
        hist_list = []
    hist_map = {str(h.get("date")): h for h in hist_list if isinstance(h, dict) and h.get("date")}
    hist_map[trade_date_str] = {
        "date": trade_date_str,
        "mmdd": trade_date_str[5:],
        "tag": regime_tag,
        "lu": lu_cnt,
        "ld": ld_cnt,
    }
    recent_records = [hist_map[k] for k in sorted(hist_map.keys())[-12:]]
    write_json(FRONT_SENTIMENT_HIST_JSON, recent_records)

    return {
        "date": trade_date_str,
        "regime_tag": regime_tag,
        "non_st_lu": lu_cnt,
        "non_st_ld": ld_cnt,
        "one_word_up": one_word_up,
        "one_word_dn": one_word_dn,
        "seal_rate_pct": seal_rate,
        "total_amount_yi": total_amount_yi,
        "zb_count": zb_cnt,
        "max_board": max_board,
        "zr_sample": zr_cnt,
        "zr_avg_pct": zr_avg_pct,
        "zr_red_rate": zr_red_rate,
        "zr_open_avg_pct": zr_open_avg,
        "promoted_cnt": promoted_cnt,
        "promote_rate": promote_rate,
        "ladder": ladder_list,
        "recent_days": recent_records[-6:],
    }


# ================= 1. 微观盘面情绪 + 大盘20日均线风控 =================

def analyze_market_sentiment(df: pd.DataFrame | None, sampled_at: str = "") -> dict:
    ts = sampled_at or now_bj().strftime("%Y-%m-%d %H:%M:%S")
    if df is None or len(df) == 0 or "涨跌幅" not in df.columns:
        return {
            "sampled_at": ts,
            "total": 0,
            "up_count": 0,
            "down_count": 0,
            "flat_count": 0,
            "up_ratio_pct": 50.0,
            "limit_up": 0,
            "limit_down": 0,
            "median_chg": 0.0,
            "total_amount_yi": 0,
            "is_freezing": False,
            "is_overheated": False,
            "temp_label": "未知",
            "summary": f"快照({ts})缺少全市场涨跌分布数据。",
        }

    valid = df[df["最新价"].apply(lambda v: _safe_float(v) > 0)].copy()
    total_amt_yi = 0
    if "成交额" in valid.columns:
        active = valid[valid["成交额"].apply(lambda v: _safe_float(v) > 0)]
        if len(active) >= 1000:
            valid = active
        total_amt_yi = round(float(valid["成交额"].apply(_safe_float).sum()) / 1e8)

    chgs = valid["涨跌幅"].apply(_safe_float)
    total = len(chgs)
    up_count = int((chgs > 0).sum())
    down_count = int((chgs < 0).sum())
    flat_count = total - up_count - down_count
    up_ratio_pct = round((up_count / total) * 100.0, 1) if total > 0 else 50.0

    limit_up = int((chgs >= 9.8).sum())
    limit_down = int((chgs <= -9.8).sum())
    median_chg = round(float(chgs.median()), 2) if total > 0 else 0.0

    is_freezing = (total >= 1000) and ((limit_down >= 25) or (up_ratio_pct < 22.0))
    is_overheated = (total >= 1000) and ((limit_up >= 110) and (up_ratio_pct > 80.0))

    if is_freezing:
        temp_label = "❄️ 情绪冰点"
    elif is_overheated:
        temp_label = "🔥 情绪过热"
    elif up_ratio_pct >= 60.0 and limit_up >= 50:
        temp_label = "🌤️ 多头活跃"
    elif up_ratio_pct <= 38.0:
        temp_label = "🌧️ 弱势分化"
    else:
        temp_label = "⛅ 常态震荡"

    summary = (
        f"{temp_label}（涨{up_count}/跌{down_count}，上涨占比{up_ratio_pct}%，"
        f"中位数{median_chg:+.2f}%，涨停{limit_up}家/跌停{limit_down}家）"
    )
    return {
        "sampled_at": ts,
        "total": total,
        "up_count": up_count,
        "down_count": down_count,
        "flat_count": flat_count,
        "up_ratio_pct": up_ratio_pct,
        "limit_up": limit_up,
        "limit_down": limit_down,
        "median_chg": median_chg,
        "total_amount_yi": total_amt_yi,
        "is_freezing": is_freezing,
        "is_overheated": is_overheated,
        "temp_label": temp_label,
        "summary": summary,
    }


def _fetch_index_closes(symbol: str, today_str: str) -> list[float]:
    cache_file = HIST_CACHE_DIR / f"idx_{symbol}_{today_str}.json"
    cached = load_json_safe(cache_file)
    if cached and isinstance(cached.get("closes"), list) and len(cached["closes"]) >= 20:
        return [_safe_float(x) for x in cached["closes"] if _safe_float(x) > 0]

    closes: list[float] = []
    start_date = (now_bj() - timedelta(days=65)).strftime("%Y%m%d")
    end_date = now_bj().strftime("%Y%m%d")

    try:
        if hasattr(ak, "stock_zh_index_daily"):
            df_idx = ak.stock_zh_index_daily(symbol=symbol)
            if df_idx is not None and len(df_idx) >= 20:
                closes = [_safe_float(x) for x in df_idx["close"].tail(30).tolist() if _safe_float(x) > 0]
    except Exception as e:
        log(f"指数 {symbol} stock_zh_index_daily 失败: {e}")

    if len(closes) < 20:
        try:
            if hasattr(ak, "index_zh_a_hist"):
                pure_code = "".join(ch for ch in symbol if ch.isdigit())
                df_idx = ak.index_zh_a_hist(
                    symbol=pure_code,
                    period="daily",
                    start_date=start_date,
                    end_date=end_date,
                )
                if df_idx is not None and len(df_idx) >= 20:
                    c_col = "收盘" if "收盘" in df_idx.columns else "close"
                    closes = [_safe_float(x) for x in df_idx[c_col].tail(30).tolist() if _safe_float(x) > 0]
        except Exception as e:
            log(f"指数 {symbol} index_zh_a_hist 失败: {e}")

    if len(closes) >= 20:
        try:
            write_json(cache_file, {"closes": closes, "updated_at": now_bj().strftime("%Y-%m-%d %H:%M:%S")})
        except Exception:
            pass
    return closes


def assess_market_regime(today_str: str, df: pd.DataFrame | None = None, sampled_at: str = "") -> dict:
    snap_ts = sampled_at or now_bj().strftime("%Y-%m-%d %H:%M:%S")
    sentiment = analyze_market_sentiment(df, sampled_at=snap_ts)
    indices = [
        ("sh000001", "上证指数"),
        ("sh000852", "中证1000"),
    ]
    details = []
    above_ma20_count = 0
    above_ma5_count = 0
    valid_count = 0

    for sym, label in indices:
        closes = _fetch_index_closes(sym, today_str)
        if len(closes) >= 20:
            valid_count += 1
            last_c = closes[-1]
            ma20 = sum(closes[-20:]) / 20.0
            ma5 = sum(closes[-5:]) / 5.0
            diff_20_pct = (last_c - ma20) / ma20 * 100.0
            is_above_20 = last_c >= ma20
            is_above_5 = last_c >= ma5
            if is_above_20:
                above_ma20_count += 1
            if is_above_5:
                above_ma5_count += 1
            status_str = "站上20日线" if is_above_20 else "跌破20日线"
            details.append(f"{label} {last_c:.1f}({status_str}{diff_20_pct:+.2f}%)")

    idx_text = "；".join(details) if details else "指数均线暂缺(仅按快照情绪判定)"

    if (valid_count > 0 and above_ma20_count == 0) or sentiment["is_freezing"]:
        defensive_count = max(3, round(TARGET_BULLISH * 0.4))
        trigger_reason = (
            "双指数跌破20日均线"
            if (valid_count > 0 and above_ma20_count == 0)
            else "快照微观情绪触发冰点警报"
        )
        return {
            "mode": "defensive",
            "label": f"🔴 防御风控模式（{trigger_reason}）",
            "snapshot_at": snap_ts,
            "is_live": False,
            "target_count": defensive_count,
            "max_position": "1.5%",
            "default_position": "1%",
            "min_score": 68.0,
            "sentiment": sentiment,
            "summary": f"[快照 {snap_ts}] {idx_text} | {sentiment['summary']}。压减至 {defensive_count} 只，单票上限 1.5%。",
        }

    if sentiment["is_overheated"]:
        cautious_count = max(6, round(TARGET_BULLISH * 0.7))
        return {
            "mode": "neutral",
            "label": "🟠 过热防分歧模式（谨防高开低走）",
            "snapshot_at": snap_ts,
            "is_live": False,
            "target_count": cautious_count,
            "max_position": "2%",
            "default_position": "1.5%",
            "min_score": 63.0,
            "sentiment": sentiment,
            "summary": f"[快照 {snap_ts}] {idx_text} | {sentiment['summary']}。收缩至 {cautious_count} 只，单票上限 2%。",
        }

    if valid_count > 0 and above_ma20_count == valid_count and above_ma5_count >= 1:
        return {
            "mode": "offensive",
            "label": "🟢 进攻模式（指数多头顺风）",
            "snapshot_at": snap_ts,
            "is_live": False,
            "target_count": TARGET_BULLISH,
            "max_position": "3%",
            "default_position": "1.5%",
            "min_score": 55.0,
            "sentiment": sentiment,
            "summary": f"[快照 {snap_ts}] {idx_text} | {sentiment['summary']}。正常进攻节奏。",
        }

    neutral_count = max(5, round(TARGET_BULLISH * 0.65))
    return {
        "mode": "neutral",
        "label": "🟡 震荡分化模式（结构性行情）",
        "snapshot_at": snap_ts,
        "is_live": False,
        "target_count": neutral_count,
        "max_position": "2%",
        "default_position": "1.5%",
        "min_score": 62.0,
        "sentiment": sentiment,
        "summary": f"[快照 {snap_ts}] {idx_text} | {sentiment['summary']}。收缩至 {neutral_count} 只，单票上限 2%。",
    }


def cap_position_by_regime(raw_pos: str, regime: dict) -> str:
    max_p = _safe_float(str(regime.get("max_position", "3%")).replace("%", ""), 3.0)
    cur_p = _safe_float(str(raw_pos).replace("%", "").strip(), 1.5)
    if cur_p <= 0:
        return "0%"
    val = min(cur_p, max_p)
    return f"{int(val)}%" if val == int(val) else f"{val:.1f}%"


# ================= 2. 动态权重读写与策略进化 =================

def load_strategy_weights() -> dict:
    data = load_json_safe(WEIGHTS_FILE)
    weights = DEFAULT_WEIGHTS.copy()
    if data and isinstance(data.get("weights"), dict):
        for k, v in data["weights"].items():
            if k in weights:
                weights[k] = max(0.2, min(2.0, _safe_float(v, 1.0)))
    return weights


def evolve_strategy_weights(
    today: str,
    rows_out: list[dict],
    pred_items: list[dict],
) -> tuple[dict, str]:
    current_data = load_json_safe(WEIGHTS_FILE) or {}
    weights = load_strategy_weights()
    history = current_data.get("history") or []

    if current_data.get("last_evolved_date") == today:
        return weights, current_data.get("last_summary", "今日已完成策略进化，跳过重复调整。")

    factor_map = {
        str(it.get("code", "")).zfill(6): it.get("factor_scores")
        for it in pred_items
        if isinstance(it.get("factor_scores"), dict)
    }

    win_factors = {k: [] for k in DEFAULT_WEIGHTS}
    lose_factors = {k: [] for k in DEFAULT_WEIGHTS}

    for r in rows_out:
        if _safe_float(r.get("close_price")) <= 0 or r.get("untradable"):
            continue
        f_scores = factor_map.get(r["code"])
        if not f_scores:
            continue
        target = win_factors if r["hit"] else lose_factors
        for k in DEFAULT_WEIGHTS:
            if k in f_scores:
                target[k].append(_safe_float(f_scores[k]))

    if not any(win_factors.values()) or not any(lose_factors.values()):
        summary = "今日可成交正负对照样本不足，因子权重维持不变。"
        return weights, summary

    changes = []
    for k in DEFAULT_WEIGHTS:
        w_list = win_factors[k]
        l_list = lose_factors[k]
        if not w_list or not l_list:
            continue
        avg_win = sum(w_list) / len(w_list)
        avg_lose = sum(l_list) / len(l_list)
        diff = avg_win - avg_lose

        old_w = weights[k]
        if diff > 1.5:
            weights[k] = round(min(2.0, old_w * 1.06), 3)
            changes.append(f"{k}↑({old_w}→{weights[k]})")
        elif diff < -1.5:
            weights[k] = round(max(0.2, old_w * 0.92), 3)
            changes.append(f"{k}↓({old_w}→{weights[k]})")

    summary = (
        f"自适应进化完成：{', '.join(changes)}"
        if changes
        else "各因子正负样本区分度平稳，权重微调幅度为 0。"
    )

    history.append(
        {
            "date": today,
            "summary": summary,
            "weights": weights.copy(),
        }
    )
    write_json(
        WEIGHTS_FILE,
        {
            "last_evolved_date": today,
            "updated_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
            "last_summary": summary,
            "weights": weights,
            "history": history[-60:],
        },
    )
    return weights, summary


# ================= 3. 数据落盘与读取 =================

def save_prediction_bundle(today: str, today_md: str, today_meta: dict, full_md: str, full_meta: dict):
    arch = archive_dir(PRED_ARCHIVE, today)

    # 同步写入前端根路径 stock/today.json
    write_json(FRONT_TODAY_JSON, today_meta)

    write_text(PRED_LATEST / "today.md", today_md)
    write_json(PRED_LATEST / "today.json", today_meta)
    write_text(PRED_LATEST / "full.md", full_md)
    write_json(PRED_LATEST / "full.json", full_meta)

    write_text(arch / "today.md", today_md)
    write_json(arch / "today.json", today_meta)
    write_text(arch / "full.md", full_md)
    write_json(arch / "full.json", full_meta)

    write_text(PRED_DIR / f"{today}-today.md", today_md)
    write_json(PRED_DIR / f"{today}-today.json", today_meta)
    write_text(PRED_DIR / f"{today}-bullish.md", today_md)
    write_json(PRED_DIR / f"{today}-bullish.json", today_meta)


def load_watch_pool() -> list[dict]:
    if not POOL_FILE.exists():
        return []
    try:
        data = json.loads(POOL_FILE.read_text(encoding="utf-8"))
        stocks = data.get("stocks") if isinstance(data, dict) else data
        return stocks if isinstance(stocks, list) else []
    except Exception as e:
        log(f"读取跟踪池失败: {e}")
        return []


def _normalize_df(df: pd.DataFrame) -> pd.DataFrame:
    col_map = {
        "code": "代码",
        "symbol": "代码",
        "name": "名称",
        "trade": "最新价",
        "price": "最新价",
        "close": "最新价",
        "收盘": "最新价",
        "成交价": "最新价",
        "changepercent": "涨跌幅",
        "change": "涨跌幅",
        "涨跌幅": "涨跌幅",
        "volume": "成交量",
        "amount": "成交额",
        "high": "最高",
        "low": "最低",
        "open": "今开",
        "settlement": "昨收",
        "昨收": "昨收",
        "volume_ratio": "量比",
        "turnoverratio": "换手率",
    }
    out = df.copy()
    for old, new in col_map.items():
        if old in out.columns and new not in out.columns:
            out.rename(columns={old: new}, inplace=True)
    if "代码" in out.columns:
        out["代码"] = (
            out["代码"]
            .astype(str)
            .str.extract(r"(\d{6})", expand=False)
            .fillna("")
        )
        out = out[out["代码"].str.len() == 6]
    if "最新价" not in out.columns:
        out["最新价"] = 0.0
    return out


def save_spot_snapshot(df: pd.DataFrame, date_str: str | None = None):
    if df is None or len(df) == 0:
        return
    clean_df = _normalize_df(df)
    snap_date = date_str or today_bj_str()
    ts_str = now_bj().strftime("%Y-%m-%d %H:%M:%S")
    try:
        clean_df.to_parquet(SPOT_LATEST_PARQUET, index=False)
        clean_df.to_parquet(SPOT_CACHE, index=False)
        log(f"已落盘最新全市场行情: {SPOT_LATEST_PARQUET}（{len(clean_df)} 条）")
    except Exception as e:
        log(f"落盘 parquet 失败，改写 json: {e}")
    try:
        payload = {
            "date": snap_date,
            "saved_at": ts_str,
            "count": len(clean_df),
            "rows": clean_df.to_dict(orient="records"),
        }
        write_json(SPOT_LATEST_JSON, payload)
    except Exception as je:
        log(f"落盘行情 JSON 失败（忽略）: {je}")


def load_local_spot_snapshot() -> tuple[pd.DataFrame | None, str]:
    json_data = load_json_safe(SPOT_LATEST_JSON)
    saved_at = str((json_data or {}).get("saved_at") or "")
    if SPOT_LATEST_PARQUET.exists():
        try:
            df = pd.read_parquet(SPOT_LATEST_PARQUET)
            if df is not None and len(df) > 2000:
                if not saved_at:
                    saved_at = datetime.fromtimestamp(SPOT_LATEST_PARQUET.stat().st_mtime, BJ).strftime("%Y-%m-%d %H:%M:%S")
                log(f"读取本地行情快照: {SPOT_LATEST_PARQUET}（{len(df)} 条，时间 {saved_at}）")
                return _normalize_df(df), saved_at
        except Exception as e:
            log(f"读取本地 parquet 快照失败: {e}")

    if json_data:
        rows = json_data.get("rows") or []
        if len(rows) > 2000:
            log(f"读取本地行情 JSON 快照: {SPOT_LATEST_JSON}（{len(rows)} 条，时间 {saved_at}）")
            return _normalize_df(pd.DataFrame(rows)), saved_at

    if SPOT_CACHE.exists():
        try:
            df = pd.read_parquet(SPOT_CACHE)
            if df is not None and len(df) > 2000:
                if not saved_at:
                    saved_at = datetime.fromtimestamp(SPOT_CACHE.stat().st_mtime, BJ).strftime("%Y-%m-%d %H:%M:%S")
                log(f"读取缓存行情: {SPOT_CACHE}（{len(df)} 条，时间 {saved_at}）")
                return _normalize_df(df), saved_at
        except Exception:
            pass
    return None, ""


def get_spot_df(prefer_local: bool = False, save_after_fetch: bool = False) -> tuple[pd.DataFrame | None, str]:
    if prefer_local:
        local_df, snap_ts = load_local_spot_snapshot()
        if local_df is not None:
            return local_df, snap_ts
        log("本地尚无可用行情快照，回退在线拉取...")

    sources = []
    if hasattr(ak, "stock_zh_a_spot_sina"):
        sources.append(("新浪", ak.stock_zh_a_spot_sina))
    if hasattr(ak, "stock_zh_a_spot"):
        sources.append(("新浪spot", ak.stock_zh_a_spot))
    if hasattr(ak, "stock_zh_a_spot_em"):
        sources.append(("东财", ak.stock_zh_a_spot_em))

    errors = []
    for name, func in sources:
        for attempt in range(3):
            try:
                log(f"{name}行情 第{attempt + 1}次...")
                raw_df = func()
                if raw_df is not None and len(raw_df) > 2000:
                    df = _normalize_df(raw_df)
                    non_zero = int((df["最新价"].apply(_safe_float) > 0).sum()) if "最新价" in df.columns else 0
                    log(f"{name}成功 {len(df)} 条（有效最新价 > 0 共 {non_zero} 条）")
                    if non_zero > 0:
                        fetch_ts = now_bj().strftime("%Y-%m-%d %H:%M:%S")
                        if save_after_fetch:
                            save_spot_snapshot(df)
                        else:
                            try:
                                df.to_parquet(SPOT_CACHE)
                            except Exception:
                                pass
                        return df, fetch_ts
                    log(f"{name}返回数据但有效最新价为 0，尝试下一接口/重试")
            except Exception as e:
                err = str(e)
                errors.append(f"{name}-{attempt + 1}: {err}")
                log(f"{name}失败: {err}")
                time.sleep(15 if ("限流" in err or "断开" in err) else 3 + attempt * 2)

    local_df, snap_ts = load_local_spot_snapshot()
    if local_df is not None:
        return local_df, snap_ts

    log("行情全部失败: " + " | ".join(errors))
    return None, ""


def extract_row(df: pd.DataFrame | None, code: str) -> dict | None:
    if df is None or len(df) == 0 or "代码" not in df.columns:
        return None
    digits = "".join(ch for ch in str(code) if ch.isdigit())
    if len(digits) != 6:
        return None
    matched = df[df["代码"] == digits]
    if matched.empty:
        return None
    r = matched.iloc[0]
    return {
        "代码": digits,
        "名称": str(r.get("名称", digits)),
        "最新价": _safe_float(r.get("最新价")),
        "涨跌幅": _safe_float(r.get("涨跌幅")),
        "振幅": _safe_float(r.get("振幅")),
        "最高": _safe_float(r.get("最高")),
        "最低": _safe_float(r.get("最低")),
        "今开": _safe_float(r.get("今开")),
        "昨收": _safe_float(r.get("昨收")),
        "量比": _safe_float(r.get("量比")),
        "换手率": _safe_float(r.get("换手率")),
        "成交量": _safe_float(r.get("成交量")),
        "成交额": _safe_float(r.get("成交额")),
        "市盈率-动态": _safe_float(r.get("市盈率-动态"), 999.0),
        "市净率": _safe_float(r.get("市净率"), 999.0),
    }


def _to_prefixed_code(code: str) -> str:
    digits = "".join(ch for ch in str(code) if ch.isdigit())
    c = digits.zfill(6)
    if c.startswith("6"):
        return "sh" + c
    if c.startswith(("8", "4", "92")):
        return "bj" + c
    return "sz" + c


def try_alphasift_candidates(limit: int) -> list[dict]:
    if not USE_ALPHASIFT:
        return []
    cmd = ["alphasift", "screen", ALPHASIFT_STRATEGY, "--market", "cn", "--no-llm", "--json"]
    try:
        log(f"[AlphaSift] 尝试调用: {' '.join(cmd)}")
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if proc.returncode != 0 or not proc.stdout.strip():
            log(f"[AlphaSift] 未返回有效结果（rc={proc.returncode}），切换本地选股")
            return []
        raw_text = proc.stdout.strip()
        start_idx = raw_text.find("[")
        end_idx = raw_text.rfind("]")
        if start_idx == -1 or end_idx == -1:
            log("[AlphaSift] 输出非 JSON 数组，切换本地选股")
            return []
        parsed = json.loads(raw_text[start_idx : end_idx + 1])
        out = []
        for idx, entry in enumerate(parsed[:limit]):
            if not isinstance(entry, dict):
                continue
            raw_code = str(entry.get("symbol") or entry.get("code") or "").strip()
            digits = "".join(ch for ch in raw_code if ch.isdigit())
            if len(digits) != 6:
                continue
            name = str(entry.get("name") or digits).strip()
            raw_score = entry.get("score")
            q_score = round(_safe_float(raw_score, 90.0 - idx * 1.5), 2)
            out.append(
                {
                    "code": digits,
                    "name": name,
                    "strategy": "顺势承接",
                    "strategies": ["顺势承接", "均衡多因子"],
                    "source": f"顺势承接 · {ALPHASIFT_STRATEGY}",
                    "q_score": q_score,
                    "trend_info": str(entry.get("reason") or f"策略 {ALPHASIFT_STRATEGY} 入选"),
                    "factor_scores": {},
                }
            )
        log(f"[AlphaSift] 成功获取 {len(out)} 只候选")
        return out
    except FileNotFoundError:
        log("[AlphaSift] 未安装 alphasift 命令，使用本地高胜率选股")
        return []
    except Exception as e:
        log(f"[AlphaSift] 调用异常（{e}），使用本地高胜率选股")
        return []


# ================= 4. 7维动态因子打分 & 多策略归属 =================

def _assign_strategies(row: dict, f_scores: dict) -> tuple[str, list[str]]:
    hits = []
    chg = _safe_float(row.get("涨跌幅"))
    amt_yi = _safe_float(row.get("成交额")) / 1e8
    vr = _safe_float(row.get("量比"))
    pe = _safe_float(row.get("市盈率-动态"), 999.0)

    if f_scores.get("chg_zone", 0) >= 12 or f_scores.get("intraday_hold", 0) >= 4:
        hits.append("顺势承接")
    if amt_yi >= 8.0 or vr >= 1.6:
        hits.append("资金热度")
    if f_scores.get("vol_price", 0) >= 8 or (vr >= 1.3 and chg >= 1.5):
        hits.append("放量突破")
    if -2.5 <= chg <= 1.2 and f_scores.get("ma_trend", 0) >= 6:
        hits.append("缩量回踩")
    if (0 < pe <= 35) or f_scores.get("valuation", 0) >= 5:
        hits.append("稳健价值")
    if len(hits) >= 2:
        hits.append("均衡多因子")

    if not hits:
        hits = ["顺势承接", "均衡多因子"]

    # 去重保持顺序
    dedup = []
    for h in hits:
        if h not in dedup:
            dedup.append(h)
    return dedup[0], dedup


def score_bullish_candidate(
    code: str,
    name: str,
    row: dict,
    today_str: str,
    weights: dict | None = None,
    regime: dict | None = None,
) -> tuple[float, str, dict]:
    w = weights or load_strategy_weights()
    is_defensive = (regime or {}).get("mode") == "defensive"

    chg = _safe_float(row.get("涨跌幅"))
    amount = _safe_float(row.get("成交额"))
    vol_ratio = _safe_float(row.get("量比"))
    turnover = _safe_float(row.get("换手率"))
    pe = _safe_float(row.get("市盈率-动态"), 999.0)
    pb = _safe_float(row.get("市净率"), 999.0)

    open_p = _safe_float(row.get("今开"))
    prev_c = _safe_float(row.get("昨收"))
    high_p = _safe_float(row.get("最高"))
    low_p = _safe_float(row.get("最低"))
    last_p = _safe_float(row.get("最新价"))

    raw_factors = {
        "chg_zone": 0.0,
        "amount": 0.0,
        "valuation": 0.0,
        "ma_trend": 0.0,
        "overnight_gap": 0.0,
        "intraday_hold": 0.0,
        "vol_price": 0.0,
    }
    reasons = []
    hard_risk_cap = None

    if 1.5 <= chg <= 6.0:
        penalty = 4.0 if (is_defensive and chg > 4.5) else 0.0
        raw_factors["chg_zone"] = 24.0 - abs(chg - 3.5) * 2.0 - penalty
        reasons.append(f"前日承接+{chg:.1f}%")
    elif 0.5 <= chg < 1.5:
        raw_factors["chg_zone"] = 15.0 + chg * 4.0
        reasons.append(f"前日微涨+{chg:.1f}%")
    elif 6.0 < chg <= 8.5:
        raw_factors["chg_zone"] = (4.0 if is_defensive else 10.0) - (chg - 6.0) * 3.0
        reasons.append(f"前日偏强+{chg:.1f}%")
    elif chg > 9.2:
        raw_factors["chg_zone"] = -24.0 if is_defensive else -18.0
        reasons.append("前日涨停追高风险")
        if is_defensive:
            hard_risk_cap = 38.0
    elif -2.0 <= chg < 0.5:
        raw_factors["chg_zone"] = (11.0 if is_defensive else 8.0) + chg * 2.0
        reasons.append(f"前日震荡{chg:+.1f}%")
    else:
        raw_factors["chg_zone"] = -20.0
        reasons.append(f"前日走弱{chg:+.1f}%")

    if prev_c > 0 and open_p > 0:
        gap_pct = (open_p - prev_c) / prev_c * 100.0
        intraday_pct = (last_p - open_p) / open_p * 100.0 if last_p > 0 else 0.0
        if 0.3 <= gap_pct <= 2.5 and intraday_pct >= -0.5:
            raw_factors["overnight_gap"] = 8.0
            reasons.append(f"温和跳空+{gap_pct:.1f}%")
        elif gap_pct > 4.0 and intraday_pct < -1.5:
            raw_factors["overnight_gap"] = -10.0
            reasons.append("高开低走诱多")
            hard_risk_cap = 38.0
        elif -2.0 <= gap_pct < 0.0 and intraday_pct > 1.5:
            raw_factors["overnight_gap"] = 9.0
            reasons.append("低开高走弱转强")

    close_pos = 0.5
    if high_p > low_p and last_p > 0:
        close_pos = (last_p - low_p) / (high_p - low_p)
        if close_pos >= 0.80:
            raw_factors["intraday_hold"] = 9.0
            reasons.append("尾盘强承接")
        elif close_pos >= 0.60:
            raw_factors["intraday_hold"] = 4.0
        elif close_pos <= 0.25 and chg > 0:
            raw_factors["intraday_hold"] = -8.0
            reasons.append("长上影抛压")

    if turnover > 38.0:
        reasons.append(f"高换手{turnover:.0f}%分歧")
        hard_risk_cap = min(hard_risk_cap or 999.0, 42.0)

    amt_yi = amount / 1e8
    if amt_yi >= 2.0:
        raw_factors["amount"] = min(18.0, 10.0 + (amt_yi ** 0.3) * 2.5)
        reasons.append(f"成交{amt_yi:.1f}亿")
    elif amt_yi >= 0.8:
        raw_factors["amount"] = 6.0 + (amt_yi - 0.8) * 3.0
        reasons.append(f"成交{amt_yi:.1f}亿")
    else:
        raw_factors["amount"] = -15.0

    val_s = 0.0
    if 0 < pe <= 35:
        val_s += 7.0 if is_defensive else 5.0
    elif pe < 0 or pe > 180:
        val_s -= 10.0 if is_defensive else 8.0
    if 0 < pb <= 5.0:
        val_s += 3.0
    raw_factors["valuation"] = val_s

    closes: list[float] = []
    cache_file = HIST_CACHE_DIR / f"{code}_{today_str}.json"
    cached = load_json_safe(cache_file)
    if cached and isinstance(cached.get("closes"), list):
        closes = [_safe_float(x) for x in cached["closes"] if _safe_float(x) > 0]

    if len(closes) < 20:
        start_date = (now_bj() - timedelta(days=65)).strftime("%Y%m%d")
        end_date = now_bj().strftime("%Y%m%d")
        try:
            if hasattr(ak, "stock_zh_a_daily"):
                df_h = ak.stock_zh_a_daily(
                    symbol=_to_prefixed_code(code),
                    start_date=start_date,
                    end_date=end_date,
                    adjust="qfq",
                )
                if df_h is not None and len(df_h) >= 20:
                    closes = [_safe_float(x) for x in df_h["close"].tail(25).tolist() if _safe_float(x) > 0]
        except Exception:
            pass

        if len(closes) < 20:
            try:
                if hasattr(ak, "stock_zh_a_hist"):
                    df_h = ak.stock_zh_a_hist(
                        symbol=code,
                        period="daily",
                        start_date=start_date,
                        end_date=end_date,
                        adjust="qfq",
                    )
                    if df_h is not None and len(df_h) >= 20:
                        c_col = "收盘" if "收盘" in df_h.columns else "close"
                        closes = [_safe_float(x) for x in df_h[c_col].tail(25).tolist() if _safe_float(x) > 0]
            except Exception:
                pass

        if len(closes) >= 20:
            try:
                write_json(cache_file, {"closes": closes})
            except Exception:
                pass

    ma_s = 0.0
    chg_5d = 0.0
    if len(closes) >= 20:
        last_c = closes[-1]
        ma5 = sum(closes[-5:]) / 5.0
        ma10 = sum(closes[-10:]) / 10.0
        ma20 = sum(closes[-20:]) / 20.0
        high_20d = max(closes[-20:])
        dd_20d = ((last_c - high_20d) / high_20d * 100.0) if high_20d > 0 else 0.0
        base_5d = closes[-6] if len(closes) >= 6 and closes[-6] > 0 else closes[0]
        chg_5d = ((last_c - base_5d) / base_5d * 100.0) if base_5d > 0 else 0.0

        if last_c >= ma5 > ma10 > ma20:
            ma_s += 14.0
            reasons.append("均线多头")
        elif last_c >= ma10 and ma5 >= ma20:
            ma_s += 8.0
            reasons.append("趋势向上")
        elif last_c < ma20 * 0.94:
            ma_s -= 14.0 if is_defensive else 10.0
            reasons.append("跌破20日线")

        if 1.5 <= chg_5d <= 12.0:
            ma_s += 7.0
            reasons.append(f"5日+{chg_5d:.1f}%")
        elif chg_5d > 22.0:
            ma_s -= 14.0 if is_defensive else 10.0
            reasons.append("5日涨幅偏大")

        if -7.0 <= dd_20d <= 0.0:
            ma_s += 6.0
        elif dd_20d < -15.0:
            ma_s -= 6.0

    raw_factors["ma_trend"] = round(ma_s, 2)

    vp_s = 0.0
    if vol_ratio > 0:
        if 1.3 <= vol_ratio <= 3.2 and 1.5 <= chg <= 7.0 and close_pos >= 0.75:
            vp_s += 10.0
            if chg_5d <= 12.0:
                vp_s += 4.0
                reasons.append(f"量比{vol_ratio:.1f}温和放量突破")
            else:
                reasons.append(f"量比{vol_ratio:.1f}量价齐升")
        elif vol_ratio >= 3.2 and (chg < 1.5 or close_pos <= 0.45):
            vp_s -= 12.0
            reasons.append(f"量比{vol_ratio:.1f}放量滞涨派发")
            if chg_5d > 15.0 or vol_ratio >= 4.5:
                hard_risk_cap = min(hard_risk_cap or 999.0, 40.0)
        elif chg_5d > 18.0 and vol_ratio >= 3.5:
            vp_s -= 14.0
            reasons.append(f"高位巨量(量比{vol_ratio:.1f})分歧")
            hard_risk_cap = min(hard_risk_cap or 999.0, 40.0)
        elif chg > 3.0 and vol_ratio < 0.75:
            vp_s -= 4.0
            reasons.append(f"量比{vol_ratio:.2f}缩量虚涨")
    else:
        if amt_yi >= 1.5 and 1.5 <= chg <= 7.0 and close_pos >= 0.78 and (turnover == 0 or 3.0 <= turnover <= 18.0):
            vp_s += 8.0
            if chg_5d <= 12.0:
                vp_s += 3.0
                reasons.append("放量光头阳线突破")
        elif amt_yi >= 3.0 and (chg < 1.0 or close_pos <= 0.40):
            vp_s -= 10.0
            reasons.append("放量滞涨分歧")
            if chg_5d > 15.0:
                hard_risk_cap = min(hard_risk_cap or 999.0, 40.0)

    raw_factors["vol_price"] = round(vp_s, 2)

    weighted_total = 30.0 + sum(
        raw_factors[k] * _safe_float(w.get(k), 1.0) for k in raw_factors
    )
    if hard_risk_cap is not None:
        weighted_total = min(weighted_total, hard_risk_cap)

    return round(weighted_total, 2), " / ".join(reasons), raw_factors


def build_local_candidates(
    df: pd.DataFrame | None,
    top_n: int = QUANT_TOP_N,
    today_str: str = "",
    regime: dict | None = None,
) -> list[dict]:
    if df is None or len(df) == 0:
        return []
    sub = df.copy()
    sub = sub[~sub["名称"].astype(str).str.contains(r"ST|退|N|\*ST", case=False, na=False)]
    sub = sub[sub["最新价"].apply(lambda v: _safe_float(v) > 2.0)]
    if "成交额" in sub.columns:
        sub = sub[sub["成交额"].apply(lambda v: _safe_float(v) >= MIN_AMOUNT)]

    def quick_pre_rank(r):
        chg = _safe_float(r.get("涨跌幅"))
        amt = _safe_float(r.get("成交额"))
        vr = _safe_float(r.get("量比"))
        zone_bonus = 20.0 if 1.5 <= chg <= 6.0 else (10.0 if -1.0 <= chg < 1.5 else -15.0)
        vr_bonus = 6.0 if (1.3 <= vr <= 3.2 and chg > 0) else (-6.0 if vr >= 4.0 and chg < 1.5 else 0.0)
        return zone_bonus + vr_bonus + min(25.0, ((max(amt, 0.0) / 1e8) ** 0.4) * 5.0)

    sub["_pre"] = sub.apply(quick_pre_rank, axis=1)
    sub = sub.sort_values("_pre", ascending=False).head(max(top_n, HIST_SCORE_TOP_N))

    weights = load_strategy_weights()
    scored = []
    for idx, (_, r) in enumerate(sub.iterrows()):
        code = str(r["代码"]).zfill(6)
        name = str(r.get("名称", ""))
        r_dict = r.to_dict()
        if idx < HIST_SCORE_TOP_N:
            s, info, f_scores = score_bullish_candidate(code, name, r_dict, today_str, weights, regime)
            time.sleep(0.05)
        else:
            s = round(_safe_float(r.get("_pre")) + 35.0, 2)
            info = "流动性与承接初筛"
            f_scores = {}
        primary_strat, strat_list = _assign_strategies(r_dict, f_scores)
        source_str = " · ".join(strat_list[:2])
        scored.append(
            {
                "code": code,
                "name": name,
                "strategy": primary_strat,
                "strategies": strat_list,
                "source": source_str,
                "q_score": s,
                "trend_info": info,
                "factor_scores": f_scores,
            }
        )

    scored.sort(key=lambda x: x["q_score"], reverse=True)
    return scored[:top_n]


def _select_diversified_pool(candidates: list[dict], limit: int, min_score: float = 0.0) -> list[dict]:
    selected = []
    board_bucket_counts: dict[str, int] = {}
    name_prefix_counts: dict[str, int] = {}

    for rec in candidates:
        if len(selected) >= limit:
            break
        if _safe_float(rec.get("price")) <= 0:
            continue
        if min_score > 0 and _safe_float(rec.get("q_score")) < min_score:
            continue

        code = str(rec.get("code", ""))
        name = str(rec.get("name", ""))
        board_key = code[:2]
        prefix_key = name[:2] if len(name) >= 2 else name

        max_per_board = max(3, (limit + 1) // 2)
        if board_bucket_counts.get(board_key, 0) >= max_per_board:
            continue
        if name_prefix_counts.get(prefix_key, 0) >= 2:
            continue

        selected.append(rec)
        board_bucket_counts[board_key] = board_bucket_counts.get(board_key, 0) + 1
        name_prefix_counts[prefix_key] = name_prefix_counts.get(prefix_key, 0) + 1

    if len(selected) < limit:
        already = {x["code"] for x in selected}
        for rec in candidates:
            if len(selected) >= limit:
                break
            if rec["code"] in already or _safe_float(rec.get("price")) <= 0:
                continue
            if min_score > 0 and _safe_float(rec.get("q_score")) < min_score:
                continue
            selected.append(rec)
            already.add(rec["code"])

    return selected


# ================= 5. LLM 盘前二次过滤 =================

def pick_model(client: OpenAI) -> str:
    global ACTIVE_MODEL
    if ACTIVE_MODEL:
        return ACTIVE_MODEL
    for mid in MODEL_CANDIDATES:
        try:
            log(f"探测模型: {mid}")
            resp = client.chat.completions.create(
                model=mid,
                messages=[{"role": "user", "content": "只回复：OK"}],
                max_tokens=8,
                temperature=0,
            )
            text = (resp.choices[0].message.content or "").strip()
            log(f"模型可用: {mid} → {text[:30]}")
            ACTIVE_MODEL = mid
            return mid
        except Exception as e:
            log(f"模型不可用 {mid}: {e}")
    raise RuntimeError("没有可用 LLM 模型")


def call_llm(prompt: str, temperature: float = 0.25, max_tokens: int = 400) -> str:
    global LLM_OK, LLM_FAIL, LLM_FIRST_ERROR
    if not LLM_API_KEY:
        LLM_FAIL += 1
        return "【分析失败】未配置 API KEY"
    client = OpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)
    try:
        model = pick_model(client)
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "你是谨慎的A股短线研究助手，严格遵循大盘环境与微观情绪风控要求，剔除高位放量滞涨股，只挑高确定性标的，严格按格式输出。"},
                {"role": "user", "content": prompt},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            raise RuntimeError("空回复")
        LLM_OK += 1
        return text
    except Exception as e:
        LLM_FAIL += 1
        if not LLM_FIRST_ERROR:
            LLM_FIRST_ERROR = str(e)
        return f"【分析失败】{e}"


def analyze_one(
    data: dict,
    q_score: float = 0,
    trend_info: str = "",
    evolve_hint: str = "",
    regime: dict | None = None,
) -> str:
    reg = regime or {}
    regime_note = f"{reg.get('label', '常规')}（建议单票上限 {reg.get('max_position', '3%')}）：{reg.get('summary', '')}"
    vr_val = _safe_float(data.get("量比"))
    vr_str = f"{vr_val:.2f}" if vr_val > 0 else "暂无"
    prompt = f"""盘前研究：判断该股「今日」相对更容易上涨的概率与风险。
大盘与微观情绪环境：{regime_note}
股票：{data['名称']}（{data['代码']}）
参考价：{data['最新价']}  前日涨跌幅：{data['涨跌幅']}%  量比：{vr_str}  换手率：{data.get('换手率', 0):.1f}%  成交额：{data.get('成交额', 0):.0f}
综合得分：{q_score}  量价特征：{trend_info}
近期策略进化提示：{evolve_hint or '正常运行'}

严格格式（重点警惕高位巨量滞涨/派发风险；若大盘处于防御风控模式，请严控追高并降低仓位至0%~1.5%）：
【今日判断】看涨 / 中性 / 看跌
【是否可买】可考虑 / 观望 / 不建议
【建议仓位】0% / 1% / 1.5% / 2% / 3%
【信心】高 / 中 / 低
【核心理由】1-2句话
【主要风险】1-2点
"""
    return call_llm(prompt)


def parse_fields(text: str, regime: dict | None = None) -> dict:
    reg = regime or {}
    default_pos = reg.get("default_position", "1.5%")
    result = {"judgment": "看涨", "buyable": "可考虑", "position": default_pos, "confidence": "中"}
    if not text or "【分析失败】" in text:
        result["position"] = cap_position_by_regime(result["position"], reg)
        return result
    for line in text.splitlines():
        if "今日判断" in line or "次日判断" in line:
            if "看跌" in line:
                result["judgment"] = "看跌"
            elif "中性" in line:
                result["judgment"] = "中性"
            elif "看涨" in line:
                result["judgment"] = "看涨"
        if "是否可买" in line:
            if "不建议" in line:
                result["buyable"] = "不建议"
            elif "观望" in line:
                result["buyable"] = "观望"
            elif "可考虑" in line:
                result["buyable"] = "可考虑"
        if "建议仓位" in line:
            for p in ("3%", "2%", "1.5%", "1%", "0%"):
                if p in line:
                    result["position"] = p
                    break
        if "信心" in line:
            if "高" in line:
                result["confidence"] = "高"
            elif "低" in line:
                result["confidence"] = "低"
            elif "中" in line:
                result["confidence"] = "中"
    result["position"] = cap_position_by_regime(result["position"], reg)
    return result


def conf_score(c: str) -> int:
    return {"高": 3, "中": 2, "低": 1}.get(c, 1)


# ================= 6. 盘前预测主流程 =================

def run_premarket():
    global LLM_OK, LLM_FAIL, LLM_FIRST_ERROR
    LLM_OK = LLM_FAIL = 0
    LLM_FIRST_ERROR = ""
    ensure_dirs()

    watch = load_watch_pool()
    df, snap_ts = get_spot_df(prefer_local=False, save_after_fetch=True)
    today = today_bj_str()
    weights = load_strategy_weights()
    evolve_hint = (load_json_safe(WEIGHTS_FILE) or {}).get("last_summary", "")

    regime = assess_market_regime(today, df, sampled_at=snap_ts)
    micro_snap = build_micro_sentiment_snapshot(
        today,
        regime.get("sentiment") or {},
        {"sh000001": {"amount_yi": (regime.get("sentiment") or {}).get("total_amount_yi", 0)}},
    )
    effective_target = regime["target_count"]
    min_score_threshold = regime["min_score"]
    log(f"[大盘与情绪风控] {regime['label']} -> {regime['summary']}")

    candidates = try_alphasift_candidates(QUANT_TOP_N)
    if not candidates:
        candidates = build_local_candidates(df, QUANT_TOP_N, today, regime)

    seen = {c["code"] for c in candidates}
    for item in watch:
        code = str(item.get("code", "")).zfill(6)
        if code and code not in seen:
            row = extract_row(df, code)
            s, info, f_scores = score_bullish_candidate(code, item.get("name", code), row or {}, today, weights, regime)
            primary_strat, strat_list = _assign_strategies(row or {}, f_scores)
            candidates.append(
                {
                    "code": code,
                    "name": item.get("name", code),
                    "strategy": primary_strat,
                    "strategies": strat_list,
                    "source": "跟踪池",
                    "q_score": s,
                    "trend_info": info,
                    "factor_scores": f_scores,
                }
            )
            seen.add(code)

    log(f"[盘前] 候选 {len(candidates)} 只，当前模式目标精选 {effective_target} 只（原始目标 {TARGET_BULLISH}）")

    full_lines = [
        f"# 今日完整分析 {today}",
        "",
        f"生成：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间（快照时间：{snap_ts or '未知'}）",
        f"快照风控：{regime['label']}（{regime['summary']}）",
        "",
        DISCLAIMER,
        "",
        "---",
        "",
    ]

    all_items, bullish_list = [], []
    llm_limit = min(len(candidates), max(effective_target + 4, 14))
    default_pos = regime["default_position"]

    for i, item in enumerate(candidates, 1):
        code, name, source = item["code"], item["name"], item["source"]
        q_score = _safe_float(item.get("q_score"))
        trend_info = str(item.get("trend_info") or "")
        data = extract_row(df, code) if df is not None else None

        if not data:
            data = {"代码": code, "名称": name, "最新价": 0.0, "涨跌幅": 0.0, "成交额": 0.0}
            analysis = (
                f"【今日判断】中性\n【是否可买】观望\n【建议仓位】0%\n【信心】低\n"
                f"【核心理由】{trend_info}（得分 {q_score}）。\n"
                f"【主要风险】缺少最新行情快照，注意开盘波动。"
            )
            llm_used = False
        elif LLM_API_KEY and i <= llm_limit:
            analysis = analyze_one(data, q_score, trend_info, evolve_hint, regime)
            llm_used = "【分析失败】" not in analysis
            if not llm_used:
                analysis = (
                    f"【今日判断】看涨\n【是否可买】可考虑\n【建议仓位】{default_pos}\n【信心】低\n"
                    f"【核心理由】[规则兜底] {trend_info}，综合得分 {q_score}。\n"
                    f"【主要风险】AI复核超时已切换规则初筛，严格控制仓位（单票上限 {regime['max_position']}）。"
                )
            time.sleep(0.2)
        else:
            analysis = (
                f"【今日判断】看涨\n【是否可买】可考虑\n【建议仓位】{default_pos}\n【信心】中\n"
                f"【核心理由】[量化初筛] {trend_info}，综合得分 {q_score}。\n"
                f"【主要风险】短线波动风险，注意大盘情绪与量能（单票上限 {regime['max_position']}）。"
            )
            llm_used = False

        fields = parse_fields(analysis, regime)
        ref_price = _safe_float(data["最新价"])
        stop_price = round(ref_price * 0.965, 2) if ref_price > 0 else 0.0
        strat_list = item.get("strategies") or ["顺势承接"]
        if llm_used and "AI协同精选" not in strat_list:
            strat_list = [*strat_list, "AI协同精选"]

        full_lines.append(
            f"## {data['名称']}（{data['代码']}）\n\n"
            f"- 来源：{source} 得分：{q_score} 特征：{trend_info}\n"
            f"- 参考价：{ref_price} 失效止损价：{stop_price} 前日涨跌幅：{data['涨跌幅']}%\n\n"
            f"{analysis}\n\n---\n"
        )

        rec = {
            "code": data["代码"],
            "name": data["名称"],
            "strategy": item.get("strategy") or strat_list[0],
            "strategies": strat_list,
            "source": source,
            "ai_tag": llm_used,
            "q_score": q_score,
            "trend_info": trend_info,
            "factor_scores": item.get("factor_scores") or {},
            "price": ref_price,
            "stop_price": stop_price,
            "change_pct": data["涨跌幅"],
            "judgment": fields["judgment"],
            "buyable": fields["buyable"],
            "position": fields["position"],
            "confidence": fields["confidence"],
            "analysis": analysis,
            "llm": llm_used,
        }
        all_items.append(rec)
        if fields["judgment"] == "看涨" and fields["buyable"] != "不建议" and rec["price"] > 0:
            bullish_list.append(rec)

    bullish_list.sort(
        key=lambda x: (
            1 if x.get("llm") else 0,
            1 if x["buyable"] == "可考虑" else 0,
            conf_score(x["confidence"]),
            x.get("q_score", 0.0),
        ),
        reverse=True,
    )

    bullish_pool = _select_diversified_pool(bullish_list, effective_target, min_score=0.0)

    if len(bullish_pool) < effective_target:
        already = {x["code"] for x in bullish_pool}
        backup_candidates = sorted(
            [x for x in all_items if x["code"] not in already and _safe_float(x.get("price")) > 0],
            key=lambda x: _safe_float(x.get("q_score")),
            reverse=True,
        )
        extra = _select_diversified_pool(
            backup_candidates,
            effective_target - len(bullish_pool),
            min_score=min_score_threshold,
        )
        bullish_pool.extend(extra)

    llm_selected = sum(1 for x in bullish_pool if x.get("llm"))
    model_banner = (
        f"6+1多策略协同量化 ({ACTIVE_MODEL})"
        if llm_selected > 0
        else "6+1多策略协同量化 (AI接口暂不可用，已平滑降级为纯6策略量化输出)"
    )

    today_lines = [
        f"# 今日上涨推荐股 {today}",
        "",
        f"共 {len(bullish_pool)} 只（快照风控目标 {effective_target} / 基础目标 {TARGET_BULLISH}）",
        f"快照风控：{regime['label']} · 单票仓位上限：{regime['max_position']}（快照时间：{snap_ts or '未知'}）",
        f"快照说明：{regime['summary']}",
        f"生成：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间 · 盘前",
        f"模型：{model_banner}",
        "",
        DISCLAIMER,
        "",
        "| 序号 | 代码 | 名称 | 来源 | 参考价 | 止损价 | 仓位 | 信心 | 得分 |",
        "|------|------|------|------|--------|--------|------|------|------|",
    ]
    for idx, b in enumerate(bullish_pool, 1):
        today_lines.append(
            f"| {idx} | {b['code']} | {b['name']} | {b['source']} | {b['price']} | "
            f"{b['stop_price']} | {b['position']} | {b['confidence']} | {b.get('q_score', 0)} |"
        )
    today_lines.append("")
    for b in bullish_pool:
        today_lines.append(f"## {b['name']}（{b['code']}）\n\n来源：{b['source']}\n\n{b['analysis']}\n\n---\n")

    updated_str = now_bj().strftime("%Y-%m-%d %H:%M:%S")
    today_meta = {
        "date": today,
        "updated_at": updated_str,
        "snapshot_at": snap_ts or updated_str,
        "model": model_banner,
        "market_regime": regime,
        "micro_sentiment": micro_snap,
        "count": len(bullish_pool),
        "llm_ok": llm_selected,
        "weights": weights,
        "items": bullish_pool,
    }
    full_meta = {
        "date": today,
        "updated_at": updated_str,
        "snapshot_at": snap_ts or updated_str,
        "model": model_banner,
        "market_regime": regime,
        "micro_sentiment": micro_snap,
        "count": len(all_items),
        "weights": weights,
        "items": all_items,
    }
    save_prediction_bundle(today, "\n".join(today_lines), today_meta, "\n".join(full_lines), full_meta)
    log(f"[盘前完成] {today} 推荐 {len(bullish_pool)} 只（快照模式：{regime['mode']}，快照时间：{snap_ts}）")


# ================= 7. 盘后复盘与前端同步 =================

def _load_target_prediction(today: str) -> tuple[str, dict | None]:
    # 优先读取前端标准路径 stock/today.json
    front_pred = load_json_safe(FRONT_TODAY_JSON)
    if front_pred and front_pred.get("date") == today and front_pred.get("items"):
        return today, front_pred

    today_file = PRED_LATEST / "today.json"
    pred_data = load_json_safe(today_file)
    if pred_data and pred_data.get("date") == today and pred_data.get("items"):
        return today, pred_data

    arch_files = sorted(PRED_ARCHIVE.glob("*/*/*/today.json"), reverse=True)
    for p in arch_files:
        d = load_json_safe(p)
        if d and d.get("items"):
            return str(d.get("date") or today), d

    if front_pred and front_pred.get("items"):
        return str(front_pred.get("date") or today), front_pred
    if pred_data and pred_data.get("items"):
        return str(pred_data.get("date") or today), pred_data
    return today, None


def _update_strategy_stats_and_tracker(today: str, rows_out: list[dict]):
    # 1. 更新 stock/strategy_stats.json
    strat_store = load_json_safe(FRONT_STRAT_STATS_JSON) or {"strategies": {}}
    strategies_map = strat_store.get("strategies") if isinstance(strat_store.get("strategies"), dict) else {}

    for s_name in STRATEGY_NAMES:
        rec = strategies_map.get(s_name) or {"trades": 0, "wins": 0, "cum_ret_pct": 0.0, "series": []}
        matched = [
            r for r in rows_out
            if not r.get("untradable")
            and _safe_float(r.get("close_price")) > 0
            and (
                (s_name == "AI协同精选" and r.get("ai_tag"))
                or r.get("strategy") == s_name
                or s_name in (r.get("strategies") or [])
            )
        ]
        # 剔除今日旧记录防重跑累加
        series = [pt for pt in (rec.get("series") or []) if str(pt.get("date")) != today]
        if matched:
            day_avg = round(sum(_safe_float(x.get("change_pct")) for x in matched) / len(matched), 2)
            prev_cum = _safe_float(series[-1]["cum_ret_pct"]) if series else 0.0
            new_cum = round(prev_cum + day_avg, 2)
            series.append({"date": today, "day_ret_pct": day_avg, "cum_ret_pct": new_cum})
            rec["trades"] = int(rec.get("trades", 0)) + len(matched)
            rec["wins"] = int(rec.get("wins", 0)) + sum(1 for x in matched if _safe_float(x.get("change_pct")) > 0)
            rec["cum_ret_pct"] = new_cum
        rec["series"] = series[-60:]
        strategies_map[s_name] = rec

    write_json(
        FRONT_STRAT_STATS_JSON,
        {"updated_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"), "strategies": strategies_map},
    )

    # 2. 更新 stock/tracker.json（供 T+5 / T+10 与 2027-01-01 模拟账本使用）
    trk_store = load_json_safe(FRONT_TRACKER_JSON) or {"positions": []}
    positions = trk_store.get("positions") if isinstance(trk_store.get("positions"), list) else []
    pos_map = {f"{p.get('entry_date')}_{p.get('code')}": p for p in positions if isinstance(p, dict)}

    for r in rows_out:
        if r.get("untradable") or _safe_float(r.get("close_price")) <= 0:
            continue
        key = f"{r.get('pred_date', today)}_{r['code']}"
        pct = _safe_float(r.get("change_pct"))
        action = r.get("action") or ("止盈" if pct >= 5.0 else ("止损" if pct <= -3.5 else "持有"))
        pos_map[key] = {
            "code": r["code"],
            "name": r["name"],
            "strategy": r.get("strategy") or "顺势承接",
            "entry_date": r.get("pred_date") or today,
            "exit_date": today if action in ("止盈", "止损") else "",
            "entry_price": _safe_float(r.get("entry_price") or r.get("ref_price")),
            "last_price": _safe_float(r.get("close_price")),
            "close_price": _safe_float(r.get("close_price")),
            "exit_price": _safe_float(r.get("close_price")) if action in ("止盈", "止损") else 0.0,
            "stop_price": _safe_float(r.get("stop_price")),
            "cum_ret_pct": pct,
            "realized_ret_pct": pct if action in ("止盈", "止损") else 0.0,
            "action": action,
        }

    sorted_pos = sorted(pos_map.values(), key=lambda x: str(x.get("entry_date", "")), reverse=True)[:120]
    write_json(
        FRONT_TRACKER_JSON,
        {"updated_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"), "positions": sorted_pos},
    )


def update_cumulative_stats(today: str, rows_out: list[dict], correct: int, total: int, winrate: float) -> str:
    tradable_rows = [
        r for r in rows_out
        if _safe_float(r.get("close_price")) > 0 and not r.get("untradable")
    ]
    daily_ret = (
        round(sum(_safe_float(r["change_pct"]) for r in tradable_rows) / len(tradable_rows), 3)
        if tradable_rows
        else 0.0
    )

    store = load_json_safe(DAILY_RETURNS_FILE) or load_json_safe(FRONT_STATS_JSON) or {"records": []}
    records = [rec for rec in (store.get("records") or []) if rec.get("date") != today]
    records.append(
        {
            "date": today,
            "ret_pct": daily_ret,
            "daily_ret_pct": daily_ret,
            "winrate": winrate,
            "correct": correct,
            "total": total,
        }
    )
    records.sort(key=lambda x: x["date"])

    nav = 1.0
    peak = 1.0
    max_dd = 0.0
    pos_rets = []
    neg_rets = []
    total_hits = 0
    total_picks = 0

    for rec in records:
        r = _safe_float(rec.get("daily_ret_pct", rec.get("ret_pct")))
        nav *= (1.0 + r / 100.0)
        if nav > peak:
            peak = nav
        dd = (nav - peak) / peak * 100.0
        if dd < max_dd:
            max_dd = dd

        if r > 0:
            pos_rets.append(r)
        elif r < 0:
            neg_rets.append(abs(r))

        total_hits += int(rec.get("correct", 0))
        total_picks += int(rec.get("total", 0))

    avg_win = (sum(pos_rets) / len(pos_rets)) if pos_rets else 0.0
    avg_loss = (sum(neg_rets) / len(neg_rets)) if neg_rets else 0.0
    payoff_ratio = round(avg_win / avg_loss, 2) if avg_loss > 0 else (99.0 if avg_win > 0 else 0.0)
    cum_ret_pct = round((nav - 1.0) * 100.0, 2)
    overall_winrate = round((total_hits / total_picks) * 100.0, 1) if total_picks > 0 else 0.0

    stats_payload = {
        "updated_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
        "cum_ret_pct": cum_ret_pct,
        "max_drawdown_pct": round(max_dd, 2),
        "payoff_ratio": payoff_ratio,
        "overall_winrate": overall_winrate,
        "records": records[-250:],
    }
    write_json(DAILY_RETURNS_FILE, stats_payload)
    write_json(FRONT_STATS_JSON, stats_payload)

    stats_md = (
        f"# 累计策略绩效统计（实盘可成交开盘买入口径）\n\n"
        f"- **统计周期**：共 {len(records)} 个交易日（截至 {today}）\n"
        f"- **当日等权收益**：{daily_ret:+.2f}%（可成交命中 {correct}/{total}，胜率 {winrate}%）\n"
        f"- **累计净值收益**：{cum_ret_pct:+.2f}%（净值 `{nav:.4f}`）\n"
        f"- **历史总胜率**：{overall_winrate}%（{total_hits}/{total_picks}）\n"
        f"- **日均盈亏比**：{payoff_ratio}（盈利日均 +{avg_win:.2f}% / 亏损日均 -{avg_loss:.2f}%）\n"
        f"- **最大回撤**：{max_dd:.2f}%\n"
    )
    write_text(WINRATE_FILE, stats_md)
    return stats_md


def run_review():
    ensure_dirs()
    today = today_bj_str()
    df, snap_ts = get_spot_df(prefer_local=False, save_after_fetch=True)

    # 同步刷新收盘微观情绪快照
    sentiment_today = analyze_market_sentiment(df, sampled_at=snap_ts)
    micro_snap = build_micro_sentiment_snapshot(
        today,
        sentiment_today,
        {"sh000001": {"amount_yi": sentiment_today.get("total_amount_yi", 0)}},
    )

    pred_date, pred_data = _load_target_prediction(today)
    items = (pred_data or {}).get("items") or []

    rows_out = []
    correct = 0
    tradable_total = 0
    untradable_count = 0

    for it in items:
        code = str(it.get("code", "")).zfill(6)
        name = str(it.get("name", code))
        pre_ref_price = _safe_float(it.get("price"))
        stop_price = _safe_float(it.get("stop_price")) or (round(pre_ref_price * 0.965, 2) if pre_ref_price > 0 else 0.0)
        spot_row = extract_row(df, code)

        close_price = _safe_float(spot_row.get("最新价")) if spot_row else 0.0
        open_price = _safe_float(spot_row.get("今开")) if spot_row else 0.0
        high_price = _safe_float(spot_row.get("最高")) if spot_row else 0.0
        low_price = _safe_float(spot_row.get("最低")) if spot_row else 0.0
        prev_close = _safe_float(spot_row.get("昨收")) if spot_row else 0.0
        day_chg_pct = _safe_float(spot_row.get("涨跌幅")) if spot_row else 0.0

        is_one_word_limit_up = (
            open_price > 0
            and close_price > 0
            and abs(open_price - high_price) < 1e-4
            and abs(open_price - low_price) < 1e-4
            and abs(open_price - close_price) < 1e-4
            and day_chg_pct >= 9.8
        )

        entry_price = open_price if open_price > 0 else pre_ref_price

        if is_one_word_limit_up:
            untradable_count += 1
            pct = round(((close_price - pre_ref_price) / pre_ref_price) * 100.0, 3) if pre_ref_price > 0 else day_chg_pct
            hit = False
            actual_label = "一字板不可成交"
            action = "持有"
        elif entry_price > 0 and close_price > 0:
            tradable_total += 1
            pct = round(((close_price - entry_price) / entry_price) * 100.0, 3)
            hit = pct > 0
            if hit:
                correct += 1
            actual_label = "上涨" if hit else "未涨"
            if (stop_price > 0 and close_price <= stop_price) or pct <= -3.5:
                action = "止损"
            elif pct >= 5.0:
                action = "止盈"
            else:
                action = "持有"
        else:
            pct = 0.0
            hit = False
            actual_label = "无成交数据"
            action = "持有"

        rows_out.append(
            {
                "pred_date": pred_date,
                "review_date": today,
                "date": today,
                "code": code,
                "name": name,
                "strategy": it.get("strategy") or "顺势承接",
                "strategies": it.get("strategies") or ["顺势承接"],
                "ai_tag": bool(it.get("ai_tag")),
                "entry_price": entry_price,
                "ref_price": entry_price,
                "pre_close": pre_ref_price,
                "prev_close": prev_close if prev_close > 0 else pre_ref_price,
                "last_price": close_price,
                "close_price": close_price,
                "stop_price": stop_price,
                "change_pct": pct,
                "hit": hit,
                "untradable": is_one_word_limit_up,
                "actual": actual_label,
                "action": action,
            }
        )

    total_all = len(rows_out)
    valid_close_count = sum(1 for r in rows_out if _safe_float(r.get("close_price")) > 0)
    if total_all > 0 and valid_close_count == 0:
        log(f"[盘后告警] {today} 共 {total_all} 只标的收盘价均为 0，跳过覆盖复盘文件以保留历史数据")
        return

    eval_denom = tradable_total if tradable_total > 0 else total_all
    winrate = round((correct / eval_denom) * 100.0, 1) if eval_denom > 0 else 0.0

    md_lines = [
        f"# 收盘复盘验证 {today}",
        "",
        f"预测日期：{pred_date} · 复盘时间：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间",
        f"可成交命中统计：{correct}/{eval_denom}（真实胜率 {winrate}% · 剔除一字板不可成交 {untradable_count} 只）",
        "",
        DISCLAIMER,
        "",
        "| 代码 | 名称 | 策略 | 开盘买入价 | 收盘价 | 实盘涨跌 | 动作 |",
        "|------|------|------|------------|--------|----------|------|",
    ]
    for r in rows_out:
        sign = "+" if r["change_pct"] > 0 else ""
        res_tag = "🚫 一字板" if r.get("untradable") else r["action"]
        md_lines.append(
            f"| {r['code']} | {r['name']} | {r['strategy']} | {r['ref_price']} | {r['close_price']} | "
            f"{sign}{r['change_pct']}% | {res_tag} |"
        )
    md_text = "\n".join(md_lines) + "\n"

    new_weights, evolve_summary = evolve_strategy_weights(today, rows_out, items)
    weight_lines = "\n".join(f"- `{k}`: **{v}**" for k, v in new_weights.items())
    learn_md = (
        f"{md_text}\n"
        f"## 策略自动进化日志\n\n"
        f"- **结论**：{evolve_summary}\n\n"
        f"### 次日生效因子权重\n"
        f"{weight_lines}\n"
    )

    review_payload = {
        "date": today,
        "pred_date": pred_date,
        "updated_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
        "total": eval_denom,
        "untradable_count": untradable_count,
        "correct": correct,
        "winrate": winrate,
        "evolve_summary": evolve_summary,
        "weights": new_weights,
        "micro_sentiment": micro_snap,
        "items": rows_out,
    }

    # 同步写入前端根路径 stock/review.json 与历史归档 stock/history/review_YYYY-MM-DD.json
    write_json(FRONT_REVIEW_JSON, review_payload)
    write_json(FRONT_HISTORY_DIR / f"review_{today}.json", review_payload)

    write_text(VERI_LATEST, md_text)
    write_json(VERI_LATEST_JSON, review_payload)
    rev_arch = archive_dir(VERI_ARCHIVE, today)
    write_text(rev_arch / "review.md", md_text)
    write_json(rev_arch / "review.json", review_payload)

    write_text(LEARN_LATEST, learn_md)
    learn_arch = archive_dir(LEARN_ARCHIVE, today)
    write_text(learn_arch / "learning.md", learn_md)

    # 同步刷新 stock/today.json 中的最新权重与微观情绪快照
    existing_today = load_json_safe(FRONT_TODAY_JSON)
    if isinstance(existing_today, dict):
        existing_today["weights"] = new_weights
        existing_today["micro_sentiment"] = micro_snap
        write_json(FRONT_TODAY_JSON, existing_today)

    _update_strategy_stats_and_tracker(today, rows_out)
    update_cumulative_stats(today, rows_out, correct, eval_denom, winrate)
    log(f"[盘后完成] {today} 可成交复盘 {correct}/{eval_denom}（{winrate}%，剔除一字板 {untradable_count} 只） | {evolve_summary}")


def main():
    mode = (os.getenv("RUN_MODE") or "auto").strip().lower()
    hour = now_bj().hour
    if mode == "pre" or (mode == "auto" and hour < 12):
        run_premarket()
    else:
        run_review()


if __name__ == "__main__":
    main()
